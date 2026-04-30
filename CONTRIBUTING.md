# Contributing to Guild

Guild is early-stage and welcomes contributions. This document covers how to get set up, how the codebase is structured, and what the contribution process looks like.

---

## Before You Start

Read these two documents first. They contain the design decisions and constraints that drive every implementation choice:

- **[DESIGN.md](./DESIGN.md)** — full technical design, component specs, data schemas, milestone plan
- **[CLAUDE.md](./CLAUDE.md)** — condensed brief covering non-negotiable constraints and key patterns

If a proposed change conflicts with a decision in the Decisions Log (DESIGN.md Section 7), raise it as a discussion before building. Decisions can be revisited — but the log needs to be updated if they are.

---

## Setup

### Prerequisites

- Python 3.9+
- [Hatch](https://hatch.pypa.io/) for environment management: `pip install hatch`
- [Ollama](https://ollama.com) for local provider testing (recommended): `ollama pull qwen2.5:14b`

### Install for development

```bash
git clone https://github.com/yourusername/guild
cd guild
pip install -e ".[dev]"
```

This installs Guild in editable mode with all development dependencies (`pytest`, `pytest-asyncio`, `pytest-mock`).

To install with specific provider SDKs:

```bash
pip install -e ".[dev,claude]"        # + Anthropic SDK
pip install -e ".[dev,claude,gemini]" # + Anthropic + Google SDKs
pip install -e ".[dev,all]"           # + all provider SDKs
```

### Run the tests

```bash
pytest                          # unit tests only (no API calls, no live providers)
pytest -v                       # verbose output
pytest tests/test_providers.py  # single module
```

Integration tests require real API keys and a running Ollama instance:

```bash
GUILD_RUN_INTEGRATION=1 pytest tests/integration/
```

---

## Project Structure

```
guild/
├── guild/              # the library
│   ├── __init__.py     # Guild class, public API
│   ├── providers.py    # LLM provider abstraction
│   ├── agent.py        # Agent runtime + agentic loop
│   ├── coordinator.py  # Task routing + parallel dispatch
│   ├── tools.py        # Built-in tools + registration
│   ├── persistence.py  # File I/O, wiki index, context assembly
│   └── cli.py          # Click-based CLI
├── tests/
│   ├── conftest.py     # Shared fixtures
│   ├── fixtures/       # Recorded provider responses (no live calls in CI)
│   ├── test_*.py       # Unit tests, mirroring guild/ structure
│   └── integration/    # Live tests, skipped in CI
├── examples/           # Reference guild.yaml configurations
├── DESIGN.md           # Full technical design (living document)
├── CLAUDE.md           # AI development brief
├── USE_CASES.md        # Use case analysis
└── pyproject.toml
```

---

## Development Principles

These apply to all contributions, not just the core team.

**Test-driven.** Write the test before the implementation. A PR without tests for new behaviour will not be merged. See [Testing](#testing) below for what's expected.

**No new mandatory dependencies.** `pip install guild-agents` must remain zero-dependency. If you need a library, it either goes behind an optional extra (`[claude]`, `[search]`, etc.) or uses the stdlib. Raise a discussion if you think an exception is warranted.

**Errors are structured results, not exceptions.** All tool functions return a dict on failure. They do not raise. This is a hard contract — the agent loop depends on it.

**Wiki is knowledge. History is process.** If a change blurs this line, it needs design review before implementation.

**Module boundaries matter.** `agent.py` calls `providers.py` and `persistence.py`. It does not read files or make HTTP calls directly. See the module responsibility table in CLAUDE.md.

---

## Testing

### Unit tests

Every module in `guild/` has a corresponding `tests/test_{module}.py`. Tests use `tmp_path` (pytest built-in) for file I/O — never hardcoded paths, never shared state between tests.

Provider tests use recorded fixtures in `tests/fixtures/`. No live API calls in CI. To record a new fixture:

```python
# Record a real response and save to tests/fixtures/providers/ollama/
# Then reference the saved fixture in the test via pytest-mock
```

### What tests are required for a PR

| Change type | Required tests |
|---|---|
| New tool | Happy path, error contract (returns dict not exception), security boundary (path traversal blocked, etc.) |
| Provider | Normalised response, tool call round-trip, rate limit handling, auth error handling — all via recorded fixtures |
| Persistence | Atomic write, index sync, context assembly filtering, history window/archive |
| Agent loop | Tool call round-trip, max rounds hit, partial session write on error |
| CLI command | Subprocess-based test, correct output format |

### Integration tests

Integration tests live in `tests/integration/` and are marked `@pytest.mark.integration`. They are skipped in CI unless `GUILD_RUN_INTEGRATION=1` is set. They require real providers to be configured.

```python
@pytest.mark.integration
async def test_single_agent_ollama_end_to_end():
    ...
```

---

## Contribution Areas

The most useful contributions right now, in priority order:

**Provider integrations**
Each provider needs its own implementation in `providers.py` with recorded test fixtures. Groq and Mistral are planned but not built. A custom OpenAI-compatible endpoint provider (for LM Studio, vLLM, etc.) would be high value.

**Built-in tools**
`python_exec` and `shell` are specified but not yet implemented. New domain-specific tools (e.g. `fetch_url`, `run_sql`) are welcome as opt-in additions.

**Example configurations**
`examples/` will contain reference `guild.yaml` + charter configurations for different use cases. Each example in USE_CASES.md is a candidate. Good examples are more valuable than they sound — they're how most users will learn the patterns.

**Bug reports**
If something doesn't behave as DESIGN.md says it should, that's a bug. Open an issue with the specific section of the design doc that's violated.

---

## Pull Request Process

1. **Open an issue first** for anything beyond a small bug fix. Describe what you're building and why, and link to the relevant section of DESIGN.md. This prevents wasted work on something that conflicts with the design.

2. **Branch from `main`**, named descriptively: `feat/groq-provider`, `fix/index-atomicity`, `docs/legal-aid-example`.

3. **Write tests first.** The PR should include the test alongside the implementation, not after.

4. **Update DESIGN.md** if your change affects a component spec, adds a decision, or resolves an open question. The design doc is the ground truth — it falls behind only if we let it.

5. **Update the milestone table** in DESIGN.md Section 6 for any task you complete. Flip `🔜` to `✅`.

6. **Keep PRs focused.** One feature or fix per PR. If you find yourself touching three unrelated modules, split it up.

---

## Reporting Issues

Use GitHub Issues. Include:

- What you expected to happen (with reference to DESIGN.md if applicable)
- What actually happened
- Minimal reproduction case
- Guild version, Python version, provider being used

---

## Licence

MIT. By contributing, you agree your contributions will be licensed under the same terms.
