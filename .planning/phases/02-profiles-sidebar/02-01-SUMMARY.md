---
phase: 02-profiles-sidebar
plan: 01
subsystem: config-cli
tags: [pydantic, cli, profiles, projects, crud, typer, rich]
dependency_graph:
  requires: []
  provides: [Profile model, Project model, PRESET_COLORS, config CRUD helpers, hq profile CLI, hq project CLI]
  affects: [02-02 (sidebar reads profiles), 02-03 (launcher uses profile/project context)]
tech_stack:
  added: [libtmux>=0.55.0, readchar>=4.2.0]
  patterns: [Pydantic v2 field_validator, Typer subcommand groups, Rich Table, typer.testing.CliRunner]
key_files:
  created:
    - src/hq/profile_cli.py
    - src/hq/project_cli.py
    - tests/test_models.py
    - tests/test_profile_cli.py
    - tests/test_project_cli.py
  modified:
    - src/hq/models.py
    - src/hq/config.py
    - src/hq/cli.py
    - pyproject.toml
decisions:
  - "Profile names stored uppercase via Pydantic field_validator (D-05)"
  - "PRESET_COLORS is a plain set — ColorType Literal omitted as not needed for runtime validation"
  - "save_config uses model_dump() not dict() to correctly serialize nested Profile/Project models"
  - "Orange color uses rgb(255,165,0) in Rich markup — Rich has no named orange"
  - "Path traversal mitigated via resolved.resolve().relative_to(profile_root.resolve()) before existence check (T-02-03)"
  - "config._CONFIG_PATH patched directly in tests — no fixture abstraction needed at this scale"
metrics:
  duration: "~25 min"
  completed: "2026-04-07"
  tasks: 3
  files: 9
requirements_satisfied: [PROF-01, PROF-02, PROF-03, PROF-04]
---

# Phase 2 Plan 1: Profile/Project Data Layer and CLI — Summary

**One-liner:** Pydantic Profile/Project models with name-uppercasing and color-preset validation, six config CRUD helpers, and `hq profile add/edit/rm/list` + `hq project add/rm/list` CLI commands backed by Rich output.

## What Was Built

### Task 1: Pydantic models + config CRUD (TDD)

- `src/hq/models.py` rewritten with `Project(name, path)`, `Profile(name, root, color, projects)`, and `HQConfig.profiles: list[Profile]`
- `PRESET_COLORS` set of 8 values; `Profile.name` auto-uppercased via `@field_validator("name", mode="before")`; `Profile.color` validated against preset with clear error message
- `src/hq/config.py` updated: `save_config` now uses `p.model_dump()` for nested serialization; six CRUD helpers added (`find_profile`, `add_profile`, `remove_profile`, `update_profile`, `add_project`, `remove_project`)
- `pyproject.toml` extended with `libtmux>=0.55.0` and `readchar>=4.2.0`
- 32 new tests in `tests/test_models.py`; all 43 tests pass (including pre-existing config tests)

### Task 2: Profile CLI subcommand group

- `src/hq/profile_cli.py` with `profile_app = typer.Typer(...)` and four commands: `add`, `list`, `edit`, `rm`
- `profile add`: validates root path exists, builds Profile (Pydantic validates uppercase + color), catches duplicate ValueError, calls `save_config`
- `profile list`: Rich `Table` with Color/Name/Root/Projects columns; orange uses `[rgb(255,165,0)]` per UI-SPEC
- `profile edit`: accepts `--root` and/or `--color`, validates new root, calls `update_profile`
- `profile rm`: `typer.confirm()` prompt (default N) before calling `remove_profile`; silently exits on abort
- `src/hq/cli.py` updated: imports `profile_app`, calls `app.add_typer(profile_app, name="profile")`
- 14 new tests in `tests/test_profile_cli.py`; 69 total tests pass

### Task 3: Project CLI subcommand group

- `src/hq/project_cli.py` with `project_app = typer.Typer(...)` and three commands: `add`, `rm`, `list`
- `project add`: finds profile (case-insensitive), resolves `profile.root / project_name`, enforces descendant check via `resolve().relative_to()` (path traversal mitigation T-02-03), validates path exists, stores relative name as both `name` and `path` (D-04)
- `project rm`: config-only removal, no confirmation (per UI-SPEC: non-destructive)
- `project list`: shows each project name with its resolved absolute path
- `src/hq/cli.py` updated: imports `project_app`, calls `app.add_typer(project_app, name="project")`
- 12 new tests in `tests/test_project_cli.py`; 81 total tests pass (no regressions)

## Commits

| Task | Commit | Description |
|------|--------|-------------|
| 1 | 759273b | feat(02-01): Profile/Project models, config CRUD helpers, new deps |
| 2 | dd5faf3 | feat(02-01): profile CLI subcommands add/edit/rm/list |
| 3 | 7c000ca | feat(02-01): project CLI subcommands add/rm/list |

## Deviations from Plan

### Auto-fixed Issues

None — plan executed exactly as written.

Minor implementation choices within plan discretion:
- `ColorType` Literal type alias omitted: Pydantic `field_validator` on `color` provides sufficient runtime validation without the Literal annotation, which would have required maintaining a parallel declaration
- `update_profile` uses `setattr` loop filtering to `root`/`color` keys — matches the plan's "only root and color are editable" constraint cleanly

## Known Stubs

None. All commands wire to real config I/O via `load_config`/`save_config`. No hardcoded data or mock responses.

## Threat Flags

No new network endpoints, auth paths, file access patterns, or schema changes beyond what was specified in the plan's threat model. T-02-03 path traversal mitigation is implemented as specified.

## Self-Check: PASSED

Files verified to exist:
- src/hq/models.py: contains `class Profile(BaseModel)`, `class Project(BaseModel)`, `PRESET_COLORS`
- src/hq/config.py: contains `find_profile`, `add_profile`, `remove_profile`, `update_profile`, `add_project`, `remove_project`
- src/hq/profile_cli.py: contains `profile_app = typer.Typer(`
- src/hq/project_cli.py: contains `project_app = typer.Typer(`
- src/hq/cli.py: contains `app.add_typer(profile_app` and `app.add_typer(project_app`
- tests/test_models.py, tests/test_profile_cli.py, tests/test_project_cli.py: all created

Commits verified:
- 759273b, dd5faf3, 7c000ca — all in git log

Test suite: 81 passed, 0 failed
