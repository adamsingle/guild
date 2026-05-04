"""Tests for Milestone 7: guild create — LLM-assisted team creation.

Written before implementation (TDD). All tests fail until implemented.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def run_guild(args: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "guild.cli"] + args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=run_env,
    )


# ---------------------------------------------------------------------------
# guild create — basic contract
# ---------------------------------------------------------------------------

class TestGuildCreateBasic:
    def test_create_exits_zero_with_mock(self, project_dir):
        result = run_guild(
            ["create", "A team that researches topics and writes summaries", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        assert result.returncode == 0, result.stderr

    def test_create_generates_guild_yaml(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        assert (project_dir / "guild.yaml").exists()

    def test_create_guild_yaml_has_name(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        text = (project_dir / "guild.yaml").read_text()
        assert "name:" in text

    def test_create_guild_yaml_has_agents(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        text = (project_dir / "guild.yaml").read_text()
        assert "agents:" in text

    def test_create_guild_yaml_has_routing(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        text = (project_dir / "guild.yaml").read_text()
        assert "routing:" in text

    def test_create_initializes_guild_directory(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        assert (project_dir / ".guild").exists()
        assert (project_dir / ".guild" / "shared").exists()
        assert (project_dir / ".guild" / "agents").exists()

    def test_create_initializes_wiki_directory(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        assert (project_dir / "wiki").exists()
        assert (project_dir / "wiki" / "index.json").exists()

    def test_create_generates_charter_files(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        agents_dir = project_dir / ".guild" / "agents"
        charter_files = list(agents_dir.glob("*.charter.md"))
        assert len(charter_files) >= 1

    def test_create_charters_have_content(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        agents_dir = project_dir / ".guild" / "agents"
        for charter in agents_dir.glob("*.charter.md"):
            text = charter.read_text()
            assert len(text) > 50, f"Charter too short: {charter.name}"

    def test_create_prints_team_name(self, project_dir):
        result = run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        assert "team" in result.stdout.lower() or "created" in result.stdout.lower()

    def test_create_prints_agent_names(self, project_dir):
        result = run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        # Should mention agents in output
        assert "agent" in result.stdout.lower() or "researcher" in result.stdout.lower()


# ---------------------------------------------------------------------------
# guild create — model handling
# ---------------------------------------------------------------------------

class TestGuildCreateModel:
    def test_create_uses_specified_model_in_yaml(self, project_dir):
        run_guild(
            ["create", "A team", "--model", "ollama/gemma4:26b", "--mock"],
            cwd=project_dir,
        )
        text = (project_dir / "guild.yaml").read_text()
        assert "ollama/gemma4:26b" in text

    def test_create_default_model_is_set(self, project_dir):
        run_guild(
            ["create", "A team", "--mock"],
            cwd=project_dir,
        )
        yaml_path = project_dir / "guild.yaml"
        assert yaml_path.exists()
        text = yaml_path.read_text()
        assert "model:" in text


# ---------------------------------------------------------------------------
# guild create — failure cases
# ---------------------------------------------------------------------------

class TestGuildCreateFailures:
    def test_create_fails_if_guild_yaml_exists(self, project_dir):
        (project_dir / "guild.yaml").write_text("name: existing\nagents:\n  a:\n    model: x\n")
        result = run_guild(
            ["create", "A team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        assert result.returncode != 0

    def test_create_no_description_starts_wizard(self, project_dir):
        # With the multi-turn wizard, guild create prompts interactively.
        # Empty stdin causes the wizard to cancel gracefully.
        result = subprocess.run(
            [sys.executable, "-m", "guild.cli", "create"],
            cwd=str(project_dir),
            capture_output=True,
            text=True,
            input="",
        )
        assert "project" in result.stdout.lower() or "cancelled" in result.stdout.lower()

    def test_create_does_not_overwrite_existing_yaml(self, project_dir):
        original = "name: existing\nagents:\n  a:\n    model: x\n"
        (project_dir / "guild.yaml").write_text(original)
        run_guild(["create", "A team", "--model", "ollama/test", "--mock"], cwd=project_dir)
        assert (project_dir / "guild.yaml").read_text() == original


# ---------------------------------------------------------------------------
# guild create — generated team is runnable
# ---------------------------------------------------------------------------

class TestGuildCreateRunnable:
    def test_created_team_runs_successfully(self, project_dir):
        run_guild(
            ["create", "A team that researches and writes", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        result = run_guild(["run", "Hello world", "--mock"], cwd=project_dir)
        assert result.returncode == 0, result.stderr

    def test_created_team_passes_doctor(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        result = run_guild(["doctor"], cwd=project_dir)
        assert result.returncode == 0, result.stderr

    def test_created_team_shows_status(self, project_dir):
        run_guild(
            ["create", "A research team", "--model", "ollama/test", "--mock"],
            cwd=project_dir,
        )
        result = run_guild(["status"], cwd=project_dir)
        assert result.returncode == 0, result.stderr


# ---------------------------------------------------------------------------
# guild create — JSON extraction helper (unit tests)
# ---------------------------------------------------------------------------

class TestExtractJsonConfig:
    def test_plain_json(self):
        from guild.cli import _extract_json_config
        raw = json.dumps({
            "name": "Test Team",
            "coordinator_model": "ollama/test",
            "agents": [{"name": "researcher", "model": "ollama/test",
                        "routing_keywords": ["find"], "charter": "# Researcher"}],
        })
        config = _extract_json_config(raw)
        assert config["name"] == "Test Team"
        assert len(config["agents"]) == 1

    def test_json_in_markdown_fence(self):
        from guild.cli import _extract_json_config
        inner = json.dumps({
            "name": "Test Team",
            "coordinator_model": "ollama/test",
            "agents": [{"name": "writer", "model": "ollama/test",
                        "routing_keywords": ["write"], "charter": "# Writer"}],
        })
        raw = f"```json\n{inner}\n```"
        config = _extract_json_config(raw)
        assert config["name"] == "Test Team"

    def test_json_with_surrounding_text(self):
        from guild.cli import _extract_json_config
        inner = json.dumps({
            "name": "My Team",
            "coordinator_model": "ollama/test",
            "agents": [{"name": "analyst", "model": "ollama/test",
                        "routing_keywords": ["analyse"], "charter": "# Analyst"}],
        })
        raw = f"Here is the config:\n{inner}\nHope that helps!"
        config = _extract_json_config(raw)
        assert config["name"] == "My Team"

    def test_invalid_json_raises(self):
        from guild.cli import _extract_json_config
        with pytest.raises(ValueError):
            _extract_json_config("not json at all, just prose")

    def test_config_agents_preserved(self):
        from guild.cli import _extract_json_config
        raw = json.dumps({
            "name": "Research Team",
            "coordinator_model": "ollama/test",
            "agents": [
                {"name": "researcher", "model": "ollama/test",
                 "routing_keywords": ["find", "search"], "charter": "# Researcher"},
                {"name": "writer", "model": "ollama/test",
                 "routing_keywords": ["write", "draft"], "charter": "# Writer"},
            ],
        })
        config = _extract_json_config(raw)
        assert len(config["agents"]) == 2
        names = [a["name"] for a in config["agents"]]
        assert "researcher" in names
        assert "writer" in names
