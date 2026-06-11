---
phase: quick-260611-eue
plan: "01"
subsystem: sidebar
tags: [bug-fix, agent-resume, codex, claude, tdd]
dependency_graph:
  requires: []
  provides: [agent-type-aware-resume]
  affects: [sidebar.py, test_sidebar.py]
tech_stack:
  added: []
  patterns: [capture-before-pop, agent_name parameter threading]
key_files:
  created: []
  modified:
    - src/hq/sidebar.py
    - tests/test_sidebar.py
decisions:
  - "Do not add a resume_command field to the Agent model — the name-aware _get_agent_command lookup plus the codex/claude branch fully resolves the bug and keeps single-claude-agent configs backward compatible"
  - "Use agent_name == 'codex' OR resolved first token == 'codex' check (not substring match on command string) to avoid false positives with commands like 'codex-wrapper'"
  - "SessionInfo always originates from Claude JSONL, so RESUME_LIST call sites pass agent_name='claude' unconditionally"
metrics:
  duration: "~9 minutes"
  completed: "2026-06-11T08:47:08Z"
  tasks_completed: 2
  files_modified: 2
---

# Phase quick-260611-eue Plan 01: Fix Bug #40 — Resume Uses Session's Actual Agent

**One-liner:** Agent-type-aware `_launch_resume_session` using `agent_name` parameter threading and capture-before-pop for dead-session paths, with 5 unit tests.

## What Was Built

Fixed bug #40 where `_launch_resume_session` always used `agents[0]` to build the resume command regardless of the session's actual agent type. With `[codex, claude]` agent config, resuming a Claude JSONL session wrongly ran `codex resume --last`, and resuming a dead codex window wrongly ran `claude --resume <claude-id>`.

**Core fix:** Added `agent_name: str | None = None` parameter to `_launch_resume_session`. The function now:
1. Calls `_get_agent_command(profile, agent_name)` — name-aware lookup instead of always `agents[0]`
2. Branches on codex by `agent_name == "codex"` OR `agent_cmd.strip().split()[0] == "codex"` (not substring match)
3. Records `agent_name` (canonical name) when known, falls back to first token of resolved command

**Four call sites updated:**
- RESUME_LIST single-mode (~1715): passes `agent_name="claude"` (SessionInfo always from Claude JSONL)
- RESUME_LIST multi-mode (~2050): passes `agent_name="claude"` (same reason)
- Dead-session single-mode (~1444): captures `resumed_agent = state.window_agent_types.get(wname)` BEFORE pop, passes it through
- Dead-session multi-mode (~1883): same capture-before-pop pattern with `wkey`

Both dead-session paths also pass the resolved `agent_command` to `_launch_new_session` when `resumed_agent` is known (codex dead session with no matching JSONL gets a fresh codex session, not claude).

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Make _launch_resume_session agent-type-aware | 4ae6cc8 | src/hq/sidebar.py |
| 2 | Unit tests for agent-type-aware resume | a5eda79 | tests/test_sidebar.py |

## Verification

- `uv run pytest -q`: 536 passed
- `uv run python -c "import hq.sidebar"`: Import OK
- `uv run ruff check src/hq/sidebar.py`: 2 pre-existing errors (F401, F841), not introduced by this task

## Deviations from Plan

None — plan executed exactly as written.

## Known Stubs

None.

## Threat Flags

None — no new network endpoints, auth paths, or file access patterns introduced.

## Self-Check: PASSED

- `src/hq/sidebar.py` modified: FOUND
- `tests/test_sidebar.py` modified: FOUND
- Commit 4ae6cc8: FOUND
- Commit a5eda79: FOUND
