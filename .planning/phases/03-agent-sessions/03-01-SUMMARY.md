---
phase: 03-agent-sessions
plan: "01"
subsystem: data-layer
tags: [agents, sessions, jsonl, config, pydantic, tdd]
dependency_graph:
  requires: []
  provides:
    - Agent Pydantic model with name+command fields
    - agents field on HQConfig with default claude entry
    - build_agent_command placeholder expansion
    - SessionInfo dataclass with 5 fields
    - list_sessions JSONL scanner returning sorted/limited results
    - format_session_entry UI-SPEC-compliant display strings
  affects:
    - src/hq/models.py
    - src/hq/config.py
    - src/hq/sessions.py
    - src/hq/agents.py
tech_stack:
  added: []
  patterns:
    - Pydantic v2 BaseModel for Agent config schema
    - dataclasses.dataclass for SessionInfo (no validation needed)
    - json.loads with JSONDecodeError catch for untrusted JSONL input
    - Path.stat().st_mtime pre-filter for large JSONL directories
    - Rich markup strings ([bold]/[dim]) in format_session_entry
key_files:
  created:
    - src/hq/agents.py
    - src/hq/sessions.py
    - tests/test_agents.py
    - tests/test_sessions.py
  modified:
    - src/hq/models.py
    - src/hq/config.py
    - tests/test_models.py
decisions:
  - "Used dataclass for SessionInfo (not Pydantic) since no validation needed and fields are computed, not user-input"
  - "Pre-filter JSONL files by mtime (limit*2 files scanned) to satisfy T-03-02 DoS mitigation"
  - "session_id not expanded when None in build_agent_command — placeholder stays literal, letting caller detect the gap"
metrics:
  duration: "3 minutes"
  completed_date: "2026-04-07"
  tasks_completed: 2
  tasks_total: 2
  files_created: 4
  files_modified: 3
  tests_added: 34
  tests_total: 154
---

# Phase 03 Plan 01: Data Layer for Agent Sessions Summary

**One-liner:** Agent config Pydantic model with placeholder-expanding command builder, plus JSONL-backed session discovery returning sorted SessionInfo objects with Rich-formatted display strings.

## What Was Built

### Task 1: Agent model and config extension

- Added `Agent(BaseModel)` to `src/hq/models.py` with `name: str` and `command: str` fields
- Extended `HQConfig` with `agents: list[Agent] = [Agent(name="claude", command="claude")]` — zero-friction default per D-04
- Updated `_DEFAULT_YAML` in `src/hq/config.py` to include the agents section with the claude default
- Updated `save_config()` to serialize `existing["agents"]` on round-trip, preserving comments
- Created `src/hq/agents.py` with `build_agent_command()` expanding `{project_path}` and `{session_id}` placeholders (D-03)
- Added 10 new tests in `tests/test_agents.py` and `tests/test_models.py`

### Task 2: JSONL session parser

- Created `src/hq/sessions.py` with:
  - `SessionInfo` dataclass: `session_id`, `first_ts`, `last_ts`, `user_msg_count`, `last_prompt`
  - `CLAUDE_PROJECTS_DIR` constant pointing to `~/.claude/projects/`
  - `project_claude_dir()`: converts `/Users/miro/Workspace` → `-Users-miro-Workspace`
  - `list_sessions()`: mtime pre-filter (top `limit*2` files), json.JSONDecodeError handling, sorts by `last_ts` descending, returns `[:limit]`
  - `format_session_entry()`: Rich-markup strings matching UI-SPEC State 3 format
- Added 18 tests in `tests/test_sessions.py` using `tmp_path` + `monkeypatch` for isolation

## Decisions Made

1. **dataclass for SessionInfo** — Pydantic would add validation overhead for internally-computed fields. All SessionInfo fields come from trusted JSONL parsing, not user input.
2. **mtime pre-filter scans limit*2 files** — Balances recency coverage with DoS protection (T-03-02). With limit=10, only top 20 files by mtime are JSON-parsed.
3. **session_id placeholder stays literal when None** — `build_agent_command("claude --resume {session_id}", session_id=None)` returns `"claude --resume {session_id}"`. Caller can detect the unexpanded placeholder and act accordingly.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Removed unused `Agent` import from config.py**
- **Found during:** Task 1 GREEN phase lint check
- **Issue:** `from hq.models import Agent, HQConfig, Profile, Project` — `Agent` was added but not needed in config.py since `model_dump()` is called on agent objects without type annotations
- **Fix:** Removed `Agent` from the import line
- **Files modified:** `src/hq/config.py`
- **Commit:** 47bb3fb

## Threat Mitigations Applied

| Threat ID | Mitigation Applied |
|-----------|-------------------|
| T-03-01 | `json.loads()` wrapped in `try/except json.JSONDecodeError` in `list_sessions()` — malformed lines skipped silently |
| T-03-02 | JSONL files pre-filtered by `Path.stat().st_mtime` descending, only top `limit*2` files scanned |
| T-03-03 | Accepted — command templates come from user's own config.yaml |
| T-03-04 | Accepted — last_prompt displayed only in user's own terminal |

## Known Stubs

None — all functions fully implemented. `build_agent_command`, `list_sessions`, `project_claude_dir`, and `format_session_entry` are complete and tested.

## Threat Flags

None — no new network endpoints, auth paths, file access patterns, or schema changes beyond `~/.claude/projects/` which was already in the threat model.

## Self-Check: PASSED

Files created:
- FOUND: src/hq/agents.py
- FOUND: src/hq/sessions.py
- FOUND: tests/test_agents.py
- FOUND: tests/test_sessions.py

Commits:
- FOUND: 47bb3fb (feat(03-01): add Agent model, config extension, and command builder)
- FOUND: ee0a884 (feat(03-01): add JSONL session parser and format_session_entry)

All 154 tests pass. No lint errors.
