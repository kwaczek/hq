---
phase: quick-260611-em5
plan: "01"
subsystem: config
tags: [bug-fix, config, error-handling, tui-resilience]
dependency_graph:
  requires: []
  provides: [ConfigError, load_config_or_exit]
  affects: [sidebar-resilience, cli-exit-codes]
tech_stack:
  added: []
  patterns: [exception-boundary, tdd-red-green]
key_files:
  created: []
  modified:
    - src/hq/config.py
    - src/hq/cli.py
    - src/hq/inspector.py
    - src/hq/profile_cli.py
    - src/hq/project_cli.py
    - src/hq/launcher.py
    - tests/test_config.py
    - tests/test_inspector.py
    - tests/test_launcher.py
decisions:
  - "load_config raises ConfigError (Exception subclass) — never SystemExit — so sidebar except Exception guards catch it"
  - "load_config_or_exit is the CLI boundary: it converts ConfigError to SystemExit(1) at process entry points only"
  - "sidebar.py left untouched — 10 bare load_config() calls already wrapped in except Exception, now correctly handle ConfigError"
metrics:
  duration: "~4 minutes"
  completed: "2026-06-11"
  tasks_completed: 3
  files_modified: 9
---

# Phase quick-260611-em5 Plan 01: Fix Bug #38 — ConfigError instead of SystemExit Summary

**One-liner:** Replace `SystemExit` in `load_config` with `ConfigError(Exception)` so sidebar `except Exception` guards catch config failures without TUI death, and add `load_config_or_exit` for clean code-1 exits at CLI boundaries.

## What Was Built

Bug #38: `load_config` raised `SystemExit` on invalid configs. `SystemExit` is a `BaseException`, not an `Exception`, so the 10 sidebar call sites guarded with `except Exception` did not catch it — editing the config to be invalid while a sidebar was running killed the TUI on the next keypress. YAML parse errors and non-dict root YAML also escaped as raw tracebacks.

**Fix:**
1. `ConfigError(Exception)` class added to `config.py` — an Exception subclass, explicitly not SystemExit.
2. `load_config` rewritten: both `yaml.load` and `model_validate` wrapped in one try block; raises `ConfigError` for `ValidationError`, `YAMLError`, and non-dict YAML root. Never raises `SystemExit`.
3. `load_config_or_exit` boundary helper added to `config.py`: wraps `load_config`, prints error to stderr, raises `SystemExit(1)`. Used only at CLI entry points.
4. All CLI entry points updated: `cli.py` (2 sites), `inspector.py` (1), `profile_cli.py` (4), `project_cli.py` (3), `launcher.py` (4) — all now call `load_config_or_exit`.
5. `sidebar.py` untouched — its 10 `load_config()` calls inside `except Exception` blocks now correctly catch `ConfigError` automatically.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed broken mock patch targets in test_inspector.py and test_launcher.py**
- **Found during:** Task 3 full suite run
- **Issue:** 3 tests in `test_inspector.py` and 13 tests in `test_launcher.py` patched `hq.inspector.load_config` and `hq.launcher.load_config` respectively. After renaming to `load_config_or_exit` at those call sites, the patches raised `AttributeError: module does not have the attribute 'load_config'`.
- **Fix:** Updated all patch targets from `load_config` to `load_config_or_exit` in both test files.
- **Files modified:** `tests/test_inspector.py`, `tests/test_launcher.py`
- **Commit:** bd4b3cf

## Known Stubs

None.

## Threat Flags

None — no new network endpoints, auth paths, file access patterns, or schema changes introduced.

## Self-Check: PASSED

- `src/hq/config.py` — exists, contains `class ConfigError(Exception)`, `load_config_or_exit`, no `SystemExit` in `load_config`
- `tests/test_config.py` — exists, contains `ConfigError` import and all new test classes
- Commits present: 7668360 (Task 1), 0d1203e (Task 2), bd4b3cf (Task 3)
- Full suite: 527 passed, 0 failed
