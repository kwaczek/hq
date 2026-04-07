---
phase: 03-agent-sessions
plan: "03"
subsystem: launcher
tags: [launcher, tmux, reattach, stop, psutil, libtmux, tdd]
dependency_graph:
  requires:
    - "03-01: Agent model and config data layer"
  provides:
    - detect_existing_tmux_session function
    - _reattach_hq_window async function
    - __hq_welcome__ sentinel in tmux new-session command
    - stop_profile function with psutil process tree cleanup
    - hq stop CLI command with confirmation prompt and --yes flag
  affects:
    - src/hq/launcher.py
    - src/hq/cli.py
    - tests/test_launcher.py
    - tests/test_cli.py
tech_stack:
  added: []
  patterns:
    - libtmux.Server().sessions.filter() for session existence detection
    - psutil.Process.children(recursive=True) for process tree kill
    - try/except Exception wrapping libtmux.Server() for safe no-tmux fallback
    - typer.confirm() with default=False for safe destructive operation (T-03-09)
    - local imports inside CLI command function to defer heavy deps
key_files:
  created:
    - tests/test_cli.py
  modified:
    - src/hq/launcher.py
    - tests/test_launcher.py
decisions:
  - "Patching hq.launcher.stop_profile (not hq.cli.stop_profile) in CLI tests — stop_profile is a local import inside stop(), so patching must happen at the module where the function lives"
  - "Default confirmation is False (safe default) per T-03-09 threat mitigation — accidental mass termination prevented"
  - "stop_profile raises ValueError for both missing profile and missing tmux session — caller (CLI stop command) catches and formats both into user-visible Error: message"
metrics:
  duration: "8 minutes"
  completed_date: "2026-04-07"
  tasks_completed: 2
  tasks_total: 2
  files_created: 1
  files_modified: 3
  tests_added: 15
  tests_total: 169
---

# Phase 03 Plan 03: Launcher Reattach and Stop Command Summary

**One-liner:** Reattach detection via libtmux session filter for seamless reconnect (D-14), plus `hq stop` with psutil recursive process tree kill and safe confirmation prompt (D-15, SESS-06).

## What Was Built

### Task 1: Launcher reattach detection

- Added `detect_existing_tmux_session(profile_name)` to `src/hq/launcher.py`: queries `libtmux.Server().sessions.filter(session_name=f"hq-{profile_name}")`, returns True/False, swallows all exceptions (handles no-tmux gracefully)
- Added `_reattach_hq_window(connection, profile)` async function: creates new iTerm2 split-pane window and runs `tmux attach -t hq-{profile}` in the right pane instead of `tmux new-session`
- Updated `_create_hq_window` to pass `-n __hq_welcome__` to `tmux new-session`, naming the initial window with the sentinel so the sidebar can exclude it from session trees (Pitfall 5)
- Updated `launch_profile` else-branch to check `detect_existing_tmux_session` — reattaches if session survives, fresh-launches if not (D-14, D-16)
- Added 6 new tests in `tests/test_launcher.py` covering True/False/Exception cases and reattach vs fresh-launch branching

### Task 2: hq stop command with process tree cleanup

- Added `stop_profile(profile_name)` to `src/hq/launcher.py`:
  - Verifies profile exists in config (raises ValueError if not)
  - Finds `hq-{PROFILE}` tmux session via libtmux (raises ValueError if not found)
  - Walks all windows and panes, calls `psutil.Process(int(pane_pid)).children(recursive=True)` and `terminate()` on each child (T-03-08 scope limit)
  - Calls `session.kill()` to destroy the tmux session
  - Calls `clear_pid(profile.name)` to clean up the PID file
  - Handles `psutil.NoSuchProcess` gracefully (process already exited)
- Added `stop` command to `src/hq/cli.py`:
  - `PROFILE_NAME` argument, `--yes/-y` flag to skip confirmation
  - `typer.confirm()` with `default=False` (safe default per T-03-09)
  - Prints "Aborted." on decline, "Stopping {NAME}... done." on success, "[red]Error:[/] {msg}" on ValueError
- Created `tests/test_cli.py` with 5 tests using `typer.testing.CliRunner`
- Added 4 new tests in `tests/test_launcher.py` for stop_profile edge cases

## Decisions Made

1. **Patch target is `hq.launcher.stop_profile`** — The `stop` CLI command uses a local import (`from hq.launcher import stop_profile`) inside the function body. Python mock requires patching where the name is looked up at call time — that's `hq.launcher`, not `hq.cli`. Tests updated accordingly.
2. **Safe confirmation default** — `typer.confirm(..., default=False)` means Enter without typing confirms "No". Explicit "y" required. Matches T-03-09 mitigation.
3. **ValueError semantics** — Both "profile not in config" and "no tmux session" raise ValueError with distinct messages. The CLI's `except ValueError` block handles both uniformly, printing `[red]Error:[/] {e}`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed CLI test patch target from hq.cli.stop_profile to hq.launcher.stop_profile**
- **Found during:** Task 2 GREEN phase — `AttributeError: module 'hq.cli' has no attribute 'stop_profile'`
- **Issue:** The plan suggested `patch("hq.cli.stop_profile")` but `stop_profile` is a local import inside the `stop()` function, not a module-level name in cli.py. Python's mock requires patching the namespace where the name is resolved at call time.
- **Fix:** Changed all test patches to `patch("hq.launcher.stop_profile")` — the module where the function actually lives
- **Files modified:** `tests/test_cli.py`
- **Commit:** 5397eda (fix applied in same commit as GREEN implementation)

## Threat Mitigations Applied

| Threat ID | Mitigation Applied |
|-----------|-------------------|
| T-03-08 | Only processes that are children of panes in the hq-{PROFILE} tmux session are killed. `psutil.Process(pane_pid).children(recursive=True)` scopes the kill to the process subtree of each pane — no arbitrary PID killing. |
| T-03-09 | `typer.confirm(..., default=False)` — default answer is No. `--yes/-y` requires explicit opt-in. Prevents accidental mass agent termination. |
| T-03-10 | Accepted — session name derived from user's own config. |
| T-03-11 | Accepted — no audit logging for v1. |

## Known Stubs

None — all functions fully implemented and tested.

## Threat Flags

None — no new network endpoints, auth paths, file access patterns, or schema changes beyond what was in the plan's threat model.

## Self-Check: PASSED

Files created/modified:
- FOUND: src/hq/launcher.py
- FOUND: src/hq/cli.py
- FOUND: tests/test_launcher.py
- FOUND: tests/test_cli.py

Commits:
- FOUND: 3f43ff3 (test(03-03): add failing tests for reattach detection and welcome sentinel)
- FOUND: b1b3415 (feat(03-03): add reattach detection, _reattach_hq_window, and welcome sentinel)
- FOUND: 5fdbee8 (test(03-03): add failing tests for stop_profile and hq stop CLI command)
- FOUND: 5397eda (feat(03-03): add stop_profile and hq stop command with process tree cleanup)

All 169 tests pass. No lint errors.
