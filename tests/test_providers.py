"""Tests for guild.providers — all use recorded fixtures, no live API calls."""

import json
from unittest.mock import MagicMock, patch

import pytest

from guild.providers import (
    AnthropicProvider,
    GeminiProvider,
    Message,
    OllamaProvider,
    OpenAIProvider,
    ProviderResponse,
    ToolCall,
    ToolDef,
    TokenUsage,
    get_provider,
)
from tests.conftest import load_fixture, MockHTTPResponse


# ---------------------------------------------------------------------------
# Shared tool definition used across provider tests
# ---------------------------------------------------------------------------

WRITE_WIKI_TOOL = ToolDef(
    name="write_wiki_page",
    description="Create or fully replace a wiki page.",
    parameters={
        "type": "object",
        "properties": {
            "slug": {"type": "string"},
            "type": {"type": "string"},
            "metadata": {"type": "object"},
            "content": {"type": "string"},
        },
        "required": ["slug", "type", "metadata", "content"],
    },
)


# ---------------------------------------------------------------------------
# get_provider factory
# ---------------------------------------------------------------------------

class TestGetProvider:
    def test_ollama_prefix_returns_ollama_provider(self):
        p = get_provider("ollama/qwen2.5:14b")
        assert isinstance(p, OllamaProvider)
        assert p.model == "qwen2.5:14b"

    def test_claude_prefix_returns_anthropic_provider(self):
        p = get_provider("claude/claude-haiku-4-5")
        assert isinstance(p, AnthropicProvider)
        assert p.model == "claude-haiku-4-5"

    def test_gemini_prefix_returns_gemini_provider(self):
        p = get_provider("gemini/gemini-2.0-flash")
        assert isinstance(p, GeminiProvider)
        assert p.model == "gemini-2.0-flash"

    def test_openai_prefix_returns_openai_provider(self):
        p = get_provider("openai/gpt-4o")
        assert isinstance(p, OpenAIProvider)
        assert p.model == "gpt-4o"

    def test_unknown_prefix_raises_value_error(self):
        with pytest.raises(ValueError, match="Unknown provider"):
            get_provider("unknown/model")

    def test_missing_slash_raises_value_error(self):
        with pytest.raises(ValueError, match="provider/model"):
            get_provider("just-a-model")


# ---------------------------------------------------------------------------
# ProviderResponse dataclass
# ---------------------------------------------------------------------------

class TestProviderResponse:
    def test_has_required_fields(self):
        resp = ProviderResponse(
            content="hello",
            tool_calls=[],
            finish_reason="stop",
            usage=TokenUsage(input_tokens=5, output_tokens=3),
            raw={},
        )
        assert resp.content == "hello"
        assert resp.tool_calls == []
        assert resp.finish_reason == "stop"
        assert resp.usage.input_tokens == 5
        assert resp.usage.output_tokens == 3
        assert resp.raw == {}

    def test_tool_call_has_name_and_arguments(self):
        tc = ToolCall(name="write_wiki_page", arguments={"slug": "foo"}, call_id="id1")
        assert tc.name == "write_wiki_page"
        assert tc.arguments["slug"] == "foo"
        assert tc.call_id == "id1"


# ---------------------------------------------------------------------------
# OllamaProvider
# ---------------------------------------------------------------------------

class TestOllamaProvider:
    def _make_provider(self, host="http://localhost:11434"):
        return OllamaProvider(model="qwen2.5:14b", host=host)

    def test_default_host(self):
        p = OllamaProvider(model="qwen2.5:14b")
        assert p.host == "http://localhost:11434"

    def test_custom_host(self):
        p = OllamaProvider(model="qwen2.5:14b", host="http://myhost:11434")
        assert p.host == "http://myhost:11434"

    @pytest.mark.asyncio
    async def test_chat_simple_response(self):
        fixture = load_fixture("ollama", "chat_simple")
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]

        with patch("urllib.request.urlopen", return_value=MockHTTPResponse(fixture)):
            resp = await provider.chat(messages)

        assert isinstance(resp, ProviderResponse)
        assert resp.content == "Hello! How can I help you today?"
        assert resp.tool_calls == []
        assert resp.finish_reason == "stop"
        assert resp.usage.input_tokens == 12
        assert resp.usage.output_tokens == 9
        assert "message" in resp.raw

    @pytest.mark.asyncio
    async def test_chat_tool_call_response(self):
        fixture = load_fixture("ollama", "chat_tool_call")
        provider = self._make_provider()
        messages = [Message(role="user", content="Write a wiki page")]

        with patch("urllib.request.urlopen", return_value=MockHTTPResponse(fixture)):
            resp = await provider.chat(messages, tools=[WRITE_WIKI_TOOL])

        assert resp.finish_reason == "tool_calls"
        assert len(resp.tool_calls) == 1
        tc = resp.tool_calls[0]
        assert tc.name == "write_wiki_page"
        assert tc.arguments["slug"] == "test-entity"
        assert tc.arguments["type"] == "entity"
        assert resp.content == ""

    @pytest.mark.asyncio
    async def test_tools_serialised_in_request(self):
        fixture = load_fixture("ollama", "chat_simple")
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]
        captured = {}

        def fake_urlopen(req, **kwargs):
            body = json.loads(req.data.decode())
            captured["body"] = body
            return MockHTTPResponse(fixture)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            await provider.chat(messages, tools=[WRITE_WIKI_TOOL])

        assert "tools" in captured["body"]
        assert captured["body"]["tools"][0]["function"]["name"] == "write_wiki_page"

    @pytest.mark.asyncio
    async def test_messages_serialised_correctly(self):
        fixture = load_fixture("ollama", "chat_simple")
        provider = self._make_provider()
        messages = [
            Message(role="system", content="You are helpful."),
            Message(role="user", content="Hello"),
        ]
        captured = {}

        def fake_urlopen(req, **kwargs):
            body = json.loads(req.data.decode())
            captured["body"] = body
            return MockHTTPResponse(fixture)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            await provider.chat(messages)

        sent = captured["body"]["messages"]
        assert sent[0]["role"] == "system"
        assert sent[1]["role"] == "user"

    @pytest.mark.asyncio
    async def test_http_error_returns_error_response(self):
        import urllib.error
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]

        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("connection refused")):
            resp = await provider.chat(messages)

        assert resp.finish_reason == "error"
        assert "error" in resp.raw


# ---------------------------------------------------------------------------
# AnthropicProvider
# ---------------------------------------------------------------------------

class TestAnthropicProvider:
    def _make_provider(self):
        return AnthropicProvider(model="claude-haiku-4-5", api_key="test-key")

    @pytest.mark.asyncio
    async def test_chat_simple_response(self):
        fixture = load_fixture("claude", "chat_simple")
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]

        with patch.object(provider, "_call_api", return_value=fixture):
            resp = await provider.chat(messages)

        assert resp.content == "Hello! How can I help you today?"
        assert resp.tool_calls == []
        assert resp.finish_reason == "stop"
        assert resp.usage.input_tokens == 12
        assert resp.usage.output_tokens == 9

    @pytest.mark.asyncio
    async def test_chat_tool_call_normalised(self):
        fixture = load_fixture("claude", "chat_tool_call")
        provider = self._make_provider()
        messages = [Message(role="user", content="Write a wiki page")]

        with patch.object(provider, "_call_api", return_value=fixture):
            resp = await provider.chat(messages, tools=[WRITE_WIKI_TOOL])

        assert resp.finish_reason == "tool_calls"
        assert len(resp.tool_calls) == 1
        tc = resp.tool_calls[0]
        assert tc.name == "write_wiki_page"
        assert tc.arguments["slug"] == "test-entity"
        assert tc.call_id == "toolu_01A09q90qw90lq917835lq9"

    @pytest.mark.asyncio
    async def test_tools_translated_to_anthropic_format(self):
        fixture = load_fixture("claude", "chat_simple")
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]
        captured = {}

        def fake_call(payload):
            captured["payload"] = payload
            return fixture

        with patch.object(provider, "_call_api", side_effect=fake_call):
            await provider.chat(messages, tools=[WRITE_WIKI_TOOL])

        tools = captured["payload"]["tools"]
        assert tools[0]["name"] == "write_wiki_page"
        assert "input_schema" in tools[0]

    @pytest.mark.asyncio
    async def test_system_message_extracted_to_top_level(self):
        fixture = load_fixture("claude", "chat_simple")
        provider = self._make_provider()
        messages = [
            Message(role="system", content="You are helpful."),
            Message(role="user", content="Hello"),
        ]
        captured = {}

        def fake_call(payload):
            captured["payload"] = payload
            return fixture

        with patch.object(provider, "_call_api", side_effect=fake_call):
            await provider.chat(messages)

        assert captured["payload"]["system"] == "You are helpful."
        assert all(m["role"] != "system" for m in captured["payload"]["messages"])


# ---------------------------------------------------------------------------
# GeminiProvider
# ---------------------------------------------------------------------------

class TestGeminiProvider:
    def _make_provider(self):
        return GeminiProvider(model="gemini-2.0-flash", api_key="test-key")

    @pytest.mark.asyncio
    async def test_chat_simple_response(self):
        fixture = load_fixture("gemini", "chat_simple")
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]

        with patch.object(provider, "_call_api", return_value=fixture):
            resp = await provider.chat(messages)

        assert resp.content == "Hello! How can I help you today?"
        assert resp.tool_calls == []
        assert resp.finish_reason == "stop"
        assert resp.usage.input_tokens == 12
        assert resp.usage.output_tokens == 9

    @pytest.mark.asyncio
    async def test_chat_tool_call_normalised(self):
        fixture = load_fixture("gemini", "chat_tool_call")
        provider = self._make_provider()
        messages = [Message(role="user", content="Write a wiki page")]

        with patch.object(provider, "_call_api", return_value=fixture):
            resp = await provider.chat(messages, tools=[WRITE_WIKI_TOOL])

        assert resp.finish_reason == "tool_calls"
        assert len(resp.tool_calls) == 1
        tc = resp.tool_calls[0]
        assert tc.name == "write_wiki_page"
        assert tc.arguments["slug"] == "test-entity"

    @pytest.mark.asyncio
    async def test_tools_translated_to_gemini_format(self):
        fixture = load_fixture("gemini", "chat_simple")
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]
        captured = {}

        def fake_call(payload):
            captured["payload"] = payload
            return fixture

        with patch.object(provider, "_call_api", side_effect=fake_call):
            await provider.chat(messages, tools=[WRITE_WIKI_TOOL])

        tools = captured["payload"]["tools"]
        fn_decls = tools[0]["functionDeclarations"]
        assert fn_decls[0]["name"] == "write_wiki_page"

    @pytest.mark.asyncio
    async def test_messages_converted_to_gemini_roles(self):
        fixture = load_fixture("gemini", "chat_simple")
        provider = self._make_provider()
        messages = [
            Message(role="system", content="You are helpful."),
            Message(role="user", content="Hello"),
        ]
        captured = {}

        def fake_call(payload):
            captured["payload"] = payload
            return fixture

        with patch.object(provider, "_call_api", side_effect=fake_call):
            await provider.chat(messages)

        contents = captured["payload"]["contents"]
        roles = [m["role"] for m in contents]
        assert "model" not in roles or "assistant" not in roles
        assert "user" in roles


# ---------------------------------------------------------------------------
# OpenAIProvider
# ---------------------------------------------------------------------------

class TestOpenAIProvider:
    def _make_provider(self):
        return OpenAIProvider(model="gpt-4o", api_key="test-key")

    @pytest.mark.asyncio
    async def test_chat_simple_response(self):
        fixture = load_fixture("openai", "chat_simple")
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]

        with patch.object(provider, "_call_api", return_value=fixture):
            resp = await provider.chat(messages)

        assert resp.content == "Hello! How can I help you today?"
        assert resp.tool_calls == []
        assert resp.finish_reason == "stop"
        assert resp.usage.input_tokens == 12
        assert resp.usage.output_tokens == 9

    @pytest.mark.asyncio
    async def test_chat_tool_call_normalised(self):
        fixture = load_fixture("openai", "chat_tool_call")
        provider = self._make_provider()
        messages = [Message(role="user", content="Write a wiki page")]

        with patch.object(provider, "_call_api", return_value=fixture):
            resp = await provider.chat(messages, tools=[WRITE_WIKI_TOOL])

        assert resp.finish_reason == "tool_calls"
        assert len(resp.tool_calls) == 1
        tc = resp.tool_calls[0]
        assert tc.name == "write_wiki_page"
        assert tc.arguments["slug"] == "test-entity"
        assert tc.call_id == "call_abc123"

    @pytest.mark.asyncio
    async def test_tools_translated_to_openai_format(self):
        fixture = load_fixture("openai", "chat_simple")
        provider = self._make_provider()
        messages = [Message(role="user", content="Hello")]
        captured = {}

        def fake_call(payload):
            captured["payload"] = payload
            return fixture

        with patch.object(provider, "_call_api", side_effect=fake_call):
            await provider.chat(messages, tools=[WRITE_WIKI_TOOL])

        tools = captured["payload"]["tools"]
        assert tools[0]["type"] == "function"
        assert tools[0]["function"]["name"] == "write_wiki_page"
