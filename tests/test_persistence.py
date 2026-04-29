"""Tests for guild.persistence — wiki scaffold, index rebuild, context assembly, history."""

import json
from pathlib import Path

import pytest

from guild.persistence import (
    AgentContext,
    init_project,
    load_agent_context,
    rebuild_wiki_index,
    write_session_history,
)
from guild.tools import write_wiki_page


# ---------------------------------------------------------------------------
# init_project
# ---------------------------------------------------------------------------

class TestInitProject:
    def test_creates_wiki_subdirectories(self, project_dir):
        init_project(project_dir)
        for sub in ("entities", "findings", "concepts", "timelines", "summaries"):
            assert (project_dir / "wiki" / sub).is_dir(), f"wiki/{sub} missing"

    def test_creates_wiki_index_json(self, project_dir):
        init_project(project_dir)
        index_path = project_dir / "wiki" / "index.json"
        assert index_path.exists()
        data = json.loads(index_path.read_text(encoding="utf-8"))
        assert data["schema_version"] == "1"
        assert data["pages"] == []

    def test_creates_guild_directory_tree(self, project_dir):
        init_project(project_dir)
        assert (project_dir / ".guild" / "shared").is_dir()
        assert (project_dir / ".guild" / "agents").is_dir()
        assert (project_dir / ".guild" / "log").is_dir()

    def test_creates_shared_files(self, project_dir):
        init_project(project_dir)
        assert (project_dir / ".guild" / "shared" / "decisions.md").exists()
        assert (project_dir / ".guild" / "shared" / "context.md").exists()

    def test_idempotent_on_rerun(self, project_dir):
        init_project(project_dir)
        # Write something to index so we can verify it's not wiped
        index_path = project_dir / "wiki" / "index.json"
        data = json.loads(index_path.read_text(encoding="utf-8"))
        data["pages"].append({"slug": "test"})
        index_path.write_text(json.dumps(data), encoding="utf-8")
        # Re-run init — must NOT wipe existing content
        init_project(project_dir)
        data2 = json.loads(index_path.read_text(encoding="utf-8"))
        assert any(p["slug"] == "test" for p in data2["pages"])

    def test_creates_agent_charter_when_specified(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        charter = project_dir / ".guild" / "agents" / "researcher.charter.md"
        assert charter.exists()
        text = charter.read_text(encoding="utf-8")
        assert "researcher" in text.lower()

    def test_charter_contains_memory_protocol(self, project_dir):
        init_project(project_dir, agents=["analyst"])
        charter = (project_dir / ".guild" / "agents" / "analyst.charter.md").read_text(encoding="utf-8")
        assert "wiki" in charter.lower()
        assert "history" in charter.lower()


# ---------------------------------------------------------------------------
# rebuild_wiki_index
# ---------------------------------------------------------------------------

class TestRebuildWikiIndex:
    def _write_raw_page(self, wiki_dir: Path, type_dir: str, slug: str, front_matter: str, body: str):
        page = wiki_dir / type_dir / f"{slug}.md"
        page.write_text(f"---\n{front_matter}\n---\n{body}\n", encoding="utf-8")

    def test_rebuilds_index_from_front_matter(self, project_dir):
        init_project(project_dir)
        wiki = project_dir / "wiki"
        self._write_raw_page(
            wiki, "entities", "org-alpha",
            "title: Org Alpha\ntype: entity\ntags: [finance]\nstatus: active\nconfidence: high\nfirst_seen: 2025-01-01\nlast_updated: 2025-01-01",
            "Body text.",
        )
        # Corrupt the index
        (wiki / "index.json").write_text(json.dumps({"schema_version": "1", "pages": []}), encoding="utf-8")
        rebuild_wiki_index(project_dir)
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        slugs = [p["slug"] for p in index["pages"]]
        assert "org-alpha" in slugs

    def test_rebuilt_index_has_correct_fields(self, project_dir):
        init_project(project_dir)
        wiki = project_dir / "wiki"
        self._write_raw_page(
            wiki, "entities", "org-alpha",
            "title: Org Alpha\ntype: entity\ntags: [finance, suspect]\nstatus: active\nconfidence: high\nfirst_seen: 2025-01-01\nlast_updated: 2025-03-15",
            "Body.",
        )
        rebuild_wiki_index(project_dir)
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        entry = next(p for p in index["pages"] if p["slug"] == "org-alpha")
        assert entry["title"] == "Org Alpha"
        assert entry["type"] == "entity"
        assert "finance" in entry["tags"]
        assert entry["status"] == "active"
        assert entry["first_seen"] == "2025-01-01"

    def test_rebuild_handles_multiple_types(self, project_dir):
        init_project(project_dir)
        wiki = project_dir / "wiki"
        self._write_raw_page(wiki, "entities", "person-a", "title: Person A\ntype: entity\ntags: []\nstatus: active\nconfidence: medium\nfirst_seen: 2025-01-01\nlast_updated: 2025-01-01", ".")
        self._write_raw_page(wiki, "findings", "finding-1", "title: Finding 1\ntype: finding\ntags: []\nstatus: active\nconfidence: high\nfirst_seen: 2025-01-01\nlast_updated: 2025-01-01", ".")
        self._write_raw_page(wiki, "concepts", "concept-x", "title: Concept X\ntype: concept\ntags: []\nstatus: active\nconfidence: low\nfirst_seen: 2025-01-01\nlast_updated: 2025-01-01", ".")
        rebuild_wiki_index(project_dir)
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        slugs = {p["slug"] for p in index["pages"]}
        assert slugs == {"person-a", "finding-1", "concept-x"}

    def test_rebuild_skips_files_without_front_matter(self, project_dir):
        init_project(project_dir)
        wiki = project_dir / "wiki"
        (wiki / "entities" / "no-frontmatter.md").write_text("Just body text.\n", encoding="utf-8")
        rebuild_wiki_index(project_dir)
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        slugs = [p["slug"] for p in index["pages"]]
        assert "no-frontmatter" not in slugs


# ---------------------------------------------------------------------------
# write_session_history
# ---------------------------------------------------------------------------

class TestWriteSessionHistory:
    def test_creates_history_file_if_missing(self, project_dir):
        init_project(project_dir)
        write_session_history(
            project_dir=project_dir,
            agent="researcher",
            session_id="20250429-100000",
            entry="Did some research.",
        )
        history = project_dir / ".guild" / "agents" / "researcher.history.md"
        assert history.exists()

    def test_history_contains_session_id_and_entry(self, project_dir):
        init_project(project_dir)
        write_session_history(
            project_dir=project_dir,
            agent="researcher",
            session_id="20250429-100000",
            entry="Investigated entity Alpha.",
        )
        text = (project_dir / ".guild" / "agents" / "researcher.history.md").read_text(encoding="utf-8")
        assert "20250429-100000" in text
        assert "Investigated entity Alpha." in text

    def test_multiple_sessions_appended(self, project_dir):
        init_project(project_dir)
        for i, sid in enumerate(["20250429-100000", "20250429-110000", "20250429-120000"]):
            write_session_history(project_dir=project_dir, agent="researcher", session_id=sid, entry=f"Entry {i}")
        text = (project_dir / ".guild" / "agents" / "researcher.history.md").read_text(encoding="utf-8")
        for sid in ["20250429-100000", "20250429-110000", "20250429-120000"]:
            assert sid in text

    def test_rolling_window_archives_old_entries(self, project_dir):
        init_project(project_dir)
        # Write 25 sessions with window=5 — oldest 20 should be archived
        for i in range(25):
            sid = f"20250101-{i:06d}"
            write_session_history(
                project_dir=project_dir,
                agent="researcher",
                session_id=sid,
                entry=f"Entry {i}",
                window=5,
            )
        history_text = (project_dir / ".guild" / "agents" / "researcher.history.md").read_text(encoding="utf-8")
        archive_path = project_dir / ".guild" / "agents" / "researcher.history.archive.md"
        # Active history should have at most 5 entries
        active_count = history_text.count("## Session")
        assert active_count <= 5
        # Archive must exist and contain older entries
        assert archive_path.exists()
        archive_text = archive_path.read_text(encoding="utf-8")
        assert "Entry 0" in archive_text

    def test_archived_entries_preserved_not_deleted(self, project_dir):
        init_project(project_dir)
        for i in range(25):
            write_session_history(
                project_dir=project_dir,
                agent="researcher",
                session_id=f"20250101-{i:06d}",
                entry=f"Session entry {i}",
                window=5,
            )
        archive_path = project_dir / ".guild" / "agents" / "researcher.history.archive.md"
        archive_text = archive_path.read_text(encoding="utf-8")
        # All 20 archived entries must be present
        for i in range(20):
            assert f"Session entry {i}" in archive_text


# ---------------------------------------------------------------------------
# load_agent_context
# ---------------------------------------------------------------------------

class TestLoadAgentContext:
    def _setup_agent(self, project_dir: Path, agent: str = "researcher") -> Path:
        init_project(project_dir, agents=[agent])
        return project_dir

    def test_returns_agent_context_object(self, project_dir):
        self._setup_agent(project_dir)
        ctx = load_agent_context(project_dir=project_dir, agent="researcher", task="test task")
        assert isinstance(ctx, AgentContext)

    def test_context_contains_charter(self, project_dir):
        self._setup_agent(project_dir)
        ctx = load_agent_context(project_dir=project_dir, agent="researcher", task="test task")
        assert ctx.charter
        assert len(ctx.charter) > 0

    def test_context_contains_shared_context(self, project_dir):
        self._setup_agent(project_dir)
        shared = project_dir / ".guild" / "shared" / "context.md"
        shared.write_text("Project fact: subject is Person A.", encoding="utf-8")
        ctx = load_agent_context(project_dir=project_dir, agent="researcher", task="test task")
        assert "Project fact" in ctx.shared_context

    def test_context_loads_relevant_wiki_pages(self, project_dir):
        self._setup_agent(project_dir)
        write_wiki_page(
            slug="person-alpha",
            type="entity",
            metadata={"title": "Person Alpha", "tags": ["person", "suspect"], "status": "active", "confidence": "high"},
            content="Person Alpha is a suspect.",
            wiki_dir=project_dir / "wiki",
        )
        ctx = load_agent_context(
            project_dir=project_dir, agent="researcher", task="investigate person-alpha"
        )
        slugs = [p["slug"] for p in ctx.wiki_pages]
        assert "person-alpha" in slugs

    def test_context_includes_page_content(self, project_dir):
        self._setup_agent(project_dir)
        write_wiki_page(
            slug="person-alpha",
            type="entity",
            metadata={"title": "Person Alpha", "tags": ["suspect"], "status": "active", "confidence": "high"},
            content="Unique content marker: XJ9.",
            wiki_dir=project_dir / "wiki",
        )
        ctx = load_agent_context(
            project_dir=project_dir, agent="researcher", task="investigate person-alpha"
        )
        all_content = " ".join(p.get("content", "") for p in ctx.wiki_pages)
        assert "Unique content marker: XJ9." in all_content

    def test_context_history_is_recent_only(self, project_dir):
        self._setup_agent(project_dir)
        # Write 5 sessions but only 3 recent should appear (window=3)
        for i in range(5):
            write_session_history(
                project_dir=project_dir,
                agent="researcher",
                session_id=f"2025010{i}-100000",
                entry=f"Entry {i}",
                window=20,
            )
        ctx = load_agent_context(
            project_dir=project_dir, agent="researcher", task="test", history_window=3
        )
        # Should contain last 3 entries
        assert "Entry 4" in ctx.recent_history
        assert "Entry 3" in ctx.recent_history
        assert "Entry 2" in ctx.recent_history
        # First two should not appear
        assert "Entry 0" not in ctx.recent_history
        assert "Entry 1" not in ctx.recent_history

    def test_empty_wiki_loads_context_without_error(self, project_dir):
        self._setup_agent(project_dir)
        ctx = load_agent_context(
            project_dir=project_dir, agent="researcher", task="anything"
        )
        assert ctx.wiki_pages == []
        assert ctx.recent_history == ""
