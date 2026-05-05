# Implementation Plan — Milestone 9: Guild Conductor

## Background

Currently `guild chat` routes each message directly to the first agent in `guild.yaml`
(or a keyword-matched agent). The user has no persistent conversational partner who
understands the team, and no way to naturally delegate work to a named agent.

Three problems identified:

1. **Agents are context-blind about the team.** The system prompt contains an agent's
   charter content but nothing about the project structure — no team roster, no mention
   that other agents exist, no hint that charters live at `.guild/agents/{name}.charter.md`.
   `.guild/team.md` is written by `guild init`/`guild create` but never loaded into context.

2. **No `--agent` flag for `guild chat`.** The user cannot address a specific agent.

3. **No conductor.** The user has no intelligent front-door agent who can understand a
   request like "have Arthur research building sector laws" and orchestrate Arthur's execution.

---

## Design Decision

`guild chat` will use a **built-in conductor** — not a user-configured agent, but a
hardcoded system prompt that knows the team and can delegate to named agents.

- The user always talks to the conductor.
- The conductor reads the team roster (from `team.md`) and can dispatch tasks to agents
  by name using a `delegate_to_agent` tool.
- The conductor synthesises agent output and responds conversationally.
- `guild chat --agent <name>` bypasses the conductor and talks directly to one agent.
- `guild run` is unchanged.

The conductor is **not** defined in `guild.yaml` — it is a built-in behaviour of
`guild chat`. Users do not need to configure it.

**On parallelism:** agents dispatched by the conductor run **sequentially** in this
milestone. The conductor calls one agent, waits for output, then decides whether to call
another. Parallel fan-out is deferred to a later milestone.

**Cost:** two LLM calls minimum per user turn (conductor + delegated agent). For simple
questions the conductor may answer directly without delegating (one call).

---

## Stages

---

### Stage 1 — Team context in every agent's system prompt
**Goal:** Every agent always knows the team roster and where project files live.

**What changes:**
- `AgentContext` dataclass gains a `team_context: str` field.
- `load_agent_context` reads `.guild/team.md` and builds a short project-structure blurb:
  ```
  ## Team: {team_name}
  You are {agent_name}. Other agents: {others}.
  Charter files: .guild/agents/{name}.charter.md
  Wiki: wiki/  (use query_wiki or read_file)
  Shared context: .guild/shared/context.md
  ```
- `_build_system_prompt` in `agent.py` prepends `team_context` before the charter.

**Success criteria:**
- An agent asked "where are the charter files?" uses `read_file` or `list_files`
  on `.guild/agents/` without being told the path.
- An agent asked "who else is on the team?" names them correctly.

**Tests:**
- `load_agent_context` returns non-empty `team_context` when `team.md` exists.
- `_build_system_prompt` includes team name and agent names.
- `team_context` is empty-safe (no crash if `team.md` missing).

**Status:** Not Started

---

### Stage 2 — `guild chat --agent` flag and response attribution
**Goal:** Users can address a specific agent directly; every response names the agent.

**What changes:**
- `build_parser()`: add `--agent NAME` to the `chat` subparser.
- `cmd_chat()`: pass `args.agent` as `agent_override` to `run_team`.
- `cmd_chat()`: print `[{agent_name}]` before each response using `result.agents_used[0]`.

**Success criteria:**
- `guild chat --agent arthur` routes every message to arthur only.
- Without `--agent`, the response is prefixed `[researcher]:` (or whichever agent ran).

**Tests:**
- `guild chat --agent arthur` with `--mock` exits 0 and routes to arthur.
- Response attribution printed to stdout.

**Status:** Not Started

---

### Stage 3 — Built-in conductor for `guild chat`
**Goal:** `guild chat` (without `--agent`) routes through a conductor who can delegate
to named agents and synthesise their output.

**What changes:**

**New tool: `delegate_to_agent`**
- Added to the agent tool registry when running in conductor mode.
- Signature: `delegate_to_agent(agent: str, task: str) -> str`
- Internally calls `run_agent(...)` for the named agent and returns its output string.
- Returns a structured error dict if agent name is unknown.

**Conductor system prompt (hardcoded, not in guild.yaml):**
```
You are the Guild conductor for {team_name}.
Your role: understand the user's request, decide whether to answer directly or delegate
to a specialist agent, and synthesise a clear response.

Team roster:
{for each agent: name — description (from team.md)}

To delegate work to an agent, call delegate_to_agent(agent="name", task="...").
Delegation is sequential — wait for each result before deciding next steps.
You may delegate to multiple agents in sequence if the task requires it.
Answer directly for simple questions that don't require specialist work.
```

**`guild chat` routing logic:**
- If `--agent` is given → bypass conductor, use existing direct-agent path (Stage 2).
- Otherwise → run conductor agent with `delegate_to_agent` tool available.

**`cmd_chat` changes:**
- Detect conductor mode (no `--agent` flag).
- Build conductor context from `team.md` and all agent charter summaries.
- Run conductor via `run_agent` with the `delegate_to_agent` extra tool registered.
- Print `[conductor → arthur]` when delegation occurs (via event callback).

**Success criteria:**
- `guild chat` with message "have arthur research X" → conductor delegates to arthur,
  prints arthur's output, synthesises response.
- `guild chat --agent arthur "research X"` → skips conductor, goes directly to arthur.
- `guild chat --mock` still exits 0 (mock conductor + mock delegation).

**Tests:**
- `--mock` conductor mode: exits 0, produces output.
- `delegate_to_agent` tool returns the delegated agent's output.
- `delegate_to_agent` with unknown agent returns structured error dict, not exception.
- Conductor event stream includes `delegate_to_agent` call event.

**Status:** Not Started

---

## What is NOT changing

- `guild run` — unchanged. Still routes via coordinator rules.
- `guild.yaml` — no conductor config added. Conductor is built-in to chat mode.
- Parallel agent execution — deferred. Conductor dispatches sequentially.
- The coordinator — unchanged. Used by `guild run` only.
- Agent charters — unchanged. Conductor reads them but does not own them.

---

## Files touched

| File | Change |
|---|---|
| `guild/persistence.py` | `AgentContext` + `team_context` field; `load_agent_context` reads `team.md` |
| `guild/agent.py` | `_build_system_prompt` includes team context; `_TOOL_DEFS` + `delegate_to_agent` (conductor mode) |
| `guild/cli.py` | `--agent` flag for chat; conductor routing logic in `cmd_chat` |
| `tests/test_cli_milestone9.py` | New test file |
