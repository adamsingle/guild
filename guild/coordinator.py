"""Coordinator — routes tasks to agents, manages sequential and parallel execution.

Responsibilities:
  - route_task(): rules-based keyword routing, returns ordered list of agents
  - _route_with_llm(): LLM-based routing (coordinator.mode: llm)
  - merge_outputs(): merge parallel agent outputs using configured strategy
  - run_team(): dispatch agents (sequential or parallel) → collect results → log decisions

Boundaries:
  - coordinator.py calls run_agent() from guild.agent
  - coordinator.py calls persistence helpers for decisions + team.md
  - coordinator.py does NOT read wiki files or execute tools directly
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from guild.providers import Message, TokenUsage


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class CoordinatorResult:
    output: str
    agents_used: list[str]
    agent_outputs: dict[str, str]   # agent_name → output text
    usage: TokenUsage
    session_id: str
    partial: bool = False


# ---------------------------------------------------------------------------
# Rules-based routing
# ---------------------------------------------------------------------------

def route_task(task: str, config: dict, agent_override: str | None = None) -> list[str]:
    """Return the ordered list of agent names to handle this task.

    Rules-based: agents whose keywords appear in the task string are selected,
    in the order they appear in guild.yaml. If no keywords match, falls back
    to the first agent in the config.

    agent_override forces a single specific agent (used with --agent flag).
    """
    agents_config: dict = config.get("agents", {})
    if not agents_config:
        return []

    all_agent_names = list(agents_config.keys())

    if agent_override:
        if agent_override in agents_config:
            return [agent_override]
        return [all_agent_names[0]]

    coordinator_cfg = config.get("coordinator", {})
    routing_rules: dict = coordinator_cfg.get("routing", {})

    if not routing_rules:
        return [all_agent_names[0]]

    task_lower = task.lower()
    matched: list[str] = []

    for agent_name in all_agent_names:
        keywords = routing_rules.get(agent_name, [])
        if isinstance(keywords, str):
            keywords = [keywords]
        if any(kw.lower() in task_lower for kw in keywords):
            matched.append(agent_name)

    return matched if matched else [all_agent_names[0]]


# ---------------------------------------------------------------------------
# LLM-based routing
# ---------------------------------------------------------------------------

async def _route_with_llm(task: str, config: dict, provider) -> list[str]:
    """Use the coordinator's LLM to decide which agents should handle the task.

    Returns a list of agent names. Falls back to rules-based routing on error
    or when the LLM returns names not in the config.
    """
    agents_config: dict = config.get("agents", {})
    all_agent_names = list(agents_config.keys())

    agent_descriptions = []
    for name in all_agent_names:
        cfg = agents_config[name]
        model = cfg.get("model", "")
        agent_descriptions.append(f"- {name}: model={model}")

    prompt = (
        "You are coordinating a team of agents. Given the task below, "
        "decide which agents should handle it and in what order.\n\n"
        "Available agents:\n" + "\n".join(agent_descriptions) + "\n\n"
        f"Task: {task}\n\n"
        "Reply with ONLY the agent names, one per line, in execution order. "
        "Use only the exact names listed above."
    )

    try:
        response = await provider.chat(
            [Message(role="user", content=prompt)],
            tools=None,
            temperature=0.0,
            max_tokens=256,
        )
        lines = [line.strip() for line in response.content.strip().splitlines() if line.strip()]
        chosen = [name for name in lines if name in all_agent_names]
        if chosen:
            return chosen
    except Exception:
        pass

    # Fallback to rules-based
    return route_task(task, config)


# ---------------------------------------------------------------------------
# merge_outputs
# ---------------------------------------------------------------------------

async def merge_outputs(
    agent_outputs: dict[str, str],
    agents_order: list[str],
    strategy: str = "last_writer",
    make_provider: Callable[[str], Any] | None = None,
    task: str = "",
    coordinator_model: str = "",
) -> str:
    """Merge parallel agent outputs using the configured strategy.

    Strategies:
      last_writer  — output of the last agent in agents_order (default)
      append       — all outputs concatenated with agent headers
      llm_merge    — coordinator LLM synthesises all outputs; falls back to append on error
    """
    if strategy == "append":
        parts: list[str] = []
        for name in agents_order:
            if name in agent_outputs:
                parts.append(f"=== {name} ===\n{agent_outputs[name]}")
        return "\n\n".join(parts)

    if strategy == "llm_merge":
        if make_provider is not None and coordinator_model:
            combined = "\n\n".join(
                f"[{name}]:\n{agent_outputs[name]}"
                for name in agents_order
                if name in agent_outputs
            )
            prompt = (
                f"You coordinated a team of agents on the following task:\n{task}\n\n"
                "Each agent produced an output. Synthesise them into a single coherent response.\n\n"
                f"{combined}"
            )
            try:
                provider = make_provider(coordinator_model)
                response = await provider.chat(
                    [Message(role="user", content=prompt)],
                    tools=None,
                    temperature=0.3,
                    max_tokens=4096,
                )
                return response.content
            except Exception:
                pass  # fall back to last_writer
        # Fallback: last_writer
        return await merge_outputs(agent_outputs, agents_order, "last_writer")

    # Default / last_writer / unknown
    for name in reversed(agents_order):
        if name in agent_outputs:
            return agent_outputs[name]
    return ""


# ---------------------------------------------------------------------------
# run_team
# ---------------------------------------------------------------------------

EventCallback = Callable[[str, dict], None]


def _emit(on_event: EventCallback | None, event_type: str, data: dict) -> None:
    if on_event is not None:
        on_event(event_type, data)


async def run_team(
    project_dir: Path | str,
    task: str,
    config: dict,
    make_provider: Callable[[str], Any],
    agent_override: str | None = None,
    max_tool_rounds: int = 20,
    history_window: int = 20,
    on_event: EventCallback | None = None,
    extra_tools: list | None = None,
) -> CoordinatorResult:
    """Run a task through the team. Returns CoordinatorResult.

    Sequential mode (default): agents run one after another; each receives prior output.
    Parallel mode (settings.parallel: true): agents run concurrently via asyncio;
      outputs merged using settings.merge_strategy.

    on_event coordinator events:
      coordinator_route           {"agents": [str], "mode": str}
      coordinator_start           {"agent": str, "index": int, "total": int}   (sequential)
      coordinator_done            {"agent": str, "index": int, "output_len": int}  (sequential)
      coordinator_parallel_start  {"agents": [str], "total": int}
      coordinator_parallel_done   {"agent": str, "output_len": int}  (fires as each finishes)
    """
    from guild.agent import run_agent
    from guild.persistence import write_decision

    root = Path(project_dir)
    session_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    agents_config: dict = config.get("agents", {})
    settings: dict = config.get("settings", {})

    # --- Determine routing mode ---
    coordinator_cfg = config.get("coordinator", {})
    mode = coordinator_cfg.get("mode", "rules")
    coordinator_model = coordinator_cfg.get("model", "")

    # --- Select agents ---
    if mode == "llm" and not agent_override:
        if coordinator_model:
            try:
                coord_provider = make_provider(coordinator_model)
                agents_to_run = await _route_with_llm(task, config, coord_provider)
            except Exception:
                agents_to_run = route_task(task, config, agent_override)
        else:
            agents_to_run = route_task(task, config, agent_override)
    else:
        agents_to_run = route_task(task, config, agent_override)

    _emit(on_event, "coordinator_route", {"agents": agents_to_run, "mode": mode})

    # --- Dispatch: parallel or sequential ---
    parallel = settings.get("parallel", False) and len(agents_to_run) > 1
    merge_strategy = settings.get("merge_strategy", "last_writer")

    agent_outputs: dict[str, str] = {}
    total_input = 0
    total_output = 0
    any_partial = False

    if parallel:
        # Shared lock to serialise wiki writes across concurrent agents
        wiki_write_lock: asyncio.Lock = asyncio.Lock()

        _emit(on_event, "coordinator_parallel_start", {
            "agents": agents_to_run,
            "total": len(agents_to_run),
        })

        async def _run_one(agent_name: str) -> tuple[str, Any]:
            agent_cfg = agents_config.get(agent_name, {})
            model_str = agent_cfg.get("model", "")
            try:
                provider = make_provider(model_str)
            except (ValueError, ImportError) as exc:
                _emit(on_event, "error", {"message": f"Cannot create provider for {agent_name}: {exc}"})
                return agent_name, None

            result = await run_agent(
                project_dir=root,
                agent=agent_name,
                task=task,
                provider=provider,
                max_tool_rounds=max_tool_rounds,
                history_window=history_window,
                on_event=on_event,
                wiki_write_lock=wiki_write_lock,
                extra_tools=extra_tools,
            )
            _emit(on_event, "coordinator_parallel_done", {
                "agent": agent_name,
                "output_len": len(result.output),
            })
            return agent_name, result

        results = await asyncio.gather(*[_run_one(n) for n in agents_to_run])

        for agent_name, result in results:
            if result is None:
                agent_outputs[agent_name] = "[error: provider unavailable]"
                any_partial = True
            else:
                agent_outputs[agent_name] = result.output
                total_input += result.usage.input_tokens
                total_output += result.usage.output_tokens
                if result.partial:
                    any_partial = True

        final_output = await merge_outputs(
            agent_outputs=agent_outputs,
            agents_order=agents_to_run,
            strategy=merge_strategy,
            make_provider=make_provider,
            task=task,
            coordinator_model=coordinator_model,
        )

    else:
        # Sequential execution — each agent receives prior outputs as context
        for idx, agent_name in enumerate(agents_to_run):
            agent_cfg = agents_config.get(agent_name, {})
            model_str = agent_cfg.get("model", "")

            try:
                provider = make_provider(model_str)
            except (ValueError, ImportError) as exc:
                _emit(on_event, "error", {"message": f"Cannot create provider for {agent_name}: {exc}"})
                agent_outputs[agent_name] = f"[error: {exc}]"
                any_partial = True
                continue

            agent_task = _build_agent_task(task, agent_outputs)

            _emit(on_event, "coordinator_start", {
                "agent": agent_name,
                "index": idx,
                "total": len(agents_to_run),
            })

            result = await run_agent(
                project_dir=root,
                agent=agent_name,
                task=agent_task,
                provider=provider,
                max_tool_rounds=max_tool_rounds,
                history_window=history_window,
                on_event=on_event,
                extra_tools=extra_tools,
            )

            agent_outputs[agent_name] = result.output
            total_input += result.usage.input_tokens
            total_output += result.usage.output_tokens
            if result.partial:
                any_partial = True

            _emit(on_event, "coordinator_done", {
                "agent": agent_name,
                "index": idx,
                "output": result.output,
                "output_len": len(result.output),
            })

        final_output = agent_outputs.get(agents_to_run[-1], "") if agents_to_run else ""

    # --- Log decisions ---
    try:
        write_decision(
            project_dir=root,
            session_id=session_id,
            task=task,
            agents_used=agents_to_run,
            agent_outputs=agent_outputs,
        )
    except Exception:
        pass  # decisions are best-effort; never crash the run

    return CoordinatorResult(
        output=final_output,
        agents_used=agents_to_run,
        agent_outputs=agent_outputs,
        usage=TokenUsage(input_tokens=total_input, output_tokens=total_output),
        session_id=session_id,
        partial=any_partial,
    )


def _build_agent_task(original_task: str, prior_outputs: dict[str, str]) -> str:
    """Build the task string for the next agent, including prior outputs as context."""
    if not prior_outputs:
        return original_task

    parts = [original_task, ""]
    for agent_name, output in prior_outputs.items():
        parts.append(f"=== Output from {agent_name} ===")
        parts.append(output)
        parts.append("")

    return "\n".join(parts).rstrip()
