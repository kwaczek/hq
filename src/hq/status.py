"""Status polling engine: event file reading, AgentStatus derivation, cross-profile scanning."""

from __future__ import annotations

import importlib.resources
import json
import time
from collections import defaultdict
from collections.abc import Callable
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

# How long a "this shell has no agent" answer stays valid before rescanning.
NEGATIVE_CACHE_TTL_SECONDS = 30.0

PpidMap = dict[int, int]


def _build_ppid_map() -> PpidMap | None:
    """Snapshot pid -> ppid for every process on the system in one pass.

    On macOS psutil has no cheap per-process children lookup: every
    ``Process.children()`` call internally rebuilds this exact map by issuing
    one ``proc_kinfo_oneshot`` syscall per PID (~35 ms for ~1200 processes).
    Building it once per poll cycle and sharing it turns N scans into one.

    Uses psutil's private ``_ppid_map`` when available (same code path psutil
    itself uses), falls back to ``process_iter``. Returns None if neither works
    so callers can fall back to ``children(recursive=True)``.
    """
    builder = getattr(psutil, "_ppid_map", None)
    if builder is not None:
        try:
            return dict(builder())
        except Exception:
            pass
    try:
        result: PpidMap = {}
        for proc in psutil.process_iter(["ppid"]):
            ppid = proc.info.get("ppid")
            if ppid is not None:
                result[proc.pid] = ppid
        return result
    except Exception:
        return None


class LazyPpidMap:
    """Build the ppid map at most once, and only if somebody actually asks for it.

    One instance is created per poll cycle; windows served from cache never
    trigger the (expensive) build.
    """

    def __init__(self) -> None:
        self._map: PpidMap | None = None
        self._built = False

    def __call__(self) -> PpidMap | None:
        if not self._built:
            self._map = _build_ppid_map()
            self._built = True
        return self._map


def _descendant_pids(root_pid: int, ppid_map: PpidMap) -> list[int]:
    """Return all descendants of root_pid (breadth-first) using a pid->ppid map."""
    children_of: dict[int, list[int]] = defaultdict(list)
    for pid, ppid in ppid_map.items():
        children_of[ppid].append(pid)
    result: list[int] = []
    seen = {root_pid}
    queue = [root_pid]
    while queue:
        current = queue.pop(0)
        for child in children_of.get(current, ()):
            if child in seen:
                continue  # defensive: cycles can't happen, but never loop forever
            seen.add(child)
            result.append(child)
            queue.append(child)
    return result


def _is_agent_process(proc: psutil.Process) -> bool:
    try:
        cmd = " ".join(proc.cmdline()).lower()
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False
    return any(binary in cmd for binary in KNOWN_AGENT_BINARIES)


def _find_agent_child(shell_pid: int, ppid_map: PpidMap | None = None) -> int | None:
    """Walk the process tree below shell_pid to find any known agent process.

    Detects processes with any of KNOWN_AGENT_BINARIES (e.g. 'claude', 'codex') in cmdline.
    Returns the agent process PID, or None if not found.

    ``ppid_map`` is an optional pid->ppid snapshot (see _build_ppid_map). When
    given, the tree is walked from the map and no system-wide process scan is
    performed. Without it, psutil's ``children(recursive=True)`` is used, which
    on macOS costs one full process-table scan per call.
    Wraps all psutil calls in try/except for NoSuchProcess/AccessDenied.
    """
    if ppid_map is not None:
        if shell_pid not in ppid_map:
            return None  # shell is gone (or map predates it); don't fall back to a scan
        for pid in _descendant_pids(shell_pid, ppid_map):
            try:
                proc = psutil.Process(pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            if _is_agent_process(proc):
                return pid
        return None

    try:
        proc = psutil.Process(shell_pid)
        for child in proc.children(recursive=True):
            if _is_agent_process(child):
                return child.pid
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    return None


class ShellAgentCache:
    """Remember which agent PID runs under which shell PID across poll cycles.

    Positive entries (shell -> agent) are validated with ``psutil.pid_exists``,
    which is a single cheap syscall. Negative entries (shell has no agent)
    expire after ``negative_ttl`` seconds so a freshly started agent is picked
    up without rescanning an idle shell on every cycle.
    """

    def __init__(self, negative_ttl: float = NEGATIVE_CACHE_TTL_SECONDS) -> None:
        self.negative_ttl = negative_ttl
        self._agent_by_shell: dict[int, int] = {}
        self._no_agent_until: dict[int, float] = {}

    def resolve(
        self,
        shell_pid: int,
        ppid_map_provider: Callable[[], PpidMap | None] | None = None,
    ) -> int | None:
        cached = self._agent_by_shell.get(shell_pid)
        if cached is not None:
            if psutil.pid_exists(cached):
                return cached
            del self._agent_by_shell[shell_pid]

        now = time.monotonic()
        expiry = self._no_agent_until.get(shell_pid)
        if expiry is not None and now < expiry:
            return None

        ppid_map = ppid_map_provider() if ppid_map_provider is not None else None
        agent_pid = _find_agent_child(shell_pid, ppid_map)
        if agent_pid is not None:
            self._agent_by_shell[shell_pid] = agent_pid
            self._no_agent_until.pop(shell_pid, None)
        else:
            self._no_agent_until[shell_pid] = now + self.negative_ttl
        return agent_pid

    def retain(self, live_shell_pids: set[int]) -> None:
        """Drop entries for shells that no longer exist (bounded memory)."""
        for store in (self._agent_by_shell, self._no_agent_until):
            for pid in list(store):
                if pid not in live_shell_pids:
                    del store[pid]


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
        # One process-table snapshot per cycle, built lazily only if some
        # window misses _pid_cache (e.g. a plain shell with no agent yet).
        ppid_map = LazyPpidMap()
        for window_name in active_windows:
            claude_pid = self._resolve_claude_pid(window_name, tmux_session, ppid_map)
            if claude_pid is None:
                result[window_name] = AgentStatus.OFFLINE
            else:
                result[window_name] = self._read_status(claude_pid)
        return result

    def _resolve_claude_pid(
        self,
        window_name: str,
        tmux_session: object | None,
        ppid_map_provider: Callable[[], PpidMap | None] | None = None,
    ) -> int | None:
        """Resolve the Claude PID for a given tmux window name.

        Checks _pid_cache first. If the cached PID is dead, evicts it.
        Then walks the tmux session windows to find the matching window
        and its pane PID, then calls _find_agent_child(), passing the shared
        per-cycle ppid snapshot from ``ppid_map_provider`` when given.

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
                ppid_map = ppid_map_provider() if ppid_map_provider is not None else None
                agent_pid = _find_agent_child(shell_pid, ppid_map)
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


# Shared across calls: the sidebar calls get_other_profile_summaries() every
# poll cycle, and the other profile's windows change rarely.
_OTHER_PROFILE_CACHE = ShellAgentCache()

# One tmux round-trip for every pane of every session. Walking libtmux objects
# instead (server.sessions -> session.windows -> window.active_pane) spawns a
# fresh ``tmux`` subprocess per window.
_LIST_PANES_FORMAT = "#{session_name}\t#{window_name}\t#{pane_active}\t#{pane_pid}"


def _list_active_pane_pids(server: object) -> dict[str, list[tuple[str, int]]]:
    """Return {session_name: [(window_name, shell_pid), ...]} for active panes.

    Uses a single ``tmux list-panes -a`` call via ``server.cmd``. Panes whose
    PID is missing or non-numeric are skipped.
    """
    result: dict[str, list[tuple[str, int]]] = {}
    output = server.cmd("list-panes", "-a", "-F", _LIST_PANES_FORMAT)  # type: ignore[attr-defined]
    for line in output.stdout:
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        sname, wname, active, pid_str = parts
        if active != "1":
            continue
        try:
            shell_pid = int(pid_str)
        except (ValueError, TypeError):
            continue
        result.setdefault(sname, []).append((wname, shell_pid))
    return result


def get_other_profile_summaries(
    own_profile_name: str,
    cache: ShellAgentCache | None = None,
) -> list[dict]:
    """Scan hq-* tmux sessions (excluding own) and aggregate agent state counts.

    Returns a list of dicts: [{"name": profile_name, "counts": {AgentStatus: int}}]

    Excludes __hq_welcome__ windows (RESEARCH Pitfall 6).
    Returns empty list on any exception (T-04-06: Tampering mitigation).

    Cost per call is one ``tmux list-panes -a`` subprocess plus, for every
    window of the other profiles, one shell -> agent PID lookup through
    ``cache`` (module-level by default): cached agents cost a single
    pid_exists(), shells known to have no agent are rescanned only every
    NEGATIVE_CACHE_TTL_SECONDS, and scans that do happen in one call share a
    single process-table snapshot. Before this, every window of the other
    profile cost a tmux subprocess and a full psutil process scan every 2 s,
    which pinned the sidebar at 35-70 % CPU and made keys laggy.

    Per D-09, D-10, RESEARCH Pattern 4.
    """
    if cache is None:
        cache = _OTHER_PROFILE_CACHE
    summaries = []
    seen_shell_pids: set[int] = set()
    try:
        import libtmux  # noqa: PLC0415 — lazy import

        ppid_map = LazyPpidMap()
        poller = StatusPoller()
        server = libtmux.Server()
        for sname, panes in _list_active_pane_pids(server).items():
            if not sname.startswith("hq-"):
                continue
            # Project and remote views share the profile's windows; don't inspect/count them again.
            if "--PROJECT--" in sname or "--REMOTE--" in sname:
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
            for wname, shell_pid in panes:
                if wname == "__hq_welcome__":
                    # Skip sentinel window (RESEARCH Pitfall 6)
                    continue
                seen_shell_pids.add(shell_pid)
                agent_pid = cache.resolve(shell_pid, ppid_map)
                if agent_pid is not None:
                    status = poller._read_status(agent_pid)
                    counts[status] += 1

            summaries.append({"name": profile_name, "counts": counts})
    except Exception:
        return []  # T-04-06: return empty list on any exception

    cache.retain(seen_shell_pids)
    return summaries
