---
phase: quick-260408-fjw
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - src/hq/sidebar.py
  - tests/test_sidebar.py
autonomous: true
must_haves:
  truths:
    - "OFFLINE/ERRORED sessions disappear from sidebar ~30 seconds after agent dies"
    - "Sessions that recover to WORKING/IDLE before 30s remain visible"
    - "Both single-mode and multi-mode pruning work identically"
    - "Session labels are persisted after pruning removes windows"
  artifacts:
    - path: "src/hq/sidebar.py"
      provides: "dead_since tracking in SidebarState, _prune_dead_agents, _prune_dead_agents_multi"
      contains: "DEAD_SESSION_TIMEOUT"
    - path: "tests/test_sidebar.py"
      provides: "Tests for dead agent pruning"
  key_links:
    - from: "_prune_dead_agents"
      to: "poll cycle in run_sidebar"
      via: "called after poller.poll() returns"
    - from: "_prune_dead_agents_multi"
      to: "_poll_multi_mode"
      via: "called after merged_statuses built"
---

<objective>
Auto-remove dead sessions (OFFLINE/ERRORED) from the sidebar after a 30-second grace period.

Purpose: Dead sessions clutter the sidebar. Users want them cleaned up automatically, but with a delay so brief disconnects don't cause flicker.

Output: Modified sidebar.py with dead-agent tracking and pruning; tests covering the timing logic.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@src/hq/sidebar.py
@src/hq/status.py
@tests/test_sidebar.py
</context>

<interfaces>
<!-- Key types and contracts the executor needs -->

From src/hq/sidebar.py:
```python
@dataclass
class SidebarState:
    active_windows: dict[str, str]       # window_name -> project_name
    agent_statuses: dict[str, AgentStatus]  # window_name -> AgentStatus
    session_labels: dict[str, str]       # window_name -> display label
    manual_labels: set[str]              # window names with manually set labels
    multi_mode: bool                     # True when showing all profiles
    tmux_sessions: dict[str, object]     # profile_name -> libtmux Session
```

From src/hq/status.py:
```python
class AgentStatus(Enum):
    WORKING = "working"
    IDLE = "idle"
    OFFLINE = "offline"
    ERRORED = "errored"
```

Existing functions to understand:
- `_prune_dead_windows(state, tmux_session)` — removes windows when tmux window itself is gone (line 1419-1436)
- `_prune_dead_windows_multi(state, profile, tmux_session)` — multi-mode variant (line 1731-1753)
- `save_session_labels(state.session_labels)` — imported from `hq.naming`, persists labels to disk

Poll cycle (line 1656-1664):
```python
if now - last_poll >= POLL_INTERVAL:
    if state.multi_mode:
        _poll_multi_mode(state, all_profiles, poller)
    else:
        state.agent_statuses = poller.poll(state.active_windows, tmux_session)
    collect_ai_names(state)
    last_poll = now
```
</interfaces>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: Add dead_since tracking and _prune_dead_agents functions</name>
  <files>src/hq/sidebar.py</files>
  <behavior>
    - Test: OFFLINE window tracked for >30s is removed from active_windows, session_labels, manual_labels, agent_statuses, and dead_since
    - Test: ERRORED window tracked for >30s is removed similarly
    - Test: OFFLINE window tracked for <30s remains in all dicts
    - Test: Window that transitions from OFFLINE back to WORKING is removed from dead_since but kept in active_windows
    - Test: Window that transitions from OFFLINE back to IDLE is removed from dead_since but kept in active_windows
    - Test: Multiple dead windows — only those past 30s are removed
    - Test: _prune_dead_agents_multi handles prefixed keys correctly (e.g., "profile1/window1")
    - Test: Pruning triggers save_session_labels when windows are removed
    - Test: Pruning kills the tmux window via tmux_session.windows.filter(window_name=...).kill_window()
  </behavior>
  <action>
1. Add `DEAD_SESSION_TIMEOUT = 30.0` constant near the top of sidebar.py (near POLL_INTERVAL).

2. Add `dead_since: dict[str, float] = field(default_factory=dict)` to `SidebarState` dataclass — maps window_name (or prefixed key in multi-mode) to `time.monotonic()` timestamp when it first appeared as OFFLINE or ERRORED.

3. Create `_prune_dead_agents(state: SidebarState, tmux_session: object | None) -> None`:
   - If tmux_session is None, return early.
   - Get current time via `time.monotonic()`.
   - Build list `to_remove` for windows past timeout.
   - Iterate `state.agent_statuses.items()`:
     - If status is OFFLINE or ERRORED:
       - If window_name not in `state.dead_since`: add it with current time.
       - Elif `now - state.dead_since[window_name] >= DEAD_SESSION_TIMEOUT`: append to `to_remove`.
     - Else (WORKING/IDLE): pop from `state.dead_since` if present (session recovered).
   - For each window_name in `to_remove`:
     - Try to kill the tmux window: `matches = tmux_session.windows.filter(window_name=window_name)`, if matches: `matches[0].kill_window()`.
     - Remove from `state.active_windows`, `state.agent_statuses`, `state.session_labels` (use `.pop(key, None)`), `state.manual_labels` (use `.discard(key)`), `state.dead_since`.
   - If `to_remove` is non-empty: call `save_session_labels(state.session_labels)`.

4. Create `_prune_dead_agents_multi(state: SidebarState, profile_name: str, tmux_session: object | None) -> None`:
   - Same logic as above but operates on prefixed keys `{profile_name}/{bare_window_name}`.
   - Only considers keys in `state.agent_statuses` that start with `{profile_name}/`.
   - When killing the tmux window, strips the prefix to get the bare window name for `tmux_session.windows.filter(window_name=bare_name)`.

5. Wire into single-mode poll cycle (line ~1662, after `state.agent_statuses = poller.poll(...)`):
   Add: `_prune_dead_agents(state, tmux_session)` immediately after the status poll assignment.

6. Wire into `_poll_multi_mode()` (line ~1728, after `state.agent_statuses = merged_statuses`):
   Add a loop over all profiles calling `_prune_dead_agents_multi(state, prof.name, state.tmux_sessions.get(prof.name))` after the merged_statuses assignment.

Note: The existing `_prune_dead_windows` handles the case where tmux windows are completely gone. The new `_prune_dead_agents` handles the case where tmux windows still exist but the agent process inside them has died.
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sidebar.py -x -q -k "prune_dead_agent" 2>&1 | tail -20</automated>
  </verify>
  <done>
    - DEAD_SESSION_TIMEOUT = 30.0 constant exists
    - SidebarState has dead_since field
    - _prune_dead_agents function handles single-mode: tracks onset time, removes after 30s, clears on recovery
    - _prune_dead_agents_multi function handles multi-mode with prefixed keys
    - Both functions kill the tmux window and call save_session_labels on removal
    - Poll cycle calls _prune_dead_agents after each poll
    - _poll_multi_mode calls _prune_dead_agents_multi after building merged statuses
    - All 9+ tests pass covering timeout, recovery, multi-mode, and save behavior
  </done>
</task>

</tasks>

<verification>
- `python -m pytest tests/test_sidebar.py -x -q` — all existing + new tests pass
- `python -m ruff check src/hq/sidebar.py` — no lint errors
</verification>

<success_criteria>
- Dead sessions (OFFLINE/ERRORED) are automatically removed from the sidebar after 30 seconds
- Sessions that recover before 30 seconds remain visible
- Works in both single-profile and multi-profile mode
- Existing tests continue to pass
</success_criteria>

<output>
After completion, create `.planning/quick/260408-fjw-auto-remove-dead-sessions-from-sidebar-a/260408-fjw-SUMMARY.md`
</output>
