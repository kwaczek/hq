# Roadmap: HQ — Agent Session Headquarters

## Overview

Four phases deliver the full v1. Foundation establishes the project scaffold, config system, and `hq doctor` precondition checks — nothing else can run without this. Profiles & Sidebar builds the split-pane iTerm2 layout with the Rich TUI sidebar, profile/project management, and keyboard navigation — the persistent visual layer the whole experience is built on. Agent Sessions wires in tmux to make agents real: launch in a tmux window, resume from JSONL history, run concurrently, switch between them from the sidebar, and clean up on exit. Status & Monitoring closes the loop with hook-driven state tracking: live status badges in the sidebar, cross-profile overview, and the config inspector.

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [ ] **Phase 1: Foundation** - Project scaffold, config system, and `hq doctor` precondition checks
- [ ] **Phase 2: Profiles & Sidebar** - Split-pane iTerm2 layout, Rich TUI sidebar, profile and project management
- [ ] **Phase 3: Agent Sessions** - tmux-backed agent launch, session resume, concurrency, and process cleanup
- [x] **Phase 4: Status & Monitoring** - Hook-driven status tracking, live sidebar badges, overview, and config inspector
- [ ] **Phase 5: Panel Focus & Session Naming** - Focus switching between sidebar and agent panel, auto-name sessions from Claude Code conversation content

## Phase Details

### Phase 1: Foundation
**Goal**: The project is installable and the environment is verifiable before any feature runs
**Depends on**: Nothing (first phase)
**Requirements**: SETUP-01, SETUP-02
**Success Criteria** (what must be TRUE):
  1. `hq doctor` runs and reports a clear pass/fail for each precondition: iTerm2 running, Python API enabled, tmux installed, and all Python dependencies present — with an actionable error message for each failure
  2. `~/.config/hq/config.yaml` is created on first run and validated against the Pydantic schema; malformed or corrupted configs are rejected with a clear error before any feature code runs
  3. `hq` is installable via `pip install` and the `hq` entry point is available in the user's PATH
**Plans:** 2 plans
Plans:
- [x] 01-01-PLAN.md — Project scaffold, CLI entry point, config system with Pydantic validation
- [x] 01-02-PLAN.md — Doctor command with 4 precondition checks and tests

### Phase 2: Profiles & Sidebar
**Goal**: Users can manage profiles and projects and see everything at a glance in the persistent sidebar
**Depends on**: Phase 1
**Requirements**: LAYOUT-01, LAYOUT-02, LAYOUT-03, LAYOUT-04, PROF-01, PROF-02, PROF-03, PROF-04
**Success Criteria** (what must be TRUE):
  1. `hq` opens an iTerm2 window split into two panes: Rich TUI sidebar on the left and a tmux agent panel on the right (initially showing a placeholder)
  2. The sidebar tree shows all profiles with their color indicators and their registered projects — fully navigable before any agent sessions exist
  3. User can navigate the sidebar with j/k to move, Enter to select, and q to quit cleanly without leaving orphan processes
  4. User can create, edit, and remove profiles (name, root folder, color from preset palette) and register/unregister projects within a profile — all changes persist immediately in config
  5. Selecting a session entry in the sidebar switches the right panel to that agent's tmux window instantly
**Plans:** 3 plans
Plans:
- [x] 02-01-PLAN.md — Data layer: Pydantic Profile/Project models, config CRUD helpers, profile and project CLI subcommands
- [x] 02-02-PLAN.md — Sidebar TUI: Rich tree rendering, readchar keyboard navigation, hidden _sidebar command
- [x] 02-03-PLAN.md — Launcher: iTerm2 split-pane window, tmux session, CLI callback rewrite, profile picker, doctor gate
**UI hint**: yes

### Phase 3: Agent Sessions
**Goal**: Users can launch, resume, and run multiple agents concurrently with clean process lifecycle management
**Depends on**: Phase 2
**Requirements**: SESS-01, SESS-02, SESS-03, SESS-04, SESS-05, SESS-06
**Success Criteria** (what must be TRUE):
  1. User can launch Claude Code, Codex, or another CLI agent in any registered project — the agent opens in its own tmux window visible in the right panel
  2. Session launch offers "new session" or "resume" — the resume list shows recent sessions with timestamps, and resuming correctly follows JSONL compaction chains to the right conversation head
  3. Multiple agents run concurrently across different projects and within the same project — each in its own tmux window, all listed in the sidebar
  4. When `hq` exits, all tmux sessions and agent processes are terminated with no orphan processes remaining
**Plans:** 3 plans
Plans:
- [x] 03-01-PLAN.md — Data layer: Agent config model, JSONL session parser, agent command builder
- [x] 03-02-PLAN.md — Sidebar state machine: inline menus, session tree, agent launch, tmux window switching
- [x] 03-03-PLAN.md — Launcher reattach detection and hq stop command with process cleanup
**UI hint**: yes

### Phase 4: Status & Monitoring
**Goal**: Users can see live agent state in the sidebar and inspect any project's configuration
**Depends on**: Phase 3
**Requirements**: STAT-01, STAT-02, STAT-03, STAT-04
**Success Criteria** (what must be TRUE):
  1. Agent state (working, waiting for approval, idle, errored) is tracked via Claude Code hooks and updates in the sidebar without manual refresh
  2. The sidebar tree shows a status indicator next to each active session reflecting its current agent state
  3. All profiles and all sessions across profiles are visible simultaneously in the sidebar tree — one screen gives complete situational awareness
  4. `hq inspect <project>` displays the project's CLAUDE.md rules, loaded skills, configured hooks, and MCP servers
**Plans:** 2 plans
Plans:
- [x] 04-01-PLAN.md — Status polling engine, sidebar badge integration, cross-profile footer, non-blocking keyboard loop
- [x] 04-02-PLAN.md — Config inspector: hq inspect command with CLAUDE.md, skills, hooks, MCP server discovery
**UI hint**: yes

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2 → 3 → 4

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Foundation | 2/2 | Complete | 2026-04-07 |
| 2. Profiles & Sidebar | 0/3 | Planned | - |
| 3. Agent Sessions | 0/3 | Planned | - |
| 4. Status & Monitoring | 0/2 | Planned | - |

### Phase 5: Panel Focus & Session Naming
**Goal**: Users can switch focus between sidebar and agent panel with a hotkey, and sessions auto-name from Claude Code conversation content
**Depends on**: Phase 4
**Requirements**: TBD
**Success Criteria** (what must be TRUE):
  1. Pressing Enter on a session in the sidebar focuses the right tmux pane for direct agent interaction
  2. A hotkey (e.g. Ctrl-h) returns focus from the agent panel back to the sidebar
  3. Sessions are automatically named from the first user message in the Claude Code JSONL session data
**Plans:** 0 plans

Plans:
- [ ] TBD (run /gsd-plan-phase 5 to break down)
