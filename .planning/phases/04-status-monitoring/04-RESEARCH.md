# Phase 4: Status & Monitoring - Research

**Researched:** 2026-04-07
**Domain:** Event-file polling, psutil PID walking, libtmux cross-profile scanning, Rich inspector panels
**Confidence:** HIGH

---

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**D-01:** Poll `~/.claude-control/events/` directory every 2 seconds from the sidebar's Rich Live refresh loop. No filesystem watchers, no new dependencies.

**D-02:** Match event files to managed sessions by tmux pane PID — libtmux gets the shell PID for each tmux window, psutil walks child processes to find Claude's PID, which maps to `events/{PID}.json`.

**D-03:** Clean stale event files on sidebar startup (remove files where PID no longer exists) and skip dead-PID files during periodic polls.

**D-04:** Four agent states derived from existing hook events — no new hooks needed:
- **Working** = last event is `UserPromptSubmit` (agent is thinking/acting)
- **Idle** = last event is `Stop` (agent waiting for user input)
- **Offline** = last event is `SessionEnd`
- **Errored** = PID no longer running but no `SessionEnd` event received

**D-05:** No `PermissionRequest` hook in v1. "Waiting for approval" state deferred.

**D-06:** Colored dot/symbol per state:
- `●` green filled circle = working
- `○` yellow hollow circle = idle
- `✘` red cross = errored
- `◌` dim dotted circle = offline

**D-07:** Compact status counts in profile header: `● PERSONAL  (3: 2● 1○)`

**D-08:** Errored sessions get badge only — no auto-select, no notification sounds.

**D-09:** Summary footer in each sidebar instance — below the profile's project tree, a separator line and compact lines for other running profiles: `● BUSINESS   2 agents (2●)`. Read-only awareness, no navigation.

**D-10:** Discover other profiles by scanning tmux sessions matching `hq-*` pattern via `libtmux.Server().sessions`.

**D-11:** `hq inspect <project>` is a standalone CLI command (not in the sidebar). Outputs Rich-formatted panels: CLAUDE.md summary, Skills list, Hooks list, MCP Servers list.

**D-12:** Discovery walks up directory tree from project path to root, collecting all CLAUDE.md files and skill directories. Shows merged effective configuration with source annotations.

**D-13:** Discovery sources:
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

### Deferred Ideas (OUT OF SCOPE)

- PermissionRequest hook / "waiting for approval" state
- Auto-select on error / notification sounds
- `hq status` standalone command
- JSON output for `hq inspect` with `--json` flag
</user_constraints>

---

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| STAT-01 | Agent state tracked via Claude Code hooks (working, waiting for approval, idle, errored) | Event file schema verified: 5 fields (`event`, `session_id`, `cwd`, `transcript_path`, `ts`). All 4 required states derivable from existing events. PID-to-event-file mapping confirmed via `$PPID` in status-hook.sh. |
| STAT-02 | Sidebar shows status indicators next to each session reflecting current agent state | Current static `◎` at sidebar.py line 173 is the replacement target. Rich markup for colored symbols verified. Badge + header count pattern designed. |
| STAT-03 | Cross-profile overview visible directly in the sidebar tree (all profiles, all sessions, all states) | libtmux 0.55.0 `Server().sessions` API confirmed. `hq-*` session name pattern established. pane_pid returns string needing `int()` conversion — already used in launcher.py:197. |
| STAT-04 | `hq inspect <project>` shows project's CLAUDE.md rules, loaded skills, hooks, and MCP servers | Walk-up discovery verified against real filesystem. MCP config lives in `~/.claude.json` (not `~/.mcp.json`). Settings.json for hooks at `~/.claude/settings.json`. Rich Panel/Syntax components verified. |
</phase_requirements>

---

## Summary

Phase 4 adds live status awareness and configuration inspection to a working sidebar+tmux system. The infrastructure is already in place: `status-hook.sh` writes per-PID JSON event files to `~/.claude-control/events/` on every significant Claude Code lifecycle event. The plan is to read these files on a 2-second timer within the existing `Live` refresh loop, map PIDs to tmux windows via libtmux's `pane_pid` attribute, and render state-specific badge symbols in the existing session nodes.

The primary technical challenge is the polling integration: `readchar.readkey()` blocks indefinitely, so the sidebar keyboard loop must be restructured to use `select.select()` with a 100ms timeout, maintaining a last-poll timestamp to trigger event file scans every 2 seconds. This is a well-understood Unix pattern that avoids new dependencies and works within the existing `Live(screen=True)` context.

The `hq inspect` command is a standalone Typer subcommand that walks the directory tree collecting CLAUDE.md files, skill directories, hook configurations, and MCP server definitions. One important real-world finding: MCP servers on this machine are configured in `~/.claude.json` (not `~/.mcp.json` as CONTEXT.md D-13 assumes) — the inspector must check both locations.

**Primary recommendation:** Build `status.py` as a new module encapsulating all event-file reading and state derivation logic, keeping it independently testable. Integrate into sidebar.py via a `StatusPoller` dataclass that the `run_sidebar()` loop calls on a timer. Build `inspector.py` for all `hq inspect` discovery logic.

---

## Standard Stack

No new dependencies required. All needed tools are already in `pyproject.toml`.

[VERIFIED: pyproject.toml in repo]

### Core (existing, confirmed)
| Library | Version | Purpose | Phase 4 Usage |
|---------|---------|---------|---------------|
| psutil | 7.2.2 | Process monitoring | PID liveness checks for stale event cleanup and Errored state detection |
| libtmux | 0.55.0 | tmux programmatic control | Cross-profile scan via `Server().sessions`, `pane.pane_pid` for PID→window mapping |
| Rich | 14.3.3 | Terminal rendering | Status badges (Text markup), inspector Panels, Panel+Syntax for CLAUDE.md display |
| Typer | 0.24.1 | CLI subcommands | `hq inspect <project>` command registration |
| pathlib | stdlib | File path traversal | CLAUDE.md walk-up, skills directory scanning, event file directory access |

### No New Dependencies
Phase 4 requires zero new packages. `select` (stdlib) handles non-blocking keyboard reads. `json` (stdlib) handles event file parsing.

---

## Architecture Patterns

### Recommended Module Structure

```
src/hq/
├── status.py       # NEW: StatusPoller, AgentStatus enum, event file reading
├── inspector.py    # NEW: hq inspect discovery logic (CLAUDE.md, skills, hooks, MCP)
├── sidebar.py      # EXTEND: integrate StatusPoller, update render functions
├── cli.py          # EXTEND: add hq inspect command
└── (existing modules unchanged)
```

### Pattern 1: Event File to Agent State

The `status-hook.sh` writes one JSON file per Claude process PID to `~/.claude-control/events/{PID}.json`. The file is atomically overwritten on every hook event, so it always represents the most recent state.

**Verified event schema** [VERIFIED: live filesystem inspection of 198 event files]:
```json
{
  "event": "UserPromptSubmit",
  "session_id": "abc-uuid",
  "cwd": "/path/to/project",
  "transcript_path": "/Users/miro/.claude/projects/-path/abc.jsonl",
  "ts": 1775589282
}
```

**State mapping** (D-04) [VERIFIED: hook registration in `~/.claude/settings.json`]:
```python
from enum import Enum

class AgentStatus(Enum):
    WORKING = "working"    # event == "UserPromptSubmit"
    IDLE = "idle"          # event == "Stop"
    OFFLINE = "offline"    # event == "SessionEnd"
    ERRORED = "errored"    # PID not running AND event != "SessionEnd"

BADGE: dict[AgentStatus, str] = {
    AgentStatus.WORKING: "[green]●[/green]",
    AgentStatus.IDLE:    "[yellow]○[/yellow]",
    AgentStatus.ERRORED: "[red]✘[/red]",
    AgentStatus.OFFLINE: "[dim]◌[/dim]",
}

def status_from_event(event_name: str) -> AgentStatus:
    return {
        "UserPromptSubmit": AgentStatus.WORKING,
        "Stop":             AgentStatus.IDLE,
        "SessionEnd":       AgentStatus.OFFLINE,
    }.get(event_name, AgentStatus.WORKING)  # unknown events → assume working
```

**Note on observed events:** The hook is also registered on `SubagentStart`, `PermissionRequest`, and `PostToolUseFailure` [VERIFIED: `~/.claude/settings.json`]. These are not part of the 4-state model (D-04/D-05) but WILL appear in event files. The state mapping must handle unknown events gracefully — treating them as WORKING is correct since they indicate active agent operation.

### Pattern 2: PID Walking (D-02)

[VERIFIED: libtmux 0.55.0 + launcher.py:197 — pane_pid already used in production]

```python
import psutil
import libtmux

def get_pane_pid(pane: libtmux.Pane) -> int | None:
    """Return the shell PID for a tmux pane, or None if unavailable."""
    pid_str = pane.pane_pid  # returns str (tmux format variable)
    if not pid_str:
        return None
    try:
        return int(pid_str)
    except (ValueError, TypeError):
        return None

def find_claude_pid(shell_pid: int) -> int | None:
    """Walk child processes from shell PID to find Claude's process."""
    try:
        proc = psutil.Process(shell_pid)
        for child in proc.children(recursive=True):
            try:
                cmd = " ".join(child.cmdline())
                if "claude" in cmd.lower():
                    return child.pid
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    return None
```

**Performance:** Scanning 9 shell processes + recursive children takes ~83ms [VERIFIED: benchmark on this machine]. For a typical sidebar with 3-5 active sessions, PID walking is well within the 2-second poll budget.

### Pattern 3: Non-Blocking Keyboard Loop with Polling Timer

This is the most architecturally significant change. The current `run_sidebar()` blocks on `readchar.readkey()` indefinitely. For 2-second polling, the loop must use `select.select()` with a short timeout.

[VERIFIED: `readchar._posix_read` source confirms blocking behavior; `select` stdlib confirmed as the non-blocking solution]

```python
import select, sys, time

def run_sidebar(profile: Profile) -> None:
    state = SidebarState()
    poller = StatusPoller(events_dir=Path.home() / ".claude-control" / "events")
    last_poll = 0.0
    POLL_INTERVAL = 2.0
    KEY_TIMEOUT = 0.1  # 100ms select timeout

    # ... setup code (tmux, rebuild_active_windows) ...

    with Live(render_sidebar(profile, state), screen=True, refresh_per_second=10) as live:
        while True:
            # Non-blocking key read with 100ms timeout
            ready = select.select([sys.stdin.fileno()], [], [], KEY_TIMEOUT)
            if ready[0]:
                key = readchar.readkey()
                if key == "q":
                    break
                handle_key(key, state, profile, tmux_session)

            # Poll event files every 2 seconds
            now = time.monotonic()
            if now - last_poll >= POLL_INTERVAL:
                state.agent_statuses = poller.poll(state.active_windows, tmux_session)
                last_poll = now

            live.update(render_sidebar(profile, state))
```

**Important:** `select.select()` on `sys.stdin.fileno()` requires the terminal to be in raw mode (which `Live(screen=True)` already arranges). This is safe within the existing Live context.

### Pattern 4: Cross-Profile Footer (D-09, D-10)

[VERIFIED: libtmux 0.55.0 `server.sessions` API; session naming from launcher.py:73]

```python
def get_other_profile_summaries(own_profile_name: str) -> list[dict]:
    """Scan hq-* tmux sessions (excluding own) and aggregate agent state counts."""
    summaries = []
    try:
        server = libtmux.Server()
        for session in server.sessions:
            sname = session.session_name or ""
            if not sname.startswith("hq-"):
                continue
            profile_name = sname[3:]  # strip "hq-"
            if profile_name.upper() == own_profile_name.upper():
                continue
            # Count agents by reading event files for pane PIDs
            counts = {AgentStatus.WORKING: 0, AgentStatus.IDLE: 0,
                      AgentStatus.ERRORED: 0, AgentStatus.OFFLINE: 0}
            for window in session.windows:
                if window.window_name == "__hq_welcome__":
                    continue
                pane_pid = get_pane_pid(window.active_pane)
                if pane_pid:
                    claude_pid = find_claude_pid(pane_pid)
                    if claude_pid:
                        status = read_agent_status(claude_pid)
                        counts[status] += 1
            summaries.append({"name": profile_name, "counts": counts})
    except Exception:
        pass
    return summaries
```

### Pattern 5: Directory Walk-Up for Inspector (D-12, D-13)

[VERIFIED: live filesystem test shows 3 CLAUDE.md files discovered for hq project]

```python
from pathlib import Path

def collect_claude_mds(project_path: str) -> list[tuple[str, Path]]:
    """Collect CLAUDE.md files walking up from project to filesystem root."""
    results = []
    p = Path(project_path).resolve()
    while True:
        candidate = p / "CLAUDE.md"
        if candidate.exists():
            level = "project" if p == Path(project_path).resolve() else "parent"
            results.append((level, candidate))
        if p.parent == p:
            break
        p = p.parent
    global_md = Path.home() / ".claude" / "CLAUDE.md"
    if global_md.exists():
        results.append(("global", global_md))
    return results  # project first, then parents, then global
```

### Pattern 6: MCP Server Discovery

[VERIFIED: real filesystem — `~/.claude.json` has `mcpServers` key; `~/.mcp.json` does NOT exist; `.mcp.json` project-level does NOT exist for hq]

**Critical gap in D-13:** CONTEXT.md specifies `~/.claude/.mcp.json` as the MCP config location. On this machine, MCP servers are in `~/.claude.json` (user-level Claude Code state file). The inspector should check BOTH locations:

```python
def discover_mcp_servers(project_path: str) -> list[tuple[str, dict]]:
    """Discover MCP server configurations from all known locations."""
    servers = []
    # 1. Project-level .mcp.json (D-13, spec'd location)
    project_mcp = Path(project_path) / ".mcp.json"
    if project_mcp.exists():
        try:
            data = json.loads(project_mcp.read_text())
            for name, cfg in data.get("mcpServers", {}).items():
                servers.append(("project", name, cfg))
        except (json.JSONDecodeError, OSError):
            pass
    # 2. ~/.claude.json (actual location on this machine)
    user_claude_json = Path.home() / ".claude.json"
    if user_claude_json.exists():
        try:
            data = json.loads(user_claude_json.read_text())
            for name, cfg in data.get("mcpServers", {}).items():
                servers.append(("global (~/.claude.json)", name, cfg))
        except (json.JSONDecodeError, OSError):
            pass
    # 3. ~/.claude/.mcp.json (D-13 spec'd fallback, may not exist)
    global_mcp = Path.home() / ".claude" / ".mcp.json"
    if global_mcp.exists():
        try:
            data = json.loads(global_mcp.read_text())
            for name, cfg in data.get("mcpServers", {}).items():
                servers.append(("global (~/.claude/.mcp.json)", name, cfg))
        except (json.JSONDecodeError, OSError):
            pass
    return servers
```

### Anti-Patterns to Avoid

- **Filesystem watcher libraries (watchdog, inotify):** D-01 explicitly forbids them. Polling is correct and dependency-free.
- **Thread-based polling:** A background thread calling `poller.poll()` every 2 seconds introduces shared-state complexity. Use the single-threaded `select.select()` timer pattern instead.
- **Blocking readkey() in the poll loop:** The current `readchar.readkey()` blocks. Replacing the `while True:` loop body with `select.select([stdin], [], [], 0.1)` is the correct fix.
- **Walking the full process tree on every poll cycle:** `psutil.process_iter()` over all processes is slow. Instead, keep a cache of `{window_name: claude_pid}` and only re-walk when a window appears or disappears.
- **Assuming `~/.mcp.json` exists:** On this machine it doesn't. Defensive existence checking is required.

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Non-blocking keyboard with timeout | Custom termios + select wrapper | `select.select([sys.stdin.fileno()], [], [], timeout)` + `readchar.readkey()` | stdlib, zero dependency, proven pattern |
| Process PID walking | `subprocess.check_output('ps')` parser | `psutil.Process(pid).children(recursive=True)` | Already a project dependency; handles race conditions, PID reuse, permission errors |
| tmux session enumeration | `subprocess.run('tmux ls')` parser | `libtmux.Server().sessions` | Already a project dependency; returns structured objects |
| Rich terminal styling | ANSI escape codes | Rich markup `[green]●[/green]` | Already a project dependency; handles terminal capability detection |
| JSON event file parsing | regex-based field extraction | `json.loads(path.read_text())` | Standard library; event files use well-known schema |

**Key insight:** Phase 4 adds zero new dependencies. Every capability needed — PID walking, tmux scanning, terminal rendering — is already in the locked stack.

---

## Common Pitfalls

### Pitfall 1: readchar.readkey() Blocks — Polling Never Fires

**What goes wrong:** The existing `run_sidebar()` loop calls `readchar.readkey()` which blocks indefinitely waiting for keyboard input. If the user sits idle, the 2-second poll timer never fires and agent status badges never update.

**Why it happens:** `readchar._posix_read` uses `sys.stdin.read(1)` with no timeout [VERIFIED: source inspection].

**How to avoid:** Replace the blocking call with `select.select([sys.stdin.fileno()], [], [], 0.1)`. Only call `readchar.readkey()` when `select` reports stdin is ready. Check the poll timer on every iteration regardless.

**Warning signs:** Status badges appear to freeze mid-session; tests that mock `readchar.readkey()` pass but live behavior doesn't update.

### Pitfall 2: pane_pid Returns a String, Not an Integer

**What goes wrong:** `pane.pane_pid` returns a string (tmux format variable), not an int. Passing it directly to `psutil.Process()` raises `TypeError: pid must be an integer`.

**Why it happens:** libtmux maps tmux format strings as Python string attributes [VERIFIED: libtmux.formats.PANE_FORMATS; existing usage at launcher.py:197-200 shows `int(pid_str)` conversion].

**How to avoid:** Always wrap: `int(pane.pane_pid)`. Guard with `try/except (ValueError, TypeError)`. The launcher already demonstrates this pattern.

### Pitfall 3: Stale Event Files from Previous Sessions (D-03)

**What goes wrong:** `~/.claude-control/events/` accumulates hundreds of files from past sessions (198 files found, 185 with dead PIDs). On startup, the sidebar could briefly show all dead sessions as "Errored" before cleanup runs.

**Why it happens:** `status-hook.sh` writes new files but never deletes old ones.

**How to avoid:** At `StatusPoller` initialization (sidebar startup), scan the directory once and delete files where the PID no longer exists (`not psutil.pid_exists(int(stem))`). During periodic polls, skip files with dead PIDs without deleting them (cheaper, D-03).

**Warning signs:** Sidebar flashes multiple red `✘` badges on first render then stabilizes.

### Pitfall 4: Hook Events Beyond the 4-State Model

**What goes wrong:** Status-hook.sh is registered on more events than CONTEXT.md documents: `SubagentStart`, `PermissionRequest`, and `PostToolUseFailure` also trigger it [VERIFIED: `~/.claude/settings.json`]. An event file might contain `{"event": "SubagentStart", ...}` which is not in the D-04 state map.

**Why it happens:** The hook was extended after the CONTEXT.md was written, or the documentation was intentionally limited to the 4 core events.

**How to avoid:** Treat unmapped events as WORKING (agent is active). Use `.get(event_name, AgentStatus.WORKING)` in the lookup table. This is correct semantically — `SubagentStart` and `PostToolUseFailure` both indicate the agent is running.

### Pitfall 5: MCP Config Location Mismatch

**What goes wrong:** CONTEXT.md D-13 specifies `~/.claude/.mcp.json` as the global MCP config location. On this machine, MCP servers are configured in `~/.claude.json` (Claude Code's user state file) [VERIFIED: filesystem inspection]. If the inspector only checks `~/.mcp.json` and `~/.claude/.mcp.json`, it will show 0 MCP servers for most users.

**Why it happens:** Claude Code stores MCP config in `~/.claude.json` under the `mcpServers` key, not in a separate `.mcp.json` file. The `.mcp.json` convention exists but may not be universally adopted.

**How to avoid:** Check all three locations: `{project}/.mcp.json`, `~/.claude.json` (primary), and `~/.claude/.mcp.json` (fallback). Label each source clearly in the inspector output.

### Pitfall 6: `__hq_welcome__` Window in Cross-Profile Scan

**What goes wrong:** Every hq tmux session has a `__hq_welcome__` sentinel window (from launcher.py). When scanning cross-profile sessions, this window has no agent PID and will add noise to the count or cause spurious `find_claude_pid()` calls.

**Why it happens:** Established pattern from Phase 3 (sentinel prevents empty session). Cross-profile scan code must apply the same exclusion logic as sidebar's own window handling.

**How to avoid:** `if window.window_name == "__hq_welcome__": continue` in the cross-profile scan loop.

### Pitfall 7: Rich Live + tty Mode in select.select

**What goes wrong:** `select.select([sys.stdin.fileno()], ...)` may behave unexpectedly if stdin is not a tty (e.g., in tests or when stdin is redirected). Tests that call `run_sidebar()` directly will hit `termios` errors.

**Why it happens:** `select.select` on a non-tty file descriptor can raise `OSError` or return unexpected results.

**How to avoid:** The keyboard loop in `run_sidebar()` is already untestable directly (Live + tty). Tests should target `handle_key()`, `StatusPoller.poll()`, and `render_sidebar()` independently. The `run_sidebar()` function itself stays an integration entry point tested manually.

---

## Code Examples

### StatusPoller Data Class

```python
# src/hq/status.py
import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
import psutil

EVENTS_DIR = Path.home() / ".claude-control" / "events"

class AgentStatus(Enum):
    WORKING = "working"
    IDLE    = "idle"
    OFFLINE = "offline"
    ERRORED = "errored"

# Rich markup badge per status (D-06)
BADGE: dict[AgentStatus, str] = {
    AgentStatus.WORKING: "[green]●[/green]",
    AgentStatus.IDLE:    "[yellow]○[/yellow]",
    AgentStatus.ERRORED: "[red]✘[/red]",
    AgentStatus.OFFLINE: "[dim]◌[/dim]",
}

_EVENT_TO_STATUS: dict[str, AgentStatus] = {
    "UserPromptSubmit": AgentStatus.WORKING,
    "Stop":             AgentStatus.IDLE,
    "SessionEnd":       AgentStatus.OFFLINE,
}

@dataclass
class StatusPoller:
    events_dir: Path = field(default_factory=lambda: EVENTS_DIR)
    # Cache: window_name -> claude_pid (avoids full process tree walk every poll)
    _pid_cache: dict[str, int] = field(default_factory=dict, init=False)

    def cleanup_stale(self) -> None:
        """Remove event files for dead PIDs (called once at startup, D-03)."""
        for path in self.events_dir.glob("*.json"):
            try:
                pid = int(path.stem)
                if not psutil.pid_exists(pid):
                    path.unlink(missing_ok=True)
            except (ValueError, OSError):
                pass

    def poll(
        self,
        active_windows: dict[str, str],  # window_name -> project_name
        tmux_session: object | None,
    ) -> dict[str, AgentStatus]:
        """Return {window_name: AgentStatus} for all active windows."""
        result: dict[str, AgentStatus] = {}
        for wname in active_windows:
            pid = self._resolve_claude_pid(wname, tmux_session)
            if pid is None:
                result[wname] = AgentStatus.OFFLINE
                continue
            result[wname] = self._read_status(pid)
        return result

    def _resolve_claude_pid(self, window_name: str, tmux_session: object | None) -> int | None:
        """Get Claude's PID for a tmux window (with caching)."""
        if window_name in self._pid_cache:
            pid = self._pid_cache[window_name]
            if psutil.pid_exists(pid):
                return pid
            del self._pid_cache[window_name]
        # Walk tmux pane tree to find claude child process
        if tmux_session is None:
            return None
        try:
            for win in tmux_session.windows:  # type: ignore[attr-defined]
                if win.window_name != window_name:
                    continue
                pane = win.active_pane
                if pane is None:
                    continue
                pid_str = pane.pane_pid
                if not pid_str:
                    continue
                shell_pid = int(pid_str)
                claude_pid = _find_claude_child(shell_pid)
                if claude_pid:
                    self._pid_cache[window_name] = claude_pid
                    return claude_pid
        except Exception:
            pass
        return None

    def _read_status(self, claude_pid: int) -> AgentStatus:
        """Read status from event file for a given Claude PID."""
        event_file = self.events_dir / f"{claude_pid}.json"
        if not event_file.exists():
            # PID running but no event file yet = session just starting
            return AgentStatus.WORKING
        if not psutil.pid_exists(claude_pid):
            # Process is dead
            try:
                data = json.loads(event_file.read_text())
                if data.get("event") == "SessionEnd":
                    return AgentStatus.OFFLINE
            except (json.JSONDecodeError, OSError):
                pass
            return AgentStatus.ERRORED
        try:
            data = json.loads(event_file.read_text())
            return _EVENT_TO_STATUS.get(data.get("event", ""), AgentStatus.WORKING)
        except (json.JSONDecodeError, OSError):
            return AgentStatus.WORKING


def _find_claude_child(shell_pid: int) -> int | None:
    """Walk psutil child tree from shell PID to find claude process."""
    try:
        proc = psutil.Process(shell_pid)
        for child in proc.children(recursive=True):
            try:
                cmd = " ".join(child.cmdline())
                if "claude" in cmd.lower():
                    return child.pid
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    return None
```

### Sidebar Badge Rendering Update

```python
# In sidebar.py _render_project_list(), replace static ◎ with dynamic badge
from hq.status import BADGE, AgentStatus

# Current (to be replaced):
session_label = f"[green]◎[/green] {wname}"

# Replacement (Phase 4):
agent_status = state.agent_statuses.get(wname, AgentStatus.OFFLINE)
badge = BADGE[agent_status]
session_label = f"{badge} {wname}"
```

### Profile Header Count (D-07)

```python
def _build_status_summary(statuses: dict[str, AgentStatus]) -> str:
    """Build compact status count string: '(3: 2● 1○)'."""
    total = len(statuses)
    if total == 0:
        return ""
    working = sum(1 for s in statuses.values() if s == AgentStatus.WORKING)
    idle    = sum(1 for s in statuses.values() if s == AgentStatus.IDLE)
    errored = sum(1 for s in statuses.values() if s == AgentStatus.ERRORED)
    parts = []
    if working: parts.append(f"{working}[green]●[/green]")
    if idle:    parts.append(f"{idle}[yellow]○[/yellow]")
    if errored: parts.append(f"{errored}[red]✘[/red]")
    inner = " ".join(parts) if parts else "[dim]◌[/dim]"
    return f"({total}: {inner})"
```

### Inspector Command (hq inspect)

```python
# In cli.py — add this command
@app.command()
def inspect(
    project: Annotated[str, typer.Argument(help="Absolute path to the project directory")],
) -> None:
    """Show effective Claude Code configuration for a project."""
    from hq.inspector import run_inspector
    run_inspector(project)
```

---

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| inotify/FSEvents filesystem watchers | 2-second polling (D-01) | Project decision | Zero new dependencies; acceptable latency for human-speed awareness |
| readchar.readkey() blocking loop | select.select() with timeout | Phase 4 (this phase) | Enables periodic background polling without threads |
| Static `◎` dot | State-specific badge symbol | Phase 4 (this phase) | Real-time agent awareness without leaving the terminal |

---

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Unmapped events (SubagentStart, PermissionRequest, PostToolUseFailure) should map to WORKING state | Architecture Patterns / Pattern 1 | If wrong mapping chosen, badge shows incorrect state during subagent runs; LOW risk as WORKING is the safest default |
| A2 | `~/.claude.json` mcpServers key is the primary MCP config location for most Claude Code users | Common Pitfalls / Pitfall 5 | If the project-level `.mcp.json` convention becomes standard, the inspector won't find those servers — LOW risk since we check both |
| A3 | `psutil.Process(shell_pid).children(recursive=True)` reliably identifies the Claude process by "claude" in cmdline | Architecture Patterns / Pattern 2 | If Claude Code is launched under a wrapper script that doesn't contain "claude" in path, PID matching fails; MEDIUM risk |

---

## Open Questions

1. **SidebarState extension for agent_statuses**
   - What we know: `SidebarState` is a `@dataclass`; adding `agent_statuses: dict[str, AgentStatus]` field is straightforward
   - What's unclear: Whether to default to empty dict (no badges shown until first poll) or pre-populate with OFFLINE for all active_windows
   - Recommendation: Default empty dict; render OFFLINE badge for any window not in `agent_statuses` dict

2. **Footer separator styling (Claude's Discretion)**
   - What we know: CONTEXT.md leaves separator styling to implementation
   - What's unclear: Whether to use a Rich Rule, a Text line, or a Panel section separator
   - Recommendation: Rich `Rule` with dim styling — clean visual separation without panel nesting complexity

3. **CLAUDE.md summary format (Claude's Discretion)**
   - What we know: The hq CLAUDE.md is 12,313 bytes — showing the full content in a panel would overflow
   - What's unclear: Whether to show first N lines, extract `##` headings, or count lines only
   - Recommendation: Show first 20 lines with `[dim](+N more lines)[/dim]` footer, plus a heading list extracted via `re.findall(r'^#{1,3}\s+(.+)', content, re.MULTILINE)` — gives the user enough context to know what's there

---

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| libtmux | Cross-profile scan, PID resolution | ✓ | 0.55.0 | — |
| psutil | PID liveness, child process walking | ✓ | 7.2.2 | — |
| Rich | Badge rendering, inspector panels | ✓ | 14.3.3 (via Typer) | — |
| `~/.claude-control/events/` | Status polling | ✓ | 198 files present | Empty dir → all sessions show OFFLINE |
| `~/.claude/settings.json` | Hooks inspector | ✓ | Exists | Empty state messaging |
| `~/.claude.json` | MCP inspector | ✓ | Exists (4 servers) | Empty state messaging |
| `~/.claude/skills/` | Skills inspector | ✓ | ~30 skills present | Empty state messaging |
| tmux server | Live cross-profile scan | Not running (no active sessions) | — | Returns empty footer |

**Missing dependencies with no fallback:** None — all required components are present.

**Missing dependencies with fallback:** tmux server not currently running, but the code handles `libtmux.Server()` exceptions gracefully (empty footer).

---

## Validation Architecture

> `nyquist_validation: false` in `.planning/config.json` — this section is SKIPPED.

---

## Security Domain

> `security_enforcement` not set in config → treated as enabled.

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | No | No auth in this phase |
| V3 Session Management | No | No new sessions |
| V4 Access Control | No | No new access paths |
| V5 Input Validation | Yes | `project` path argument: validate it exists and is a directory before walking |
| V6 Cryptography | No | No crypto |

### Known Threat Patterns

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Path traversal via `hq inspect ../../etc` | Tampering | `Path(project).resolve()` + existence check before walking |
| Event file JSON injection (malformed event file) | Tampering | `json.loads()` in try/except; ignore malformed files |
| PID integer overflow in event file stem | Tampering | `int(stem)` in try/except ValueError; skip non-integer filenames |
| Stale PID reuse (dead PID reused by unrelated process) | Elevation of Privilege | Check both `pid_exists()` AND event file `cwd` matches expected project path |

---

## Sources

### Primary (HIGH confidence)
- `~/.claude-control/hooks/status-hook.sh` — live hook script; confirmed `$PPID` keying and 5-field JSON schema
- `~/.claude-control/events/` — 198 live event files; confirmed schema, event types, and PID distribution
- `~/.claude/settings.json` — confirmed hook registrations on 8 event types
- `~/.claude.json` — confirmed `mcpServers` key with 4 configured servers
- `src/hq/sidebar.py` — confirmed blocking `readchar.readkey()` at line 492; session badge at line 173
- `src/hq/launcher.py:197-200` — confirmed `pane.pane_pid` string-to-int pattern already in production
- libtmux 0.55.0 `formats.PANE_FORMATS` — confirmed `pane_pid` as registered format variable [VERIFIED: uv run]
- psutil benchmark — 83ms for 9 shell processes + recursive children [VERIFIED: local benchmark]
- 182/182 tests passing baseline [VERIFIED: `uv run pytest`]

### Secondary (MEDIUM confidence)
- readchar source `_posix_read` — blocking behavior confirmed by source inspection
- `select.select()` with stdin fd — non-blocking pattern confirmed; works within Rich Live tty context

### Tertiary (LOW confidence — [ASSUMED])
- A3: "claude" reliably appears in Claude Code's cmdline — inferred from process tree inspection showing `2.1.92` as process name with `claude` in command

---

## Metadata

**Confidence breakdown:**
- Event file schema: HIGH — verified against 198 live files
- PID walking pattern: HIGH — existing code in launcher.py proves it works
- Non-blocking keyboard loop: HIGH — stdlib select.select, verified pattern
- MCP config location: MEDIUM — verified on this machine; other machines may differ
- Inspector CLAUDE.md summary format: LOW — implementation choice (Claude's Discretion)

**Research date:** 2026-04-07
**Valid until:** 2026-05-07 (stable stack, short validity due to Claude Code hook format potentially changing)
