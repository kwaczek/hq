# HQ — Agent Session Headquarters

## What This Is

A Python CLI tool that turns iTerm2 into a unified command center for managing AI coding agent sessions across workspace profiles. You type `hq open personal` and a color-coded iTerm2 window opens with your projects — pick one, launch Claude or Codex, and you're working. Manages multiple concurrent agents, session resumption, and gives you a visual overview of all active work.

## Core Value

One command gets you from terminal to working with an agent in any project — and you never lose track of what's running where.

## Requirements

### Validated

(None yet — ship to validate)

### Active

- [ ] Create named profiles (PERSONAL, BUSINESS, CLIENTS) each mapped to a root folder
- [ ] Each profile has a color from a preset palette, applied as iTerm2 window tint
- [ ] Manually register projects within a profile (any subfolder at any depth under profile root)
- [ ] Profile picker on `hq open` — lists all profiles with colors
- [ ] Profile-per-window — each profile opens its own iTerm2 window
- [ ] Launch Claude Code, Codex, or other CLI agents in any registered project
- [ ] Session launch offers "new session" or "resume" — resume shows list of recent sessions with timestamps
- [ ] Run multiple agents concurrently across projects and within the same project
- [ ] Each agent session gets its own iTerm2 tab within the profile window
- [ ] Agent status tracking via Claude Code hooks (working, waiting for approval, idle, errored)
- [ ] Status badges on iTerm2 tabs showing agent state
- [ ] Config inspector dashboard — view any project's CLAUDE.md rules, loaded skills, hooks, MCP servers
- [ ] Cross-project overview of entire setup across all profiles
- [ ] Switch between running sessions via iTerm2 tabs
- [ ] View session history per project
- [ ] Process cleanup on exit — no orphan agents
- [ ] Simple config file (~/.config/hq/config.yaml)
- [ ] No onboarding wizard — first run shows empty state, user adds first profile

### Out of Scope

- Autopilot routing between agents — v2 feature, not core to session management
- GUI beyond iTerm2 — iTerm2's native UI is the interface, no custom GUI
- Cross-platform support — iTerm2 is macOS only, that's the target
- Plugin system — keep it simple, no extensibility framework
- Auto-discovery of projects — user explicitly registers projects, no scanning
- Session persistence across terminal restarts — v2 if needed

## Context

- User runs 1-2 profiles with 3-6 agents simultaneously, often multiple agents in the same project
- Current pain: manually opening iTerm2 tabs, cd-ing around, losing track of which agents are running where
- User already has extensive Claude Code hooks (status-hook.sh fires on SessionStart, Stop, PermissionRequest, SubagentStart, etc.) — these can feed agent state tracking
- User has a custom statusline.sh that reads session data and API usage
- Claude Code stores session data in ~/.claude/projects/ as JSONL files — session resume reads these
- iTerm2 Python API (iterm2 pip package) is the native scripting interface for window/tab/color control
- Target user: the developer who built this tooling (dogfooding)

## Constraints

- **Stack**: Python — iTerm2 Python API is Python-native, no fighting the platform
- **Config format**: YAML (~/.config/hq/config.yaml) — human-readable, easy to hand-edit
- **Distribution**: pip install or brew — standard Python packaging
- **Platform**: macOS only (iTerm2 dependency)
- **Agent state**: Limited to what hooks and process monitoring can provide — no internal agent APIs exist

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Profile-per-window | Mental model: one window = one context, less tab confusion | — Pending |
| Color-coded profiles | Visual instant recognition of which workspace you're in | — Pending |
| Manual project registration | Explicit > implicit, avoids noise from non-project folders | — Pending |
| Python stack | iTerm2 Python API is native Python, zero friction | — Pending |
| YAML config | Human-readable, hand-editable, no database overhead | — Pending |
| No onboarding wizard | Power user tool, empty state is fine, add profiles manually | — Pending |
| Hooks for agent state | Claude Code hooks already fire on state changes — leverage existing infra | — Pending |
| New/resume session choice | User wants explicit control, not auto-resume magic | — Pending |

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
*Last updated: 2026-04-06 after initialization*
