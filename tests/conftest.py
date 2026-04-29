"""Shared pytest fixtures for Guild test suite."""

import json
import os
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# Directory fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def project_dir(tmp_path: Path) -> Path:
    """A fresh temporary project directory for each test."""
    return tmp_path


@pytest.fixture
def wiki_dir(project_dir: Path) -> Path:
    """Initialised wiki/ directory tree."""
    d = project_dir / "wiki"
    for sub in ("entities", "findings", "concepts", "timelines", "summaries"):
        (d / sub).mkdir(parents=True)
    index = {"schema_version": "1", "pages": []}
    (d / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return d


@pytest.fixture
def guild_dir(project_dir: Path) -> Path:
    """Initialised .guild/ directory tree."""
    d = project_dir / ".guild"
    (d / "shared").mkdir(parents=True)
    (d / "agents").mkdir(parents=True)
    (d / "log").mkdir(parents=True)
    (d / "shared" / "decisions.md").write_text("", encoding="utf-8")
    (d / "shared" / "context.md").write_text("", encoding="utf-8")
    return d


# ---------------------------------------------------------------------------
# Fixture loader helpers
# ---------------------------------------------------------------------------

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def load_fixture(provider: str, name: str) -> dict:
    """Load a recorded provider response fixture from tests/fixtures/<provider>/<name>.json."""
    path = FIXTURES_DIR / provider / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Provider mock helpers
# ---------------------------------------------------------------------------

class MockHTTPResponse:
    """Minimal stand-in for urllib.request response objects."""

    def __init__(self, body: dict, status: int = 200):
        self._body = json.dumps(body).encode()
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass
