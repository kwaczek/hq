# Phase 3: Agent Sessions - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in CONTEXT.md — this log preserves the alternatives considered.

**Date:** 2026-04-07
**Phase:** 03-Agent Sessions
**Areas discussed:** Agent launch flow, Session resume, Concurrency model, Process cleanup

---

## Agent Launch Flow

| Option | Description | Selected |
|--------|-------------|----------|
| Inline menu in sidebar | A small menu appears in the sidebar: New session / Resume session | ✓ |
| Direct launch, default agent | Enter immediately launches Claude Code. Resume via separate keybinding | |
| Always show new/resume choice | Enter always shows two-step flow every time | |

**User's choice:** Inline menu in sidebar
**Notes:** Keeps everything in the TUI, consistent UX

| Option | Description | Selected |
|--------|-------------|----------|
| Claude Code only | Ship with just 'claude'. Simplest, covers primary use case | ✓ |
| Claude Code + Codex | Support 'claude' and 'codex' commands | |
| Configurable agent list | Config defines available agents with launch commands | |

**User's choice:** Claude Code only
**Notes:** v1 focus on primary use case

| Option | Description | Selected |
|--------|-------------|----------|
| Hardcoded command templates | Known agents have built-in command templates | |
| Config-defined commands | Each agent in config has a 'command' field with placeholders | ✓ |
| Auto-detect from PATH | Discover available agents by checking which CLIs are in PATH | |

**User's choice:** Config-defined commands
**Notes:** Extensible without code changes, even though v1 is Claude-only

| Option | Description | Selected |
|--------|-------------|----------|
| Pre-populated default | Config auto-includes 'claude' agent on first run | ✓ |
| User configures manually | Empty agents list, user adds manually | |

**User's choice:** Pre-populated default
**Notes:** Zero friction for primary use case

---

## Session Resume

| Option | Description | Selected |
|--------|-------------|----------|
| Inline sidebar list | Resume selection happens in the sidebar with recent sessions | ✓ |
| Tmux pane picker | Resume selection in the right tmux pane | |
| CLI subcommand | Separate 'hq session resume PROJECT' command | |

**User's choice:** Inline sidebar list
**Notes:** Consistent with launch flow — everything in TUI

| Option | Description | Selected |
|--------|-------------|----------|
| Read Claude session list only | Parse ~/.claude/projects/ for IDs and metadata. Use 'claude --resume' | ✓ |
| Full compaction chain traversal | Follow parentUuid chains for true conversation head | |
| Delegate to Claude Code | Just run 'claude' with --resume, let it handle discovery | |

**User's choice:** Read Claude session list only
**Notes:** Avoids MEDIUM-confidence JSONL compaction format (per STATE.md concern)

| Option | Description | Selected |
|--------|-------------|----------|
| Last 5 sessions | Short, scannable list | |
| Last 10 sessions | More history visible | ✓ |
| All sessions with scroll | Show everything | |

**User's choice:** Last 10 sessions

| Option | Description | Selected |
|--------|-------------|----------|
| Timestamp + first message preview | When started + truncated first message | |
| Timestamp only | Just date/time | |
| Timestamp + duration + message count | Start time, duration, message count | ✓ |

**User's choice:** Timestamp + duration + message count
**Notes:** More metadata for distinguishing sessions

---

## Concurrency Model

| Option | Description | Selected |
|--------|-------------|----------|
| One tmux window per agent | Each agent gets its own window in hq-PROFILE session | ✓ |
| One tmux session per agent | Separate tmux sessions per agent | |
| Tmux panes in one window | All agents as split panes | |

**User's choice:** One tmux window per agent
**Notes:** Clean isolation, sidebar switches attached window

| Option | Description | Selected |
|--------|-------------|----------|
| Sessions nested under projects | Project row expands to show sessions | ✓ |
| Flat session list below projects | Separate 'Active Sessions' section | |
| Sessions replace project rows | Project row becomes expandable | |

**User's choice:** Sessions nested under projects
**Notes:** Hierarchical and clear

| Option | Description | Selected |
|--------|-------------|----------|
| Instant switch | Selecting a session immediately switches tmux window | ✓ |
| Preview then switch | Show preview first, Enter again to switch | |

**User's choice:** Instant switch
**Notes:** Fast and fluid, no confirmation needed

| Option | Description | Selected |
|--------|-------------|----------|
| No limit | Launch as many as you want | ✓ |
| Soft limit with warning | Warn after N agents | |
| Hard limit of 3 per project | Cap at 3 | |

**User's choice:** No limit

---

## Process Cleanup

| Option | Description | Selected |
|--------|-------------|----------|
| Kill all agents and tmux session | Quitting tears down everything | |
| Confirm before killing | Show confirmation prompt | |
| Detach, keep agents running | Sidebar exits, agents survive in tmux | ✓ |

**User's choice:** Detach, keep agents running
**Notes:** tmux philosophy — agents survive sidebar quit

| Option | Description | Selected |
|--------|-------------|----------|
| psutil process tree kill | Walk process tree and kill entire tree | ✓ |
| tmux kill-session only | Just kill tmux session, let SIGHUP propagate | |
| Both: tmux kill + psutil sweep | Belt and suspenders | |

**User's choice:** psutil process tree kill
**Notes:** Used by `hq stop` command, not on sidebar quit

| Option | Description | Selected |
|--------|-------------|----------|
| Fresh each time | No persistent session tracking, clean slate | |
| Persist session state | Track sessions in state file, reconnect on relaunch | |

**User's choice:** Fresh each time (but with reattach — see below)

| Option | Description | Selected |
|--------|-------------|----------|
| Reattach to existing tmux session | Detect surviving session, reattach, rebuild sidebar | ✓ |
| Kill old, start fresh | Kill previous session on launch | |
| Ask: reconnect or fresh? | Prompt user each time | |

**User's choice:** Reattach to existing tmux session
**Notes:** Seamless reconnect — sidebar rebuilds from existing tmux windows

| Option | Description | Selected |
|--------|-------------|----------|
| Yes, add hq stop | Explicit teardown command | ✓ |
| No, cleanup on relaunch only | No separate stop command | |

**User's choice:** Yes, add hq stop
**Notes:** Uses psutil tree kill for thorough cleanup

---

## Claude's Discretion

- Inline menu rendering approach in the sidebar
- tmux window naming convention for agent sessions
- JSONL parsing approach for session metadata
- Session entry formatting in resume list
- Sidebar-to-tmux communication for window switching
- `hq stop` confirmation prompt details
