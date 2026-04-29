"""Tests for guild CLI — guild init and guild run commands.

Uses subprocess to invoke the CLI as a real user would. This validates the
full integration from command line to file system.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest


def run_guild(args: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    """Run the guild CLI in a subprocess and return the result."""
    import os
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
# guild init
# ---------------------------------------------------------------------------

class TestGuildInit:
    def test_init_creates_wiki_directory(self, project_dir):
        result = run_guild(["init", "--name", "Test Team"], cwd=project_dir)
        assert result.returncode == 0
        assert (project_dir / "wiki").is_dir()

    def test_init_creates_guild_directory(self, project_dir):
        result = run_guild(["init", "--name", "Test Team"], cwd=project_dir)
        assert result.returncode == 0
        assert (project_dir / ".guild").is_dir()

    def test_init_creates_guild_yaml(self, project_dir):
        result = run_guild(["init", "--name", "Test Team", "--model", "ollama/gemma4:26b"], cwd=project_dir)
        assert result.returncode == 0
        guild_yaml = project_dir / "guild.yaml"
        assert guild_yaml.exists()
        text = guild_yaml.read_text(encoding="utf-8")
        assert "Test Team" in text

    def test_init_with_agents_flag_creates_charters(self, project_dir):
        result = run_guild(
            ["init", "--name", "Research Team", "--agents", "researcher,analyst"],
            cwd=project_dir,
        )
        assert result.returncode == 0
        assert (project_dir / ".guild" / "agents" / "researcher.charter.md").exists()
        assert (project_dir / ".guild" / "agents" / "analyst.charter.md").exists()

    def test_init_creates_wiki_index(self, project_dir):
        run_guild(["init", "--name", "Team"], cwd=project_dir)
        index_path = project_dir / "wiki" / "index.json"
        assert index_path.exists()
        data = json.loads(index_path.read_text(encoding="utf-8"))
        assert "pages" in data

    def test_init_is_idempotent(self, project_dir):
        run_guild(["init", "--name", "Team"], cwd=project_dir)
        result2 = run_guild(["init", "--name", "Team"], cwd=project_dir)
        assert result2.returncode == 0

    def test_init_outputs_success_message(self, project_dir):
        result = run_guild(["init", "--name", "My Team"], cwd=project_dir)
        assert result.returncode == 0
        assert "My Team" in result.stdout or "initialized" in result.stdout.lower() or "init" in result.stdout.lower()

    def test_init_default_model_in_guild_yaml(self, project_dir):
        run_guild(["init", "--name", "Team", "--model", "ollama/gemma4:26b"], cwd=project_dir)
        yaml_text = (project_dir / "guild.yaml").read_text(encoding="utf-8")
        assert "ollama/gemma4:26b" in yaml_text


# ---------------------------------------------------------------------------
# guild.yaml parsing
# ---------------------------------------------------------------------------

class TestGuildYamlParsing:
    def test_valid_yaml_loads_without_error(self, project_dir):
        from guild.cli import load_guild_yaml
        (project_dir / "guild.yaml").write_text(
            "name: Test\ncoordinator:\n  model: ollama/qwen2.5:14b\nagents:\n  researcher:\n    model: ollama/qwen2.5:14b\n",
            encoding="utf-8",
        )
        config = load_guild_yaml(project_dir / "guild.yaml")
        assert config["name"] == "Test"
        assert "agents" in config

    def test_missing_yaml_raises_clear_error(self, project_dir):
        from guild.cli import load_guild_yaml
        with pytest.raises(FileNotFoundError):
            load_guild_yaml(project_dir / "guild.yaml")

    def test_agents_section_parsed(self, project_dir):
        from guild.cli import load_guild_yaml
        (project_dir / "guild.yaml").write_text(
            "name: T\nagents:\n  researcher:\n    model: ollama/qwen2.5:14b\n  analyst:\n    model: claude/claude-haiku-4-5\n",
            encoding="utf-8",
        )
        config = load_guild_yaml(project_dir / "guild.yaml")
        assert "researcher" in config["agents"]
        assert config["agents"]["researcher"]["model"] == "ollama/qwen2.5:14b"
        assert "analyst" in config["agents"]

    def test_routing_keywords_parsed_as_list(self, project_dir):
        from guild.cli import load_guild_yaml
        (project_dir / "guild.yaml").write_text(
            'name: T\ncoordinator:\n  mode: rules\n  routing:\n'
            '    researcher: ["research", "find"]\n'
            '    analyst: ["analyse", "summarise"]\n'
            'agents:\n  researcher:\n    model: m\n  analyst:\n    model: m\n',
            encoding="utf-8",
        )
        config = load_guild_yaml(project_dir / "guild.yaml")
        routing = config["coordinator"]["routing"]
        assert isinstance(routing["researcher"], list), "routing keywords must be a list, not a string"
        assert "research" in routing["researcher"]
        assert "find" in routing["researcher"]
        assert isinstance(routing["analyst"], list)
        assert "summarise" in routing["analyst"]


# ---------------------------------------------------------------------------
# guild run (mocked provider — no live API calls)
# ---------------------------------------------------------------------------

class TestGuildRun:
    def _write_guild_yaml(self, project_dir: Path, agent: str = "researcher", model: str = "ollama/qwen2.5:14b"):
        (project_dir / "guild.yaml").write_text(
            f"name: Test Team\nagents:\n  {agent}:\n    model: {model}\n",
            encoding="utf-8",
        )

    def test_run_exits_zero_with_mocked_provider(self, project_dir):
        run_guild(["init", "--name", "Team", "--agents", "researcher"], cwd=project_dir)
        self._write_guild_yaml(project_dir)
        result = run_guild(
            ["run", "Write a wiki page about test", "--mock"],
            cwd=project_dir,
        )
        assert result.returncode == 0

    def test_run_outputs_agent_response(self, project_dir):
        run_guild(["init", "--name", "Team", "--agents", "researcher"], cwd=project_dir)
        self._write_guild_yaml(project_dir)
        result = run_guild(
            ["run", "Hello from test", "--mock"],
            cwd=project_dir,
        )
        assert result.returncode == 0
        assert len(result.stdout.strip()) > 0

    def test_run_writes_session_log(self, project_dir):
        run_guild(["init", "--name", "Team", "--agents", "researcher"], cwd=project_dir)
        self._write_guild_yaml(project_dir)
        run_guild(["run", "Test task", "--mock"], cwd=project_dir)
        log_dir = project_dir / ".guild" / "log"
        logs = list(log_dir.glob("session-*.md"))
        assert len(logs) >= 1

    def test_run_missing_guild_yaml_exits_nonzero(self, project_dir):
        result = run_guild(["run", "Do something"], cwd=project_dir)
        assert result.returncode != 0

    def test_run_verbose_flag_accepted(self, project_dir):
        run_guild(["init", "--name", "Team", "--agents", "researcher"], cwd=project_dir)
        self._write_guild_yaml(project_dir)
        result = run_guild(
            ["run", "Test", "--mock", "--verbose"],
            cwd=project_dir,
        )
        assert result.returncode == 0

    def test_run_agent_flag_routes_to_specific_agent(self, project_dir):
        run_guild(["init", "--name", "Team", "--agents", "researcher,analyst"], cwd=project_dir)
        (project_dir / "guild.yaml").write_text(
            "name: Team\nagents:\n  researcher:\n    model: ollama/qwen2.5:14b\n  analyst:\n    model: ollama/qwen2.5:14b\n",
            encoding="utf-8",
        )
        result = run_guild(
            ["run", "Analyse data", "--agent", "analyst", "--mock"],
            cwd=project_dir,
        )
        assert result.returncode == 0
        history = (project_dir / ".guild" / "agents" / "analyst.history.md").read_text(encoding="utf-8")
        assert "Analyse data" in history

    def test_run_writes_decisions_file(self, project_dir):
        run_guild(["init", "--name", "Team", "--agents", "researcher"], cwd=project_dir)
        self._write_guild_yaml(project_dir)
        run_guild(["run", "Test task", "--mock"], cwd=project_dir)
        decisions_path = project_dir / ".guild" / "shared" / "decisions.md"
        assert decisions_path.exists()
        text = decisions_path.read_text(encoding="utf-8")
        assert "researcher" in text

    def test_run_invalid_agent_flag_exits_nonzero(self, project_dir):
        run_guild(["init", "--name", "Team", "--agents", "researcher"], cwd=project_dir)
        self._write_guild_yaml(project_dir)
        result = run_guild(
            ["run", "Test", "--agent", "nonexistent", "--mock"],
            cwd=project_dir,
        )
        assert result.returncode != 0


# ---------------------------------------------------------------------------
# guild init — team.md (Milestone 2)
# ---------------------------------------------------------------------------

class TestGuildInitTeamMd:
    def test_init_creates_team_md(self, project_dir):
        result = run_guild(
            ["init", "--name", "My Team", "--agents", "researcher,analyst"],
            cwd=project_dir,
        )
        assert result.returncode == 0
        assert (project_dir / ".guild" / "team.md").exists()

    def test_team_md_contains_team_name(self, project_dir):
        run_guild(["init", "--name", "Research Team", "--agents", "researcher"], cwd=project_dir)
        text = (project_dir / ".guild" / "team.md").read_text(encoding="utf-8")
        assert "Research Team" in text

    def test_team_md_lists_agents(self, project_dir):
        run_guild(
            ["init", "--name", "Team", "--agents", "researcher,analyst,editor"],
            cwd=project_dir,
        )
        text = (project_dir / ".guild" / "team.md").read_text(encoding="utf-8")
        assert "researcher" in text
        assert "analyst" in text
        assert "editor" in text
