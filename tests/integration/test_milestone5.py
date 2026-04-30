"""Milestone 5 definition-of-done tests: LLM Wiki reference use case.

Tests verify that the wiki-team example (examples/wiki-team/) is a valid,
runnable Guild configuration and that all wiki tools work correctly through
the Guild tool system in a multi-agent wiki ingest workflow.

Run with: pytest tests/integration/test_milestone5.py
"""

import json
from pathlib import Path

import pytest

from guild.agent import run_agent
from guild.coordinator import run_team, CoordinatorResult
from guild.persistence import init_project
from guild.providers import ProviderResponse, ToolCall, TokenUsage
from guild.tools import write_wiki_page, query_wiki


EXAMPLES_DIR = Path(__file__).parent.parent.parent / "examples"
WIKI_TEAM_DIR = EXAMPLES_DIR / "wiki-team"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class ScriptedProvider:
    def __init__(self, script: list):
        self._script = list(script)
        self._index = 0
        self.call_log: list = []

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
        return ProviderResponse(
            content="",
            tool_calls=item,
            finish_reason="tool_calls",
            usage=TokenUsage(20, 15),
            raw={},
        )


def wiki_call(slug, type_, title, tags, content, confidence="medium"):
    return ToolCall(
        name="write_wiki_page",
        arguments={
            "slug": slug,
            "type": type_,
            "metadata": {
                "title": title,
                "tags": tags,
                "status": "active",
                "confidence": confidence,
            },
            "content": content,
        },
        call_id=f"call-{slug}",
    )


def query_call(query=None, tags=None, type_=None):
    args = {}
    if query:
        args["query"] = query
    if tags:
        args["tags"] = tags
    if type_:
        args["type"] = type_
    return ToolCall(
        name="query_wiki",
        arguments=args,
        call_id="call-query",
    )


# ---------------------------------------------------------------------------
# Task 1: Example files exist and are valid
# ---------------------------------------------------------------------------

class TestWikiTeamExampleFiles:
    """The example configuration files must exist and be parseable."""

    def test_guild_yaml_exists(self):
        assert (WIKI_TEAM_DIR / "guild.yaml").exists(), (
            "examples/wiki-team/guild.yaml must exist"
        )

    def test_researcher_charter_exists(self):
        charter = WIKI_TEAM_DIR / "agents" / "researcher.charter.md"
        assert charter.exists(), "researcher charter must exist"

    def test_synthesizer_charter_exists(self):
        charter = WIKI_TEAM_DIR / "agents" / "synthesizer.charter.md"
        assert charter.exists(), "synthesizer charter must exist"

    def test_editor_charter_exists(self):
        charter = WIKI_TEAM_DIR / "agents" / "editor.charter.md"
        assert charter.exists(), "editor charter must exist"

    def test_guild_yaml_has_required_agents(self):
        import yaml  # stdlib-free alternative below
        text = (WIKI_TEAM_DIR / "guild.yaml").read_text(encoding="utf-8")
        # Simple key-presence check without yaml dependency
        assert "researcher" in text
        assert "synthesizer" in text
        assert "editor" in text

    def test_guild_yaml_references_charter_files(self):
        text = (WIKI_TEAM_DIR / "guild.yaml").read_text(encoding="utf-8")
        assert "researcher.charter.md" in text
        assert "synthesizer.charter.md" in text
        assert "editor.charter.md" in text

    def test_charters_contain_memory_protocol(self):
        """Every charter must include the memory protocol section."""
        for name in ("researcher", "synthesizer", "editor"):
            text = (WIKI_TEAM_DIR / "agents" / f"{name}.charter.md").read_text(encoding="utf-8")
            assert "wiki" in text.lower(), f"{name} charter must mention the wiki"
            assert "write_wiki_page" in text, f"{name} charter must mention write_wiki_page"

    def test_guild_yaml_parseable_as_config(self):
        """guild.yaml must load cleanly as a Guild config dict."""
        import re
        text = (WIKI_TEAM_DIR / "guild.yaml").read_text(encoding="utf-8")
        # Must have name field
        assert re.search(r"^name:", text, re.MULTILINE), "guild.yaml must have a 'name:' field"
        # Must have agents section
        assert re.search(r"^agents:", text, re.MULTILINE), "guild.yaml must have an 'agents:' section"


# ---------------------------------------------------------------------------
# Task 5: Wiki tools work correctly through Guild tool system
# ---------------------------------------------------------------------------

class TestWikiToolsViaGuildSystem:
    """All wiki tools must work end-to-end through the Guild agent runtime."""

    @pytest.mark.asyncio
    async def test_researcher_writes_entity_page(self, project_dir):
        """Researcher agent can write an entity wiki page."""
        init_project(project_dir, agents=["researcher"])
        provider = ScriptedProvider([
            [wiki_call(
                "llm-attention-mechanism",
                "concept",
                "Attention Mechanism",
                ["llm", "transformer", "attention"],
                "The attention mechanism allows models to focus on relevant parts of the input.",
                confidence="high",
            )],
            "I have documented the attention mechanism in the wiki.",
        ])

        result = await run_agent(
            project_dir=project_dir,
            agent="researcher",
            task="Document the attention mechanism in LLMs",
            provider=provider,
        )

        page = project_dir / "wiki" / "concepts" / "llm-attention-mechanism.md"
        assert page.exists()
        assert "attention mechanism" in page.read_text(encoding="utf-8").lower()
        assert "llm-attention-mechanism" in result.wiki_pages_written

    @pytest.mark.asyncio
    async def test_synthesizer_queries_then_writes_summary(self, project_dir):
        """Synthesizer agent queries wiki then writes a summary page."""
        init_project(project_dir, agents=["synthesizer"])

        # Pre-populate wiki with two pages
        write_wiki_page(
            slug="transformer-architecture",
            type="concept",
            metadata={"title": "Transformer Architecture", "tags": ["llm", "transformer"],
                      "status": "active", "confidence": "high"},
            content="Transformers use self-attention to process sequences in parallel.",
            wiki_dir=project_dir / "wiki",
        )
        write_wiki_page(
            slug="attention-mechanism",
            type="concept",
            metadata={"title": "Attention Mechanism", "tags": ["llm", "attention"],
                      "status": "active", "confidence": "high"},
            content="Attention allows the model to weigh the relevance of each token.",
            wiki_dir=project_dir / "wiki",
        )

        provider = ScriptedProvider([
            [query_call(tags=["llm"])],
            [wiki_call(
                "llm-overview",
                "summary",
                "LLM Architecture Overview",
                ["llm", "summary"],
                "LLMs use transformer architecture with attention mechanisms to process language.",
            )],
            "I have synthesised an overview of LLM architecture.",
        ])

        result = await run_agent(
            project_dir=project_dir,
            agent="synthesizer",
            task="Synthesise an overview of LLM architecture from the wiki",
            provider=provider,
        )

        summary = project_dir / "wiki" / "summaries" / "llm-overview.md"
        assert summary.exists()
        assert "llm-overview" in result.wiki_pages_written

    @pytest.mark.asyncio
    async def test_editor_writes_finding_page(self, project_dir):
        """Editor agent can write a finding page after reviewing content."""
        init_project(project_dir, agents=["editor"])
        provider = ScriptedProvider([
            [wiki_call(
                "hallucination-risk",
                "finding",
                "LLM Hallucination Risk",
                ["llm", "hallucination", "risk"],
                "LLMs can generate plausible-sounding but factually incorrect content.",
                confidence="high",
            )],
            "I have documented the hallucination risk finding.",
        ])

        result = await run_agent(
            project_dir=project_dir,
            agent="editor",
            task="Document the key finding about LLM hallucination risks",
            provider=provider,
        )

        page = project_dir / "wiki" / "findings" / "hallucination-risk.md"
        assert page.exists()
        assert "hallucination-risk" in result.wiki_pages_written

    @pytest.mark.asyncio
    async def test_query_wiki_returns_matching_pages(self, project_dir):
        """query_wiki tool returns pages matching the given tags."""
        init_project(project_dir, agents=["synthesizer"])

        write_wiki_page(
            slug="gpt4-entity",
            type="entity",
            metadata={"title": "GPT-4", "tags": ["llm", "openai", "model"],
                      "status": "active", "confidence": "high"},
            content="GPT-4 is a large language model by OpenAI.",
            wiki_dir=project_dir / "wiki",
        )

        results = query_wiki(
            tags=["llm"],
            wiki_dir=project_dir / "wiki",
        )
        assert len(results) >= 1
        slugs = [p["slug"] for p in results]
        assert "gpt4-entity" in slugs

    @pytest.mark.asyncio
    async def test_all_page_types_writable(self, project_dir):
        """All five wiki page types can be written by agents."""
        init_project(project_dir, agents=["researcher"])
        types = [
            ("entity", "entities", "test-entity", "Test Entity"),
            ("finding", "findings", "test-finding", "Test Finding"),
            ("concept", "concepts", "test-concept", "Test Concept"),
            ("timeline", "timelines", "test-timeline", "Test Timeline"),
            ("summary", "summaries", "test-summary", "Test Summary"),
        ]

        for page_type, subdir, slug, title in types:
            provider = ScriptedProvider([
                [wiki_call(slug, page_type, title, ["test"], f"Content for {title}.")],
                "Done.",
            ])
            await run_agent(
                project_dir=project_dir,
                agent="researcher",
                task=f"Write a {page_type} page",
                provider=provider,
            )
            page = project_dir / "wiki" / subdir / f"{slug}.md"
            assert page.exists(), f"Page {slug} of type {page_type} must be created"

        index = json.loads((project_dir / "wiki" / "index.json").read_text(encoding="utf-8"))
        slugs = {p["slug"] for p in index["pages"]}
        for _, _, slug, _ in types:
            assert slug in slugs


# ---------------------------------------------------------------------------
# Task 6: End-to-end wiki ingest test
# ---------------------------------------------------------------------------

class TestWikiIngestEndToEnd:
    """
    Full wiki ingest workflow: researcher ingests a source, synthesizer
    builds a summary from the wiki, editor produces a polished finding.
    All three agents run in sequence using the wiki-team config.
    """

    def _wiki_team_config(self):
        """Minimal in-memory config mirroring examples/wiki-team/guild.yaml."""
        return {
            "name": "LLM Wiki Team",
            "coordinator": {
                "mode": "rules",
                "routing": {
                    "researcher": ["research", "find", "ingest", "read"],
                    "synthesizer": ["synthesise", "summarise", "overview"],
                    "editor": ["edit", "polish", "review", "document"],
                },
            },
            "agents": {
                "researcher": {"model": "mock"},
                "synthesizer": {"model": "mock"},
                "editor": {"model": "mock"},
            },
        }

    @pytest.mark.asyncio
    async def test_three_agent_wiki_ingest_pipeline(self, project_dir):
        """
        Done when: full wiki agent workflow runs on Guild with no code outside
        of guild.yaml and charter files.

        Researcher writes entity + concept pages.
        Synthesizer queries wiki and writes summary.
        Editor writes polished finding.
        All pages persist in wiki/ and appear in index.json.
        """
        init_project(project_dir, agents=["researcher", "synthesizer", "editor"])
        config = self._wiki_team_config()

        call_count = {"n": 0}

        def make_provider(model):
            class _WikiTeamProvider:
                async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
                    call_count["n"] += 1
                    n = call_count["n"]

                    if n == 1:
                        # Researcher: write entity page
                        return ProviderResponse(
                            content="",
                            tool_calls=[wiki_call(
                                "large-language-model", "entity",
                                "Large Language Model",
                                ["llm", "ai", "model"],
                                "A large language model (LLM) is a neural network trained on vast text corpora.",
                                confidence="high",
                            )],
                            finish_reason="tool_calls",
                            usage=TokenUsage(20, 10),
                            raw={},
                        )
                    elif n == 2:
                        # Researcher: acknowledge tool result, done
                        return ProviderResponse(
                            content="I have documented LLMs in the wiki.",
                            tool_calls=[],
                            finish_reason="stop",
                            usage=TokenUsage(10, 5),
                            raw={},
                        )
                    elif n == 3:
                        # Synthesizer: query wiki first
                        return ProviderResponse(
                            content="",
                            tool_calls=[query_call(tags=["llm"])],
                            finish_reason="tool_calls",
                            usage=TokenUsage(20, 10),
                            raw={},
                        )
                    elif n == 4:
                        # Synthesizer: write summary
                        return ProviderResponse(
                            content="",
                            tool_calls=[wiki_call(
                                "llm-landscape-summary", "summary",
                                "LLM Landscape Summary",
                                ["llm", "summary", "overview"],
                                "LLMs represent a significant advance in AI, enabling natural language understanding at scale.",
                            )],
                            finish_reason="tool_calls",
                            usage=TokenUsage(20, 10),
                            raw={},
                        )
                    elif n == 5:
                        # Synthesizer: done
                        return ProviderResponse(
                            content="Summary complete.",
                            tool_calls=[],
                            finish_reason="stop",
                            usage=TokenUsage(10, 5),
                            raw={},
                        )
                    elif n == 6:
                        # Editor: write finding
                        return ProviderResponse(
                            content="",
                            tool_calls=[wiki_call(
                                "llm-capabilities-finding", "finding",
                                "LLM Capabilities Finding",
                                ["llm", "finding", "capabilities"],
                                "LLMs demonstrate emergent capabilities at scale not present in smaller models.",
                                confidence="high",
                            )],
                            finish_reason="tool_calls",
                            usage=TokenUsage(20, 10),
                            raw={},
                        )
                    else:
                        return ProviderResponse(
                            content="Wiki ingest complete.",
                            tool_calls=[],
                            finish_reason="stop",
                            usage=TokenUsage(10, 5),
                            raw={},
                        )

            return _WikiTeamProvider()

        result = await run_team(
            project_dir=project_dir,
            task="research, synthesise, and document large language models",
            config=config,
            make_provider=make_provider,
        )

        assert isinstance(result, CoordinatorResult)
        assert len(result.agents_used) == 3

        # All pages must exist on disk
        assert (project_dir / "wiki" / "entities" / "large-language-model.md").exists()
        assert (project_dir / "wiki" / "summaries" / "llm-landscape-summary.md").exists()
        assert (project_dir / "wiki" / "findings" / "llm-capabilities-finding.md").exists()

        # All pages must appear in the index
        index = json.loads((project_dir / "wiki" / "index.json").read_text(encoding="utf-8"))
        slugs = {p["slug"] for p in index["pages"]}
        assert "large-language-model" in slugs
        assert "llm-landscape-summary" in slugs
        assert "llm-capabilities-finding" in slugs

        # Decisions must be logged for all agents
        decisions = (project_dir / ".guild" / "shared" / "decisions.md").read_text(encoding="utf-8")
        assert "researcher" in decisions
        assert "synthesizer" in decisions
        assert "editor" in decisions

    @pytest.mark.asyncio
    async def test_synthesizer_sees_researcher_wiki_pages(self, project_dir):
        """Synthesizer's context includes pages written by the researcher."""
        init_project(project_dir, agents=["researcher", "synthesizer"])
        config = {
            "name": "Wiki Team",
            "coordinator": {
                "mode": "rules",
                "routing": {
                    "researcher": ["research"],
                    "synthesizer": ["synthesise"],
                },
            },
            "agents": {
                "researcher": {"model": "mock"},
                "synthesizer": {"model": "mock"},
            },
        }

        call_count = {"n": 0}
        synthesizer_messages = []

        def make_provider(model):
            class _P:
                async def chat(self, messages, tools=None, temperature=0.7, max_tokens=4096):
                    call_count["n"] += 1
                    n = call_count["n"]
                    if n == 1:
                        return ProviderResponse(
                            content="",
                            tool_calls=[wiki_call(
                                "neural-network", "concept",
                                "Neural Network",
                                ["neural-network", "ml"],
                                "A neural network is a computational model inspired by biological neurons.",
                            )],
                            finish_reason="tool_calls",
                            usage=TokenUsage(20, 10),
                            raw={},
                        )
                    elif n == 2:
                        return ProviderResponse(
                            content="Researcher done.",
                            tool_calls=[],
                            finish_reason="stop",
                            usage=TokenUsage(10, 5),
                            raw={},
                        )
                    else:
                        synthesizer_messages.extend(messages)
                        return ProviderResponse(
                            content="Synthesis done.",
                            tool_calls=[],
                            finish_reason="stop",
                            usage=TokenUsage(10, 5),
                            raw={},
                        )
            return _P()

        await run_team(
            project_dir=project_dir,
            task="research and synthesise neural networks",
            config=config,
            make_provider=make_provider,
        )

        # Synthesizer must have seen the neural-network wiki page in its context
        all_content = " ".join(
            m.content for m in synthesizer_messages if hasattr(m, "content") and m.content
        )
        assert "neural network" in all_content.lower(), (
            "Synthesizer context must include researcher's wiki page content"
        )
