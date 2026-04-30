# guild

**Provider-agnostic multi-agent orchestration. Any LLM. Any use case. Zero lock-in.**

[![Status](https://img.shields.io/badge/status-pre--alpha-orange)]()
[![License](https://img.shields.io/badge/license-MIT-blue)]()
[![Python](https://img.shields.io/badge/python-3.8+-green)]()

> ⚠️ **Pre-Alpha** — Guild is under active development. The architecture is stable but APIs will change before v1.0. See [DESIGN.md](./DESIGN.md) for the full roadmap and current build status.

---

## What is Guild?

Guild is a lightweight multi-agent orchestration framework that lets you assemble a team of AI specialists — each with a defined role, persistent memory, and their own choice of model — and set them to work on any task.

It is deliberately **not** tied to any LLM provider, IDE, or cloud service. You can run an entire team locally for free using [Ollama](https://ollama.com), use cheap API models for coordination, expensive ones for heavy reasoning, or mix all of the above in a single team.

```
You: "Research this topic, synthesise the findings, and write a report"

  🔍 Researcher  — searching and reading sources...    ⎤
  🧠 Analyst     — extracting key concepts...           ⎥ running in parallel
  ✍️  Writer      — drafting structure from spec...     ⎥
  🔎 Editor      — preparing quality criteria...        ⎦

  → Coordinator merges, chains follow-up work, logs every decision
```

Knowledge compounds. Every session, each agent writes what it learned back to its `history.md`. Next session, it picks up where it left off. The team gets smarter the more you use it.

---

## Why Guild?

Most multi-agent frameworks are either locked to a single provider, require an internet connection and API keys to do anything useful, or treat agent state as ephemeral — gone the moment the session ends.

Guild is built around three principles that existing tools compromise on:

**1. Provider agnostic, genuinely.**
Every agent in a team can use a different model from a different provider. Route cheap coordination tasks to a fast API model. Run heavy reasoning locally on Ollama. Pay for quality only where it matters. Changing a model is one line in a YAML file.

**2. Zero-cost path.**
A fully functional team — parallel execution, persistent memory, shared decisions — runs completely free using local Ollama models. No API key required to get started.

**3. Persistent by default.**
Agents live as markdown files in your project. They accumulate knowledge across sessions. You commit them to git. Anyone who clones your repo gets the team — with all their history. This is not a chatbot with roles; it's a persistent crew of specialists.

---

## Quick Start

### Prerequisites

- Python 3.8+
- [Ollama](https://ollama.com) running locally (for the zero-cost path)

```bash
# Pull a recommended model
ollama pull qwen2.5:14b
```

### Install

```bash
pip install guild-agents
```

Or run from source:

```bash
git clone https://github.com/yourusername/guild
cd guild
pip install -e .
```

### Create your first team

```bash
mkdir my-project && cd my-project
guild init
```

Guild will ask you a few questions and scaffold a team. Or skip the wizard:

```bash
guild init --name "Research Team" --agents researcher,analyst,editor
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

## Team Configuration

Teams are defined in `guild.yaml` — plain YAML, no code required.

```yaml
name: Research Team
coordinator: ollama/qwen2.5:14b   # routes tasks between agents

agents:
  researcher:
    model: ollama/qwen2.5:14b
    tools: [web_search, read_file, write_file]
    charter: agents/researcher.md   # defines role, personality, constraints

  analyst:
    model: ollama/qwen2.5:14b
    tools: [read_file, write_file, python_exec]
    charter: agents/analyst.md

  editor:
    model: gemini/gemini-2.0-flash  # cheap API model for polish
    tools: [read_file, write_file]
    charter: agents/editor.md
```

Each agent gets a `charter.md` — its identity, role, and operating constraints — and a `history.md` that accumulates what it has learned about your project over time.

### Mixing providers

```yaml
agents:
  strategist:
    model: claude/claude-opus-4          # best reasoning for high-stakes decisions
  researcher:
    model: ollama/qwen2.5:14b            # free local model for volume work
  coordinator:
    model: gemini/gemini-2.0-flash       # fast + cheap for routing
  coder:
    model: openai/gpt-4o                 # if you prefer OpenAI for code
```

---

## What Gets Created

```
.guild/
├── team.md              # Active roster and routing rules
├── shared/
│   ├── decisions.md     # Append-only log of every decision made
│   └── context.md       # Project-level facts all agents can read
├── agents/
│   ├── researcher.md        # Charter: role, tools, voice, constraints
│   ├── researcher.history.md # Accumulated knowledge — grows each session
│   ├── analyst.md
│   └── analyst.history.md
└── log/
    └── session-{date}.md    # Full trace of every session

guild.yaml               # Team configuration
```

**Commit `.guild/` to your repo.** Your team, their history, and every decision they've made travels with the project.

---

## Supported Providers

| Provider | Status | Notes |
|---|---|---|
| **Ollama** | ✅ Supported | Recommended for local/free use |
| **Claude (Anthropic)** | ✅ Supported | Excellent for reasoning-heavy agents |
| **Gemini (Google)** | ✅ Supported | Good balance of speed and cost |
| **OpenAI** | ✅ Supported | GPT-4o and variants |
| **Groq** | 🔜 Planned | Fast inference for high-throughput teams |
| **Mistral** | 🔜 Planned | European/privacy-focused option |
| **Custom / local** | 🔜 Planned | Bring your own OpenAI-compatible endpoint |

---

## Built-in Tools

Agents can be granted access to tools in their `guild.yaml` entry.

| Tool | Description | Status |
|---|---|---|
| `read_file` | Read a file from the project | ✅ |
| `write_file` | Write or update a file | ✅ |
| `list_files` | List files matching a pattern | ✅ |
| `search_files` | Full-text search across files | ✅ |
| `web_search` | Search the web | ✅ |
| `python_exec` | Execute Python in a sandbox | 🔜 Planned |
| `shell` | Run shell commands (opt-in) | 🔜 Planned |
| `http_request` | Make HTTP requests | 🔜 Planned |

Custom tools can be added as Python functions — see [DESIGN.md](./DESIGN.md#custom-tools).

---

## Use Cases

Guild is domain-agnostic. The strongest use cases are ones where **all four of Guild's properties matter simultaneously** — the work needs privacy, runs for a long time, has a real cost constraint, and benefits from genuinely different specialist roles.

**[Investigative Journalism](./USE_CASES.md#1-investigative-journalism)**
Source Hunter + Document Analyst + Pattern Finder + Devil's Advocate + Legal Reviewer + Story Architect. Investigations run for months. Evidence compounds. Source confidentiality means cloud APIs are not an option. Local Ollama is the only viable path.

**[Legal Aid](./USE_CASES.md#2-legal-aid)**
Intake + Legal Researcher + Document Analyst + Strategy Advisor + Drafter. Attorney-client privilege means client data cannot go to the cloud. Cases run for months. Organisations are perpetually underfunded. This is exactly what the zero-cost local path is for.

**[Personal Health Advocacy](./USE_CASES.md#3-personal-health-advocacy)**
Medical Historian + Literature Researcher + Lab Analyst + Appointment Preparer. A health advocate that has read every lab result and clinic note over ten years is a different category of tool. Medical data cannot leave the machine.

**[OSINT & Human Rights Investigation](./USE_CASES.md#4-investigative-osint-for-human-rights--accountability)**
Collector + Entity Resolver + Verifier + Pattern Analyst + Documentation Writer. Operational security requires local execution. Investigations build for months. Human rights organisations have no AI budget.

**[Systematic Literature Review](./USE_CASES.md#5-systematic-academic-literature-review)**
Ingester + Methodology Critic + Synthesiser + Gap Analyst. The wiki pattern in its purest form — each paper adds to a compounding knowledge base. Runs for months. PhD students have no AI budget.

**[NGO Policy Research](./USE_CASES.md#6-small-ngo--advocacy-organisation-policy-research)**
Legislative Monitor + Evidence Builder + Impact Analyst + Communications Specialist + Grant Writer. Political sensitivity, multi-year campaigns, zero budget. Guild's zero-cost local path is the only viable option.

**[LLM Wiki](./examples/wiki-team/)** (reference implementation)
The use case that sparked Guild's development. A three-agent team — Researcher, Synthesizer, Editor — that builds a persistent, structured knowledge base from source documents. Ships as a ready-to-run example in `examples/wiki-team/`. See below for setup.

> See [USE_CASES.md](./USE_CASES.md) for the full analysis of each use case — including why multi-agent beats single-agent, the exact team composition, and what the compounding artifact looks like over time.

---

## Example: LLM Wiki Team

The `examples/wiki-team/` directory contains a ready-to-run three-agent knowledge base team, ported from the standalone [LLM-wiki agent](https://github.com/karpathy/442a6bf555914893e9891c11519de94f).

**The team:**

| Agent | Role |
|---|---|
| **Researcher** | Ingests source documents — reads files, extracts entities and concepts, writes wiki pages |
| **Synthesizer** | Cross-links ideas — queries the wiki, finds patterns across pages, writes summaries and findings |
| **Editor** | Quality control — spots gaps, contradictions, and orphan pages; promotes and archives content |

**Setup:**

```bash
# Copy the example to a new project directory
cp -r examples/wiki-team/ ~/my-wiki && cd ~/my-wiki

# Initialise the team (creates .guild/ and wiki/ directories)
guild init --name "LLM Wiki" --agents researcher,synthesizer,editor

# Drop source documents into raw/
mkdir raw
cp ~/papers/attention-is-all-you-need.pdf raw/
```

**Usage:**

```bash
# Researcher ingests a source — extracts entities and concepts into the wiki
guild run "ingest raw/attention-is-all-you-need.pdf"

# Synthesizer builds a cross-cutting summary from what the wiki now knows
guild run "synthesise the key architectural ideas in transformer models"

# Editor checks quality, finds gaps, promotes verified claims
guild run "review and lint the wiki"
```

**How knowledge compounds:**

Each ingest adds structured pages to `wiki/`. The synthesizer connects them into summaries. The editor keeps quality high. After ten ingests, the wiki is a dense, cross-referenced knowledge base — not a pile of isolated summaries.

```
wiki/
├── index.json              # Auto-maintained page index
├── entities/
│   ├── transformer.md
│   └── attention-mechanism.md
├── concepts/
│   ├── self-attention.md
│   └── positional-encoding.md
├── summaries/
│   └── transformer-architecture-overview.md
└── findings/
    └── attention-beats-recurrence.md
```

Pages cross-reference each other via `related:` slugs. Open `wiki/` as an Obsidian vault to get a full graph view.

**Zero-cost path:** All three agents default to `ollama/qwen2.5:14b`. No API key needed.

**Mixed path:** Point the synthesizer at Claude for better cross-document reasoning — change one line in `guild.yaml`:

```yaml
synthesizer:
  model: claude/claude-haiku-4-5   # stronger reasoning for synthesis
```

---

## CLI Reference

```
guild init [--name NAME] [--agents LIST]    Scaffold a new team
guild chat                                  Interactive session with your team  
guild run "<task>"                          Run a one-shot task
guild status                               Show team and session summary
guild agent add <name>                     Add a new agent to the team
guild agent remove <name>                  Remove an agent
guild agent show <name>                    Show agent charter and history
guild log                                  Show recent session logs
guild decisions                            Show shared decisions log
guild doctor                               Check your setup
```

---

## Programmatic Use

Guild can be used as a Python library, not just a CLI:

```python
from guild import Guild

team = Guild.from_config("guild.yaml")

result = await team.run(
    "Analyse this dataset and produce a summary report",
    context={"files": ["data/sales-q1.csv"]}
)

print(result.output)
print(result.decisions)   # what the team decided along the way
```

---

## Comparison

| | Guild | Squad | CrewAI | AutoGen | LangGraph |
|---|---|---|---|---|---|
| Provider agnostic | ✅ | ❌ Copilot only | Partial | Partial | ✅ |
| Local / free path | ✅ | ❌ | Partial | Partial | ✅ |
| Persistent memory | ✅ | ✅ | ❌ | ❌ | ❌ |
| Mixed-model teams | ✅ | ❌ | Partial | ❌ | ✅ |
| Domain agnostic | ✅ | ❌ Code only | Partial | Partial | ✅ |
| File-first / git-native | ✅ | ✅ | ❌ | ❌ | ❌ |
| Zero-code config | ✅ | ❌ | ❌ | ❌ | ❌ |

---

## Roadmap

See [DESIGN.md](./DESIGN.md) for the detailed technical roadmap and current milestone status.

**Near term**
- [x] Milestone 1: Core runtime — provider abstraction, single agent loop, tool system
- [x] Milestone 2: Team coordination — routing, sequential multi-agent, shared memory
- [x] Milestone 3: Parallel execution — async dispatch, staging, merge
- [x] Milestone 4: CLI & first-run experience
- [x] Milestone 5: Reference use case — LLM Wiki team (`examples/wiki-team/`)

**Later**
- [ ] Plugin/marketplace for community agent templates
- [ ] Web UI for monitoring parallel agents
- [ ] More providers (Groq, Mistral, custom endpoints)
- [ ] Agent-to-agent communication (not just coordinator-mediated)

---

## Contributing

Guild is early-stage and very open to contributions. See [CONTRIBUTING.md](./CONTRIBUTING.md) for how to get involved. The biggest areas of need are provider integrations, built-in tools, and example use-case configurations.

---

## License

MIT — do whatever you want with it.

---

## Acknowledgements

Inspired by [Squad](https://github.com/bradygaster/squad) (Brady Gaster) for the file-based persistent agent pattern, and the [LLM Wiki concept](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) (Andrej Karpathy) for demonstrating how compounding knowledge artifacts change what agents can do.
