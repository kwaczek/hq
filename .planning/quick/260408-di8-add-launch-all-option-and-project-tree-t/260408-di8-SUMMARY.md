---
phase: quick-260408-di8
plan: 01
subsystem: launcher
tags: [picker, ux, profiles, projects]
key-files:
  modified:
    - src/hq/launcher.py
    - tests/test_launcher.py
decisions:
  - "Consumed '0' before int(choice)-1 index check — no off-by-one risk since 0 is intercepted first"
  - "case-insensitive 'all' match handled via .lower() on stripped input"
metrics:
  duration: ~5 min
  completed: "2026-04-08"
  tasks_completed: 2
  files_modified: 2
---

# Quick Task 260408-di8: Add Launch-All Option and Project Tree Display — Summary

**One-liner:** Profile picker now shows project trees with box-drawing chars and a "launch all" option (0/all) for multi-profile configs.

## Tasks Completed

| # | Name | Commit | Files |
|---|------|--------|-------|
| 1 | Update launch_picker display and selection logic | 091d02c | src/hq/launcher.py |
| 2 | Add tests for launch-all and project tree | 04d6ba7 | tests/test_launcher.py |

## What Was Built

**Task 1 — `launch_picker()` in `src/hq/launcher.py`:**
- When 2+ profiles exist, shows `0. Launch all profiles` at the top of the picker
- Each profile now renders a project tree using `├──` / `└──` box-drawing chars below its header line
- Profiles with no projects show `(no projects)` in dim style
- Prompt text updates to mention `0/all` when multiple profiles present
- Input `"0"` or `"all"` (case-insensitive) launches every profile sequentially via `launch_profile()`
- Input `"0"` with a single profile prints an error and raises `SystemExit(1)`
- Removed the old `{proj_count} projects` inline count from the profile header line

**Task 2 — `tests/test_launcher.py`:**
- `test_launch_picker_selects_all_by_zero`: "0" with 2 profiles calls `launch_profile` twice
- `test_launch_picker_selects_all_by_name`: "all" with 2 profiles calls `launch_profile` twice
- `test_launch_picker_zero_with_single_profile_is_error`: "0" with 1 profile raises `SystemExit(1)`

## Test Results

All 21 tests in `tests/test_launcher.py` pass (18 pre-existing + 3 new).

## Deviations from Plan

None — plan executed exactly as written.

## Known Stubs

None.

## Threat Flags

None — no new network endpoints, auth paths, or trust boundary surface introduced.

## Self-Check: PASSED

- `src/hq/launcher.py` — exists and modified
- `tests/test_launcher.py` — exists and modified
- Commit 091d02c — verified in git log
- Commit 04d6ba7 — verified in git log
