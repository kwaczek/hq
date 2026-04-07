# Phase 2: Profiles & Sidebar - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-04-07
**Phase:** 02-profiles-sidebar
**Areas discussed:** Profile management UX, Sidebar tree design, Color system, Split-pane layout

---

## Profile management UX

| Option | Description | Selected |
|--------|-------------|----------|
| CLI subcommands only | hq profile add/edit/rm/list — straightforward, scriptable, sidebar is read-only | ✓ |
| Sidebar interactive mode | Manage profiles from within the running sidebar TUI | |
| Both CLI + sidebar | CLI for scripting/setup, plus interactive shortcuts in sidebar | |

**User's choice:** CLI subcommands only
**Notes:** Sidebar stays read-only display. All CRUD via CLI.

---

| Option | Description | Selected |
|--------|-------------|----------|
| Subcommands under profile | hq project add PERSONAL my-app — separate project subcommand group | ✓ |
| Inline with profile add | Projects added during profile creation or via hq profile edit | |
| Any subfolder, no registration | Any folder under profile root automatically valid — no explicit registration | |

**User's choice:** Subcommands under profile
**Notes:** Explicit registration model matches PROJECT.md "Manual project registration" decision.

---

| Option | Description | Selected |
|--------|-------------|----------|
| Strict — must be under root | Project folder must be a descendant of profile root | ✓ |
| Relaxed — any valid directory | Register any folder as project under any profile | |

**User's choice:** Strict — must be under root

---

| Option | Description | Selected |
|--------|-------------|----------|
| Relative name, resolved from root | hq project add PERSONAL my-app → ~/Workspace/PERSONAL/my-app | ✓ |
| Full path, validated under root | hq project add PERSONAL ~/Workspace/PERSONAL/my-app | |
| Accept both, normalize to relative | Either form works, stored as relative | |

**User's choice:** Relative name, resolved from root
**Notes:** Config stores relative paths for portability.

---

| Option | Description | Selected |
|--------|-------------|----------|
| Launch the full UI | Bare `hq` opens split-pane iTerm2 window with sidebar | ✓ |
| Launch UI only if profiles exist | Show hint to create profile first if none configured | |
| Keep showing help | Bare `hq` stays as Typer help, separate `hq open` command | |

**User's choice:** Launch the full UI
**Notes:** Phase 1 D-12 established this would change in Phase 2.

---

| Option | Description | Selected |
|--------|-------------|----------|
| Auto-run doctor on first launch | First launch checks preconditions, subsequent launches skip | ✓ |
| Always check | Run doctor every time | |
| Never check automatically | User runs `hq doctor` manually | |

**User's choice:** Auto-run doctor on first launch

---

| Option | Description | Selected |
|--------|-------------|----------|
| Case-insensitive, stored uppercase | PERSONAL, personal, Personal all map to PERSONAL | ✓ |
| Case-sensitive, stored as-is | User controls casing | |
| Case-insensitive, stored as typed first time | First usage sets canonical casing | |

**User's choice:** Case-insensitive, stored uppercase

---

## Sidebar tree design

| Option | Description | Selected |
|--------|-------------|----------|
| Profile > Project > Sessions | Three-level tree, sessions nest under projects | ✓ |
| Profile > Project (flat) | Two levels, sessions as separate section | |
| Flat list with profile badges | No nesting, colored profile badge per row | |

**User's choice:** Profile > Project > Sessions
**Notes:** **KEY INSIGHT** — User wants ONE profile per hq instance. "I want to run just one profile, so if I run personal, I want to see only personal projects and sessions. I don't want to see other profiles." This changes the architecture: sidebar shows only the launched profile, not all profiles.

---

| Option | Description | Selected |
|--------|-------------|----------|
| Positional argument: hq PERSONAL | Bare `hq PERSONAL` launches that profile | ✓ |
| Flag: hq --profile PERSONAL | Explicit flag | |
| Subcommand: hq open PERSONAL | Separate open command | |

**User's choice:** Positional argument: hq PERSONAL

---

| Option | Description | Selected |
|--------|-------------|----------|
| Show profile picker | Interactive Rich selection list of available profiles | ✓ |
| Error + list profiles | Show available profiles, ask user to specify | |
| Launch all profiles | Open separate window for each profile | |

**User's choice:** Show profile picker

---

| Option | Description | Selected |
|--------|-------------|----------|
| Project name only | Clean, minimal. Sessions and status added in Phase 3/4 | ✓ |
| Name + path hint | Dimmed relative path alongside name | |
| Name + session count badge | Show (0 sessions) badge | |

**User's choice:** Project name only

---

| Option | Description | Selected |
|--------|-------------|----------|
| Hint message | Dimmed instruction line guiding user to register first project | ✓ |
| Just the profile header | Profile name with nothing underneath | |

**User's choice:** Hint message with CLI command

---

## Color system

| Option | Description | Selected |
|--------|-------------|----------|
| 8 named terminal colors | blue, green, cyan, magenta, yellow, red, orange, white | ✓ |
| 16 extended terminal colors | Add teal, pink, purple, lime, etc. | |
| Hex values | Full RGB control: --color #3b82f6 | |

**User's choice:** 8 named terminal colors

---

| Option | Description | Selected |
|--------|-------------|----------|
| Sidebar only — colored profile header | Profile name and dot in color, projects in default text | ✓ |
| Sidebar + iTerm2 tab/pane tint | Color sidebar AND apply iTerm2 tab background tint | |
| iTerm2 tab tint only | Sidebar monochrome, color on iTerm2 tab | |

**User's choice:** Sidebar only — colored profile header

---

| Option | Description | Selected |
|--------|-------------|----------|
| Required | --color flag must be provided | ✓ |
| Optional with auto-assign | Next unused color assigned if omitted | |

**User's choice:** Required

---

## Split-pane layout

| Option | Description | Selected |
|--------|-------------|----------|
| Fixed 30% sidebar | Sidebar ~30%, agent panel ~70% | ✓ |
| Narrow 20% sidebar | Minimal sidebar, max agent space | |
| Fixed 40 columns | Always 40 chars regardless of window | |

**User's choice:** Fixed 30% sidebar

---

| Option | Description | Selected |
|--------|-------------|----------|
| Welcome message with hints | Profile name, project count, "select a project" hint | ✓ |
| Empty shell prompt | Bare tmux pane with shell | |

**User's choice:** Welcome message with hints

---

| Option | Description | Selected |
|--------|-------------|----------|
| New dedicated window | Fresh iTerm2 window per profile | ✓ |
| Split current window | Split user's current window/tab | |
| New tab in current window | New tab, then split | |

**User's choice:** New dedicated window

---

| Option | Description | Selected |
|--------|-------------|----------|
| Single instance per profile | Focus existing window if already running | ✓ |
| Allow multiple | Each launch creates new window | |
| Replace existing | Kill first, open fresh | |

**User's choice:** Single instance per profile

---

## Claude's Discretion

- Keyboard navigation details beyond j/k/Enter/q
- Exact Rich layout components and rendering approach
- First-launch tracking mechanism for doctor gate
- tmux session naming convention
- Internal process architecture (sidebar ↔ tmux communication)

## Deferred Ideas

None — discussion stayed within phase scope.
