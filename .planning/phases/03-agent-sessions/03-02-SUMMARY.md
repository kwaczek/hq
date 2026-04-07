---
phase: 03-agent-sessions
plan: "02"
subsystem: ui
tags: [sidebar, state-machine, libtmux, rich, readchar, tui, tmux]

# Dependency graph
requires:
  - phase: 03-agent-sessions/03-01
    provides: SessionInfo dataclass, list_sessions, format_session_entry, build_agent_command, Agent model
dependency_graph:
  requires:
    - "03-01: SessionInfo, list_sessions, format_session_entry, build_agent_command"
  provides:
    - SidebarMode enum (PROJECT_LIST, PROJECT_MENU, RESUME_LIST)
    - SidebarState dataclass with mode + selection indices + session cache + active_windows
    - render_sidebar dispatching to 3 mode-specific renderers
    - handle_key pure testable state machine keyboard handler
    - Agent launch via tmux new_window + send_keys
    - Session resume via claude --resume in new tmux window
    - Right-panel switching via window.select() (D-11)
    - Active window rebuild on startup for reattach (D-14)
    - Help footer updated to include Esc  back (UI-SPEC)
  affects:
    - src/hq/sidebar.py
    - tests/test_sidebar.py

# Tech tracking
tech-stack:
  added: []
  patterns:
    - State machine with SidebarMode enum and SidebarState dataclass replacing ad-hoc selected int
    - handle_key extracted as pure function for testability (no Live loop dependency)
    - Flat item list (project + session nodes interleaved) for unified cursor navigation
    - T-03-06 mitigation: list_sessions called only on explicit Resume selection, cached in state.sessions
    - Lazy libtmux.Server() with retry loop (Pitfall 1 mitigation)
    - __hq_welcome__ sentinel window exclusion from session tree (Pitfall 5 mitigation)
    - Legacy int backward compat in render_sidebar for seamless existing test support

key-files:
  created: []
  modified:
    - src/hq/sidebar.py
    - tests/test_sidebar.py

key-decisions:
  - "handle_key extracted as pure function so state machine transitions are fully testable without mocking the Live loop"
  - "render_sidebar accepts SidebarState | int — int backward compat avoids breaking the existing 17 tests"
  - "list_sessions called only on explicit Resume selection (not on every render cycle) per T-03-06 DoS mitigation"
  - "Flat item list built from (project, session) tuples for unified project_index cursor across mixed types"
  - "Session launch errors silently caught (try/except) so tmux unavailability doesn't crash the sidebar"

patterns-established:
  - "Pattern: SidebarState dataclass — add fields here when Phase 4 adds status badges (no structural rework needed)"
  - "Pattern: handle_key signature — tmux_session=None means no side effects (testable); pass real session for production"
  - "Pattern: active_windows dict[window_name, project_name] — encodes project ownership for session tree and reattach rebuild"

requirements-completed: [SESS-01, SESS-02, SESS-03, SESS-05]

# Metrics
duration: 40min
completed: 2026-04-07
---

# Phase 03 Plan 02: Sidebar State Machine Summary

**SidebarMode/SidebarState state machine replacing flat selected-int, with inline menus, JSONL-sourced resume list, agent launch via libtmux new_window, and right-panel switching via window.select()**

## Performance

- **Duration:** ~40 min
- **Started:** 2026-04-07T13:00:00Z
- **Completed:** 2026-04-07T13:40:16Z
- **Tasks:** 1 of 1
- **Files modified:** 2

## Accomplishments

- Rewrote `src/hq/sidebar.py` with a full 3-mode state machine (PROJECT_LIST, PROJECT_MENU, RESUME_LIST) driven by `SidebarState` dataclass
- Extracted `handle_key()` as a pure testable function decoupled from the `Live` loop — enables all state machine tests without terminal mocking
- Added 13 new tests covering all 3 render modes, all state transitions (Enter/Esc/j/k), session nodes, empty resume list, and agent launch without tmux

## Task Commits

1. **Task 1: Sidebar state machine and multi-level rendering** - `8ae7138` (feat)

## Files Created/Modified

- `src/hq/sidebar.py` — Rewritten with SidebarMode enum, SidebarState dataclass, 3 render modes, handle_key, _rebuild_active_windows, _launch_new_session, _launch_resume_session
- `tests/test_sidebar.py` — Extended with 13 new Phase 3 tests; all 17 original tests updated to remain passing

## Decisions Made

1. **handle_key as pure function** — Separating key handling from the `Live` loop makes state transitions unit-testable without any terminal or tmux mocking. `tmux_session=None` disables side effects cleanly.
2. **Legacy int compat in render_sidebar** — `render_sidebar(profile, int)` wraps to `SidebarState(project_index=int)`. Keeps the 17 existing tests passing with zero changes to their assertions.
3. **list_sessions on explicit Resume only** — T-03-06 requires JSONL I/O not to block the Live render loop. Sessions are fetched once when "Resume session" is selected, then cached in `state.sessions[project_name]`.
4. **Flat item list for PROJECT_LIST navigation** — `_build_flat_items()` returns `[("project", idx), ("session", wname), ...]` interleaved. `state.project_index` indexes this flat list, so j/k work uniformly across project rows and session nodes.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed _render_to_str helper signature in tests**
- **Found during:** Task 1 first test run
- **Issue:** Existing tests called `_render_to_str(profile, selected=1)` as a keyword arg; new helper signature accepted positional `state` but not `selected=` keyword
- **Fix:** Updated helper to accept `selected: int | None = None` keyword arg alongside positional `state`, dispatching correctly for both call patterns
- **Files modified:** `tests/test_sidebar.py`
- **Verification:** All 30 sidebar tests pass
- **Committed in:** 8ae7138 (same task commit)

**2. [Rule 1 - Bug] Fixed render_sidebar call in orange color test**
- **Found during:** Task 1 second test run
- **Issue:** `test_render_sidebar_orange_color_in_markup` called `render_sidebar(profile, selected=0)` as keyword — `render_sidebar` doesn't accept `selected` as keyword arg
- **Fix:** Changed to `render_sidebar(profile, 0)` positional call
- **Files modified:** `tests/test_sidebar.py`
- **Verification:** Test passes
- **Committed in:** 8ae7138 (same task commit)

---

**Total deviations:** 2 auto-fixed (both Rule 1 - bug in test helper backward compat)
**Impact on plan:** Minor test helper fixes required by the legacy keyword-arg calling convention. No scope changes.

## Issues Encountered

None beyond the two auto-fixed backward compat bugs in test helper signatures.

## Known Stubs

None — all functions fully implemented. `handle_key` executes real tmux operations when `tmux_session` is provided; `_rebuild_active_windows` restores full session state from existing windows.

## Threat Flags

None — no new network endpoints, auth paths, or file access patterns beyond `~/.claude/projects/` (already in threat model) and tmux socket (already in threat model via libtmux).

## Threat Mitigations Applied

| Threat ID | Mitigation Applied |
|-----------|-------------------|
| T-03-05 | Accepted — agent command from user's own config.yaml; no untrusted input |
| T-03-06 | `list_sessions()` called only on explicit "Resume session" selection, result cached in `state.sessions[project_name]`; never called during render cycle |
| T-03-07 | Accepted — libtmux operations run as same user; no privilege boundary |

## Next Phase Readiness

- Sidebar state machine is complete and extensible — Phase 4 status badges can be added by extending `SidebarState` with a `window_status: dict[str, str]` field and updating `_render_project_list` without structural changes
- `active_windows` dict provides the bridge from window names to project names that Phase 4 status polling will need
- All SESS-01, SESS-02, SESS-03, SESS-05 requirements implemented

## Self-Check: PASSED

Files modified:
- FOUND: src/hq/sidebar.py
- FOUND: tests/test_sidebar.py

Commits:
- FOUND: 8ae7138 (feat(03-02): sidebar state machine...)

All 167 tests pass. No lint errors.

---
*Phase: 03-agent-sessions*
*Completed: 2026-04-07*
