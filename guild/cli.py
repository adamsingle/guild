"""Guild CLI — all commands.

Entry point: python -m guild.cli <command> [args]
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
    if not path.exists():
        raise FileNotFoundError(f"guild.yaml not found at {path}")
    text = path.read_text(encoding="utf-8")
    return _parse_guild_yaml(text)


def _parse_guild_yaml(text: str) -> dict:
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
    if not lines:
        return {}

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


def _update_guild_yaml_add_agent(path: Path, agent_name: str, model: str,
                                  tools: list[str] | None = None) -> None:
    """Add an agent entry to guild.yaml."""
    text = path.read_text(encoding="utf-8")
    tools_line = f"\n    tools: [{', '.join(tools)}]" if tools else ""
    new_block = f"  {agent_name}:\n    model: {model}{tools_line}\n"
    if "agents:" in text:
        text = text + new_block
    else:
        text = text + f"\nagents:\n{new_block}"
    path.write_text(text, encoding="utf-8")


def _update_guild_yaml_remove_agent(path: Path, agent_name: str) -> None:
    """Remove an agent entry from guild.yaml."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    result = []
    skip = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        indent = len(line) - len(line.lstrip()) if stripped else 0
        # Detect start of agent block
        if stripped == f"{agent_name}:" and indent == 2:
            skip = True
            continue
        if skip:
            # Skip lines that are indented under this agent (indent > 2)
            if stripped and indent <= 2:
                skip = False
                result.append(line)
            # else skip
        else:
            result.append(line)
    path.write_text("".join(result), encoding="utf-8")


# ---------------------------------------------------------------------------
# Mock provider for --mock flag
# ---------------------------------------------------------------------------

class _MockProvider:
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
# Shared helpers
# ---------------------------------------------------------------------------

def _require_guild_yaml(project_dir: Path) -> dict | None:
    """Load guild.yaml or print error and return None."""
    yaml_path = project_dir / "guild.yaml"
    try:
        return load_guild_yaml(yaml_path)
    except FileNotFoundError:
        print("Error: guild.yaml not found. Run 'guild init' first.", file=sys.stderr)
        return None


def _make_verbose_handler(task: str):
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
# guild init
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()

    # Interactive wizard when no identifying flags are provided
    if not args.name and not args.agents:
        return _run_init_wizard(project_dir, args)

    name = args.name or "My Team"
    agents = [a.strip() for a in args.agents.split(",")] if args.agents else []
    model = args.model or "ollama/gemma4:26b"

    return _do_init(project_dir, name=name, agents=agents, model=model)


def _run_init_wizard(project_dir: Path, args: argparse.Namespace) -> int:
    """Interactive init wizard — prompts user for team config."""
    model_default = args.model or "ollama/gemma4:26b"

    try:
        print("Guild setup wizard")
        print("------------------")
        name = input("Team name [My Team]: ").strip() or "My Team"
        agents_raw = input("Agent names (comma-separated) [assistant]: ").strip()
        agents = [a.strip() for a in agents_raw.split(",") if a.strip()] or ["assistant"]
        model = input(f"Default model [{model_default}]: ").strip() or model_default
    except EOFError:
        # Non-interactive: use defaults
        name = "My Team"
        agents = ["assistant"]
        model = model_default

    return _do_init(project_dir, name=name, agents=agents, model=model)


def _do_init(project_dir: Path, name: str, agents: list[str], model: str) -> int:
    from guild.persistence import init_project, write_team_md

    init_project(project_dir, agents=agents)

    yaml_path = project_dir / "guild.yaml"
    if not yaml_path.exists():
        _write_guild_yaml(yaml_path, name=name, agents=agents, model=model)
    else:
        print("guild.yaml already exists — skipping.")

    agents_config = {a: {"model": model} for a in agents} if agents else {"assistant": {"model": model}}
    write_team_md(project_dir, team_name=name, agents_config=agents_config)

    print(f"Guild initialized: {name}")
    if agents:
        print(f"Agents: {', '.join(agents)}")
    print(f"Model: {model}")
    print(f"Run: guild run \"<task>\"")
    return 0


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

    if args.agent and args.agent not in agents_config:
        print(f"Error: agent {args.agent!r} not found in guild.yaml", file=sys.stderr)
        return 1

    if args.mock:
        def make_provider(model_str: str):
            return _MockProvider()
    else:
        from guild.providers import get_provider
        def make_provider(model_str: str):
            return get_provider(model_str)

    from guild.persistence import init_project
    init_project(project_dir, agents=list(agents_config.keys()))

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


# ---------------------------------------------------------------------------
# guild status
# ---------------------------------------------------------------------------

def cmd_status(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    config = _require_guild_yaml(project_dir)
    if config is None:
        return 1

    team_name = config.get("name", "Unknown Team")
    agents_config = config.get("agents", {})

    # Last session info
    log_dir = project_dir / ".guild" / "log"
    session_logs = sorted(log_dir.glob("session-*.md")) if log_dir.exists() else []
    last_session = session_logs[-1] if session_logs else None

    if getattr(args, "json", False):
        data: dict[str, Any] = {
            "team": team_name,
            "agents": list(agents_config.keys()),
            "session_count": len(session_logs),
            "last_session": last_session.name if last_session else None,
        }
        print(json.dumps(data, indent=2))
        return 0

    print(f"Team: {team_name}")
    print(f"Agents ({len(agents_config)}):")
    for agent_name, agent_cfg in agents_config.items():
        model = agent_cfg.get("model", "unknown") if isinstance(agent_cfg, dict) else "unknown"
        print(f"  {agent_name}  [{model}]")

    print()
    if last_session:
        print(f"Last session: {last_session.stem}")
        # Show first few lines of session log
        try:
            text = last_session.read_text(encoding="utf-8")
            enc = sys.stdout.encoding or "utf-8"
            for line in text.splitlines()[:6]:
                if line.strip():
                    safe = line.strip().encode(enc, errors="replace").decode(enc, errors="replace")
                    print(f"  {safe}")
        except OSError:
            pass
    else:
        print("No sessions run yet. Use: guild run \"<task>\"")

    print()
    print(f"Total sessions: {len(session_logs)}")
    return 0


# ---------------------------------------------------------------------------
# guild agent
# ---------------------------------------------------------------------------

def cmd_agent(args: argparse.Namespace) -> int:
    if args.agent_command == "add":
        return _cmd_agent_add(args)
    elif args.agent_command == "remove":
        return _cmd_agent_remove(args)
    elif args.agent_command == "show":
        return _cmd_agent_show(args)
    else:
        print("Usage: guild agent <add|remove|show> ...", file=sys.stderr)
        return 1


def _cmd_agent_add(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    config = _require_guild_yaml(project_dir)
    if config is None:
        return 1

    agent_name = args.agent_name
    model = args.model or config.get("coordinator", {}).get("model", "ollama/gemma4:26b")
    tools = [t.strip() for t in args.tools.split(",")] if getattr(args, "tools", None) else None

    # Create charter file
    from guild.persistence import init_project, _CHARTER_TEMPLATE
    agents_dir = project_dir / ".guild" / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    charter_path = agents_dir / f"{agent_name}.charter.md"
    if not charter_path.exists():
        charter_path.write_text(
            _CHARTER_TEMPLATE.format(name=agent_name.capitalize()),
            encoding="utf-8",
        )

    # Create history stub
    history_path = agents_dir / f"{agent_name}.history.md"
    if not history_path.exists():
        history_path.write_text("", encoding="utf-8")

    # Update guild.yaml
    yaml_path = project_dir / "guild.yaml"
    _update_guild_yaml_add_agent(yaml_path, agent_name, model, tools)

    print(f"Agent '{agent_name}' added with model {model}.")
    print(f"Charter: {charter_path}")
    return 0


def _cmd_agent_remove(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    config = _require_guild_yaml(project_dir)
    if config is None:
        return 1

    agent_name = args.agent_name
    agents_config = config.get("agents", {})
    if agent_name not in agents_config:
        print(f"Error: agent '{agent_name}' not found in guild.yaml.", file=sys.stderr)
        return 1

    agents_dir = project_dir / ".guild" / "agents"
    archive_dir = project_dir / ".guild" / "archive"
    archive_dir.mkdir(parents=True, exist_ok=True)

    # Archive charter and history
    for suffix in ("charter.md", "history.md", "history.archive.md"):
        src = agents_dir / f"{agent_name}.{suffix}"
        if src.exists():
            dst = archive_dir / f"{agent_name}.{suffix}"
            src.rename(dst)

    # Remove from guild.yaml
    yaml_path = project_dir / "guild.yaml"
    _update_guild_yaml_remove_agent(yaml_path, agent_name)

    print(f"Agent '{agent_name}' removed. Files archived to .guild/archive/.")
    return 0


def _cmd_agent_show(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    config = _require_guild_yaml(project_dir)
    if config is None:
        return 1

    agent_name = args.agent_name
    agents_dir = project_dir / ".guild" / "agents"
    charter_path = agents_dir / f"{agent_name}.charter.md"

    if not charter_path.exists():
        print(f"Error: agent '{agent_name}' not found.", file=sys.stderr)
        return 1

    print(f"=== Agent: {agent_name} ===\n")
    print(charter_path.read_text(encoding="utf-8"))

    history_path = agents_dir / f"{agent_name}.history.md"
    if history_path.exists():
        text = history_path.read_text(encoding="utf-8").strip()
        if text:
            print("\n=== Recent History ===\n")
            # Show last 500 chars of history
            print(text[-500:] if len(text) > 500 else text)
        else:
            print("\n(No history yet.)")

    return 0


# ---------------------------------------------------------------------------
# guild log
# ---------------------------------------------------------------------------

def cmd_log(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    config = _require_guild_yaml(project_dir)
    if config is None:
        return 1

    log_dir = project_dir / ".guild" / "log"
    if not log_dir.exists():
        print("No session logs found.")
        return 0

    n = getattr(args, "n", 5) or 5
    agent_filter = getattr(args, "agent", None)

    logs = sorted(log_dir.glob("session-*.md"), reverse=True)

    if not logs:
        print("No session logs found.")
        return 0

    shown = 0
    for log_path in logs:
        if shown >= n:
            break
        try:
            text = log_path.read_text(encoding="utf-8")
        except OSError:
            continue

        if agent_filter and agent_filter not in text:
            continue

        print(f"--- {log_path.name} ---")
        # Print first 20 lines of each log
        for line in text.splitlines()[:20]:
            safe = line.encode(sys.stdout.encoding or "utf-8", errors="replace").decode(sys.stdout.encoding or "utf-8", errors="replace")
            print(safe)
        print()
        shown += 1

    if shown == 0:
        print("No matching session logs found.")

    return 0


# ---------------------------------------------------------------------------
# guild decisions
# ---------------------------------------------------------------------------

def cmd_decisions(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    config = _require_guild_yaml(project_dir)
    if config is None:
        return 1

    decisions_path = project_dir / ".guild" / "shared" / "decisions.md"
    if not decisions_path.exists():
        print("No decisions recorded yet.")
        return 0

    text = decisions_path.read_text(encoding="utf-8").strip()
    if not text:
        print("No decisions recorded yet.")
        return 0

    n = getattr(args, "n", None) or 10
    # Split into entries by "## " header
    import re
    entries = re.split(r"(?=\n## )", "\n" + text)
    entries = [e.strip() for e in entries if e.strip()]

    recent = entries[-n:]
    for entry in recent:
        print(entry)
        print()

    return 0


# ---------------------------------------------------------------------------
# guild doctor
# ---------------------------------------------------------------------------

def cmd_doctor(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    issues: list[str] = []
    repairs: list[str] = []

    # Check guild.yaml
    yaml_path = project_dir / "guild.yaml"
    if not yaml_path.exists():
        print("ERROR: guild.yaml not found. Run 'guild init' first.", file=sys.stderr)
        return 1

    config = load_guild_yaml(yaml_path)
    print(f"OK  guild.yaml  (team: {config.get('name', '?')})")

    # Check .guild/ directory structure
    guild_dir = project_dir / ".guild"
    for subdir in ("agents", "shared", "log"):
        p = guild_dir / subdir
        if not p.exists():
            issues.append(f"Missing .guild/{subdir}/")
            p.mkdir(parents=True, exist_ok=True)
            repairs.append(f"Created .guild/{subdir}/")
        else:
            print(f"OK  .guild/{subdir}/")

    # Check wiki/ structure
    wiki_dir = project_dir / "wiki"
    if not wiki_dir.exists():
        issues.append("Missing wiki/ directory")
        wiki_dir.mkdir(exist_ok=True)
        repairs.append("Created wiki/")
    else:
        print("OK  wiki/")

    # Check wiki/index.json
    index_path = wiki_dir / "index.json"
    if not index_path.exists():
        issues.append("Missing wiki/index.json")
        from guild.persistence import rebuild_wiki_index
        rebuild_wiki_index(project_dir)
        repairs.append("Rebuilt wiki/index.json from front matter scan")
        print("REPAIRED  wiki/index.json (rebuilt from front matter)")
    else:
        # Validate JSON
        try:
            data = json.loads(index_path.read_text(encoding="utf-8"))
            if "pages" not in data:
                raise ValueError("missing 'pages' key")
            print(f"OK  wiki/index.json  ({len(data['pages'])} pages)")
        except (json.JSONDecodeError, ValueError) as exc:
            issues.append(f"Corrupt wiki/index.json: {exc}")
            from guild.persistence import rebuild_wiki_index
            rebuild_wiki_index(project_dir)
            repairs.append("Rebuilt wiki/index.json")
            print("REPAIRED  wiki/index.json (was corrupt, rebuilt)")

    # Check agent charters
    agents_config = config.get("agents", {})
    agents_dir = guild_dir / "agents"
    for agent_name in agents_config:
        charter = agents_dir / f"{agent_name}.charter.md"
        if charter.exists():
            print(f"OK  agent:{agent_name}  (charter present)")
        else:
            issues.append(f"Missing charter for agent '{agent_name}'")
            print(f"WARN  agent:{agent_name}  (no charter.md)")

    # Summary
    print()
    if issues:
        print(f"Found {len(issues)} issue(s):")
        for issue in issues:
            print(f"  - {issue}")
        if repairs:
            print(f"Repaired {len(repairs)}:")
            for r in repairs:
                print(f"  + {r}")
    else:
        print("All checks passed.")

    return 0


# ---------------------------------------------------------------------------
# guild export / guild import
# ---------------------------------------------------------------------------

def cmd_export(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    config = _require_guild_yaml(project_dir)
    if config is None:
        return 1

    snapshot: dict[str, Any] = {
        "guild_version": "0.1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "guild_yaml": (project_dir / "guild.yaml").read_text(encoding="utf-8"),
        "agents": {},
        "wiki": {"pages": []},
        "shared": {},
    }

    # Export agent files
    agents_dir = project_dir / ".guild" / "agents"
    if agents_dir.exists():
        for f in agents_dir.glob("*.md"):
            try:
                snapshot["agents"][f.name] = f.read_text(encoding="utf-8")
            except OSError:
                pass

    # Export wiki pages
    wiki_dir = project_dir / "wiki"
    if wiki_dir.exists():
        for md_file in wiki_dir.rglob("*.md"):
            rel = str(md_file.relative_to(wiki_dir))
            try:
                snapshot["wiki"]["pages"].append({
                    "path": rel,
                    "content": md_file.read_text(encoding="utf-8"),
                })
            except OSError:
                pass
        index_path = wiki_dir / "index.json"
        if index_path.exists():
            try:
                snapshot["wiki"]["index"] = json.loads(index_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass

    # Export shared files
    shared_dir = project_dir / ".guild" / "shared"
    if shared_dir.exists():
        for f in shared_dir.glob("*.md"):
            try:
                snapshot["shared"][f.name] = f.read_text(encoding="utf-8")
            except OSError:
                pass

    out_json = json.dumps(snapshot, indent=2, ensure_ascii=False)

    output_arg = getattr(args, "output", None)
    if output_arg:
        Path(output_arg).write_text(out_json, encoding="utf-8")
        print(f"Exported to {output_arg}")
    else:
        print(out_json)

    return 0


def cmd_import(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    snapshot_path = Path(args.file)

    if not snapshot_path.exists():
        print(f"Error: file not found: {snapshot_path}", file=sys.stderr)
        return 1

    try:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        print(f"Error reading snapshot: {exc}", file=sys.stderr)
        return 1

    # Restore guild.yaml
    guild_yaml_content = snapshot.get("guild_yaml", "")
    if guild_yaml_content:
        (project_dir / "guild.yaml").write_text(guild_yaml_content, encoding="utf-8")
        print("Restored guild.yaml")

    # Restore agent files
    agents_dir = project_dir / ".guild" / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    for fname, content in snapshot.get("agents", {}).items():
        (agents_dir / fname).write_text(content, encoding="utf-8")
    if snapshot.get("agents"):
        print(f"Restored {len(snapshot['agents'])} agent file(s)")

    # Restore wiki
    wiki_data = snapshot.get("wiki", {})
    wiki_dir = project_dir / "wiki"
    for page in wiki_data.get("pages", []):
        page_path = wiki_dir / page["path"]
        page_path.parent.mkdir(parents=True, exist_ok=True)
        page_path.write_text(page["content"], encoding="utf-8")
    if wiki_data.get("pages"):
        print(f"Restored {len(wiki_data['pages'])} wiki page(s)")

    if "index" in wiki_data:
        index_path = wiki_dir / "index.json"
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(json.dumps(wiki_data["index"], indent=2), encoding="utf-8")

    # Restore shared files
    shared_dir = project_dir / ".guild" / "shared"
    shared_dir.mkdir(parents=True, exist_ok=True)
    for fname, content in snapshot.get("shared", {}).items():
        (shared_dir / fname).write_text(content, encoding="utf-8")
    if snapshot.get("shared"):
        print(f"Restored {len(snapshot['shared'])} shared file(s)")

    # Ensure full directory scaffold
    from guild.persistence import init_project
    config = load_guild_yaml(project_dir / "guild.yaml")
    agents = list(config.get("agents", {}).keys())
    init_project(project_dir, agents=agents)

    print("Import complete.")
    return 0


# ---------------------------------------------------------------------------
# guild chat
# ---------------------------------------------------------------------------

def cmd_chat(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()

    try:
        config = load_guild_yaml(project_dir / "guild.yaml")
    except FileNotFoundError:
        print("Error: guild.yaml not found. Run 'guild init' first.", file=sys.stderr)
        return 1

    agents_config = config.get("agents", {})
    if not agents_config:
        print("Error: no agents defined in guild.yaml", file=sys.stderr)
        return 1

    if args.mock:
        def make_provider(model_str: str):
            return _MockProvider()
    else:
        from guild.providers import get_provider
        def make_provider(model_str: str):
            return get_provider(model_str)

    from guild.persistence import init_project
    init_project(project_dir, agents=list(agents_config.keys()))

    from guild.coordinator import run_team
    settings = config.get("settings", {})
    max_tool_rounds = int(settings.get("max_tool_rounds", 20) or 20)
    history_window = int(settings.get("history_window", 20) or 20)

    team_name = config.get("name", "Guild")
    print(f"Guild chat — {team_name}")
    print("Type 'quit' or 'exit' to end the session.\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSession ended.")
            break

        if not user_input:
            continue

        if user_input.lower() in ("quit", "exit"):
            print("Session ended.")
            break

        on_event = _make_verbose_handler(user_input) if args.verbose else None

        try:
            result = asyncio.run(
                run_team(
                    project_dir=project_dir,
                    task=user_input,
                    config=config,
                    make_provider=make_provider,
                    agent_override=None,
                    max_tool_rounds=max_tool_rounds,
                    history_window=history_window,
                    on_event=on_event,
                )
            )
            print(f"\n{result.output}\n")
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)

    return 0


# ---------------------------------------------------------------------------
# guild create — LLM-assisted team creation
# ---------------------------------------------------------------------------

_CREATE_PROMPT = """\
You are a team architect for Guild, a multi-agent AI orchestration framework.

A user wants to create a team of AI agents. Based on their description, \
generate a complete team configuration.

User description: "{description}"

Respond with ONLY valid JSON — no markdown fences, no explanation, nothing else.

Required format:
{{
  "name": "Team Name",
  "coordinator_model": "{model}",
  "agents": [
    {{
      "name": "agent_name",
      "model": "{model}",
      "routing_keywords": ["keyword1", "keyword2", "keyword3"],
      "charter": "# Agent Name\\n\\n## Role\\nOne sentence.\\n\\n## Responsibilities\\n- bullet\\n\\n## Constraints\\n- bullet\\n\\n## Memory Protocol\\nWrite knowledge to the wiki. Write process to history. Use write_wiki_page immediately when you discover something meaningful.\\n\\n## Tools\\nWhich tools this agent uses and when."
    }}
  ]
}}

Rules:
- 2-4 agents with distinct, complementary roles
- Agent names: lowercase single words (researcher, analyst, writer, editor, etc.)
- Each agent's routing_keywords must be unique — no keyword shared across agents
- Routing keywords should be common English words that indicate the type of task
- Charter must follow the exact template structure shown above
- Use the model "{model}" for all agents
"""


def _extract_json_config(text: str) -> dict:
    """Extract and validate a team config JSON object from LLM output."""
    import re as _re

    text = text.strip()

    # Strip markdown code fences
    fence = _re.match(r"^```[a-z]*\n(.*)\n```$", text, _re.DOTALL)
    if fence:
        text = fence.group(1).strip()

    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Extract first {...} block from surrounding prose
    match = _re.search(r"\{.*\}", text, _re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    raise ValueError(f"Could not extract valid JSON from LLM response: {text[:300]}")


def _mock_team_config(model: str) -> dict:
    """Return a fixed team config for --mock mode."""
    return {
        "name": "Research Team",
        "coordinator_model": model,
        "agents": [
            {
                "name": "researcher",
                "model": model,
                "routing_keywords": ["research", "find", "search", "look up", "investigate"],
                "charter": (
                    "# Researcher\n\n"
                    "## Role\n"
                    "Research topics and gather information from available sources.\n\n"
                    "## Responsibilities\n"
                    "- Search for relevant information using web_search\n"
                    "- Read source documents with read_file\n"
                    "- Write findings to wiki using write_wiki_page\n\n"
                    "## Constraints\n"
                    "- Do not synthesise or editorialize — record facts\n"
                    "- Do not write summaries (that is the writer's job)\n\n"
                    "## Memory Protocol\n"
                    "Write knowledge to the wiki. Write process to history. "
                    "Use write_wiki_page immediately when you discover something meaningful.\n\n"
                    "## Tools\n"
                    "Use web_search to find information, write_wiki_page to record findings, "
                    "query_wiki to avoid duplicating existing entries."
                ),
            },
            {
                "name": "writer",
                "model": model,
                "routing_keywords": ["write", "summarise", "summarize", "draft", "compose", "report"],
                "charter": (
                    "# Writer\n\n"
                    "## Role\n"
                    "Synthesise research into clear, well-structured written outputs.\n\n"
                    "## Responsibilities\n"
                    "- Query the wiki for relevant findings with query_wiki\n"
                    "- Write summaries and reports using write_wiki_page\n"
                    "- Ensure outputs are accessible and clearly structured\n\n"
                    "## Constraints\n"
                    "- Do not conduct original research (use the wiki)\n"
                    "- Do not make claims that aren't supported by wiki content\n\n"
                    "## Memory Protocol\n"
                    "Write knowledge to the wiki. Write process to history. "
                    "Use write_wiki_page immediately when you produce a meaningful output.\n\n"
                    "## Tools\n"
                    "Use query_wiki to retrieve research, write_wiki_page to publish summaries."
                ),
            },
        ],
    }


async def _generate_team_config(description: str, model: str) -> dict:
    """Call the LLM to generate a team configuration from a natural language description."""
    from guild.providers import get_provider, Message

    provider = get_provider(model)
    prompt = _CREATE_PROMPT.format(description=description, model=model)
    messages = [Message(role="user", content=prompt)]

    response = await provider.chat(messages, tools=None, temperature=0.7, max_tokens=4096)
    return _extract_json_config(response.content)


def _write_generated_guild_yaml(project_dir: Path, config: dict) -> None:
    """Write guild.yaml from a generated team config dict."""
    name = config["name"]
    coordinator_model = config.get("coordinator_model", config["agents"][0]["model"])
    agents = config["agents"]

    routing_lines = ""
    for agent in agents:
        keywords = agent.get("routing_keywords", [])
        if keywords:
            kw_list = ", ".join(f'"{k}"' for k in keywords)
            routing_lines += f"    {agent['name']}: [{kw_list}]\n"

    agents_block = ""
    for agent in agents:
        agents_block += f"  {agent['name']}:\n    model: {agent['model']}\n"

    content = (
        f"name: {name}\n"
        f"\ncoordinator:\n"
        f"  model: {coordinator_model}\n"
        f"  mode: rules\n"
        f"  routing:\n"
        f"{routing_lines}"
        f"\nagents:\n"
        f"{agents_block}"
        f"\nsettings:\n"
        f"  max_tool_rounds: 20\n"
        f"  history_window: 20\n"
    )
    (project_dir / "guild.yaml").write_text(content, encoding="utf-8")


def cmd_create(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()

    if (project_dir / "guild.yaml").exists():
        print("Error: guild.yaml already exists. Delete it or choose a different directory.", file=sys.stderr)
        return 1

    description = args.description
    model = args.model or "ollama/gemma4:26b"

    print(f"Generating team for: {description!r}")
    print(f"Model: {model}")

    if args.mock:
        config = _mock_team_config(model)
    else:
        try:
            config = asyncio.run(_generate_team_config(description, model))
        except Exception as exc:
            print(f"Error generating team config: {exc}", file=sys.stderr)
            return 1

    _write_generated_guild_yaml(project_dir, config)

    from guild.persistence import init_project, write_team_md, _CHARTER_TEMPLATE
    agent_names = [a["name"] for a in config["agents"]]
    init_project(project_dir, agents=agent_names)

    agents_dir = project_dir / ".guild" / "agents"
    for agent in config["agents"]:
        charter_path = agents_dir / f"{agent['name']}.charter.md"
        charter_path.write_text(agent["charter"], encoding="utf-8")

    agents_config = {a["name"]: {"model": a["model"]} for a in config["agents"]}
    write_team_md(project_dir, team_name=config["name"], agents_config=agents_config)

    print(f"\nCreated team: {config['name']}")
    print(f"Agents: {', '.join(agent_names)}")
    print()
    print("Next steps:")
    print(f"  guild run \"<task>\"")
    print(f"  guild agent show <name>  # review generated charters")
    return 0


# ---------------------------------------------------------------------------
# guild index
# ---------------------------------------------------------------------------

def cmd_index(args: argparse.Namespace) -> int:
    if args.rebuild:
        from guild.persistence import rebuild_wiki_index
        rebuild_wiki_index(Path.cwd())
        print("wiki/index.json rebuilt from front matter scan.")
        return 0
    print("Usage: guild index --rebuild", file=sys.stderr)
    return 1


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
    p_init = sub.add_parser("init", help="Scaffold a new guild. Runs wizard if no flags given.")
    p_init.add_argument("--name", help="Team name")
    p_init.add_argument("--agents", help="Comma-separated list of agent names")
    p_init.add_argument("--model", help="Default model (provider/model)")

    # guild run
    p_run = sub.add_parser("run", help="Run a one-shot task.")
    p_run.add_argument("task", help="Task description")
    p_run.add_argument("--agent", help="Force routing to a specific agent")
    p_run.add_argument("--verbose", action="store_true", help="Show tool calls in real time")
    p_run.add_argument("--mock", action="store_true", help="Use mock provider (no real LLM calls)")

    # guild chat
    p_chat = sub.add_parser("chat", help="Interactive session.")
    p_chat.add_argument("--mock", action="store_true", help="Use mock provider")
    p_chat.add_argument("--verbose", action="store_true", help="Show tool calls in real time")

    # guild status
    p_status = sub.add_parser("status", help="Show team roster and last session summary.")
    p_status.add_argument("--json", action="store_true", dest="json", help="Output as JSON")

    # guild agent
    p_agent = sub.add_parser("agent", help="Manage agents.")
    agent_sub = p_agent.add_subparsers(dest="agent_command")

    p_agent_add = agent_sub.add_parser("add", help="Add a new agent.")
    p_agent_add.add_argument("agent_name", help="Agent name")
    p_agent_add.add_argument("--model", help="Model (provider/model)")
    p_agent_add.add_argument("--tools", help="Comma-separated tool list")

    p_agent_rm = agent_sub.add_parser("remove", help="Remove an agent (archives files).")
    p_agent_rm.add_argument("agent_name", help="Agent name")

    p_agent_show = agent_sub.add_parser("show", help="Show agent charter and history.")
    p_agent_show.add_argument("agent_name", help="Agent name")

    # guild log
    p_log = sub.add_parser("log", help="Show recent session logs.")
    p_log.add_argument("--n", type=int, default=5, help="Number of sessions to show (default: 5)")
    p_log.add_argument("--agent", help="Filter by agent name")

    # guild decisions
    p_dec = sub.add_parser("decisions", help="Show recent entries from shared/decisions.md.")
    p_dec.add_argument("--n", type=int, default=10, help="Number of entries to show (default: 10)")

    # guild doctor
    sub.add_parser("doctor", help="Validate setup and repair index drift.")

    # guild export
    p_export = sub.add_parser("export", help="Export team state to a JSON snapshot.")
    p_export.add_argument("--output", help="Output file path (default: stdout)")

    # guild import
    p_import = sub.add_parser("import", help="Import team state from a JSON snapshot.")
    p_import.add_argument("file", help="Path to snapshot JSON file")

    # guild index
    p_index = sub.add_parser("index", help="Manage wiki index.")
    p_index.add_argument("--rebuild", action="store_true", help="Rebuild index from front matter")

    # guild create
    p_create = sub.add_parser(
        "create",
        help="Generate a team from a natural language description using an LLM.",
    )
    p_create.add_argument("description", help="What the team should do")
    p_create.add_argument("--model", help="Model to use for generation and agents (provider/model)")
    p_create.add_argument("--mock", action="store_true", help="Use mock config (no real LLM call)")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    dispatch = {
        "init": cmd_init,
        "run": cmd_run,
        "chat": cmd_chat,
        "status": cmd_status,
        "agent": cmd_agent,
        "log": cmd_log,
        "decisions": cmd_decisions,
        "doctor": cmd_doctor,
        "export": cmd_export,
        "import": cmd_import,
        "index": cmd_index,
        "create": cmd_create,
    }

    if args.command in dispatch:
        sys.exit(dispatch[args.command](args))
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
