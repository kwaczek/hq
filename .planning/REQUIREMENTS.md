# Requirements: HQ — Agent Session Headquarters

**Defined:** 2026-04-07
**Core Value:** One command gets you from terminal to working with an agent in any project — and you never lose track of what's running where.

## v1 Requirements

Requirements for initial release. Each maps to roadmap phases.

### Setup & Preconditions

- [ ] **SETUP-01**: `hq doctor` checks iTerm2 is running, Python API is enabled, tmux is installed, and all dependencies are present
- [ ] **SETUP-02**: Config file created at `~/.config/hq/config.yaml` with schema validation via Pydantic

### Layout & Sidebar

- [ ] **LAYOUT-01**: `hq` launches a split-pane iTerm2 layout: Rich TUI sidebar (left) + tmux agent panel (right)
- [ ] **LAYOUT-02**: Sidebar shows all profiles, projects, and active sessions in a navigable tree view
- [ ] **LAYOUT-03**: User can navigate sidebar with keyboard (j/k to move, Enter to select, q to quit)
- [ ] **LAYOUT-04**: Selecting a session in the sidebar switches the right panel to that agent's tmux window instantly

### Profiles & Projects

- [ ] **PROF-01**: User can create a named profile with a root folder path and color from preset palette
- [ ] **PROF-02**: User can edit and remove existing profiles
- [ ] **PROF-03**: User can register and unregister projects within a profile (any subfolder under profile root)
- [ ] **PROF-04**: Profiles show color indicators in the sidebar tree

### Agent Sessions

- [ ] **SESS-01**: User can launch Claude Code, Codex, or other CLI agents in any registered project
- [ ] **SESS-02**: Each agent runs in its own tmux window within the right panel
- [ ] **SESS-03**: Session launch offers "new session" or "resume" — resume shows list of recent sessions with timestamps
- [ ] **SESS-04**: Session resume correctly follows JSONL compaction chains via `parentUuid`
- [ ] **SESS-05**: User can run multiple agents concurrently across projects and within the same project
- [ ] **SESS-06**: Process cleanup on exit — all tmux sessions and agent processes terminated, no orphans

### Status & Monitoring

- [ ] **STAT-01**: Agent state tracked via Claude Code hooks (working, waiting for approval, idle, errored)
- [ ] **STAT-02**: Sidebar shows status indicators next to each session reflecting current agent state
- [ ] **STAT-03**: Cross-profile overview visible directly in the sidebar tree (all profiles, all sessions, all states)
- [ ] **STAT-04**: `hq inspect <project>` shows project's CLAUDE.md rules, loaded skills, hooks, and MCP servers

## v2 Requirements

Deferred to future release. Tracked but not in current roadmap.

### Automation

- **AUTO-01**: Autopilot routing between agents (route tasks to appropriate agent automatically)
- **AUTO-02**: Session persistence across terminal restarts (reconnect to running agents)

### Distribution

- **DIST-01**: Homebrew tap for easy installation (`brew install hq`)

## Out of Scope

Explicitly excluded. Documented to prevent scope creep.

| Feature | Reason |
|---------|--------|
| Web-based terminal (xterm.js) | Real iTerm2 terminal experience is non-negotiable — user prefers native terminal |
| Separate GUI app (Electron/Tauri) | Everything stays in iTerm2, no external window |
| Cross-platform support | iTerm2 is macOS only — that's the target platform |
| Plugin / extensibility framework | Premature abstraction — ship opinionated defaults, YAML is the extension point |
| Auto-discovery of projects | Explicit > implicit — avoids noise from non-project folders |
| Onboarding wizard | Power user tool — empty state is fine, user adds profiles manually |
| Real-time token cost tracking | Claude Code has `/status` and `/cost` commands — don't duplicate |

## Traceability

Which phases cover which requirements. Updated during roadmap creation.

| Requirement | Phase | Status |
|-------------|-------|--------|
| SETUP-01 | Phase 1 | Pending |
| SETUP-02 | Phase 1 | Pending |
| LAYOUT-01 | Phase 2 | Pending |
| LAYOUT-02 | Phase 2 | Pending |
| LAYOUT-03 | Phase 2 | Pending |
| LAYOUT-04 | Phase 2 | Pending |
| PROF-01 | Phase 2 | Pending |
| PROF-02 | Phase 2 | Pending |
| PROF-03 | Phase 2 | Pending |
| PROF-04 | Phase 2 | Pending |
| SESS-01 | Phase 3 | Pending |
| SESS-02 | Phase 3 | Pending |
| SESS-03 | Phase 3 | Pending |
| SESS-04 | Phase 3 | Pending |
| SESS-05 | Phase 3 | Pending |
| SESS-06 | Phase 3 | Pending |
| STAT-01 | Phase 4 | Pending |
| STAT-02 | Phase 4 | Pending |
| STAT-03 | Phase 4 | Pending |
| STAT-04 | Phase 4 | Pending |

**Coverage:**
- v1 requirements: 20 total
- Mapped to phases: 20
- Unmapped: 0 ✓

---
*Requirements defined: 2026-04-07*
*Last updated: 2026-04-07 after UX model revision (sidebar+tmux)*
