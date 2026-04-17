---
phase: quick-260417-c3r
plan: 01
subsystem: sidebar
tags: [bug, sessions, sidebar, prune, grace-period]
dependency_graph:
  requires: [AgentStatus enum (OFFLINE/ERRORED), state.dead_since shared by _prune_dead_windows and _prune_dead_agents]
  provides: [agent-death grace anchor survives poll cycles]
  affects: [dead session countdown UI, auto-removal of OFFLINE/ERRORED sessions]
tech_stack:
  added: []
  patterns: [status-aware conditional cleanup]
key_files:
  created:
    - .planning/quick/260417-c3r-fix-bug-28-dead-sessions-stuck-in-grace-/260417-c3r-SUMMARY.md
  modified:
    - src/hq/sidebar.py
    - tests/test_sidebar.py
    - .planning/BACKLOG.yaml
decisions:
  - "Keep the two prune functions separate but make _prune_dead_windows status-aware so it no longer clobbers anchors set by _prune_dead_agents"
metrics:
  duration: "~3m"
  completed: "2026-04-17"
  tasks: 1
  files: 3
requirements: [BUG-28]
---

# Quick 260417-c3r: Fix bug #28 — dead sessions stuck in grace period Summary

One-liner: Made `_prune_dead_windows` (and `_prune_dead_windows_multi`) skip the `dead_since` clear branch when the agent is OFFLINE/ERRORED, so the agent-death anchor set by `_prune_dead_agents` survives across poll cycles and the 30s countdown can actually tick down.

## Root Cause

The sidebar main loop runs every 2s in this order:

1. `_prune_dead_windows(state, tmux)` — handles tmux-window-vanished case
2. `poller.poll(...)` — refreshes `state.agent_statuses`
3. `_prune_dead_agents(state, tmux)` — handles agent-died-but-window-alive case

Both share `state.dead_since`. On every cycle, `_prune_dead_windows` saw the tmux window was still alive (because the agent process died but tmux window didn't) and unconditionally ran `del state.dead_since[wname]`, wiping the anchor `_prune_dead_agents` had just set. `_prune_dead_agents` then re-set the anchor to `now`, so the countdown was permanently stuck at ~28s/29s and `DEAD_SESSION_TIMEOUT (30s)` was never reached.

## Fix

Guard the "window alive" branch in both prune-windows functions with a status check. Only clear the anchor when the agent is NOT in OFFLINE/ERRORED — i.e., only when the anchor was set because the tmux window had vanished (the legitimate "revive from vanish" path).

```python
else:
    if wname in state.dead_since:
        agent_status = state.agent_statuses.get(wname)
        if agent_status not in (AgentStatus.OFFLINE, AgentStatus.ERRORED):
            del state.dead_since[wname]
```

Same pattern applied to `_prune_dead_windows_multi` with `wkey` lookups.

## Tests Added (Regression)

Four new tests in `tests/test_sidebar.py`:

1. `test_prune_dead_windows_preserves_offline_agent_anchor` — anchor survives when agent is OFFLINE and window is alive.
2. `test_prune_dead_windows_preserves_errored_agent_anchor` — same for ERRORED.
3. `test_prune_dead_windows_clears_anchor_when_agent_alive` — the healthy-revive path still works (WORKING status clears anchor).
4. `TestPruneDeadWindowsMulti::test_multi_preserves_offline_agent_anchor` — multi-mode equivalent of #1.

## Test Results

Full sidebar suite green: **`229 passed in 12.11s`**

No regressions — existing `test_prune_dead_windows_revives_returned_window` (no agent_statuses → `.get()` returns None → not in OFFLINE/ERRORED → anchor still cleared) and the entire `TestPruneDeadAgentsMulti` cluster still pass.

## Deviations from Plan

None — plan executed exactly as written (TDD RED → fix → GREEN → BACKLOG update → atomic commit).

## Commit

- `def6e9c` — `fix: preserve agent-dead grace period in _prune_dead_windows (closes #28)` — 3 files, +570 / -3.

## Self-Check: PASSED

- FOUND: src/hq/sidebar.py (modified, contains status-aware clear in both prune functions)
- FOUND: tests/test_sidebar.py (4 new regression tests, all passing)
- FOUND: .planning/BACKLOG.yaml (issue #28 marked completed 2026-04-17, batch #18 history entry appended, no other issues touched)
- FOUND: commit def6e9c
