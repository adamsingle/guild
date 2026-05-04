# Guild — Design Document

> **This is a living document.** It is updated as milestones are completed, decisions are made, and the design evolves. The build status table at the top of each milestone is the ground truth for what is and isn't done.
>
> Last updated: 2026-04-30. Milestones 1–7 complete.

---

## Table of Contents

1. [Vision & Goals](#1-vision--goals)
2. [Design Principles](#2-design-principles)
3. [Architecture Overview](#3-architecture-overview)
4. [Component Specifications](#4-component-specifications)
   - 4.1 [Provider Abstraction Layer](#41-provider-abstraction-layer)
   - 4.2 [Agent Runtime](#42-agent-runtime)
   - 4.3 [Tool System](#43-tool-system)
   - 4.4 [Coordinator](#44-coordinator)
   - 4.5 [Persistence Layer](#45-persistence-layer)
   - 4.6 [CLI](#46-cli)
   - 4.7 [Python Library Interface](#47-python-library-interface)
   - 4.8 [Memory Scaling Strategy](#48-memory-scaling-strategy)
   - 4.9 [Package Structure](#49-package-structure)
5. [Data Schemas](#5-data-schemas)
6. [Development Milestones](#6-development-milestones)
7. [Decisions Log](#7-decisions-log)
8. [Open Questions](#8-open-questions)

---

## 1. Vision & Goals

Guild is a **standalone, provider-agnostic multi-agent orchestration framework**. It is a general-purpose primitive — not tied to any IDE, cloud service, domain, or LLM provider.

### What it is

- A Python library and CLI for defining, running, and persisting teams of AI agents
- A file-based persistence model where agent state lives in your project repo
- A provider abstraction that treats Ollama, Claude, Gemini, and OpenAI as interchangeable
- A zero-cost path using local Ollama models, with no API keys required to be functional

### What it is not

- Not a replacement for LangChain/LangGraph (Guild does not try to be a full framework with hundreds of integrations)
- Not an IDE plugin or Copilot extension
- Not domain-specific (it should work equally well for code review, research, wiki-building, data analysis, or content production)
- Not opinionated about what agents do — it only cares about how they are structured, persisted, and coordinated

### Primary use cases (in priority order)

1. **Privacy-critical long-horizon knowledge work** — investigative journalism, legal aid, medical advocacy, OSINT — where local-first is non-negotiable and knowledge compounds over months
2. **Under-resourced organisations** — NGOs, advocacy groups, academic researchers — where the zero-cost path is what makes the tool viable at all
3. **Personal long-horizon projects** — genealogy, personal finance, health advocacy — where persistent memory across years is the core value
4. **Mixed-model teams** — coordinator on cheap API, workers on local Ollama, specialist tasks on powerful cloud models
5. **Developer tooling** — code review, architecture analysis (lower priority — this space is crowded)

> See [USE_CASES.md](./USE_CASES.md) for detailed analysis of each use case including exact team compositions and the rationale for why each genuinely needs Guild's specific combination of properties.

---

## 2. Design Principles

These are the non-negotiable constraints that drive every architectural decision.

**P1 — Provider agnostic at the core.**
The LLM provider must be swappable without changing anything except `guild.yaml`. No provider-specific SDK should leak into user-facing code. Internally, all providers are normalized to the same `chat(messages, tools) → response` interface.

**P2 — Zero-cost path must be first-class.**
The local Ollama path must not be a degraded experience. All features — parallel agents, persistent memory, tool calling — must work on Ollama. The free path is not a demo mode.

**P3 — File-first, git-native persistence.**
All agent state lives in plain files. No database, no cloud sync, no hidden state. `.guild/` is committed to git. Anyone who clones the repo gets the team and their history.

**P4 — Zero mandatory dependencies for core functionality.**
Core agent runtime: Python stdlib + one HTTP call. Provider SDKs are optional extras installed per-provider. No LangChain, no heavy framework required.

**P5 — Simple configuration, no code required.**
A team should be fully configurable in `guild.yaml`. Writing Python is optional, not required. The YAML schema should be learnable in 10 minutes.

**P6 — Honest status.**
README and docs clearly distinguish what is built vs. planned. No vaporware. Status badges and milestone tables are kept accurate.

---

## 3. Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                          User Interface                          │
│                    CLI (guild) / Python API                      │
└───────────────────────────┬─────────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────────┐
│                         Coordinator                              │
│   Routes tasks → agents, manages parallel execution,            │
│   merges outputs, updates shared decisions                      │
└──────┬───────────────┬────────────────┬────────────────┬────────┘
       │               │                │                │
┌──────▼──────┐ ┌──────▼──────┐ ┌──────▼──────┐ ┌──────▼──────┐
│   Agent A   │ │   Agent B   │ │   Agent C   │ │   Agent D   │
│ charter.md  │ │ charter.md  │ │ charter.md  │ │ charter.md  │
│ history*    │ │ history*    │ │ history*    │ │ history*    │
│ model: X    │ │ model: Y    │ │ model: Y    │ │ model: Z    │
└──────┬──────┘ └──────┬──────┘ └──────┬──────┘ └──────┬──────┘
       │               │                │                │
┌──────▼───────────────▼────────────────▼────────────────▼───────┐
│                     Agent Runtime                                │
│         Agentic loop: LLM call → tool calls → LLM call          │
└──────────────────────────┬──────────────────────────────────────┘
                           │
         ┌─────────────────┼─────────────────┐
         │                 │                 │
┌────────▼────────┐ ┌──────▼────────────┐ ┌─▼────────────────────┐
│ Provider Layer  │ │    Tool System    │ │    Persistence       │
│ Ollama          │ │ write_wiki_page   │ │ wiki/ ← primary      │
│ Claude          │ │ query_wiki        │ │   index.json         │
│ Gemini          │ │ web_search        │ │   entities/          │
│ OpenAI          │ │ read_file         │ │   findings/          │
│ (extensible)    │ │ (extensible)      │ │ .guild/ ← operational│
└─────────────────┘ └───────────────────┘ │   decisions.md       │
                                           │   history* (window)  │
                                           │   session logs       │
                                           └──────────────────────┘

* history = rolling window of process notes only. Knowledge lives in wiki/.
```

### Key data flows

**Single-agent task:**
`User input → Coordinator → Agent selected → Agent Runtime → (tool calls) → Response → Persistence write → User output`

**Multi-agent parallel task:**
`User input → Coordinator decomposes → N agents launched as async tasks → Results staged → Coordinator merges → Shared decisions updated → User output`

**Session startup:**
`guild.yaml loaded → Provider clients initialised → wiki/index.json loaded → Agent context assembled (charter + relevant wiki pages + recent history window + shared context) → Ready`

---

## 4. Component Specifications

### 4.1 Provider Abstraction Layer

**File:** `guild/providers.py`

**Responsibility:** Normalise all LLM providers to a single interface. Caller never needs to know which provider is being used.

**Interface:**

```python
class Provider(ABC):
    async def chat(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> ProviderResponse:
        ...

class ProviderResponse:
    content: str
    tool_calls: list[ToolCall]
    usage: TokenUsage
    raw: dict                # raw provider response, always preserved
```

**Provider strings** (used in `guild.yaml`):
- `ollama/<model>` → OllamaProvider
- `claude/<model>` → AnthropicProvider (requires `anthropic` package)
- `gemini/<model>` → GoogleProvider (requires `google-generativeai` package)
- `openai/<model>` → OpenAIProvider (requires `openai` package)
- `groq/<model>` → GroqProvider (requires `groq` package) ← *planned*

**Tool call normalisation:**
Each provider has a different tool call format. The provider layer is responsible for translating `ToolDef` objects into the provider's native format on the way in, and translating the provider's native tool call response into `ToolCall` objects on the way out. The agent runtime never sees provider-specific formats.

**Error handling:**
- Rate limits: exponential backoff with jitter, configurable max retries
- Auth errors: clear message with provider-specific setup instructions
- Network errors: retry with backoff, fail gracefully
- Model not found: clear error with suggestion

**Status:** ✅ Complete — `guild/providers.py`. All four providers implemented and tested with recorded fixtures. Tool call normalisation verified across all providers.

---

### 4.2 Agent Runtime

**File:** `guild/agent.py`

**Responsibility:** Execute a single agent's task — assembled context → agentic loop (LLM calls + tool execution) → wiki updates + session record.

**The memory model:**
Guild uses a two-layer memory model. These layers are distinct by design and must never be conflated:

- **Wiki** (`wiki/`) — the knowledge store. Permanent, structured, indexed. Agents read from it via tool calls during a task. Agents write to it when they discover, confirm, or update something meaningful. This is what compounds across the life of a project.
- **History** (`.guild/agents/{name}.history.md`) — the process log. A rolling window of recent session entries. Answers "what was I working on recently and what did I do?" Never a knowledge store.

**Context assembly:**
At the start of each task, the persistence layer assembles the agent's context in four parts:

```
1. charter.md
   Role, personality, tools, constraints. Rarely changes.

2. Relevant wiki pages (filtered)
   Load wiki/index.json → filter by task relevance (type, tags, related entities)
   → load matching pages. NOT the full wiki — only what's relevant to this task.
   This is where project knowledge lives.

3. Recent history window
   Last N session entries from history.md (default: 20 sessions, configurable).
   Process context only — what the agent was doing recently.

4. Task description
```

The agent enters each session knowing: who it is, what the project knows that's relevant to this task, what it was doing recently, and what it needs to do now.

**Agentic loop:**

```
1. Assemble context (persistence.load_agent_context(agent, task))
2. Build system prompt (charter + relevant wiki + recent history)
3. Add task to messages
4. Call LLM
5. If response contains tool calls:
   a. Execute each tool call
   b. For wiki writes: validate front matter, update wiki/index.json atomically
   c. Append tool results to messages
   d. Go to step 4
6. If response is final answer:
   a. Write session entry to history.md (process notes only — what was done)
   b. Confirm wiki was updated with any new knowledge discovered
   c. Return response
```

**Loop safety:** Maximum tool rounds is configurable (default: 20). If hit, agent returns partial result with a warning, and a partial session entry is written so nothing is lost.

**Session write protocol:**
At the end of each task, two writes happen — and they are explicitly different things:

*Wiki write (knowledge — during the task, via tool calls):*
The agent uses `write_wiki_page` or `update_wiki_page` tools whenever it discovers, confirms, or updates something meaningful about the project. This happens inside the loop, not after it. Knowledge goes to the wiki immediately, not buffered until the end.

*History write (process — after the task):*
A concise session entry appended to `history.md`:
```markdown
## Session 089 — 2025-04-28
Task: Investigate Meridian Holdings corporate structure
Actions: Read 3 documents, updated entity page, created 2 new stub pages
Wiki changes: Updated meridian-holdings.md (added offshore connection),
              created stub pages for acme-corp.md and j-smith.md
```

The history entry records *what was done*, not what was learned. What was learned is already in the wiki.

**Charter instruction (required):**
Every agent charter must include an explicit instruction on this separation. The persistence layer generates a default version during `guild init`:

> *"Write knowledge to the wiki. Write process to history. When you discover something — a new entity, a confirmed finding, a revised understanding — update the relevant wiki page immediately using the write_wiki_page tool. Do not save knowledge for the end of the session. Your history.md records what you did, not what you know."*

**Status:** ✅ Complete — `guild/agent.py`. Agentic loop, wiki-write-during, history-write-after, charter injection, `on_event` callback, partial-result safety, session logging all implemented and tested.

---

### 4.3 Tool System

**File:** `guild/tools.py`

**Responsibility:** Define all built-in tools, enforce the wiki-write contract, provide the custom tool registration mechanism, and execute tool calls safely.

**Tool tiers:**

*Primary tools — wiki-native (default for all agents):*
```python
@tool(name="write_wiki_page",
      description="Create or fully replace a wiki page. Always provide complete content.")
def write_wiki_page(
    slug: str,          # e.g. "meridian-holdings" — filename without extension
    type: str,          # entity | finding | concept | timeline | summary
    metadata: dict,     # front matter fields: title, tags, related, status, confidence
    content: str,       # full markdown body (excluding front matter)
) -> str:
    # Validates front matter, writes atomically, updates wiki/index.json
    # Returns: "wiki/entities/meridian-holdings.md written, index updated"
    ...

@tool(name="query_wiki",
      description="Search the wiki index and retrieve matching pages with content.")
def query_wiki(
    tags: list[str] | None = None,        # filter by any matching tag
    type: str | None = None,               # filter by page type
    related_to: str | None = None,         # filter by related slug
    confidence: str | None = None,         # filter by minimum confidence
    status: str | None = None,             # filter by status (default: excludes archived)
    query: str | None = None,              # full-text search across page titles + content
) -> list[WikiPage]:
    # Loads index.json, filters, returns matching pages with full content
    ...
```

*Utility tools — general file and search operations:*
```python
@tool(name="read_file", description="Read any file from the project by path.")
def read_file(path: str) -> str: ...

@tool(name="list_files", description="List files matching a glob pattern.")
def list_files(pattern: str) -> list[str]: ...

@tool(name="search_files", description="Full-text search across files in a directory.")
def search_files(query: str, path: str = ".") -> list[SearchResult]: ...

@tool(name="web_search", description="Search the web.")
async def web_search(query: str, num_results: int = 5) -> list[WebResult]: ...

@tool(name="write_file", description="Write a non-wiki file (reports, raw data, etc).")
def write_file(path: str, content: str) -> str: ...

@tool(name="append_file", description="Append content to a non-wiki file.")
def append_file(path: str, content: str) -> str: ...
```

*Coordinator-only tools:*
```python
@tool(name="update_shared_context",
      description="Append a project-wide fact to shared/context.md. Coordinator only.")
def update_shared_context(fact: str) -> str: ...
```

*Opt-in tools (not granted by default):*
```python
@tool(name="python_exec", description="Execute Python in a subprocess sandbox.")
def python_exec(code: str, timeout: int = 30) -> str: ...

@tool(name="shell", description="Run an allowlisted shell command.")
def shell(command: str) -> str: ...
```

**`web_search` implementation:**
Default: DuckDuckGo HTML scraping — zero cost, zero API key, zero new dependencies.
Override via environment variable `GUILD_SEARCH_PROVIDER`:
- `GUILD_SEARCH_PROVIDER=searxng` + `GUILD_SEARXNG_URL=http://localhost:8080` — self-hosted
- `GUILD_SEARCH_PROVIDER=brave` + `GUILD_BRAVE_API_KEY=...` — Brave Search API

If DDG scraping is blocked and no override is configured, `web_search` returns a clear error result rather than raising an exception: `{"error": "web_search_unavailable", "message": "DDG scraping failed and no GUILD_SEARCH_PROVIDER configured."}`. The agent can handle this gracefully.

**`write_wiki_page` validation behaviour:**
Front matter is validated on every call. Missing required fields: warn and auto-fill with safe defaults (`status: unverified`, `confidence: speculative`) rather than blocking the write. Log the warning to the session log. Agents that follow their charter memory protocol should never trigger this, but the fallback ensures the wiki remains consistent even if they don't.

**Tool error contract:**
All tool errors are returned as structured result objects, never as raised exceptions. The agent sees them as a tool result and can retry or recover within the agentic loop:
```python
{"error": "error_type", "message": "human-readable message", "recoverable": True|False}
```
Unrecoverable errors (e.g. filesystem permission denied) propagate to the coordinator with a partial session entry written first.

**Default tool grants per agent:**
```python
DEFAULT_TOOLS = ["write_wiki_page", "query_wiki", "read_file", "web_search"]
COORDINATOR_EXTRA_TOOLS = ["update_shared_context"]
OPT_IN_TOOLS = ["python_exec", "shell", "write_file", "append_file"]
```

**Custom tool registration:**
```python
# In guild.yaml:
agents:
  analyst:
    tools: [write_wiki_page, query_wiki, read_file, web_search, my_custom_tool]

settings:
  custom_tools:
    - module: my_project.tools
      function: my_custom_tool

# Or programmatically:
from guild import tool

@tool
def my_custom_tool(input: str) -> str:
    """Does something custom."""
    ...

team = Guild.from_config("guild.yaml")
team.register_tool(my_custom_tool)
```

**Security model:**
- `read_file`, `list_files`, `search_files`: restricted to project root, no path traversal
- `write_file`, `append_file`: restricted to project root, cannot write to `.guild/` directly
- `write_wiki_page`: restricted to `wiki/` subdirectory only
- `update_shared_context`: append-only to `.guild/shared/context.md`, coordinator only
- `python_exec`: `subprocess` with configurable timeout (default 30s), opt-in only
- `shell`: explicit allowlist of commands required in `guild.yaml`, opt-in only
- All tool calls logged to session log regardless of outcome

**Status:** ✅ Complete — `guild/tools.py`. All primary and utility tools implemented. Error contract (structured dicts, never raised exceptions) verified. Security boundaries (path traversal, `.guild/` write block) tested. `web_search` uses DDG HTML scraping, zero dependencies.

---

### 4.4 Coordinator

**File:** `guild/coordinator.py`

**Responsibility:** Receive a task, decide which agent(s) should handle it, dispatch work (sequentially or in parallel), collect results, merge into a coherent output, and update shared memory.

**Two coordination modes:**

*Rules-based (default, fast):*
Routing is defined in `guild.yaml` under `routing:`. Simple keyword/pattern matching determines which agent handles which type of task. Fast, predictable, no LLM call required for routing.

```yaml
routing:
  researcher: ["research", "find", "search", "look up"]
  analyst: ["analyse", "summarise", "extract"]
  editor: ["edit", "review", "improve", "polish"]
```

*LLM-based (optional, smarter):*
The coordinator itself is an LLM agent. It reads the team charter and decides routing dynamically. Slower and uses tokens but handles ambiguous tasks better.

```yaml
coordinator:
  mode: llm
  model: ollama/qwen2.5:14b
```

**Parallel execution:**
When multiple agents are dispatched, they run as `asyncio` tasks. Each writes to a staging area first (`/tmp/guild-stage-{session}/`). The coordinator merges staged outputs after all agents complete.

**Merge strategies** (configurable per team):
- `last_writer` — last agent to write wins (good for sequential pipelines)
- `append` — outputs concatenated in agent order
- `llm_merge` — coordinator LLM synthesises the outputs (most powerful, uses tokens)
- `custom` — user-defined merge function

**Shared memory updates:**
After each task, the coordinator appends to `.guild/shared/decisions.md`:
```
## {timestamp} — {task summary}
- Agent: {name} | Decision: {what was decided}
- Agent: {name} | Decision: {what was decided}
```

**Status:** ✅ Complete — `guild/coordinator.py`. Rules-based and LLM-based routing, sequential multi-agent dispatch, shared decisions log, team.md generation all implemented and tested.


---

### 4.5 Persistence Layer

**File:** `guild/persistence.py`

**Responsibility:** Read and write all persistent state. Enforce the wiki/history separation. Manage context assembly for agents. Maintain wiki index integrity.

**Directory structure:**

The project has two first-class persistent areas — `.guild/` for team and agent operational state, and `wiki/` for the compounding knowledge base. These are siblings, not nested.

```
wiki/                                  ← the knowledge base (first-class)
├── index.json                         # Machine-readable page directory (auto-maintained)
├── entities/                          # One page per named entity
│   └── {slug}.md                      # Front matter + content
├── findings/                          # Confirmed discoveries and conclusions
│   └── {slug}.md
├── concepts/                          # Definitions, frameworks, domain knowledge
│   └── {slug}.md
├── timelines/                         # Chronological reconstructions
│   └── {slug}.md
└── summaries/                         # Synthesised overviews
    └── {slug}.md

.guild/                                ← team and agent operational state
├── team.md                            # Human-readable team roster
├── shared/
│   ├── decisions.md                   # Append-only coordinator decisions log
│   └── context.md                     # Project facts all agents see (user-edited)
├── agents/
│   ├── {name}.charter.md              # Agent identity (rarely changes)
│   ├── {name}.history.md              # Recent session process notes (rolling window)
│   └── {name}.history.archive.md      # Older sessions (preserved, not loaded)
└── log/
    └── session-{YYYY-MM-DD-HHMMSS}.md # Full session trace
```

**wiki/index.json** — maintained by the persistence layer on every wiki write, never by hand:

```json
{
  "schema_version": "1",
  "pages": [
    {
      "file": "entities/meridian-holdings.md",
      "title": "Meridian Holdings Ltd",
      "type": "entity",
      "subtype": "organisation",
      "tags": ["shell-company", "suspect", "financial", "offshore"],
      "related": ["john-smith", "panama-papers-leak"],
      "status": "active",
      "confidence": "high",
      "first_seen": "2025-03-14",
      "last_updated": "2025-04-02"
    }
  ]
}
```

**Wiki page front matter** — required on every page, validated on every write:

```markdown
---
title: "Meridian Holdings Ltd"
type: entity          # entity | finding | concept | timeline | summary
subtype: organisation # type-specific — see schema
tags: []              # searchable keywords, agent-maintained
related: []           # slugs of related pages
status: active        # active | archived | unverified
confidence: high      # high | medium | low | speculative
first_seen: 2025-03-14
last_updated: 2025-04-02
sessions: [12, 45]    # sessions that contributed to this page
---
```

**Context assembly** — `persistence.load_agent_context(agent, task)`:

```python
def load_agent_context(agent: str, task: str) -> AgentContext:
    charter    = read_file(f".guild/agents/{agent}.charter.md")
    context    = read_file(".guild/shared/context.md")
    history    = load_recent_history(agent, window=20)   # process notes only
    wiki_pages = load_relevant_wiki_pages(task)          # filtered by index

    return AgentContext(
        charter=charter,
        wiki_pages=wiki_pages,
        history=history,
        shared_context=context,
    )

def load_relevant_wiki_pages(task: str) -> list[WikiPage]:
    index = read_json("wiki/index.json")
    # Filter by: entity names mentioned in task, matching tags, related pages
    # Returns page content, not just metadata
    # Fallback: if no strong match, return recent pages + high-confidence summaries
    ...

def load_recent_history(agent: str, window: int = 20) -> str:
    # Load last `window` session entries from history.md
    # Archive entries beyond the window to .history.archive.md
    ...
```

**Wiki write tools** — distinct from generic `write_file`, enforce schema:

```python
@tool(name="write_wiki_page")
def write_wiki_page(slug: str, type: str, content: str, metadata: dict) -> str:
    """Create or update a wiki page. Front matter is validated. Index is updated atomically."""
    validate_front_matter(metadata)
    write_atomic(f"wiki/{type}s/{slug}.md", render_page(metadata, content))
    update_index(slug, metadata)   # atomic with the page write
    return f"wiki/{type}s/{slug}.md written, index updated"

@tool(name="query_wiki")
def query_wiki(tags: list[str] = None, type: str = None,
               related_to: str = None, confidence: str = None) -> list[WikiPage]:
    """Query the wiki index and return matching pages with content."""
    index = read_json("wiki/index.json")
    return filter_and_load(index, tags=tags, type=type,
                           related_to=related_to, confidence=confidence)
```

**History write** — called by agent runtime at end of each session:

```python
def write_session_history(agent: str, session_id: str, entry: str) -> None:
    """Append a process-only session entry to history.md. Archive if window exceeded."""
    append_to_history(agent, format_session_entry(session_id, entry))
    maybe_archive_old_entries(agent, keep_window=20)
```

**Atomic writes:**
All writes use write-to-temp-then-rename. Wiki page write and index update are wrapped in the same operation — if the index update fails, the page write is rolled back. `guild doctor` detects and repairs any index drift by rescanning front matter.

**Index rebuild:**
`guild index --rebuild` reconstructs `wiki/index.json` from front matter alone. No embeddings, no external tools — pure front matter scan. Always available as a repair tool.

**Session log format:**
```markdown
# Session {timestamp}

## Task
{task description}

## Agent Activity
### {agent_name} ({model})
Wiki writes: [list of pages created or updated]
Tool calls: [summarised]
Response: {agent response}

## Decisions
{decisions appended to shared/decisions.md}

## Token Usage
{per-agent token counts, costs if calculable}
```

**Status:** ✅ Complete — `guild/persistence.py`. `init_project`, `rebuild_wiki_index`, `load_agent_context`, `write_session_history` (with rolling window + archive) all implemented and tested.

---

### 4.6 CLI

**File:** `guild/cli.py`

**Commands:**

```
guild init [--name NAME] [--agents NAMES] [--model MODEL]
    Scaffold a new guild in the current directory.
    Interactive wizard if no flags provided.
    Idempotent — safe to run multiple times.

guild chat [--verbose]
    Interactive session. Natural language input routed to agents.
    Show agent responses in real time.

guild run "<task>" [--agent NAME] [--verbose]
    One-shot task. Exits when complete.
    --agent forces routing to a specific agent.

guild status
    Show team roster, last session summary, pending tasks.

guild agent add <name> [--model MODEL] [--tools LIST]
    Add a new agent to the team.
    Creates charter.md template, updates guild.yaml.

guild agent remove <name>
    Remove an agent. Preserves history.md in .guild/archive/.

guild agent show <name>
    Print agent charter and history summary.

guild log [--n N] [--agent NAME]
    Show recent session logs. --n controls how many sessions.

guild decisions [--n N]
    Show recent entries from shared/decisions.md.

guild doctor
    Validate setup: check providers, test connections, verify file structure,
    detect and repair wiki/index.json drift.

guild index --rebuild
    Reconstruct wiki/index.json from front matter. Pure scan, no embeddings.
    Use when guild doctor detects index drift or after manual wiki edits.

guild export [--output FILE]
    Export team state to a portable JSON snapshot.

guild import <file>
    Import team state from an export snapshot.
```

**Output format:**
- Human-readable by default
- `--json` flag on all commands for machine-readable output
- `--verbose` on run/chat shows tool calls in real time as they happen
- Progress indicators for parallel execution

**Status:** ✅ Milestone 1 scope complete — `guild/cli.py`. `guild init`, `guild run`, and `guild index --rebuild` implemented. Full CLI suite (chat, status, agent, log, decisions, doctor, export/import) deferred to Milestone 4.

---

### 4.7 Python Library Interface

**File:** `guild/__init__.py`

```python
from guild import Guild

# Load from config file
team = Guild.from_config("guild.yaml")

# Or build programmatically
team = Guild(
    name="My Team",
    coordinator_model="ollama/qwen2.5:14b"
)
team.add_agent("researcher", model="ollama/qwen2.5:14b", charter="You are a researcher...")
team.add_agent("writer", model="claude/claude-haiku-4.5", charter="You are a writer...")

# Run a task
result = await team.run("Research fusion energy and write a summary")

# Access results
print(result.output)          # final output
print(result.decisions)       # decisions made
print(result.agent_outputs)   # per-agent outputs
print(result.usage)           # token usage per agent

# Interactive session
async for event in team.stream("Tell me about the project"):
    if event.type == "agent_start":
        print(f"{event.agent} is working...")
    elif event.type == "tool_call":
        print(f"  → {event.tool}({event.args})")
    elif event.type == "agent_response":
        print(f"{event.agent}: {event.content}")
```

**Status:** 🔜 Not yet built (Milestone 6)

---

### 4.8 Memory Scaling Strategy

**The short answer:** The wiki pattern solves the scaling problem if the wiki is designed correctly from the start. No vector database, no LLM compression, ever.

The file-based design has a real context window ceiling — at ~500 tokens written per session, most local models hit their limit around 200–400 sessions. For long-running investigations or literature reviews, this is realistic. The solution is architectural:

- **Wiki pages** = knowledge. Permanent, structured, front-matter indexed, retrieved by `query_wiki`. Pages are *updated* as understanding develops, not appended. The wiki never grows unboundedly for any single agent's context.
- **`history.md`** = process notes only. A fixed rolling window of the last N sessions (default: 20). Answers "what was I doing recently?" Older entries archived to `.history.archive.md`, never deleted. Never exceeds the window.

Context assembly for each session:
```
1. Load wiki/index.json          (small, always)
2. Filter pages by task          (tags, type, related — deterministic, inspectable)
3. Load matching wiki pages      (targeted, not everything)
4. Load recent history window    (fixed size, not growing)
5. Build system prompt           (charter + relevant wiki + recent history)
```

**Why not a vector database:** A vector DB does semantic work at retrieval time — cosine similarity over embeddings. A well-structured wiki does semantic work at write time — agents tag and link pages when they write them. For a system where agents control the writing, write-time organisation is more reliable, transparent, and requires zero new dependencies. The one edge case (connections the agent didn't know to make at write time) is handled by pages being living documents: when a new connection is found, the agent updates the relevant pages and the index.

**`guild index --rebuild`:** Reconstructs `wiki/index.json` from front matter alone. Pure scan, no embeddings. Available as a repair tool when `guild doctor` detects index drift.

**Status:** Design settled. Implemented across Milestone 1 (persistence layer + wiki tools) and Milestone 2 (context assembly with wiki filtering).

---

### 4.9 Package Structure

**Repo layout:**

```
guild/
├── guild/                    # the library
│   ├── __init__.py           # Guild class, public API
│   ├── providers.py          # LLM provider abstraction
│   ├── agent.py              # Agent runtime + agentic loop
│   ├── coordinator.py        # Task routing + parallel dispatch
│   ├── tools.py              # Built-in tools + registration
│   ├── persistence.py        # File I/O, wiki index, context assembly
│   └── cli.py                # Click-based CLI
├── tests/
│   ├── conftest.py           # Shared fixtures, temp dirs, provider mocks
│   ├── test_providers.py     # Provider normalisation (recorded fixtures, no live calls)
│   ├── test_agent.py         # Agent loop, context assembly, history windowing
│   ├── test_tools.py         # Tool execution, front matter validation, security
│   ├── test_persistence.py   # Wiki writes, index updates, atomicity
│   ├── test_coordinator.py   # Routing, sequential + parallel dispatch
│   └── test_cli.py           # CLI commands (subprocess-based)
├── examples/
│   ├── wiki-team/            # LLM wiki reference use case
│   │   ├── guild.yaml
│   │   └── agents/
│   ├── research-team/        # General research use case
│   │   ├── guild.yaml
│   │   └── agents/
│   └── README.md             # How to run the examples
├── docs/                     # Extended documentation (future)
├── pyproject.toml            # Hatch-based packaging
├── README.md
├── DESIGN.md
├── USE_CASES.md
├── CONTRIBUTING.md
└── .github/
    └── workflows/
        └── ci.yml            # pytest on push, Python 3.9/3.11/3.12

```

**`pyproject.toml` structure:**

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "guild-agents"
version = "0.1.0"
requires-python = ">=3.9"
dependencies = []              # zero mandatory dependencies

[project.optional-dependencies]
ollama   = []                  # Ollama uses plain HTTP — no SDK needed
claude   = ["anthropic>=0.20"]
gemini   = ["google-generativeai>=0.5"]
openai   = ["openai>=1.0"]
groq     = ["groq>=0.4"]
all      = ["anthropic>=0.20", "google-generativeai>=0.5", "openai>=1.0"]
dev      = ["pytest", "pytest-asyncio", "pytest-mock", "hatch"]

[project.scripts]
guild = "guild.cli:main"

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

**Test strategy:**

- **Provider tests** use recorded HTTP fixtures (via `pytest-mock` or saved response JSON files). No live API calls in CI. Each provider has a `fixtures/` subdirectory with sample responses for normal, tool-call, rate-limit, and error cases.
- **Persistence tests** use `tmp_path` (pytest built-in) for isolated temp directories. Each test gets a clean slate. Index atomicity is tested by injecting failures between page write and index update.
- **Tool tests** verify security boundaries (path traversal blocked, wiki-only writes for `write_wiki_page`), front matter validation behaviour, and error contract (structured results, never raised exceptions).
- **Integration tests** in `tests/integration/` are marked `@pytest.mark.integration` and skipped in CI unless `GUILD_RUN_INTEGRATION=1` is set. These run full agentic loops against real providers.

**Session ID format:**
`YYYYMMDD-HHMMSS` (e.g. `20250429-142301`). Generated from `datetime.utcnow()`. Self-documenting, sortable, no state file required, collision-safe for single-machine use. Used in history entries, session log filenames, and wiki page `sessions:` front matter lists.

**Status:** ✅ Design settled. Implemented across Milestone 1 (persistence layer + wiki tools). Wiki filtering uses `wiki/index.json` at write time, no vector DB. History is a fixed rolling window of 20 sessions, archiving to `.history.archive.md`.

---

## 5. Data Schemas

### guild.yaml

```yaml
# Required
name: string

# Optional — coordinator configuration
coordinator:
  model: string              # provider/model-name, default: first agent's model
  mode: "rules" | "llm"     # default: rules
  routing:                   # used when mode: rules
    {agent_name}: [string]   # keywords that route to this agent

# Required — at least one agent
agents:
  {name}:                    # agent name, used in @mentions and routing
    model: string            # provider/model-name, required
    tools: [string]          # default: [write_wiki_page, query_wiki, read_file, web_search]
    charter: string          # path to charter.md OR inline string
    temperature: float       # default: 0.7
    max_tokens: int          # default: 4096

# Optional — project-level settings
settings:
  max_tool_rounds: int       # default: 20
  history_window: int        # session entries to keep in active history, default: 20
  parallel: bool             # default: true
  merge_strategy: string     # default: llm_merge
  log_level: string          # default: info
  guild_dir: string          # default: .guild
  wiki_dir: string           # default: wiki
```

### Wiki Page Front Matter

Required on every wiki page. Validated by `write_wiki_page` tool on every write.

```yaml
---
title: string             # required — human-readable page title
type: string              # required — entity | finding | concept | timeline | summary
subtype: string           # optional — type-specific (e.g. person | organisation | location)
tags: [string]            # required — searchable keywords, agent-maintained
related: [string]         # optional — slugs of related pages (enables graph traversal)
status: string            # required — active | archived | unverified
confidence: string        # required — high | medium | low | speculative
first_seen: date          # auto-set on creation, YYYY-MM-DD
last_updated: date        # auto-updated on every write, YYYY-MM-DD
sessions: [int]           # auto-updated — session IDs that contributed to this page
---
```

### Agent Charter (charter.md)

```markdown
# {Agent Name}

## Role
{One sentence describing what this agent does}

## Responsibilities
{Bullet list of what this agent is responsible for}

## Constraints
{What this agent should NOT do — important for safety and scope}

## Voice & Style
{How this agent communicates — tone, format, detail level}

## Memory Protocol
Write knowledge to the wiki. Write process to history.

When you discover something — a new entity, a confirmed finding, a revised
understanding — use write_wiki_page immediately. Do not wait until the end
of the session. Do not write project knowledge to your history.

Your history records what you did. The wiki records what you know.

## Tools
{Which tools this agent uses and when}
```

### ProviderResponse

```python
@dataclass
class ProviderResponse:
    content: str
    tool_calls: list[ToolCall]
    finish_reason: str        # "stop" | "tool_calls" | "max_tokens" | "error"
    usage: TokenUsage
    raw: dict
```

---

## 6. Development Milestones

### Milestone 1 — Core Runtime ✅
**Goal:** Single agent, working across all four providers, with tool calling and wiki-native memory from day one.

| Task | Status |
|---|---|
| `providers.py` — Ollama provider | ✅ |
| `providers.py` — Claude provider | ✅ |
| `providers.py` — Gemini provider | ✅ |
| `providers.py` — OpenAI provider | ✅ |
| Tool call normalisation across providers | ✅ |
| `tools.py` — `write_wiki_page` with front matter validation + atomic index update | ✅ |
| `tools.py` — `query_wiki` with tag/type/related filtering | ✅ |
| `tools.py` — `read_file`, `list_files`, `search_files`, `web_search` | ✅ |
| `persistence.py` — wiki directory scaffold + `index.json` initialisation | ✅ |
| `persistence.py` — `load_agent_context()` with wiki filtering + history window | ✅ |
| `persistence.py` — `write_session_history()` with rolling window + archive | ✅ |
| `persistence.py` — `guild index --rebuild` from front matter | ✅ |
| `agent.py` — agentic loop with wiki-write-during + history-write-after | ✅ |
| `agent.py` — charter memory protocol injection | ✅ |
| `guild.yaml` parsing | ✅ |
| Single-agent end-to-end test (agent writes wiki page, index updates, next session loads it) | ✅ |

**Done when:** `guild run "do something"` works with a single-agent team on Ollama and Claude, writes knowledge to the wiki, and the next session loads relevant wiki pages into context.

**Status:** ✅ **Complete.** 142 tests pass (134 unit, 8 integration). All definition-of-done criteria verified:
- `guild run "<task>"` works end-to-end with `--mock` and with live Ollama
- Agent writes wiki pages during the agentic loop (not after)
- `wiki/index.json` updated atomically on every write
- Second session loads wiki pages written in first session into context
- Session history written to `.guild/agents/{name}.history.md` after every run
- `guild index --rebuild` reconstructs index from front matter scan
- History rolling window archives entries beyond the configured window

---

### Milestone 2 — Team Coordination ✅
**Goal:** Multiple agents, sequential routing, shared memory.

| Task | Status |
|---|---|
| `coordinator.py` — rules-based routing | ✅ |
| `coordinator.py` — LLM-based routing | ✅ |
| Sequential multi-agent task execution | ✅ |
| `shared/decisions.md` updates | ✅ |
| `shared/context.md` injection | ✅ |
| `team.md` generation and update | ✅ |
| Multi-agent end-to-end test | ✅ |

**Done when:** A 3-agent team can handle a task sequentially, each agent building on the previous one's output, with decisions logged.

**Status:** ✅ **Complete.** 178 tests pass (168 unit, 10 integration). All definition-of-done criteria verified:
- `guild run "<task>"` routes through coordinator (rules-based and LLM-based)
- 3-agent sequential team: each agent receives previous agent's output as context
- `shared/decisions.md` updated after every run with per-agent summaries
- `guild init` writes `.guild/team.md` with agent roster
- `guild run --agent <name>` overrides routing to a specific agent
- All Milestone 1 tests continue to pass

---

### Milestone 3 — Parallel Execution ✅
**Goal:** Multiple agents running simultaneously, outputs merged.

| Task | Status |
|---|---|
| `asyncio` task dispatch in coordinator | ✅ |
| Staging area for parallel agent outputs | ✅ |
| Merge strategies: `last_writer`, `append` | ✅ |
| Merge strategy: `llm_merge` | ✅ |
| Real-time progress output during parallel execution | ✅ |
| Parallel execution end-to-end test | ✅ |

**Done when:** A 3-agent team processes a task in parallel, outputs are merged, all decisions logged.

**Status:** ✅ **Complete.** 197 tests pass (188 unit, 9 integration skipped). All definition-of-done criteria verified:
- `settings.parallel: true` in `guild.yaml` triggers `asyncio.gather` dispatch
- All three merge strategies implemented: `last_writer`, `append`, `llm_merge`
- `llm_merge` uses the coordinator model to synthesise outputs; falls back to `last_writer` on error
- `coordinator_parallel_start` / `coordinator_parallel_done` events emitted for real-time progress
- `wiki_write_lock` (asyncio.Lock) shared across parallel agents serialises `write_wiki_page` calls
- Single-agent and sequential paths unchanged; all Milestone 1 and 2 tests continue to pass

---

### Milestone 4 — CLI & Developer Experience ✅
**Goal:** Polished CLI that makes setup and daily use frictionless.

| Task | Status |
|---|---|
| `guild init` — interactive wizard | ✅ |
| `guild init` — flags-only mode | ✅ |
| `guild chat` — interactive session | ✅ |
| `guild run` — one-shot task | ✅ |
| `guild status` | ✅ |
| `guild agent add/remove/show` | ✅ |
| `guild log` | ✅ |
| `guild decisions` | ✅ |
| `guild doctor` | ✅ |
| `guild export` / `guild import` | ✅ |
| `pip install guild-agents` packaging | ✅ |

**Done when:** A new user can go from zero to a running team with `pip install guild-agents && guild init && guild run "hello"`.

**Status:** ✅ **Complete.** 250 tests pass (197 carried forward, 53 new). All CLI commands implemented and tested:
- `guild init` runs an interactive wizard (stdin-driven) when no flags given; flags mode skips wizard
- `guild chat` loops until "quit"/"exit", runs each message through the coordinator
- `guild status` shows team roster, last session, total sessions; supports `--json`
- `guild agent add/remove/show` creates charters, updates guild.yaml, archives on remove
- `guild log` shows recent session log files with `--n` and `--agent` filters
- `guild decisions` shows recent entries from shared/decisions.md with `--n`
- `guild doctor` validates project structure and auto-repairs missing/corrupt wiki/index.json
- `guild export/import` round-trips full team state (guild.yaml, agents, wiki, shared) as JSON
- `pyproject.toml` already configured for `pip install guild-agents` with optional extras

---

### Milestone 5 — Reference Use Case (LLM Wiki) ✅
**Goal:** Port the LLM Wiki agent to run on top of Guild. Validates the abstraction.

| Task | Status |
|---|---|
| Define wiki team `guild.yaml` | ✅ |
| Port researcher agent charter | ✅ |
| Port synthesizer agent charter | ✅ |
| Port editor agent charter | ✅ |
| Validate all wiki tools work through Guild tool system | ✅ |
| End-to-end wiki ingest test | ✅ |
| Document as example use case in README | ✅ |

**Done when:** The full wiki agent workflow runs on Guild with no code outside of `guild.yaml` and charter files.

**Status:** ✅ **Complete.** 265 tests pass (250 carried forward, 15 new). All definition-of-done criteria verified:
- `examples/wiki-team/guild.yaml` defines a three-agent team (researcher, synthesizer, editor) with rules-based routing
- Researcher charter ports the INGEST workflow from LLM-wiki: read source → extract entities/concepts → `write_wiki_page`
- Synthesizer charter ports the QUERY workflow: `query_wiki` → connect ideas → write summaries and findings
- Editor charter ports the LINT workflow: find gaps and contradictions → write finding pages → fix front matter
- All five wiki page types (entity, concept, finding, timeline, summary) confirmed writable through the Guild agent runtime
- End-to-end three-agent pipeline test: researcher writes entity, synthesizer queries and writes summary, editor writes finding — all pages persist in `wiki/` and appear in `index.json`
- README updated with example setup and usage instructions
- Key porting decisions: LLM-wiki's manual `index.md` maintenance → Guild's automatic `wiki/index.json`; LLM-wiki's `write_file` → Guild's `write_wiki_page` (validated front matter); LLM-wiki's `append_log` → Guild's automatic `history.md`; single monolithic agent → three specialists

---

### Milestone 6 — Python Library Interface ✅
**Goal:** Guild usable as an importable library, not just a CLI.

| Task | Status |
|---|---|
| `Guild` class with `from_config()` | ✅ |
| `team.run()` async API | ✅ |
| `team.stream()` streaming API | ✅ |
| `team.add_agent()` programmatic API | ✅ |
| `team.register_tool()` custom tool API | ✅ |
| Library usage examples in docs | ✅ |

**Status:** ✅ **Complete.** 296 tests pass (265 carried forward, 31 new). All definition-of-done criteria verified:
- `Guild.from_config("guild.yaml")` loads name, agents, and routing from any guild.yaml — project_dir defaults to the YAML's parent directory
- `Guild(name=..., project_dir=...)` + `team.add_agent()` builds a team in code with no config file; charter strings are written to `.guild/agents/` on add
- `team.run(task)` returns `RunResult` with `.output`, `.decisions` (this run's entries only), `.agent_outputs` (per-agent dict), and `.usage`; `agent=` param overrides routing
- `team.stream(task)` is an async generator yielding `StreamEvent` objects — `agent_start`, `tool_call` (with `.tool` and `.args`), and `agent_response` (with `.content`)
- `@tool` decorator infers JSON schema from Python type hints; handles both runtime types and string annotations (`from __future__ import annotations`)
- `team.register_tool(fn)` makes custom tools available inside the agentic loop — ToolDef sent to the LLM, callable wired into the tool registry
- `extra_tools` threaded through `run_team()` and `run_agent()` without breaking existing callers
- `coordinator_done` event now includes `output` field (non-breaking addition used by `stream()`)
- Usage examples in `examples/library_usage.py` covering all five API surfaces

---

### Milestone 7 — LLM-Assisted Team Creation ✅
**Goal:** `guild create "<description>"` generates a complete, runnable team from a natural language description.

| Task | Status |
|---|---|
| `guild create` CLI command — parser, dispatcher | ✅ |
| `_generate_team_config()` — LLM call returning structured JSON | ✅ |
| `_extract_json_config()` — robust JSON extraction (handles prose, markdown fences) | ✅ |
| `_mock_team_config()` — deterministic mock for `--mock` flag | ✅ |
| `_write_generated_guild_yaml()` — writes guild.yaml with routing rules | ✅ |
| Charter files written per agent from LLM output | ✅ |
| Project scaffold (`init_project`, `write_team_md`) wired in | ✅ |
| `--model` flag (defaults to `ollama/gemma4:26b`) | ✅ |
| Failure: exits non-zero if `guild.yaml` already exists | ✅ |
| Generated team passes `guild doctor` and `guild run --mock` | ✅ |

**Done when:** `guild create "I need a team that researches topics and writes summaries"` produces a `guild.yaml` with routing rules and charter files, scaffolds `.guild/` and `wiki/`, and the team runs immediately with `guild run "<task>"`.

**Status:** ✅ **Complete.** 320 tests pass (296 carried forward, 24 new). All definition-of-done criteria verified:
- `guild create "<description>" --model <model>` calls the LLM with a structured prompt and parses the JSON response
- `_extract_json_config` handles plain JSON, markdown-fenced JSON, and JSON embedded in prose
- Generated `guild.yaml` includes `coordinator`, `agents`, and `routing` (keywords per agent) sections
- Charter files written to `.guild/agents/{name}.charter.md` with the Guild charter template structure
- `--mock` flag returns a deterministic two-agent config (researcher + writer) — no LLM call
- Command exits non-zero if `guild.yaml` already exists, leaving it untouched
- Created team passes `guild doctor`, `guild status`, and `guild run --mock`

---

## 7. Decisions Log

> Significant design decisions are recorded here as they are made, with rationale and alternatives considered.

### D001 — Name: `guild`
**Date:** Pre-development  
**Decision:** Name the project `guild`.  
**Rationale:** Evokes craftspeople with different specialisations working independently or together, knowledge that accumulates with the craft, no corporate or military connotations. Easy to install, easy to say.  
**Alternatives considered:** `formation` (too military), `ensemble` (musical), `relay` (implies handoff, not collaboration)  

### D002 — File-first persistence over database
**Date:** Pre-development  
**Decision:** All state lives in plain markdown/YAML files in `.guild/`. No database, no cloud sync.  
**Rationale:** Git-native (team travels with the repo), human-readable and editable, zero infrastructure, aligns with Squad's proven pattern. Complexity of a database not justified.  
**Trade-off:** File-based state is slower and harder to query at scale. Acceptable for the target use case (project teams of 2-10 agents).

### D003 — Python stdlib + optional provider SDKs
**Date:** Pre-development  
**Decision:** Core runtime has zero mandatory dependencies. Provider SDKs (anthropic, openai, etc.) are optional extras.  
**Rationale:** Keeps the zero-cost Ollama path truly dependency-free. Users only install what they need.  
**Implementation:** `pip install guild-agents[claude]`, `pip install guild-agents[openai]`, etc.

### D004 — Coordinator-mediated agent communication
**Date:** Pre-development  
**Decision:** Agents do not communicate directly with each other. All inter-agent communication goes through the coordinator.  
**Rationale:** Simpler to reason about, easier to log and audit, prevents runaway agent loops. Agent-to-agent direct communication is a future option, not default.  
**Trade-off:** Less flexible for highly collaborative agent patterns. Revisit in a later milestone.

### D005 — `guild.yaml` as zero-code configuration
**Date:** Pre-development  
**Decision:** A full team must be configurable in YAML without writing Python.  
**Rationale:** Lowers the barrier for non-developers. Writing Python is opt-in, not required.  
**Implementation:** `squad.config.ts` requires TypeScript — we deliberately avoid this.

### D006 — Wiki-native structured retrieval over vector database
**Date:** Pre-development
**Decision:** Memory scaling is solved by (1) enforced front matter schema on all wiki pages, (2) agent-maintained `wiki/index.json` as the retrieval primitive, and (3) a fixed rolling window for `history.md`. No vector database, no LLM compression. `guild compress` and `guild index --build` (vector) are not in scope.
**Rationale:** A vector DB does semantic work at retrieval time via cosine similarity. A well-structured wiki does semantic work at write time — agents tag and link pages when they write them. Write-time organisation is more reliable, fully transparent, and zero new dependencies. The one edge case (connections unknown at write time) is handled by pages being living documents: when a new connection is made, the agent updates the relevant pages and the index.
**What was rejected:** `faiss-cpu` + `sentence-transformers` as optional dependency. Adds setup friction, opaque retrieval (can't inspect why something loaded), unnecessary if wiki structure is designed correctly from the start.

### D007 — Packaging: Hatch + `guild-agents` extras
**Date:** Pre-development
**Decision:** Use Hatch for packaging. Package name `guild-agents`. Provider SDKs as optional extras: `guild-agents[claude]`, `guild-agents[openai]`, `guild-agents[gemini]`, `guild-agents[all]`.
**Rationale:** Hatch handles optional extras cleanly without the lock-file overhead of Poetry. The `[extra]` pattern is the right UX for a tool where users only install what they need.

### D008 — Test framework: pytest + pytest-asyncio
**Date:** Pre-development
**Decision:** `pytest` with `pytest-asyncio` (asyncio_mode = "auto"). Provider tests use recorded fixtures — no live API calls in CI. Integration tests behind `GUILD_RUN_INTEGRATION=1` env flag.
**Rationale:** pytest is standard, pytest-asyncio is required for provider and agent tests. Recorded fixtures make CI fast, free, and deterministic. Live integration tests are opt-in.

### D009 — Session ID format: `YYYYMMDD-HHMMSS`
**Date:** Pre-development
**Decision:** Session IDs are ISO-style timestamps: `20250429-142301`. Generated from `datetime.utcnow()`.
**Rationale:** Self-documenting, naturally sortable, no state file needed to track sequence, collision-safe for single-machine use. Human-readable in front matter `sessions:` lists and session log filenames.
**Trade-off:** Two sessions starting in the same second would collide. Acceptable — if this becomes an issue, append a 2-char random suffix.

### D010 — `write_wiki_page` is single tool, create-or-replace
**Date:** Pre-development
**Decision:** One tool handles both create and update. Agent always provides full page content. No partial update or merge mode.
**Rationale:** Simpler mental model. Agent that has just called `query_wiki` already has the full current content to rewrite. Merge logic would be complex and error-prone. If the agent needs to update a section, it reads the page first, edits in memory, rewrites in full.

### D011 — `web_search` default: DuckDuckGo HTML scraping
**Date:** Pre-development
**Decision:** Default implementation scrapes DuckDuckGo HTML — zero cost, zero API key, zero new dependencies. Override via `GUILD_SEARCH_PROVIDER` env var (values: `searxng`, `brave`). Graceful degradation: returns structured error result rather than raising exception if DDG is unreachable.
**Rationale:** Preserves zero-cost zero-setup principle. DDG scraping is fragile but fixable when it breaks. The env var override gives users a reliable path without making it mandatory.

### D012 — Tool error contract: structured results, never raised exceptions
**Date:** Pre-development
**Decision:** All tool errors are returned as `{"error": "type", "message": "...", "recoverable": bool}` result objects. Exceptions are never allowed to propagate from a tool call to the agent loop.
**Rationale:** The agent must be able to see and respond to tool errors within the agentic loop. An unhandled exception would crash the loop and lose the session. Structured error results let the agent retry, route around the failure, or surface a clear message.
**Special cases:**
- Missing `related:` slug in front matter → warn in session log, don't block write
- Missing/corrupt `wiki/index.json` → auto-rebuild from front matter scan, log warning
- Front matter schema violation → warn and auto-fill safe defaults (`status: unverified`, `confidence: speculative`)

### D013 — `shared/context.md` ownership
**Date:** Pre-development
**Decision:** `shared/context.md` is human-written by default. The coordinator can append to it via `update_shared_context` tool, but only when coordinator mode is `llm`. Individual agents cannot write to it directly.
**Rationale:** Shared context is project-wide ground truth. Allowing all agents to write it freely would create conflicts and noise. Human-controlled by default; coordinator can add to it when operating autonomously.

---

## 8. Open Questions

> Questions that need answers before or during the relevant milestone.

**Q1 — Tool sandboxing for `python_exec`** *(Milestone 1)*
`subprocess` with configurable timeout (default 30s) is the implementation. Still to decide: what is the working directory for the subprocess? Should it have read access to the project root? Write access? Leaning toward read-only project root access, write access only to a designated `outputs/` directory.

**Q2 — History.md size management** *(Resolved — see D006 and Section 4.8)*
Rolling window of 20 sessions (configurable). Wiki-as-primary-memory means history never accumulates knowledge. Older sessions archived to `.history.archive.md`.

**Q3 — Parallel wiki write conflicts** *(Milestone 3)*
When two agents running in parallel both attempt to write to the same wiki page, how is this handled? The staging area prevents OS-level corruption but the merge logic for wiki page *content* is unresolved. Options: (a) coordinator holds a per-slug lock, last writer wins; (b) coordinator queues wiki writes and applies them serially after parallel tasks complete; (c) agents write to slug-namespaced staging pages, coordinator merges. Leaning toward (b) — serial wiki writes with parallel agent execution. To be resolved at Milestone 3.

**Q4 — PyPI package name**
Is `guild-agents` available on PyPI? Check before first publish. Alternatives: `guild-ai`, `pyguild`.

**Q5 — Windows compatibility**
Linux/Mac-first. `pathlib.Path` throughout (no `os.path` string joins). File locking behaviour on Windows differs from POSIX — atomic rename may need platform-specific handling. To be tested explicitly before v1.0.

**Q6 — Streaming responses for long tasks** *(Milestone 3)*
`--verbose` shows tool calls in real time. Streaming partial LLM text from in-progress parallel agents is unresolved. Needs design before Milestone 3. Options: async generator per agent piped to a multiplexed terminal display, or suppress streaming and show a spinner per agent with final output on completion.

**Q7 — Front matter auto-fill defaults** *(Milestone 1)*
When front matter fields are missing on a `write_wiki_page` call, auto-fill: `status: unverified`, `confidence: speculative`, `tags: []`, `related: []`. Log the warning. This is the agreed behaviour (D012) but the exact auto-fill values should be validated against real agent output before finalising.

**Q8 — LLM-assisted team creation** *(Resolved — Milestone 7)*
Implemented as `guild create "<description>" [--model MODEL] [--mock]`. The LLM generates a structured JSON config (name, agents with routing keywords and charter text). `_extract_json_config` handles raw JSON, markdown-fenced JSON, and JSON embedded in prose. The generated `guild.yaml` includes a `coordinator.routing` section with per-agent keyword lists. Charter files are written to `.guild/agents/`. The `--mock` flag bypasses the LLM for testing and CI.
