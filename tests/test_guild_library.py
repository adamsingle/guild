"""Milestone 6 — Python Library Interface tests.

Tests the public Guild class API:
  Guild.from_config(), Guild(), team.add_agent(), team.run(),
  team.stream(), team.register_tool(), and the @tool decorator.

All async tests use ScriptedProvider injected via team._make_provider.
No live LLM calls.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from guild.persistence import init_project
from guild.providers import ProviderResponse, ToolCall, TokenUsage


# ---------------------------------------------------------------------------
# Scripted provider (same pattern as integration tests)
# ---------------------------------------------------------------------------

class ScriptedProvider:
    def __init__(self, script: list):
        self._script = list(script)
        self._index = 0
        self.call_log: list = []

    async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
        self.call_log.append(list(messages))
        if self._index >= len(self._script):
            return ProviderResponse("", [], "stop", TokenUsage(0, 0), {})
        item = self._script[self._index]
        self._index += 1
        if isinstance(item, str):
            return ProviderResponse(item, [], "stop", TokenUsage(10, 5), {})
        return ProviderResponse("", item, "tool_calls", TokenUsage(20, 15), {})


def wiki_call(slug, type_, title, tags, content):
    return ToolCall(
        name="write_wiki_page",
        arguments={
            "slug": slug, "type": type_,
            "metadata": {"title": title, "tags": tags, "status": "active", "confidence": "high"},
            "content": content,
        },
        call_id=f"call-{slug}",
    )


def _make_guild_yaml(path: Path, name="Test Team", agents=None, model="mock/model"):
    agents = agents or ["researcher"]
    lines = [f"name: {name}", "agents:"]
    for agent in agents:
        lines += [f"  {agent}:", f"    model: {model}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# TestGuildFromConfig
# ---------------------------------------------------------------------------

class TestGuildFromConfig:
    def test_loads_name(self, tmp_path):
        _make_guild_yaml(tmp_path / "guild.yaml", name="My Wiki Team")
        from guild import Guild
        team = Guild.from_config(tmp_path / "guild.yaml")
        assert team._name == "My Wiki Team"

    def test_loads_agents(self, tmp_path):
        _make_guild_yaml(tmp_path / "guild.yaml", agents=["researcher", "editor"])
        from guild import Guild
        team = Guild.from_config(tmp_path / "guild.yaml")
        config = team._build_config()
        assert "researcher" in config["agents"]
        assert "editor" in config["agents"]

    def test_project_dir_defaults_to_yaml_parent(self, tmp_path):
        _make_guild_yaml(tmp_path / "guild.yaml")
        from guild import Guild
        team = Guild.from_config(tmp_path / "guild.yaml")
        assert team._project_dir == tmp_path

    def test_explicit_project_dir_overrides_default(self, tmp_path):
        other = tmp_path / "project"
        other.mkdir()
        _make_guild_yaml(tmp_path / "guild.yaml")
        from guild import Guild
        team = Guild.from_config(tmp_path / "guild.yaml", project_dir=other)
        assert team._project_dir == other

    def test_raises_on_missing_file(self, tmp_path):
        from guild import Guild
        with pytest.raises(FileNotFoundError):
            Guild.from_config(tmp_path / "nonexistent.yaml")


# ---------------------------------------------------------------------------
# TestGuildProgrammatic
# ---------------------------------------------------------------------------

class TestGuildProgrammatic:
    def test_name_stored(self, tmp_path):
        from guild import Guild
        team = Guild(name="Dev Team", project_dir=tmp_path)
        assert team._name == "Dev Team"

    def test_add_agent_appears_in_config(self, tmp_path):
        from guild import Guild
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("analyst", model="ollama/qwen2.5:14b")
        config = team._build_config()
        assert "analyst" in config["agents"]
        assert config["agents"]["analyst"]["model"] == "ollama/qwen2.5:14b"

    def test_add_agent_writes_charter_file(self, tmp_path):
        from guild import Guild
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("analyst", model="ollama/qwen2.5:14b",
                       charter="You are an analyst.")
        charter = tmp_path / ".guild" / "agents" / "analyst.charter.md"
        assert charter.exists()
        assert "analyst" in charter.read_text(encoding="utf-8")

    def test_add_agent_no_charter_does_not_create_file(self, tmp_path):
        from guild import Guild
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("analyst", model="ollama/qwen2.5:14b")
        charter = tmp_path / ".guild" / "agents" / "analyst.charter.md"
        assert not charter.exists()

    def test_add_agent_optional_params(self, tmp_path):
        from guild import Guild
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent(
            "analyst", model="ollama/qwen2.5:14b",
            tools=["read_file", "write_wiki_page"],
            temperature=0.3,
            max_tokens=2048,
        )
        cfg = team._build_config()["agents"]["analyst"]
        assert cfg["tools"] == ["read_file", "write_wiki_page"]
        assert cfg["temperature"] == 0.3
        assert cfg["max_tokens"] == 2048

    def test_coordinator_model_in_config(self, tmp_path):
        from guild import Guild
        team = Guild(name="Team", coordinator_model="ollama/qwen2.5:14b",
                     project_dir=tmp_path)
        config = team._build_config()
        assert config["coordinator"]["model"] == "ollama/qwen2.5:14b"


# ---------------------------------------------------------------------------
# TestGuildRun
# ---------------------------------------------------------------------------

class TestGuildRun:
    @pytest.mark.asyncio
    async def test_run_returns_run_result(self, tmp_path):
        from guild import Guild, RunResult
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider(["Task complete."])
        team._make_provider = lambda model: provider

        result = await team.run("Do something")
        assert isinstance(result, RunResult)

    @pytest.mark.asyncio
    async def test_run_result_output(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider(["Research complete."])
        team._make_provider = lambda model: provider

        result = await team.run("Research something")
        assert result.output == "Research complete."

    @pytest.mark.asyncio
    async def test_run_result_agent_outputs(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider(["Output from researcher."])
        team._make_provider = lambda model: provider

        result = await team.run("Research something")
        assert "researcher" in result.agent_outputs
        assert result.agent_outputs["researcher"] == "Output from researcher."

    @pytest.mark.asyncio
    async def test_run_result_decisions_captures_this_run(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider(["Done."])
        team._make_provider = lambda model: provider

        result = await team.run("Research quantum computing")
        # Decisions written by this run should be in result.decisions
        assert "researcher" in result.decisions

    @pytest.mark.asyncio
    async def test_run_result_usage(self, tmp_path):
        from guild import Guild
        from guild.providers import TokenUsage
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider(["Done."])
        team._make_provider = lambda model: provider

        result = await team.run("Do something")
        assert isinstance(result.usage, TokenUsage)

    @pytest.mark.asyncio
    async def test_run_agent_override(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher", "editor"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        team.add_agent("editor", model="mock")
        provider = ScriptedProvider(["Editor output."])
        team._make_provider = lambda model: provider

        result = await team.run("do anything", agent="editor")
        assert result.agent_outputs.get("editor") == "Editor output."
        assert "researcher" not in result.agent_outputs

    @pytest.mark.asyncio
    async def test_run_writes_wiki_page(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider([
            [wiki_call("fusion-energy", "concept", "Fusion Energy",
                       ["energy", "physics"], "Fusion content.")],
            "Wiki page written.",
        ])
        team._make_provider = lambda model: provider

        await team.run("Document fusion energy")
        page = tmp_path / "wiki" / "concepts" / "fusion-energy.md"
        assert page.exists()


# ---------------------------------------------------------------------------
# TestGuildStream
# ---------------------------------------------------------------------------

class TestGuildStream:
    @pytest.mark.asyncio
    async def test_stream_yields_agent_start(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider(["Done."])
        team._make_provider = lambda model: provider

        events = [e async for e in team.stream("Do something")]
        types = [e.type for e in events]
        assert "agent_start" in types

    @pytest.mark.asyncio
    async def test_stream_yields_agent_response(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider(["Analysis complete."])
        team._make_provider = lambda model: provider

        events = [e async for e in team.stream("Analyse something")]
        response_events = [e for e in events if e.type == "agent_response"]
        assert len(response_events) >= 1
        assert response_events[-1].content == "Analysis complete."

    @pytest.mark.asyncio
    async def test_stream_yields_tool_call(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider([
            [wiki_call("test-page", "concept", "Test", ["test"], "Content.")],
            "Done.",
        ])
        team._make_provider = lambda model: provider

        events = [e async for e in team.stream("Write a wiki page")]
        tool_events = [e for e in events if e.type == "tool_call"]
        assert len(tool_events) >= 1
        assert tool_events[0].tool == "write_wiki_page"

    @pytest.mark.asyncio
    async def test_stream_agent_name_on_events(self, tmp_path):
        from guild import Guild
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")
        provider = ScriptedProvider(["Done."])
        team._make_provider = lambda model: provider

        events = [e async for e in team.stream("Do something")]
        start_events = [e for e in events if e.type == "agent_start"]
        assert start_events[0].agent == "researcher"


# ---------------------------------------------------------------------------
# TestToolDecorator
# ---------------------------------------------------------------------------

class TestToolDecorator:
    def test_decorator_marks_function(self):
        from guild import tool
        @tool
        def my_tool(query: str) -> str:
            """Search for something."""
            return f"result: {query}"

        assert hasattr(my_tool, "_guild_tool_def")
        assert my_tool._guild_tool_def.name == "my_tool"

    def test_decorator_uses_docstring_as_description(self):
        from guild import tool
        @tool
        def my_tool(query: str) -> str:
            """Search for something useful."""
            return query

        assert my_tool._guild_tool_def.description == "Search for something useful."

    def test_decorator_infers_string_parameter(self):
        from guild import tool
        @tool
        def my_tool(query: str) -> str:
            """A tool."""
            return query

        props = my_tool._guild_tool_def.parameters["properties"]
        assert props["query"]["type"] == "string"

    def test_decorator_infers_int_parameter(self):
        from guild import tool
        @tool
        def my_tool(count: int) -> str:
            """A tool."""
            return str(count)

        props = my_tool._guild_tool_def.parameters["properties"]
        assert props["count"]["type"] == "integer"

    def test_decorator_preserves_function_behaviour(self):
        from guild import tool
        @tool
        def add(a: int, b: int) -> str:
            """Add two numbers."""
            return str(a + b)

        assert add(2, 3) == "5"

    def test_decorator_required_params(self):
        from guild import tool
        @tool
        def my_tool(required_param: str) -> str:
            """A tool."""
            return required_param

        required = my_tool._guild_tool_def.parameters.get("required", [])
        assert "required_param" in required


# ---------------------------------------------------------------------------
# TestRegisterTool
# ---------------------------------------------------------------------------

class TestRegisterTool:
    def test_register_tool_stored_on_instance(self, tmp_path):
        from guild import Guild, tool
        team = Guild(name="Team", project_dir=tmp_path)

        @tool
        def my_custom_tool(query: str) -> str:
            """A custom tool."""
            return f"custom: {query}"

        team.register_tool(my_custom_tool)
        assert my_custom_tool in team._custom_tools

    @pytest.mark.asyncio
    async def test_registered_tool_callable_during_run(self, tmp_path):
        from guild import Guild, tool
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")

        call_log = []

        @tool
        def lookup_fact(topic: str) -> str:
            """Look up a fact about a topic."""
            call_log.append(topic)
            return f"fact about {topic}"

        team.register_tool(lookup_fact)

        provider = ScriptedProvider([
            [ToolCall(name="lookup_fact", arguments={"topic": "fusion"}, call_id="c1")],
            "Got the fact.",
        ])
        team._make_provider = lambda model: provider

        result = await team.run("Research fusion")
        assert len(call_log) == 1
        assert call_log[0] == "fusion"

    @pytest.mark.asyncio
    async def test_registered_tool_result_fed_back_to_llm(self, tmp_path):
        from guild import Guild, tool
        init_project(tmp_path, agents=["researcher"])
        team = Guild(name="Team", project_dir=tmp_path)
        team.add_agent("researcher", model="mock")

        @tool
        def get_data(key: str) -> str:
            """Get data by key."""
            return f"data:{key}"

        team.register_tool(get_data)

        provider = ScriptedProvider([
            [ToolCall(name="get_data", arguments={"key": "x"}, call_id="c1")],
            "Done.",
        ])
        team._make_provider = lambda model: provider

        await team.run("Get data")
        # Second LLM call must have received the tool result in messages
        second_call_messages = provider.call_log[1]
        all_content = " ".join(
            str(getattr(m, "content", "") or "") for m in second_call_messages
        )
        assert "data:x" in all_content
