# Quick Task 260408-fjw: Auto-remove dead sessions from sidebar after 30s delay

## Summary

Added automatic cleanup of dead sessions (OFFLINE/ERRORED) from the sidebar after a 30-second grace period. Sessions that recover before the timeout remain visible.

## Changes

- **`src/hq/sidebar.py`**: Added `DEAD_SESSION_TIMEOUT = 30.0` constant, `dead_since` dict to `SidebarState`, `_prune_dead_agents()` for single-mode, `_prune_dead_agents_multi()` for multi-mode. Wired into poll cycle after status polling.
- **`tests/test_sidebar.py`**: 10 new tests covering timeout removal, recovery detection, multi-mode prefixed keys, tmux window kill, and onset tracking.

## Commits

| Hash | Message |
|------|---------|
| 8dfa695 | test(quick-260408-fjw): add failing tests for dead agent pruning |
| a74bd3d | feat(quick-260408-fjw): auto-remove dead sessions from sidebar after 30s |
