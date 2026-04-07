# Phase 2: Profiles & Sidebar - Context

**Gathered:** 2026-04-07
**Status:** Ready for planning

<domain>
## Phase Boundary

Users can manage profiles and projects via CLI subcommands and see one profile at a glance in a persistent split-pane sidebar. Each `hq` instance runs one profile — separate iTerm2 windows for separate profiles. The sidebar is a Rich TUI showing that profile's projects. Agent sessions are added in Phase 3.

</domain>

<decisions>
## Implementation Decisions

### Profile management
- **D-01:** CLI subcommands only — `hq profile add/edit/rm/list` and `hq project add/rm/list`. Sidebar is read-only display, no interactive CRUD from within the TUI.
- **D-02:** Projects are a separate subcommand group: `hq project add PERSONAL my-app` registers a project under a named profile
- **D-03:** Strict path validation — project folder must be a descendant of the profile's root. `hq project add PERSONAL /tmp/random` fails.
- **D-04:** Project path argument is a relative name resolved from profile root. Config stores relative paths. `hq project add PERSONAL my-app` → resolves to `~/Workspace/PERSONAL/my-app`
- **D-05:** Profile names are case-insensitive, stored uppercase. `personal`, `Personal`, `PERSONAL` all refer to the same profile.
- **D-06:** `--color` flag is required when creating a profile — no auto-assignment.

### Launch behavior
- **D-07:** Bare `hq` (no argument) shows an interactive Rich profile picker — select a profile to launch.
- **D-08:** `hq PERSONAL` (positional argument) launches the split-pane UI for that profile only. One `hq` instance = one profile.
- **D-09:** Single instance per profile — if `hq PERSONAL` is already running, focus the existing window instead of creating a duplicate. Different profiles can run simultaneously in separate windows.
- **D-10:** Auto-run doctor checks on first launch. If any fail, show doctor output instead of crashing. Subsequent launches skip the check.

### Sidebar tree
- **D-11:** Sidebar shows only the launched profile's projects — NOT all profiles. The header shows the profile name in its color.
- **D-12:** Per project row: project name only — clean, minimal. No extra metadata in Phase 2.
- **D-13:** Empty profile (no projects registered) shows a hint message: "(no projects)" and the CLI command to add one.

### Color system
- **D-14:** 8 named preset colors: blue, green, cyan, magenta, yellow, red, orange, white
- **D-15:** Color applied in sidebar only — profile header text and dot indicator render in the profile's color. No iTerm2 tab tint in Phase 2.

### Split-pane layout
- **D-16:** New dedicated iTerm2 window per profile launch — doesn't interfere with existing terminal windows.
- **D-17:** Fixed 30% sidebar (left), 70% agent panel (right).
- **D-18:** Right panel shows a welcome message in Phase 2: profile name, project count, and "Select a project to get started" hint.

### Claude's Discretion
- Keyboard navigation details beyond j/k/Enter/q (expand/collapse, help overlay, etc.)
- Exact Rich layout components and rendering approach
- How to track "first launch" vs subsequent launches for the doctor check gate
- tmux session naming convention (e.g., `hq-PERSONAL`)
- Internal process architecture (how sidebar communicates with tmux panel)

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project specifications
- `.planning/PROJECT.md` — Core value, constraints, key decisions, context about existing hooks and session data
- `.planning/REQUIREMENTS.md` — LAYOUT-01 through LAYOUT-04 (layout/sidebar), PROF-01 through PROF-04 (profiles/projects) are Phase 2 requirements
- `.planning/ROADMAP.md` — Phase 2 success criteria and dependency on Phase 1

### Stack decisions
- `CLAUDE.md` §Technology Stack — Locked stack: Python >=3.10, Typer 0.24, Rich 14.3, ruamel.yaml 0.19, Pydantic v2, psutil 7.2, iterm2 2.14
- `CLAUDE.md` §Stack Patterns by Variant — iTerm2 API patterns: `iterm2.run_until_complete(main, True)`, `Window.async_create`, `LocalWriteOnlyProfile.set_tab_color()`, `session.async_send_text()`

### Prior phase context
- `.planning/phases/01-foundation/01-CONTEXT.md` — Phase 1 decisions: src layout, module structure, config schema, doctor output format

### Existing implementation
- `src/hq/cli.py` — Current Typer app with `no_args_is_help=True` (must change to support profile picker and positional profile arg)
- `src/hq/models.py` — Current `HQConfig` with `profiles: list[dict]` (must become typed Pydantic models)
- `src/hq/config.py` — Config load/save with ruamel.yaml round-trip (extends for profile/project CRUD)
- `src/hq/doctor.py` — Doctor checks (reused by first-launch gate)

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `config.py`: `load_config()`, `save_config()` with ruamel.yaml round-trip — extend for profile/project CRUD operations
- `models.py`: `HQConfig` base model — extend with typed `Profile` and `Project` Pydantic models
- `doctor.py`: `run_doctor()` returns list of check results — reuse for first-launch gate
- `cli.py`: Typer `app` — add `profile` and `project` subcommand groups, change bare `hq` behavior

### Established Patterns
- Typer for CLI with type-annotated commands
- Pydantic v2 for config validation
- ruamel.yaml for comment-preserving YAML round-trip
- `xdg_base_dirs` for config path resolution
- Lazy imports in CLI commands (e.g., `from hq.doctor import run_doctor` inside the command function)

### Integration Points
- `cli.py` entry point needs to change: `no_args_is_help=True` → profile picker / positional arg launch
- `models.py` `profiles: list[dict]` → `profiles: list[Profile]` with typed Profile/Project models
- iTerm2 Python API (`iterm2` package) — new dependency usage for window/pane creation
- tmux — new dependency for right panel session management (via subprocess or libtmux)

</code_context>

<specifics>
## Specific Ideas

- User explicitly wants **one profile per hq instance** — not a multi-profile dashboard. "If I run personal, I want to see only personal projects and sessions. I don't want to see other profiles."
- Multiple profiles run as separate `hq` instances in separate iTerm2 windows simultaneously.
- The profile picker (bare `hq`) is the only place all profiles are visible together.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope.

</deferred>

---

*Phase: 02-profiles-sidebar*
*Context gathered: 2026-04-07*
