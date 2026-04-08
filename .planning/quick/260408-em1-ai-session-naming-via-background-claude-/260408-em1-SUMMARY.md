---
phase: quick-260408-em1
plan: 01
subsystem: sidebar/naming
tags: [ai-naming, sidebar, background-threads, claude-pipe]
dependency_graph:
  requires: [sidebar.py, sessions.py]
  provides: [naming.py, sidebar 'n' key, collect_ai_names poll integration]
  affects: [sidebar.py, tests/test_sidebar.py]
tech_stack:
  added: [concurrent.futures.ThreadPoolExecutor, subprocess.run (claude -p)]
  patterns: [fire-and-forget background futures, module-level thread pool]
key_files:
  created:
    - src/hq/naming.py
    - tests/test_naming.py
  modified:
    - src/hq/sidebar.py
    - tests/test_sidebar.py
decisions:
  - used ThreadPoolExecutor (max_workers=2) instead of asyncio because run_sidebar is synchronous
  - cwd="/tmp" for claude -p calls to avoid polluting project JSONL directories
  - "naming..." shown immediately on 'n' press; AI name swaps in when future completes
  - is_pending() guard in _resolve_session_labels prevents overwriting "naming..." every 2s poll
  - re-trigger: pressing 'n' again cancels previous future and submits a new one
metrics:
  duration: "~15 minutes"
  completed: "2026-04-08T08:38:00Z"
  tasks_completed: 2
  files_changed: 4
---

# Phase quick-260408-em1 Plan 01: AI Session Naming via Background Claude Summary

**One-liner:** Background `claude -p` session naming via ThreadPoolExecutor with "naming..." placeholder, 'n' key trigger, and 2s poll integration.

## What Was Built

Added AI-powered session naming to the HQ sidebar. Pressing 'n' on any session row triggers a background `claude -p` call that generates a 4-word summary name from the session's JSONL conversation content. The label shows "naming..." while the request is in flight (~8-10s), then swaps to the AI-generated name when complete.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Create naming.py module | ace0d0d | src/hq/naming.py, tests/test_naming.py |
| 2 | Integrate AI naming into sidebar | 24ecb2d | src/hq/sidebar.py, tests/test_sidebar.py |

## Key Decisions Made

1. **ThreadPoolExecutor over asyncio** — `run_sidebar` is a synchronous loop using `select` + `time.monotonic`. There is no event loop to attach asyncio subprocesses to. ThreadPoolExecutor (max_workers=2) is the correct pattern here.

2. **cwd="/tmp" for claude -p** — Running `claude -p` from the project directory creates session JSONL files in the project's claude dir, polluting the session list. cwd="/tmp" avoids this (verified: no JSONL created in /tmp's claude dir).

3. **is_pending() guard in _resolve_session_labels** — Without this, the 2-second JSONL poll replaces "naming..." with the truncated last-message label before the AI responds. The guard skips label resolution for in-flight windows.

4. **Re-trigger semantics** — `request_ai_name` cancels any existing pending future on re-trigger (best effort — thread may already be running, but the result is replaced). This lets users press 'n' again if the name wasn't satisfactory.

5. **JSONL path resolution in handle_key** — The 'n' handler resolves the JSONL path directly (prefix match from window name suffix, fallback to most-recent file) rather than through the poller's PID cache, since the poller may not have run yet at keypress time.

## Tests

- 29 new tests in `tests/test_naming.py` covering all 5 functions and edge cases
- 6 new tests in `tests/test_sidebar.py` for AI naming integration
- All 116 tests pass (87 sidebar + 29 naming)

## Deviations from Plan

None — plan executed exactly as written.

## Known Stubs

None — all code paths are wired. The "naming..." indicator flows to the session label rendering which is already wired to the sidebar display.

## Self-Check

- [x] src/hq/naming.py exists
- [x] tests/test_naming.py exists
- [x] commits ace0d0d and 24ecb2d exist
- [x] All 116 tests pass
- [x] ruff check passes for both files
