"""Persistence layer — all file I/O for Guild agent state.

Responsibilities:
  - init_project: scaffold wiki/ and .guild/ directory trees
  - rebuild_wiki_index: reconstruct wiki/index.json from front matter
  - write_session_history: append process notes with rolling window + archive
  - load_agent_context: assemble AgentContext for an agent before a task

No LLM calls are made here. No tool calls either — wiki writes go through
guild.tools so the index contract is always enforced.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from guild.tools import _atomic_write, _load_index, _strip_front_matter, TYPE_DIRS


# ---------------------------------------------------------------------------
# AgentContext dataclass
# ---------------------------------------------------------------------------

@dataclass
class AgentContext:
    charter: str
    wiki_pages: list[dict]
    recent_history: str
    shared_context: str
    task: str = ""
    team_context: str = ""


# ---------------------------------------------------------------------------
# Charter template
# ---------------------------------------------------------------------------

_CHARTER_TEMPLATE = """\
# {name}

## Role
{name} is a specialist agent. Update this section to describe the role.

## Responsibilities
- Analyse inputs relevant to the role
- Write knowledge discoveries to the wiki immediately using write_wiki_page
- Record process steps in history (not knowledge)

## Constraints
- Stay within the defined scope
- Do not write knowledge to history — the wiki is the knowledge store

## Voice & Style
Clear, concise, factual. Cite sources. Flag uncertainty.

## Memory Protocol

Write knowledge to the wiki. Write process to history.

When you discover something — a new entity, a confirmed finding, a revised
understanding — use write_wiki_page immediately. Do not wait until the end
of the session. Do not write project knowledge to your history.

Your history records what you did. The wiki records what you know.

## Tools
write_wiki_page, query_wiki, read_file, web_search
"""


# ---------------------------------------------------------------------------
# init_project
# ---------------------------------------------------------------------------

def init_project(
    project_dir: Path | str,
    agents: list[str] | None = None,
) -> None:
    """Scaffold wiki/ and .guild/ directory trees. Idempotent — safe to rerun."""
    root = Path(project_dir)

    # wiki/ tree
    wiki = root / "wiki"
    for subdir in TYPE_DIRS.values():
        (wiki / subdir).mkdir(parents=True, exist_ok=True)

    index_path = wiki / "index.json"
    if not index_path.exists():
        _atomic_write(index_path, json.dumps({"schema_version": "1", "pages": []}, indent=2))

    # .guild/ tree
    guild_dir = root / ".guild"
    (guild_dir / "shared").mkdir(parents=True, exist_ok=True)
    (guild_dir / "agents").mkdir(parents=True, exist_ok=True)
    (guild_dir / "log").mkdir(parents=True, exist_ok=True)

    for fname in ("decisions.md", "context.md"):
        p = guild_dir / "shared" / fname
        if not p.exists():
            p.write_text("", encoding="utf-8")

    # Agent charters
    for agent in (agents or []):
        charter_path = guild_dir / "agents" / f"{agent}.charter.md"
        if not charter_path.exists():
            charter_path.write_text(
                _CHARTER_TEMPLATE.format(name=agent.capitalize()),
                encoding="utf-8",
            )


# ---------------------------------------------------------------------------
# rebuild_wiki_index
# ---------------------------------------------------------------------------

def rebuild_wiki_index(project_dir: Path | str) -> None:
    """Reconstruct wiki/index.json from front matter in all wiki pages.

    Pure scan — no embeddings, no external tools. Always available as repair.
    """
    root = Path(project_dir)
    wiki = root / "wiki"
    index_path = wiki / "index.json"

    pages = []
    for type_name, type_dir_name in TYPE_DIRS.items():
        type_dir = wiki / type_dir_name
        if not type_dir.is_dir():
            continue
        for md_file in sorted(type_dir.glob("*.md")):
            entry = _parse_page_entry(md_file, type_name, type_dir_name)
            if entry:
                pages.append(entry)

    index = {"schema_version": "1", "pages": pages}
    _atomic_write(index_path, json.dumps(index, indent=2))


def _parse_page_entry(md_file: Path, type_name: str, type_dir_name: str) -> dict | None:
    """Parse front matter from a wiki page file and return an index entry."""
    try:
        text = md_file.read_text(encoding="utf-8")
    except OSError:
        return None

    if not text.startswith("---"):
        return None

    end = text.find("---", 3)
    if end == -1:
        return None

    front_matter_text = text[3:end].strip()
    meta = _parse_yaml_lite(front_matter_text)
    if not meta.get("title") or not meta.get("type"):
        return None

    slug = md_file.stem
    tags = meta.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.strip("[]").split(",") if t.strip()]

    related = meta.get("related", [])
    if isinstance(related, str):
        related = [r.strip() for r in related.strip("[]").split(",") if r.strip()]

    return {
        "slug": slug,
        "file": f"{type_dir_name}/{slug}.md",
        "title": meta["title"],
        "type": type_name,
        "tags": tags,
        "related": related,
        "status": meta.get("status", "unverified"),
        "confidence": meta.get("confidence", "speculative"),
        "first_seen": meta.get("first_seen", ""),
        "last_updated": meta.get("last_updated", ""),
    }


def _parse_yaml_lite(text: str) -> dict:
    """Minimal YAML-like key: value parser for front matter. No external deps."""
    result: dict[str, Any] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ": " in line:
            key, _, val = line.partition(": ")
            key = key.strip()
            val = val.strip()
            # Handle inline lists: [item1, item2]
            if val.startswith("[") and val.endswith("]"):
                inner = val[1:-1]
                if inner.strip():
                    items = [i.strip().strip('"').strip("'") for i in inner.split(",")]
                else:
                    items = []
                result[key] = items
            else:
                result[key] = val.strip('"').strip("'")
    return result


# ---------------------------------------------------------------------------
# write_session_history
# ---------------------------------------------------------------------------

def write_session_history(
    project_dir: Path | str,
    agent: str,
    session_id: str,
    entry: str,
    window: int = 20,
) -> None:
    """Append a process-only session entry to history.md.

    When the number of entries exceeds `window`, oldest are archived to
    .history.archive.md. Nothing is ever deleted.
    """
    root = Path(project_dir)
    agents_dir = root / ".guild" / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)

    history_path = agents_dir / f"{agent}.history.md"
    archive_path = agents_dir / f"{agent}.history.archive.md"

    # Format the new entry
    new_entry = f"\n## Session {session_id}\n{entry}\n"

    # Load existing history
    existing = history_path.read_text(encoding="utf-8") if history_path.exists() else ""
    combined = existing + new_entry

    # Count entries and archive if over window
    entries = _split_history_entries(combined)
    if len(entries) > window:
        to_archive = entries[:-window]
        to_keep = entries[-window:]
        # Append to archive
        archive_text = archive_path.read_text(encoding="utf-8") if archive_path.exists() else ""
        _atomic_write(archive_path, archive_text + "".join(to_archive))
        _atomic_write(history_path, "".join(to_keep))
    else:
        _atomic_write(history_path, combined)


def _split_history_entries(text: str) -> list[str]:
    """Split history text into individual session entry blocks."""
    pattern = re.compile(r"(?=\n## Session )")
    parts = pattern.split(text)
    return [p for p in parts if p.strip()]


def _get_recent_history(history_path: Path, window: int) -> str:
    """Return the last `window` session entries from a history file."""
    if not history_path.exists():
        return ""
    text = history_path.read_text(encoding="utf-8")
    entries = _split_history_entries(text)
    return "".join(entries[-window:]).strip()


# ---------------------------------------------------------------------------
# load_agent_context
# ---------------------------------------------------------------------------

def load_agent_context(
    project_dir: Path | str,
    agent: str,
    task: str,
    history_window: int = 20,
) -> AgentContext:
    """Assemble AgentContext from charter, wiki, history, and shared context.

    Wiki pages are filtered by relevance to the task (slug/tag matching).
    History is the last `history_window` sessions only.
    """
    root = Path(project_dir)
    agents_dir = root / ".guild" / "agents"

    # Charter
    charter_path = agents_dir / f"{agent}.charter.md"
    charter = charter_path.read_text(encoding="utf-8") if charter_path.exists() else ""

    # Shared context
    shared_path = root / ".guild" / "shared" / "context.md"
    shared_context = shared_path.read_text(encoding="utf-8") if shared_path.exists() else ""

    # Recent history
    history_path = agents_dir / f"{agent}.history.md"
    recent_history = _get_recent_history(history_path, window=history_window)

    # Relevant wiki pages
    wiki_pages = _load_relevant_wiki_pages(root / "wiki", task)

    # Team context
    team_context = _build_team_context(root, agent)

    return AgentContext(
        charter=charter,
        wiki_pages=wiki_pages,
        recent_history=recent_history,
        shared_context=shared_context,
        task=task,
        team_context=team_context,
    )


def _build_team_context(root: Path, current_agent: str) -> str:
    """Read .guild/team.md and return a short team-awareness blurb.

    Returns empty string if team.md does not exist (safe fallback).
    """
    team_path = root / ".guild" / "team.md"
    if not team_path.exists():
        return ""

    text = team_path.read_text(encoding="utf-8")

    # Extract team name from first # heading
    team_name = ""
    for line in text.splitlines():
        if line.startswith("# "):
            team_name = line[2:].strip()
            break

    # Extract agent names from the markdown table (skip header rows)
    agent_names: list[str] = []
    in_table = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("| Agent"):
            in_table = True
            continue
        if in_table and stripped.startswith("|---"):
            continue
        if in_table and stripped.startswith("|"):
            parts = [p.strip() for p in stripped.split("|")]
            # parts[0] is empty (before first |), parts[1] is agent name
            if len(parts) >= 2 and parts[1]:
                agent_names.append(parts[1])
        elif in_table:
            break

    if not team_name and not agent_names:
        return ""

    others = [n for n in agent_names if n.lower() != current_agent.lower()]
    others_str = ", ".join(others) if others else "none"

    lines = [
        f"## Team: {team_name}",
        f"You are {current_agent}. Other agents on this team: {others_str}.",
        f"Charter files: .guild/agents/{{name}}.charter.md",
        "Wiki: wiki/  (use query_wiki or read_file to access knowledge)",
        "Shared context: .guild/shared/context.md",
    ]
    return "\n".join(lines)


def _load_relevant_wiki_pages(wiki_dir: Path, task: str) -> list[dict]:
    """Load wiki pages relevant to the task using index-based filtering.

    Relevance: any slug, title word, or tag that appears in the task string.
    Falls back to high-confidence summaries + entities if no specific match.
    """
    index = _load_index(wiki_dir / "index.json")
    pages = index.get("pages", [])
    task_lower = task.lower()

    relevant = []
    for entry in pages:
        slug = entry.get("slug", "")
        title = entry.get("title", "")
        tags = entry.get("tags", [])

        # Match if slug, any title word, or any tag appears in task
        if (
            slug.lower() in task_lower
            or any(word.lower() in task_lower for word in title.split() if len(word) > 3)
            or any(tag.lower() in task_lower for tag in tags)
        ):
            page_path = wiki_dir / entry["file"]
            try:
                raw = page_path.read_text(encoding="utf-8")
                content = _strip_front_matter(raw).strip()
            except OSError:
                content = ""
            relevant.append({**entry, "content": content})

    # Fallback: if nothing matched, load high-confidence summaries
    if not relevant:
        for entry in pages:
            if entry.get("type") == "summary" and entry.get("confidence") in ("high", "medium"):
                page_path = wiki_dir / entry["file"]
                try:
                    raw = page_path.read_text(encoding="utf-8")
                    content = _strip_front_matter(raw).strip()
                except OSError:
                    content = ""
                relevant.append({**entry, "content": content})

    return relevant


# ---------------------------------------------------------------------------
# write_decision
# ---------------------------------------------------------------------------

def write_decision(
    project_dir: Path | str,
    session_id: str,
    task: str,
    agents_used: list[str],
    agent_outputs: dict[str, str],
) -> None:
    """Append a decision entry to .guild/shared/decisions.md."""
    root = Path(project_dir)
    decisions_path = root / ".guild" / "shared" / "decisions.md"
    decisions_path.parent.mkdir(parents=True, exist_ok=True)

    task_summary = task[:80] + "..." if len(task) > 80 else task
    lines = [f"\n## {session_id} — {task_summary}"]
    for agent in agents_used:
        output = agent_outputs.get(agent, "")
        word_count = len(output.split())
        lines.append(f"- Agent: {agent} | Output: {word_count} words")

    entry = "\n".join(lines) + "\n"
    existing = decisions_path.read_text(encoding="utf-8") if decisions_path.exists() else ""
    _atomic_write(decisions_path, existing + entry)


# ---------------------------------------------------------------------------
# write_team_md
# ---------------------------------------------------------------------------

def write_team_md(
    project_dir: Path | str,
    team_name: str,
    agents_config: dict,
) -> None:
    """Write .guild/team.md with the human-readable team roster."""
    import datetime as _dt
    root = Path(project_dir)
    team_path = root / ".guild" / "team.md"
    team_path.parent.mkdir(parents=True, exist_ok=True)

    date_str = _dt.date.today().isoformat()
    lines = [
        f"# {team_name}",
        "",
        f"Generated: {date_str}",
        "",
        "## Agents",
        "",
        "| Agent | Model | Tools |",
        "|-------|-------|-------|",
    ]
    for agent_name, cfg in agents_config.items():
        model = cfg.get("model", "—")
        tools = ", ".join(cfg.get("tools", ["write_wiki_page", "query_wiki", "read_file", "web_search"]))
        lines.append(f"| {agent_name} | {model} | {tools} |")

    _atomic_write(team_path, "\n".join(lines) + "\n")
