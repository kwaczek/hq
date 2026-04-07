# Phase 4: Status & Monitoring - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-04-07
**Phase:** 04-status-monitoring
**Areas discussed:** Status detection & state mapping, Sidebar status badges, Cross-profile overview, Config inspector (hq inspect)

---

## Status Detection & State Mapping

| Option | Description | Selected |
|--------|-------------|----------|
| Poll event files | Sidebar polls ~/.claude-control/events/ every 1-2 seconds. Simple, no new dependencies. | ✓ |
| Filesystem watch (kqueue) | Use kqueue/FSEvents to watch events directory. More responsive but adds complexity. | |
| You decide | Claude picks best approach. | |

**User's choice:** Poll event files
**Notes:** Matches the existing hook write pattern and Rich Live refresh loop.

---

### Hook-to-State Mapping

| Option | Description | Selected |
|--------|-------------|----------|
| 4 states from existing hooks | Working/Idle/Offline/Errored from UserPromptSubmit, Stop, SessionEnd, PID-dead. No new hooks. | ✓ |
| 5 states with PermissionRequest | Add PermissionRequest hook for "waiting" state. More granular but requires settings.json change. | |
| 3 simple states | Just active/idle/offline. Minimal but misses useful info. | |

**User's choice:** 4 states from existing hooks
**Notes:** No PermissionRequest hook needed for v1. "Waiting for approval" deferred.

---

### PID Matching

| Option | Description | Selected |
|--------|-------------|----------|
| Match by tmux pane PID | libtmux gets pane PID, psutil walks children, matches to events/{PID}.json | ✓ |
| Match by cwd + session_id | Compare project path to cwd in event files. Less direct. | |
| You decide | Claude picks most reliable approach. | |

**User's choice:** Match by tmux pane PID
**Notes:** Uses existing libtmux + psutil infrastructure.

---

### Poll Rate

| Option | Description | Selected |
|--------|-------------|----------|
| Every 2 seconds | Matches Rich Live refresh rate. Light on filesystem reads. | ✓ |
| Every 1 second | More responsive but doubles reads. | |
| Every 5 seconds | Very light but feels sluggish. | |

**User's choice:** Every 2 seconds

---

### Stale File Cleanup

| Option | Description | Selected |
|--------|-------------|----------|
| Clean on startup + periodic sweep | Remove event files where PID no longer exists. | ✓ |
| Never clean, just filter | Read all files, filter by active PIDs. Simpler but grows unbounded. | |
| You decide | Claude picks strategy. | |

**User's choice:** Clean on startup + periodic sweep

---

## Sidebar Status Badges

| Option | Description | Selected |
|--------|-------------|----------|
| Colored dots with state symbol | ● working (green), ○ idle (yellow), ✘ errored (red), ◌ offline (dim) | ✓ |
| Emoji badges | 🟢/🟡/🔴/⚫ — more distinct but depends on emoji rendering | |
| Text labels | [working]/[idle]/[err]/[off] — explicit but noisy | |

**User's choice:** Colored dots with state symbol
**Notes:** Consistent with existing green dot pattern. Scannable at a glance.

---

### Status Summary

| Option | Description | Selected |
|--------|-------------|----------|
| Compact counts in header | Below profile name: "● PERSONAL (3: 2● 1○)" | ✓ |
| No summary, just badges | Keep header clean — just profile name and dot | |
| You decide | Claude picks based on space | |

**User's choice:** Compact counts in header

---

### Error Treatment

| Option | Description | Selected |
|--------|-------------|----------|
| Badge only | Red cross badge is enough. User selects session to investigate. | ✓ |
| Badge + auto-select on error | Auto-switch to errored session. | |
| Badge + notification sound | Terminal bell on error. | |

**User's choice:** Badge only

---

## Cross-Profile Overview

| Option | Description | Selected |
|--------|-------------|----------|
| Summary footer in each sidebar | Compact "Other profiles" section at bottom. Read-only awareness. | ✓ |
| Dedicated hq status command | Keep sidebar single-profile. `hq status` for cross-profile view. | |
| Both footer + command | Footer + command covers both use cases. | |
| Sidebar-only, no cross-profile | Drop STAT-03. Each window shows its own profile only. | |

**User's choice:** Summary footer in each sidebar
**Notes:** Resolves Phase 2 D-11 tension: sidebar stays focused on one profile, footer adds awareness.

---

### Cross-Profile Discovery

| Option | Description | Selected |
|--------|-------------|----------|
| Scan tmux sessions | Filter `hq-*` sessions, list windows, read event files for PIDs. | ✓ |
| Shared state file | Each instance writes to shared status.json. Adds write coordination. | |
| You decide | Claude picks discovery approach. | |

**User's choice:** Scan tmux sessions

---

## Config Inspector (hq inspect)

| Option | Description | Selected |
|--------|-------------|----------|
| Sectioned Rich output | Rich panels for CLAUDE.md, Skills, Hooks, MCP Servers. Standalone CLI command. | ✓ |
| Raw file dump | Cat files with syntax highlighting. | |
| JSON output | Machine-readable JSON with --json flag. | |

**User's choice:** Sectioned Rich output

---

### Discovery Sources

| Option | Description | Selected |
|--------|-------------|----------|
| Project .claude/ + global + parents | Walk up directory tree for CLAUDE.md and skills. Merge with global settings. | ✓ |
| Project-level only | Only project directory. Misses global and parent config. | |
| You decide | Claude picks strategy. | |

**User's choice:** Project .claude/ + global settings + parent directory walk
**Notes:** User pointed out that CLAUDE.md and skills are also inherited from parent directories, matching Claude Code's merge behavior.

---

### Parent Directory Handling

| Option | Description | Selected |
|--------|-------------|----------|
| Merged with source annotations | Walk up tree, show merged result annotated by source (project, parent, global) | ✓ |
| Project-level only | Only show project-level config. Misses inherited config. | |
| You decide | Claude picks display approach. | |

**User's choice:** Show merged with source annotations

---

## Claude's Discretion

- Exact Rich components for inspector panels
- CLAUDE.md content summarization approach
- Poll timing integration with Live refresh loop
- Footer separator styling
- Empty state handling for projects with no CLAUDE.md

## Deferred Ideas

- PermissionRequest hook / "waiting for approval" 5th state
- Auto-select on error / notification sounds
- `hq status` standalone cross-profile CLI command
- `--json` output flag for `hq inspect`
