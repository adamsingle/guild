"""Guild — provider-agnostic multi-agent orchestration framework."""

from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator

from guild.providers import ToolDef, TokenUsage

__version__ = "0.1.0"

_SENTINEL = object()


# ---------------------------------------------------------------------------
# Public result and event types
# ---------------------------------------------------------------------------

@dataclass
class RunResult:
    """Returned by Guild.run()."""
    output: str
    decisions: str
    agent_outputs: dict[str, str]
    usage: TokenUsage


@dataclass
class StreamEvent:
    """Yielded by Guild.stream()."""
    type: str       # "agent_start" | "tool_call" | "agent_response"
    agent: str = ""
    content: str = ""
    tool: str = ""
    args: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# @tool decorator
# ---------------------------------------------------------------------------

_PY_TO_JSON: dict[Any, str] = {
    # Type objects
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
    # String forms (from __future__ import annotations)
    "str": "string",
    "int": "integer",
    "float": "number",
    "bool": "boolean",
    "list": "array",
    "dict": "object",
}


def tool(fn):
    """Decorator that marks a plain Python function as a registerable Guild tool.

    Generates a ToolDef from the function's name, docstring, and type hints.
    The decorated function behaves identically — the decorator only adds
    a ``_guild_tool_def`` attribute used by Guild.register_tool().

    Usage::

        from guild import tool

        @tool
        def lookup_fact(topic: str) -> str:
            \"\"\"Look up a fact about a topic.\"\"\"
            return f"fact about {topic}"

        team.register_tool(lookup_fact)
    """
    sig = inspect.signature(fn)
    hints = fn.__annotations__

    properties: dict[str, dict] = {}
    required: list[str] = []

    for param_name, param in sig.parameters.items():
        annotation = hints.get(param_name, inspect.Parameter.empty)
        json_type = _PY_TO_JSON.get(annotation, "string")
        properties[param_name] = {"type": json_type}
        if param.default is inspect.Parameter.empty:
            required.append(param_name)

    fn._guild_tool_def = ToolDef(
        name=fn.__name__,
        description=(fn.__doc__ or f"Custom tool: {fn.__name__}").strip(),
        parameters={
            "type": "object",
            "properties": properties,
            "required": required,
        },
    )
    fn._is_guild_tool = True
    return fn


# ---------------------------------------------------------------------------
# Guild class
# ---------------------------------------------------------------------------

class Guild:
    """Python library interface to a Guild agent team.

    Load from a config file::

        team = Guild.from_config("guild.yaml")
        result = await team.run("Research fusion energy")

    Or build programmatically::

        team = Guild(name="My Team", project_dir="/path/to/project")
        team.add_agent("researcher", model="ollama/qwen2.5:14b",
                       charter="You are a researcher...")
        result = await team.run("Do research")

    Stream events in real time::

        async for event in team.stream("Do research"):
            if event.type == "agent_start":
                print(f"{event.agent} is working...")
            elif event.type == "tool_call":
                print(f"  → {event.tool}({event.args})")
            elif event.type == "agent_response":
                print(f"{event.agent}: {event.content}")
    """

    def __init__(
        self,
        name: str,
        coordinator_model: str | None = None,
        project_dir: Path | str | None = None,
    ) -> None:
        self._name = name
        self._coordinator_model = coordinator_model
        self._project_dir = Path(project_dir) if project_dir else Path.cwd()
        self._agents: dict[str, dict] = {}
        self._custom_tools: list = []
        self._loaded_config: dict | None = None
        self._make_provider = None  # test injection: set to lambda model: provider

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @classmethod
    def from_config(
        cls,
        path: str | Path,
        project_dir: str | Path | None = None,
    ) -> "Guild":
        """Load a Guild team from a guild.yaml file.

        project_dir defaults to the directory containing the YAML file.
        """
        from guild.cli import load_guild_yaml

        path = Path(path)
        config = load_guild_yaml(path)
        proj_dir = Path(project_dir) if project_dir else path.parent

        guild = cls(name=config.get("name", "Team"), project_dir=proj_dir)
        guild._loaded_config = config
        return guild

    # ------------------------------------------------------------------
    # Team building
    # ------------------------------------------------------------------

    def add_agent(
        self,
        name: str,
        model: str,
        charter: str | None = None,
        tools: list[str] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> None:
        """Add an agent to the team programmatically.

        If charter is a string, it is written to
        .guild/agents/{name}.charter.md immediately.
        """
        cfg: dict = {"model": model}
        if tools is not None:
            cfg["tools"] = tools
        if temperature is not None:
            cfg["temperature"] = temperature
        if max_tokens is not None:
            cfg["max_tokens"] = max_tokens
        self._agents[name] = cfg

        if charter is not None:
            charter_path = (
                self._project_dir / ".guild" / "agents" / f"{name}.charter.md"
            )
            charter_path.parent.mkdir(parents=True, exist_ok=True)
            charter_path.write_text(charter, encoding="utf-8")

    def register_tool(self, fn) -> None:
        """Register a @tool-decorated function so agents can call it."""
        self._custom_tools.append(fn)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_config(self) -> dict:
        if self._loaded_config is not None:
            return self._loaded_config
        config: dict = {"name": self._name, "agents": dict(self._agents)}
        if self._coordinator_model:
            config["coordinator"] = {"model": self._coordinator_model}
        return config

    def _get_make_provider(self):
        if self._make_provider is not None:
            return self._make_provider
        from guild.providers import get_provider
        return get_provider

    # ------------------------------------------------------------------
    # run()
    # ------------------------------------------------------------------

    async def run(
        self,
        task: str,
        agent: str | None = None,
        project_dir: Path | str | None = None,
    ) -> RunResult:
        """Run a task and return a RunResult.

        agent: force routing to a specific agent (bypasses coordinator routing).
        project_dir: override the team's project directory for this call.
        """
        from guild.coordinator import run_team
        from guild.persistence import init_project

        proj_dir = Path(project_dir) if project_dir else self._project_dir
        config = self._build_config()

        init_project(proj_dir, agents=list(config.get("agents", {}).keys()))

        decisions_path = proj_dir / ".guild" / "shared" / "decisions.md"
        before = (
            decisions_path.read_text(encoding="utf-8")
            if decisions_path.exists()
            else ""
        )

        result = await run_team(
            project_dir=proj_dir,
            task=task,
            config=config,
            make_provider=self._get_make_provider(),
            agent_override=agent,
            extra_tools=self._custom_tools or None,
        )

        after = (
            decisions_path.read_text(encoding="utf-8")
            if decisions_path.exists()
            else ""
        )

        return RunResult(
            output=result.output,
            decisions=after[len(before):],
            agent_outputs=result.agent_outputs,
            usage=result.usage,
        )

    # ------------------------------------------------------------------
    # stream()
    # ------------------------------------------------------------------

    async def stream(
        self,
        task: str,
        agent: str | None = None,
    ) -> AsyncIterator[StreamEvent]:
        """Run a task and yield StreamEvents as they happen.

        Event types:
          agent_start    — an agent has begun working (.agent)
          tool_call      — a tool was called (.agent, .tool, .args)
          agent_response — an agent produced a final response (.agent, .content)
        """
        import asyncio

        from guild.coordinator import run_team
        from guild.persistence import init_project

        proj_dir = self._project_dir
        config = self._build_config()

        init_project(proj_dir, agents=list(config.get("agents", {}).keys()))

        queue: asyncio.Queue = asyncio.Queue()
        current_agent: dict = {"name": ""}

        def on_event(event_type: str, data: dict) -> None:
            if event_type == "coordinator_start":
                current_agent["name"] = data.get("agent", "")
                queue.put_nowait(
                    StreamEvent(type="agent_start", agent=current_agent["name"])
                )
            elif event_type == "tool_call":
                queue.put_nowait(StreamEvent(
                    type="tool_call",
                    agent=current_agent["name"],
                    tool=data.get("name", ""),
                    args=data.get("arguments", {}),
                ))
            elif event_type == "coordinator_done":
                queue.put_nowait(StreamEvent(
                    type="agent_response",
                    agent=data.get("agent", ""),
                    content=data.get("output", ""),
                ))

        run_task = asyncio.ensure_future(run_team(
            project_dir=proj_dir,
            task=task,
            config=config,
            make_provider=self._get_make_provider(),
            agent_override=agent,
            on_event=on_event,
            extra_tools=self._custom_tools or None,
        ))
        run_task.add_done_callback(lambda _: queue.put_nowait(_SENTINEL))

        while True:
            item = await queue.get()
            if item is _SENTINEL:
                break
            yield item

        exc = run_task.exception() if not run_task.cancelled() else None
        if exc:
            raise exc
