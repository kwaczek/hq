# Phase 1: Foundation - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-04-07
**Phase:** 01-Foundation
**Areas discussed:** Package structure, Config schema, Doctor output, CLI entry point

---

## Package Structure

| Option | Description | Selected |
|--------|-------------|----------|
| src layout | src/hq/ with hatchling — import isolation, standard for pip-distributed CLIs | ✓ |
| Flat layout | hq/ at repo root — simpler but masks packaging issues | |

**User's choice:** src layout
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| By concern | cli.py, config.py, doctor.py, models.py — scales for Phase 2-4 | ✓ |
| Minimal | main.py + config.py — fewer files, refactor later | |
| You decide | Claude picks during implementation | |

**User's choice:** By concern
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| Top-level tests/ | tests/ at repo root, mirrors src/hq/ — standard for pytest | ✓ |
| Inside src/hq/tests/ | Co-located with source — ships test code with pip install | |

**User's choice:** Top-level tests/
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| Yes, py.typed from start | Signals typed package — Pydantic and Typer benefit | |
| No, add later | Skip for now, add when API stabilizes | |
| You decide | Claude picks during implementation | ✓ |

**User's choice:** You decide (Claude's discretion)
**Notes:** None

---

## Config Schema

| Option | Description | Selected |
|--------|-------------|----------|
| Versioned + defaults | schema_version: 1, profiles: [] — Pydantic fills defaults, enables migration | ✓ |
| Minimal seed | Just profiles: [] — simplest possible | |
| Full skeleton | All possible fields with empty/default values | |

**User's choice:** Versioned with defaults
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| Auto-create on first run | Any hq command creates config if missing — zero friction | ✓ |
| Explicit hq init | User runs hq init to create config | |
| Lazy on first profile add | Config created only when user adds first profile | |

**User's choice:** Auto-create on first run
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| Reject and show error | Refuse to run with invalid config — show Pydantic errors with fix guidance | ✓ |
| Auto-fix with warning | Fix known issues, warn, continue | |
| You decide | Claude picks | |

**User's choice:** Reject and show error
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| Yes, preserve always | ruamel.yaml round-trips comments — never lose user edits | ✓ |
| You decide | Claude handles during implementation | |

**User's choice:** Yes, preserve always
**Notes:** This is the core reason ruamel.yaml was chosen over PyYAML

---

## Doctor Output

| Option | Description | Selected |
|--------|-------------|----------|
| Rich checklist | ✓/✗ per check with colors — like brew doctor | ✓ |
| Plain text | Simple pass/fail lines — works in pipes | |
| You decide | Claude picks format | |

**User's choice:** Rich checklist
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| Binary: 0 or 1 | 0 = all pass, 1 = any failure — standard | ✓ |
| Bitfield exit codes | Each check gets a bit — machine-parseable | |
| You decide | Claude picks | |

**User's choice:** Binary exit codes
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| Yes, live connection test | Actually call iterm2.Connection — catches API disabled | ✓ |
| Just check process | Only verify iTerm2 running via psutil — faster | |

**User's choice:** Live connection test
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| Show fix instructions | Each failure shows how to fix it | ✓ |
| Just pass/fail | User figures out fix themselves | |
| You decide | Claude decides detail level | |

**User's choice:** Show fix instructions
**Notes:** None

---

## CLI Entry Point

| Option | Description | Selected |
|--------|-------------|----------|
| Show help | Standard Typer help — lists subcommands. Phase 2 changes to full UI. | ✓ |
| Show status summary | Brief status of config, profiles, sessions | |
| You decide | Claude picks default | |

**User's choice:** Show help
**Notes:** Phase 2 will change bare `hq` to launch the full sidebar UI

| Option | Description | Selected |
|--------|-------------|----------|
| Yes, --version flag | Standard CLI pattern — Typer supports with one line | ✓ |
| No, skip for now | Version info not essential | |
| You decide | Claude decides | |

**User's choice:** --version flag included
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| hq doctor | Familiar from brew/flutter doctor — matches PROJECT.md | ✓ |
| hq check | More generic, extensible | |
| You decide | Claude picks | |

**User's choice:** hq doctor
**Notes:** None

| Option | Description | Selected |
|--------|-------------|----------|
| No, just doctor + --version | Minimal Phase 1 — profile/project commands in Phase 2 | ✓ |
| Add hq config show | Let user view current config | |
| You decide | Claude decides | |

**User's choice:** Just doctor + --version
**Notes:** None

---

## Claude's Discretion

- py.typed marker inclusion
- tmux version requirement threshold
- Internal module naming details

## Deferred Ideas

None — discussion stayed within phase scope.
