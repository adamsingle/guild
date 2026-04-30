"""Built-in tool implementations for Guild agents.

All tools follow the error contract: return a dict on failure, never raise.
  {"error": "error_type", "message": "...", "recoverable": True|False}

write_wiki_page and query_wiki are the primary tools. File tools are utility.
web_search defaults to DuckDuckGo HTML scraping (zero dependencies).
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VALID_TYPES = {"entity", "finding", "concept", "timeline", "summary"}

TYPE_DIRS = {
    "entity": "entities",
    "finding": "findings",
    "concept": "concepts",
    "timeline": "timelines",
    "summary": "summaries",
}
VALID_STATUSES = {"active", "archived", "unverified"}
VALID_CONFIDENCES = {"high", "medium", "low", "speculative"}

_ERROR = dict  # type alias for readability in signatures


# ---------------------------------------------------------------------------
# ToolError (unused by tools themselves, but importable by tests/callers)
# ---------------------------------------------------------------------------

class ToolError(Exception):
    """Raised only in truly unexpected circumstances — tools return dicts."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _error(error: str, message: str, recoverable: bool = True) -> dict:
    return {"error": error, "message": message, "recoverable": recoverable}


def _resolve_safe(path_str: str, root: Path) -> Path | dict:
    """Resolve path and verify it sits inside root. Returns error dict on violation."""
    try:
        resolved = (root / path_str).resolve()
        root_resolved = root.resolve()
        resolved.relative_to(root_resolved)
        return resolved
    except (ValueError, OSError):
        return _error("path_outside_project", f"Path {path_str!r} is outside the project root.", recoverable=False)


def _safe_slug(slug: str) -> bool:
    """True if slug contains no path separators or traversal sequences."""
    return bool(re.match(r'^[a-zA-Z0-9_\-]+$', slug))


def _today() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------------------
# write_wiki_page
# ---------------------------------------------------------------------------

def write_wiki_page(
    slug: str,
    type: str,
    metadata: dict,
    content: str,
    wiki_dir: Path | str | None = None,
) -> str | dict:
    """Create or fully replace a wiki page. Updates wiki/index.json atomically.

    Returns a success string or an error dict (never raises).
    """
    wiki_dir = Path(wiki_dir) if wiki_dir else Path("wiki")

    # Slug validation — no path separators or traversal
    if not _safe_slug(slug):
        return _error("invalid_slug", f"Slug {slug!r} must match [a-zA-Z0-9_-]+.", recoverable=True)

    # Type validation
    if type not in VALID_TYPES:
        return _error(
            "invalid_type",
            f"Type {type!r} is not valid. Must be one of: {', '.join(sorted(VALID_TYPES))}.",
            recoverable=True,
        )

    # Normalise metadata — auto-fill missing optional fields with safe defaults
    meta = dict(metadata)
    meta.setdefault("tags", [])
    meta.setdefault("related", [])
    meta.setdefault("status", "unverified")
    meta.setdefault("confidence", "speculative")

    # Status / confidence validation (after auto-fill)
    if meta["status"] not in VALID_STATUSES:
        return _error(
            "invalid_status",
            f"Status {meta['status']!r} is not valid. Must be one of: {', '.join(sorted(VALID_STATUSES))}.",
            recoverable=True,
        )
    if meta["confidence"] not in VALID_CONFIDENCES:
        return _error(
            "invalid_confidence",
            f"Confidence {meta['confidence']!r} is not valid. Must be one of: {', '.join(sorted(VALID_CONFIDENCES))}.",
            recoverable=True,
        )

    # Determine target path
    type_dir = wiki_dir / TYPE_DIRS[type]
    type_dir.mkdir(parents=True, exist_ok=True)
    page_path = type_dir / f"{slug}.md"

    # Preserve first_seen if page already exists in index
    index_path = wiki_dir / "index.json"
    index = _load_index(index_path)
    existing = next((p for p in index["pages"] if p["slug"] == slug), None)
    first_seen = existing["first_seen"] if existing else _today()

    meta["first_seen"] = first_seen
    meta["last_updated"] = _today()

    # Build front matter
    front_matter = _render_front_matter(slug, type, meta)
    full_text = f"{front_matter}\n{content}\n"

    # Atomic write: page file
    try:
        _atomic_write(page_path, full_text)
    except OSError as exc:
        return _error("write_failed", str(exc), recoverable=False)

    # Atomic update: index.json
    try:
        _update_index(index_path, index, slug, type, meta)
    except OSError as exc:
        # Roll back page write
        try:
            page_path.unlink(missing_ok=True)
        except OSError:
            pass
        return _error("index_update_failed", str(exc), recoverable=False)

    return f"wiki/{TYPE_DIRS[type]}/{slug}.md written, index updated"


def _render_front_matter(slug: str, type: str, meta: dict) -> str:
    tags_str = "[" + ", ".join(f'"{t}"' for t in meta.get("tags", [])) + "]"
    related = meta.get("related", [])
    related_str = "[" + ", ".join(f'"{r}"' for r in related) + "]"
    title = meta.get("title", slug)
    subtype = meta.get("subtype", "")
    subtype_line = f"subtype: {subtype}\n" if subtype else ""
    return (
        f"---\n"
        f"title: {title}\n"
        f"type: {type}\n"
        f"{subtype_line}"
        f"tags: {tags_str}\n"
        f"related: {related_str}\n"
        f"status: {meta.get('status', 'unverified')}\n"
        f"confidence: {meta.get('confidence', 'speculative')}\n"
        f"first_seen: {meta['first_seen']}\n"
        f"last_updated: {meta['last_updated']}\n"
        f"---"
    )


def _load_index(index_path: Path) -> dict:
    if index_path.exists():
        try:
            return json.loads(index_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return {"schema_version": "1", "pages": []}


def _update_index(index_path: Path, index: dict, slug: str, type: str, meta: dict) -> None:
    entry = {
        "slug": slug,
        "file": f"{TYPE_DIRS[type]}/{slug}.md",
        "title": meta.get("title", slug),
        "type": type,
        "tags": meta.get("tags", []),
        "related": meta.get("related", []),
        "status": meta.get("status", "unverified"),
        "confidence": meta.get("confidence", "speculative"),
        "first_seen": meta["first_seen"],
        "last_updated": meta["last_updated"],
    }
    pages = [p for p in index["pages"] if p["slug"] != slug]
    pages.append(entry)
    index["pages"] = pages
    _atomic_write(index_path, json.dumps(index, indent=2))


def _atomic_write(path: Path, text: str) -> None:
    """Write text to path via a temp file + rename for atomicity."""
    dir_ = path.parent
    dir_.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dir_, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# query_wiki
# ---------------------------------------------------------------------------

def query_wiki(
    tags: list[str] | None = None,
    type: str | None = None,
    related_to: str | None = None,
    confidence: str | None = None,
    status: str | None = None,
    query: str | None = None,
    wiki_dir: Path | str | None = None,
) -> list[dict]:
    """Search the wiki index and return matching pages with content.

    Returns a list of page dicts (index entry + content field).
    Never raises — returns empty list on index errors.
    """
    wiki_dir = Path(wiki_dir) if wiki_dir else Path("wiki")
    index_path = wiki_dir / "index.json"
    index = _load_index(index_path)

    pages = index["pages"]

    if type is not None:
        pages = [p for p in pages if p.get("type") == type]

    if tags:
        pages = [p for p in pages if any(t in p.get("tags", []) for t in tags)]

    if related_to is not None:
        pages = [p for p in pages if related_to in p.get("related", [])]

    if confidence is not None:
        pages = [p for p in pages if p.get("confidence") == confidence]

    if status is not None:
        pages = [p for p in pages if p.get("status") == status]

    results = []
    for entry in pages:
        page_path = wiki_dir / entry["file"]
        try:
            raw = page_path.read_text(encoding="utf-8")
        except OSError:
            continue

        body = _strip_front_matter(raw)

        if query and query.lower() not in body.lower():
            continue

        results.append({**entry, "content": body.strip()})

    return results


def _strip_front_matter(text: str) -> str:
    """Remove YAML front matter block (---...---) from page text."""
    if text.startswith("---"):
        end = text.find("---", 3)
        if end != -1:
            return text[end + 3:].lstrip("\n")
    return text


# ---------------------------------------------------------------------------
# read_file
# ---------------------------------------------------------------------------

def read_file(path: str, project_root: Path | str | None = None) -> str | dict:
    """Read any file within the project root."""
    root = Path(project_root) if project_root else Path.cwd()
    resolved = _resolve_safe(path, root)
    if isinstance(resolved, dict):
        return resolved
    if not resolved.exists():
        return _error("file_not_found", f"File not found: {path}", recoverable=True)
    try:
        return resolved.read_text(encoding="utf-8")
    except OSError as exc:
        return _error("read_failed", str(exc), recoverable=False)


# ---------------------------------------------------------------------------
# list_files
# ---------------------------------------------------------------------------

def list_files(pattern: str, path: str = ".", project_root: Path | str | None = None) -> list | dict:
    """List files matching a glob pattern within the project root."""
    root = Path(project_root) if project_root else Path.cwd()

    # Guard against traversal in the search path
    search_path_check = _resolve_safe(path, root)
    if isinstance(search_path_check, dict):
        return search_path_check

    # Guard against traversal patterns like ../../*
    if ".." in pattern:
        return _error("path_outside_project", "Pattern must not contain '..'", recoverable=False)

    search_root = search_path_check
    matches = []
    for p in search_root.rglob("*"):
        if fnmatch.fnmatch(p.name, pattern):
            try:
                matches.append(str(p.relative_to(root)))
            except ValueError:
                pass
    return matches


# ---------------------------------------------------------------------------
# search_files
# ---------------------------------------------------------------------------

def search_files(
    query: str,
    path: str = ".",
    project_root: Path | str | None = None,
) -> list[dict] | dict:
    """Full-text search across files in a directory."""
    root = Path(project_root) if project_root else Path.cwd()
    search_root = _resolve_safe(path, root)
    if isinstance(search_root, dict):
        return search_root

    results = []
    for p in search_root.rglob("*"):
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in text.splitlines():
            if query.lower() in line.lower():
                results.append({
                    "file": str(p.relative_to(root)),
                    "line": line,
                })
    return results


# ---------------------------------------------------------------------------
# write_file
# ---------------------------------------------------------------------------

def write_file(path: str, content: str, project_root: Path | str | None = None) -> str | dict:
    """Write a non-wiki file. Blocked for paths inside .guild/."""
    root = Path(project_root) if project_root else Path.cwd()
    resolved = _resolve_safe(path, root)
    if isinstance(resolved, dict):
        return resolved

    # Block writes directly into .guild/
    guild_dir = (root / ".guild").resolve()
    try:
        resolved.relative_to(guild_dir)
        return _error(
            "path_outside_project",
            "write_file cannot write into .guild/. Use persistence tools for agent state.",
            recoverable=False,
        )
    except ValueError:
        pass

    try:
        _atomic_write(resolved, content)
        return f"{path} written"
    except OSError as exc:
        return _error("write_failed", str(exc), recoverable=False)


# ---------------------------------------------------------------------------
# append_file
# ---------------------------------------------------------------------------

def append_file(path: str, content: str, project_root: Path | str | None = None) -> str | dict:
    """Append content to a non-wiki file. Creates the file if it doesn't exist."""
    root = Path(project_root) if project_root else Path.cwd()
    resolved = _resolve_safe(path, root)
    if isinstance(resolved, dict):
        return resolved
    try:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        with open(resolved, "a", encoding="utf-8") as f:
            f.write(content)
        return f"{path} appended"
    except OSError as exc:
        return _error("append_failed", str(exc), recoverable=False)


# ---------------------------------------------------------------------------
# fetch_url
# ---------------------------------------------------------------------------

def fetch_url(url: str, max_chars: int = 8000) -> str | dict:
    """Fetch a web page and return its text content (HTML tags stripped).

    Useful for reading a full article after web_search returns a promising URL.
    Returns the first `max_chars` characters of extracted text.
    Never raises — returns an error dict on failure.
    """
    if not url.startswith(("http://", "https://")):
        return _error("invalid_url", f"URL must start with http:// or https://, got: {url!r}", recoverable=False)

    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; guild-agents/0.1)",
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw_bytes = resp.read(max_chars * 6)  # over-fetch; HTML is verbose
            html = raw_bytes.decode("utf-8", errors="ignore")
    except urllib.error.URLError as exc:
        return _error("fetch_failed", f"Could not fetch {url}: {exc}", recoverable=True)
    except Exception as exc:
        return _error("fetch_failed", str(exc), recoverable=True)

    # Strip <script>, <style>, <nav>, <footer>, <header> blocks first
    for tag in ("script", "style", "nav", "footer", "header"):
        html = re.sub(rf'<{tag}[^>]*>.*?</{tag}>', ' ', html, flags=re.DOTALL | re.IGNORECASE)

    # Strip remaining tags and collapse whitespace
    text = re.sub(r'<[^>]+>', ' ', html)
    text = re.sub(r'&[a-z]+;', ' ', text)   # basic HTML entities
    text = re.sub(r'\s+', ' ', text).strip()

    return text[:max_chars]


# ---------------------------------------------------------------------------
# web_search (DuckDuckGo HTML scraping — zero dependencies)
# ---------------------------------------------------------------------------

async def web_search(query: str, num_results: int = 5) -> list[dict] | dict:
    """Search the web via DuckDuckGo HTML scraping. Zero cost, zero API key.

    Override with GUILD_SEARCH_PROVIDER env var for production reliability.
    Returns a structured error dict on failure (never raises).
    """
    provider = os.environ.get("GUILD_SEARCH_PROVIDER", "ddg")
    try:
        if provider == "ddg":
            results = _ddg_search(query)
        else:
            results = _ddg_search(query)
        return results[:num_results]
    except Exception as exc:
        return _error(
            "web_search_unavailable",
            f"Web search failed: {exc}. Set GUILD_SEARCH_PROVIDER=brave or searxng for reliability.",
            recoverable=True,
        )


def _decode_ddg_url(href: str) -> str:
    """Extract the real destination URL from a DDG redirect href.

    DDG wraps outbound links as /l/?uddg=<url-encoded-url>&rut=...
    """
    try:
        if "/l/?" in href:
            params = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
            return urllib.parse.unquote(params.get("uddg", [""])[0])
        if href.startswith("http"):
            return href
    except Exception:
        pass
    return ""


def _ddg_search(query: str) -> list[dict]:
    """Scrape DuckDuckGo HTML results. Fragile by nature — use as fallback."""
    encoded = urllib.parse.quote_plus(query)
    url = f"https://html.duckduckgo.com/html/?q={encoded}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; guild-agents/0.1)"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        html = resp.read().decode("utf-8", errors="ignore")

    # Real URLs live in href of result__a as DDG redirect: /l/?uddg=<encoded-url>
    # Snippets are the text content of the result__snippet anchor.
    link_pattern = re.compile(
        r'<a[^>]+class="result__a"[^>]*href="([^"]*)"[^>]*>(.*?)</a>', re.DOTALL
    )
    snippet_pattern = re.compile(
        r'class="result__snippet"[^>]*>(.*?)</a>', re.DOTALL
    )

    links = link_pattern.findall(html)          # [(href, title_html), ...]
    raw_snippets = snippet_pattern.findall(html)  # [snippet_html, ...]

    results = []
    for i, (href, title_html) in enumerate(links):
        title = re.sub(r'<[^>]+>', '', title_html).strip()
        if not title:
            continue
        real_url = _decode_ddg_url(href)
        snippet_html = raw_snippets[i] if i < len(raw_snippets) else ""
        snippet = re.sub(r'<[^>]+>', '', snippet_html).strip()
        results.append({"title": title, "url": real_url, "snippet": snippet})
    return results
