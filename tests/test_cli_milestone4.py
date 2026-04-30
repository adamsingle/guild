"""Tests for Milestone 4 CLI commands.

Tests are written before implementation (TDD).
All tests here should fail until the commands are implemented.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def run_guild(args: list[str], cwd: Path, env: dict | None = None,
              stdin: str | None = None) -> subprocess.CompletedProcess:
    """Run the guild CLI in a subprocess."""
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


def init_project(project_dir: Path, agents: list[str] | None = None,
                 name: str = "Test Team", model: str = "ollama/qwen2.5:14b") -> None:
    """Helper: init and write a guild.yaml for tests."""
    agent_list = ",".join(agents) if agents else "assistant"
    run_guild(
        ["init", "--name", name, "--agents", agent_list, "--model", model],
        cwd=project_dir,
    )
    # Overwrite guild.yaml with explicit agents
    agents_block = "\n".join(
        f"  {a}:\n    model: {model}" for a in (agents or ["assistant"])
    )
    (project_dir / "guild.yaml").write_text(
        f"name: {name}\nagents:\n{agents_block}\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# guild status
# ---------------------------------------------------------------------------

class TestGuildStatus:
    def test_status_exits_zero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["status"], cwd=project_dir)
        assert result.returncode == 0

    def test_status_shows_team_name(self, project_dir):
        init_project(project_dir, ["researcher"], name="Research Squad")
        (project_dir / "guild.yaml").write_text(
            "name: Research Squad\nagents:\n  researcher:\n    model: ollama/qwen2.5:14b\n",
            encoding="utf-8",
        )
        result = run_guild(["status"], cwd=project_dir)
        assert "Research Squad" in result.stdout

    def test_status_lists_agents(self, project_dir):
        init_project(project_dir, ["researcher", "analyst"])
        result = run_guild(["status"], cwd=project_dir)
        assert "researcher" in result.stdout
        assert "analyst" in result.stdout

    def test_status_no_guild_yaml_exits_nonzero(self, project_dir):
        result = run_guild(["status"], cwd=project_dir)
        assert result.returncode != 0

    def test_status_shows_last_session_after_run(self, project_dir):
        init_project(project_dir, ["researcher"])
        run_guild(["run", "Test task", "--mock"], cwd=project_dir)
        result = run_guild(["status"], cwd=project_dir)
        assert result.returncode == 0
        # Should mention there's been at least one session
        combined = result.stdout + result.stderr
        assert any(word in combined.lower() for word in ["session", "last", "run", "task"])

    def test_status_json_flag(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["status", "--json"], cwd=project_dir)
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert "agents" in data


# ---------------------------------------------------------------------------
# guild agent add / remove / show
# ---------------------------------------------------------------------------

class TestGuildAgentAdd:
    def test_agent_add_creates_charter(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["agent", "add", "editor", "--model", "ollama/qwen2.5:14b"],
                           cwd=project_dir)
        assert result.returncode == 0
        assert (project_dir / ".guild" / "agents" / "editor.charter.md").exists()

    def test_agent_add_updates_guild_yaml(self, project_dir):
        init_project(project_dir, ["researcher"])
        run_guild(["agent", "add", "editor", "--model", "ollama/qwen2.5:14b"],
                  cwd=project_dir)
        yaml_text = (project_dir / "guild.yaml").read_text(encoding="utf-8")
        assert "editor" in yaml_text

    def test_agent_add_exits_zero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["agent", "add", "writer", "--model", "ollama/qwen2.5:14b"],
                           cwd=project_dir)
        assert result.returncode == 0

    def test_agent_add_without_guild_yaml_exits_nonzero(self, project_dir):
        result = run_guild(["agent", "add", "writer", "--model", "m"], cwd=project_dir)
        assert result.returncode != 0

    def test_agent_add_with_tools_flag(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(
            ["agent", "add", "coder", "--model", "ollama/qwen2.5:14b",
             "--tools", "read_file,write_file"],
            cwd=project_dir,
        )
        assert result.returncode == 0
        charter = (project_dir / ".guild" / "agents" / "coder.charter.md").read_text(encoding="utf-8")
        assert "coder" in charter.lower()


class TestGuildAgentRemove:
    def test_agent_remove_archives_history(self, project_dir):
        init_project(project_dir, ["researcher", "analyst"])
        # Create a history file to verify archiving
        history_path = project_dir / ".guild" / "agents" / "analyst.history.md"
        history_path.write_text("## Session\nSome history.", encoding="utf-8")
        result = run_guild(["agent", "remove", "analyst"], cwd=project_dir)
        assert result.returncode == 0
        # History should be preserved somewhere
        archive_dir = project_dir / ".guild" / "archive"
        removed_file = project_dir / ".guild" / "agents" / "analyst.history.md"
        # Either archived or original preserved — not deleted
        assert archive_dir.exists() or removed_file.exists()

    def test_agent_remove_updates_guild_yaml(self, project_dir):
        init_project(project_dir, ["researcher", "analyst"])
        run_guild(["agent", "remove", "analyst"], cwd=project_dir)
        yaml_text = (project_dir / "guild.yaml").read_text(encoding="utf-8")
        assert "analyst" not in yaml_text

    def test_agent_remove_nonexistent_exits_nonzero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["agent", "remove", "nonexistent"], cwd=project_dir)
        assert result.returncode != 0

    def test_agent_remove_exits_zero(self, project_dir):
        init_project(project_dir, ["researcher", "analyst"])
        result = run_guild(["agent", "remove", "analyst"], cwd=project_dir)
        assert result.returncode == 0


class TestGuildAgentShow:
    def test_agent_show_exits_zero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["agent", "show", "researcher"], cwd=project_dir)
        assert result.returncode == 0

    def test_agent_show_prints_charter(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["agent", "show", "researcher"], cwd=project_dir)
        assert "researcher" in result.stdout.lower()

    def test_agent_show_nonexistent_exits_nonzero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["agent", "show", "nobody"], cwd=project_dir)
        assert result.returncode != 0

    def test_agent_show_includes_history_summary(self, project_dir):
        init_project(project_dir, ["researcher"])
        history_path = project_dir / ".guild" / "agents" / "researcher.history.md"
        history_path.write_text("## Session 1\nDid some research.", encoding="utf-8")
        result = run_guild(["agent", "show", "researcher"], cwd=project_dir)
        assert result.returncode == 0
        # Should include at least charter or history info
        assert len(result.stdout.strip()) > 0


# ---------------------------------------------------------------------------
# guild log
# ---------------------------------------------------------------------------

class TestGuildLog:
    def test_log_exits_zero_no_sessions(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["log"], cwd=project_dir)
        assert result.returncode == 0

    def test_log_shows_session_after_run(self, project_dir):
        init_project(project_dir, ["researcher"])
        run_guild(["run", "Test log task", "--mock"], cwd=project_dir)
        result = run_guild(["log"], cwd=project_dir)
        assert result.returncode == 0
        assert len(result.stdout.strip()) > 0

    def test_log_n_flag_limits_output(self, project_dir):
        init_project(project_dir, ["researcher"])
        # Run 3 tasks
        for i in range(3):
            run_guild(["run", f"Task {i}", "--mock"], cwd=project_dir)
        result_1 = run_guild(["log", "--n", "1"], cwd=project_dir)
        result_3 = run_guild(["log", "--n", "3"], cwd=project_dir)
        assert result_1.returncode == 0
        assert result_3.returncode == 0
        # Showing 1 session should produce less output than 3
        assert len(result_1.stdout) <= len(result_3.stdout)

    def test_log_agent_flag_filters_by_agent(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["log", "--agent", "researcher"], cwd=project_dir)
        assert result.returncode == 0

    def test_log_no_guild_yaml_exits_nonzero(self, project_dir):
        result = run_guild(["log"], cwd=project_dir)
        assert result.returncode != 0


# ---------------------------------------------------------------------------
# guild decisions
# ---------------------------------------------------------------------------

class TestGuildDecisions:
    def test_decisions_exits_zero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["decisions"], cwd=project_dir)
        assert result.returncode == 0

    def test_decisions_shows_content_after_run(self, project_dir):
        init_project(project_dir, ["researcher"])
        run_guild(["run", "Decision test task", "--mock"], cwd=project_dir)
        result = run_guild(["decisions"], cwd=project_dir)
        assert result.returncode == 0
        # decisions.md should have content
        assert len(result.stdout.strip()) > 0

    def test_decisions_n_flag_accepted(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["decisions", "--n", "5"], cwd=project_dir)
        assert result.returncode == 0

    def test_decisions_no_guild_yaml_exits_nonzero(self, project_dir):
        result = run_guild(["decisions"], cwd=project_dir)
        assert result.returncode != 0


# ---------------------------------------------------------------------------
# guild doctor
# ---------------------------------------------------------------------------

class TestGuildDoctor:
    def test_doctor_exits_zero_on_healthy_project(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["doctor"], cwd=project_dir)
        assert result.returncode == 0

    def test_doctor_reports_no_guild_yaml(self, project_dir):
        result = run_guild(["doctor"], cwd=project_dir)
        # Should either exit nonzero or report the missing file
        combined = result.stdout + result.stderr
        assert result.returncode != 0 or "guild.yaml" in combined.lower()

    def test_doctor_detects_missing_wiki_index(self, project_dir):
        init_project(project_dir, ["researcher"])
        # Remove wiki/index.json to simulate corruption
        index_path = project_dir / "wiki" / "index.json"
        index_path.unlink()
        result = run_guild(["doctor"], cwd=project_dir)
        combined = result.stdout + result.stderr
        # Should report the problem or repair it
        assert "index" in combined.lower() or result.returncode != 0

    def test_doctor_repairs_missing_wiki_index(self, project_dir):
        init_project(project_dir, ["researcher"])
        index_path = project_dir / "wiki" / "index.json"
        index_path.unlink()
        run_guild(["doctor"], cwd=project_dir)
        # After doctor runs, index should be restored
        assert index_path.exists()

    def test_doctor_validates_agent_charters(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["doctor"], cwd=project_dir)
        assert result.returncode == 0
        assert "researcher" in result.stdout or "ok" in result.stdout.lower() or "pass" in result.stdout.lower()

    def test_doctor_no_guild_yaml_exits_nonzero(self, project_dir):
        result = run_guild(["doctor"], cwd=project_dir)
        assert result.returncode != 0


# ---------------------------------------------------------------------------
# guild export / guild import
# ---------------------------------------------------------------------------

class TestGuildExport:
    def test_export_exits_zero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["export"], cwd=project_dir)
        assert result.returncode == 0

    def test_export_output_flag_creates_file(self, project_dir):
        init_project(project_dir, ["researcher"])
        out_file = project_dir / "snapshot.json"
        result = run_guild(["export", "--output", str(out_file)], cwd=project_dir)
        assert result.returncode == 0
        assert out_file.exists()

    def test_export_output_is_valid_json(self, project_dir):
        init_project(project_dir, ["researcher"])
        out_file = project_dir / "snapshot.json"
        run_guild(["export", "--output", str(out_file)], cwd=project_dir)
        data = json.loads(out_file.read_text(encoding="utf-8"))
        assert isinstance(data, dict)

    def test_export_includes_agent_names(self, project_dir):
        init_project(project_dir, ["researcher", "analyst"])
        out_file = project_dir / "snapshot.json"
        run_guild(["export", "--output", str(out_file)], cwd=project_dir)
        data = json.loads(out_file.read_text(encoding="utf-8"))
        text = json.dumps(data)
        assert "researcher" in text

    def test_export_includes_wiki_pages(self, project_dir):
        init_project(project_dir, ["researcher"])
        # Manually create a wiki page
        wiki_page = project_dir / "wiki" / "entities" / "test-entity.md"
        wiki_page.write_text("---\ntitle: Test\ntype: entity\n---\nContent.", encoding="utf-8")
        out_file = project_dir / "snapshot.json"
        run_guild(["export", "--output", str(out_file)], cwd=project_dir)
        data = json.loads(out_file.read_text(encoding="utf-8"))
        assert "wiki" in data or "pages" in str(data)

    def test_export_no_guild_yaml_exits_nonzero(self, project_dir):
        result = run_guild(["export"], cwd=project_dir)
        assert result.returncode != 0


class TestGuildImport:
    def _make_snapshot(self, project_dir: Path) -> Path:
        init_project(project_dir, ["researcher"])
        out_file = project_dir / "snapshot.json"
        run_guild(["export", "--output", str(out_file)], cwd=project_dir)
        return out_file

    def test_import_exits_zero(self, tmp_path):
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        target_dir = tmp_path / "target"
        target_dir.mkdir()

        snapshot = self._make_snapshot(source_dir)
        result = run_guild(["import", str(snapshot)], cwd=target_dir)
        assert result.returncode == 0

    def test_import_restores_guild_yaml(self, tmp_path):
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        target_dir = tmp_path / "target"
        target_dir.mkdir()

        snapshot = self._make_snapshot(source_dir)
        run_guild(["import", str(snapshot)], cwd=target_dir)
        assert (target_dir / "guild.yaml").exists()

    def test_import_restores_wiki_structure(self, tmp_path):
        source_dir = tmp_path / "source"
        source_dir.mkdir()
        target_dir = tmp_path / "target"
        target_dir.mkdir()

        snapshot = self._make_snapshot(source_dir)
        run_guild(["import", str(snapshot)], cwd=target_dir)
        assert (target_dir / "wiki").is_dir()

    def test_import_missing_file_exits_nonzero(self, project_dir):
        result = run_guild(["import", "nonexistent.json"], cwd=project_dir)
        assert result.returncode != 0


# ---------------------------------------------------------------------------
# guild chat (interactive)
# ---------------------------------------------------------------------------

class TestGuildChat:
    def test_chat_exits_on_quit(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["chat", "--mock"], cwd=project_dir, stdin="quit\n")
        assert result.returncode == 0

    def test_chat_exits_on_exit(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(["chat", "--mock"], cwd=project_dir, stdin="exit\n")
        assert result.returncode == 0

    def test_chat_processes_single_message(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(
            ["chat", "--mock"], cwd=project_dir,
            stdin="Hello from test\nquit\n",
        )
        assert result.returncode == 0
        assert len(result.stdout.strip()) > 0

    def test_chat_no_guild_yaml_exits_nonzero(self, project_dir):
        result = run_guild(["chat", "--mock"], cwd=project_dir, stdin="quit\n")
        assert result.returncode != 0

    def test_chat_verbose_flag_accepted(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(
            ["chat", "--mock", "--verbose"], cwd=project_dir,
            stdin="quit\n",
        )
        assert result.returncode == 0


# ---------------------------------------------------------------------------
# guild init — interactive wizard (when no flags provided)
# ---------------------------------------------------------------------------

class TestGuildInitWizard:
    def test_wizard_creates_guild_yaml_from_stdin(self, project_dir):
        # Simulate wizard input: team name, agent names, model choice
        wizard_input = "My Wizard Team\nresearcher,analyst\nollama/qwen2.5:14b\n"
        result = run_guild(["init"], cwd=project_dir, stdin=wizard_input)
        assert result.returncode == 0
        assert (project_dir / "guild.yaml").exists()

    def test_wizard_sets_team_name_from_stdin(self, project_dir):
        wizard_input = "Wizard Team\nassistant\nollama/qwen2.5:14b\n"
        run_guild(["init"], cwd=project_dir, stdin=wizard_input)
        yaml_text = (project_dir / "guild.yaml").read_text(encoding="utf-8")
        assert "Wizard Team" in yaml_text

    def test_flags_mode_skips_wizard(self, project_dir):
        # When --name is provided, should NOT prompt
        result = run_guild(
            ["init", "--name", "Flag Team", "--agents", "researcher", "--model", "ollama/qwen2.5:14b"],
            cwd=project_dir,
        )
        assert result.returncode == 0
        assert (project_dir / "guild.yaml").exists()

    def test_wizard_is_idempotent(self, project_dir):
        wizard_input = "My Team\nassistant\nollama/qwen2.5:14b\n"
        run_guild(["init"], cwd=project_dir, stdin=wizard_input)
        result2 = run_guild(["init"], cwd=project_dir, stdin=wizard_input)
        assert result2.returncode == 0
