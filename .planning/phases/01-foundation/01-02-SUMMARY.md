---
phase: 01-foundation
plan: "02"
subsystem: cli
tags: [psutil, rich, typer, asyncio, doctor, preconditions, subprocess]

# Dependency graph
requires:
  - phase: 01-01
    provides: "Typer app scaffold and entry point in cli.py that this plan extends"
provides:
  - "hq doctor command with four precondition checks: iTerm2 running, API socket, tmux, Python deps"
  - "CheckResult dataclass and run_doctor() public API in src/hq/doctor.py"
  - "12 unit + integration tests for all check functions and CLI exit codes"
affects: [future-phases-that-use-iTerm2-api, any-plan-that-adds-cli-subcommands]

# Tech tracking
tech-stack:
  added: [psutil (process_iter), asyncio.open_unix_connection, importlib.metadata]
  patterns:
    - "Unix socket probe for iTerm2 API check (never import iterm2 library in diagnostic code)"
    - "Deferred import inside CLI command function to keep startup fast"
    - "TDD: write failing tests first, then implement, then verify full suite passes"

key-files:
  created:
    - src/hq/doctor.py
    - tests/test_doctor.py
  modified:
    - src/hq/cli.py

key-decisions:
  - "Unix socket probe at ~/Library/Application Support/iTerm2/private/socket instead of iterm2 library — avoids sys.exit(1) on connection failure"
  - "Deferred import of run_doctor inside doctor() CLI command — psutil import is heavy, keeps hq startup fast"
  - "5-second timeout on tmux subprocess, 2-second timeout on socket probe — prevents hanging on slow systems"

patterns-established:
  - "CheckResult dataclass pattern: name (str), ok (bool), hint (str | None) — every check returns this"
  - "Rich markup prefix pattern: [green]OK [/green] / [red]FAIL[/red] for consistent check output"
  - "CLI exit code pattern: typer.Exit(code=0 if all_ok else 1) — binary exit codes for scripting"

requirements-completed:
  - SETUP-01

# Metrics
duration: 15min
completed: "2026-04-07"
---

# Phase 01 Plan 02: Doctor Command Summary

**`hq doctor` command with psutil/socket/subprocess/importlib checks, Rich OK/FAIL output, binary exit codes, and 12 passing mocked tests**

## Performance

- **Duration:** 15 min
- **Started:** 2026-04-07T08:56:00Z
- **Completed:** 2026-04-07T09:11:00Z
- **Tasks:** 2 (TDD: RED then GREEN)
- **Files modified:** 3 (created 2, modified 1)

## Accomplishments

- Implemented `hq doctor` with four precondition checks: iTerm2 running (psutil), API enabled (unix socket probe), tmux installed (subprocess), Python dependencies (importlib.metadata)
- Each failed check provides an actionable fix hint; Rich-formatted colored OK/FAIL output per check
- Binary exit codes: 0 when all pass, 1 when any fail — scriptable by CI or other tools
- 12 tests covering all check functions (both pass and fail paths) and CLI exit codes using unittest.mock
- Full test suite (config + doctor = 23 tests) passes; `hq --help` lists the doctor command

## Task Commits

Each task was committed atomically:

1. **Task 1: Doctor module with all four precondition checks** - `bd4f115` (feat)
2. **Task 2: Doctor tests with mocked external dependencies** - `5aaa682` (test)

_Note: TDD — tests written in RED phase (import error confirmed), then implementation in GREEN phase._

## Files Created/Modified

- `src/hq/doctor.py` — CheckResult dataclass, four check functions, run_doctor() with Rich output
- `src/hq/cli.py` — Added `doctor` subcommand with deferred import and typer.Exit(code=...)
- `tests/test_doctor.py` — 12 tests: 2 per check function (pass/fail) + run_doctor + CLI exit codes

## Decisions Made

- Used direct unix socket probe (`asyncio.open_unix_connection`) instead of `iterm2.run_until_complete()` — the iterm2 library calls `sys.exit(1)` on connection failure which cannot be caught in a diagnostic command
- Deferred import of `run_doctor` inside the CLI command function — psutil import is non-trivial weight at startup
- 2-second timeout on socket probe, 5-second timeout on tmux subprocess — prevents the doctor command from hanging

## Deviations from Plan

None — plan executed exactly as written. Tests adapted slightly: replaced the complex `asyncio.wait_for` mock pattern from the plan with a simpler `OSError` side-effect test (`test_socket_oserror`) that covers the same failure path cleanly without mock complexity.

## Issues Encountered

None.

## User Setup Required

None — no external service configuration required.

## Next Phase Readiness

- Phase 1 complete: project scaffold (pyproject.toml, src layout, entry point) + config system (models, load/save/ensure) + doctor command all ship as a working `pip install`-able CLI
- Next phases can rely on `from hq.doctor import CheckResult` and the established CLI subcommand pattern
- No blockers

---
*Phase: 01-foundation*
*Completed: 2026-04-07*
