"""Tests for Milestone 8: improved team creation (guild init + guild create).

Stage 1: guild init — per-agent description, stub charters, example charter,
         commented routing block in guild.yaml.
Stage 2: guild create — multi-turn LLM wizard, same stub output.

All tests written before implementation (TDD).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def run_guild(
    args: list[str],
    cwd: Path,
    env: dict | None = None,
    stdin: str | None = None,
) -> subprocess.CompletedProcess:
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "guild.cli"] + args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=run_env,
        input=stdin,
    )


# ---------------------------------------------------------------------------
# Stage 1 — guild init: stub charters via --agents "name:desc"
# ---------------------------------------------------------------------------

class TestInitStubCharters:
    def test_agent_with_description_creates_charter(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "Mike:researches corporate structures"],
            cwd=project_dir,
        )
        charter = project_dir / ".guild" / "agents" / "mike.charter.md"
        assert charter.exists()

    def test_agent_description_in_role_section(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "Mike:researches corporate structures"],
            cwd=project_dir,
        )
        text = (project_dir / ".guild" / "agents" / "mike.charter.md").read_text()
        assert "## Role" in text
        assert "researches corporate structures" in text

    def test_agent_charter_has_memory_protocol(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "Mike:researches corporate structures"],
            cwd=project_dir,
        )
        text = (project_dir / ".guild" / "agents" / "mike.charter.md").read_text()
        assert "Memory Protocol" in text

    def test_agent_charter_has_todo_placeholders(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "Mike:researches corporate structures"],
            cwd=project_dir,
        )
        text = (project_dir / ".guild" / "agents" / "mike.charter.md").read_text()
        assert "TODO" in text

    def test_multiple_agents_with_descriptions(self, project_dir):
        run_guild(
            ["init", "--name", "Squad",
             "--agents", "Mike:researches corporate structures,Sarah:writes summaries"],
            cwd=project_dir,
        )
        agents_dir = project_dir / ".guild" / "agents"
        assert (agents_dir / "mike.charter.md").exists()
        assert (agents_dir / "sarah.charter.md").exists()

    def test_agent_name_lowercased(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "MIKE:does things"],
            cwd=project_dir,
        )
        assert (project_dir / ".guild" / "agents" / "mike.charter.md").exists()

    def test_agent_name_in_charter_heading(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "Mike:researches corporate structures"],
            cwd=project_dir,
        )
        text = (project_dir / ".guild" / "agents" / "mike.charter.md").read_text()
        assert "# Mike" in text

    def test_old_names_only_flag_still_works(self, project_dir):
        """Backward compat: --agents researcher,writer (no descriptions) still works."""
        run_guild(
            ["init", "--name", "Squad", "--agents", "researcher,writer"],
            cwd=project_dir,
        )
        agents_dir = project_dir / ".guild" / "agents"
        assert (agents_dir / "researcher.charter.md").exists()
        assert (agents_dir / "writer.charter.md").exists()


class TestInitExampleCharter:
    def test_example_charter_created(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "Mike:does research"],
            cwd=project_dir,
        )
        example = project_dir / ".guild" / "agents" / "_example.charter.md"
        assert example.exists()

    def test_example_charter_is_html_commented(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "Mike:does research"],
            cwd=project_dir,
        )
        text = (project_dir / ".guild" / "agents" / "_example.charter.md").read_text()
        assert "<!--" in text
        assert "-->" in text

    def test_example_charter_shows_sections(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "Mike:does research"],
            cwd=project_dir,
        )
        text = (project_dir / ".guild" / "agents" / "_example.charter.md").read_text()
        assert "Role" in text
        assert "Responsibilities" in text
        assert "Memory Protocol" in text

    def test_example_charter_created_with_names_only(self, project_dir):
        run_guild(
            ["init", "--name", "Squad", "--agents", "researcher"],
            cwd=project_dir,
        )
        assert (project_dir / ".guild" / "agents" / "_example.charter.md").exists()


class TestInitGuildYamlRouting:
    def test_yaml_has_commented_routing_example(self, project_dir):
        run_guild(
            ["init", "--name", "Squad",
             "--agents", "Mike:researches,Sarah:writes"],
            cwd=project_dir,
        )
        text = (project_dir / "guild.yaml").read_text()
        assert "routing" in text
        routing_lines = [l for l in text.splitlines() if "routing" in l]
        assert all(l.strip().startswith("#") for l in routing_lines)

    def test_yaml_notes_first_agent_handles_unmatched(self, project_dir):
        run_guild(
            ["init", "--name", "Squad",
             "--agents", "Mike:researches,Sarah:writes"],
            cwd=project_dir,
        )
        text = (project_dir / "guild.yaml").read_text()
        assert "mike" in text.lower()
        # Should have a comment mentioning first agent handles unmatched
        comment_lines = [l for l in text.splitlines() if l.strip().startswith("#")]
        combined = " ".join(comment_lines).lower()
        assert "mike" in combined or "first" in combined

    def test_yaml_agents_are_present(self, project_dir):
        run_guild(
            ["init", "--name", "Squad",
             "--agents", "Mike:researches,Sarah:writes"],
            cwd=project_dir,
        )
        text = (project_dir / "guild.yaml").read_text()
        assert "mike:" in text
        assert "sarah:" in text


class TestInitWizardWithDescriptions:
    def test_wizard_creates_stub_charters_from_descriptions(self, project_dir):
        stdin = "\n".join([
            "Research Squad",   # team name
            "Mike",             # agent name
            "Researches corporate structures",  # description
            "Sarah",            # agent name
            "Writes summaries", # description
            "",                 # done
            "",                 # model (default)
        ])
        run_guild(["init"], cwd=project_dir, stdin=stdin)
        agents_dir = project_dir / ".guild" / "agents"
        assert (agents_dir / "mike.charter.md").exists()
        assert (agents_dir / "sarah.charter.md").exists()

    def test_wizard_description_appears_in_role(self, project_dir):
        stdin = "\n".join([
            "Research Squad",
            "Mike",
            "Researches corporate structures and ownership chains",
            "",
            "",
        ])
        run_guild(["init"], cwd=project_dir, stdin=stdin)
        text = (project_dir / ".guild" / "agents" / "mike.charter.md").read_text()
        assert "Researches corporate structures and ownership chains" in text

    def test_wizard_creates_example_charter(self, project_dir):
        stdin = "\n".join(["My Team", "Alice", "Does research", "", ""])
        run_guild(["init"], cwd=project_dir, stdin=stdin)
        assert (project_dir / ".guild" / "agents" / "_example.charter.md").exists()

    def test_wizard_prints_routing_note(self, project_dir):
        stdin = "\n".join(["My Team", "Alice", "Does research", "Bob", "Writes things", "", ""])
        result = run_guild(["init"], cwd=project_dir, stdin=stdin)
        assert "routing" in result.stdout.lower()


# ---------------------------------------------------------------------------
# Stage 1 — stub charter unit tests
# ---------------------------------------------------------------------------

class TestWriteStubCharter:
    def test_stub_has_role_section(self):
        from guild.cli import _write_stub_charter
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mike.charter.md"
            _write_stub_charter(path, name="Mike", description="Researches corporate structures")
            text = path.read_text()
            assert "## Role" in text
            assert "Researches corporate structures" in text

    def test_stub_has_heading(self):
        from guild.cli import _write_stub_charter
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mike.charter.md"
            _write_stub_charter(path, name="Mike", description="Does research")
            assert "# Mike" in path.read_text()

    def test_stub_has_memory_protocol(self):
        from guild.cli import _write_stub_charter
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mike.charter.md"
            _write_stub_charter(path, name="Mike", description="Does research")
            assert "Memory Protocol" in path.read_text()

    def test_stub_has_todos(self):
        from guild.cli import _write_stub_charter
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mike.charter.md"
            _write_stub_charter(path, name="Mike", description="Does research")
            assert "TODO" in path.read_text()

    def test_stub_without_description_has_placeholder(self):
        from guild.cli import _write_stub_charter
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "assistant.charter.md"
            _write_stub_charter(path, name="Assistant", description=None)
            text = path.read_text()
            assert "## Role" in text
            assert "TODO" in text


class TestWriteExampleCharter:
    def test_example_is_html_commented(self):
        from guild.cli import _write_example_charter
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            agents_dir = Path(tmp)
            _write_example_charter(agents_dir)
            text = (agents_dir / "_example.charter.md").read_text()
            assert text.strip().startswith("<!--")
            assert text.strip().endswith("-->")

    def test_example_contains_all_sections(self):
        from guild.cli import _write_example_charter
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            agents_dir = Path(tmp)
            _write_example_charter(agents_dir)
            text = (agents_dir / "_example.charter.md").read_text()
            for section in ("Role", "Responsibilities", "Constraints", "Memory Protocol", "Tools"):
                assert section in text


class TestParseAgentsFlag:
    def test_names_only(self):
        from guild.cli import _parse_agents_flag
        result = _parse_agents_flag("researcher,writer")
        assert result == [
            {"name": "researcher", "description": None},
            {"name": "writer", "description": None},
        ]

    def test_name_with_description(self):
        from guild.cli import _parse_agents_flag
        result = _parse_agents_flag("Mike:researches corporate structures")
        assert result == [{"name": "mike", "description": "researches corporate structures"}]

    def test_mixed_formats(self):
        from guild.cli import _parse_agents_flag
        result = _parse_agents_flag("Mike:researches corporate structures,writer")
        assert result[0] == {"name": "mike", "description": "researches corporate structures"}
        assert result[1] == {"name": "writer", "description": None}

    def test_names_lowercased(self):
        from guild.cli import _parse_agents_flag
        result = _parse_agents_flag("MIKE:does things")
        assert result[0]["name"] == "mike"

    def test_multiple_with_descriptions(self):
        from guild.cli import _parse_agents_flag
        result = _parse_agents_flag("Mike:researches ownership chains,Sarah:writes summaries")
        assert len(result) == 2
        assert result[0]["name"] == "mike"
        assert result[1]["name"] == "sarah"
        assert result[1]["description"] == "writes summaries"


# ---------------------------------------------------------------------------
# Stage 2 — guild create: multi-turn wizard, stub output
# ---------------------------------------------------------------------------

class TestCreateStubOutput:
    """guild create --mock should produce stub charters, not full LLM charters."""

    def test_create_mock_produces_stub_charters(self, project_dir):
        run_guild(["create", "--mock"], cwd=project_dir)
        agents_dir = project_dir / ".guild" / "agents"
        for charter in agents_dir.glob("*.charter.md"):
            if charter.name.startswith("_"):
                continue
            text = charter.read_text()
            assert "## Role" in text
            assert "TODO" in text

    def test_create_mock_produces_example_charter(self, project_dir):
        run_guild(["create", "--mock"], cwd=project_dir)
        assert (project_dir / ".guild" / "agents" / "_example.charter.md").exists()

    def test_create_mock_yaml_has_commented_routing(self, project_dir):
        run_guild(["create", "--mock"], cwd=project_dir)
        text = (project_dir / "guild.yaml").read_text()
        routing_lines = [l for l in text.splitlines() if "routing" in l]
        assert all(l.strip().startswith("#") for l in routing_lines)

    def test_create_mock_team_still_runnable(self, project_dir):
        run_guild(["create", "--mock"], cwd=project_dir)
        result = run_guild(["run", "Hello", "--mock"], cwd=project_dir)
        assert result.returncode == 0, result.stderr

    def test_create_mock_passes_doctor(self, project_dir):
        run_guild(["create", "--mock"], cwd=project_dir)
        result = run_guild(["doctor"], cwd=project_dir)
        assert result.returncode == 0, result.stderr

    def test_create_mock_fails_if_yaml_exists(self, project_dir):
        (project_dir / "guild.yaml").write_text("name: existing\nagents:\n  a:\n    model: x\n")
        result = run_guild(["create", "--mock"], cwd=project_dir)
        assert result.returncode != 0


class TestCreateMultiTurnWizard:
    def test_create_no_args_asks_for_project_description(self, project_dir):
        """Without --mock the wizard prompts for a project description."""
        result = run_guild(
            ["create", "--model", "ollama/test"],
            cwd=project_dir,
            stdin="",  # immediate EOF
        )
        # Should print the description prompt before exiting
        assert "project" in result.stdout.lower() or result.returncode != 0

    def test_create_mock_skips_conversation(self, project_dir):
        """--mock must not block waiting for input."""
        result = run_guild(["create", "--mock"], cwd=project_dir, stdin="")
        assert result.returncode == 0, result.stderr

    def test_create_mock_auto_confirms(self, project_dir):
        """--mock never asks Y/n — auto-confirms and writes files."""
        result = run_guild(["create", "--mock"], cwd=project_dir, stdin="")
        assert result.returncode == 0
        assert (project_dir / "guild.yaml").exists()
