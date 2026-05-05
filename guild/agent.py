"""Agent runtime — the agentic loop.

Loads context → calls LLM → executes tool calls → loops until final answer.
Writes session history (process notes) after each task.

Boundaries:
  - agent.py calls persistence.load_agent_context() and provider.chat()
  - agent.py does NOT read files directly or make HTTP calls
  - agent.py calls tool functions from guild.tools (not persistence directly)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from guild.persistence import load_agent_context, write_session_history
from guild.providers import Message, Provider, ToolDef, TokenUsage
from guild.tools import (
    append_file,
    fetch_url,
    list_files,
    query_wiki,
    read_file,
    search_files,
    web_search,
    write_file,
    write_wiki_page,
)


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class AgentResult:
    output: str
    wiki_pages_written: list[str] = field(default_factory=list)
    tool_calls_made: int = 0
    usage: TokenUsage = field(default_factory=lambda: TokenUsage(0, 0))
    session_id: str = ""
    partial: bool = False


# ---------------------------------------------------------------------------
# Tool registry
# ---------------------------------------------------------------------------

_TOOL_DEFS = [
    ToolDef(
        name="write_wiki_page",
        description="Create or fully replace a wiki page. Always provide complete content.",
        parameters={
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Page identifier, e.g. 'meridian-holdings'"},
                "type": {"type": "string", "enum": ["entity", "finding", "concept", "timeline", "summary"]},
                "metadata": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "tags": {"type": "array", "items": {"type": "string"}},
                        "status": {"type": "string", "enum": ["active", "archived", "unverified"]},
                        "confidence": {"type": "string", "enum": ["high", "medium", "low", "speculative"]},
                    },
                    "required": ["title", "tags", "status", "confidence"],
                },
                "content": {"type": "string", "description": "Full markdown body (no front matter)"},
            },
            "required": ["slug", "type", "metadata", "content"],
        },
    ),
    ToolDef(
        name="query_wiki",
        description="Search the wiki index and retrieve matching pages with content.",
        parameters={
            "type": "object",
            "properties": {
                "tags": {"type": "array", "items": {"type": "string"}, "description": "Filter by any matching tag"},
                "type": {"type": "string", "description": "Filter by page type"},
                "query": {"type": "string", "description": "Full-text search across page titles and content"},
                "status": {"type": "string", "description": "Filter by status (default: all)"},
                "confidence": {"type": "string", "description": "Filter by confidence level"},
            },
        },
    ),
    ToolDef(
        name="read_file",
        description="Read any file from the project by path.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolDef(
        name="web_search",
        description="Search the web and return a list of results with titles, URLs, and snippets.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "num_results": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    ),
    ToolDef(
        name="fetch_url",
        description="Fetch a web page and return its full text content. Use after web_search to read the actual content of a promising result.",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Full URL including https://"},
                "max_chars": {"type": "integer", "default": 8000, "description": "Maximum characters to return"},
            },
            "required": ["url"],
        },
    ),
]


def _build_tool_registry(project_dir: Path, wiki_write_lock: "asyncio.Lock | None" = None) -> dict:
    """Return a mapping of tool name → callable with project_dir bound.

    wiki_write_lock: when provided (parallel execution), write_wiki_page acquires
    the lock before writing so concurrent agents don't corrupt the same page.
    """
    import asyncio as _asyncio

    wiki_dir = project_dir / "wiki"

    if wiki_write_lock is not None:
        async def _locked_write_wiki_page(**kw):
            async with wiki_write_lock:
                return write_wiki_page(wiki_dir=wiki_dir, **kw)
        write_wiki_fn = _locked_write_wiki_page
    else:
        write_wiki_fn = lambda **kw: write_wiki_page(wiki_dir=wiki_dir, **kw)

    return {
        "write_wiki_page": write_wiki_fn,
        "query_wiki": lambda **kw: query_wiki(wiki_dir=wiki_dir, **kw),
        "read_file": lambda **kw: read_file(project_root=project_dir, **kw),
        "list_files": lambda **kw: list_files(project_root=project_dir, **kw),
        "search_files": lambda **kw: search_files(project_root=project_dir, **kw),
        "write_file": lambda **kw: write_file(project_root=project_dir, **kw),
        "append_file": lambda **kw: append_file(project_root=project_dir, **kw),
        "web_search": lambda **kw: web_search(**kw),  # async — handled specially
        "fetch_url": lambda **kw: fetch_url(**kw),
    }


async def _execute_tool(name: str, arguments: dict, registry: dict) -> str:
    """Execute a tool call and return the result as a string."""
    fn = registry.get(name)
    if fn is None:
        return json.dumps({"error": "unknown_tool", "message": f"Tool {name!r} is not registered.", "recoverable": True})

    try:
        import asyncio
        result = fn(**arguments)
        # web_search is a coroutine
        if asyncio.iscoroutine(result):
            result = await result
    except Exception as exc:
        return json.dumps({"error": "tool_execution_error", "message": str(exc), "recoverable": True})

    if isinstance(result, dict):
        return json.dumps(result)
    if isinstance(result, list):
        return json.dumps(result)
    return str(result)


# ---------------------------------------------------------------------------
# run_agent
# ---------------------------------------------------------------------------

EventCallback = Callable[[str, dict], None]


def _emit(on_event: EventCallback | None, event_type: str, data: dict) -> None:
    if on_event is not None:
        on_event(event_type, data)


async def run_agent(
    project_dir: Path | str,
    agent: str,
    task: str,
    provider: Provider,
    max_tool_rounds: int = 20,
    history_window: int = 20,
    on_event: EventCallback | None = None,
    wiki_write_lock: "asyncio.Lock | None" = None,
    extra_tools: list | None = None,
    system_prompt_override: str | None = None,
) -> AgentResult:
    """Run a single agent on a task. Returns AgentResult.

    wiki_write_lock: optional asyncio.Lock shared across parallel agents to
      serialise write_wiki_page calls and prevent content conflicts.

    system_prompt_override: when provided, skips load_agent_context and uses
      this string directly as the system prompt (conductor mode).

    on_event is called with (event_type, data) at each step:
      llm_call        {"round": int, "message_count": int}
      llm_response    {"round": int, "content": str, "finish_reason": str,
                       "tool_calls": int, "input_tokens": int, "output_tokens": int}
      tool_call       {"round": int, "name": str, "arguments": dict}
      tool_result     {"round": int, "name": str, "result": str}
      delegate_call   {"agent": str, "task": str}
      error           {"message": str}
    """
    import asyncio

    root = Path(project_dir)
    session_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    registry = _build_tool_registry(root, wiki_write_lock=wiki_write_lock)

    # Merge in any caller-registered custom tools
    extra_tool_defs: list[ToolDef] = []
    if extra_tools:
        for fn in extra_tools:
            tool_def = getattr(fn, "_guild_tool_def", None)
            if tool_def is not None:
                extra_tool_defs.append(tool_def)
                registry[tool_def.name] = fn

    log_lines: list[str] = [f"Task: {task}", f"Agent: {agent}", f"Session: {session_id}", ""]

    # --- Assemble context ---
    if system_prompt_override is not None:
        system_content = system_prompt_override
        log_lines.append("Context: system_prompt_override (conductor mode)")
    else:
        ctx = load_agent_context(
            project_dir=root,
            agent=agent,
            task=task,
            history_window=history_window,
        )
        log_lines.append(f"Wiki pages loaded: {len(ctx.wiki_pages)}")
        system_content = _build_system_prompt(ctx)

    # --- Build initial messages ---
    messages: list[Message] = [
        Message(role="system", content=system_content),
        Message(role="user", content=task),
    ]

    # --- Tracking ---
    total_input = 0
    total_output = 0
    wiki_pages_written: list[str] = []
    tool_calls_made = 0
    partial = False
    final_output = ""

    # --- Agentic loop ---
    for round_num in range(max_tool_rounds + 1):
        _emit(on_event, "llm_call", {"round": round_num, "message_count": len(messages)})
        log_lines.append(f"\n--- Round {round_num} | {len(messages)} messages ---")

        active_tool_defs = _TOOL_DEFS + extra_tool_defs
        response = await provider.chat(messages, tools=active_tool_defs)
        total_input += response.usage.input_tokens
        total_output += response.usage.output_tokens

        _emit(on_event, "llm_response", {
            "round": round_num,
            "content": response.content,
            "finish_reason": response.finish_reason,
            "tool_calls": len(response.tool_calls),
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens,
        })
        log_lines.append(
            f"LLM → finish_reason={response.finish_reason}  "
            f"tool_calls={len(response.tool_calls)}  "
            f"tokens={response.usage.input_tokens}in/{response.usage.output_tokens}out"
        )

        # Provider error (network down, model 404, etc.) — surface as partial
        if response.finish_reason == "error":
            msg = f"[provider error: {response.raw.get('error', 'unknown')}]"
            partial = True
            final_output = msg
            _emit(on_event, "error", {"message": msg})
            log_lines.append(f"ERROR: {msg}")
            break

        if response.finish_reason != "tool_calls" or not response.tool_calls:
            final_output = response.content
            if response.content:
                log_lines.append(f"Final response ({len(response.content)} chars)")
            break

        # Max rounds hit — treat as partial result
        if round_num >= max_tool_rounds:
            partial = True
            final_output = response.content or "[max tool rounds reached]"
            log_lines.append("PARTIAL: max tool rounds reached")
            break

        # Add assistant message — must include tool_calls so providers can match results
        messages.append(Message(
            role="assistant",
            content=response.content or "",
            tool_calls=response.tool_calls or None,
        ))

        # Execute each tool call and collect results
        for tc in response.tool_calls:
            tool_calls_made += 1
            _emit(on_event, "tool_call", {
                "round": round_num,
                "name": tc.name,
                "arguments": tc.arguments,
            })
            # Summarise args for log (avoid dumping huge content fields)
            arg_summary = {k: (v if not isinstance(v, str) or len(v) < 80 else v[:77] + "...")
                           for k, v in tc.arguments.items()}
            log_lines.append(f"  → tool_call: {tc.name}({json.dumps(arg_summary, ensure_ascii=False)})")

            result_str = await _execute_tool(tc.name, tc.arguments, registry)

            _emit(on_event, "tool_result", {
                "round": round_num,
                "name": tc.name,
                "result": result_str,
            })
            log_lines.append(f"     result: {result_str[:120]}")

            # Track wiki pages written
            if tc.name == "write_wiki_page" and "written" in result_str:
                slug = tc.arguments.get("slug", "")
                if slug and slug not in wiki_pages_written:
                    wiki_pages_written.append(slug)

            messages.append(Message(
                role="tool",
                content=result_str,
                tool_call_id=tc.call_id,
                name=tc.name,
            ))
    else:
        partial = True
        final_output = "[max tool rounds reached]"
        log_lines.append("PARTIAL: max tool rounds reached")

    log_lines += [
        "",
        f"Total tokens: {total_input} in / {total_output} out",
        f"Tool calls made: {tool_calls_made}",
        f"Wiki pages written: {', '.join(wiki_pages_written) or 'none'}",
        f"Partial: {partial}",
    ]

    # --- Write session history (process notes) ---
    history_entry = _build_history_entry(task, tool_calls_made, wiki_pages_written, partial)
    write_session_history(
        project_dir=root,
        agent=agent,
        session_id=session_id,
        entry=history_entry,
        window=history_window,
    )

    # --- Write detailed session log ---
    _write_session_log(root, session_id, "\n".join(log_lines))

    return AgentResult(
        output=final_output,
        wiki_pages_written=wiki_pages_written,
        tool_calls_made=tool_calls_made,
        usage=TokenUsage(input_tokens=total_input, output_tokens=total_output),
        session_id=session_id,
        partial=partial,
    )


def _write_session_log(root: Path, session_id: str, content: str) -> None:
    log_dir = root / ".guild" / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / f"session-{session_id}.md").write_text(content, encoding="utf-8")


def _build_system_prompt(ctx) -> str:
    """Assemble the system prompt from AgentContext."""
    parts = []

    if ctx.team_context.strip():
        parts.append(ctx.team_context)

    parts.append(ctx.charter)

    if ctx.shared_context.strip():
        parts.append(f"\n## Project Context\n{ctx.shared_context}")

    if ctx.wiki_pages:
        wiki_section = "\n## Relevant Knowledge\n"
        for page in ctx.wiki_pages:
            wiki_section += f"\n### {page.get('title', page['slug'])} ({page['slug']})\n"
            wiki_section += page.get("content", "") + "\n"
        parts.append(wiki_section)

    if ctx.recent_history.strip():
        parts.append(f"\n## Recent History\n{ctx.recent_history}")

    return "\n".join(parts)


def _build_history_entry(task: str, tool_calls: int, wiki_pages: list[str], partial: bool) -> str:
    lines = [f"Task: {task}"]
    if partial:
        lines.append("Status: PARTIAL (max tool rounds reached)")
    lines.append(f"Tool calls: {tool_calls}")
    if wiki_pages:
        lines.append(f"Wiki changes: {', '.join(wiki_pages)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Conductor support
# ---------------------------------------------------------------------------

def make_delegate_to_agent_tool(
    project_dir: Path,
    agents_config: dict,
    make_provider_fn: Any,
    on_event: EventCallback | None = None,
) -> Any:
    """Return an async callable usable as an extra_tool in conductor mode.

    The returned function has a _guild_tool_def attribute so run_agent can
    register it automatically. When called by the conductor's LLM it runs
    the named agent and returns its output string.
    """
    tool_def = ToolDef(
        name="delegate_to_agent",
        description=(
            "Delegate a task to a specialist agent and return their response. "
            "Use this when the user's request requires specialist knowledge or action."
        ),
        parameters={
            "type": "object",
            "properties": {
                "agent": {
                    "type": "string",
                    "description": "Name of the agent to delegate to (must match team roster)",
                },
                "task": {
                    "type": "string",
                    "description": "Clear task description for the agent",
                },
            },
            "required": ["agent", "task"],
        },
    )

    async def delegate_to_agent(agent: str, task: str) -> str:
        if agent not in agents_config:
            available = list(agents_config.keys())
            return json.dumps({
                "error": "unknown_agent",
                "message": f"Agent {agent!r} not found. Available agents: {available}",
                "recoverable": True,
            })
        cfg = agents_config[agent]
        model = cfg.get("model", "ollama/gemma4:26b") if isinstance(cfg, dict) else "ollama/gemma4:26b"
        provider = make_provider_fn(model)
        _emit(on_event, "delegate_call", {"agent": agent, "task": task})
        result = await run_agent(
            project_dir=project_dir,
            agent=agent,
            task=task,
            provider=provider,
        )
        return result.output

    delegate_to_agent._guild_tool_def = tool_def
    return delegate_to_agent
