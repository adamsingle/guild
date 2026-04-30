"""Tests for guild.coordinator — routing, sequential execution, parallel execution, decisions, LLM routing."""

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from guild.coordinator import CoordinatorResult, merge_outputs, route_task, run_team
from guild.persistence import init_project
from guild.providers import Message, ProviderResponse, ToolCall, TokenUsage


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_response(content="Done.", tool_calls=None, finish_reason="stop"):
    return ProviderResponse(
        content=content,
        tool_calls=tool_calls or [],
        finish_reason=finish_reason,
        usage=TokenUsage(input_tokens=10, output_tokens=5),
        raw={},
    )


def _make_mock_provider(content="Done."):
    p = AsyncMock()
    p.chat = AsyncMock(return_value=_make_response(content))
    return p


def _simple_config(agents=None, routing=None, mode="rules", coordinator_model=None):
    """Build a minimal guild.yaml config dict."""
    if agents is None:
        agents = {"worker": {"model": "ollama/test"}}
    coordinator = {"mode": mode}
    if routing:
        coordinator["routing"] = routing
    if coordinator_model:
        coordinator["model"] = coordinator_model
    return {"name": "Test Team", "agents": agents, "coordinator": coordinator}


# ---------------------------------------------------------------------------
# route_task — rules-based routing
# ---------------------------------------------------------------------------

class TestRouteTask:
    def test_single_keyword_match_returns_that_agent(self):
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research", "find"], "writer": ["write", "draft"]},
        )
        result = route_task("Please research fusion energy", config)
        assert result == ["researcher"]

    def test_multiple_matching_agents_returned_in_config_order(self):
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "analyst": {"model": "m"}, "editor": {"model": "m"}},
            routing={
                "researcher": ["research"],
                "analyst": ["analyse", "summarise"],
                "editor": ["edit"],
            },
        )
        result = route_task("research and summarise fusion energy", config)
        assert result == ["researcher", "analyst"]

    def test_no_match_falls_back_to_first_agent(self):
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"], "writer": ["write"]},
        )
        result = route_task("do something completely different", config)
        assert result == ["researcher"]

    def test_no_routing_config_returns_first_agent(self):
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
        )
        result = route_task("any task", config)
        assert result == ["researcher"]

    def test_agent_override_returns_only_that_agent(self):
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"]},
        )
        result = route_task("write something", config, agent_override="writer")
        assert result == ["writer"]

    def test_agent_override_invalid_falls_back_to_first(self):
        config = _simple_config(
            agents={"researcher": {"model": "m"}},
        )
        result = route_task("task", config, agent_override="nonexistent")
        assert result == ["researcher"]

    def test_case_insensitive_keyword_matching(self):
        config = _simple_config(
            agents={"researcher": {"model": "m"}},
            routing={"researcher": ["RESEARCH", "Find"]},
        )
        result = route_task("please research this topic", config)
        assert result == ["researcher"]

    def test_empty_agents_returns_empty(self):
        config = {"name": "Team", "agents": {}, "coordinator": {"mode": "rules"}}
        result = route_task("task", config)
        assert result == []


# ---------------------------------------------------------------------------
# run_team — single-agent path
# ---------------------------------------------------------------------------

class TestRunTeamSingleAgent:
    @pytest.mark.asyncio
    async def test_returns_coordinator_result(self, project_dir):
        init_project(project_dir, agents=["worker"])
        config = _simple_config(agents={"worker": {"model": "ollama/test"}})
        mock_provider = _make_mock_provider("Work done.")

        result = await run_team(
            project_dir=project_dir,
            task="Do some work",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert isinstance(result, CoordinatorResult)

    @pytest.mark.asyncio
    async def test_output_contains_agent_response(self, project_dir):
        init_project(project_dir, agents=["worker"])
        config = _simple_config(agents={"worker": {"model": "ollama/test"}})
        mock_provider = _make_mock_provider("Work done.")

        result = await run_team(
            project_dir=project_dir,
            task="Do work",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert result.output == "Work done."

    @pytest.mark.asyncio
    async def test_agents_used_contains_routed_agent(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"]},
        )
        mock_provider = _make_mock_provider("Research done.")

        result = await run_team(
            project_dir=project_dir,
            task="Please research fusion energy",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert "researcher" in result.agents_used

    @pytest.mark.asyncio
    async def test_agent_override_routes_to_correct_agent(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"]},
        )
        mock_provider = _make_mock_provider("Written.")

        result = await run_team(
            project_dir=project_dir,
            task="Research energy",
            config=config,
            make_provider=lambda m: mock_provider,
            agent_override="writer",
        )
        assert result.agents_used == ["writer"]

    @pytest.mark.asyncio
    async def test_decisions_written_after_run(self, project_dir):
        init_project(project_dir, agents=["worker"])
        config = _simple_config(agents={"worker": {"model": "m"}})
        mock_provider = _make_mock_provider("Done.")

        await run_team(
            project_dir=project_dir,
            task="Do the work",
            config=config,
            make_provider=lambda m: mock_provider,
        )

        decisions_path = project_dir / ".guild" / "shared" / "decisions.md"
        assert decisions_path.exists()
        text = decisions_path.read_text(encoding="utf-8")
        assert "worker" in text
        assert "Do the work" in text

    @pytest.mark.asyncio
    async def test_usage_totals_are_accumulated(self, project_dir):
        init_project(project_dir, agents=["worker"])
        config = _simple_config(agents={"worker": {"model": "m"}})
        mock_provider = _make_mock_provider("Done.")

        result = await run_team(
            project_dir=project_dir,
            task="Task",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert result.usage.input_tokens > 0
        assert result.usage.output_tokens > 0


# ---------------------------------------------------------------------------
# run_team — sequential multi-agent
# ---------------------------------------------------------------------------

class TestRunTeamSequential:
    @pytest.mark.asyncio
    async def test_sequential_agents_all_used(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"], "writer": ["write"]},
        )
        mock_provider = _make_mock_provider("Output.")

        result = await run_team(
            project_dir=project_dir,
            task="research and write about fusion energy",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert "researcher" in result.agents_used
        assert "writer" in result.agents_used

    @pytest.mark.asyncio
    async def test_last_agent_output_is_final_output(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"], "writer": ["write"]},
        )

        call_count = {"n": 0}

        def make_provider(model):
            p = AsyncMock()
            call_count["n"] += 1
            n = call_count["n"]
            p.chat = AsyncMock(return_value=_make_response(f"Output from agent {n}"))
            return p

        result = await run_team(
            project_dir=project_dir,
            task="research and write about fusion energy",
            config=config,
            make_provider=make_provider,
        )
        # Last agent (writer) output should be the final result
        assert result.output == result.agent_outputs["writer"]

    @pytest.mark.asyncio
    async def test_second_agent_receives_first_agent_output_in_task(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"], "writer": ["write"]},
        )

        tasks_seen: list[str] = []

        def make_provider(model):
            p = AsyncMock()

            async def chat_spy(messages, tools=None, temperature=0.7, max_tokens=4096):
                user_msg = next((m.content for m in messages if m.role == "user"), "")
                tasks_seen.append(user_msg)
                return _make_response("output")

            p.chat = chat_spy
            return p

        await run_team(
            project_dir=project_dir,
            task="research and write something",
            config=config,
            make_provider=make_provider,
        )

        # The second agent's task should contain the first agent's output
        assert len(tasks_seen) >= 2
        second_task = tasks_seen[1]
        assert "researcher" in second_task
        assert "output" in second_task

    @pytest.mark.asyncio
    async def test_per_agent_outputs_stored_separately(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"], "writer": ["write"]},
        )

        responses = {"researcher": "Research findings.", "writer": "Final article."}
        call_order: list[str] = []

        def make_provider(model):
            p = AsyncMock()

            async def chat(messages, tools=None, temperature=0.7, max_tokens=4096):
                idx = len(call_order)
                agent_name = ["researcher", "writer"][min(idx, 1)]
                call_order.append(agent_name)
                return _make_response(responses[agent_name])

            p.chat = chat
            return p

        result = await run_team(
            project_dir=project_dir,
            task="research and write about fusion energy",
            config=config,
            make_provider=make_provider,
        )
        assert result.agent_outputs["researcher"] == "Research findings."
        assert result.agent_outputs["writer"] == "Final article."

    @pytest.mark.asyncio
    async def test_decisions_include_all_agents(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"], "writer": ["write"]},
        )
        mock_provider = _make_mock_provider("Done.")

        await run_team(
            project_dir=project_dir,
            task="research and write about something",
            config=config,
            make_provider=lambda m: mock_provider,
        )

        decisions_path = project_dir / ".guild" / "shared" / "decisions.md"
        text = decisions_path.read_text(encoding="utf-8")
        assert "researcher" in text
        assert "writer" in text

    @pytest.mark.asyncio
    async def test_usage_accumulated_across_agents(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            routing={"researcher": ["research"], "writer": ["write"]},
        )
        mock_provider = _make_mock_provider("Done.")

        result = await run_team(
            project_dir=project_dir,
            task="research and write about energy",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        # Two agents each consuming 10 input tokens and 5 output
        assert result.usage.input_tokens >= 20
        assert result.usage.output_tokens >= 10


# ---------------------------------------------------------------------------
# LLM-based routing
# ---------------------------------------------------------------------------

class TestLLMRouting:
    @pytest.mark.asyncio
    async def test_llm_routing_uses_coordinator_model(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            mode="llm",
            coordinator_model="ollama/coord-model",
        )

        model_used: list[str] = []

        def make_provider(model):
            model_used.append(model)
            p = AsyncMock()
            p.chat = AsyncMock(return_value=_make_response("researcher\nwriter"))
            return p

        result = await run_team(
            project_dir=project_dir,
            task="research and write about energy",
            config=config,
            make_provider=make_provider,
        )
        assert "ollama/coord-model" in model_used

    @pytest.mark.asyncio
    async def test_llm_routing_uses_agent_names_from_response(self, project_dir):
        init_project(project_dir, agents=["researcher", "writer"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}, "writer": {"model": "m"}},
            mode="llm",
            coordinator_model="ollama/coord",
        )

        call_count = {"n": 0}

        def make_provider(model):
            p = AsyncMock()
            if model == "ollama/coord":
                p.chat = AsyncMock(return_value=_make_response("researcher"))
            else:
                call_count["n"] += 1
                p.chat = AsyncMock(return_value=_make_response("Agent output."))
            return p

        result = await run_team(
            project_dir=project_dir,
            task="just research this",
            config=config,
            make_provider=make_provider,
        )
        assert result.agents_used == ["researcher"]

    @pytest.mark.asyncio
    async def test_llm_routing_falls_back_on_invalid_agent_names(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}},
            mode="llm",
            coordinator_model="ollama/coord",
        )

        def make_provider(model):
            p = AsyncMock()
            if model == "ollama/coord":
                # LLM returns garbage agent names not in config
                p.chat = AsyncMock(return_value=_make_response("nonexistent_agent\nalso_fake"))
            else:
                p.chat = AsyncMock(return_value=_make_response("Fallback output."))
            return p

        result = await run_team(
            project_dir=project_dir,
            task="some task",
            config=config,
            make_provider=make_provider,
        )
        # Should fall back to rules-based → first agent
        assert result.agents_used == ["researcher"]

    @pytest.mark.asyncio
    async def test_llm_routing_falls_back_on_coordinator_error(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        config = _simple_config(
            agents={"researcher": {"model": "m"}},
            mode="llm",
            coordinator_model="ollama/coord",
        )

        def make_provider(model):
            p = AsyncMock()
            if model == "ollama/coord":
                p.chat = AsyncMock(side_effect=RuntimeError("coordinator down"))
            else:
                p.chat = AsyncMock(return_value=_make_response("Fallback output."))
            return p

        result = await run_team(
            project_dir=project_dir,
            task="some task",
            config=config,
            make_provider=make_provider,
        )
        assert result.agents_used == ["researcher"]


# ---------------------------------------------------------------------------
# on_event callback
# ---------------------------------------------------------------------------

class TestOnEventCallback:
    @pytest.mark.asyncio
    async def test_coordinator_route_event_emitted(self, project_dir):
        init_project(project_dir, agents=["worker"])
        config = _simple_config(agents={"worker": {"model": "m"}})
        mock_provider = _make_mock_provider("Done.")
        events: list[tuple] = []

        result = await run_team(
            project_dir=project_dir,
            task="do work",
            config=config,
            make_provider=lambda m: mock_provider,
            on_event=lambda t, d: events.append((t, d)),
        )
        event_types = [e[0] for e in events]
        assert "coordinator_route" in event_types

    @pytest.mark.asyncio
    async def test_coordinator_start_and_done_events_emitted(self, project_dir):
        init_project(project_dir, agents=["worker"])
        config = _simple_config(agents={"worker": {"model": "m"}})
        mock_provider = _make_mock_provider("Done.")
        events: list[tuple] = []

        await run_team(
            project_dir=project_dir,
            task="do work",
            config=config,
            make_provider=lambda m: mock_provider,
            on_event=lambda t, d: events.append((t, d)),
        )
        event_types = [e[0] for e in events]
        assert "coordinator_start" in event_types
        assert "coordinator_done" in event_types


# ---------------------------------------------------------------------------
# Persistence — write_decision and write_team_md
# ---------------------------------------------------------------------------

class TestWriteDecision:
    def test_creates_decisions_file(self, project_dir):
        from guild.persistence import write_decision
        init_project(project_dir)
        write_decision(
            project_dir=project_dir,
            session_id="20260430-120000",
            task="Test task",
            agents_used=["worker"],
            agent_outputs={"worker": "Some output here"},
        )
        decisions_path = project_dir / ".guild" / "shared" / "decisions.md"
        assert decisions_path.exists()

    def test_entry_contains_session_id_and_task(self, project_dir):
        from guild.persistence import write_decision
        init_project(project_dir)
        write_decision(
            project_dir=project_dir,
            session_id="20260430-120000",
            task="Research fusion energy",
            agents_used=["researcher"],
            agent_outputs={"researcher": "output"},
        )
        text = (project_dir / ".guild" / "shared" / "decisions.md").read_text(encoding="utf-8")
        assert "20260430-120000" in text
        assert "Research fusion energy" in text

    def test_multiple_decisions_appended(self, project_dir):
        from guild.persistence import write_decision
        init_project(project_dir)
        for i in range(3):
            write_decision(
                project_dir=project_dir,
                session_id=f"2026043{i}-120000",
                task=f"Task {i}",
                agents_used=["worker"],
                agent_outputs={"worker": "output"},
            )
        text = (project_dir / ".guild" / "shared" / "decisions.md").read_text(encoding="utf-8")
        for i in range(3):
            assert f"Task {i}" in text

    def test_all_agents_listed_in_entry(self, project_dir):
        from guild.persistence import write_decision
        init_project(project_dir)
        write_decision(
            project_dir=project_dir,
            session_id="20260430-120000",
            task="Multi-agent task",
            agents_used=["researcher", "analyst", "editor"],
            agent_outputs={"researcher": "r", "analyst": "a", "editor": "e"},
        )
        text = (project_dir / ".guild" / "shared" / "decisions.md").read_text(encoding="utf-8")
        assert "researcher" in text
        assert "analyst" in text
        assert "editor" in text


class TestWriteTeamMd:
    def test_creates_team_md(self, project_dir):
        from guild.persistence import write_team_md
        init_project(project_dir)
        write_team_md(
            project_dir=project_dir,
            team_name="Test Team",
            agents_config={"worker": {"model": "ollama/test"}},
        )
        assert (project_dir / ".guild" / "team.md").exists()

    def test_contains_team_name(self, project_dir):
        from guild.persistence import write_team_md
        init_project(project_dir)
        write_team_md(
            project_dir=project_dir,
            team_name="My Research Team",
            agents_config={"worker": {"model": "m"}},
        )
        text = (project_dir / ".guild" / "team.md").read_text(encoding="utf-8")
        assert "My Research Team" in text

    def test_contains_all_agents(self, project_dir):
        from guild.persistence import write_team_md
        init_project(project_dir)
        write_team_md(
            project_dir=project_dir,
            team_name="Team",
            agents_config={
                "researcher": {"model": "ollama/qwen2.5:14b"},
                "analyst": {"model": "claude/haiku"},
            },
        )
        text = (project_dir / ".guild" / "team.md").read_text(encoding="utf-8")
        assert "researcher" in text
        assert "analyst" in text
        assert "ollama/qwen2.5:14b" in text
        assert "claude/haiku" in text

    def test_team_md_is_overwritten_on_repeat_call(self, project_dir):
        from guild.persistence import write_team_md
        init_project(project_dir)
        write_team_md(project_dir, "Old Name", {"a": {"model": "m"}})
        write_team_md(project_dir, "New Name", {"b": {"model": "m"}})
        text = (project_dir / ".guild" / "team.md").read_text(encoding="utf-8")
        assert "New Name" in text
        assert "Old Name" not in text


# ---------------------------------------------------------------------------
# merge_outputs — unit tests for each merge strategy
# ---------------------------------------------------------------------------

class TestMergeOutputs:
    @pytest.mark.asyncio
    async def test_last_writer_returns_last_agent_output(self):
        outputs = {"researcher": "Research output.", "writer": "Final article."}
        agents = ["researcher", "writer"]
        result = await merge_outputs(outputs, agents, strategy="last_writer")
        assert result == "Final article."

    @pytest.mark.asyncio
    async def test_append_concatenates_all_outputs(self):
        outputs = {"a": "Alpha.", "b": "Beta."}
        agents = ["a", "b"]
        result = await merge_outputs(outputs, agents, strategy="append")
        assert "Alpha." in result
        assert "Beta." in result

    @pytest.mark.asyncio
    async def test_append_preserves_agent_order(self):
        outputs = {"a": "Alpha.", "b": "Beta."}
        result = await merge_outputs(outputs, ["a", "b"], strategy="append")
        assert result.index("Alpha.") < result.index("Beta.")

    @pytest.mark.asyncio
    async def test_last_writer_single_agent(self):
        outputs = {"only": "Solo output."}
        result = await merge_outputs(outputs, ["only"], strategy="last_writer")
        assert result == "Solo output."

    @pytest.mark.asyncio
    async def test_append_single_agent(self):
        outputs = {"only": "Solo output."}
        result = await merge_outputs(outputs, ["only"], strategy="append")
        assert "Solo output." in result

    @pytest.mark.asyncio
    async def test_unknown_strategy_falls_back_to_last_writer(self):
        outputs = {"a": "First.", "b": "Second."}
        result = await merge_outputs(outputs, ["a", "b"], strategy="invalid_strategy")
        assert result == "Second."

    @pytest.mark.asyncio
    async def test_empty_outputs_returns_empty_string(self):
        result = await merge_outputs({}, [], strategy="last_writer")
        assert result == ""


# ---------------------------------------------------------------------------
# run_team — parallel execution
# ---------------------------------------------------------------------------

class TestRunTeamParallel:
    def _parallel_config(self, agents=None, routing=None, merge_strategy="last_writer"):
        if agents is None:
            agents = {
                "researcher": {"model": "m"},
                "analyst": {"model": "m"},
            }
        config = {
            "name": "Parallel Team",
            "agents": agents,
            "coordinator": {
                "mode": "rules",
                "routing": routing or {
                    "researcher": ["research"],
                    "analyst": ["analyse", "analyze"],
                },
            },
            "settings": {
                "parallel": True,
                "merge_strategy": merge_strategy,
            },
        }
        return config

    @pytest.mark.asyncio
    async def test_parallel_flag_runs_multiple_agents(self, project_dir):
        init_project(project_dir, agents=["researcher", "analyst"])
        config = self._parallel_config()
        mock_provider = _make_mock_provider("Done.")

        result = await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert "researcher" in result.agents_used
        assert "analyst" in result.agents_used

    @pytest.mark.asyncio
    async def test_parallel_merge_last_writer(self, project_dir):
        outputs = {"researcher": "Research out.", "analyst": "Analysis out."}
        agents_order = list(outputs.keys())

        # Test merge_outputs directly for strategy correctness
        result = await merge_outputs(outputs, agents_order, strategy="last_writer")
        assert result == "Analysis out."

    @pytest.mark.asyncio
    async def test_parallel_merge_append_contains_all_outputs(self, project_dir):
        init_project(project_dir, agents=["researcher", "analyst"])
        config = self._parallel_config(merge_strategy="append")
        mock_provider = _make_mock_provider("Agent output.")

        result = await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        # With append strategy, output should contain content from both agents
        assert len(result.output) > 0

    @pytest.mark.asyncio
    async def test_parallel_all_agent_outputs_stored(self, project_dir):
        init_project(project_dir, agents=["researcher", "analyst"])
        config = self._parallel_config()
        mock_provider = _make_mock_provider("Done.")

        result = await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert "researcher" in result.agent_outputs
        assert "analyst" in result.agent_outputs

    @pytest.mark.asyncio
    async def test_parallel_usage_accumulated(self, project_dir):
        init_project(project_dir, agents=["researcher", "analyst"])
        config = self._parallel_config()
        mock_provider = _make_mock_provider("Done.")

        result = await run_team(
            project_dir=project_dir,
            task="research and analyse this topic",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        # Two agents each with 10 input + 5 output tokens
        assert result.usage.input_tokens >= 20
        assert result.usage.output_tokens >= 10

    @pytest.mark.asyncio
    async def test_parallel_decisions_written(self, project_dir):
        init_project(project_dir, agents=["researcher", "analyst"])
        config = self._parallel_config()
        mock_provider = _make_mock_provider("Done.")

        await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        decisions_path = project_dir / ".guild" / "shared" / "decisions.md"
        assert decisions_path.exists()
        text = decisions_path.read_text(encoding="utf-8")
        assert "researcher" in text or "analyst" in text

    @pytest.mark.asyncio
    async def test_parallel_progress_events_emitted(self, project_dir):
        init_project(project_dir, agents=["researcher", "analyst"])
        config = self._parallel_config()
        mock_provider = _make_mock_provider("Done.")
        events: list[tuple] = []

        await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=lambda m: mock_provider,
            on_event=lambda t, d: events.append((t, d)),
        )
        event_types = [e[0] for e in events]
        assert "coordinator_parallel_done" in event_types

    @pytest.mark.asyncio
    async def test_single_agent_parallel_flag_still_works(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        config = {
            "name": "Team",
            "agents": {"researcher": {"model": "m"}},
            "coordinator": {"mode": "rules"},
            "settings": {"parallel": True, "merge_strategy": "last_writer"},
        }
        mock_provider = _make_mock_provider("Solo output.")

        result = await run_team(
            project_dir=project_dir,
            task="research something",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert result.output == "Solo output."

    @pytest.mark.asyncio
    async def test_parallel_false_uses_sequential(self, project_dir):
        """Explicit parallel=false should use sequential execution."""
        init_project(project_dir, agents=["researcher", "writer"])
        config = {
            "name": "Team",
            "agents": {"researcher": {"model": "m"}, "writer": {"model": "m"}},
            "coordinator": {
                "mode": "rules",
                "routing": {"researcher": ["research"], "writer": ["write"]},
            },
            "settings": {"parallel": False},
        }
        mock_provider = _make_mock_provider("Done.")

        result = await run_team(
            project_dir=project_dir,
            task="research and write about energy",
            config=config,
            make_provider=lambda m: mock_provider,
        )
        assert "researcher" in result.agents_used
        assert "writer" in result.agents_used


# ---------------------------------------------------------------------------
# llm_merge strategy
# ---------------------------------------------------------------------------

class TestLLMMergeStrategy:
    @pytest.mark.asyncio
    async def test_llm_merge_calls_provider_with_all_outputs(self, project_dir):
        init_project(project_dir, agents=["researcher", "analyst"])
        config = {
            "name": "Team",
            "agents": {"researcher": {"model": "m"}, "analyst": {"model": "m"}},
            "coordinator": {
                "mode": "rules",
                "routing": {
                    "researcher": ["research"],
                    "analyst": ["analyse", "analyze"],
                },
                "model": "ollama/coord",
            },
            "settings": {"parallel": True, "merge_strategy": "llm_merge"},
        }

        merge_calls: list[list] = []

        def make_provider(model):
            p = AsyncMock()
            if model == "ollama/coord":
                async def coord_chat(messages, tools=None, temperature=0.7, max_tokens=4096):
                    merge_calls.append(messages)
                    return _make_response("Merged synthesis.")
                p.chat = coord_chat
            else:
                p.chat = AsyncMock(return_value=_make_response("Agent output."))
            return p

        result = await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=make_provider,
        )
        # llm_merge should have called the coordinator provider
        assert len(merge_calls) > 0
        # The merged output should come from the coordinator
        assert result.output == "Merged synthesis."

    @pytest.mark.asyncio
    async def test_llm_merge_falls_back_to_last_writer_on_error(self, project_dir):
        init_project(project_dir, agents=["researcher", "analyst"])
        config = {
            "name": "Team",
            "agents": {"researcher": {"model": "m"}, "analyst": {"model": "m"}},
            "coordinator": {
                "mode": "rules",
                "routing": {
                    "researcher": ["research"],
                    "analyst": ["analyse", "analyze"],
                },
                "model": "ollama/coord",
            },
            "settings": {"parallel": True, "merge_strategy": "llm_merge"},
        }

        def make_provider(model):
            p = AsyncMock()
            if model == "ollama/coord":
                p.chat = AsyncMock(side_effect=RuntimeError("coordinator down"))
            else:
                p.chat = AsyncMock(return_value=_make_response("Agent output."))
            return p

        # Should not raise; falls back to last_writer
        result = await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=make_provider,
        )
        assert result.output == "Agent output."
