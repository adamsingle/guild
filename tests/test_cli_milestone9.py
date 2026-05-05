"""Tests for Milestone 9 — Guild Conductor.

Stage 1: Team context in every agent's system prompt.
"""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from guild.agent import _build_system_prompt
from guild.persistence import (
    AgentContext,
    init_project,
    load_agent_context,
    write_team_md,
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
        init_project(project_dir, agents=["arthur"])
        # No team.md written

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
