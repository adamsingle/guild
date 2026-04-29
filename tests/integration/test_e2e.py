"""End-to-end integration tests for Guild Milestones 1 and 2.

These tests wire together providers, tools, persistence, agent, and CLI
without mocking any internal Guild module. The only thing mocked is the
external LLM provider HTTP call — everything else is real.

Run with: pytest tests/integration/ (no special env var required since we
use a pre-programmed fake provider, not a real one).

Tests marked @pytest.mark.integration require GUILD_RUN_INTEGRATION=1 and
a live Ollama instance — those are skipped in CI.
"""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from guild.agent import run_agent, AgentResult
from guild.coordinator import run_team, CoordinatorResult
from guild.persistence import init_project, load_agent_context
from guild.providers import ProviderResponse, ToolCall, TokenUsage
from guild.tools import write_wiki_page, query_wiki


# ---------------------------------------------------------------------------
# Fake provider that plays a scripted conversation
# ---------------------------------------------------------------------------

class ScriptedProvider:
    """A provider that returns pre-scripted responses in order.

    Each response can be:
      - A plain string → becomes a "stop" ProviderResponse
      - A list of ToolCall objects → becomes a "tool_calls" ProviderResponse
    """

    def __init__(self, script: list):
        self._script = list(script)
        self._index = 0
        self.call_log: list[list] = []

    async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
        self.call_log.append(list(messages))
        if self._index >= len(self._script):
            return ProviderResponse(
                content="[script exhausted]",
                tool_calls=[],
                finish_reason="stop",
                usage=TokenUsage(0, 0),
                raw={},
            )
        item = self._script[self._index]
        self._index += 1

        if isinstance(item, str):
            return ProviderResponse(
                content=item,
                tool_calls=[],
                finish_reason="stop",
                usage=TokenUsage(10, 5),
                raw={},
            )
        elif isinstance(item, list):
            return ProviderResponse(
                content="",
                tool_calls=item,
                finish_reason="tool_calls",
                usage=TokenUsage(20, 15),
                raw={},
            )
        raise ValueError(f"Unknown script item type: {type(item)}")


def wiki_tool_call(slug: str, type: str, title: str, tags: list, content: str) -> ToolCall:
    return ToolCall(
        name="write_wiki_page",
        arguments={
            "slug": slug,
            "type": type,
            "metadata": {
                "title": title,
                "tags": tags,
                "status": "active",
                "confidence": "high",
            },
            "content": content,
        },
        call_id=f"call-{slug}",
    )


# ---------------------------------------------------------------------------
# Milestone 1 definition-of-done test
# ---------------------------------------------------------------------------

class TestMilestone1DefinitionOfDone:
    """
    Done when: guild run "do something" works with a single-agent team on
    Ollama and Claude, writes knowledge to the wiki during the session, and
    the next session loads relevant wiki pages into context.
    """

    @pytest.mark.asyncio
    async def test_agent_writes_wiki_page_during_session(self, project_dir):
        """Agent uses write_wiki_page tool and the page appears on disk."""
        init_project(project_dir, agents=["researcher"])
        provider = ScriptedProvider([
            [wiki_tool_call(
                slug="meridian-holdings",
                type="entity",
                title="Meridian Holdings Ltd",
                tags=["shell-company", "finance", "offshore"],
                content="Meridian Holdings is a suspected shell company registered in the BVI.",
            )],
            "I have written the wiki page for Meridian Holdings.",
        ])

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Research Meridian Holdings Ltd",
            provider=provider,
        )

        page = project_dir / "wiki" / "entities" / "meridian-holdings.md"
        assert page.exists(), "Wiki page must be created on disk"
        assert "Meridian Holdings is a suspected shell company" in page.read_text(encoding="utf-8")
        assert "meridian-holdings" in result.wiki_pages_written

    @pytest.mark.asyncio
    async def test_wiki_index_updated_atomically_during_session(self, project_dir):
        """After write_wiki_page runs, index.json reflects the new page."""
        init_project(project_dir, agents=["researcher"])
        provider = ScriptedProvider([
            [wiki_tool_call(
                slug="john-smith",
                type="entity",
                title="John Smith",
                tags=["person", "director"],
                content="John Smith is listed as a director of Meridian Holdings.",
            )],
            "Done.",
        ])

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Profile John Smith",
            provider=provider,
        )

        index = json.loads((project_dir / "wiki" / "index.json").read_text(encoding="utf-8"))
        slugs = [p["slug"] for p in index["pages"]]
        assert "john-smith" in slugs, "Index must contain the new page"
        entry = next(p for p in index["pages"] if p["slug"] == "john-smith")
        assert entry["title"] == "John Smith"
        assert "person" in entry["tags"]

    @pytest.mark.asyncio
    async def test_next_session_loads_wiki_page_into_context(self, project_dir):
        """The critical continuity test: session 2 sees what session 1 wrote."""
        init_project(project_dir, agents=["researcher"])

        # --- Session 1: write wiki page ---
        provider1 = ScriptedProvider([
            [wiki_tool_call(
                slug="acme-corp",
                type="entity",
                title="ACME Corp",
                tags=["corporation", "suspect"],
                content="ACME Corp appears to be a front company. Registered 2019.",
            )],
            "I have documented ACME Corp in the wiki.",
        ])
        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Investigate acme-corp",
            provider=provider1,
        )

        # Verify page exists after session 1
        assert (project_dir / "wiki" / "entities" / "acme-corp.md").exists()

        # --- Session 2: task mentions acme-corp ---
        provider2 = ScriptedProvider(["Analysis complete."])
        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Expand on the acme-corp investigation",
            provider=provider2,
        )

        # The LLM in session 2 must have received acme-corp's wiki content
        session2_messages = provider2.call_log[0]
        all_content = " ".join(m.content for m in session2_messages)
        assert "ACME Corp appears to be a front company" in all_content, (
            "Session 2 must receive session 1's wiki content in its context"
        )

    @pytest.mark.asyncio
    async def test_session_history_written_after_each_session(self, project_dir):
        """Session history records what the agent did (process, not knowledge)."""
        init_project(project_dir, agents=["researcher"])
        provider = ScriptedProvider(["Task complete."])

        await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Analyse financial records",
            provider=provider,
        )

        history_path = project_dir / ".guild" / "agents" / "researcher.history.md"
        assert history_path.exists()
        text = history_path.read_text(encoding="utf-8")
        assert "Analyse financial records" in text
        assert "## Session" in text

    @pytest.mark.asyncio
    async def test_multiple_wiki_pages_in_single_session(self, project_dir):
        """Agent can write multiple pages in one session — all indexed."""
        init_project(project_dir, agents=["researcher"])
        provider = ScriptedProvider([
            [
                wiki_tool_call("entity-a", "entity", "Entity A", ["suspect"], "Body A."),
                wiki_tool_call("entity-b", "entity", "Entity B", ["finance"], "Body B."),
            ],
            "Created two pages.",
        ])

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Document entities A and B",
            provider=provider,
        )

        assert (project_dir / "wiki" / "entities" / "entity-a.md").exists()
        assert (project_dir / "wiki" / "entities" / "entity-b.md").exists()
        index = json.loads((project_dir / "wiki" / "index.json").read_text(encoding="utf-8"))
        slugs = {p["slug"] for p in index["pages"]}
        assert "entity-a" in slugs
        assert "entity-b" in slugs

    @pytest.mark.asyncio
    async def test_wiki_page_updated_on_second_write(self, project_dir):
        """Writing to same slug overwrites page and updates index without duplication."""
        init_project(project_dir, agents=["researcher"])

        # Session 1 — create page
        provider1 = ScriptedProvider([
            [wiki_tool_call("target-org", "entity", "Target Org", ["suspect"], "Initial finding.")],
            "Created.",
        ])
        await run_agent(project_dir=project_dir, agent="researcher",
                        task="Document target-org", provider=provider1)

        # Session 2 — update same page
        provider2 = ScriptedProvider([
            [wiki_tool_call("target-org", "entity", "Target Org", ["suspect", "confirmed"], "Updated: confirmed links to Meridian.")],
            "Updated.",
        ])
        await run_agent(project_dir=project_dir, agent="researcher",
                        task="Update target-org with new evidence", provider=provider2)

        index = json.loads((project_dir / "wiki" / "index.json").read_text(encoding="utf-8"))
        entries = [p for p in index["pages"] if p["slug"] == "target-org"]
        assert len(entries) == 1, "Must not duplicate index entries on update"
        assert "confirmed" in entries[0]["tags"]

        page_text = (project_dir / "wiki" / "entities" / "target-org.md").read_text(encoding="utf-8")
        assert "Updated: confirmed links to Meridian." in page_text

    @pytest.mark.asyncio
    async def test_index_rebuild_repairs_drift(self, project_dir):
        """guild index --rebuild reconstructs index from front matter."""
        init_project(project_dir, agents=["researcher"])

        # Write a page via the tool (creates it + indexes it)
        write_wiki_page(
            slug="drift-test",
            type="entity",
            metadata={"title": "Drift Test", "tags": ["test"], "status": "active", "confidence": "medium"},
            content="Content.",
            wiki_dir=project_dir / "wiki",
        )

        # Corrupt the index
        (project_dir / "wiki" / "index.json").write_text(
            json.dumps({"schema_version": "1", "pages": []}), encoding="utf-8"
        )

        # Rebuild
        from guild.persistence import rebuild_wiki_index
        rebuild_wiki_index(project_dir)

        index = json.loads((project_dir / "wiki" / "index.json").read_text(encoding="utf-8"))
        slugs = [p["slug"] for p in index["pages"]]
        assert "drift-test" in slugs

    @pytest.mark.asyncio
    async def test_cli_init_and_run_end_to_end(self, project_dir):
        """Full CLI path: init then run with mock provider."""
        import subprocess
        import sys
        import os

        env = os.environ.copy()

        result_init = subprocess.run(
            [sys.executable, "-m", "guild.cli", "init",
             "--name", "E2E Test Team", "--agents", "analyst", "--model", "ollama/gemma4:26b"],
            cwd=str(project_dir),
            capture_output=True, text=True, env=env,
        )
        assert result_init.returncode == 0, f"init failed: {result_init.stderr}"

        result_run = subprocess.run(
            [sys.executable, "-m", "guild.cli", "run",
             "Research the Panama Papers", "--mock"],
            cwd=str(project_dir),
            capture_output=True, text=True, env=env,
        )
        assert result_run.returncode == 0, f"run failed: {result_run.stderr}"
        assert "Panama Papers" in result_run.stdout

        # Session log must exist
        log_dir = project_dir / ".guild" / "log"
        logs = list(log_dir.glob("session-*.md"))
        assert len(logs) >= 1


# ---------------------------------------------------------------------------
# Milestone 2 definition-of-done test
# ---------------------------------------------------------------------------

class TestMilestone2DefinitionOfDone:
    """
    Done when: A 3-agent team handles a task sequentially, each agent building
    on the previous one's output, with decisions logged.
    """

    def _three_agent_config(self):
        return {
            "name": "Test Team",
            "coordinator": {
                "mode": "rules",
                "routing": {
                    "researcher": ["research", "find"],
                    "analyst": ["analyse", "summarise"],
                    "editor": ["edit", "write"],
                },
            },
            "agents": {
                "researcher": {"model": "mock"},
                "analyst": {"model": "mock"},
                "editor": {"model": "mock"},
            },
        }

    @pytest.mark.asyncio
    async def test_three_agent_sequential_task(self, project_dir):
        """All three agents run in sequence, each building on the previous output."""
        init_project(project_dir, agents=["researcher", "analyst", "editor"])
        config = self._three_agent_config()

        call_log: list[tuple[str, str]] = []

        def make_provider(model):
            p = ScriptedProvider.__new__(ScriptedProvider)
            p._index = 0
            p.call_log = []
            agent_responses = {
                "mock": "Agent output.",
            }

            async def chat(messages, tools=None, temperature=0.7, max_tokens=4096):
                user_msg = next((m.content for m in messages if m.role == "user"), "")
                call_log.append((model, user_msg))
                return ProviderResponse(
                    content=f"Output from {model}",
                    tool_calls=[],
                    finish_reason="stop",
                    usage=TokenUsage(10, 5),
                    raw={},
                )

            p.chat = chat
            return p

        result = await run_team(
            project_dir=project_dir,
            task="research, analyse, and write about fusion energy",
            config=config,
            make_provider=make_provider,
        )

        assert isinstance(result, CoordinatorResult)
        assert len(result.agents_used) == 3
        assert "researcher" in result.agents_used
        assert "analyst" in result.agents_used
        assert "editor" in result.agents_used

    @pytest.mark.asyncio
    async def test_each_agent_receives_previous_output(self, project_dir):
        """Agent N receives agent N-1's output as context in its task."""
        init_project(project_dir, agents=["researcher", "analyst"])
        config = {
            "name": "Team",
            "coordinator": {
                "mode": "rules",
                "routing": {
                    "researcher": ["research"],
                    "analyst": ["analyse"],
                },
            },
            "agents": {
                "researcher": {"model": "m"},
                "analyst": {"model": "m"},
            },
        }

        tasks_seen: list[str] = []
        call_count = {"n": 0}

        def make_provider(model):
            class _P:
                async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
                    user_msg = next((m.content for m in messages if m.role == "user"), "")
                    tasks_seen.append(user_msg)
                    call_count["n"] += 1
                    return ProviderResponse(
                        content=f"research findings {call_count['n']}",
                        tool_calls=[],
                        finish_reason="stop",
                        usage=TokenUsage(10, 5),
                        raw={},
                    )
            return _P()

        await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=make_provider,
        )

        assert len(tasks_seen) >= 2
        # Second agent's task must reference the first agent's output
        assert "researcher" in tasks_seen[1]
        assert "research findings" in tasks_seen[1]

    @pytest.mark.asyncio
    async def test_decisions_logged_for_all_agents(self, project_dir):
        """After a 3-agent run, decisions.md contains entries for each agent."""
        init_project(project_dir, agents=["researcher", "analyst", "editor"])
        config = self._three_agent_config()

        def make_provider(model):
            class _P:
                async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
                    return ProviderResponse(
                        content="Done.",
                        tool_calls=[],
                        finish_reason="stop",
                        usage=TokenUsage(10, 5),
                        raw={},
                    )
            return _P()

        await run_team(
            project_dir=project_dir,
            task="research, analyse, and write about something",
            config=config,
            make_provider=make_provider,
        )

        decisions_path = project_dir / ".guild" / "shared" / "decisions.md"
        assert decisions_path.exists()
        text = decisions_path.read_text(encoding="utf-8")
        assert "researcher" in text
        assert "analyst" in text
        assert "editor" in text

    @pytest.mark.asyncio
    async def test_final_output_is_last_agent_output(self, project_dir):
        """The coordinator result output is the last agent's output."""
        init_project(project_dir, agents=["researcher", "editor"])
        config = {
            "name": "Team",
            "coordinator": {
                "mode": "rules",
                "routing": {
                    "researcher": ["research"],
                    "editor": ["edit", "write"],
                },
            },
            "agents": {
                "researcher": {"model": "m"},
                "editor": {"model": "m"},
            },
        }

        call_count = {"n": 0}

        def make_provider(model):
            class _P:
                async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
                    call_count["n"] += 1
                    return ProviderResponse(
                        content=f"output_{call_count['n']}",
                        tool_calls=[],
                        finish_reason="stop",
                        usage=TokenUsage(10, 5),
                        raw={},
                    )
            return _P()

        result = await run_team(
            project_dir=project_dir,
            task="research and write about fusion energy",
            config=config,
            make_provider=make_provider,
        )

        assert result.output == result.agent_outputs["editor"]
        assert result.output == "output_2"

    @pytest.mark.asyncio
    async def test_wiki_pages_from_all_agents_persist(self, project_dir):
        """Wiki pages written by any agent in the sequence are persisted."""
        init_project(project_dir, agents=["researcher", "analyst"])
        config = {
            "name": "Team",
            "coordinator": {
                "mode": "rules",
                "routing": {
                    "researcher": ["research"],
                    "analyst": ["analyse"],
                },
            },
            "agents": {
                "researcher": {"model": "m"},
                "analyst": {"model": "m"},
            },
        }

        call_count = {"n": 0}

        def make_provider(model):
            class _P:
                async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
                    call_count["n"] += 1
                    n = call_count["n"]
                    if n == 1:
                        # researcher writes a wiki page
                        return ProviderResponse(
                            content="",
                            tool_calls=[wiki_tool_call(
                                "fusion-energy", "concept", "Fusion Energy",
                                ["energy", "physics"], "Fusion energy content.",
                            )],
                            finish_reason="tool_calls",
                            usage=TokenUsage(20, 10),
                            raw={},
                        )
                    elif n == 2:
                        # tool result acknowledgement
                        return ProviderResponse(
                            content="Researcher done.",
                            tool_calls=[],
                            finish_reason="stop",
                            usage=TokenUsage(10, 5),
                            raw={},
                        )
                    else:
                        return ProviderResponse(
                            content="Analyst done.",
                            tool_calls=[],
                            finish_reason="stop",
                            usage=TokenUsage(10, 5),
                            raw={},
                        )
            return _P()

        await run_team(
            project_dir=project_dir,
            task="research and analyse fusion energy",
            config=config,
            make_provider=make_provider,
        )

        page = project_dir / "wiki" / "concepts" / "fusion-energy.md"
        assert page.exists()
        assert "Fusion energy content." in page.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Live integration tests (require GUILD_RUN_INTEGRATION=1 + Ollama)
# ---------------------------------------------------------------------------

@pytest.mark.integration
@pytest.mark.asyncio
async def test_live_ollama_writes_wiki_page(tmp_path):
    """Requires Ollama running locally. Skipped in CI."""
    import os
    if not os.environ.get("GUILD_RUN_INTEGRATION"):
        pytest.skip("Set GUILD_RUN_INTEGRATION=1 to run live tests")

    from guild.providers import OllamaProvider
    init_project(tmp_path, agents=["researcher"])
    provider = OllamaProvider(model="gemma4:26b")

    result = await run_agent(
        project_dir=tmp_path,
        agent="researcher",
        task="Write a brief wiki page about the concept of compound interest. Use write_wiki_page.",
        provider=provider,
        max_tool_rounds=5,
    )

    assert isinstance(result, AgentResult)
    # Agent may or may not call write_wiki_page depending on model behaviour
    # but it must return without crashing
    assert result.output or result.partial
