---
phase: 02-profiles-sidebar
plan: "02"
subsystem: sidebar
tags: [rich, tui, keyboard-navigation, readchar, sidebar]
dependency_graph:
  requires: [02-01]
  provides: [sidebar-rendering, sidebar-cli-command]
  affects: [src/hq/sidebar.py, src/hq/cli.py]
tech_stack:
  added: [readchar]
  patterns: [Rich-Live-screen-mode, Rich-Tree-Panel-Layout, Typer-hidden-command]
key_files:
  created:
    - src/hq/sidebar.py
    - tests/test_sidebar.py
  modified:
    - src/hq/cli.py
decisions:
  - "Help footer rendered as permanent dim footer (not toggle overlay) to avoid layout shift — per UI-SPEC Claude's discretion"
  - "Live(screen=True) used for alternate screen buffer — ensures clean terminal restore on exit per RESEARCH Pitfall 2"
  - "Navigation clamps at bounds without wrapping — matches UI-SPEC j/k contract exactly"
metrics:
  duration: "~2 minutes"
  completed: "2026-04-07"
  tasks_completed: 2
  files_created: 2
  files_modified: 1
---

# Phase 2 Plan 02: Sidebar Rendering and Navigation Summary

**One-liner:** Rich TUI sidebar with colored dot profile header, project tree navigation via readchar, and hidden `hq _sidebar` CLI command for launcher invocation.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Sidebar rendering and keyboard navigation loop | 3d12607 | src/hq/sidebar.py, tests/test_sidebar.py |
| 2 | Hidden _sidebar command in CLI | 0bc6caf | src/hq/cli.py |

## What Was Built

### Task 1 — sidebar.py

- `RICH_COLOR_MAP` dict mapping `"orange"` to `"rgb(255,165,0)"` (Rich has no named orange)
- `rich_color(color)` — maps profile color name to Rich markup color string
- `render_sidebar(profile, selected)` — renders a `Layout` with:
  - `Tree` rooted at `[bold {color}]● {profile.name}[/]` (profile header per UI-SPEC)
  - Per-project rows: `[bold]> {name}[/bold]` for selected, `  {name}` for unselected
  - Empty state: `(no projects)` + `Run: hq project add {PROFILE} <name>` (per D-13)
  - Permanent help footer: `j/k  navigate   Enter  select   q  quit   ?  help` (dim)
  - Sidebar wrapped in `Panel(border_style="dim")`
- `run_sidebar(profile)` — keyboard input loop using `Live(screen=True, refresh_per_second=10)`:
  - `j` / DOWN: move selection down, clamped at last item
  - `k` / UP: move selection up, clamped at first item
  - `Enter` (`\r`): no-op in Phase 2
  - `q`: clean break from loop (alternate screen restored by Live context manager)

### Task 2 — cli.py

- Added `Console` instance at module level
- Registered `@app.command("_sidebar", hidden=True)` — callable as `hq _sidebar PROFILE`
- Command loads config, finds profile by name, calls `run_sidebar(profile)`
- Exits with code 1 and red error message if profile not found
- Invisible in `hq --help` output (hidden=True)

## Test Coverage

17 tests in `tests/test_sidebar.py`:
- `rich_color` mapping (orange -> rgb, passthrough for named colors)
- Profile header contains `● TESTPROF`
- Selected project has `>` cursor prefix
- Unselected projects render in correct order
- Help footer contains `j/k navigate`, `Enter select`, `q quit`
- Empty state: `(no projects)` and `hq project add`
- Empty state includes profile name in hint
- Orange color renders without error
- Navigation clamp: j at last stays at last, k at first stays at 0
- Navigation: move down by 1, move up by 1
- Empty profile navigation bounds (no crash)

All 98 project tests pass (17 new + 81 pre-existing).

## Verification Results

1. `uv run pytest tests/test_sidebar.py -x` — PASS (17/17)
2. `uv run hq --help | grep _sidebar` — no output (hidden confirmed)
3. `uv run hq _sidebar --help` — exits 0, shows command with PROFILE_NAME argument
4. `uv run pytest tests/ -x` — PASS (98/98, no regressions)

## Deviations from Plan

None — plan executed exactly as written.

## Known Stubs

None — `run_sidebar` is fully wired. Enter key (`\r`) is intentionally a no-op in Phase 2 per UI-SPEC ("Phase 2: no-op — no sessions yet"). This is documented behavior, not a stub.

## Threat Surface Scan

No new threat surfaces beyond the plan's threat model:
- T-02-06 (readchar input): accepted — single-user local terminal
- T-02-07 (render_sidebar data): accepted — only local config data displayed
- T-02-08 (run_sidebar loop): mitigated — `Live(screen=True)` restores terminal on exit; `q` exits cleanly

## Self-Check: PASSED

- FOUND: src/hq/sidebar.py
- FOUND: tests/test_sidebar.py
- FOUND: src/hq/cli.py (modified)
- FOUND: commit 3d12607 (Task 1)
- FOUND: commit 0bc6caf (Task 2)
