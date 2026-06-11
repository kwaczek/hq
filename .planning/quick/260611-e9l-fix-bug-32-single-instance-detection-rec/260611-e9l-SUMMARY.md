---
phase: quick-260611-e9l
plan: 01
subsystem: state, sidebar, launcher
tags: [bug-fix, single-instance, pid-lifecycle, psutil]
dependency_graph:
  requires: []
  provides: [BUG-32-fix]
  affects: [src/hq/state.py, src/hq/sidebar.py, src/hq/launcher.py]
tech_stack:
  added: []
  patterns: [psutil-cmdline-validation, pid-lifecycle-in-long-lived-process]
key_files:
  created: []
  modified:
    - src/hq/state.py
    - src/hq/sidebar.py
    - src/hq/launcher.py
    - tests/test_state.py
    - tests/test_launcher.py
decisions:
  - "cmdline join-and-substring match (case-insensitive) chosen over token-exact match for robustness with path prefixes"
  - "pid_key = '__ALL__' for multi-mode; '--all' token check in cmdline"
  - "clear_pid called first in finally block so stale files vanish even if subsequent cleanup raises"
metrics:
  duration: 15m
  completed: 2026-06-11
  tasks_completed: 2
  files_modified: 5
---

# Phase quick-260611-e9l Plan 01: Fix Bug #32 Single-Instance Detection Summary

## One-liner

Cmdline-validated PID detection owned by the long-lived sidebar process, replacing the
stale-PID-writing CLI launcher pattern that made duplicate-instance detection dead code.

## What Was Built

### Task 1: Cmdline-validated `is_instance_running` (state.py + tests)

Rewrote `is_instance_running` to use `psutil.Process(pid).cmdline()` instead of
`psutil.pid_exists(pid)`. The new logic:

1. Reads PID from the file; returns False if absent.
2. Calls `psutil.Process(pid)` — catches `NoSuchProcess` (stale) and `AccessDenied`
   (not ours), both return False.
3. Joins cmdline tokens into a string and requires `"_sidebar"` to be present.
4. For normal profiles: case-insensitive match of profile_name in cmdline. For the
   multi-mode marker `__ALL__`: requires `"--all"` in cmdline.

Added 5 new tests; replaced 2 old `psutil.pid_exists`-based tests.

### Task 2: PID lifecycle moved to `run_sidebar` (sidebar.py + launcher.py)

**sidebar.py:**
- Added `from hq.state import clear_pid, write_pid` at module level.
- In `run_sidebar`: computes `pid_key` (`__ALL__` vs `profile.name`) immediately after
  the multi-mode setup block, then calls `write_pid(pid_key)` so the long-lived
  sidebar process records its own PID.
- In the `finally` block: calls `clear_pid(pid_key)` first (before FIFO cleanup and
  tmux unbind) so the PID file is gone even if subsequent cleanup raises.

**launcher.py:**
- Removed `write_pid` from the import line.
- Removed all three `write_pid(profile.name)` calls from `launch_profile` (focus-
  fallback branch, reattach branch, fresh-launch branch).
- Retained the `clear_pid(profile.name)` in the focus-fallback branch — this is the
  legitimate stale-PID clear path when `is_instance_running` returned True but no
  matching iTerm2 window was found.

**test_launcher.py:**
- Removed `patch("hq.launcher.write_pid")` from three tests that were patching the
  now-removed symbol.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Stale `patch("hq.launcher.write_pid")` in three launcher tests**
- **Found during:** Task 2 verification
- **Issue:** Three existing launcher tests patched `hq.launcher.write_pid`, which no
  longer exists in the module after removing the import. Tests raised `AttributeError`.
- **Fix:** Removed the three `patch("hq.launcher.write_pid")` lines from
  `tests/test_launcher.py`.
- **Files modified:** `tests/test_launcher.py`
- **Commit:** f200aee

## Commits

| Task | Commit | Description |
|------|--------|-------------|
| Task 1 (TDD RED+GREEN) | be9708b | feat: cmdline-validated single-instance detection in state.py |
| Task 2 | f200aee | feat: move PID lifecycle to run_sidebar; remove bogus launcher write_pid |

## Known Stubs

None.

## Threat Flags

None — no new network endpoints, auth paths, or trust-boundary changes.

## Self-Check

- [x] `src/hq/state.py` exists and contains `cmdline`
- [x] `src/hq/sidebar.py` exists and contains `write_pid`
- [x] `tests/test_state.py` exists with new cmdline-validation tests
- [x] Commits be9708b and f200aee exist
- [x] `uv run pytest -q` → 514 passed, 0 failed

## Self-Check: PASSED
