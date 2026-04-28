# HQ — Agent Session Headquarters

A CLI tool that turns iTerm2 into a unified command center for managing AI coding agent sessions across workspace profiles.

## What It Does

You type `hq open personal` and a color-coded iTerm2 window opens with your projects. You pick a project, launch Claude or Codex, and you're working. Switch profiles, run multiple agents, resume sessions — all from the terminal you already love.

## Features

### Profiles & Projects
- Create named profiles (PERSONAL, BUSINESS, CLIENTS) each mapped to a root folder
- Each profile has a color — applied as iTerm2 tab/window color
- Manually register projects within a profile (any subfolder at any depth)
- Profile picker on `hq open` — lists all profiles with colors

### Agent Sessions
- Launch Claude Code, Codex, or other CLI agents in any project
- Resume previous sessions (reads ~/.claude/projects/ JSONL files, passes --resume)
- Run multiple agents concurrently across projects
- Live status: see which agents are working, idle, or waiting

### Config Inspector
- View any project's CLAUDE.md rules, loaded skills, hooks, and MCP servers
- See cross-project skill dependencies (e.g., n8n using HA skills)

### iTerm2 Integration
- Profile-per-window with distinct color tinting via iTerm2 Python API
- New agent sessions open as tabs or splits within the profile window
- Status badges on tabs showing agent state
- Process cleanup on exit (no orphan agents)

### Session Management
- Switch between running sessions (iTerm2 tabs)
- View session history per project
- Session persistence across terminal restarts

## Stack

- **CLI**: Python (iTerm2 Python API is Python-native)
- **Config**: YAML or TOML file (~/.config/hq/config.yaml)
- **iTerm2 scripting**: iTerm2 Python API (iterm2 pip package)
- **Install**: pip install or brew

## What's NOT in v1

- Autopilot routing between agents (v2)
- GUI beyond what iTerm2 provides
- Cross-platform support (iTerm2 is macOS only — that's fine)
- Plugin system

## User Decisions (from prior discussion)

These preferences were captured and carry forward:

1. **Profile-per-window** — each profile opens its own window, not tabs in one window
2. **Color-coded** — preset palette of 8-12 colors, applied to iTerm2 window/tab
3. **Manual project registration** — no auto-discovery, user picks which folders are projects
4. **Projects scoped to profile root** — projects must be within their profile's folder tree
5. **Config stored locally** — simple config file, not a database
6. **No onboarding wizard** — first run shows empty state, user adds their first profile
7. **Status badges** — minimal indicators for active sessions
8. **Launch-oriented** — selecting a project shows available agents and recent sessions
