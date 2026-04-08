---
phase: quick-260408-erx
plan: 01
subsystem: sidebar
tags: [multi-profile, sidebar, rendering, navigation, tmux]
dependency_graph:
  requires: []
  provides: [multi-profile-sidebar, launch-all-profiles]
  affects: [sidebar.py, cli.py, launcher.py]
tech_stack:
  added: []
  patterns: [profile-prefixed-window-keys, flat-item-tuples-with-profile-index]
key_files:
  created: []
  modified:
    - src/hq/sidebar.py
    - src/hq/cli.py
    - src/hq/launcher.py
    - tests/test_sidebar.py
decisions:
  - "Window keys in multi-mode use {PROFILE_NAME}/{window_name} format to prevent collision between profiles with same project names"
  - "Profile headers in flat list are non-actionable (Enter is no-op) — they serve as visual grouping"
  - "Multi-mode skips cross-profile footer since all profiles are visible in the main tree"
  - "_rekey_new_window migrates bare window keys to prefixed keys after _launch_new_session adds them"
metrics:
  duration: 673s
  completed: "2026-04-08"
  tasks: 3
  files_modified: 4
---

# Quick Task 260408-erx: Multi-profile Sidebar Summary

Multi-profile sidebar rendering with all profiles in one tree, cross-profile tmux session switching, and unified launcher entry point.

## Task Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | 951d6d4 | Multi-profile sidebar data model, rendering, and key handling |
| 2 | 4172df8 | CLI --all flag and launcher launch_all_profiles() |
| 3 | ff507ed | 10 multi-profile sidebar tests |

## What Changed

### Task 1: Multi-profile sidebar data model, rendering, and key handling (sidebar.py)

- Added `multi_mode`, `profiles`, `active_profile_index`, `tmux_sessions` fields to `SidebarState`
- Created `_build_flat_items_multi()` that builds flat item list across all profiles with profile-indexed tuples: `("profile_header", pi)`, `("project", (pi, proj_idx))`, `("session", (pi, wkey))`, `("add_project", pi)`
- Added `_render_multi_mode()` and supporting renderers (`_render_multi_profile_list`, `_render_multi_profile_list_with_menu`, `_render_multi_profile_list_with_resume`) for multi-profile tree rendering with colored profile header nodes
- Added `_handle_key_multi()` for multi-profile navigation with `tmux switch-client` on cross-profile project/session selection
- Added `_rekey_new_window()` to prefix bare window keys with profile name after session launch
- Added `_rebuild_active_windows_multi()`, `_poll_multi_mode()`, `_prune_dead_windows_multi()`, `_resolve_session_labels_multi()` for multi-mode lifecycle
- Updated `run_sidebar()` to accept `all_profiles` keyword arg; connects to all profile tmux sessions

### Task 2: CLI --all flag and launcher launch_all_profiles() (cli.py, launcher.py)

- `_sidebar_cmd` now accepts `--all` flag; `profile_name` becomes optional when `--all` is set
- Added `launch_all_profiles()` function: creates one iTerm2 window, starts all tmux sessions, runs `hq _sidebar --all` in left pane
- Added `_create_all_profiles_window()` async helper for multi-profile iTerm2 window setup
- Updated `launch_picker()` to show "0. Launch all profiles" option when 2+ profiles exist

### Task 3: Tests (test_sidebar.py)

10 new tests covering multi-profile flat items, rendering, navigation, and key handling:
- Flat item structure for two profiles with/without sessions
- Empty profile gets header + add_project rows
- Both profile names visible in multi-mode output
- Cursor positioning on second profile's project
- j/k navigation across profile boundaries
- Enter on project sets active_profile_index and enters PROJECT_MENU
- Profile header Enter is no-op
- Cross-profile footer absent in multi-mode
- Profile-prefixed window keys prevent name collision

## Deviations from Plan

None - plan executed exactly as written.

## Known Stubs

None - all features are fully wired.

## Self-Check: PASSED

All 4 modified files exist. All 3 task commits verified (951d6d4, 4172df8, ff507ed). 98 tests pass (88 existing + 10 new).
