---
phase: quick
plan: 260408-aph
subsystem: sidebar
tags: [navigation, keyboard, tmux, iterm2, pane-focus]
dependency_graph:
  requires: []
  provides: [tab-pane-navigation]
  affects: [sidebar, launcher]
tech_stack:
  added: []
  patterns: [osascript-keystroke, tmux-bind-key]
key_files:
  created: []
  modified:
    - src/hq/sidebar.py
    - src/hq/launcher.py
    - tests/test_sidebar.py
decisions:
  - "Use osascript Cmd+] / Cmd+[ for pane focus switching (iTerm2 shortcut simulation)"
  - "Tab in sidebar -> right pane; Shift+Tab (BTab) in tmux -> left sidebar"
  - "Tab handled before handle_key() state machine — global sidebar action"
  - "BTab binding added at tmux level in both create and reattach paths"
metrics:
  duration: 75s
  completed: "2026-04-08T05:47:14Z"
  tasks_completed: 1
  files_modified: 3
---

# Phase quick Plan 260408-aph: Navigate Between Left Panel and Right Panel — Summary

**One-liner:** Tab/Shift+Tab keyboard navigation between iTerm2 sidebar pane and tmux panel via osascript keystroke simulation.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Add Tab key handler in sidebar and tmux return keybinding in launcher | 8e7c1e9 | src/hq/sidebar.py, src/hq/launcher.py, tests/test_sidebar.py |

## What Was Built

- `_focus_right_pane()` helper in `sidebar.py` that runs `osascript -e 'tell application "System Events" to keystroke "]" using command down'` to simulate iTerm2's Cmd+] (Select Next Pane) shortcut
- Tab key handler in `run_sidebar()` main loop, placed before `handle_key()` so it fires regardless of sidebar state machine mode
- Updated help footer: `"j/k  navigate   Enter  select   Esc  back   Tab  panel   q  detach   Q  quit all"`
- `tmux bind-key -n BTab run-shell osascript...` binding added in both `_create_hq_window()` and `_reattach_hq_window()` to send Cmd+[ (Select Previous Pane) from tmux panel back to sidebar
- Two new tests: `test_render_sidebar_help_footer_includes_tab_panel` and `test_handle_key_ignores_tab`
- Fixed existing `test_render_sidebar_help_footer_full` which was asserting `"q  quit"` — updated to assert `"q  detach"` and `"Q  quit all"` matching the actual footer text

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed stale `test_render_sidebar_help_footer_full` assertion**
- **Found during:** Task 1 test authoring
- **Issue:** Existing test asserted `"q  quit" in output` but the footer text is `"q  detach   Q  quit all"` — the substring `"q  quit"` does not appear in the new footer
- **Fix:** Updated assertion to check `"q  detach"` and `"Q  quit all"` separately
- **Files modified:** tests/test_sidebar.py
- **Commit:** 8e7c1e9

**2. [Rule 1 - Bug] Renamed local `subprocess` import alias in Q handler**
- **Found during:** Task 1 implementation
- **Issue:** The Q handler in `run_sidebar()` was doing `import subprocess` as a local import, but `subprocess` is now a module-level import — the local import shadowed it without error but was redundant and inconsistent
- **Fix:** Changed local import to `import subprocess as _sp` to avoid shadowing the module-level name
- **Files modified:** src/hq/sidebar.py
- **Commit:** 8e7c1e9

## Known Stubs

None.

## Threat Flags

None — no new network endpoints, auth paths, or trust boundaries introduced.

## Self-Check: PASSED

- src/hq/sidebar.py: modified (confirmed)
- src/hq/launcher.py: modified (confirmed)
- tests/test_sidebar.py: modified (confirmed)
- Commit 8e7c1e9: present in git log
- All 45 tests pass
