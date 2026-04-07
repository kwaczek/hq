---
phase: 04-status-monitoring
plan: "01"
subsystem: status-monitoring
tags: [status, polling, sidebar, badges, psutil, libtmux]
dependency_graph:
  requires: [sidebar.py, state.py, launcher.py]
  provides: [status.py, StatusPoller, AgentStatus, BADGE, get_other_profile_summaries]
  affects: [sidebar.py run_sidebar loop, session node rendering, profile header, cross-profile footer]
tech_stack:
  added: []
  patterns:
    - StatusPoller dataclass with PID cache and event file polling
    - select.select() non-blocking keyboard loop replacing readchar.readkey()
    - psutil child process tree walking for PID resolution
    - Rich Text.from_markup for cross-profile footer lines
key_files:
  created:
    - src/hq/status.py
    - tests/test_status.py
  modified:
    - src/hq/sidebar.py
    - tests/test_sidebar.py
decisions:
  - Poll ~/.claude-control/events/ every 2s via select.select() timer in run_sidebar() loop — no new threads, no filesystem watchers (D-01)
  - StatusPoller._pid_cache avoids full process tree walk on every poll tick (T-04-03)
  - Malformed event JSON returns WORKING rather than crashing (T-04-01 threat mitigated)
  - Non-integer event filenames skipped silently in cleanup_stale() (T-04-02 threat mitigated)
  - Cross-profile footer only renders when other hq-* sessions exist; exceptions return empty list (T-04-06)
metrics:
  duration: "~4 minutes"
  completed: "2026-04-07"
  tasks_completed: 2
  files_changed: 4
---

# Phase 4 Plan 1: Status Polling Engine and Sidebar Badge Integration Summary

**One-liner:** Event-file polling engine with 4-state AgentStatus, PID cache, and live badge rendering replacing the static green dot in the sidebar.

## What Was Built

### Task 1: status.py module (TDD)

New module `src/hq/status.py` providing:

- `AgentStatus` enum: WORKING, IDLE, OFFLINE, ERRORED — derived from `~/.claude-control/events/{PID}.json` content and PID liveness
- `BADGE` dict: Rich markup strings for all 4 states (`[green]●[/green]`, `[yellow]○[/yellow]`, `[red]✘[/red]`, `[dim]◌[/dim]`)
- `_EVENT_TO_STATUS` dict mapping 3 known hook events; unknown events default to WORKING
- `EVENTS_DIR` constant: `~/.claude-control/events/`
- `_find_claude_child(shell_pid)`: walks psutil process tree to find Claude's PID from a tmux pane's shell PID
- `StatusPoller` dataclass:
  - `cleanup_stale()`: removes event files for dead PIDs on startup; skips non-integer filenames
  - `poll(active_windows, tmux_session)`: returns `{window_name: AgentStatus}` for all active windows
  - `_resolve_claude_pid(window_name, tmux_session)`: resolves Claude PID with caching and dead-PID eviction
  - `_read_status(claude_pid)`: derives state from event file + PID liveness; handles malformed JSON
- `get_other_profile_summaries(own_profile_name)`: scans `hq-*` tmux sessions, aggregates agent state counts per foreign profile; wraps all libtmux calls in try/except

### Task 2: sidebar.py integration

Five coordinated changes to `src/hq/sidebar.py`:

1. **Import** `AgentStatus, BADGE, StatusPoller, get_other_profile_summaries` from `hq.status`; add `import select, sys`
2. **SidebarState**: new `agent_statuses: dict[str, AgentStatus]` field (default empty dict)
3. **Session node badges**: replaced static `[green]◎[/green]` with `BADGE[state.agent_statuses.get(wname, AgentStatus.OFFLINE)]`
4. **Profile header**: new `_build_status_summary()` helper returns `  (N: M● P○)` when sessions are active; appended to Tree header
5. **Cross-profile footer**: scans `get_other_profile_summaries()` and renders `─────────────────` separator + per-profile lines with dominant badge and count string; Layout grows a third section when other profiles exist
6. **Non-blocking keyboard loop**: replaced `readchar.readkey()` (blocking) with `select.select([stdin], [], [], 0.1)` 100ms timeout; polls event files every 2 seconds via `time.monotonic()` timer

## Commits

| Hash | Message |
|------|---------|
| `96fb77b` | test(04-01): add failing tests for status.py module |
| `6d07de2` | feat(04-01): create status.py with StatusPoller, AgentStatus, and cross-profile scanning |
| `b792e87` | feat(04-01): integrate status badges, header counts, cross-profile footer, non-blocking loop |

## Test Results

- `tests/test_status.py`: 30 tests, all pass
- `tests/test_sidebar.py`: 42 tests, all pass (30 existing + 12 new Phase 4 tests)
- Full suite: 250/250 pass, no regressions

## Threat Mitigations Applied

| Threat | Applied |
|--------|---------|
| T-04-01 Tampering (malformed event JSON) | `json.loads()` wrapped in try/except JSONDecodeError; returns WORKING |
| T-04-02 Tampering (non-integer filenames) | `int(path.stem)` wrapped in try/except ValueError; skipped silently |
| T-04-03 DoS (process tree walk every 2s) | `_pid_cache` caches Claude PIDs; only walks tree on cache miss or dead PID |
| T-04-06 Tampering (cross-profile libtmux) | entire `get_other_profile_summaries()` wrapped in try/except returning `[]` |

## Deviations from Plan

None — plan executed exactly as written. All 5 sidebar changes, all acceptance criteria, and all 30+ test functions implemented as specified.

## Known Stubs

None. All status data flows from real event files and live psutil/libtmux queries. No hardcoded placeholders.

## Threat Flags

No new network endpoints, auth paths, file access patterns, or schema changes beyond those in the plan's threat model.

## Self-Check

Files verified:

- FOUND: src/hq/status.py
- FOUND: tests/test_status.py
- FOUND: src/hq/sidebar.py
- FOUND: tests/test_sidebar.py

Commits verified:

- FOUND: 96fb77b (test(04-01): add failing tests for status.py module)
- FOUND: 6d07de2 (feat(04-01): create status.py with StatusPoller, AgentStatus, and cross-profile scanning)
- FOUND: b792e87 (feat(04-01): integrate status badges, header counts, cross-profile footer, non-blocking loop)

## Self-Check: PASSED
