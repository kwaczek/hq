"""Status polling engine: event file reading, AgentStatus derivation, cross-profile scanning."""

from __future__ import annotations

import importlib.resources
import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

import psutil


# ---------------------------------------------------------------------------
# AgentStatus enum
# ---------------------------------------------------------------------------


class AgentStatus(Enum):
    WORKING = "working"   # last event == "UserPromptSubmit"
    WAITING = "waiting"   # last event == "Notification" (Claude Code's permission/idle prompt)
    IDLE = "idle"         # last event == "Stop"
    OFFLINE = "offline"   # last event == "SessionEnd"
    ERRORED = "errored"   # PID not running AND event != "SessionEnd"


# ---------------------------------------------------------------------------
# BADGE dict: Rich markup per state (per D-06, UI-SPEC)
# ---------------------------------------------------------------------------


BADGE: dict[AgentStatus, str] = {
    AgentStatus.WORKING: "[green]●[/green]",
    AgentStatus.WAITING: "[blue]?[/blue]",
    AgentStatus.IDLE:    "[yellow]○[/yellow]",
    AgentStatus.ERRORED: "[red]✘[/red]",
    AgentStatus.OFFLINE: "[dim]◌[/dim]",
}

# Static badge for agents without status hooks (e.g. Codex)
CODEX_BADGE: str = "[magenta]◆[/magenta]"


# ---------------------------------------------------------------------------
# Event name -> AgentStatus mapping (per D-04, RESEARCH Pattern 1)
# Unknown events (SubagentStart, PostToolUseFailure) fall through to
# WORKING via .get(event_name, AgentStatus.WORKING)
# ---------------------------------------------------------------------------


_EVENT_TO_STATUS: dict[str, AgentStatus] = {
    "SessionStart":      AgentStatus.IDLE,
    "UserPromptSubmit":  AgentStatus.WORKING,
    "PermissionRequest": AgentStatus.WAITING,   # kept for backward compat; Claude emits "Notification"
    "Notification":      AgentStatus.WAITING,   # Claude Code's actual permission/idle prompt event
    "Stop":              AgentStatus.IDLE,
    "SessionEnd":        AgentStatus.OFFLINE,
}


# ---------------------------------------------------------------------------
# EVENTS_DIR constant: path where status-hook.sh writes per-PID event files
# ---------------------------------------------------------------------------


EVENTS_DIR: Path = Path.home() / ".claude-control" / "events"
HOOK_SCRIPT: Path = Path.home() / ".claude-control" / "hooks" / "status-hook.sh"
CLAUDE_SETTINGS: Path = Path.home() / ".claude" / "settings.json"

# Hook types that the status hook must be registered for
_STATUS_HOOK_EVENTS = ("SessionStart", "UserPromptSubmit", "Notification", "Stop", "SessionEnd", "PostToolUse")


def _install_bundled_hook() -> bool:
    """Copy the bundled status_hook.sh from package data to HOOK_SCRIPT.

    Creates parent directories and sets the script executable (0o755).
    Returns True on success, False on any OS/IO/import error.
    """
    try:
        script_text = importlib.resources.files("hq").joinpath("status_hook.sh").read_text()
        HOOK_SCRIPT.parent.mkdir(parents=True, exist_ok=True)
        HOOK_SCRIPT.write_text(script_text)
        HOOK_SCRIPT.chmod(0o755)
        return True
    except (OSError, FileNotFoundError, ModuleNotFoundError, TypeError):
        return False


def ensure_status_hooks() -> None:
    """Ensure the HQ status hook is registered in Claude Code's global settings.

    Checks ~/.claude/settings.json for status-hook.sh entries under each required
    hook event type. Adds missing entries without disturbing existing hooks.
    On a fresh install (no HOOK_SCRIPT), installs the bundled script first.
    """
    if not HOOK_SCRIPT.exists():
        _install_bundled_hook()
        if not HOOK_SCRIPT.exists():
            return

    hook_command = f"bash {HOOK_SCRIPT}"

    try:
        if CLAUDE_SETTINGS.exists():
            data = json.loads(CLAUDE_SETTINGS.read_text())
        else:
            data = {}
    except (json.JSONDecodeError, OSError):
        return

    hooks = data.setdefault("hooks", {})
    changed = False

    for event_type in _STATUS_HOOK_EVENTS:
        entries = hooks.setdefault(event_type, [])

        # Check if our hook is already registered
        already_registered = False
        for entry in entries:
            for h in entry.get("hooks", []):
                if h.get("command", "") == hook_command:
                    already_registered = True
                    break
            if already_registered:
                break

        if not already_registered:
            entries.append({
                "hooks": [{
                    "type": "command",
                    "command": hook_command,
                }]
            })
            changed = True

    if changed:
        try:
            CLAUDE_SETTINGS.write_text(json.dumps(data, indent=2) + "\n")
        except OSError:
            pass


# ---------------------------------------------------------------------------
# _find_agent_child: walk psutil child tree to find any known agent PID (D-02)
# ---------------------------------------------------------------------------

KNOWN_AGENT_BINARIES: tuple[str, ...] = ("claude", "codex")


def _find_agent_child(shell_pid: int) -> int | None:
    """Walk psutil child process tree from shell PID to find any known agent process.

    Detects processes with any of KNOWN_AGENT_BINARIES (e.g. 'claude', 'codex') in cmdline.
    Returns the agent process PID, or None if not found.
    Wraps all psutil calls in try/except for NoSuchProcess/AccessDenied.
    """
    try:
        proc = psutil.Process(shell_pid)
        for child in proc.children(recursive=True):
            try:
                cmd = " ".join(child.cmdline()).lower()
                if any(binary in cmd for binary in KNOWN_AGENT_BINARIES):
                    return child.pid
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    return None


# Keep backward-compatible alias
_find_claude_child = _find_agent_child


# ---------------------------------------------------------------------------
# StatusPoller dataclass
# ---------------------------------------------------------------------------


@dataclass
class StatusPoller:
    """Polls ~/.claude-control/events/ to derive agent state for each tmux window.

    Per D-01: called every 2 seconds from run_sidebar() loop.
    Per D-02: maps tmux pane PIDs to Claude PIDs via psutil child walking.
    Per D-03: cleans stale event files on startup.
    """

    events_dir: Path = field(default_factory=lambda: EVENTS_DIR)
    _pid_cache: dict[str, int] = field(init=False, default_factory=dict)

    def cleanup_stale(self) -> None:
        """Remove event files where the PID no longer exists (D-03).

        Skips non-integer filenames and handles OSError on deletion.
        Safe to call even if events_dir doesn't exist.
        """
        if not self.events_dir.exists():
            return
        for path in self.events_dir.glob("*.json"):
            try:
                pid = int(path.stem)
            except ValueError:
                # Non-integer filename — skip (T-04-02)
                continue
            if not psutil.pid_exists(pid):
                try:
                    path.unlink()
                except OSError:
                    pass  # Concurrent deletion or permission error — ignore

    def poll(
        self,
        active_windows: dict[str, str],
        tmux_session: object | None,
    ) -> dict[str, AgentStatus]:
        """Return a mapping of window_name -> AgentStatus for all active windows.

        For each window, resolves the Claude PID and reads its event file.
        Returns OFFLINE if no Claude PID is found for a window.
        """
        result: dict[str, AgentStatus] = {}
        for window_name in active_windows:
            claude_pid = self._resolve_claude_pid(window_name, tmux_session)
            if claude_pid is None:
                result[window_name] = AgentStatus.OFFLINE
            else:
                result[window_name] = self._read_status(claude_pid)
        return result

    def _resolve_claude_pid(
        self,
        window_name: str,
        tmux_session: object | None,
    ) -> int | None:
        """Resolve the Claude PID for a given tmux window name.

        Checks _pid_cache first. If the cached PID is dead, evicts it.
        Then walks the tmux session windows to find the matching window
        and its pane PID, then calls _find_claude_child().

        Per D-02, RESEARCH Pattern 2.
        """
        # Check cache first (T-04-03: avoid full process tree walk every 2s)
        cached = self._pid_cache.get(window_name)
        if cached is not None:
            if psutil.pid_exists(cached):
                return cached
            else:
                # Evict dead PID from cache
                del self._pid_cache[window_name]

        # Walk tmux session windows to find shell PID
        if tmux_session is None:
            return None

        try:
            for win in tmux_session.windows:  # type: ignore[attr-defined]
                wname = win.window_name or ""
                if wname != window_name:
                    continue
                # Get the active pane's shell PID
                pane = win.active_pane
                if pane is None:
                    continue
                pid_str = pane.pane_pid
                if not pid_str:
                    continue
                try:
                    shell_pid = int(pid_str)
                except (ValueError, TypeError):
                    # RESEARCH Pitfall 2: pane_pid must be validated before int()
                    continue
                agent_pid = _find_agent_child(shell_pid)
                if agent_pid is not None:
                    self._pid_cache[window_name] = agent_pid
                    return agent_pid
        except Exception:
            pass

        return None

    def _read_status(self, claude_pid: int) -> AgentStatus:
        """Derive AgentStatus from the event file for the given Claude PID.

        Rules:
        - No event file + PID alive  -> WORKING (session just starting)
        - PID dead + last event == SessionEnd -> OFFLINE
        - PID dead + any other event -> ERRORED
        - PID alive + event file exists -> map via _EVENT_TO_STATUS (default: WORKING)

        Handles malformed JSON gracefully (T-04-01: Tampering).
        """
        event_file = self.events_dir / f"{claude_pid}.json"
        pid_alive = psutil.pid_exists(claude_pid)

        if not event_file.exists():
            # No event file — session not yet active, treat as idle
            return AgentStatus.IDLE

        # Read event file — wrap in try/except for JSONDecodeError (T-04-01)
        try:
            data = json.loads(event_file.read_text())
            event_name = data.get("event", "")
        except (json.JSONDecodeError, OSError, ValueError):
            # Malformed file — return WORKING rather than crashing (T-04-01)
            return AgentStatus.WORKING

        if not pid_alive:
            # PID is dead — check if it ended cleanly
            if event_name == "SessionEnd":
                return AgentStatus.OFFLINE
            else:
                return AgentStatus.ERRORED

        # PID is alive — map event to status, default to WORKING for unknown events
        return _EVENT_TO_STATUS.get(event_name, AgentStatus.WORKING)


# ---------------------------------------------------------------------------
# get_other_profile_summaries: cross-profile awareness (D-09, D-10)
# ---------------------------------------------------------------------------


def get_other_profile_summaries(own_profile_name: str) -> list[dict]:
    """Scan hq-* tmux sessions (excluding own) and aggregate agent state counts.

    Returns a list of dicts: [{"name": profile_name, "counts": {AgentStatus: int}}]

    Excludes __hq_welcome__ windows (RESEARCH Pitfall 6).
    Returns empty list on any exception (T-04-06: Tampering mitigation).

    Per D-09, D-10, RESEARCH Pattern 4.
    """
    summaries = []
    try:
        import libtmux  # noqa: PLC0415 — lazy import

        server = libtmux.Server()
        for session in server.sessions:
            sname = session.session_name or ""
            if not sname.startswith("hq-"):
                continue
            profile_name = sname[3:]  # strip "hq-" prefix
            if profile_name.upper() == own_profile_name.upper():
                continue  # exclude own profile (case-insensitive)

            counts: dict[AgentStatus, int] = {
                AgentStatus.WORKING: 0,
                AgentStatus.WAITING: 0,
                AgentStatus.IDLE: 0,
                AgentStatus.ERRORED: 0,
                AgentStatus.OFFLINE: 0,
            }
            for window in session.windows:
                wname = window.window_name or ""
                if wname == "__hq_welcome__":
                    # Skip sentinel window (RESEARCH Pitfall 6)
                    continue
                pane = window.active_pane
                if pane is None:
                    continue
                pid_str = pane.pane_pid
                if not pid_str:
                    continue
                try:
                    shell_pid = int(pid_str)
                except (ValueError, TypeError):
                    continue
                agent_pid = _find_agent_child(shell_pid)
                if agent_pid is not None:
                    # Use a temporary poller with default events dir for status reading
                    _poller = StatusPoller()
                    status = _poller._read_status(agent_pid)
                    counts[status] += 1

            summaries.append({"name": profile_name, "counts": counts})
    except Exception:
        return []  # T-04-06: return empty list on any exception

    return summaries
