# Roadmap: HQ — Agent Session Headquarters

## Overview

Four phases deliver the complete product. Phase 1 builds the scaffold and precondition checking that everything depends on. Phase 2 delivers color-coded iTerm2 windows per profile — the first visible feature. Phase 3 delivers the core product value: launching agents, resuming sessions, and running multiple concurrently without orphaned processes. Phase 4 closes the loop with hook-driven status badges and the cross-profile visibility that makes the whole system observable.

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [ ] **Phase 1: Foundation** - Project scaffold, config system, and `hq doctor` precondition checks
- [ ] **Phase 2: Profiles & Windows** - Profile CRUD and color-coded iTerm2 window management
- [ ] **Phase 3: Agent Sessions** - Launch, resume, concurrency, and orphan-free process cleanup
- [ ] **Phase 4: Status & Visibility** - Hook-driven tab badges, cross-profile overview, and config inspector

## Phase Details

### Phase 1: Foundation
**Goal**: The project is installable and correctly detects whether it can run
**Depends on**: Nothing (first phase)
**Requirements**: SETUP-01, SETUP-02
**Success Criteria** (what must be TRUE):
  1. `hq doctor` prints a clear pass/fail for each precondition (iTerm2 running, Python API enabled, dependencies present)
  2. `~/.config/hq/config.yaml` is created on first run with schema validation via Pydantic rejecting invalid configs with clear errors
  3. Config file survives concurrent writes (atomic rename + filelock) without corruption
**Plans**: TBD

### Phase 2: Profiles & Windows
**Goal**: Users can manage profiles and open a color-coded iTerm2 window for any profile
**Depends on**: Phase 1
**Requirements**: PROF-01, PROF-02, PROF-03, PROF-04, PROF-05
**Success Criteria** (what must be TRUE):
  1. User can create a named profile with a root folder and choose a color from the preset palette
  2. User can edit and remove existing profiles
  3. `hq open` shows an interactive profile picker listing all profiles with color indicators
  4. User can register and unregister projects within a profile
  5. Opening a profile creates a dedicated iTerm2 window with that profile's color tint applied
**Plans**: TBD
**UI hint**: yes

### Phase 3: Agent Sessions
**Goal**: Users can launch agents in any registered project, resume prior sessions, run multiple concurrently, and exit without orphan processes
**Depends on**: Phase 2
**Requirements**: SESS-01, SESS-02, SESS-03, SESS-04, SESS-05, SESS-06
**Success Criteria** (what must be TRUE):
  1. User can launch Claude Code, Codex, or another CLI agent in any registered project — the agent opens in a new iTerm2 tab within the profile window
  2. Session launch prompts "new session" or "resume" — resume lists recent sessions with timestamps and correctly follows JSONL compaction chains
  3. Multiple agents can run concurrently across projects and within the same project, each in its own tab
  4. Exiting `hq` terminates all agent processes via psutil with no orphans left running
**Plans**: TBD

### Phase 4: Status & Visibility
**Goal**: Users can see what every agent is doing at a glance and inspect any project's config
**Depends on**: Phase 3
**Requirements**: STAT-01, STAT-02, STAT-03, STAT-04
**Success Criteria** (what must be TRUE):
  1. Claude Code hook events (working, waiting for approval, idle, errored) update agent state in real time
  2. iTerm2 tab titles display status badges reflecting the current agent state
  3. `hq status` shows a cross-profile table of all running agents with their current states
  4. `hq inspect <project>` displays the project's CLAUDE.md rules, loaded skills, hooks, and MCP servers
**Plans**: TBD
**UI hint**: yes

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2 → 3 → 4

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Foundation | 0/? | Not started | - |
| 2. Profiles & Windows | 0/? | Not started | - |
| 3. Agent Sessions | 0/? | Not started | - |
| 4. Status & Visibility | 0/? | Not started | - |
