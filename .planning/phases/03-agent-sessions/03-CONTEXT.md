# Phase 3: Agent Sessions - Context

**Gathered:** 2026-04-07
**Status:** Ready for planning

<domain>
## Phase Boundary

Users can launch, resume, and run multiple agents concurrently with clean process lifecycle management. Agents run in tmux windows within the existing split-pane layout. Status badges and monitoring are Phase 4 — this phase wires up the agent lifecycle only.

</domain>

<decisions>
## Implementation Decisions

### Agent launch flow
- **D-01:** Enter on a project in the sidebar shows an inline menu: "New session" / "Resume session". No separate keybindings — everything flows through the sidebar TUI.
- **D-02:** v1 supports Claude Code only as the launchable agent. Config structure supports adding more agents later.
- **D-03:** Agent commands are config-defined — each agent entry in config has a `command` field with optional placeholders like `{project_path}`, `{session_id}`. Extensible without code changes.
- **D-04:** Config ships with a pre-populated default `claude` agent entry on first run. Zero friction for the primary use case.

### Session resume
- **D-05:** Resume list appears inline in the sidebar when "Resume session" is selected from the project menu. Consistent with the launch flow — everything stays in the TUI.
- **D-06:** Session parsing reads Claude's `~/.claude/projects/` to get session IDs, timestamps, duration, and message counts. Does NOT parse full conversation content or follow compaction chains — uses `claude --resume SESSION_ID` to let Claude Code handle the internals.
- **D-07:** Resume list shows last 10 sessions per project.
- **D-08:** Each session entry displays: timestamp, duration, and message count. Enough to distinguish sessions without parsing conversation content.

### Concurrency model
- **D-09:** Each launched agent gets its own tmux window inside the single `hq-{PROFILE}` tmux session. Sidebar switches the attached window via `select-window`. Clean isolation per agent.
- **D-10:** Active sessions are nested under their project in the sidebar tree. Project row expands to show Session 1, Session 2, etc. Hierarchical and clear.
- **D-11:** Selecting a session in the sidebar instantly switches the right panel to that agent's tmux window. No confirmation, no preview — fast and fluid.
- **D-12:** No limit on concurrent agents per project. User runs 3-6 agents simultaneously across projects — no artificial cap.

### Process cleanup
- **D-13:** Quitting the sidebar (pressing 'q') detaches from the tmux session but keeps agents running. Agents survive sidebar exit — tmux philosophy.
- **D-14:** On relaunch (`hq PROFILE`), detect the surviving `hq-{PROFILE}` tmux session and reattach. Rebuild the sidebar from existing tmux windows. Seamless reconnect.
- **D-15:** `hq stop PROFILE` command explicitly tears down a profile's tmux session and all agents. Uses psutil process tree kill to catch child processes. The "hard reset" path.
- **D-16:** Fresh launch (no existing tmux session) starts clean as it does today. Reattach behavior only activates when a surviving session is detected.

### Claude's Discretion
- Inline menu rendering approach in the sidebar (Rich components, key handling)
- tmux window naming convention for agent sessions
- How to parse `~/.claude/projects/` JSONL for session metadata (file discovery, timestamp extraction)
- Session entry display formatting in the resume list
- How the sidebar communicates tmux window switches to the right pane
- `hq stop` confirmation prompt (if any)

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project specifications
- `.planning/PROJECT.md` — Core value, constraints, key decisions, context about existing hooks and session data
- `.planning/REQUIREMENTS.md` — SESS-01 through SESS-06 are the Phase 3 requirements
- `.planning/ROADMAP.md` — Phase 3 success criteria and dependency on Phase 2

### Stack decisions
- `CLAUDE.md` §Technology Stack — Locked stack: Python >=3.10, Typer 0.24, Rich 14.3, ruamel.yaml 0.19, Pydantic v2, psutil 7.2, iterm2 2.14, libtmux
- `CLAUDE.md` §Stack Patterns by Variant — iTerm2 API patterns, tmux session management, psutil process tracking

### Prior phase context
- `.planning/phases/01-foundation/01-CONTEXT.md` — Phase 1 decisions: src layout, module structure, config schema
- `.planning/phases/02-profiles-sidebar/02-CONTEXT.md` — Phase 2 decisions: single profile per instance, sidebar tree, tmux session setup, split-pane layout

### Existing implementation
- `src/hq/launcher.py` — Current split-pane launcher with tmux session creation (extends for agent launch and reattach)
- `src/hq/sidebar.py` — Current sidebar TUI with keyboard navigation (extends for inline menus, session tree, tmux switching)
- `src/hq/models.py` — Pydantic models for config (extends with Agent model for config-defined commands)
- `src/hq/state.py` — PID management and doctor gate (extends for session tracking)
- `src/hq/cli.py` — Typer CLI entry point (add `hq stop` command)
- `src/hq/config.py` — Config load/save (extends for default agent entry auto-population)

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `launcher.py`: `_create_hq_window()` already creates tmux session `hq-{PROFILE}` and attaches in right pane — extend for agent window creation and reattach logic
- `sidebar.py`: `render_sidebar()` and `run_sidebar()` with readchar keyboard loop — extend for inline menus and session tree nodes
- `state.py`: `write_pid()`, `read_pid()`, `is_instance_running()` via psutil — extend for per-agent PID tracking and process tree kill
- `models.py`: `Profile` and `Project` Pydantic models — extend config schema with `Agent` model
- `config.py`: `load_config()`, `save_config()` with ruamel.yaml round-trip — extend for agent config section

### Established Patterns
- Lazy imports for heavy macOS deps (iterm2, libtmux) inside async functions
- Typer for CLI commands with type annotations
- Rich for terminal rendering (Tree, Panel, Layout, Live)
- readchar for keyboard input in the sidebar loop
- psutil for process monitoring (already a dependency)
- libtmux for programmatic tmux control (Server, Session, Window)

### Integration Points
- `sidebar.py:98` — Enter key handler currently a no-op, becomes the inline menu trigger
- `launcher.py:58-70` — tmux session creation, extends for multi-window agent management
- `launcher.py:92-108` — `_focus_existing_window()` pattern for single-instance detection, extends for reattach logic
- `cli.py:28-30` — Typer app command registration, add `hq stop` command
- `models.py:47-51` — HQConfig root model, add `agents` field with default Claude entry

</code_context>

<specifics>
## Specific Ideas

- User wants agents to survive sidebar quit — tmux detach philosophy. "I might close the sidebar but I don't want to kill my agents."
- Reattach on relaunch is key — `hq PROFILE` should seamlessly reconnect to running agents, not force a fresh start.
- Config-defined commands even though v1 is Claude-only — the user wants the extensibility path in the config structure from day one.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope.

</deferred>

---

*Phase: 03-agent-sessions*
*Context gathered: 2026-04-07*
