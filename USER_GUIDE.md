# Guild User Guide

This guide covers everything you need to go from zero to a running team — installation, configuration, the memory model, all CLI commands, the Python API, and custom tools.

---

## Contents

1. [Installation](#1-installation)
2. [Creating a Team](#2-creating-a-team)
3. [Running Tasks](#3-running-tasks)
4. [Understanding the File Structure](#4-understanding-the-file-structure)
5. [The Memory Model](#5-the-memory-model)
6. [guild.yaml Reference](#6-guildyaml-reference)
7. [Agent Charters](#7-agent-charters)
8. [Providers](#8-providers)
9. [Routing](#9-routing)
10. [Parallel Execution](#10-parallel-execution)
11. [Built-in Tools](#11-built-in-tools)
12. [Custom Tools](#12-custom-tools)
13. [CLI Reference](#13-cli-reference)
14. [Python Library API](#14-python-library-api)
15. [Troubleshooting](#15-troubleshooting)

---

## 1. Installation

### Requirements

- Python 3.9+
- [Ollama](https://ollama.com) for the local zero-cost path

```bash
# Install Ollama, then pull a model
ollama pull gemma4:26b
```

### Install Guild

Guild is not yet published to PyPI. Install directly from the repository:

```bash
pip install git+https://github.com/adamsingle/guild.git
```

With provider extras:

```bash
pip install "guild-agents[claude] @ git+https://github.com/adamsingle/guild.git"
pip install "guild-agents[gemini] @ git+https://github.com/adamsingle/guild.git"
pip install "guild-agents[openai] @ git+https://github.com/adamsingle/guild.git"
pip install "guild-agents[all] @ git+https://github.com/adamsingle/guild.git"
```

By default Guild has **zero mandatory dependencies** — the Ollama path works out of the box. Install provider extras only for the APIs you use.

### Updating

To update to the latest version from the main branch:

```bash
pip install --upgrade "guild-agents[all] @ git+https://github.com/adamsingle/guild.git"
```

Replace `[all]` with whichever extras you installed originally (`[claude]`, `[gemini]`, `[openai]`, or omit entirely for the zero-dep Ollama-only install). No changes to your project files are needed after updating.

### Development install (recommended if you want to edit the code)

```bash
git clone https://github.com/yourusername/guild
cd guild
pip install -e ".[dev]"
pytest   # confirm everything passes
```

---

## 2. Creating a Team

There are three paths. Choose based on how much control you want up front.

---

### Path A — `guild create` (recommended for new projects)

An LLM-guided conversation that designs your team for you.

```bash
mkdir investigation && cd investigation
guild create
```

Guild asks what your project is about, then proposes a team of 2–4 agents with names, descriptions, and routing keywords. You review, request changes, and confirm:

```
What is your project about?
> A team that investigates corporate structures and documents findings

Here is a suggested team for corporate investigation work.

Team: Investigation Team
  researcher        Searches for information on corporate entities and ownership structures.
  analyst           Cross-references findings and identifies connections between entities.
  writer            Synthesises confirmed findings into clear wiki pages and reports.

Ready to create this team? [Y/n]: n
What would you like to change?
> rename analyst to investigator

...

Ready to create this team? [Y/n]:
```

Press Enter (or type `y`) to confirm. Guild writes stub charter files and a `guild.yaml` with a commented routing example — ready to customise.

With a specific model:

```bash
guild create --model claude/claude-haiku-4-5
```

What gets created:

```
guild.yaml                  ← config with agents and commented routing example
.guild/
├── agents/
│   ├── researcher.charter.md   ← stub with Role filled in, TODOs for the rest
│   ├── investigator.charter.md
│   ├── writer.charter.md
│   └── _example.charter.md    ← fully documented reference charter
├── shared/
│   ├── decisions.md
│   └── context.md
└── ...
wiki/
└── index.json
```

The stub charters have the agent's description in the Role section and `TODO` markers for Responsibilities, Constraints, and Tools. Edit them before running — good charters make a big difference.

```bash
guild agent show researcher
```

---

### Path B — Interactive wizard

```bash
mkdir my-project && cd my-project
guild init
```

The wizard asks for team name, then loops per agent — name then one-line description — until you press Enter on a blank name:

```
Guild team setup
----------------
Team name [My Team]: Research Squad

Agent name (press Enter when done): Mike
What does Mike do? Researches corporate structures and ownership chains

Agent name (press Enter when done): Sarah
What does Sarah do? Writes summaries and wiki pages from research findings

Agent name (press Enter when done):

Default model [ollama/gemma4:26b]:
```

Produces stub charters (description in Role, TODOs for the rest) and a `_example.charter.md` reference file.

---

### Path C — Flags only (scripted setup)

```bash
guild init --name "Research Team" --agents "Mike:researches corporate structures,Sarah:writes summaries" --model ollama/gemma4:26b
```

Name-with-description format: `"Name:one line description"`. Names-only also works for backward compatibility:

```bash
guild init --name "Research Team" --agents researcher,analyst,writer
```

All flags, no prompts. Produces the same stub charters as the wizard.

---

## 3. Running Tasks

### One-shot task

```bash
guild run "Research recent advances in solid-state batteries"
```

Guild routes the task to the appropriate agent (or agents), runs the agentic loop, and prints the result. State is persisted — the next run will load relevant wiki pages from this one.

### Force a specific agent

```bash
guild run "Review the wiki for gaps" --agent editor
```

Bypasses routing and runs only the named agent.

### Verbose mode — see tool calls in real time

```bash
guild run "Investigate Meridian Holdings" --verbose
```

Prints each LLM call, tool invocation, and tool result as it happens.

### Interactive session

```bash
guild chat
```

Loop until you type `quit` or `exit`. By default, messages go to the **built-in conductor** — an agent that reads your team roster and decides whether to answer directly or delegate to a specialist. Every response is prefixed with the agent that produced it:

```
[conductor]: I'll have the researcher look into that.
  [conductor → researcher]
[conductor]: The researcher found the following...
```

To talk directly to one agent, bypassing the conductor:

```bash
guild chat --agent researcher
```

Good for exploratory work, debugging individual agent behaviour, or when you know exactly which specialist you need.

### Testing without a real LLM

```bash
guild run "Test task" --mock
```

Uses a mock provider that echoes the task. Useful for checking routing and file structure without consuming tokens.

---

## 4. Understanding the File Structure

```
my-project/
│
├── guild.yaml                         ← Team configuration (edit this)
│
├── wiki/                              ← The knowledge base (commit to git)
│   ├── index.json                     ← Auto-maintained by Guild, never edit by hand
│   ├── entities/                      ← Named entities: people, orgs, places, systems
│   │   └── meridian-holdings.md
│   ├── findings/                      ← Confirmed discoveries and conclusions
│   │   └── offshore-connection.md
│   ├── concepts/                      ← Definitions, frameworks, domain knowledge
│   ├── timelines/                     ← Chronological reconstructions
│   └── summaries/                     ← Synthesised overviews
│
└── .guild/                            ← Operational state (commit to git)
    ├── team.md                        ← Human-readable roster (auto-generated)
    ├── shared/
    │   ├── decisions.md               ← Append-only log of coordinator decisions
    │   └── context.md                 ← Project facts all agents load on startup
    ├── agents/
    │   ├── researcher.charter.md      ← Agent identity — edit this
    │   ├── researcher.history.md      ← Rolling process notes (last 20 sessions)
    │   ├── researcher.history.archive.md  ← Older sessions, preserved not deleted
    │   └── ...
    └── log/
        └── session-20260504-142301.md ← Full trace of every session
```

**Both `wiki/` and `.guild/` should be committed to git.** This is the point — your team, their knowledge, and every decision they've made travels with the project. Anyone who clones the repo gets the team.

---

## 5. The Memory Model

Guild uses a strict two-layer memory design. Understanding this is key to getting good behaviour from your agents.

### Layer 1: The wiki (knowledge)

`wiki/` is the permanent knowledge store. Agents write to it during a session using the `write_wiki_page` tool. Pages are structured markdown with validated front matter:

```markdown
---
title: Meridian Holdings Ltd
type: entity
subtype: organisation
tags: [shell-company, financial, offshore]
related: [john-smith, panama-papers-leak]
status: active
confidence: high
first_seen: 2025-03-14
last_updated: 2025-04-02
---

Meridian Holdings Ltd is a shell company registered in the British Virgin Islands...
```

The `wiki/index.json` file is maintained automatically on every write. At the start of each session, Guild filters the index by the current task and loads only the relevant pages into context — not the whole wiki.

**The wiki is what compounds over time.** After 50 sessions, an agent that has been investigating a topic has a structured, cross-referenced knowledge base that gets loaded into every relevant future session.

### Layer 2: History (process)

`.guild/agents/{name}.history.md` records what the agent *did* in each session — not what it learned. A typical entry:

```markdown
## Session 20260504-142301
Task: Investigate offshore structure of Meridian Holdings
Actions: Read 3 documents, searched for BVI registration records
Wiki changes: Updated meridian-holdings.md (added offshore connection),
              created stub pages for acme-corp.md and j-smith.md
```

History is a rolling window of the last 20 sessions. Older entries are archived to `.history.archive.md` — never deleted. The window size is configurable in `guild.yaml`.

### The rule

> **Write knowledge to the wiki. Write process to history.**

Every agent charter includes an explicit version of this instruction. When an agent discovers something — a new entity, a confirmed finding, a revised understanding — it should call `write_wiki_page` immediately, inside the agentic loop, not after it. This is enforced by the charter template and the tool design.

---

## 6. guild.yaml Reference

```yaml
# Required
name: My Research Team

# Coordinator configuration
coordinator:
  model: ollama/gemma4:26b     # provider/model-name
  mode: rules                  # "rules" (default) or "llm"
  routing:                     # used when mode: rules
    researcher: [research, find, search, investigate, look up]
    analyst:    [analyse, extract, compare, evaluate]
    writer:     [write, summarise, summarize, draft, report, compose]

# Agents — at least one required
agents:
  researcher:
    model: ollama/gemma4:26b
    tools: [write_wiki_page, query_wiki, read_file, web_search]  # default if omitted
    temperature: 0.4           # default: 0.7
    max_tokens: 4096           # default: 4096

  analyst:
    model: claude/claude-haiku-4-5
    # charter: path/to/charter.md  # optional: load charter from a file path

  writer:
    model: gemini/gemini-2.0-flash

# Optional settings
settings:
  max_tool_rounds: 20          # maximum tool-call rounds per agent per session
  history_window: 20           # session entries to keep in active history
  parallel: true               # run multi-agent tasks in parallel (default: true)
  merge_strategy: llm_merge    # how to merge parallel outputs:
                               #   last_writer — last agent's output wins
                               #   append      — concatenate in agent order
                               #   llm_merge   — coordinator LLM synthesises (default)
  log_level: info
```

### Minimal guild.yaml

```yaml
name: My Team
agents:
  assistant:
    model: ollama/gemma4:26b
```

Guild fills in all defaults. No coordinator block needed for a single-agent team.

---

## 7. Agent Charters

A charter is the agent's identity document. It defines who the agent is, what it does, what it doesn't do, and how it communicates. Guild reads the charter at the start of every session and injects it into the system prompt.

Charter files live in `.guild/agents/{name}.charter.md`. Edit them freely — changes take effect immediately on the next run.

### Charter template

```markdown
# Researcher

## Role
Research topics by gathering information from web sources and project documents.
Write all findings to the wiki immediately — do not buffer knowledge for later.

## Responsibilities
- Search for relevant information using web_search
- Read source documents with read_file
- Write structured findings to wiki pages using write_wiki_page
- Query existing wiki pages with query_wiki to avoid duplicating work

## Constraints
- Do not synthesise or editorialize — record facts and sources faithfully
- Do not write summaries (that is the writer's job)
- Do not write to files outside the wiki

## Voice & Style
Precise and factual. Cite sources. Prefer structured output with clear headings.

## Memory Protocol
Write knowledge to the wiki. Write process to history.

When you discover something meaningful — a new entity, a confirmed finding,
a revised understanding — call write_wiki_page immediately. Do not wait until
the end of the session. Do not put project knowledge in your history.

Your history records what you did. The wiki records what you know.

## Tools
- web_search: find information, verify claims
- write_wiki_page: record entities, findings, and concepts
- query_wiki: check what the team already knows before searching
- read_file: read source documents in the project
```

### Tips for good charters

- **Be specific about scope.** "Research and write" makes routing ambiguous. "Research only" with a separate writer is cleaner.
- **Include the Memory Protocol section verbatim.** It is injected alongside the charter but an explicit copy reinforces the behaviour.
- **Constraints matter as much as responsibilities.** Defining what the agent should *not* do prevents scope creep and routing confusion.
- **Match voice to use case.** An editor should be sceptical. A researcher should be curious. A synthesizer should look for connections. These personality differences affect output quality.

---

## 8. Providers

### Ollama (local, free)

No extras needed. Requires Ollama running locally.

```bash
ollama serve                    # starts the server (if not already running)
ollama pull gemma4:26b          # or any other model
```

In `guild.yaml`:

```yaml
model: ollama/gemma4:26b        # or ollama/llama3.2, ollama/mistral, etc.
```

Ollama's API is at `http://localhost:11434` by default. Override with `OLLAMA_HOST`:

```bash
OLLAMA_HOST=http://192.168.1.10:11434 guild run "..."
```

### Claude (Anthropic)

```bash
pip install "guild-agents[claude]"
export ANTHROPIC_API_KEY=sk-ant-...
```

```yaml
model: claude/claude-opus-4         # strongest reasoning
model: claude/claude-sonnet-4-5     # good balance
model: claude/claude-haiku-4-5      # fast and cheap
```

### Gemini (Google)

```bash
pip install "guild-agents[gemini]"
export GOOGLE_API_KEY=AIza...
```

```yaml
model: gemini/gemini-2.5-pro
model: gemini/gemini-2.0-flash
```

### OpenAI

```bash
pip install "guild-agents[openai]"
export OPENAI_API_KEY=sk-...
```

```yaml
model: openai/gpt-4o
model: openai/gpt-4o-mini
```

### Mixing providers in one team

Each agent can use a different provider. The coordinator model is specified separately.

```yaml
coordinator:
  model: ollama/gemma4:26b       # free local routing

agents:
  strategist:
    model: claude/claude-opus-4      # best reasoning for high-stakes decisions
  researcher:
    model: ollama/gemma4:26b         # free local for volume work
  writer:
    model: gemini/gemini-2.0-flash   # fast cheap generation
```

---

## 9. Routing

The coordinator decides which agent handles each task. Two modes are available.

### Rules-based routing (default)

Fast and predictable. Keyword matching — the task is compared against each agent's keyword list.

```yaml
coordinator:
  mode: rules
  routing:
    researcher: [research, find, search, investigate, look up, discover]
    analyst:    [analyse, analyze, extract, compare, evaluate, assess]
    writer:     [write, summarise, summarize, draft, report, compose, produce]
    editor:     [review, edit, improve, lint, check, quality]
```

If a task matches multiple agents, Guild dispatches all matching agents (sequentially or in parallel depending on settings). If no keywords match, the first agent in the config handles it.

**Routing keywords are case-insensitive and checked as substrings.** "Analysing" matches "analyse". Keep keywords broad enough to catch natural language variation.

### LLM-based routing

The coordinator itself is an LLM agent. It reads the team charter and decides routing dynamically. Slower and uses tokens, but handles ambiguous tasks better.

```yaml
coordinator:
  mode: llm
  model: ollama/gemma4:26b
```

### Forcing an agent

Skip routing entirely:

```bash
guild run "Review the wiki" --agent editor
```

Or in Python:

```python
result = await team.run("Review the wiki", agent="editor")
```

---

## 10. Parallel Execution

When `settings.parallel: true` (the default), Guild dispatches all matched agents simultaneously using `asyncio.gather`. Outputs are merged after all agents finish.

### Merge strategies

**`last_writer`** — the last agent to finish wins. Good for pipelines where each step replaces the previous.

**`append`** — agent outputs concatenated in order. Good for collecting independent perspectives.

**`llm_merge`** (default) — the coordinator LLM synthesises all outputs into a single coherent response. Best quality, uses extra tokens. Falls back to `last_writer` on error.

```yaml
settings:
  parallel: true
  merge_strategy: llm_merge
```

### Progress output

```bash
guild run "..." --verbose
```

Shows `[guild] Parallel dispatch (3 agents): researcher, analyst, writer` and a completion line per agent as each finishes.

### Wiki write safety

Wiki writes from parallel agents are serialised by an internal lock — two agents cannot corrupt the same page or index. The agentic loops themselves run in parallel; only the disk write is sequential.

---

## 11. Built-in Tools

All tools follow the same error contract: on failure, they return a structured dict `{"error": "type", "message": "...", "recoverable": True|False}` — they never raise exceptions. The agent sees the error and can recover within the loop.

### Default tools (all agents)

**`write_wiki_page`**
Create or fully replace a wiki page. Validates front matter, writes atomically, and updates `wiki/index.json`.

```
Arguments:
  slug      str   Page identifier, e.g. "meridian-holdings" (no path, no extension)
  type      str   entity | finding | concept | timeline | summary
  metadata  dict  title, tags, related, status, confidence (missing fields auto-filled)
  content   str   Full markdown body (excluding front matter)
```

**`query_wiki`**
Search the wiki index and return matching pages with full content.

```
Arguments (all optional, combined with AND):
  tags        list[str]   Filter by any matching tag
  type        str         Filter by page type
  related_to  str         Filter by related slug
  confidence  str         Minimum confidence level
  status      str         Page status (default: excludes archived)
  query       str         Full-text search across titles and content
```

**`read_file`**
Read any file in the project by path. Restricted to project root — no path traversal.

**`web_search`**
Search the web. Default implementation scrapes DuckDuckGo — zero cost, zero API key.

Override via environment variables:
```bash
GUILD_SEARCH_PROVIDER=searxng GUILD_SEARXNG_URL=http://localhost:8080 guild run "..."
GUILD_SEARCH_PROVIDER=brave GUILD_BRAVE_API_KEY=BSA... guild run "..."
```

### Opt-in tools

Grant these per-agent in `guild.yaml`:

```yaml
agents:
  analyst:
    tools: [write_wiki_page, query_wiki, read_file, write_file, append_file, list_files, search_files]
```

**`write_file`** — write any non-wiki file in the project (reports, raw data, etc.)
**`append_file`** — append content to a file
**`list_files`** — list files matching a glob pattern
**`search_files`** — full-text search across files in a directory

### Coordinator-only

**`update_shared_context`** — append a project-wide fact to `.guild/shared/context.md`. Only available to the coordinator in `mode: llm`.

---

## 12. Custom Tools

Register any Python function as a tool available to agents.

### Via the `@tool` decorator

```python
from guild import Guild, tool

@tool
def lookup_company(name: str, jurisdiction: str) -> str:
    """Look up a company in the corporate registry."""
    # Guild infers the JSON schema from the type hints and docstring
    return query_registry_api(name, jurisdiction)

@tool
def get_filing(company_id: str, filing_type: str) -> str:
    """Retrieve a specific company filing."""
    return fetch_filing(company_id, filing_type)

team = Guild.from_config("guild.yaml")
team.register_tool(lookup_company)
team.register_tool(get_filing)

result = await team.run("Profile Meridian Holdings and document all filings")
```

Grant the tools to specific agents in `guild.yaml`:

```yaml
agents:
  investigator:
    tools: [write_wiki_page, query_wiki, read_file, lookup_company, get_filing]
```

### Error contract for custom tools

Custom tools must follow the same error contract as built-in tools — return a dict on failure, never raise:

```python
@tool
def risky_operation(input: str) -> str | dict:
    """Do something that might fail."""
    try:
        return do_the_thing(input)
    except SomeError as exc:
        return {"error": "operation_failed", "message": str(exc), "recoverable": True}
```

If a tool raises an exception, Guild catches it, logs it, and returns a structured error to the agent. But it's better to handle failures explicitly so the agent gets a useful message.

---

## 13. CLI Reference

### `guild create`

Design a team through a multi-turn LLM conversation, then scaffold it.

```bash
guild create [--model MODEL] [--mock]
```

- `--model` — model for the wizard conversation and as the default agent model (default: `ollama/gemma4:26b`)
- `--mock` — skip the conversation, use a fixed two-agent team and auto-confirm (useful for testing and CI)

Fails if `guild.yaml` already exists in the current directory. Produces stub charters with the LLM-suggested description in each agent's Role section — edit the charters before running.

---

### `guild init`

Scaffold a new team. Runs an interactive wizard if no flags are given.

```bash
guild init [--name NAME] [--agents LIST] [--model MODEL]
```

- `--agents` — comma-separated agents. Name only: `researcher,writer`. Name with description: `"Mike:researches corporate structures,Sarah:writes summaries"`.

Safe to run multiple times — idempotent. Won't overwrite an existing `guild.yaml`. Always writes a `_example.charter.md` reference file alongside the stub charters.

---

### `guild run`

Run a one-shot task.

```bash
guild run "<task>" [--agent NAME] [--verbose] [--mock]
```

- `--agent NAME` — bypass routing, use only this agent
- `--verbose` — print tool calls and LLM events in real time
- `--mock` — use a mock provider (no real LLM call)

Exit code 0 on success, non-zero on error.

---

### `guild chat`

Interactive session. Loops until `quit` or `exit`.

```bash
guild chat [--agent NAME] [--verbose] [--mock]
```

By default, `guild chat` runs in **conductor mode**. The conductor reads your team roster (agent names and their Role descriptions) and decides for each message whether to answer directly or delegate to a specialist agent using `delegate_to_agent`. Every response is prefixed `[conductor]:` and any delegation is shown inline as `[conductor → agent]`.

- `--agent NAME` — bypass the conductor and talk directly to the named agent. Every response is prefixed `[name]:`. The agent name must exist in `guild.yaml`.
- `--verbose` — print LLM calls and tool events in real time
- `--mock` — use a mock provider (no real LLM call)

---

### `guild status`

Show team roster, agent list with models, last session summary, and total session count.

```bash
guild status [--json]
```

---

### `guild agent`

```bash
guild agent add <name> [--model MODEL] [--tools LIST]
guild agent remove <name>
guild agent show <name>
```

- `add` — creates charter from template, adds to `guild.yaml`, creates history stub
- `remove` — archives charter and history to `.guild/archive/`, removes from `guild.yaml`
- `show` — prints charter and last 500 characters of history

---

### `guild log`

Show recent session logs.

```bash
guild log [--n N] [--agent NAME]
```

- `--n` — number of sessions to show (default: 5)
- `--agent` — filter to sessions involving this agent

---

### `guild decisions`

Show entries from `.guild/shared/decisions.md`.

```bash
guild decisions [--n N]
```

---

### `guild doctor`

Validate the project structure and auto-repair common issues.

```bash
guild doctor
```

Checks: `guild.yaml` readable, `.guild/` subdirs exist, `wiki/` exists, `wiki/index.json` valid, all agent charters present. Repairs missing directories and rebuilds a corrupt or missing index.

---

### `guild export` / `guild import`

```bash
guild export [--output FILE]    # defaults to stdout
guild import <file>
```

Full round-trip snapshot of `guild.yaml`, agent files, wiki pages, and shared files. Use for backups or migrating a team to a new machine.

---

### `guild index`

```bash
guild index --rebuild
```

Rebuild `wiki/index.json` by scanning all wiki page front matter. Use this after manual edits to wiki files, or when `guild doctor` reports index drift.

---

## 14. Python Library API

### Loading a team

```python
from guild import Guild

# From a guild.yaml file
team = Guild.from_config("guild.yaml")

# Or from a specific directory
team = Guild.from_config("/path/to/project/guild.yaml")

# Programmatically — no config file needed
from pathlib import Path
team = Guild(name="My Team", project_dir=Path("my-project"))
team.add_agent(
    "researcher",
    model="ollama/gemma4:26b",
    charter="You are a researcher. Write findings to the wiki immediately.",
    tools=["write_wiki_page", "query_wiki", "read_file", "web_search"],
    temperature=0.4,
)
```

### Running a task

```python
result = await team.run("Research fusion energy advances")

result.output          # str — final agent response
result.decisions       # str — decisions appended to shared/decisions.md this run
result.agent_outputs   # dict[str, str] — per-agent output
result.usage           # TokenUsage(input_tokens, output_tokens)
result.session_id      # str — e.g. "20260504-142301"
result.agents_used     # list[str] — which agents ran
result.partial         # bool — True if max_tool_rounds was hit
```

Force a specific agent:

```python
result = await team.run("Review the wiki", agent="editor")
```

### Streaming events

```python
async for event in team.stream("Investigate Meridian Holdings"):
    if event.type == "agent_start":
        print(f"\n[{event.agent}] starting...")
    elif event.type == "tool_call":
        print(f"  → {event.tool}({event.args})")
    elif event.type == "agent_response":
        print(f"[{event.agent}]: {event.content}")
```

Event types: `agent_start`, `tool_call` (`.tool`, `.args`), `agent_response` (`.content`).

### Custom tools

```python
from guild import tool

@tool
def fetch_document(url: str, timeout: int = 30) -> str:
    """Fetch a document from a URL."""
    import urllib.request
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read().decode()

team.register_tool(fetch_document)
```

Type hints become the JSON schema sent to the LLM. The docstring becomes the tool description. Optional parameters with defaults are marked as non-required.

---

## 15. Troubleshooting

### `guild doctor` is the first step

Run `guild doctor` whenever something seems wrong. It checks the full setup and auto-repairs common issues.

### The agent isn't using the wiki

Check the charter. Make sure it includes explicit `write_wiki_page` usage and the Memory Protocol instruction. The agent needs to be told to write knowledge to the wiki — it won't do it without instruction.

### Routing sends tasks to the wrong agent

Check your routing keywords. Words are matched case-insensitively as substrings. Common issue: overlapping keywords across agents. For example, if both `researcher` and `analyst` have "analyse" as a keyword, both will be dispatched. Make keyword lists specific and non-overlapping.

### The wiki index is out of sync

```bash
guild index --rebuild
```

Rebuilds `wiki/index.json` by scanning all page front matter. Safe to run at any time.

### `web_search` is failing

DDG scraping can be rate-limited or blocked. Set a self-hosted alternative:

```bash
# Self-hosted SearXNG
GUILD_SEARCH_PROVIDER=searxng GUILD_SEARXNG_URL=http://localhost:8080 guild run "..."

# Brave Search API
GUILD_SEARCH_PROVIDER=brave GUILD_BRAVE_API_KEY=... guild run "..."
```

### Context is getting too large

Guild loads only *relevant* wiki pages per session (filtered by index), not the full wiki. If context is still too large:

- Reduce `history_window` in `guild.yaml` (default: 20 sessions)
- Archive old wiki pages: use `write_wiki_page` with `status: archived` to exclude them from default loads
- Check that agents aren't writing large raw content to the wiki — wiki pages should be structured summaries, not full document dumps

### Parallel agents writing to the same wiki page

Guild serialises wiki writes with a lock — last writer wins. If two parallel agents might update the same page with different information, consider running them sequentially (`settings.parallel: false`) or using the `llm_merge` strategy to let the coordinator reconcile outputs before wiki writes.

### `guild create` called the LLM but the output wasn't valid JSON

Guild's `_extract_json_config` handles plain JSON, markdown-fenced JSON, and JSON embedded in prose. If parsing still fails:

- Try a different model (some smaller models struggle with structured output)
- Use `--mock` to generate a baseline config, then edit it manually
- Check the session log for the raw LLM response: `.guild/log/session-*.md`

### An agent hit `max_tool_rounds`

The agent returned a partial result. Check `result.partial == True` in the library, or look for `[guild] Warning: partial result` in CLI output. Increase `max_tool_rounds` in `guild.yaml` if the agent genuinely needs more rounds, or review the charter to ensure the agent isn't getting caught in a loop.

---

## Further Reading

- [DESIGN.md](./DESIGN.md) — full technical design, component specs, decisions log
- [USE_CASES.md](./USE_CASES.md) — detailed analysis of target use cases
- [CONTRIBUTING.md](./CONTRIBUTING.md) — how to contribute, test requirements, PR process
- [examples/wiki-team/](./examples/wiki-team/) — ready-to-run LLM wiki team
- [examples/library_usage.py](./examples/library_usage.py) — Python API examples
