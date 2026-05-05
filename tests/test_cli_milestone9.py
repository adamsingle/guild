"""Tests for Milestone 9 — Guild Conductor.

Stage 1: Team context in every agent's system prompt.
Stage 2: guild chat --agent flag and response attribution.
"""

import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from guild.agent import _build_system_prompt
from guild.persistence import (
    AgentContext,
    init_project as _init_project_scaffold,
    load_agent_context,
    write_team_md,
)


# ---------------------------------------------------------------------------
# Subprocess helpers (mirror pattern from test_cli_milestone4.py)
# ---------------------------------------------------------------------------

def run_guild(
    args: list[str],
    cwd: Path,
    stdin: str | None = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "guild.cli"] + args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=os.environ.copy(),
        input=stdin,
    )


def init_project(
    project_dir: Path,
    agents: list[str],
    name: str = "Test Team",
    model: str = "ollama/test",
) -> None:
    """Init project and write a minimal guild.yaml."""
    agent_str = ",".join(agents)
    run_guild(["init", "--name", name, "--agents", agent_str, "--model", model], cwd=project_dir)
    agents_block = "\n".join(f"  {a}:\n    model: {model}" for a in agents)
    (project_dir / "guild.yaml").write_text(
        f"name: {name}\nagents:\n{agents_block}\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_team_md(project_dir: Path, team_name: str, agents: dict) -> None:
    """Write a team.md using the real write_team_md function."""
    write_team_md(project_dir, team_name, agents)


def _minimal_context(**overrides) -> AgentContext:
    defaults = dict(
        charter="# Researcher\nDoes research.",
        wiki_pages=[],
        recent_history="",
        shared_context="",
        task="test task",
        team_context="",
    )
    defaults.update(overrides)
    return AgentContext(**defaults)


# ---------------------------------------------------------------------------
# Stage 1 — team_context field on AgentContext
# ---------------------------------------------------------------------------

class TestAgentContextTeamContextField:
    def test_team_context_field_exists(self):
        ctx = AgentContext(
            charter="charter",
            wiki_pages=[],
            recent_history="",
            shared_context="",
        )
        assert hasattr(ctx, "team_context")

    def test_team_context_defaults_to_empty_string(self):
        ctx = AgentContext(
            charter="charter",
            wiki_pages=[],
            recent_history="",
            shared_context="",
        )
        assert ctx.team_context == ""


# ---------------------------------------------------------------------------
# Stage 1 — _build_team_context via load_agent_context
# ---------------------------------------------------------------------------

class TestLoadAgentContextTeamContext:
    def test_team_context_non_empty_when_team_md_exists(self, project_dir):
        init_project(project_dir, agents=["arthur", "quinn"])
        _make_team_md(project_dir, "Acme Research", {
            "arthur": {"model": "ollama/llama3", "tools": ["read_file"]},
            "quinn": {"model": "ollama/llama3", "tools": ["write_wiki_page"]},
        })

        ctx = load_agent_context(project_dir, agent="arthur", task="research something")
        assert ctx.team_context.strip() != ""

    def test_team_context_contains_team_name(self, project_dir):
        init_project(project_dir, agents=["arthur"])
        _make_team_md(project_dir, "Acme Research", {
            "arthur": {"model": "ollama/llama3", "tools": []},
        })

        ctx = load_agent_context(project_dir, agent="arthur", task="test")
        assert "Acme Research" in ctx.team_context

    def test_team_context_contains_current_agent(self, project_dir):
        init_project(project_dir, agents=["arthur", "quinn"])
        _make_team_md(project_dir, "Research Team", {
            "arthur": {"model": "ollama/llama3", "tools": []},
            "quinn": {"model": "ollama/llama3", "tools": []},
        })

        ctx = load_agent_context(project_dir, agent="arthur", task="test")
        assert "arthur" in ctx.team_context

    def test_team_context_contains_other_agents(self, project_dir):
        init_project(project_dir, agents=["arthur", "quinn"])
        _make_team_md(project_dir, "Research Team", {
            "arthur": {"model": "ollama/llama3", "tools": []},
            "quinn": {"model": "ollama/llama3", "tools": []},
        })

        ctx = load_agent_context(project_dir, agent="arthur", task="test")
        assert "quinn" in ctx.team_context

    def test_team_context_excludes_self_from_others_list(self, project_dir):
        init_project(project_dir, agents=["arthur", "quinn"])
        _make_team_md(project_dir, "Research Team", {
            "arthur": {"model": "ollama/llama3", "tools": []},
            "quinn": {"model": "ollama/llama3", "tools": []},
        })

        ctx = load_agent_context(project_dir, agent="arthur", task="test")
        # The "Other agents" portion should list quinn but not arthur
        others_portion = ctx.team_context.split("Other agents")[1] if "Other agents" in ctx.team_context else ""
        assert "quinn" in others_portion
        assert "arthur" not in others_portion

    def test_team_context_empty_when_team_md_missing(self, project_dir):
        # Use the low-level scaffold — does NOT write team.md
        _init_project_scaffold(project_dir, agents=["arthur"])

        ctx = load_agent_context(project_dir, agent="arthur", task="test")
        assert ctx.team_context == ""

    def test_team_context_contains_file_paths(self, project_dir):
        init_project(project_dir, agents=["arthur"])
        _make_team_md(project_dir, "My Team", {
            "arthur": {"model": "ollama/llama3", "tools": []},
        })

        ctx = load_agent_context(project_dir, agent="arthur", task="test")
        assert ".guild/agents/" in ctx.team_context
        assert "wiki/" in ctx.team_context


# ---------------------------------------------------------------------------
# Stage 1 — _build_system_prompt includes team_context
# ---------------------------------------------------------------------------

class TestBuildSystemPromptTeamContext:
    def test_team_context_prepended_before_charter(self):
        ctx = _minimal_context(
            charter="# Arthur\nDoes research.",
            team_context="## Team: Acme\nYou are arthur.",
        )
        prompt = _build_system_prompt(ctx)
        team_pos = prompt.index("## Team: Acme")
        charter_pos = prompt.index("# Arthur")
        assert team_pos < charter_pos

    def test_prompt_includes_team_name(self):
        ctx = _minimal_context(
            team_context="## Team: Acme Research\nYou are arthur. Other agents: quinn.",
        )
        prompt = _build_system_prompt(ctx)
        assert "Acme Research" in prompt

    def test_prompt_includes_agent_names(self):
        ctx = _minimal_context(
            team_context="## Team: Acme\nYou are arthur. Other agents: quinn.",
        )
        prompt = _build_system_prompt(ctx)
        assert "arthur" in prompt
        assert "quinn" in prompt

    def test_empty_team_context_does_not_add_blank_section(self):
        ctx = _minimal_context(team_context="")
        prompt = _build_system_prompt(ctx)
        assert "## Team:" not in prompt

    def test_prompt_still_contains_charter_without_team_context(self):
        ctx = _minimal_context(charter="# Arthur\nDoes research.", team_context="")
        prompt = _build_system_prompt(ctx)
        assert "# Arthur" in prompt


# ---------------------------------------------------------------------------
# Stage 2 — guild chat --agent flag and response attribution
# ---------------------------------------------------------------------------

class TestChatAgentFlag:
    def test_chat_agent_flag_exits_zero(self, project_dir):
        init_project(project_dir, ["arthur", "quinn"])
        result = run_guild(
            ["chat", "--agent", "arthur", "--mock"],
            cwd=project_dir,
            stdin="quit\n",
        )
        assert result.returncode == 0

    def test_chat_agent_flag_unknown_agent_exits_nonzero(self, project_dir):
        init_project(project_dir, ["arthur"])
        result = run_guild(
            ["chat", "--agent", "nobody", "--mock"],
            cwd=project_dir,
            stdin="quit\n",
        )
        assert result.returncode != 0

    def test_chat_agent_flag_unknown_agent_error_message(self, project_dir):
        init_project(project_dir, ["arthur"])
        result = run_guild(
            ["chat", "--agent", "nobody", "--mock"],
            cwd=project_dir,
            stdin="quit\n",
        )
        assert "nobody" in result.stderr

    def test_chat_agent_flag_shown_in_header(self, project_dir):
        init_project(project_dir, ["arthur", "quinn"])
        result = run_guild(
            ["chat", "--agent", "arthur", "--mock"],
            cwd=project_dir,
            stdin="quit\n",
        )
        assert "arthur" in result.stdout

    def test_chat_response_attribution_with_agent_flag(self, project_dir):
        init_project(project_dir, ["arthur", "quinn"])
        result = run_guild(
            ["chat", "--agent", "arthur", "--mock"],
            cwd=project_dir,
            stdin="Hello\nquit\n",
        )
        assert result.returncode == 0
        assert "[arthur]" in result.stdout

    def test_chat_response_attribution_without_agent_flag(self, project_dir):
        # Without --agent, conductor mode is active — response is prefixed [conductor]
        init_project(project_dir, ["researcher"])
        result = run_guild(
            ["chat", "--mock"],
            cwd=project_dir,
            stdin="Hello\nquit\n",
        )
        assert result.returncode == 0
        assert "[conductor]" in result.stdout

    def test_chat_without_agent_flag_still_exits_zero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(
            ["chat", "--mock"],
            cwd=project_dir,
            stdin="quit\n",
        )
        assert result.returncode == 0


# ---------------------------------------------------------------------------
# Stage 3 — delegate_to_agent tool (unit tests)
# ---------------------------------------------------------------------------

class TestDelegateToAgentTool:
    @pytest.mark.asyncio
    async def test_returns_agent_output(self, project_dir):
        from guild.agent import make_delegate_to_agent_tool, run_agent
        from unittest.mock import AsyncMock, MagicMock
        from guild.providers import ProviderResponse, TokenUsage

        _init_project_scaffold(project_dir, agents=["arthur"])

        mock_provider = MagicMock()
        mock_provider.chat = AsyncMock(return_value=ProviderResponse(
            content="Arthur's answer.",
            tool_calls=[],
            finish_reason="stop",
            usage=TokenUsage(10, 5),
            raw={},
        ))

        agents_config = {"arthur": {"model": "ollama/test"}}
        delegate_fn = make_delegate_to_agent_tool(
            project_dir=project_dir,
            agents_config=agents_config,
            make_provider_fn=lambda model: mock_provider,
        )

        result = await delegate_fn(agent="arthur", task="find something")
        assert result == "Arthur's answer."

    @pytest.mark.asyncio
    async def test_unknown_agent_returns_error_dict_not_exception(self, project_dir):
        from guild.agent import make_delegate_to_agent_tool
        import json

        _init_project_scaffold(project_dir, agents=["arthur"])
        agents_config = {"arthur": {"model": "ollama/test"}}
        delegate_fn = make_delegate_to_agent_tool(
            project_dir=project_dir,
            agents_config=agents_config,
            make_provider_fn=lambda model: None,
        )

        result = await delegate_fn(agent="nobody", task="do something")
        parsed = json.loads(result)
        assert parsed["error"] == "unknown_agent"
        assert parsed["recoverable"] is True
        assert "nobody" in parsed["message"]

    @pytest.mark.asyncio
    async def test_tool_def_attached(self, project_dir):
        from guild.agent import make_delegate_to_agent_tool

        _init_project_scaffold(project_dir, agents=["arthur"])
        agents_config = {"arthur": {"model": "ollama/test"}}
        delegate_fn = make_delegate_to_agent_tool(
            project_dir=project_dir,
            agents_config=agents_config,
            make_provider_fn=lambda model: None,
        )

        tool_def = getattr(delegate_fn, "_guild_tool_def", None)
        assert tool_def is not None
        assert tool_def.name == "delegate_to_agent"

    @pytest.mark.asyncio
    async def test_delegate_call_event_emitted(self, project_dir):
        from guild.agent import make_delegate_to_agent_tool
        from unittest.mock import AsyncMock, MagicMock
        from guild.providers import ProviderResponse, TokenUsage

        _init_project_scaffold(project_dir, agents=["arthur"])

        mock_provider = MagicMock()
        mock_provider.chat = AsyncMock(return_value=ProviderResponse(
            content="Done.",
            tool_calls=[],
            finish_reason="stop",
            usage=TokenUsage(10, 5),
            raw={},
        ))

        events = []

        def capture_event(event_type, data):
            events.append((event_type, data))

        agents_config = {"arthur": {"model": "ollama/test"}}
        delegate_fn = make_delegate_to_agent_tool(
            project_dir=project_dir,
            agents_config=agents_config,
            make_provider_fn=lambda model: mock_provider,
            on_event=capture_event,
        )

        await delegate_fn(agent="arthur", task="do the thing")
        delegate_events = [e for e in events if e[0] == "delegate_call"]
        assert len(delegate_events) == 1
        assert delegate_events[0][1]["agent"] == "arthur"


# ---------------------------------------------------------------------------
# Stage 3 — conductor mode CLI integration
# ---------------------------------------------------------------------------

class TestConductorMode:
    def test_conductor_mode_exits_zero(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(
            ["chat", "--mock"],
            cwd=project_dir,
            stdin="quit\n",
        )
        assert result.returncode == 0

    def test_conductor_mode_produces_output(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(
            ["chat", "--mock"],
            cwd=project_dir,
            stdin="Hello\nquit\n",
        )
        assert result.returncode == 0
        assert "[conductor]" in result.stdout

    def test_conductor_prompt_contains_team_name(self, project_dir):
        from guild.cli import _build_conductor_prompt
        agents_config = {
            "arthur": {"model": "ollama/test"},
            "quinn": {"model": "ollama/test"},
        }
        prompt = _build_conductor_prompt(
            team_name="Acme Research",
            agents_config=agents_config,
            agents_dir=project_dir / ".guild" / "agents",
        )
        assert "Acme Research" in prompt

    def test_conductor_prompt_contains_agent_names(self, project_dir):
        from guild.cli import _build_conductor_prompt
        agents_config = {
            "arthur": {"model": "ollama/test"},
            "quinn": {"model": "ollama/test"},
        }
        prompt = _build_conductor_prompt(
            team_name="My Team",
            agents_config=agents_config,
            agents_dir=project_dir / ".guild" / "agents",
        )
        assert "arthur" in prompt
        assert "quinn" in prompt

    def test_conductor_prompt_contains_delegation_instruction(self, project_dir):
        from guild.cli import _build_conductor_prompt
        prompt = _build_conductor_prompt(
            team_name="My Team",
            agents_config={"arthur": {"model": "ollama/test"}},
            agents_dir=project_dir / ".guild" / "agents",
        )
        assert "delegate_to_agent" in prompt

    def test_conductor_prompt_includes_charter_role(self, project_dir):
        from guild.cli import _build_conductor_prompt
        _init_project_scaffold(project_dir, agents=["arthur"])
        charter_path = project_dir / ".guild" / "agents" / "arthur.charter.md"
        charter_path.write_text(
            "# Arthur\n\n## Role\nResearches building codes and regulations.\n\n## Tools\n- read_file\n",
            encoding="utf-8",
        )
        prompt = _build_conductor_prompt(
            team_name="My Team",
            agents_config={"arthur": {"model": "ollama/test"}},
            agents_dir=project_dir / ".guild" / "agents",
        )
        assert "Researches building codes" in prompt

    def test_agent_flag_bypasses_conductor(self, project_dir):
        init_project(project_dir, ["researcher"])
        result = run_guild(
            ["chat", "--agent", "researcher", "--mock"],
            cwd=project_dir,
            stdin="Hello\nquit\n",
        )
        assert result.returncode == 0
        assert "[researcher]" in result.stdout
        assert "[conductor]" not in result.stdout
