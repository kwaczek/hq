# HQ — Agent Session Headquarters

## What This Is

A Python CLI tool that turns iTerm2 into a unified command center for managing AI coding agent sessions. One iTerm2 window splits into two: a persistent Rich TUI sidebar on the left showing all profiles, projects, and live agent status — and a tmux-managed panel on the right where real agent sessions run. Select a session in the sidebar, the right panel switches instantly. You see everything at a glance without leaving your terminal.

## Core Value

One command gets you from terminal to working with an agent in any project — and you never lose track of what's running where.

## Requirements

### Validated

- [x] `hq doctor` checks iTerm2 running, Python API enabled, tmux installed, dependencies present — Validated in Phase 1: Foundation
- [x] Simple config file (~/.config/hq/config.yaml) — Validated in Phase 1: Foundation
- [x] Create named profiles (PERSONAL, BUSINESS, CLIENTS) each mapped to a root folder — Validated in Phase 2: Profiles & Sidebar
- [x] Each profile has a color from a preset palette, applied as visual indicator in the sidebar — Validated in Phase 2: Profiles & Sidebar
- [x] Manually register projects within a profile (any subfolder at any depth under profile root) — Validated in Phase 2: Profiles & Sidebar
- [x] `hq` launches a split-pane iTerm2 layout: sidebar (left) + agent panel (right) — Validated in Phase 2: Profiles & Sidebar
- [x] Sidebar is a Rich TUI showing all profiles, projects, and active sessions in a tree view — Validated in Phase 2: Profiles & Sidebar
- [x] Navigate sidebar with keyboard (j/k, Enter to select, q to quit) — Validated in Phase 2: Profiles & Sidebar
- [x] Launch Claude Code, Codex, or other CLI agents in any registered project — Validated in Phase 3: Agent Sessions
- [x] Session launch offers "new session" or "resume" — resume shows list of recent sessions with timestamps — Validated in Phase 3: Agent Sessions
- [x] Run multiple agents concurrently across projects and within the same project — Validated in Phase 3: Agent Sessions
- [x] Each agent runs in its own tmux window — right panel switches between them via sidebar selection — Validated in Phase 3: Agent Sessions
- [x] Switch between running agent sessions by selecting them in the sidebar — Validated in Phase 3: Agent Sessions
- [x] View session history per project — Validated in Phase 3: Agent Sessions
- [x] Process cleanup on exit — all tmux sessions and agent processes terminated, no orphans — Validated in Phase 3: Agent Sessions

### Active

- [x] Agent status tracking via Claude Code hooks (working, waiting for approval, idle, errored) — Validated in Phase 4: Status & Monitoring
- [x] Status indicators in sidebar next to each session showing agent state — Validated in Phase 4: Status & Monitoring
- [x] Config inspector view — view any project's CLAUDE.md rules, loaded skills, hooks, MCP servers — Validated in Phase 4: Status & Monitoring
- [x] Cross-profile overview visible directly in the sidebar tree — Validated in Phase 4: Status & Monitoring
- [x] Simple config file (~/.config/hq/config.yaml)
- [ ] No onboarding wizard — first run shows empty state, user adds first profile
- [x] `hq doctor` checks iTerm2 running, Python API enabled, tmux installed, dependencies present

### Out of Scope

- Autopilot routing between agents — v2 feature, not core to session management
- Web-based terminal (xterm.js) — real iTerm2 terminal experience is non-negotiable
- Cross-platform support — iTerm2 is macOS only, that's the target
- Plugin system — keep it simple, no extensibility framework
- Auto-discovery of projects — user explicitly registers projects, no scanning
- Session persistence across terminal restarts — v2 if needed
- Separate GUI app (Electron/Tauri) — everything stays in iTerm2

## Context

- User runs 1-2 profiles with 3-6 agents simultaneously, often multiple agents in the same project
- Current pain: manually opening iTerm2 tabs, cd-ing around, losing track of which agents are running where
- User already has extensive Claude Code hooks (status-hook.sh fires on SessionStart, Stop, PermissionRequest, SubagentStart, etc.) — these can feed agent state tracking
- User has a custom statusline.sh that reads session data and API usage
- Claude Code stores session data in ~/.claude/projects/ as JSONL files — session resume reads these
- iTerm2 Python API (iterm2 pip package) for window/pane creation and layout control
- tmux manages agent sessions underneath — enables instant switching without killing sessions
- libtmux (Python) provides programmatic tmux control from the sidebar
- Inspired by CLI Deck's sidebar+panel layout but native terminal instead of web-based xterm.js
- Target user: the developer who built this tooling (dogfooding)

## Constraints

- **Stack**: Python — iTerm2 Python API and libtmux are Python-native
- **Terminal multiplexer**: tmux — manages agent sessions, enables switching without killing processes
- **Config format**: YAML (~/.config/hq/config.yaml) — human-readable, easy to hand-edit
- **Distribution**: pip install or brew — standard Python packaging
- **Platform**: macOS only (iTerm2 dependency)
- **Agent state**: Limited to what hooks and process monitoring can provide — no internal agent APIs exist

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Split-pane layout (sidebar + tmux panel) | Always-visible sidebar is essential for multi-agent awareness. Real terminal > embedded/web terminal. | Validated Phase 2 |
| tmux for agent session management | iTerm2 panes can't swap content; tmux windows can switch instantly while sessions keep running | Validated Phase 2 |
| Rich TUI sidebar | Full control over sidebar rendering, keyboard navigation, live updates. Runs in left iTerm2 pane. | Validated Phase 2 |
| Color-coded profiles | Visual instant recognition of which workspace context a session belongs to | Validated Phase 2 |
| Manual project registration | Explicit > implicit, avoids noise from non-project folders | Validated Phase 2 |
| Python stack | iTerm2 Python API + libtmux are Python-native, zero friction | Validated Phase 1 |
| YAML config | Human-readable, hand-editable, no database overhead | Validated Phase 1 |
| No onboarding wizard | Power user tool, empty state is fine, add profiles manually | Validated Phase 2 |
| Hooks for agent state | Claude Code hooks already fire on state changes — leverage existing infra | Validated Phase 4 |
| New/resume session choice | User wants explicit control, not auto-resume magic | Validated Phase 3 |
| No web terminal (xterm.js) | User prefers real iTerm2 terminal experience over web-based terminal emulation | — Pending |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd-transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd-complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state

---
*Last updated: 2026-04-07 — Phase 4 (Status & Monitoring) complete: StatusPoller with event-file-driven agent state, live sidebar badges, cross-profile footer, non-blocking poll loop, hq inspect command*
