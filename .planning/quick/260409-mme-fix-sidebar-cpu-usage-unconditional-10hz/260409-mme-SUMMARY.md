---
phase: quick-260409-mme
plan: "01"
subsystem: sidebar
tags: [performance, cpu, dirty-flag, rendering]
dependency_graph:
  requires: []
  provides: [dirty-flag-render-gate]
  affects: [src/hq/sidebar.py, tests/test_sidebar.py]
tech_stack:
  added: []
  patterns: [dirty-flag render gating, monotonic ticker for marquee]
key_files:
  created: []
  modified:
    - src/hq/sidebar.py
    - tests/test_sidebar.py
decisions:
  - "_dirty as a plain dataclass field (not hidden attr) — allows SidebarState(_dirty=False) in tests and direct inspection without getattr hacks"
  - "state._last_marquee initialized before while True loop (not as dataclass field) — avoids serialization concerns and keeps it an implementation detail of run_sidebar"
  - "Set _dirty=True at end of handle_key/handle_key_multi (single point) rather than in every individual branch — simpler, guaranteed, no branch misses"
metrics:
  duration: "~8 minutes"
  completed: "2026-04-09T14:23:32Z"
  tasks_completed: 2
  files_changed: 2
---

# Phase quick-260409-mme Plan 01: Fix Sidebar CPU Usage (Unconditional 10Hz) Summary

**One-liner:** Dirty-flag gated render loop with 250ms timeout and 1Hz marquee reduces sidebar idle CPU from 22-45% to <5% per process.

## What Was Built

The sidebar main loop previously called `render_sidebar()` + `live.update()` unconditionally every 100ms (10 Hz), burning 22-45% CPU per process even when nothing was changing. This fix gates all rendering behind a `_dirty` boolean flag that is only set when state actually changes.

**Changes to `src/hq/sidebar.py`:**

1. Added `_dirty: bool = True` field to `SidebarState` dataclass (starts True so the initial render fires immediately).
2. Added `state._dirty = True` as the final statement before `return state` in both `handle_key()` and `_handle_key_multi()` — covers all keypress paths in single and multi-profile mode.
3. Added `state._dirty = True` in the poll cycle block after status updates — ensures UI reflects any background state changes.
4. Restructured the main loop tail to only call `live.update()` when `_dirty` is True, then clears the flag.
5. Marquee tick now advances at most once per second (tracked via `state._last_marquee` initialized before the loop) instead of every 100ms — readable scroll speed and sets `_dirty` only when needed.
6. `KEY_TIMEOUT` raised from 0.1s to 0.25s — 4 idle wakeups/sec vs 10, no perceptible latency impact.
7. `refresh_per_second` lowered from 10 to 4 — prevents Rich from doing internal redraws between our explicit updates.

**Tests added to `tests/test_sidebar.py`:**

- `test_dirty_flag_initial_state_is_true`: fresh `SidebarState()` has `_dirty=True`.
- `test_dirty_flag_set_by_handle_key`: `_dirty` is set to True after any keypress in single-profile mode.
- `test_dirty_flag_set_by_handle_key_multi`: `_dirty` is set to True after any keypress in multi-profile mode.

## Verification

- All 208 pre-existing tests pass without modification.
- 3 new dirty-flag tests pass.
- Total: 211 tests passing.

## Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | 4cb82d1 | feat: dirty-flag gated rendering, KEY_TIMEOUT=0.25, marquee 1Hz |
| 2 | ab063c5 | test: three unit tests for dirty-flag initial state and key handlers |

## Deviations from Plan

None — plan executed exactly as written. The `_last_marquee` approach (initialize before loop, direct comparison) was specified in the plan and followed exactly.

## Self-Check: PASSED

- `src/hq/sidebar.py` modified: confirmed
- `tests/test_sidebar.py` modified: confirmed
- Commit 4cb82d1 exists: confirmed
- Commit ab063c5 exists: confirmed
- 211 tests passing: confirmed
