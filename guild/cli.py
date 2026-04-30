"""Guild CLI — guild init and guild run commands.

Entry point: python -m guild.cli <command> [args]

Only guild init and guild run are implemented in Milestone 1.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# guild.yaml parser (minimal YAML — no external deps)
# ---------------------------------------------------------------------------

def load_guild_yaml(path: Path) -> dict:
    """Parse guild.yaml using the stdlib-only YAML-lite parser.

    Raises FileNotFoundError if the file doesn't exist.
    """
    if not path.exists():
        raise FileNotFoundError(f"guild.yaml not found at {path}")
    text = path.read_text(encoding="utf-8")
    return _parse_guild_yaml(text)


def _parse_guild_yaml(text: str) -> dict:
    """Parse a subset of YAML sufficient for guild.yaml.

    Handles:
      - top-level key: value pairs
      - nested blocks (coordinator:, agents:, settings:)
      - two-level agent entries (agents: / <name>: / key: val)
    """
    lines = text.splitlines()
    result: dict[str, Any] = {}
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        indent = len(line) - len(line.lstrip())

        if indent == 0 and ":" in stripped:
            key, _, val = stripped.partition(":")
            key = key.strip()
            val = val.strip()

            if not val:
                # Start of a nested block — collect child lines
                block_lines = []
                i += 1
                while i < len(lines):
                    child_line = lines[i]
                    child_stripped = child_line.strip()
                    child_indent = len(child_line) - len(child_line.lstrip()) if child_stripped else 0
                    if child_stripped and child_indent == 0:
                        break
                    block_lines.append(child_line)
                    i += 1
                result[key] = _parse_nested_block(block_lines)
            else:
                result[key] = _coerce_value(val)
                i += 1
        else:
            i += 1

    return result


def _parse_nested_block(lines: list[str]) -> Any:
    """Parse a nested YAML block at one level of indentation."""
    if not lines:
        return {}

    # Determine the base indent of this block
    first_content = next((l for l in lines if l.strip()), None)
    if not first_content:
        return {}
    base_indent = len(first_content) - len(first_content.lstrip())

    result: dict[str, Any] = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        indent = len(line) - len(line.lstrip())
        if indent < base_indent:
            i += 1
            continue

        if indent == base_indent and ":" in stripped:
            key, _, val = stripped.partition(":")
            key = key.strip()
            val = val.strip()

            if not val:
                # Collect sub-block
                sub_lines = []
                i += 1
                while i < len(lines):
                    sub_line = lines[i]
                    sub_stripped = sub_line.strip()
                    sub_indent = len(sub_line) - len(sub_line.lstrip()) if sub_stripped else 0
                    if sub_stripped and sub_indent <= base_indent:
                        break
                    sub_lines.append(sub_line)
                    i += 1
                result[key] = _parse_nested_block(sub_lines)
            else:
                result[key] = _coerce_value(val)
                i += 1
        else:
            i += 1

    return result


def _coerce_value(val: str) -> Any:
    if val.lower() == "true":
        return True
    if val.lower() == "false":
        return False
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [item.strip().strip('"').strip("'") for item in inner.split(",") if item.strip()]
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        pass
    return val.strip('"').strip("'")


# ---------------------------------------------------------------------------
# Mock provider for --mock flag (no live API calls)
# ---------------------------------------------------------------------------

class _MockProvider:
    """A deterministic provider for testing guild run without a real LLM."""

    async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
        from guild.providers import ProviderResponse, TokenUsage
        task = next((m.content for m in reversed(messages) if m.role == "user"), "task")
        return ProviderResponse(
            content=f"[mock] Completed: {task}",
            tool_calls=[],
            finish_reason="stop",
            usage=TokenUsage(input_tokens=10, output_tokens=5),
            raw={},
        )


# ---------------------------------------------------------------------------
# guild init
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    name = args.name or "My Team"
    agents = [a.strip() for a in args.agents.split(",")] if args.agents else []
    model = args.model or "ollama/gemma4:26b"

    from guild.persistence import init_project, write_team_md
    init_project(project_dir, agents=agents)

    # Write guild.yaml (only if it doesn't exist)
    yaml_path = project_dir / "guild.yaml"
    if not yaml_path.exists():
        _write_guild_yaml(yaml_path, name=name, agents=agents, model=model)
    else:
        print(f"guild.yaml already exists — skipping.")

    # Write team.md with agent roster
    agents_config = {a: {"model": model} for a in agents} if agents else {"assistant": {"model": model}}
    write_team_md(project_dir, team_name=name, agents_config=agents_config)

    print(f"Guild initialized: {name}")
    if agents:
        print(f"Agents: {', '.join(agents)}")
    print(f"Model: {model}")
    print(f"Run: guild run \"<task>\"")
    return 0


def _write_guild_yaml(path: Path, name: str, agents: list[str], model: str) -> None:
    agents_block = ""
    for agent in agents:
        agents_block += f"  {agent}:\n    model: {model}\n"
    if not agents_block:
        agents_block = f"  assistant:\n    model: {model}\n"

    content = (
        f"name: {name}\n"
        f"\ncoordinator:\n"
        f"  model: {model}\n"
        f"  mode: rules\n"
        f"\nagents:\n"
        f"{agents_block}"
        f"\nsettings:\n"
        f"  max_tool_rounds: 20\n"
        f"  history_window: 20\n"
    )
    path.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# guild run
# ---------------------------------------------------------------------------

def cmd_run(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    yaml_path = project_dir / "guild.yaml"

    try:
        config = load_guild_yaml(yaml_path)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print("Run 'guild init' first.", file=sys.stderr)
        return 1

    agents_config = config.get("agents", {})
    if not agents_config:
        print("Error: no agents defined in guild.yaml", file=sys.stderr)
        return 1

    # Validate --agent override if supplied
    if args.agent and args.agent not in agents_config:
        print(f"Error: agent {args.agent!r} not found in guild.yaml", file=sys.stderr)
        return 1

    # Build provider factory
    if args.mock:
        def make_provider(model_str: str):
            return _MockProvider()
    else:
        from guild.providers import get_provider
        def make_provider(model_str: str):
            return get_provider(model_str)

    # Ensure project is initialised
    from guild.persistence import init_project
    init_project(project_dir, agents=list(agents_config.keys()))

    # Route through coordinator
    from guild.coordinator import run_team
    settings = config.get("settings", {})
    max_tool_rounds = settings.get("max_tool_rounds", 20)
    history_window = settings.get("history_window", 20)
    if isinstance(max_tool_rounds, dict):
        max_tool_rounds = 20
    if isinstance(history_window, dict):
        history_window = 20

    on_event = _make_verbose_handler(args.task) if args.verbose else None

    try:
        result = asyncio.run(
            run_team(
                project_dir=project_dir,
                task=args.task,
                config=config,
                make_provider=make_provider,
                agent_override=args.agent,
                max_tool_rounds=int(max_tool_rounds),
                history_window=int(history_window),
                on_event=on_event,
            )
        )
    except Exception as exc:
        print(f"Error running team: {exc}", file=sys.stderr)
        return 1

    print(result.output)

    if args.verbose:
        print(f"\n[guild] Session: {result.session_id}")
        print(f"[guild] Agents used: {', '.join(result.agents_used)}")
        print(f"[guild] Tokens: {result.usage.input_tokens} in / {result.usage.output_tokens} out")
    if result.partial:
        print("[guild] Warning: partial result — check session log.", file=sys.stderr)

    return 0


def _make_verbose_handler(task: str):
    """Return an on_event callback that prints live progress to stdout."""
    print(f"[guild] Task: {task}")
    print()

    def handle(event_type: str, data: dict) -> None:
        if event_type == "coordinator_route":
            agents = ", ".join(data["agents"])
            print(f"[guild] Routing ({data['mode']}): {agents}")
        elif event_type == "coordinator_start":
            idx = data["index"] + 1
            total = data["total"]
            print(f"\n[guild] Agent {idx}/{total}: {data['agent']}")
        elif event_type == "coordinator_done":
            print(f"[guild] Agent {data['agent']} done ({data['output_len']} chars)")
        elif event_type == "coordinator_parallel_start":
            agents = ", ".join(data["agents"])
            print(f"\n[guild] Parallel dispatch ({data['total']} agents): {agents}")
        elif event_type == "coordinator_parallel_done":
            print(f"[guild] ✓ {data['agent']} finished ({data['output_len']} chars)")
        elif event_type == "llm_call":
            print(f"[guild]   LLM call (round {data['round']}, {data['message_count']} messages)...")
        elif event_type == "llm_response":
            n_tools = data["tool_calls"]
            tokens = f"{data['input_tokens']}in/{data['output_tokens']}out"
            if n_tools:
                print(f"[guild]   LLM -> {n_tools} tool call(s)  [{tokens}]")
            else:
                preview = data["content"][:80].replace("\n", " ")
                print(f"[guild]   LLM -> \"{preview}{'...' if len(data['content']) > 80 else ''}\"  [{tokens}]")
        elif event_type == "tool_call":
            name = data["name"]
            slug = data["arguments"].get("slug", "")
            detail = f" slug={slug!r}" if slug else ""
            print(f"[guild]     -> {name}({detail.strip()})")
        elif event_type == "tool_result":
            result = data["result"][:100].replace("\n", " ")
            print(f"[guild]        {result}")
        elif event_type == "error":
            print(f"[guild] ERROR: {data['message']}", file=sys.stderr)

    return handle


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="guild",
        description="Provider-agnostic multi-agent orchestration.",
    )
    sub = parser.add_subparsers(dest="command")

    # guild init
    p_init = sub.add_parser("init", help="Scaffold a new guild in the current directory.")
    p_init.add_argument("--name", help="Team name")
    p_init.add_argument("--agents", help="Comma-separated list of agent names")
    p_init.add_argument("--model", help="Default model (provider/model)")

    # guild run
    p_run = sub.add_parser("run", help="Run a one-shot task.")
    p_run.add_argument("task", help="Task description")
    p_run.add_argument("--agent", help="Force routing to a specific agent")
    p_run.add_argument("--verbose", action="store_true", help="Show tool calls in real time")
    p_run.add_argument("--mock", action="store_true", help="Use mock provider (no real LLM calls)")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "init":
        sys.exit(cmd_init(args))
    elif args.command == "run":
        sys.exit(cmd_run(args))
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
