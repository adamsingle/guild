"""Tests for guild.tools — no live API calls, all file ops use tmp_path."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from guild.tools import (
    ToolError,
    append_file,
    list_files,
    query_wiki,
    read_file,
    search_files,
    web_search,
    write_file,
    write_wiki_page,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def init_wiki(project_dir: Path) -> Path:
    """Create a minimal wiki/ tree with an empty index."""
    wiki = project_dir / "wiki"
    for sub in ("entities", "findings", "concepts", "timelines", "summaries"):
        (wiki / sub).mkdir(parents=True)
    (wiki / "index.json").write_text(
        json.dumps({"schema_version": "1", "pages": []}), encoding="utf-8"
    )
    return wiki


VALID_METADATA = {
    "title": "Test Entity",
    "tags": ["test", "entity"],
    "status": "active",
    "confidence": "high",
}


# ---------------------------------------------------------------------------
# write_wiki_page
# ---------------------------------------------------------------------------

class TestWriteWikiPage:
    def test_creates_page_file(self, project_dir):
        wiki = init_wiki(project_dir)
        result = write_wiki_page(
            slug="test-entity",
            type="entity",
            metadata=VALID_METADATA,
            content="Body text here.",
            wiki_dir=wiki,
        )
        page = wiki / "entities" / "test-entity.md"
        assert page.exists()
        assert "test-entity.md written" in result

    def test_page_contains_front_matter_and_body(self, project_dir):
        wiki = init_wiki(project_dir)
        write_wiki_page(
            slug="test-entity",
            type="entity",
            metadata=VALID_METADATA,
            content="Body text here.",
            wiki_dir=wiki,
        )
        text = (wiki / "entities" / "test-entity.md").read_text(encoding="utf-8")
        assert "---" in text
        assert "title: Test Entity" in text
        assert "status: active" in text
        assert "Body text here." in text

    def test_updates_index_json(self, project_dir):
        wiki = init_wiki(project_dir)
        write_wiki_page(
            slug="test-entity",
            type="entity",
            metadata=VALID_METADATA,
            content="Body.",
            wiki_dir=wiki,
        )
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        slugs = [p["slug"] for p in index["pages"]]
        assert "test-entity" in slugs

    def test_index_entry_has_required_fields(self, project_dir):
        wiki = init_wiki(project_dir)
        write_wiki_page(
            slug="test-entity",
            type="entity",
            metadata=VALID_METADATA,
            content="Body.",
            wiki_dir=wiki,
        )
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        entry = index["pages"][0]
        assert entry["slug"] == "test-entity"
        assert entry["type"] == "entity"
        assert entry["title"] == "Test Entity"
        assert "tags" in entry
        assert "status" in entry
        assert "confidence" in entry
        assert "last_updated" in entry

    def test_overwrite_updates_existing_page_and_index(self, project_dir):
        wiki = init_wiki(project_dir)
        write_wiki_page(
            slug="test-entity",
            type="entity",
            metadata=VALID_METADATA,
            content="Original body.",
            wiki_dir=wiki,
        )
        new_meta = {**VALID_METADATA, "title": "Updated Entity"}
        write_wiki_page(
            slug="test-entity",
            type="entity",
            metadata=new_meta,
            content="Updated body.",
            wiki_dir=wiki,
        )
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        assert len([p for p in index["pages"] if p["slug"] == "test-entity"]) == 1
        entry = next(p for p in index["pages"] if p["slug"] == "test-entity")
        assert entry["title"] == "Updated Entity"
        text = (wiki / "entities" / "test-entity.md").read_text(encoding="utf-8")
        assert "Updated body." in text

    def test_auto_fills_missing_optional_fields(self, project_dir):
        wiki = init_wiki(project_dir)
        minimal_meta = {"title": "Minimal Entity"}
        write_wiki_page(
            slug="minimal",
            type="entity",
            metadata=minimal_meta,
            content="Body.",
            wiki_dir=wiki,
        )
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        entry = index["pages"][0]
        assert entry["status"] == "unverified"
        assert entry["confidence"] == "speculative"
        assert entry["tags"] == []

    def test_invalid_type_returns_error_dict(self, project_dir):
        wiki = init_wiki(project_dir)
        result = write_wiki_page(
            slug="bad",
            type="invalid_type",
            metadata=VALID_METADATA,
            content="Body.",
            wiki_dir=wiki,
        )
        assert isinstance(result, dict)
        assert result["error"] == "invalid_type"
        assert result["recoverable"] is True

    def test_invalid_status_returns_error_dict(self, project_dir):
        wiki = init_wiki(project_dir)
        result = write_wiki_page(
            slug="bad",
            type="entity",
            metadata={**VALID_METADATA, "status": "nonsense"},
            content="Body.",
            wiki_dir=wiki,
        )
        assert isinstance(result, dict)
        assert "error" in result
        assert result["recoverable"] is True

    def test_invalid_confidence_returns_error_dict(self, project_dir):
        wiki = init_wiki(project_dir)
        result = write_wiki_page(
            slug="bad",
            type="entity",
            metadata={**VALID_METADATA, "confidence": "very-sure"},
            content="Body.",
            wiki_dir=wiki,
        )
        assert isinstance(result, dict)
        assert "error" in result

    def test_path_traversal_in_slug_returns_error(self, project_dir):
        wiki = init_wiki(project_dir)
        result = write_wiki_page(
            slug="../../../etc/passwd",
            type="entity",
            metadata=VALID_METADATA,
            content="Bad.",
            wiki_dir=wiki,
        )
        assert isinstance(result, dict)
        assert result["error"] == "invalid_slug"

    def test_first_seen_auto_set_on_creation(self, project_dir):
        wiki = init_wiki(project_dir)
        write_wiki_page(
            slug="dated",
            type="entity",
            metadata=VALID_METADATA,
            content="Body.",
            wiki_dir=wiki,
        )
        index = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        entry = index["pages"][0]
        assert "first_seen" in entry
        import re
        assert re.match(r"\d{4}-\d{2}-\d{2}", entry["first_seen"])

    def test_first_seen_preserved_on_update(self, project_dir):
        wiki = init_wiki(project_dir)
        write_wiki_page(
            slug="dated",
            type="entity",
            metadata=VALID_METADATA,
            content="V1.",
            wiki_dir=wiki,
        )
        index1 = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        first_seen = next(p for p in index1["pages"] if p["slug"] == "dated")["first_seen"]

        write_wiki_page(
            slug="dated",
            type="entity",
            metadata={**VALID_METADATA, "title": "Updated"},
            content="V2.",
            wiki_dir=wiki,
        )
        index2 = json.loads((wiki / "index.json").read_text(encoding="utf-8"))
        entry = next(p for p in index2["pages"] if p["slug"] == "dated")
        assert entry["first_seen"] == first_seen


# ---------------------------------------------------------------------------
# query_wiki
# ---------------------------------------------------------------------------

class TestQueryWiki:
    def _write_pages(self, wiki: Path):
        write_wiki_page(
            slug="alpha",
            type="entity",
            metadata={"title": "Alpha", "tags": ["finance", "suspect"], "status": "active", "confidence": "high"},
            content="Alpha body.",
            wiki_dir=wiki,
        )
        write_wiki_page(
            slug="beta",
            type="finding",
            metadata={"title": "Beta", "tags": ["finance"], "status": "active", "confidence": "medium"},
            content="Beta body.",
            wiki_dir=wiki,
        )
        write_wiki_page(
            slug="gamma",
            type="concept",
            metadata={"title": "Gamma", "tags": ["legal"], "status": "archived", "confidence": "high"},
            content="Gamma body.",
            wiki_dir=wiki,
        )

    def test_returns_all_pages_with_no_filter(self, project_dir):
        wiki = init_wiki(project_dir)
        self._write_pages(wiki)
        results = query_wiki(wiki_dir=wiki)
        assert len(results) == 3

    def test_filter_by_type(self, project_dir):
        wiki = init_wiki(project_dir)
        self._write_pages(wiki)
        results = query_wiki(type="entity", wiki_dir=wiki)
        assert len(results) == 1
        assert results[0]["slug"] == "alpha"

    def test_filter_by_tag(self, project_dir):
        wiki = init_wiki(project_dir)
        self._write_pages(wiki)
        results = query_wiki(tags=["finance"], wiki_dir=wiki)
        assert len(results) == 2
        slugs = {r["slug"] for r in results}
        assert slugs == {"alpha", "beta"}

    def test_filter_by_status_excludes_archived(self, project_dir):
        wiki = init_wiki(project_dir)
        self._write_pages(wiki)
        results = query_wiki(status="active", wiki_dir=wiki)
        slugs = {r["slug"] for r in results}
        assert "gamma" not in slugs

    def test_filter_by_confidence(self, project_dir):
        wiki = init_wiki(project_dir)
        self._write_pages(wiki)
        results = query_wiki(confidence="high", wiki_dir=wiki)
        slugs = {r["slug"] for r in results}
        assert "beta" not in slugs

    def test_result_includes_content(self, project_dir):
        wiki = init_wiki(project_dir)
        self._write_pages(wiki)
        results = query_wiki(type="entity", wiki_dir=wiki)
        assert results[0]["content"] == "Alpha body."

    def test_full_text_search_in_content(self, project_dir):
        wiki = init_wiki(project_dir)
        self._write_pages(wiki)
        results = query_wiki(query="Beta body", wiki_dir=wiki)
        assert len(results) == 1
        assert results[0]["slug"] == "beta"

    def test_empty_wiki_returns_empty_list(self, project_dir):
        wiki = init_wiki(project_dir)
        results = query_wiki(wiki_dir=wiki)
        assert results == []


# ---------------------------------------------------------------------------
# read_file
# ---------------------------------------------------------------------------

class TestReadFile:
    def test_reads_existing_file(self, project_dir):
        f = project_dir / "hello.txt"
        f.write_text("Hello world", encoding="utf-8")
        result = read_file(str(f), project_root=project_dir)
        assert result == "Hello world"

    def test_missing_file_returns_error_dict(self, project_dir):
        result = read_file(str(project_dir / "missing.txt"), project_root=project_dir)
        assert isinstance(result, dict)
        assert result["error"] == "file_not_found"
        assert result["recoverable"] is True

    def test_path_traversal_blocked(self, project_dir):
        result = read_file("../../etc/passwd", project_root=project_dir)
        assert isinstance(result, dict)
        assert result["error"] == "path_outside_project"
        assert result["recoverable"] is False


# ---------------------------------------------------------------------------
# list_files
# ---------------------------------------------------------------------------

class TestListFiles:
    def test_lists_matching_files(self, project_dir):
        (project_dir / "a.md").write_text("a", encoding="utf-8")
        (project_dir / "b.md").write_text("b", encoding="utf-8")
        (project_dir / "c.txt").write_text("c", encoding="utf-8")
        result = list_files("*.md", project_root=project_dir)
        assert isinstance(result, list)
        names = [Path(p).name for p in result]
        assert "a.md" in names
        assert "b.md" in names
        assert "c.txt" not in names

    def test_no_matches_returns_empty_list(self, project_dir):
        result = list_files("*.xyz", project_root=project_dir)
        assert result == []

    def test_path_traversal_blocked(self, project_dir):
        result = list_files("../../*", project_root=project_dir)
        assert isinstance(result, dict)
        assert result["error"] == "path_outside_project"


# ---------------------------------------------------------------------------
# search_files
# ---------------------------------------------------------------------------

class TestSearchFiles:
    def test_finds_matching_content(self, project_dir):
        (project_dir / "a.txt").write_text("hello world", encoding="utf-8")
        (project_dir / "b.txt").write_text("goodbye world", encoding="utf-8")
        results = search_files("hello", project_root=project_dir)
        assert isinstance(results, list)
        assert any("a.txt" in r["file"] for r in results)
        assert all("b.txt" not in r["file"] for r in results)

    def test_returns_file_and_line(self, project_dir):
        (project_dir / "doc.txt").write_text("line one\nfind me here\nline three", encoding="utf-8")
        results = search_files("find me", project_root=project_dir)
        assert len(results) >= 1
        assert results[0]["line"] == "find me here"

    def test_no_match_returns_empty_list(self, project_dir):
        (project_dir / "a.txt").write_text("nothing here", encoding="utf-8")
        results = search_files("xyzzy", project_root=project_dir)
        assert results == []


# ---------------------------------------------------------------------------
# write_file / append_file
# ---------------------------------------------------------------------------

class TestWriteFile:
    def test_creates_file(self, project_dir):
        result = write_file(str(project_dir / "out.txt"), "content", project_root=project_dir)
        assert (project_dir / "out.txt").read_text(encoding="utf-8") == "content"
        assert "written" in result

    def test_overwrites_existing(self, project_dir):
        p = project_dir / "out.txt"
        p.write_text("old", encoding="utf-8")
        write_file(str(p), "new", project_root=project_dir)
        assert p.read_text(encoding="utf-8") == "new"

    def test_cannot_write_to_guild_dir(self, project_dir):
        guild_dir = project_dir / ".guild"
        guild_dir.mkdir()
        result = write_file(str(guild_dir / "sneaky.txt"), "bad", project_root=project_dir)
        assert isinstance(result, dict)
        assert result["error"] == "path_outside_project"
        assert result["recoverable"] is False

    def test_path_traversal_blocked(self, project_dir):
        result = write_file("../../etc/evil.sh", "bad", project_root=project_dir)
        assert isinstance(result, dict)
        assert result["error"] == "path_outside_project"


class TestAppendFile:
    def test_appends_to_existing_file(self, project_dir):
        p = project_dir / "log.txt"
        p.write_text("line1\n", encoding="utf-8")
        append_file(str(p), "line2\n", project_root=project_dir)
        assert p.read_text(encoding="utf-8") == "line1\nline2\n"

    def test_creates_file_if_missing(self, project_dir):
        p = project_dir / "new.txt"
        append_file(str(p), "first line\n", project_root=project_dir)
        assert p.read_text(encoding="utf-8") == "first line\n"

    def test_path_traversal_blocked(self, project_dir):
        result = append_file("../../evil.txt", "bad", project_root=project_dir)
        assert isinstance(result, dict)
        assert result["error"] == "path_outside_project"


# ---------------------------------------------------------------------------
# web_search (DuckDuckGo scraping, mocked)
# ---------------------------------------------------------------------------

class TestWebSearch:
    @pytest.mark.asyncio
    async def test_returns_list_of_results(self):
        fake_html = """
        <html><body>
        <a class="result__a" href="https://example.com">Example Title</a>
        <a class="result__snippet">Example snippet text.</a>
        </body></html>
        """
        with patch("guild.tools._ddg_search", return_value=[
            {"title": "Example Title", "url": "https://example.com", "snippet": "Example snippet text."}
        ]):
            results = await web_search("test query")

        assert isinstance(results, list)
        assert len(results) == 1
        assert results[0]["title"] == "Example Title"
        assert results[0]["url"] == "https://example.com"

    @pytest.mark.asyncio
    async def test_network_error_returns_error_dict(self):
        with patch("guild.tools._ddg_search", side_effect=Exception("network down")):
            result = await web_search("test query")

        assert isinstance(result, dict)
        assert result["error"] == "web_search_unavailable"
        assert result["recoverable"] is True

    @pytest.mark.asyncio
    async def test_respects_num_results_limit(self):
        many = [{"title": f"R{i}", "url": f"https://example.com/{i}", "snippet": ""} for i in range(10)]
        with patch("guild.tools._ddg_search", return_value=many):
            results = await web_search("query", num_results=3)
        assert len(results) == 3
