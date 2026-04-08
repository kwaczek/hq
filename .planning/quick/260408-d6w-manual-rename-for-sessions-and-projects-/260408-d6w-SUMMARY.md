---
phase: quick-260408-d6w
plan: 01
subsystem: sidebar
tags: [rename, tui, state-machine, session-labels, config]
dependency_graph:
  requires: [SidebarState, SidebarMode, _build_flat_items, load_config, save_config, find_profile]
  provides: [RENAME_INPUT mode, _apply_rename, _render_rename_input, manual_labels tracking]
  affects: [sidebar.py, test_sidebar.py]
tech_stack:
  added: []
  patterns: [Rich markup escaping with \\[ for literal brackets, set field in dataclass for manual label tracking]
key_files:
  created: []
  modified:
    - src/hq/sidebar.py
    - tests/test_sidebar.py
decisions:
  - "Escape \\[ in rename label string to prevent Rich parsing [renaming: buf|] as a markup tag"
  - "RENAME_INPUT handled before 'q' quit check in run_sidebar main loop"
  - "manual_labels uses set[str] (not dict) — tracks which window_names were manually labeled"
metrics:
  duration: ~10 minutes
  completed: "2026-04-08T07:38:35Z"
  tasks_completed: 2
  files_modified: 2
---

# Quick Task 260408-d6w: Manual Rename for Sessions and Projects Summary

**One-liner:** Inline RENAME_INPUT mode with pre-filled buffer, Enter-to-apply, Esc-to-cancel, persistent project rename via save_config, and manual_labels set preventing auto-resolve overwrites.

## Tasks Completed

| # | Task | Commit | Files |
|---|------|--------|-------|
| 1 | Add RENAME_INPUT mode to sidebar state machine, key handler, and renderer | 3ce3d5b | src/hq/sidebar.py |
| 2 | Add tests for rename mode | 69b66ca | tests/test_sidebar.py, src/hq/sidebar.py (markup fix) |

## What Was Built

### Task 1: RENAME_INPUT mode

Added full rename functionality to `sidebar.py`:

- `SidebarMode.RENAME_INPUT` — new enum value after `ADD_PROJECT`
- `SidebarState` fields: `rename_buffer: str`, `rename_target: str | None`, `manual_labels: set[str]`
- `_apply_rename(state, profile)` — applies rename buffer: sets `session_labels` + `manual_labels` for sessions; updates `profile.projects[idx].name`, `active_windows` references, and persists via `save_config` for projects
- `_render_rename_input(tree, profile, state)` — renders project list with inline `[renaming: buf|]` field on the active row (Rich `\[` escape used to prevent markup parsing)
- `'r'` key in PROJECT_LIST: enters RENAME_INPUT with pre-filled buffer (current label or window name for sessions; current project name for projects); add_project sentinel is a no-op
- RENAME_INPUT key handler: printable chars append, `\x7f`/`\x08`/BACKSPACE deletes last char, Enter applies, Esc cancels
- `_resolve_session_labels`: skips windows in `state.manual_labels`
- `_prune_dead_windows`: calls `state.manual_labels.discard(wname)` on dead windows
- `run_sidebar` main loop: `'q'` only quits when `state.mode != SidebarMode.RENAME_INPUT`
- Help footer updated: `"j/k  navigate   Enter  select   r  rename   Esc  back   q  quit"`
- Added `find_profile` to the `from hq.config import ...` line

### Task 2: Tests

Added 13 test methods across 6 classes in `tests/test_sidebar.py`:

- `TestRenameEntry`: r-on-project, r-on-session-with-label, r-on-session-without-label, r-on-add_project-sentinel
- `TestRenameTyping`: printable char appends, backspace removes last, q-types-q-not-quit, Esc cancels
- `TestRenameApply`: Enter sets session label + manual_labels, Enter updates project name + active_windows, empty/whitespace buffer treats as cancel
- `TestManualLabelsSkip`: _resolve_session_labels does not overwrite manual label
- `TestRenameRender`: project rename field visible, session rename field visible
- `TestPruneManualLabels`: dead window removed from manual_labels

All 81 tests pass (68 pre-existing + 13 new).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Rich markup escaping for rename label**

- **Found during:** Task 2 (render test failure)
- **Issue:** `f"[bold]> [renaming: {buf}|][/bold]"` — Rich parsed `[renaming: newna|]` as a markup tag and stripped its content, rendering only `> ` on screen
- **Fix:** Escaped the opening bracket: `f"[bold]> \\[renaming: {buf}|][/bold]"` — `\[` renders as literal `[` in Rich markup
- **Files modified:** `src/hq/sidebar.py` (both project and session label lines in `_render_rename_input`)
- **Commit:** 69b66ca

## Self-Check

Files exist:
- src/hq/sidebar.py — FOUND
- tests/test_sidebar.py — FOUND

Commits exist:
- 3ce3d5b — FOUND (feat: add RENAME_INPUT mode)
- 69b66ca — FOUND (test: add rename mode tests and fix markup escaping)

## Self-Check: PASSED
