# Phase 4: Status & Monitoring - Context

**Gathered:** 2026-04-07
**Status:** Ready for planning

<domain>
## Phase Boundary

Live agent state tracking in the sidebar and project configuration inspection. Users see real-time agent status badges, a cross-profile awareness footer, and can inspect any project's effective Claude Code configuration. This closes the v1 loop — the last phase before the tool is feature-complete.

</domain>

<decisions>
## Implementation Decisions

### Status detection mechanism
- **D-01:** Poll `~/.claude-control/events/` directory every 2 seconds from the sidebar's Rich Live refresh loop. No filesystem watchers, no new dependencies.
- **D-02:** Match event files to managed sessions by tmux pane PID — libtmux gets the shell PID for each tmux window, psutil walks child processes to find Claude's PID, which maps to `events/{PID}.json`.
- **D-03:** Clean stale event files on sidebar startup (remove files where PID no longer exists) and skip dead-PID files during periodic polls.

### State mapping
- **D-04:** Four agent states derived from existing hook events — no new hooks needed:
  - **Working** = last event is `UserPromptSubmit` (agent is thinking/acting)
  - **Idle** = last event is `Stop` (agent waiting for user input)
  - **Offline** = last event is `SessionEnd`
  - **Errored** = PID no longer running but no `SessionEnd` event received
- **D-05:** No `PermissionRequest` hook in v1. "Waiting for approval" state deferred — the 4-state model covers the essential awareness.

### Sidebar status badges
- **D-06:** Colored dot/symbol per state replacing the current static green `◎`:
  - `●` green filled circle = working
  - `○` yellow hollow circle = idle
  - `✘` red cross = errored
  - `◌` dim dotted circle = offline
- **D-07:** Compact status counts in the profile header line: `● PERSONAL  (3: 2● 1○)` — instant situational awareness without scanning every node.
- **D-08:** Errored sessions get badge only — no auto-select, no notification sounds. User sees the red cross and selects the session to investigate.

### Cross-profile overview
- **D-09:** Summary footer in each sidebar instance — below the profile's project tree, a separator line and compact lines for other running profiles: `● BUSINESS   2 agents (2●)`. Read-only awareness, no navigation into other profiles.
- **D-10:** Discover other profiles by scanning tmux sessions matching `hq-*` pattern via `libtmux.Server().sessions`. For each foreign session, list windows and read event files for agent PIDs to aggregate state counts. Uses existing infrastructure — no new IPC.

### Config inspector (hq inspect)
- **D-11:** `hq inspect <project>` is a standalone CLI command (not in the sidebar). Outputs Rich-formatted panels: CLAUDE.md summary, Skills list, Hooks list, MCP Servers list.
- **D-12:** Discovery walks up the directory tree from project path to root, collecting all CLAUDE.md files and skill directories. Shows merged effective configuration with source annotations (project, parent dir, global).
- **D-13:** Discovery sources:
  - CLAUDE.md → walk up from `{project_path}` collecting all CLAUDE.md files found
  - Skills → `{project_path}/.claude/skills/` + parent dirs + `~/.claude/skills/`
  - Hooks → `{project_path}/.claude/settings.json` + `~/.claude/settings.json` (global)
  - MCP servers → `{project_path}/.mcp.json` + `~/.claude/.mcp.json` (global)

### Claude's Discretion
- Exact Rich components for the inspector panels (Panel, Table, Tree — implementation choice)
- How to summarize CLAUDE.md content (line count, heading extraction, or section summary)
- Poll timing integration with the existing `Live` refresh loop in `run_sidebar()`
- Footer separator styling
- How to handle projects that have no CLAUDE.md at all (empty state messaging)

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project specifications
- `.planning/PROJECT.md` — Core value, constraints, key decisions, context about existing hooks and session data
- `.planning/REQUIREMENTS.md` — STAT-01 through STAT-04 are the Phase 4 requirements
- `.planning/ROADMAP.md` — Phase 4 success criteria and dependency on Phase 3

### Stack decisions
- `CLAUDE.md` §Technology Stack — Locked stack: Python >=3.10, Typer 0.24, Rich 14.3, ruamel.yaml 0.19, Pydantic v2, psutil 7.2, iterm2 2.14, libtmux

### Prior phase context
- `.planning/phases/01-foundation/01-CONTEXT.md` — Phase 1 decisions: src layout, module structure, config schema
- `.planning/phases/02-profiles-sidebar/02-CONTEXT.md` — Phase 2 decisions: single profile per instance, sidebar tree, split-pane layout
- `.planning/phases/03-agent-sessions/03-CONTEXT.md` — Phase 3 decisions: tmux windows per agent, reattach logic, PID tracking, inline menus

### Existing hook infrastructure
- `~/.claude-control/hooks/status-hook.sh` — Already writes per-PID event JSON to `~/.claude-control/events/`. Fires on SessionStart, SessionEnd, Stop, UserPromptSubmit.
- `~/.claude/settings.json` §hooks — Hook configuration showing which events trigger status-hook.sh

### Existing implementation
- `src/hq/sidebar.py` — Sidebar TUI with state machine, session nodes with green `◎` dot (to be replaced with status badges)
- `src/hq/sessions.py` — JSONL session parsing (SessionInfo, list_sessions)
- `src/hq/state.py` — PID management, instance detection via psutil
- `src/hq/models.py` — Pydantic config models (HQConfig, Profile, Project, Agent)
- `src/hq/launcher.py` — Split-pane launcher with tmux session creation and reattach logic
- `src/hq/cli.py` — Typer CLI entry point (add `hq inspect` command)

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- `sidebar.py`: `render_sidebar()` with `SidebarState` — extend with status polling and badge rendering; session nodes at line 173 currently render `◎` which becomes the state-specific symbol
- `sidebar.py`: `_build_flat_items()` already maps active_windows to projects — extend with status data per window
- `state.py`: `is_instance_running()` uses psutil PID checks — same pattern for detecting dead agent PIDs (errored state)
- `launcher.py`: libtmux `Server`, `Session`, `Window` usage — reuse for cross-profile tmux session scanning
- `sessions.py`: `project_claude_dir()` maps project paths to `~/.claude/projects/` dirs — reuse for inspector CLAUDE.md discovery

### Established Patterns
- Rich `Live` context manager in `run_sidebar()` for periodic refresh — status polling hooks into this loop
- psutil for PID-based process monitoring (already a dependency)
- libtmux for programmatic tmux control (Server, Session, Window)
- Typer for CLI subcommands with type annotations
- Rich Panel, Tree, Text for terminal rendering

### Integration Points
- `sidebar.py` session node rendering (line ~173) — replace static `◎` with state-dependent symbol+color
- `sidebar.py` profile header (line ~100) — add status count summary
- `sidebar.py` render layout — add cross-profile footer section below project tree
- `sidebar.py` keyboard loop — polling happens within the existing `Live` refresh, not a new thread
- `cli.py` — add `hq inspect` command registration

</code_context>

<specifics>
## Specific Ideas

- User's existing `status-hook.sh` is the foundation — no need to invent a new hook system. Just read the files it already writes.
- Cross-profile footer resolves the Phase 2 D-11 tension cleanly: sidebar stays focused on one profile, but "Other profiles" section gives awareness without breaking the single-profile model.
- CLAUDE.md and skills walk up the directory tree, matching how Claude Code itself merges configuration from parent directories. Inspector shows the effective merged view, annotated by source.

</specifics>

<deferred>
## Deferred Ideas

- **PermissionRequest hook / "waiting for approval" state** — Would add a 5th state. Requires modifying ~/.claude/settings.json to add status-hook.sh to PermissionRequest event. Can be added in a future iteration without changing the architecture.
- **Auto-select on error / notification sounds** — More intrusive error handling beyond the badge. Deferred in favor of minimal, user-initiated investigation.
- **`hq status` standalone command** — Cross-profile dashboard as a CLI command (complementing the footer). Could be useful for scripting but not needed for v1.
- **JSON output for `hq inspect`** — Machine-readable output with `--json` flag for scripting. Add if demand emerges.

</deferred>

---

*Phase: 04-status-monitoring*
*Context gathered: 2026-04-07*
