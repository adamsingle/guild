# Milestone 2 — Team Coordination

## Goal
Multiple agents, sequential routing, shared memory.  
Done when: A 3-agent team handles a task sequentially, each building on the previous output, with decisions logged.

---

## Stage 1: coordinator.py — core + rules-based routing + sequential execution
**Goal**: `run_team()` dispatches agents sequentially. Rules-based routing selects agents by keyword match.

**Success Criteria**:
- `route_task()` returns ordered list of agent names based on keyword matching in `guild.yaml`
- `run_team()` runs matched agents in sequence; each agent receives previous agent's output as context
- `CoordinatorResult` dataclass carries output, per-agent outputs, usage totals
- Fallback to first agent when no keywords match

**Tests**: routing rules, single-agent path, two-agent sequential path

**Status**: Not Started

---

## Stage 2: Persistence additions — write_decision() and write_team_md()
**Goal**: Coordinator can log decisions and the team roster is written to `team.md`.

**Success Criteria**:
- `write_decision()` appends formatted entry to `.guild/shared/decisions.md`
- `write_team_md()` writes `.guild/team.md` with agent roster from config
- Both functions follow existing atomic write pattern

**Tests**: decisions appended correctly, team.md reflects agent list

**Status**: Not Started

---

## Stage 3: LLM-based routing
**Goal**: When `coordinator.mode: llm`, the coordinator itself uses an LLM to decide which agents handle the task.

**Success Criteria**:
- `_route_with_llm()` sends a concise routing prompt to the coordinator's provider
- Returns a list of agent names present in `guild.yaml`
- Falls back to rules-based on LLM error
- Works with mock provider in tests

**Tests**: LLM routing mock, fallback on error

**Status**: Not Started

---

## Stage 4: CLI integration
**Goal**: `guild run` routes through coordinator. `guild init` writes `team.md`.

**Success Criteria**:
- `cmd_run` calls `run_team()` instead of `run_agent()` directly
- `--agent` flag overrides routing (bypasses coordinator routing, single agent)
- `cmd_init` calls `write_team_md()` after project scaffold
- Verbose output includes coordinator routing events
- All existing CLI tests still pass

**Tests**: CLI with multi-agent config, `--agent` override, team.md created on init

**Status**: Not Started

---

## Stage 5: Tests + end-to-end
**Goal**: Full test coverage for coordinator. Multi-agent end-to-end test.

**Success Criteria**:
- `test_coordinator.py` covers: routing, sequential execution, decisions, LLM routing
- End-to-end test: 3-agent team with mock provider, task flows through all agents, decisions logged
- All 134+ existing tests still pass
- `DESIGN.md` milestone 2 status updated

**Tests**: See above

**Status**: Not Started
