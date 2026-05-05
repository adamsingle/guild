# guild

**Provider-agnostic multi-agent orchestration. Any LLM. Any use case. Zero lock-in.**

[![Status](https://img.shields.io/badge/status-pre--alpha-orange)]()
[![License](https://img.shields.io/badge/license-MIT-blue)]()
[![Python](https://img.shields.io/badge/python-3.9+-green)]()

> ⚠️ **Pre-Alpha** — Guild is under active development. The architecture is stable but APIs may change before v1.0. See [DESIGN.md](./DESIGN.md) for the full roadmap and current milestone status.

---

## What is Guild?

Guild is a lightweight multi-agent orchestration framework that lets you assemble a team of AI specialists — each with a defined role, persistent memory, and their own choice of model — and set them to work on any long-running task.

It is deliberately **not** tied to any LLM provider, IDE, or cloud service. You can run an entire team locally for free using [Ollama](https://ollama.com), use cheap API models for coordination, expensive ones for heavy reasoning, or mix all of the above in a single team.

```
You: "Research this topic, synthesise the findings, and write a report"

  🔍 Researcher  — searching and reading sources...    ⎤
  🧠 Analyst     — extracting key concepts...           ⎥ running in parallel
  ✍️  Writer      — drafting from research...           ⎥
  🔎 Editor      — preparing quality criteria...        ⎦

  → Coordinator merges, chains follow-up work, logs every decision
```

Knowledge compounds. Every session, each agent writes what it learned back to a structured wiki. Next session, the relevant pages load automatically into context. The team gets smarter the more you use it.

---

## Why Guild?

Most multi-agent frameworks are locked to a single provider, require cloud API keys to do anything useful, or treat agent state as ephemeral — gone the moment the session ends.

Guild is built around three principles those tools compromise on:

**1. Provider agnostic, genuinely.**
Every agent can use a different model from a different provider. Route cheap tasks to a fast API model. Run heavy reasoning locally on Ollama. Changing a model is one line in YAML.

**2. Zero-cost path.**
A fully functional team — parallel execution, persistent memory, shared decisions — runs completely free using local Ollama models. No API key required.

**3. Persistent by default.**
Agents live as markdown files in your project. They accumulate a structured wiki of knowledge across sessions. Commit `.guild/` and `wiki/` to git — anyone who clones the repo gets the team and everything it has learned.

---

## Quick Start

### Prerequisites

- Python 3.9+
- [Ollama](https://ollama.com) running locally (for the zero-cost path)

```bash
ollama pull gemma4:26b
```

### Install

```bash
pip install guild-agents
```

Or from source:

```bash
git clone https://github.com/yourusername/guild
cd guild
pip install -e .
```

With provider extras:

```bash
pip install "guild-agents[claude]"     # + Anthropic SDK
pip install "guild-agents[gemini]"     # + Google SDK
pip install "guild-agents[openai]"     # + OpenAI SDK
pip install "guild-agents[all]"        # all providers
```

### Create your first team

**Option A — LLM-guided conversation (recommended):**

```bash
mkdir my-project && cd my-project
guild create
```

Guild asks what your project is about, proposes a team of 2–4 agents, lets you refine it conversationally, then writes stub charter files and `guild.yaml` ready to customise.

**Option B — Interactive wizard:**

```bash
guild init
```

Asks for team name then loops per agent: name, one-line description, repeat. Produces stub charters with the description in each Role section.

**Option C — Flags only:**

```bash
guild init --name "Research Team" --agents "Mike:researches topics,Sarah:writes summaries"
```

### Run a task

```bash
guild run "Research the latest developments in fusion energy and write a summary"
```

Or drop into an interactive session:

```bash
guild chat
```

---

## How It Works

### The wiki memory model

Guild uses a two-layer memory design:

- **`wiki/`** — the knowledge base. Structured markdown pages that agents write during sessions using `write_wiki_page`. Pages persist forever, indexed by `wiki/index.json`. This is what compounds over months.
- **`.guild/agents/{name}.history.md`** — process notes. A rolling window of the last 20 sessions per agent: what tasks were run, what was done. Never a knowledge store.

At the start of each session, the relevant wiki pages load into context automatically. The agent knows what the team has already learned.

### File structure

```
guild.yaml                         # Team configuration
wiki/                              # The knowledge base (commit this)
├── index.json                     # Auto-maintained page index
├── entities/                      # Named entities (people, orgs, places)
├── findings/                      # Confirmed discoveries and conclusions
├── concepts/                      # Definitions and frameworks
├── timelines/                     # Chronological reconstructions
└── summaries/                     # Synthesised overviews
.guild/                            # Operational state (commit this)
├── team.md                        # Human-readable roster
├── shared/
│   ├── decisions.md               # Append-only coordinator decisions log
│   └── context.md                 # Project facts all agents can read
├── agents/
│   ├── {name}.charter.md          # Agent identity (you edit this)
│   ├── {name}.history.md          # Rolling session process notes
│   └── {name}.history.archive.md  # Older sessions, preserved not deleted
└── log/
    └── session-{timestamp}.md     # Full trace of every session
```

---

## Team Configuration

Teams are defined in `guild.yaml` — plain YAML, no code required.

```yaml
name: Research Team

coordinator:
  model: ollama/gemma4:26b
  mode: rules          # "rules" (keyword routing) or "llm" (LLM decides)
  routing:
    researcher: [research, find, search, investigate]
    writer:     [write, summarise, draft, report]

agents:
  researcher:
    model: ollama/gemma4:26b
  writer:
    model: claude/claude-haiku-4-5   # different model per agent

settings:
  max_tool_rounds: 20
  history_window: 20
  parallel: true
  merge_strategy: llm_merge   # last_writer | append | llm_merge
```

### Provider strings

```
ollama/<model>        # local Ollama — zero cost, zero API key
claude/<model>        # Anthropic API (requires pip install guild-agents[claude])
gemini/<model>        # Google API   (requires pip install guild-agents[gemini])
openai/<model>        # OpenAI API   (requires pip install guild-agents[openai])
```

---

## Supported Providers

| Provider | Install | Notes |
|---|---|---|
| **Ollama** | No extras | Recommended for local/free use. `ollama pull gemma4:26b` |
| **Claude (Anthropic)** | `[claude]` | Excellent for reasoning-heavy agents |
| **Gemini (Google)** | `[gemini]` | Good balance of speed and cost |
| **OpenAI** | `[openai]` | GPT-4o and variants |
| **Groq** | 🔜 Planned | Fast inference |
| **Custom endpoint** | 🔜 Planned | LM Studio, vLLM, any OpenAI-compatible |

---

## CLI Reference

```
guild create               Design a team via LLM conversation, then scaffold it
guild init                 Interactive setup wizard (or --name/--agents flags)
guild run "<task>"             Run a one-shot task
guild chat [--agent NAME]      Interactive session (conductor mode by default)
guild status                   Show team roster and last session summary
guild agent add <name>         Add a new agent
guild agent remove <name>      Remove an agent (archives files)
guild agent show <name>        Show agent charter and history summary
guild log [--n N]              Show recent session logs
guild decisions [--n N]        Show recent entries from shared/decisions.md
guild doctor                   Validate setup and repair index drift
guild export [--output FILE]   Export full team state as a JSON snapshot
guild import <file>            Restore team state from a snapshot
guild index --rebuild          Reconstruct wiki/index.json from front matter scan
```

Run `guild <command> --help` for full flag documentation.

---

## Built-in Tools

Agents receive `write_wiki_page`, `query_wiki`, `read_file`, and `web_search` by default. Additional tools can be granted per-agent in `guild.yaml`.

| Tool | Description |
|---|---|
| `write_wiki_page` | Create or replace a wiki page (validates front matter, updates index) |
| `query_wiki` | Search the wiki by tags, type, related pages, or full text |
| `read_file` | Read a project file |
| `write_file` | Write a non-wiki file |
| `append_file` | Append to a file |
| `list_files` | List files matching a glob pattern |
| `search_files` | Full-text search across files |
| `web_search` | Search the web (DDG by default; configurable via env vars) |

Custom tools can be registered as Python functions — see [USER_GUIDE.md](./USER_GUIDE.md#custom-tools).

---

## Programmatic Use

```python
from guild import Guild

# Load from guild.yaml
team = Guild.from_config("guild.yaml")
result = await team.run("Research fusion energy and write a summary")
print(result.output)
print(result.decisions)

# Stream events in real time
async for event in team.stream("Investigate Meridian Holdings"):
    if event.type == "tool_call":
        print(f"  → {event.tool}({event.args})")
    elif event.type == "agent_response":
        print(event.content)
```

See [USER_GUIDE.md](./USER_GUIDE.md#python-library-api) for the full API.

---

## Example: LLM Wiki Team

The `examples/wiki-team/` directory is a ready-to-run three-agent knowledge base team.

```bash
cp -r examples/wiki-team/ ~/my-wiki && cd ~/my-wiki
guild init --name "LLM Wiki" --agents researcher,synthesizer,editor
mkdir raw && cp ~/papers/*.pdf raw/

guild run "ingest raw/attention-is-all-you-need.pdf"
guild run "synthesise the key architectural ideas across all ingested papers"
guild run "review and lint the wiki"
```

After ten ingests the wiki is a dense, cross-referenced knowledge base. Open `wiki/` as an Obsidian vault for a graph view.

---

## Use Cases

Guild's strongest use cases share four properties simultaneously: long time horizon, real cost constraint, privacy sensitivity, and genuine benefit from specialist roles.

- **Investigative journalism** — months-long investigations, source confidentiality requires local execution
- **Legal aid** — attorney-client privilege, perpetually underfunded orgs, cases run for months
- **Personal health advocacy** — years of medical history, data cannot leave the machine
- **OSINT / human rights** — operational security, no AI budget, months of evidence gathering
- **Systematic literature review** — hundreds of papers, PhD students, no AI budget
- **NGO policy research** — multi-year campaigns, political sensitivity, zero budget

See [USE_CASES.md](./USE_CASES.md) for detailed team compositions and rationale.

---

## Roadmap

| Milestone | Status |
|---|---|
| 1 — Core runtime (providers, agent loop, tools, wiki) | ✅ |
| 2 — Team coordination (routing, sequential multi-agent, shared memory) | ✅ |
| 3 — Parallel execution (async dispatch, staging, merge strategies) | ✅ |
| 4 — CLI & developer experience | ✅ |
| 5 — Reference use case (LLM Wiki team) | ✅ |
| 6 — Python library interface (`Guild` class, `run`, `stream`, `register_tool`) | ✅ |
| 7 — LLM-assisted team creation (`guild create`) | ✅ |
| 8 — Improved team creation (per-agent descriptions, multi-turn wizard) | ✅ |
| 9 — Guild conductor (`guild chat` with built-in conductor and `--agent` flag) | ✅ |

See [DESIGN.md](./DESIGN.md) for the detailed technical design and decisions log.

---

## Contributing

See [CONTRIBUTING.md](./CONTRIBUTING.md). Most useful areas: additional provider integrations (Groq, custom endpoints), `python_exec` / `shell` tool implementations, and example team configurations for new use cases.

---

## License

MIT.

---

## Acknowledgements

Inspired by [Squad](https://github.com/bradygaster/squad) (Brady Gaster) for the file-based persistent agent pattern, and the [LLM Wiki concept](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) (Andrej Karpathy) for demonstrating how compounding knowledge artifacts change what agents can do.
