---
phase: 02-profiles-sidebar
plan: "03"
subsystem: launcher-state-cli
tags: [launcher, iterm2, tmux, state, cli, pid, doctor-gate]
dependency_graph:
  requires: [02-01, 02-02]
  provides: [launch_profile, launch_picker, state_management]
  affects: [cli.py, launcher.py, state.py]
tech_stack:
  added: [libtmux, xdg_base_dirs (state dir)]
  patterns:
    - "iterm2.run_until_complete with retry=True for async iTerm2 entry"
    - "ctx.args for profile name in Typer callback to avoid subcommand routing conflict"
    - "module-level imports in launcher.py for patchability in tests"
    - "xdg_data_home() / 'hq' for state dir (XDG standard)"
    - "PID file at {state_dir}/{PROFILE}.pid for single-instance detection"
    - "doctor_ok flag file at {state_dir}/doctor_ok for first-launch gate"
key_files:
  created:
    - src/hq/state.py
    - src/hq/launcher.py
    - tests/test_state.py
    - tests/test_launcher.py
  modified:
    - src/hq/cli.py
decisions:
  - "Use ctx.args instead of typer.Argument in callback — Typer consumes positional args before subcommand routing when both are present; ctx.args with allow_extra_args=True gives correct routing"
  - "Module-level imports in launcher.py for patchable dependencies (run_doctor_gate, load_config, find_profile, etc.) — keeps iterm2/libtmux as local imports to avoid heavy macOS-only deps at import time"
  - "patch('hq.doctor.run_doctor') not patch('hq.state.run_doctor') — run_doctor is imported inside function body so must be patched at source module"
metrics:
  duration_minutes: 25
  completed_date: "2026-04-07T11:39:28Z"
  tasks_completed: 2
  tasks_total: 3
  files_created: 4
  files_modified: 1
---

# Phase 02 Plan 03: iTerm2 Launcher, State Management, CLI Rewrite Summary

State management module + iTerm2 split-pane launcher + CLI callback rewired to support profile picker and direct profile launch with doctor gate and single-instance detection.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | State management module | 47b1caf | src/hq/state.py, tests/test_state.py |
| 2 | iTerm2 launcher + tmux + CLI rewrite | 68d111f | src/hq/launcher.py, src/hq/cli.py, tests/test_launcher.py |

## Task 3: Pending Human Checkpoint

**Task 3** (`checkpoint:human-verify`) is a human verification task that requires visual and functional testing of the complete Phase 2 UI. It was NOT executed by this agent — it is returned as a checkpoint for the orchestrator to present to the user.

See checkpoint details below.

## What Was Built

### Task 1: State Management (`src/hq/state.py`)

- `get_state_dir()` — returns `xdg_data_home() / "hq"` (creates on first call)
- `write_pid(profile_name, pid)` — writes `{PROFILE}.pid` to state dir
- `read_pid(profile_name)` — reads PID back, returns None if missing/invalid
- `clear_pid(profile_name)` — removes PID file (missing_ok)
- `is_instance_running(profile_name)` — checks `psutil.pid_exists(stored_pid)`
- `is_doctor_ok()` — checks for `doctor_ok` flag file existence
- `mark_doctor_ok()` — touches `doctor_ok` flag file
- `run_doctor_gate()` — short-circuits if flag exists, else runs doctor and marks on success

### Task 2: iTerm2 Launcher (`src/hq/launcher.py`)

- `_create_hq_window(connection, profile)` — async: creates dedicated window, splits 30/70, starts sidebar in left pane via `hq _sidebar`, creates tmux session in right pane with welcome message
- `_focus_existing_window(connection, profile_name)` — async: scans iTerm2 windows for `user.hq_profile` variable match, activates if found
- `launch_profile(profile_name)` — runs doctor gate, finds profile, checks single-instance, calls `iterm2.run_until_complete`
- `launch_picker()` — lists profiles with color dots, prompts for numbered or name selection, calls `launch_profile`

### Task 2: CLI Rewrite (`src/hq/cli.py`)

- Removed `no_args_is_help=True` from `typer.Typer()`
- Added `invoke_without_command=True` to `@app.callback`
- Used `context_settings={"allow_extra_args": True, "ignore_unknown_options": True}` to prevent positional arg from consuming subcommand names
- Profile name read from `ctx.args[0]` when no subcommand is invoked
- Bare `hq` → `launch_picker()`, `hq PROFILE` → `launch_profile(profile_name)`

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Typer positional Argument conflicts with subcommand routing**
- **Found during:** Task 2 test run
- **Issue:** Using `typer.Argument` in the callback with `invoke_without_command=True` causes Typer to consume the subcommand name (e.g. `doctor`) as the profile name positional argument before subcommand routing fires. `hq doctor` was reaching `launch_profile("doctor")` instead of the doctor command.
- **Fix:** Removed the `Argument` from the callback signature. Added `context_settings={"allow_extra_args": True, "ignore_unknown_options": True}`. Profile name read from `ctx.args[0]` when `ctx.invoked_subcommand is None`.
- **Files modified:** src/hq/cli.py
- **Commit:** 68d111f

**2. [Rule 1 - Bug] psutil patched at wrong location in tests**
- **Found during:** Task 1 test debugging
- **Issue:** `patch("hq.state.psutil")` fails because `psutil` is imported inside `is_instance_running()` body, not at module level. Similarly `run_doctor` needed to be patched at `hq.doctor.run_doctor` not `hq.state.run_doctor`.
- **Fix:** Updated tests to use `patch("psutil.pid_exists")` and `patch("hq.doctor.run_doctor")` respectively. Moved patchable dependencies to module-level imports in `launcher.py`.
- **Files modified:** tests/test_state.py, src/hq/launcher.py
- **Commit:** 47b1caf (test fix), 68d111f (launcher imports)

## Test Results

- 120/120 tests passing across all modules
- 14 state tests: PID round-trip, missing file, invalid content, clear, is_instance_running, doctor gate (all scenarios)
- 8 launcher tests: doctor gate failure, missing profile, iterm2.run_until_complete dispatch, picker flow (no profiles, number selection, name selection, invalid choice)

## Known Stubs

None — all Phase 2 code is wired. The right-panel welcome message and `hq _sidebar` invocation are functional. Session switching (LAYOUT-04) remains deferred to Phase 3 per plan.

## Threat Flags

None — threat mitigations T-02-09 through T-02-13 from the plan's threat model are implemented:
- Profile names validated by Pydantic (uppercase alpha) before reaching `async_send_text` and tmux session naming
- PID reuse mitigated by combined PID existence check + iTerm2 window variable match
- iTerm2 connection uses `retry=True` in `run_until_complete`
- Tmux session kill limited to `hq-{PROFILE}` pattern (no wildcards)

## Self-Check: PASSED

| Item | Status |
|------|--------|
| src/hq/state.py | FOUND |
| src/hq/launcher.py | FOUND |
| src/hq/cli.py | FOUND |
| tests/test_state.py | FOUND |
| tests/test_launcher.py | FOUND |
| 02-03-SUMMARY.md | FOUND |
| commit 47b1caf (Task 1) | FOUND |
| commit 68d111f (Task 2) | FOUND |
