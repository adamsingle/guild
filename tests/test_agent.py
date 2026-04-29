"""Tests for guild.agent — agentic loop, tool dispatch, session history write."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from guild.agent import run_agent, AgentResult
from guild.persistence import init_project, write_session_history
from guild.providers import Message, ProviderResponse, ToolCall, TokenUsage
from guild.tools import write_wiki_page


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


def _make_tool_call_response(name, arguments):
    tc = ToolCall(name=name, arguments=arguments, call_id="call-1")
    return _make_response(content="", tool_calls=[tc], finish_reason="tool_calls")


# ---------------------------------------------------------------------------
# run_agent — basic flow
# ---------------------------------------------------------------------------

class TestRunAgentBasicFlow:
    @pytest.mark.asyncio
    async def test_returns_agent_result(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(return_value=_make_response("Task complete."))

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Write a summary",
            provider=mock_provider,
        )
        assert isinstance(result, AgentResult)

    @pytest.mark.asyncio
    async def test_result_contains_output(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(return_value=_make_response("Task complete."))

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Write a summary",
            provider=mock_provider,
        )
        assert result.output == "Task complete."

    @pytest.mark.asyncio
    async def test_llm_called_with_assembled_context(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        # Put something in shared context to verify it reaches the LLM
        (project_dir / ".guild" / "shared" / "context.md").write_text(
            "Project context: UNIQUE_MARKER_XJ9", encoding="utf-8"
        )
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(return_value=_make_response("Done."))

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Do something",
            provider=mock_provider,
        )

        call_args = mock_provider.chat.call_args
        messages = call_args[0][0]
        all_content = " ".join(m.content for m in messages)
        assert "UNIQUE_MARKER_XJ9" in all_content

    @pytest.mark.asyncio
    async def test_task_included_in_messages(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(return_value=_make_response("Done."))

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="TASK_UNIQUE_XQ7",
            provider=mock_provider,
        )
        call_args = mock_provider.chat.call_args
        messages = call_args[0][0]
        user_messages = [m for m in messages if m.role == "user"]
        assert any("TASK_UNIQUE_XQ7" in m.content for m in user_messages)

    @pytest.mark.asyncio
    async def test_writes_session_history_after_task(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(return_value=_make_response("Done."))

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Investigate something",
            provider=mock_provider,
        )
        history_path = project_dir / ".guild" / "agents" / "researcher.history.md"
        assert history_path.exists()
        text = history_path.read_text(encoding="utf-8")
        assert "Investigate something" in text

    @pytest.mark.asyncio
    async def test_result_contains_token_usage(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(return_value=_make_response("Done."))

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Do something",
            provider=mock_provider,
        )
        assert result.usage.input_tokens >= 0
        assert result.usage.output_tokens >= 0


# ---------------------------------------------------------------------------
# run_agent — tool call loop
# ---------------------------------------------------------------------------

class TestRunAgentToolLoop:
    @pytest.mark.asyncio
    async def test_executes_write_wiki_page_tool_call(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        # First call returns a tool call; second call returns final answer
        mock_provider.chat = AsyncMock(side_effect=[
            _make_tool_call_response("write_wiki_page", {
                "slug": "org-alpha",
                "type": "entity",
                "metadata": {"title": "Org Alpha", "tags": ["finance"], "status": "active", "confidence": "high"},
                "content": "Org Alpha is a shell company.",
            }),
            _make_response("Done writing wiki."),
        ])

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Research Org Alpha",
            provider=mock_provider,
        )
        # The wiki page must have been created
        page = project_dir / "wiki" / "entities" / "org-alpha.md"
        assert page.exists()
        assert mock_provider.chat.call_count == 2

    @pytest.mark.asyncio
    async def test_tool_result_sent_back_to_llm(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(side_effect=[
            _make_tool_call_response("write_wiki_page", {
                "slug": "test-page",
                "type": "entity",
                "metadata": {"title": "Test", "tags": [], "status": "active", "confidence": "high"},
                "content": "Body.",
            }),
            _make_response("Done."),
        ])

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Do something",
            provider=mock_provider,
        )
        # Second LLM call must include a tool-result message
        second_call_messages = mock_provider.chat.call_args_list[1][0][0]
        tool_result_messages = [m for m in second_call_messages if m.role == "tool"]
        assert len(tool_result_messages) == 1

    @pytest.mark.asyncio
    async def test_multiple_sequential_tool_calls(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(side_effect=[
            _make_tool_call_response("write_wiki_page", {
                "slug": "page-one",
                "type": "entity",
                "metadata": {"title": "Page One", "tags": [], "status": "active", "confidence": "high"},
                "content": "One.",
            }),
            _make_tool_call_response("write_wiki_page", {
                "slug": "page-two",
                "type": "entity",
                "metadata": {"title": "Page Two", "tags": [], "status": "active", "confidence": "high"},
                "content": "Two.",
            }),
            _make_response("All done."),
        ])

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Write two pages",
            provider=mock_provider,
        )
        assert (project_dir / "wiki" / "entities" / "page-one.md").exists()
        assert (project_dir / "wiki" / "entities" / "page-two.md").exists()
        assert result.output == "All done."
        assert mock_provider.chat.call_count == 3

    @pytest.mark.asyncio
    async def test_unknown_tool_returns_error_to_llm(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(side_effect=[
            _make_tool_call_response("nonexistent_tool", {"arg": "val"}),
            _make_response("Handled the error."),
        ])

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Try a bad tool",
            provider=mock_provider,
        )
        # Second call must include a tool-result message with an error
        second_call_messages = mock_provider.chat.call_args_list[1][0][0]
        tool_result_messages = [m for m in second_call_messages if m.role == "tool"]
        assert len(tool_result_messages) == 1
        assert "error" in tool_result_messages[0].content.lower() or "unknown" in tool_result_messages[0].content.lower()


# ---------------------------------------------------------------------------
# run_agent — safety limits
# ---------------------------------------------------------------------------

class TestRunAgentSafetyLimits:
    @pytest.mark.asyncio
    async def test_max_tool_rounds_stops_loop(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        # Always returns a tool call — would loop forever without the limit
        mock_provider.chat = AsyncMock(return_value=_make_tool_call_response("write_wiki_page", {
            "slug": "endless",
            "type": "entity",
            "metadata": {"title": "E", "tags": [], "status": "active", "confidence": "high"},
            "content": "Body.",
        }))

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Loop forever",
            provider=mock_provider,
            max_tool_rounds=3,
        )
        assert mock_provider.chat.call_count <= 4  # 3 tool rounds + 1 final or fewer
        assert result is not None  # returns partial result, doesn't crash

    @pytest.mark.asyncio
    async def test_partial_result_written_to_history_on_limit(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(return_value=_make_tool_call_response("write_wiki_page", {
            "slug": "endless",
            "type": "entity",
            "metadata": {"title": "E", "tags": [], "status": "active", "confidence": "high"},
            "content": "Body.",
        }))

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Loop forever",
            provider=mock_provider,
            max_tool_rounds=2,
        )
        history_path = project_dir / ".guild" / "agents" / "researcher.history.md"
        assert history_path.exists()


# ---------------------------------------------------------------------------
# run_agent — wiki integration
# ---------------------------------------------------------------------------

class TestRunAgentWikiIntegration:
    @pytest.mark.asyncio
    async def test_wiki_pages_in_context_reach_llm(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        write_wiki_page(
            slug="suspect-corp",
            type="entity",
            metadata={"title": "Suspect Corp", "tags": ["finance", "suspect"], "status": "active", "confidence": "high"},
            content="UNIQUE_WIKI_CONTENT_Z9X.",
            wiki_dir=project_dir / "wiki",
        )
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(return_value=_make_response("Done."))

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="investigate suspect-corp finances",
            provider=mock_provider,
        )
        messages = mock_provider.chat.call_args[0][0]
        all_content = " ".join(m.content for m in messages)
        assert "UNIQUE_WIKI_CONTENT_Z9X" in all_content

    @pytest.mark.asyncio
    async def test_result_tracks_wiki_pages_written(self, project_dir):
        init_project(project_dir, agents=["researcher"])
        mock_provider = AsyncMock()
        mock_provider.chat = AsyncMock(side_effect=[
            _make_tool_call_response("write_wiki_page", {
                "slug": "new-entity",
                "type": "entity",
                "metadata": {"title": "New Entity", "tags": [], "status": "active", "confidence": "medium"},
                "content": "Content.",
            }),
            _make_response("Done."),
        ])

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Research new entity",
            provider=mock_provider,
        )
        assert "new-entity" in result.wiki_pages_written
