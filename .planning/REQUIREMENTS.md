# Requirements: HQ — Agent Session Headquarters

**Defined:** 2026-04-06
**Core Value:** One command gets you from terminal to working with an agent in any project — and you never lose track of what's running where.

## v1 Requirements

Requirements for initial release. Each maps to roadmap phases.

### Setup & Preconditions

- [ ] **SETUP-01**: `hq doctor` checks iTerm2 is running, Python API is enabled, and all dependencies are present
- [ ] **SETUP-02**: Config file created at `~/.config/hq/config.yaml` with schema validation via Pydantic

### Profiles

- [ ] **PROF-01**: User can create a named profile with a root folder path and color from preset palette
- [ ] **PROF-02**: User can edit and remove existing profiles
- [ ] **PROF-03**: `hq open` shows a profile picker listing all profiles with color indicators
- [ ] **PROF-04**: User can register and unregister projects within a profile (any subfolder under profile root)
- [ ] **PROF-05**: Opening a profile creates a dedicated iTerm2 window with the profile's color tint

### Agent Sessions

- [ ] **SESS-01**: User can launch Claude Code, Codex, or other CLI agents in any registered project
- [ ] **SESS-02**: Launching an agent opens a new iTerm2 tab within the profile window
- [ ] **SESS-03**: Session launch offers "new session" or "resume" — resume shows list of recent sessions with timestamps
- [ ] **SESS-04**: Session resume correctly follows JSONL compaction chains via `parentUuid`
- [ ] **SESS-05**: User can run multiple agents concurrently across projects and within the same project
- [ ] **SESS-06**: Process cleanup on exit — all agent processes terminated via psutil + atexit, no orphans

### Status & Monitoring

- [ ] **STAT-01**: Agent state tracked via Claude Code hooks (working, waiting for approval, idle, errored)
- [ ] **STAT-02**: iTerm2 tab titles show agent status badges reflecting current state
- [ ] **STAT-03**: `hq status` shows cross-profile overview of all running agents with states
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
| GUI beyond iTerm2 | iTerm2's native UI is the interface — no Electron/Tauri/web dashboard |
| Cross-platform support | iTerm2 is macOS only — that's the target platform |
| Plugin / extensibility framework | Premature abstraction — ship opinionated defaults, YAML is the extension point |
| Auto-discovery of projects | Explicit > implicit — avoids noise from non-project folders |
| Onboarding wizard | Power user tool — empty state is fine, user adds profiles manually |
| Real-time token cost tracking | Claude Code has `/status` and `/cost` commands — don't duplicate |
| Web UI / external dashboard | Target user is at their Mac — iTerm2 tab badges + overview cover visibility |

## Traceability

Which phases cover which requirements. Updated during roadmap creation.

| Requirement | Phase | Status |
|-------------|-------|--------|
| SETUP-01 | Phase 1 | Pending |
| SETUP-02 | Phase 1 | Pending |
| PROF-01 | Phase 2 | Pending |
| PROF-02 | Phase 2 | Pending |
| PROF-03 | Phase 2 | Pending |
| PROF-04 | Phase 2 | Pending |
| PROF-05 | Phase 2 | Pending |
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
- v1 requirements: 17 total
- Mapped to phases: 17
- Unmapped: 0

---
*Requirements defined: 2026-04-06*
*Last updated: 2026-04-06 after roadmap creation*
