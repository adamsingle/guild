"""Provider abstraction layer — normalise all LLMs to a single chat interface.

All providers implement:
    async def chat(messages, tools, temperature, max_tokens) -> ProviderResponse

OllamaProvider uses stdlib urllib (zero extra dependencies).
AnthropicProvider, GeminiProvider, OpenAIProvider delegate HTTP to their
respective SDKs, which are optional extras — ImportError is raised with a
clear install hint if the SDK is missing.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Shared data types
# ---------------------------------------------------------------------------

@dataclass
class Message:
    role: str    # "system" | "user" | "assistant" | "tool"
    content: str
    tool_call_id: str | None = None   # populated for role="tool" result messages
    name: str | None = None           # tool name for role="tool" messages
    tool_calls: list["ToolCall"] | None = None  # populated for role="assistant" messages that made tool calls


@dataclass
class ToolDef:
    name: str
    description: str
    parameters: dict   # JSON Schema object


@dataclass
class ToolCall:
    name: str
    arguments: dict
    call_id: str = ""


@dataclass
class TokenUsage:
    input_tokens: int
    output_tokens: int


@dataclass
class ProviderResponse:
    content: str
    tool_calls: list[ToolCall]
    finish_reason: str    # "stop" | "tool_calls" | "max_tokens" | "error"
    usage: TokenUsage
    raw: dict


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class Provider(ABC):
    @abstractmethod
    async def chat(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> ProviderResponse:
        ...


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def get_provider(provider_string: str, **kwargs: Any) -> Provider:
    """Parse 'provider/model' and return the appropriate Provider instance.

    Extra kwargs are forwarded to the provider constructor (e.g. api_key).
    """
    if "/" not in provider_string:
        raise ValueError(
            f"provider_string must be in 'provider/model' format, got: {provider_string!r}"
        )
    prefix, model = provider_string.split("/", 1)
    mapping = {
        "ollama": OllamaProvider,
        "claude": AnthropicProvider,
        "gemini": GeminiProvider,
        "openai": OpenAIProvider,
    }
    if prefix not in mapping:
        raise ValueError(
            f"Unknown provider {prefix!r}. Supported: {', '.join(mapping)}"
        )
    return mapping[prefix](model=model, **kwargs)


# ---------------------------------------------------------------------------
# OllamaProvider — stdlib urllib, zero dependencies
# ---------------------------------------------------------------------------

class OllamaProvider(Provider):
    def __init__(self, model: str, host: str = "http://localhost:11434"):
        self.model = model
        self.host = host

    async def chat(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> ProviderResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [self._serialise_message(m) for m in messages],
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if tools:
            payload["tools"] = [self._serialise_tool(t) for t in tools]

        try:
            raw = self._http_post(f"{self.host}/api/chat", payload)
        except urllib.error.URLError as exc:
            return ProviderResponse(
                content="",
                tool_calls=[],
                finish_reason="error",
                usage=TokenUsage(0, 0),
                raw={"error": str(exc)},
            )

        msg = raw.get("message", {})
        content = msg.get("content", "")
        raw_tool_calls = msg.get("tool_calls") or []

        tool_calls = [
            ToolCall(
                name=tc["function"]["name"],
                arguments=tc["function"].get("arguments", {}),
            )
            for tc in raw_tool_calls
        ]
        finish_reason = "tool_calls" if tool_calls else "stop"

        return ProviderResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=TokenUsage(
                input_tokens=raw.get("prompt_eval_count", 0),
                output_tokens=raw.get("eval_count", 0),
            ),
            raw=raw,
        )

    @staticmethod
    def _serialise_message(m: Message) -> dict:
        d: dict[str, Any] = {"role": m.role, "content": m.content}
        if m.tool_call_id:
            d["tool_call_id"] = m.tool_call_id
        if m.tool_calls:
            d["tool_calls"] = [
                {
                    "type": "function",
                    "function": {"name": tc.name, "arguments": tc.arguments},
                }
                for tc in m.tool_calls
            ]
        return d

    @staticmethod
    def _serialise_tool(t: ToolDef) -> dict:
        return {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            },
        }

    def _http_post(self, url: str, payload: dict) -> dict:
        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())


# ---------------------------------------------------------------------------
# AnthropicProvider — requires anthropic SDK extra
# ---------------------------------------------------------------------------

class AnthropicProvider(Provider):
    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self.api_key = api_key

    async def chat(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> ProviderResponse:
        system, user_messages = self._split_system(messages)
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [self._serialise_message(m) for m in user_messages],
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [self._serialise_tool(t) for t in tools]

        raw = self._call_api(payload)
        return self._parse_response(raw)

    def _call_api(self, payload: dict) -> dict:
        try:
            import anthropic
        except ImportError:
            raise ImportError(
                "Anthropic SDK not installed. Run: pip install 'guild-agents[claude]'"
            )
        import os
        key = self.api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        client = anthropic.Anthropic(api_key=key)
        response = client.messages.create(**payload)
        return response.model_dump()

    def _parse_response(self, raw: dict) -> ProviderResponse:
        content = ""
        tool_calls: list[ToolCall] = []

        for block in raw.get("content", []):
            if block.get("type") == "text":
                content = block.get("text", "")
            elif block.get("type") == "tool_use":
                tool_calls.append(ToolCall(
                    name=block["name"],
                    arguments=block.get("input", {}),
                    call_id=block.get("id", ""),
                ))

        stop_reason = raw.get("stop_reason", "end_turn")
        finish_reason = "tool_calls" if tool_calls else (
            "stop" if stop_reason == "end_turn" else stop_reason
        )
        usage_raw = raw.get("usage", {})
        return ProviderResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=TokenUsage(
                input_tokens=usage_raw.get("input_tokens", 0),
                output_tokens=usage_raw.get("output_tokens", 0),
            ),
            raw=raw,
        )

    @staticmethod
    def _split_system(messages: list[Message]) -> tuple[str, list[Message]]:
        system = ""
        rest = []
        for m in messages:
            if m.role == "system":
                system = m.content
            else:
                rest.append(m)
        return system, rest

    @staticmethod
    def _serialise_message(m: Message) -> dict:
        return {"role": m.role, "content": m.content}

    @staticmethod
    def _serialise_tool(t: ToolDef) -> dict:
        return {
            "name": t.name,
            "description": t.description,
            "input_schema": t.parameters,
        }


# ---------------------------------------------------------------------------
# GeminiProvider — requires google-generativeai SDK extra
# ---------------------------------------------------------------------------

class GeminiProvider(Provider):
    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self.api_key = api_key

    async def chat(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> ProviderResponse:
        contents = self._serialise_messages(messages)
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if tools:
            payload["tools"] = [{"functionDeclarations": [
                self._serialise_tool(t) for t in tools
            ]}]

        raw = self._call_api(payload)
        return self._parse_response(raw)

    def _call_api(self, payload: dict) -> dict:
        try:
            import google.generativeai as genai
        except ImportError:
            raise ImportError(
                "Google Generative AI SDK not installed. "
                "Run: pip install 'guild-agents[gemini]'"
            )
        import os
        key = self.api_key or os.environ.get("GOOGLE_API_KEY", "")
        genai.configure(api_key=key)
        model = genai.GenerativeModel(self.model)
        response = model.generate_content(**payload)
        return response.to_dict()

    def _parse_response(self, raw: dict) -> ProviderResponse:
        content = ""
        tool_calls: list[ToolCall] = []

        candidates = raw.get("candidates", [])
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            for part in parts:
                if "text" in part:
                    content = part["text"]
                elif "functionCall" in part:
                    fc = part["functionCall"]
                    tool_calls.append(ToolCall(
                        name=fc["name"],
                        arguments=fc.get("args", {}),
                    ))

        finish_reason = "tool_calls" if tool_calls else "stop"
        usage_raw = raw.get("usageMetadata", {})
        return ProviderResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=TokenUsage(
                input_tokens=usage_raw.get("promptTokenCount", 0),
                output_tokens=usage_raw.get("candidatesTokenCount", 0),
            ),
            raw=raw,
        )

    @staticmethod
    def _serialise_messages(messages: list[Message]) -> list[dict]:
        result = []
        for m in messages:
            if m.role == "system":
                result.append({"role": "user", "parts": [{"text": f"[System]: {m.content}"}]})
            elif m.role == "assistant":
                result.append({"role": "model", "parts": [{"text": m.content}]})
            else:
                result.append({"role": "user", "parts": [{"text": m.content}]})
        return result

    @staticmethod
    def _serialise_tool(t: ToolDef) -> dict:
        return {
            "name": t.name,
            "description": t.description,
            "parameters": t.parameters,
        }


# ---------------------------------------------------------------------------
# OpenAIProvider — requires openai SDK extra
# ---------------------------------------------------------------------------

class OpenAIProvider(Provider):
    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self.api_key = api_key

    async def chat(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> ProviderResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [self._serialise_message(m) for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = [self._serialise_tool(t) for t in tools]

        raw = self._call_api(payload)
        return self._parse_response(raw)

    def _call_api(self, payload: dict) -> dict:
        try:
            import openai
        except ImportError:
            raise ImportError(
                "OpenAI SDK not installed. Run: pip install 'guild-agents[openai]'"
            )
        import os
        key = self.api_key or os.environ.get("OPENAI_API_KEY", "")
        client = openai.OpenAI(api_key=key)
        response = client.chat.completions.create(**payload)
        return response.model_dump()

    def _parse_response(self, raw: dict) -> ProviderResponse:
        choice = raw.get("choices", [{}])[0]
        message = choice.get("message", {})
        content = message.get("content") or ""
        raw_tool_calls = message.get("tool_calls") or []

        tool_calls = []
        for tc in raw_tool_calls:
            fn = tc.get("function", {})
            args = fn.get("arguments", "{}")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            tool_calls.append(ToolCall(
                name=fn.get("name", ""),
                arguments=args,
                call_id=tc.get("id", ""),
            ))

        finish_reason_raw = choice.get("finish_reason", "stop")
        finish_reason = "tool_calls" if tool_calls else finish_reason_raw

        usage_raw = raw.get("usage", {})
        return ProviderResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=TokenUsage(
                input_tokens=usage_raw.get("prompt_tokens", 0),
                output_tokens=usage_raw.get("completion_tokens", 0),
            ),
            raw=raw,
        )

    @staticmethod
    def _serialise_message(m: Message) -> dict:
        d: dict[str, Any] = {"role": m.role, "content": m.content}
        if m.tool_call_id:
            d["tool_call_id"] = m.tool_call_id
        if m.tool_calls:
            d["tool_calls"] = [
                {
                    "id": tc.call_id or f"call_{i}",
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": json.dumps(tc.arguments),
                    },
                }
                for i, tc in enumerate(m.tool_calls)
            ]
        return d

    @staticmethod
    def _serialise_tool(t: ToolDef) -> dict:
        return {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            },
        }
