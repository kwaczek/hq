"""Rich TUI sidebar with keyboard navigation loop and state machine."""

from __future__ import annotations

import errno
import unicodedata
import os
import select
import stat
import subprocess
import sys
import termios
import time
import tty
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path

import readchar
from rich.console import Console, ConsoleOptions, RenderableType, RenderResult
from rich.layout import Layout
from rich.live import Live
from rich.markup import escape
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree

from hq.agents import build_agent_command
from hq.config import add_project, find_profile, load_config, save_config
from hq.models import Profile, Project
from hq.panefocus import FOCUS_OTHER, FOCUS_SELF, emit_focus, remote_focus_enabled
from hq.naming import collect_ai_names, load_session_labels, request_ai_name, save_session_labels
from hq.sessions import SessionInfo, list_sessions, project_claude_dir
from hq.state import clear_pid, write_pid
from hq.status import AgentStatus, BADGE, CODEX_BADGE, StatusPoller, ensure_status_hooks, get_other_profile_summaries

# Rich has no named "orange" — map to RGB per UI-SPEC
RICH_COLOR_MAP: dict[str, str] = {
    "orange": "rgb(255,165,0)",
}

# Grace period before auto-removing OFFLINE/ERRORED sessions from the sidebar
DEAD_SESSION_TIMEOUT = 30.0

# Every single-character key bound in the sidebar (PROJECT_LIST mode + global quit).
# Fast-jump hint generation skips these so hints never shadow a real shortcut.
# Update this set whenever a new shortcut is added.
SIDEBAR_BOUND_KEYS: set[str] = set("jklhrnfdqJK")


def rich_color(color: str) -> str:
    """Map profile color name to Rich markup color."""
    return RICH_COLOR_MAP.get(color, color)


# ---------------------------------------------------------------------------
# State machine types
# ---------------------------------------------------------------------------


class SidebarMode(Enum):
    PROJECT_LIST = auto()  # Flat project list (Phase 2 baseline behavior)
    PROJECT_MENU = auto()  # Inline "New session / Resume session" menu
    RESUME_LIST = auto()   # Session resume list for a project
    ADD_PROJECT = auto()   # Inline folder browser for adding a new project
    RENAME_INPUT = auto()  # Inline text input for renaming sessions/projects
    SESSION_SWITCHER = auto()
    CONFIRM_DELETE = auto()  # Confirmation prompt before deleting session/project


@dataclass
class SidebarState:
    mode: SidebarMode = SidebarMode.PROJECT_LIST
    project_index: int = 0          # which project row is selected
    menu_index: int = 0             # which menu item (0=New, 1=Resume)
    resume_index: int = 0           # which session in resume list
    sessions: dict[str, list] = field(default_factory=dict)  # project_name -> [SessionInfo]
    active_windows: dict[str, str] = field(default_factory=dict)  # window_name -> project_name
    agent_statuses: dict[str, "AgentStatus"] = field(default_factory=dict)  # window_name -> AgentStatus
    session_labels: dict[str, str] = field(default_factory=dict)  # window_name -> display label
    browser_path: Path | None = None       # current directory being browsed (absolute)
    browser_index: int = 0                 # selected item in folder list
    browser_entries: list[str] = field(default_factory=list)  # cached directory listing
    rename_buffer: str = ""                # text being typed during rename
    rename_target: str | None = None       # "session:{window_name}" or "project:{flat_index}"
    manual_labels: set[str] = field(default_factory=set)  # window names with manually set labels
    nav_level: int = 0                     # 0=project level, 1=session level
    session_index: int = 0                 # which session under current project is selected
    marquee_tick: int = 0                  # tick counter for marquee animation
    _dirty: bool = True                    # True = needs re-render; starts True for initial draw
    dead_since: dict[str, float] = field(default_factory=dict)  # window_name -> monotonic timestamp when first seen dead
    # Multi-profile mode fields
    profiles: list[Profile] = field(default_factory=list)  # all profiles (multi-mode)
    active_profile_index: int = 0  # which profile the current selection belongs to
    multi_mode: bool = False       # True when showing all profiles in one sidebar
    tmux_sessions: dict[str, object] = field(default_factory=dict)  # profile_name -> libtmux Session
    saved_project_index: int | None = None  # preserved project_index for restore on Escape
    active_tmux_window: str | None = None   # window currently displayed in right tmux pane
    delete_target: str | None = None        # "session:{window_name}" or "project:{index}"
    delete_error: str | None = None         # transient error for blocked deletions
    hint_mode: bool = False                # True when fast-jump hint labels are visible
    hint_labels: dict[str, tuple[int, int]] = field(default_factory=dict)  # letter -> (proj_idx, sess_idx); sess_idx=-1 means project level
    window_agent_types: dict[str, str] = field(default_factory=dict)  # window_name -> agent name (e.g. "codex", "claude")
    previous_tmux_window: str | None = None  # last active tmux window (for quick-switch)
    recent_windows: list[str] = field(default_factory=list)
    switch_query: str = ""
    switch_index: int = 0
    switch_error: str | None = None
    switch_key: str = "C-p"
    other_profile_summaries: list[dict] = field(default_factory=list)
    project_scoped: bool = False
    profile_name: str = ""                   # set to profile.name in single-mode for per-profile label files


# ---------------------------------------------------------------------------
# Active-window tracking helper
# ---------------------------------------------------------------------------


def _set_active_tmux_window(state: SidebarState, wname: str) -> None:
    """Set active tmux window and remember the previous one for quick-switch."""
    if state.active_tmux_window and state.active_tmux_window != wname:
        state.previous_tmux_window = state.active_tmux_window
    if state.active_tmux_window and state.active_tmux_window not in state.recent_windows:
        state.recent_windows.insert(0, state.active_tmux_window)
    state.recent_windows = [wname] + [w for w in state.recent_windows if w != wname]
    state.recent_windows = state.recent_windows[:100]
    state.active_tmux_window = wname


def _search_text(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold())
                   if not unicodedata.combining(c))


def _switcher_results(state: SidebarState) -> list[str]:
    """Live sessions, MRU first, with the current session last."""
    candidates = dict.fromkeys(state.recent_windows + list(state.active_windows))
    tokens = _search_text(state.switch_query).split()
    results = []
    for wname in candidates:
        if wname not in state.active_windows or wname in state.dead_since:
            continue
        haystack = _search_text(
            f"{state.active_windows[wname]} {state.session_labels.get(wname, wname)}"
        )
        if all(token in haystack for token in tokens):
            results.append(wname)
    if state.active_tmux_window in results:
        results.remove(state.active_tmux_window)
        results.append(state.active_tmux_window)
    return results


class _SessionSwitcher:
    """Render a viewport using the actual terminal space Rich allocates."""

    def __init__(self, state: SidebarState) -> None:
        self.state = state

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        state = self.state
        results = _switcher_results(state)
        state.switch_index = min(state.switch_index, max(0, len(results) - 1))
        height = max(1, options.max_height - 6)
        start = max(0, state.switch_index - height + 1)
        lines = [Text("Search: " + state.switch_query + "▏", overflow="ellipsis", no_wrap=True)]
        if state.switch_error:
            lines.append(Text(state.switch_error, style="red", no_wrap=True, overflow="ellipsis"))
            height = max(1, height - 1)
            start = max(0, state.switch_index - height + 1)
        for i in range(start, min(len(results), start + height)):
            wname = results[i]
            badge = (CODEX_BADGE if state.window_agent_types.get(wname) == "codex"
                     else BADGE[state.agent_statuses.get(wname, AgentStatus.OFFLINE)])
            line = Text("› " if i == state.switch_index else "  ")
            line.append_text(Text.from_markup(badge))
            line.append(f" {state.active_windows[wname]} / {state.session_labels.get(wname, wname)}")
            if wname == state.active_tmux_window:
                line.append(" (current)")
            if i == state.switch_index:
                line.stylize("bold reverse")
            line.no_wrap = True
            line.overflow = "ellipsis"
            lines.append(line)
        if not results:
            lines.append(Text("No matching sessions", style="dim"))
        lines.append(Text(f"{state.switch_index + 1 if results else 0}/{len(results)}  ↑↓ select · Enter switch · Esc cancel", style="dim", no_wrap=True, overflow="ellipsis"))
        from rich.console import Group
        yield Panel(Group(*lines), title="Switch session", border_style="cyan")


def _handle_switcher_key(
    key: str, state: SidebarState, profile: Profile, tmux_session: object | None,
) -> SidebarState:
    if key == readchar.key.ESC:
        state.mode = SidebarMode.PROJECT_LIST
        _focus_right_pane()
    elif key in ("\r", "\n"):
        results = _switcher_results(state)
        if results:
            state.switch_index = min(state.switch_index, len(results) - 1)
            wname = results[state.switch_index]
            try:
                if tmux_session is None:
                    raise RuntimeError("No tmux connection")
                wins = tmux_session.windows.filter(window_name=wname)
                if not wins:
                    raise RuntimeError("Session is no longer available")
                tmux_session.select_window(wins[0].window_id)
            except Exception:
                state.switch_error = "Cannot switch; select another session or press Esc."
            else:
                _set_active_tmux_window(state, wname)
                pname = state.active_windows[wname]
                for pi, proj in enumerate(profile.projects):
                    if proj.name == pname:
                        state.project_index = pi
                        state.nav_level = 1
                        state.session_index = _get_project_sessions(profile, state.active_windows, pi).index(wname)
                        break
                state.mode = SidebarMode.PROJECT_LIST
                _focus_right_pane()
    elif key in (readchar.key.UP, readchar.key.DOWN):
        delta = -1 if key == readchar.key.UP else 1
        state.switch_index = max(0, min(state.switch_index + delta, len(_switcher_results(state)) - 1))
    elif key in ("\x7f", "\x08"):
        state.switch_query = state.switch_query[:-1]
        state.switch_index = 0
        state.switch_error = None
    elif key.isprintable():
        state.switch_query += key
        state.switch_index = 0
        state.switch_error = None
    state._dirty = True
    return state


# ---------------------------------------------------------------------------
# Marquee / truncation helpers
# ---------------------------------------------------------------------------

MARQUEE_MAX_LEN = 35
MARQUEE_PAUSE_TICKS = 3  # Pause at start/end before scrolling


def marquee_text(name: str, tick: int, max_len: int = MARQUEE_MAX_LEN) -> str:
    """Return a display-truncated version of ``name``.

    If ``name`` fits within ``max_len``, it is returned unchanged.
    Otherwise, a sliding window scrolls through the text based on ``tick``:
      - Pauses at the start for MARQUEE_PAUSE_TICKS
      - Scrolls one character per tick
      - Pauses at the end for MARQUEE_PAUSE_TICKS
      - Wraps back to start and repeats

    Returns a substring of exactly ``max_len`` characters (or the full
    name if it is shorter).
    """
    if len(name) <= max_len:
        return name
    overflow = len(name) - max_len
    # Total cycle: pause_start + scroll + pause_end
    cycle_len = MARQUEE_PAUSE_TICKS + overflow + MARQUEE_PAUSE_TICKS
    pos_in_cycle = tick % cycle_len
    if pos_in_cycle < MARQUEE_PAUSE_TICKS:
        # Paused at start
        offset = 0
    elif pos_in_cycle < MARQUEE_PAUSE_TICKS + overflow:
        # Scrolling
        offset = pos_in_cycle - MARQUEE_PAUSE_TICKS
    else:
        # Paused at end
        offset = overflow
    return name[offset : offset + max_len]


# ---------------------------------------------------------------------------
# Flat item list helpers
# ---------------------------------------------------------------------------


def _build_flat_items(
    profile: Profile,
    active_windows: dict[str, str],
) -> list[tuple[str, int | str]]:
    """Build a flat list of selectable items for PROJECT_LIST navigation.

    Each item is a tuple of (type, value):
      ("project", project_index) — a project row
      ("session", window_name)  — a session node nested under a project
      ("add_project", -1)       — the [+] Add project sentinel (always last)
    """
    items: list[tuple[str, int | str]] = []
    for i, proj in enumerate(profile.projects):
        items.append(("project", i))
        for wname, pname in active_windows.items():
            if pname == proj.name:
                items.append(("session", wname))
    items.append(("add_project", -1))
    return items


def _build_flat_items_multi(
    profiles: list[Profile],
    active_windows: dict[str, str],
) -> list[tuple[str, int | str | tuple]]:
    """Build a flat list of selectable items across ALL profiles for multi-profile mode.

    Each item is a tuple of (type, value):
      ("profile_header", profile_index)           — profile header row
      ("project", (profile_index, project_index)) — a project row
      ("session", (profile_index, window_key))    — a session node (window_key includes profile prefix)
      ("add_project", profile_index)              — [+] Add project for this profile
    """
    items: list[tuple[str, int | str | tuple]] = []
    for pi, prof in enumerate(profiles):
        items.append(("profile_header", pi))
        prefix = f"{prof.name}/"
        for proj_idx, proj in enumerate(prof.projects):
            items.append(("project", (pi, proj_idx)))
            # Find sessions for this project under this profile's prefix
            for wkey, pname in active_windows.items():
                if wkey.startswith(prefix) and pname == proj.name:
                    items.append(("session", (pi, wkey)))
        items.append(("add_project", pi))
    return items


def _get_project_sessions(
    profile: Profile,
    active_windows: dict[str, str],
    project_index: int,
) -> list[str]:
    """Return list of window names for sessions belonging to the project at project_index.

    Returns an empty list if project_index is out of range or the project has no sessions.
    """
    if project_index < 0 or project_index >= len(profile.projects):
        return []
    proj = profile.projects[project_index]
    return [wname for wname, pname in active_windows.items() if pname == proj.name]


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------



def _build_status_summary(
    agent_statuses: dict[str, AgentStatus],
    window_agent_types: dict[str, str] | None = None,
) -> str:
    """Build compact status count string: '  (3: 2● 1○)' per D-07.

    Only rendered when at least one session is WORKING or IDLE.
    OFFLINE sessions are excluded from the total count.
    Codex sessions (no status hooks) get a separate ◆ count.
    """
    if not agent_statuses:
        return ""
    _types = window_agent_types or {}
    codex_count = sum(1 for k in agent_statuses if _types.get(k) == "codex")
    working = sum(1 for k, s in agent_statuses.items() if s == AgentStatus.WORKING and _types.get(k) != "codex")
    waiting = sum(1 for k, s in agent_statuses.items() if s == AgentStatus.WAITING and _types.get(k) != "codex")
    idle = sum(1 for k, s in agent_statuses.items() if s == AgentStatus.IDLE and _types.get(k) != "codex")
    errored = sum(1 for k, s in agent_statuses.items() if s == AgentStatus.ERRORED and _types.get(k) != "codex")
    # Only show when at least one session is active (WORKING, WAITING, IDLE, or Codex)
    active = working + waiting + idle + codex_count
    if active == 0:
        return ""
    total = working + waiting + idle + errored + codex_count  # exclude OFFLINE from total count
    parts = []
    if working:
        parts.append(f"{working}[green]●[/green]")
    if waiting:
        parts.append(f"{waiting}[blue]?[/blue]")
    if idle:
        parts.append(f"{idle}[yellow]○[/yellow]")
    if errored:
        parts.append(f"{errored}[red]✘[/red]")
    if codex_count:
        parts.append(f"{codex_count}[magenta]◆[/magenta]")
    return f"  ({total}: {' '.join(parts)})"


def render_sidebar(profile: Profile, state: SidebarState | int) -> RenderableType:
    """Render the sidebar tree for the given profile and state.

    Returns a renderable that can be passed to Live.update().

    ``state`` can be a SidebarState (new API) or an int (legacy compat — treated as
    SidebarState(project_index=state) in PROJECT_LIST mode).

    In multi-mode (state.multi_mode is True), renders all profiles in a single tree
    with colored header nodes. The cross-profile footer is skipped since all profiles
    are visible in the main tree.
    """
    if isinstance(state, int):
        _state = SidebarState(project_index=state)
    else:
        _state = state

    if _state.multi_mode:
        return _render_multi_mode(profile, _state)

    if _state.mode == SidebarMode.SESSION_SWITCHER:
        return _SessionSwitcher(_state)

    rc = rich_color(profile.color)

    # Profile header: bold {color} dot + name + compact status count (D-07)
    status_summary = _build_status_summary(_state.agent_statuses, _state.window_agent_types)
    tree = Tree(f"[bold {rc}]● {escape(profile.name)}[/bold {rc}]{status_summary}")

    if _state.mode == SidebarMode.CONFIRM_DELETE:
        _render_project_list(tree, profile, _state)
        target = _state.delete_target or ""
        if target.startswith("session:"):
            wname = target[len("session:"):]
            display = _state.session_labels.get(wname, wname)
            tree.add(f"[bold red]Delete session '{escape(display)}'? (y/n)[/bold red]")
        elif target.startswith("project:"):
            pidx = int(target[len("project:"):])
            if 0 <= pidx < len(profile.projects):
                tree.add(f"[bold red]Delete project '{escape(profile.projects[pidx].name)}'? (y/n)[/bold red]")
    elif _state.mode == SidebarMode.ADD_PROJECT:
        # ADD_PROJECT folder browser works regardless of whether profile has projects
        _render_add_project(tree, profile, _state)
    elif _state.mode == SidebarMode.RENAME_INPUT:
        _render_rename_input(tree, profile, _state)
    elif _state.mode == SidebarMode.PROJECT_LIST:
        _render_project_list(tree, profile, _state)
    elif _state.mode == SidebarMode.PROJECT_MENU:
        _render_project_menu(tree, profile, _state)
    elif _state.mode == SidebarMode.RESUME_LIST:
        _render_resume_list(tree, profile, _state)

    # Cross-profile footer (D-09, D-10)
    footer_lines: list[Text] = []
    other_profiles = _state.other_profile_summaries
    if other_profiles:
        footer_lines.append(Text("─" * 17, style="dim"))
        for op in other_profiles:
            counts = op["counts"]
            total_active = sum(
                v for k, v in counts.items()
                if k in (AgentStatus.WORKING, AgentStatus.WAITING, AgentStatus.IDLE, AgentStatus.ERRORED)
            )
            if total_active == 0:
                continue
            # Determine dominant badge (WORKING > WAITING > IDLE > ERRORED > OFFLINE)
            if counts.get(AgentStatus.WORKING, 0) > 0:
                dom_badge = BADGE[AgentStatus.WORKING]
            elif counts.get(AgentStatus.WAITING, 0) > 0:
                dom_badge = BADGE[AgentStatus.WAITING]
            elif counts.get(AgentStatus.IDLE, 0) > 0:
                dom_badge = BADGE[AgentStatus.IDLE]
            elif counts.get(AgentStatus.ERRORED, 0) > 0:
                dom_badge = BADGE[AgentStatus.ERRORED]
            else:
                dom_badge = BADGE[AgentStatus.OFFLINE]
            # Build count parts
            count_parts = []
            w = counts.get(AgentStatus.WORKING, 0)
            wa = counts.get(AgentStatus.WAITING, 0)
            i = counts.get(AgentStatus.IDLE, 0)
            e = counts.get(AgentStatus.ERRORED, 0)
            if w:
                count_parts.append(f"{w}●")
            if wa:
                count_parts.append(f"{wa}?")
            if i:
                count_parts.append(f"{i}○")
            if e:
                count_parts.append(f"{e}✘")
            agent_word = "agent" if total_active == 1 else "agents"
            line = (
                f"{dom_badge} {op['name'].upper()}   "
                f"{total_active} {agent_word} ({' '.join(count_parts)})"
            )
            footer_lines.append(Text.from_markup(f"[dim]{line}[/dim]"))

    # Help footer — structured two-column layout (#2)
    from rich.table import Table  # noqa: PLC0415

    help_table = Table(
        show_header=False,
        show_edge=False,
        show_lines=False,
        box=None,
        padding=(0, 1),
        expand=True,
    )
    help_table.add_column(style="bold", no_wrap=True)
    help_table.add_column(style="dim", no_wrap=True)
    help_table.add_column(style="bold", no_wrap=True)
    help_table.add_column(style="dim", no_wrap=True)

    help_table.add_row("↑↓ j/k", "navigate", "r", "rename")
    help_table.add_row("←→ h/l", "level", "n", "AI name")
    help_table.add_row("J/K", "reorder", "d", "delete")
    help_table.add_row("Enter", "select", "f / ^F", "jump")
    help_table.add_row("Esc", "back", "^]", "prev session")
    help_table.add_row("q", "quit", _state.switch_key.replace("C-", "^"), "search sessions")

    footer = Panel(help_table, border_style="dim", padding=(0, 0))

    # Sidebar panel wrapping the tree
    sidebar_panel = Panel(tree, border_style="dim")

    # Help panel needs 6 lines + 2 border lines
    footer_size = 8  # 6 text lines + 2 border lines

    # Build cross-profile footer panel if there are other profiles to show
    if footer_lines:
        from rich.console import Group  # noqa: PLC0415

        cross_profile_group = Group(*footer_lines)
        cross_profile_panel = Panel(cross_profile_group, border_style="dim", padding=(0, 1))
        layout = Layout()
        layout.split_column(
            Layout(sidebar_panel, name="tree", ratio=1),
            Layout(cross_profile_panel, name="cross_profile", size=len(footer_lines) + 2),
            Layout(footer, name="footer", size=footer_size),
        )
    else:
        # Layout: tree panel at top (ratio=1), footer at bottom
        layout = Layout()
        layout.split_column(
            Layout(sidebar_panel, name="tree", ratio=1),
            Layout(footer, name="footer", size=footer_size),
        )

    return layout


# ---------------------------------------------------------------------------
# Multi-profile rendering helpers
# ---------------------------------------------------------------------------


def _render_multi_mode(profile: Profile, state: SidebarState) -> RenderableType:
    """Render multi-profile mode: all profiles in a single tree with colored headers."""
    tree = Tree("[bold]HQ[/bold]")
    flat = _build_flat_items_multi(state.profiles, state.active_windows)

    if state.mode == SidebarMode.ADD_PROJECT:
        active_prof = state.profiles[state.active_profile_index] if state.profiles else profile
        _render_add_project(tree, active_prof, state)
    elif state.mode == SidebarMode.PROJECT_MENU:
        _render_multi_profile_list_with_menu(tree, state, flat)
    elif state.mode == SidebarMode.RESUME_LIST:
        _render_multi_profile_list_with_resume(tree, state, flat)
    elif state.mode == SidebarMode.RENAME_INPUT:
        active_prof = state.profiles[state.active_profile_index] if state.profiles else profile
        _render_rename_input(tree, active_prof, state)
    else:
        _render_multi_profile_list(tree, state, flat)

    footer = Text(
        "j/k  navigate   Enter  select   r  rename   n  name   Esc  back   q  quit",
        style="dim",
    )
    sidebar_panel = Panel(tree, border_style="dim")
    layout = Layout()
    layout.split_column(
        Layout(sidebar_panel, name="tree", ratio=1),
        Layout(footer, name="footer", size=1),
    )
    return layout


def _profile_status_summary(state: SidebarState, profile_name: str) -> str:
    """Build status summary for a single profile in multi-mode by filtering agent_statuses."""
    prefix = f"{profile_name}/"
    profile_statuses = {
        k: v for k, v in state.agent_statuses.items() if k.startswith(prefix)
    }
    return _build_status_summary(profile_statuses, state.window_agent_types)


def _render_multi_profile_list(
    tree: Tree,
    state: SidebarState,
    flat: list[tuple[str, int | str | tuple]],
) -> None:
    """Render PROJECT_LIST mode across all profiles with colored headers."""
    profile_nodes: dict[int, object] = {}
    project_nodes: dict[tuple[int, int], object] = {}

    for flat_idx, (item_type, item_value) in enumerate(flat):
        is_selected = state.project_index == flat_idx

        if item_type == "profile_header":
            pi = int(item_value)
            prof = state.profiles[pi]
            rc = rich_color(prof.color)
            summary = _profile_status_summary(state, prof.name)
            node = tree.add(f"[bold {rc}]● {escape(prof.name)}[/bold {rc}]{summary}")
            profile_nodes[pi] = node

        elif item_type == "project":
            pi, proj_idx = item_value  # type: ignore[misc]
            prof = state.profiles[pi]
            proj = prof.projects[proj_idx]
            safe_proj_name = escape(proj.name)
            label = f"[bold]> {safe_proj_name}[/bold]" if is_selected else f"[bold]  {safe_proj_name}[/bold]"
            parent = profile_nodes.get(pi, tree)
            node = parent.add(label)  # type: ignore[attr-defined]
            project_nodes[(pi, proj_idx)] = node

        elif item_type == "session":
            pi, wkey = item_value  # type: ignore[misc]
            prof = state.profiles[pi]
            prefix = f"{prof.name}/"
            display_wname = wkey[len(prefix):] if wkey.startswith(prefix) else wkey
            pname = state.active_windows.get(wkey, "")
            agent_status = state.agent_statuses.get(wkey, AgentStatus.OFFLINE)
            badge = CODEX_BADGE if state.window_agent_types.get(wkey) == "codex" else BADGE[agent_status]
            display_label = state.session_labels.get(wkey)
            if display_label is not None:
                node_text = f"{escape(pname)}: {escape(display_label)}"
            else:
                node_text = escape(display_wname)
            # Dead session grace period: dimmed with hourglass and countdown
            if wkey in state.dead_since:
                elapsed = time.monotonic() - state.dead_since[wkey]
                remaining = max(0, int(DEAD_SESSION_TIMEOUT - elapsed))
                if is_selected:
                    session_label = f"[bold dim]\u23f3 {node_text} ({remaining}s)[/bold dim]"
                else:
                    session_label = f"[dim]\u23f3 {node_text} ({remaining}s)[/dim]"
            elif is_selected:
                session_label = f"[bold]{badge} {node_text}[/bold]"
            else:
                session_label = f"{badge} {node_text}"
            # Find parent project node
            proj_parent = None
            for (ppi, pidx), pnode in project_nodes.items():
                if ppi == pi:
                    ppname = state.profiles[ppi].projects[pidx].name
                    if ppname == pname:
                        proj_parent = pnode
                        break
            if proj_parent is not None:
                proj_parent.add(session_label)  # type: ignore[attr-defined]
            else:
                parent = profile_nodes.get(pi, tree)
                parent.add(session_label)  # type: ignore[attr-defined]

        elif item_type == "add_project":
            pi = int(item_value)
            parent = profile_nodes.get(pi, tree)
            if is_selected:
                parent.add("[bold]> [+] Add project[/bold]")  # type: ignore[attr-defined]
            else:
                parent.add("[dim]  [+] Add project[/dim]")  # type: ignore[attr-defined]


def _render_multi_profile_list_with_menu(
    tree: Tree,
    state: SidebarState,
    flat: list[tuple[str, int | str | tuple]],
) -> None:
    """Render multi-profile tree with PROJECT_MENU inline on the active profile's selected project."""
    try:
        _cfg = load_config()
        menu_items = [f"New {a.name}" for a in _cfg.agents] + ["Resume session"]
    except Exception:
        menu_items = ["New claude", "Resume session"]
    active_pi = state.active_profile_index

    profile_nodes: dict[int, object] = {}

    for flat_idx, (item_type, item_value) in enumerate(flat):
        if item_type == "profile_header":
            pi = int(item_value)
            prof = state.profiles[pi]
            rc = rich_color(prof.color)
            summary = _profile_status_summary(state, prof.name)
            node = tree.add(f"[bold {rc}]● {escape(prof.name)}[/bold {rc}]{summary}")
            profile_nodes[pi] = node

        elif item_type == "project":
            pi, proj_idx = item_value  # type: ignore[misc]
            prof = state.profiles[pi]
            proj = prof.projects[proj_idx]
            parent = profile_nodes.get(pi, tree)
            safe_proj_name = escape(proj.name)

            if pi == active_pi and proj_idx == state.project_index:
                label = f"[bold]> {safe_proj_name}[/bold]"
                proj_node = parent.add(label)  # type: ignore[attr-defined]
                for mi, menu_label in enumerate(menu_items):
                    if mi == state.menu_index:
                        proj_node.add(f"[bold]> {menu_label}[/bold]")
                    else:
                        proj_node.add(f"[dim]  {menu_label}[/dim]")
            else:
                parent.add(f"[bold]  {safe_proj_name}[/bold]")  # type: ignore[attr-defined]

        elif item_type == "add_project":
            pi = int(item_value)
            parent = profile_nodes.get(pi, tree)
            parent.add("[dim]  [+] Add project[/dim]")  # type: ignore[attr-defined]


def _render_multi_profile_list_with_resume(
    tree: Tree,
    state: SidebarState,
    flat: list[tuple[str, int | str | tuple]],
) -> None:
    """Render multi-profile tree with RESUME_LIST inline on the active profile's selected project."""
    active_pi = state.active_profile_index

    profile_nodes: dict[int, object] = {}

    for flat_idx, (item_type, item_value) in enumerate(flat):
        if item_type == "profile_header":
            pi = int(item_value)
            prof = state.profiles[pi]
            rc = rich_color(prof.color)
            summary = _profile_status_summary(state, prof.name)
            node = tree.add(f"[bold {rc}]● {escape(prof.name)}[/bold {rc}]{summary}")
            profile_nodes[pi] = node

        elif item_type == "project":
            pi, proj_idx = item_value  # type: ignore[misc]
            prof = state.profiles[pi]
            proj = prof.projects[proj_idx]
            parent = profile_nodes.get(pi, tree)
            safe_proj_name = escape(proj.name)

            if pi == active_pi and proj_idx == state.project_index:
                label = f"[bold]> {safe_proj_name}[/bold]"
                proj_node = parent.add(label)  # type: ignore[attr-defined]
                sessions = state.sessions.get(proj.name, [])
                if not sessions:
                    proj_node.add("[dim](no sessions)[/dim]")
                    proj_node.add("[dim]Press Esc to go back[/dim]")
                else:
                    for si, info in enumerate(sessions):
                        is_sess_selected = si == state.resume_index
                        entry = _format_resume_entry(info, is_sess_selected)
                        proj_node.add(entry)
            else:
                parent.add(f"[bold]  {safe_proj_name}[/bold]")  # type: ignore[attr-defined]

        elif item_type == "add_project":
            pi = int(item_value)
            parent = profile_nodes.get(pi, tree)
            parent.add("[dim]  [+] Add project[/dim]")  # type: ignore[attr-defined]


def _render_rename_input(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render RENAME_INPUT mode: project list with inline text field on the rename target row."""
    # Render project nodes
    project_nodes: dict[int, object] = {}
    for proj_idx, proj in enumerate(profile.projects):
        is_rename_target = (
            state.rename_target is not None
            and state.rename_target.startswith("project:")
            and state.project_index == proj_idx
        )
        if is_rename_target:
            safe_buf = state.rename_buffer.replace("[", r"\[")
            label = f"[bold]> \\[renaming: {safe_buf}|][/bold]"
        else:
            display_name = escape(marquee_text(proj.name, state.marquee_tick))
            is_selected = state.project_index == proj_idx
            if is_selected:
                label = f"[bold]> {display_name}[/bold]"
            else:
                label = f"[bold]  {display_name}[/bold]"
        node = tree.add(label)
        project_nodes[proj_idx] = node

    # Session nodes with rename overlay
    for proj_idx, proj in enumerate(profile.projects):
        sessions = _get_project_sessions(profile, state.active_windows, proj_idx)
        for sess_i, wname in enumerate(sessions):
            agent_status = state.agent_statuses.get(wname, AgentStatus.OFFLINE)
            badge = CODEX_BADGE if state.window_agent_types.get(wname) == "codex" else BADGE[agent_status]
            display_label = state.session_labels.get(wname)

            is_rename_target = (
                state.rename_target is not None
                and state.rename_target == f"session:{wname}"
            )
            if is_rename_target:
                safe_buf = state.rename_buffer.replace("[", r"\[")
                session_label = f"[bold]{badge} \\[renaming: {safe_buf}|][/bold]"
            else:
                if display_label is not None:
                    raw_node_text = f"{proj.name}: {display_label}"
                else:
                    raw_node_text = wname
                node_text = escape(marquee_text(raw_node_text, state.marquee_tick))
                is_selected = (
                    state.nav_level == 1
                    and state.project_index == proj_idx
                    and state.session_index == sess_i
                )
                # Dead session grace period: dimmed with hourglass and countdown
                if wname in state.dead_since:
                    elapsed = time.monotonic() - state.dead_since[wname]
                    remaining = max(0, int(DEAD_SESSION_TIMEOUT - elapsed))
                    if is_selected:
                        session_label = f"[bold dim]\u23f3 {node_text} ({remaining}s)[/bold dim]"
                    else:
                        session_label = f"[dim]\u23f3 {node_text} ({remaining}s)[/dim]"
                elif is_selected:
                    session_label = f"[bold]{badge} {node_text}[/bold]"
                else:
                    session_label = f"{badge} {node_text}"

            project_node = project_nodes.get(proj_idx)
            if project_node is not None:
                project_node.add(session_label)  # type: ignore[attr-defined]

    # [+] Add project row (non-interactive in rename mode)
    if not state.project_scoped:
        tree.add("[dim]  [+] Add project[/dim]")


def _render_project_list(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render PROJECT_LIST mode: hierarchical project list with session nodes.

    Uses nav_level to determine which hierarchy level is active:
      - nav_level 0: project_index selects among projects (and add_project)
      - nav_level 1: session_index selects among sessions under the current project
    """
    # Total navigable items at project level: projects + add_project button
    num_projects = len(profile.projects)
    is_on_add_project = state.nav_level == 0 and state.project_index == num_projects

    # Build reverse lookup from (proj_idx, sess_idx) -> hint letter when hint mode is active
    hint_by_pos: dict[tuple[int, int], str] = {}
    if state.hint_mode:
        hint_by_pos = {v: k for k, v in state.hint_labels.items()}

    # Render project nodes
    project_nodes: dict[int, object] = {}
    for proj_idx, proj in enumerate(profile.projects):
        is_selected = (
            state.nav_level == 0 and state.project_index == proj_idx
        ) or (
            state.nav_level == 1 and state.project_index == proj_idx
        )
        display_name = escape(marquee_text(proj.name, state.marquee_tick))
        hint_letter = hint_by_pos.get((proj_idx, -1), "")
        hint_suffix = f" [bold cyan]{hint_letter}[/bold cyan]" if hint_letter else ""
        if is_selected:
            label = f"[bold]> {display_name}[/bold]{hint_suffix}"
        else:
            label = f"[bold]  {display_name}[/bold]{hint_suffix}"
        node = tree.add(label)
        project_nodes[proj_idx] = node

    # Render session nodes as children under their project nodes
    for proj_idx, proj in enumerate(profile.projects):
        sessions = _get_project_sessions(profile, state.active_windows, proj_idx)
        for sess_i, wname in enumerate(sessions):
            agent_status = state.agent_statuses.get(wname, AgentStatus.OFFLINE)
            badge = CODEX_BADGE if state.window_agent_types.get(wname) == "codex" else BADGE[agent_status]
            display_label = state.session_labels.get(wname)
            if display_label is not None:
                raw_node_text = f"{proj.name}: {display_label}"
            else:
                raw_node_text = wname
            node_text = escape(marquee_text(raw_node_text, state.marquee_tick))
            is_session_selected = (
                state.nav_level == 1
                and state.project_index == proj_idx
                and state.session_index == sess_i
            )
            is_active_tmux = state.active_tmux_window == wname
            sess_hint_letter = hint_by_pos.get((proj_idx, sess_i), "")
            sess_hint_suffix = f" [bold cyan]{sess_hint_letter}[/bold cyan]" if sess_hint_letter else ""
            # Dead session grace period: dimmed with hourglass and countdown
            if wname in state.dead_since:
                elapsed = time.monotonic() - state.dead_since[wname]
                remaining = max(0, int(DEAD_SESSION_TIMEOUT - elapsed))
                if is_session_selected:
                    session_label = f"[bold dim]\u23f3 {node_text} ({remaining}s)[/bold dim]{sess_hint_suffix}"
                else:
                    session_label = f"[dim]\u23f3 {node_text} ({remaining}s)[/dim]{sess_hint_suffix}"
            elif is_session_selected and is_active_tmux:
                session_label = f"[bold cyan]▶[/bold cyan] [bold]{badge} {node_text}[/bold]{sess_hint_suffix}"
            elif is_active_tmux:
                session_label = f"[cyan]▶[/cyan] {badge} {node_text}{sess_hint_suffix}"
            elif is_session_selected:
                session_label = f"[bold]{badge} {node_text}[/bold]{sess_hint_suffix}"
            else:
                session_label = f"  {badge} {node_text}{sess_hint_suffix}"
            project_node = project_nodes.get(proj_idx)
            if project_node is not None:
                project_node.add(session_label)  # type: ignore[attr-defined]

        # [+] Add session button at session level (only shown when at session level for this project)
        if state.nav_level == 1 and state.project_index == proj_idx:
            is_add_session_selected = state.session_index == len(sessions)
            project_node = project_nodes.get(proj_idx)
            if project_node is not None:
                if is_add_session_selected:
                    project_node.add("[bold]> [+] Add session[/bold]")  # type: ignore[attr-defined]
                else:
                    project_node.add("[dim]  [+] Add session[/dim]")  # type: ignore[attr-defined]

    # Render the [+] Add project sentinel row at the bottom
    if not state.project_scoped:
        if is_on_add_project:
            tree.add("[bold]> [+] Add project[/bold]")
        else:
            tree.add("[dim]  [+] Add project[/dim]")

    # Transient error message (e.g., blocked project deletion)
    if state.delete_error:
        tree.add(f"[bold red]{state.delete_error}[/bold red]")


def _render_project_menu(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render PROJECT_MENU mode: project list with inline menu under selected project."""
    try:
        _cfg = load_config()
        menu_items = [f"New {a.name}" for a in _cfg.agents] + ["Resume session"]
    except Exception:
        menu_items = ["New claude", "Resume session"]
    for i, proj in enumerate(profile.projects):
        display_name = escape(marquee_text(proj.name, state.marquee_tick))
        is_selected = state.project_index == i
        if is_selected:
            label = f"[bold]> {display_name}[/bold]"
            proj_node = tree.add(label)
            for mi, menu_label in enumerate(menu_items):
                if mi == state.menu_index:
                    proj_node.add(f"[bold]> {menu_label}[/bold]")
                else:
                    proj_node.add(f"[dim]  {menu_label}[/dim]")
        else:
            tree.add(f"[bold]  {display_name}[/bold]")


def _render_resume_list(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render RESUME_LIST mode: project list with session entries under selected project."""
    for i, proj in enumerate(profile.projects):
        display_name = escape(marquee_text(proj.name, state.marquee_tick))
        is_selected = state.project_index == i
        if is_selected:
            label = f"[bold]> {display_name}[/bold]"
            proj_node = tree.add(label)
            sessions = state.sessions.get(proj.name, [])
            if not sessions:
                proj_node.add("[dim](no sessions)[/dim]")
                proj_node.add("[dim]Press Esc to go back[/dim]")
            else:
                for si, info in enumerate(sessions):
                    is_sess_selected = si == state.resume_index
                    entry = _format_resume_entry(info, is_sess_selected)
                    proj_node.add(entry)
        else:
            tree.add(f"[bold]  {display_name}[/bold]")


def _scan_directories(path: Path, profile: Profile) -> list[str]:
    """Return sorted subdirectory names at ``path``, excluding hidden directories.

    Handles PermissionError gracefully by returning an empty list.
    Only directories (not files) are included.
    Hidden directories (names starting with '.') are excluded.
    """
    try:
        entries = [
            entry.name
            for entry in path.iterdir()
            if entry.is_dir() and not entry.name.startswith(".")
        ]
        return sorted(entries)
    except PermissionError:
        return []


def _render_add_project(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render ADD_PROJECT mode: inline folder browser for selecting a new project directory."""
    browser_path = state.browser_path
    if browser_path is None:
        return

    root_path = Path(profile.root).expanduser().resolve()

    # Header: show current path relative to profile.root
    try:
        rel = browser_path.relative_to(root_path)
        display_path = f"./{rel}" if str(rel) != "." else "."
    except ValueError:
        display_path = str(browser_path)
    tree.add(f"[dim]Browsing: {display_path}[/dim]")

    # Build display entries: optional '..' + subdirectories
    at_root = browser_path.resolve() == root_path
    display_entries: list[str] = []
    if not at_root:
        display_entries.append("..")
    display_entries.extend(state.browser_entries)

    # Registered project paths (relative strings) for marking already-added dirs
    registered_paths = {proj.path for proj in profile.projects}

    for i, entry in enumerate(display_entries):
        is_selected = i == state.browser_index
        if entry == "..":
            label = "[bold]> ..[/bold]" if is_selected else "[dim]  ..[/dim]"
        else:
            # Check if this directory is already a registered project
            try:
                entry_abs = browser_path / entry
                entry_rel = str(entry_abs.relative_to(root_path))
            except ValueError:
                entry_rel = entry
            already_added = entry_rel in registered_paths
            suffix = " [dim](added)[/dim]" if already_added else ""
            safe_entry = escape(entry)
            if is_selected:
                label = f"[bold]> {safe_entry}[/bold]{suffix}"
            else:
                label = f"[dim]  {safe_entry}[/dim]{suffix}"
        tree.add(label)

    # Hint line
    tree.add("[dim]Enter=open  a=add here  Esc=cancel[/dim]")


def _format_resume_entry(info: SessionInfo, selected: bool) -> str:
    """Format a session entry for the resume list inline display."""
    duration_mins = int((info.last_ts - info.first_ts).total_seconds() / 60)
    ts_display = info.last_ts.strftime("%m-%d %H:%M")
    # Truncate on raw string first (so the 30-char limit applies to source chars),
    # then escape \u2014 so a split "\[" sequence can never be cut mid-escape.
    raw_preview = info.last_prompt[:30].replace("\n", " ") if info.last_prompt else "\u2014"
    prompt_preview = escape(raw_preview)
    style = "bold" if selected else "dim"
    prefix = ">" if selected else " "
    return (
        f"[{style}]{prefix} {ts_display}  {duration_mins}m  "
        f"{info.user_msg_count} msgs  {prompt_preview}[/{style}]"
    )


# ---------------------------------------------------------------------------
# Rename helpers
# ---------------------------------------------------------------------------


def _apply_rename(state: "SidebarState", profile: "Profile") -> None:
    """Apply the current rename buffer to the rename target."""
    target = state.rename_target
    if target is None or not state.rename_buffer.strip():
        return  # empty name — treat as cancel

    new_name = state.rename_buffer.strip()

    if target.startswith("session:"):
        window_name = target[len("session:"):]
        state.session_labels[window_name] = new_name
        state.manual_labels.add(window_name)
        save_session_labels(state.session_labels, state.manual_labels, state.profile_name)

    elif target.startswith("project:"):
        proj_idx = int(target[len("project:"):])
        if 0 <= proj_idx < len(profile.projects):
            old_name = profile.projects[proj_idx].name
            profile.projects[proj_idx].name = new_name
            # Update active_windows keys referencing the old project name
            for wname, pname in list(state.active_windows.items()):
                if pname == old_name:
                    state.active_windows[wname] = new_name
            # Persist to config
            try:
                config = load_config()
                p = find_profile(config, profile.name)
                if p is not None:
                    for registered in p.projects:
                        if registered.path == profile.projects[proj_idx].path:
                            registered.name = new_name
                            save_config(config)
                            break
            except Exception:
                pass



# ---------------------------------------------------------------------------
# Delete helpers
# ---------------------------------------------------------------------------


def _kill_session_process(
    window_name: str,
    tmux_session: object | None,
) -> None:
    """Kill the agent process in a tmux window, then kill the window."""
    import signal  # noqa: PLC0415

    from hq.status import _find_agent_child  # noqa: PLC0415

    if tmux_session is None:
        return
    try:
        for win in tmux_session.windows:  # type: ignore[attr-defined]
            wname = win.window_name or ""
            if wname != window_name:
                continue
            pane = win.active_pane
            if pane is not None:
                pid_str = pane.pane_pid
                if pid_str:
                    try:
                        shell_pid = int(pid_str)
                        agent_pid = _find_agent_child(shell_pid)
                        if agent_pid is not None:
                            try:
                                os.kill(agent_pid, signal.SIGTERM)
                            except OSError:
                                pass
                    except (ValueError, TypeError):
                        pass
            try:
                win.kill()
            except Exception:
                pass
            break
    except Exception:
        pass


def _execute_delete(
    state: SidebarState,
    profile: Profile,
    tmux_session: object | None,
) -> None:
    """Execute confirmed deletion of a session or project."""
    target = state.delete_target
    if target is None:
        return

    if target.startswith("session:"):
        window_name = target[len("session:"):]
        _kill_session_process(window_name, tmux_session)
        state.active_windows.pop(window_name, None)
        state.session_labels.pop(window_name, None)
        state.manual_labels.discard(window_name)
        state.agent_statuses.pop(window_name, None)
        state.window_agent_types.pop(window_name, None)
        state.dead_since.pop(window_name, None)
        # Clamp session_index
        sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
        if state.session_index >= len(sessions):
            state.session_index = max(0, len(sessions) - 1)

    elif target.startswith("project:"):
        proj_idx = int(target[len("project:"):])
        if 0 <= proj_idx < len(profile.projects):
            removed = profile.projects.pop(proj_idx)
            try:
                config = load_config()
                p = find_profile(config, profile.name)
                if p is not None:
                    p.projects = [project for project in p.projects if project.path != removed.path]
                    save_config(config)
            except Exception:
                pass
            num_projects = len(profile.projects)
            if state.project_index >= num_projects:
                state.project_index = max(0, num_projects - 1)


# ---------------------------------------------------------------------------
# Global fast-jump: FIFO + tmux key binding for cross-pane triggering
# ---------------------------------------------------------------------------

_FIFO_DIR = Path("/tmp")  # noqa: S108


def _fifo_path(profile_name: str | None = None) -> Path:
    """Return the named pipe path for a sidebar process.

    When *profile_name* is given the FIFO is keyed by profile (stable across
    restarts).  Falls back to PID-based naming for backward compat in tests.
    """
    if profile_name:
        return _FIFO_DIR / f"hq-fastjump-{profile_name}.fifo"
    return _FIFO_DIR / f"hq-fastjump-{os.getpid()}.fifo"


def _create_fastjump_fifo(profile_name: str | None = None) -> int | None:
    """Create the FIFO and return its fd opened for non-blocking reading.

    Returns None if the FIFO cannot be created (e.g. permission error).
    """
    path = _fifo_path(profile_name)
    try:
        path.unlink(missing_ok=True)
        os.mkfifo(path, mode=stat.S_IRUSR | stat.S_IWUSR)
        # Open read end non-blocking.  Also open write end so select() doesn't
        # return EOF immediately when no writer is connected yet.
        fd = os.open(str(path), os.O_RDONLY | os.O_NONBLOCK)
        return fd
    except OSError:
        return None


def _cleanup_fastjump_fifo(fd: int | None, profile_name: str | None = None) -> None:
    """Close the FIFO fd and remove the file."""
    if fd is not None:
        try:
            os.close(fd)
        except OSError:
            pass
    try:
        _fifo_path(profile_name).unlink(missing_ok=True)
    except OSError:
        pass


def _register_tmux_bindings(tmux_session_name: str, switch_key: str | None = "C-p") -> None:
    """Register fast-jump, previous-session, and optional session-search keys.

    The bindings are **server-global** (root key table), so when multiple HQ
    profiles run concurrently each one would overwrite the other's FIFO path.

    Fix: the binding itself dynamically resolves the FIFO path from the current
    tmux session name at trigger time via tmux's own format expansion —
    ``#{s/^hq-//:session_name}`` strips the ``hq-`` prefix from the session
    name, producing ``/tmp/hq-fastjump-{PROFILE}.fifo``.  Using tmux's format
    substitution (not shell ``$(...)``) avoids nested single-quote parsing
    errors that previously broke both bindings with ``syntax error``.
    Non-HQ sessions fall through via ``send-keys``.
    """
    fifo_dir = str(_FIFO_DIR)
    _write_f = f"echo f > {fifo_dir}/hq-fastjump-#{{s/^hq-//:session_name}}.fifo"
    _write_qs = f"echo ] > {fifo_dir}/hq-fastjump-#{{s/^hq-//:session_name}}.fifo"
    _is_hq = "tmux display-message -p '#{session_name}' | grep -q '^hq-'"

    bindings = [
        ("C-f", _write_f, "send-keys C-f"),
        ("C-]", _write_qs, "send-keys C-]"),
    ]
    if switch_key:
        bindings.append((switch_key, f"echo p > {fifo_dir}/hq-fastjump-#{{s/^hq-//:session_name}}.fifo",
                         f"send-keys {switch_key}"))
    for key, write_cmd, passthrough in bindings:
        try:
            subprocess.run(  # noqa: S603, S607
                [
                    "tmux", "bind-key", "-n", key,
                    "if-shell", _is_hq,
                    f"run-shell '{write_cmd}'",
                    passthrough,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass


def _unregister_tmux_bindings(switch_key: str | None = "C-p") -> None:
    """Remove the sidebar root bindings after the last sidebar exits.

    Only called when **no** HQ sidebars remain (last one to exit cleans up).
    We check for remaining hq-fastjump-*.fifo files — if any exist, another
    sidebar is still running and the bindings should stay.
    """
    remaining = list(_FIFO_DIR.glob("hq-fastjump-*.fifo"))
    if remaining:
        return  # another sidebar is still alive — keep the bindings
    for key in ("C-f", "C-]", *([switch_key] if switch_key else [])):
        try:
            subprocess.run(  # noqa: S603, S607
                ["tmux", "unbind-key", "-n", key],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass


def _drain_fifo(fd: int) -> str:
    """Read all available bytes from the FIFO and return as stripped string.

    Returns the signal content (e.g. "f" for fast-jump, "]" for quick-switch),
    or "" if nothing was read.
    """
    buf = b""
    while True:
        try:
            data = os.read(fd, 256)
            if data:
                buf += data
            else:
                break
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                break
            raise
    return buf.decode("utf-8", errors="replace").strip()


# ---------------------------------------------------------------------------
# iTerm2 pane focus helpers
# ---------------------------------------------------------------------------


def _focus_left_pane() -> None:
    """Switch iTerm2 focus from the tmux pane (right) to the sidebar (left).

    Mirror of _focus_right_pane — finds the other session in the current tab.
    """
    if remote_focus_enabled():
        emit_focus(FOCUS_SELF)  # sidebar runs on another host: the local pane wrapper acts
        return
    try:
        subprocess.Popen(  # noqa: S603, S607
            [
                "osascript",
                "-e",
                (
                    'tell application "iTerm2"\n'
                    "  tell current tab of current window\n"
                    "    set curID to id of current session\n"
                    "    repeat with s in sessions\n"
                    "      if id of s is not curID then\n"
                    "        select s\n"
                    "        exit repeat\n"
                    "      end if\n"
                    "    end repeat\n"
                    "  end tell\n"
                    "end tell"
                ),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        pass  # osascript not available — no-op


def _focus_right_pane() -> None:
    """Switch iTerm2 focus from the sidebar (left pane) to the tmux pane (right).

    Uses AppleScript via osascript to select the other session in the current
    tab by finding the first session whose id differs from the current one.
    This is robust regardless of session creation order or index assignment —
    the previous index-based approach broke when the sidebar pane (created
    second via async_split_pane) got a higher index than the right pane.
    Runs asynchronously (Popen) so it doesn't block the sidebar event loop.
    No-op if osascript is unavailable.
    """
    if remote_focus_enabled():
        emit_focus(FOCUS_OTHER)  # sidebar runs on another host: the local pane wrapper acts
        return
    try:
        subprocess.Popen(  # noqa: S603, S607
            [
                "osascript",
                "-e",
                (
                    'tell application "iTerm2"\n'
                    "  tell current tab of current window\n"
                    "    set curID to id of current session\n"
                    "    repeat with s in sessions\n"
                    "      if id of s is not curID then\n"
                    "        select s\n"
                    "        exit repeat\n"
                    "      end if\n"
                    "    end repeat\n"
                    "  end tell\n"
                    "end tell"
                ),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        pass  # osascript not available — no-op


# ---------------------------------------------------------------------------
# Reorder helpers
# ---------------------------------------------------------------------------


def _swap_projects(profile: Profile, idx_a: int, idx_b: int) -> None:
    """Swap two projects in the profile and persist to config."""
    projects = profile.projects
    if 0 <= idx_a < len(projects) and 0 <= idx_b < len(projects):
        projects[idx_a], projects[idx_b] = projects[idx_b], projects[idx_a]
        # Persist to config
        try:
            config = load_config()
            p = find_profile(config, profile.name)
            if p is not None and idx_a < len(p.projects) and idx_b < len(p.projects):
                p.projects[idx_a], p.projects[idx_b] = p.projects[idx_b], p.projects[idx_a]
                save_config(config)
        except Exception:
            pass


def _swap_sessions(
    state: SidebarState,
    profile: Profile,
    project_index: int,
    idx_a: int,
    idx_b: int,
) -> None:
    """Swap two sessions (active_windows order) within a project.

    Python dicts are insertion-ordered since 3.7. To swap two entries
    we rebuild active_windows with the two window names exchanged
    in position for the relevant project.
    """
    if project_index < 0 or project_index >= len(profile.projects):
        return
    proj = profile.projects[project_index]
    proj_sessions = [wn for wn, pn in state.active_windows.items() if pn == proj.name]
    if not (0 <= idx_a < len(proj_sessions) and 0 <= idx_b < len(proj_sessions)):
        return
    proj_sessions[idx_a], proj_sessions[idx_b] = proj_sessions[idx_b], proj_sessions[idx_a]
    # Rebuild active_windows preserving order: replace project's sessions in new order
    new_windows: dict[str, str] = {}
    proj_session_set = {wn for wn, pn in state.active_windows.items() if pn == proj.name}
    proj_iter = iter(proj_sessions)
    for wn, pn in state.active_windows.items():
        if wn in proj_session_set:
            reordered_wn = next(proj_iter)
            new_windows[reordered_wn] = pn
        else:
            new_windows[wn] = pn
    state.active_windows = new_windows


# ---------------------------------------------------------------------------
# State machine keyboard handler (extracted for testability)
# ---------------------------------------------------------------------------


def handle_key(
    key: str,
    state: SidebarState,
    profile: Profile,
    tmux_session: object | None = None,
) -> SidebarState:
    """Handle a single keypress and return the updated SidebarState.

    ``tmux_session`` is a libtmux.Session object (optional; None in tests).
    Side effects (tmux window creation, window.select()) are only executed
    when tmux_session is provided.

    In multi-mode (state.multi_mode is True), uses _build_flat_items_multi and
    handles profile-indexed tuples. The ``profile`` arg is used as fallback;
    the active profile is resolved from ``state.profiles[state.active_profile_index]``.
    """
    if state.multi_mode:
        return _handle_key_multi(key, state, profile, tmux_session)

    if state.mode == SidebarMode.SESSION_SWITCHER:
        return _handle_switcher_key(key, state, profile, tmux_session)
    if key == chr(ord(state.switch_key[-1]) - ord("a") + 1) and state.mode == SidebarMode.PROJECT_LIST:
        state.mode = SidebarMode.SESSION_SWITCHER
        state.switch_query = ""
        state.switch_index = 0
        state.switch_error = None
        state.hint_mode = False
        state.hint_labels = {}
        state._dirty = True
        return state

    num_projects = len(profile.projects)

    if state.mode == SidebarMode.PROJECT_LIST:
        # Clear transient delete error on next keypress
        state.delete_error = None
        # Cancel hint mode on any key that isn't "f" toggle or a valid hint letter
        if state.hint_mode and key != "f" and key not in state.hint_labels:
            state.hint_mode = False
            state.hint_labels = {}

        if key in ("j", readchar.key.DOWN):
            if state.nav_level == 0:
                # Navigate within project level (projects + add_project button)
                max_idx = max(0, num_projects - 1) if state.project_scoped else num_projects
                state.project_index = min(state.project_index + 1, max_idx)
            elif state.nav_level == 1:
                # Navigate within sessions + add_session button
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                max_sess = len(sessions)  # add_session is at index len(sessions)
                if state.session_index < max_sess:
                    state.session_index += 1
                else:
                    # On add_session — cross to next project's first session
                    for pi in range(state.project_index + 1, num_projects):
                        next_sessions = _get_project_sessions(profile, state.active_windows, pi)
                        if next_sessions:
                            state.project_index = pi
                            state.session_index = 0
                            break
                    # else: stay on add_session (no next project with sessions)

        elif key in ("k", readchar.key.UP):
            if state.nav_level == 0:
                state.project_index = max(state.project_index - 1, 0)
            elif state.nav_level == 1:
                if state.session_index > 0:
                    state.session_index -= 1
                else:
                    # On first session — cross to previous project's last session
                    for pi in range(state.project_index - 1, -1, -1):
                        prev_sessions = _get_project_sessions(profile, state.active_windows, pi)
                        if prev_sessions:
                            state.project_index = pi
                            state.session_index = len(prev_sessions) - 1
                            break
                    # else: stay at session_index 0 (no previous project with sessions)

        elif key in ("l", readchar.key.RIGHT):
            # Drill into sessions of the current project (always available — add_session is always there)
            if state.nav_level == 0 and state.project_index < num_projects:
                state.nav_level = 1
                state.session_index = 0

        elif key in ("h", readchar.key.LEFT):
            # Go back up to project level
            if state.nav_level == 1:
                state.nav_level = 0
                state.session_index = 0

        elif key in ("\r", "\n"):
            if state.nav_level == 0:
                if state.project_index < num_projects:
                    # Enter on a project -> PROJECT_MENU
                    state.saved_project_index = state.project_index
                    state.mode = SidebarMode.PROJECT_MENU
                    state.menu_index = 0
                elif state.project_index == num_projects and not state.project_scoped:
                    # Enter on add_project -> ADD_PROJECT folder browser
                    state.saved_project_index = state.project_index
                    root_path = Path(profile.root).expanduser().resolve()
                    state.mode = SidebarMode.ADD_PROJECT
                    state.browser_path = root_path
                    state.browser_entries = _scan_directories(root_path, profile)
                    state.browser_index = 0
            elif state.nav_level == 1:
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                if state.session_index == len(sessions):
                    # Enter on add_session -> open PROJECT_MENU for agent selection
                    if state.project_index < num_projects:
                        state.mode = SidebarMode.PROJECT_MENU
                        state.menu_index = 0
                elif state.session_index < len(sessions):
                    wname = sessions[state.session_index]
                    if wname in state.dead_since:
                        # Dead session: resume instead of creating new
                        pname = state.active_windows.get(wname)
                        if pname:
                            proj = next((p for p in profile.projects if p.name == pname), None)
                            if proj:
                                abs_path = Path(profile.root) / proj.path
                                # Capture recorded agent type BEFORE popping it
                                resumed_agent = state.window_agent_types.get(wname)
                                # Remove the dead session state
                                del state.dead_since[wname]
                                del state.active_windows[wname]
                                state.window_agent_types.pop(wname, None)
                                if wname not in state.manual_labels:
                                    state.session_labels.pop(wname, None)
                                # Try to resume the dead session by matching its ID
                                session_info = _find_session_for_window(wname, str(abs_path))
                                if session_info:
                                    _launch_resume_session(state, proj, abs_path, session_info, tmux_session, profile, agent_name=resumed_agent)
                                else:
                                    _launch_new_session(state, proj, abs_path, tmux_session, profile,
                                                        agent_command=_get_agent_command(profile, resumed_agent) if resumed_agent else None)
                                _focus_right_pane()
                    else:
                        # Enter on a live session -> switch tmux window
                        _set_active_tmux_window(state, wname)
                        if tmux_session is not None:
                            try:
                                wins = tmux_session.windows.filter(window_name=wname)
                                for win in wins:
                                    tmux_session.select_window(win.window_id)
                                    break
                            except Exception:
                                pass
                        _focus_right_pane()

        elif key == "r":
            if state.nav_level == 1:
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                if sessions and state.session_index < len(sessions):
                    wname = sessions[state.session_index]
                    state.saved_project_index = state.project_index
                    state.rename_target = f"session:{wname}"
                    state.rename_buffer = ""
                    state.mode = SidebarMode.RENAME_INPUT
            elif state.nav_level == 0 and state.project_index < num_projects:
                proj_idx = state.project_index
                state.saved_project_index = state.project_index
                state.rename_target = f"project:{proj_idx}"
                state.rename_buffer = ""
                state.mode = SidebarMode.RENAME_INPUT

        elif key == "n":
            if state.nav_level == 1:
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                if sessions and state.session_index < len(sessions):
                    wname = sessions[state.session_index]
                    pname = state.active_windows.get(wname)
                    if pname:
                        proj = next((p for p in profile.projects if p.name == pname), None)
                        if proj:
                            abs_path = Path(profile.root) / proj.path
                            claude_dir = project_claude_dir(str(abs_path))
                            parts = wname.split(":", 1)
                            prefix = parts[1] if len(parts) == 2 else None
                            jsonl_path = None
                            if prefix and claude_dir.exists():
                                matches = sorted(
                                    claude_dir.glob(f"{prefix}*.jsonl"),
                                    key=lambda p: p.stat().st_mtime,
                                    reverse=True,
                                )
                                if matches:
                                    jsonl_path = matches[0]
                            if jsonl_path is None and claude_dir.exists():
                                all_files = sorted(
                                    claude_dir.glob("*.jsonl"),
                                    key=lambda p: p.stat().st_mtime,
                                    reverse=True,
                                )
                                if all_files:
                                    jsonl_path = all_files[0]
                            if jsonl_path is not None:
                                # Do not clear manual_labels here — the AI naming callback
                                # will handle that only if a name successfully resolves.
                                state.session_labels[wname] = "naming..."
                                request_ai_name(wname, jsonl_path, state)

        elif key == "J":
            # Move current item down (Shift+J)
            if state.nav_level == 0 and state.project_index < num_projects:
                next_idx = state.project_index + 1
                if next_idx < num_projects:
                    _swap_projects(profile, state.project_index, next_idx)
                    state.project_index = next_idx
            elif state.nav_level == 1:
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                if state.session_index < len(sessions):
                    next_idx = state.session_index + 1
                    if next_idx < len(sessions):
                        _swap_sessions(state, profile, state.project_index, state.session_index, next_idx)
                        state.session_index = next_idx

        elif key == "K":
            # Move current item up (Shift+K)
            if state.nav_level == 0 and state.project_index < num_projects:
                prev_idx = state.project_index - 1
                if prev_idx >= 0:
                    _swap_projects(profile, state.project_index, prev_idx)
                    state.project_index = prev_idx
            elif state.nav_level == 1:
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                if state.session_index < len(sessions):
                    prev_idx = state.session_index - 1
                    if prev_idx >= 0:
                        _swap_sessions(state, profile, state.project_index, state.session_index, prev_idx)
                        state.session_index = prev_idx

        elif key == "f":
            if state.hint_mode:
                # Toggle off
                state.hint_mode = False
                state.hint_labels = {}
            else:
                # Toggle on — assign a-z labels to each project and its sessions
                available = [chr(ord("a") + i) for i in range(26) if chr(ord("a") + i) not in SIDEBAR_BOUND_KEYS]
                state.hint_mode = True
                labels: dict[str, tuple[int, int]] = {}
                letter_idx = 0
                for pi in range(num_projects):
                    if letter_idx >= len(available):
                        break
                    labels[available[letter_idx]] = (pi, -1)
                    letter_idx += 1
                    sessions = _get_project_sessions(profile, state.active_windows, pi)
                    for si in range(len(sessions)):
                        if letter_idx >= len(available):
                            break
                        labels[available[letter_idx]] = (pi, si)
                        letter_idx += 1
                state.hint_labels = labels

        elif state.hint_mode and len(key) == 1 and key in state.hint_labels:
            # Jump to the hinted item
            pi, si = state.hint_labels[key]
            state.project_index = pi
            if si == -1:
                # Jump to project level
                state.nav_level = 0
                state.session_index = 0
            else:
                # Jump to session level
                state.nav_level = 1
                state.session_index = si
                # Also switch tmux window to this session
                sessions = _get_project_sessions(profile, state.active_windows, pi)
                if si < len(sessions):
                    wname = sessions[si]
                    _set_active_tmux_window(state, wname)
                    if tmux_session is not None:
                        try:
                            wins = tmux_session.windows.filter(window_name=wname)
                            for win in wins:
                                tmux_session.select_window(win.window_id)
                                break
                        except Exception:
                            pass
                    _focus_right_pane()
            state.hint_mode = False
            state.hint_labels = {}

        elif key == "d":
            if state.nav_level == 1:
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                if sessions and state.session_index < len(sessions):
                    wname = sessions[state.session_index]
                    state.delete_target = f"session:{wname}"
                    state.mode = SidebarMode.CONFIRM_DELETE
            elif state.nav_level == 0 and state.project_index < num_projects:
                proj = profile.projects[state.project_index]
                has_sessions = any(
                    pname == proj.name for pname in state.active_windows.values()
                )
                if has_sessions:
                    state.delete_error = f"Cannot delete '{proj.name}' — stop sessions first"
                else:
                    state.delete_target = f"project:{state.project_index}"
                    state.mode = SidebarMode.CONFIRM_DELETE

    elif state.mode == SidebarMode.CONFIRM_DELETE:
        if key in ("y", "Y"):
            _execute_delete(state, profile, tmux_session)
            state.mode = SidebarMode.PROJECT_LIST
            state.delete_target = None
        elif key in ("n", "N", readchar.key.ESC):
            state.mode = SidebarMode.PROJECT_LIST
            state.delete_target = None

    elif state.mode == SidebarMode.RENAME_INPUT:
        if key == readchar.key.ESC:
            # Cancel rename — restore cursor position
            state.mode = SidebarMode.PROJECT_LIST
            state.rename_buffer = ""
            state.rename_target = None
            if state.saved_project_index is not None:
                state.project_index = state.saved_project_index
                state.saved_project_index = None
        elif key in ("\r", "\n"):
            # Apply rename
            _apply_rename(state, profile)
            state.mode = SidebarMode.PROJECT_LIST
            state.rename_buffer = ""
            state.rename_target = None
        elif key in ("\x7f", "\x08", readchar.key.BACKSPACE):
            # Backspace — remove last character
            state.rename_buffer = state.rename_buffer[:-1]
        elif len(key) == 1 and key.isprintable():
            # Printable character — append to buffer
            state.rename_buffer += key

    elif state.mode == SidebarMode.PROJECT_MENU:
        try:
            _menu_cfg = load_config()
            _num_agents = len(_menu_cfg.agents)
        except Exception:
            _menu_cfg = None
            _num_agents = 1
        if key in ("j", readchar.key.DOWN):
            state.menu_index = min(state.menu_index + 1, _num_agents)

        elif key in ("k", readchar.key.UP):
            state.menu_index = max(state.menu_index - 1, 0)

        elif key == readchar.key.ESC:
            state.mode = SidebarMode.PROJECT_LIST
            if state.saved_project_index is not None:
                state.project_index = state.saved_project_index
                state.saved_project_index = None

        elif key in ("\r", "\n"):
            if state.project_index < len(profile.projects):
                proj = profile.projects[state.project_index]
                abs_path = Path(profile.root) / proj.path

                if state.menu_index < _num_agents:
                    # New session with selected agent
                    agent_cmd = _menu_cfg.agents[state.menu_index].command if _menu_cfg and _menu_cfg.agents else "claude"
                    _launch_new_session(state, proj, abs_path, tmux_session, profile, agent_command=agent_cmd)
                    _focus_right_pane()
                    # Auto-focus: navigate to new session
                    state.nav_level = 1
                    new_sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                    state.session_index = len(new_sessions) - 1 if new_sessions else 0
                    state.mode = SidebarMode.PROJECT_LIST

                elif state.menu_index == _num_agents:
                    # Resume session — load sessions only on explicit selection (T-03-06)
                    if proj.name not in state.sessions:
                        state.sessions[proj.name] = list_sessions(str(abs_path))
                    state.mode = SidebarMode.RESUME_LIST
                    state.resume_index = 0

    elif state.mode == SidebarMode.RESUME_LIST:
        sessions: list[SessionInfo] = []
        if state.project_index < len(profile.projects):
            proj = profile.projects[state.project_index]
            sessions = state.sessions.get(proj.name, [])

        if key in ("j", readchar.key.DOWN):
            max_sess = max(0, len(sessions) - 1)
            state.resume_index = min(state.resume_index + 1, max_sess)

        elif key in ("k", readchar.key.UP):
            state.resume_index = max(state.resume_index - 1, 0)

        elif key == readchar.key.ESC:
            state.mode = SidebarMode.PROJECT_MENU

        elif key in ("\r", "\n"):
            if state.project_index < len(profile.projects) and sessions:
                if state.resume_index < len(sessions):
                    proj = profile.projects[state.project_index]
                    abs_path = Path(profile.root) / proj.path
                    info = sessions[state.resume_index]
                    _launch_resume_session(state, proj, abs_path, info, tmux_session, profile, agent_name="claude")
                    _focus_right_pane()
                    # Auto-focus: navigate to resumed session
                    state.nav_level = 1
                    new_sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                    state.session_index = len(new_sessions) - 1 if new_sessions else 0
                    state.mode = SidebarMode.PROJECT_LIST

    elif state.mode == SidebarMode.ADD_PROJECT:
        browser_path = state.browser_path
        if browser_path is None:
            return state

        root_path = Path(profile.root).expanduser().resolve()
        at_root = browser_path.resolve() == root_path

        # Build the full display entries list (same logic as _render_add_project)
        display_entries: list[str] = []
        if not at_root:
            display_entries.append("..")
        display_entries.extend(state.browser_entries)

        total_entries = len(display_entries)

        if key in ("j", readchar.key.DOWN):
            state.browser_index = min(state.browser_index + 1, max(0, total_entries - 1))

        elif key in ("k", readchar.key.UP):
            state.browser_index = max(state.browser_index - 1, 0)

        elif key == readchar.key.ESC:
            state.mode = SidebarMode.PROJECT_LIST
            state.browser_path = None
            state.browser_entries = []
            state.browser_index = 0
            if state.saved_project_index is not None:
                state.project_index = state.saved_project_index
                state.saved_project_index = None

        elif key in ("\r", "\n"):
            if total_entries > 0 and state.browser_index < total_entries:
                selected_entry = display_entries[state.browser_index]
                if selected_entry == "..":
                    # Navigate up — but never above profile.root
                    parent = browser_path.parent
                    if parent != root_path.parent and browser_path != root_path:
                        # Only go up if parent is at or below root_path
                        try:
                            parent.relative_to(root_path)
                            # parent is inside root — allowed
                            new_path = parent
                        except ValueError:
                            # parent is above root — clamp to root
                            new_path = root_path
                        state.browser_path = new_path
                        state.browser_entries = _scan_directories(new_path, profile)
                        state.browser_index = 0
                    else:
                        # Already at root or one level above — go to root at minimum
                        state.browser_path = root_path
                        state.browser_entries = _scan_directories(root_path, profile)
                        state.browser_index = 0
                else:
                    # Navigate into the selected subdirectory
                    new_path = browser_path / selected_entry
                    state.browser_path = new_path
                    state.browser_entries = _scan_directories(new_path, profile)
                    state.browser_index = 0

        elif key == "a":
            # Accept current browser_path as a new project
            # Check if already registered (by path relative to root)
            try:
                relative_path = browser_path.relative_to(root_path)
            except ValueError:
                # browser_path is not under root — do nothing
                return state

            rel_str = str(relative_path)
            registered_paths = {proj.path for proj in profile.projects}

            if rel_str not in registered_paths:
                project_name = browser_path.name
                new_project = Project(name=project_name, path=rel_str)
                # Persist to config
                try:
                    config = load_config()
                    add_project(config, profile.name, new_project)
                    save_config(config)
                except Exception:
                    pass
                # Update in-memory profile immediately
                profile.projects.append(new_project)
                # Return to project list
                state.mode = SidebarMode.PROJECT_LIST
                state.browser_path = None
                state.browser_entries = []
                state.browser_index = 0

    state._dirty = True
    return state


def _handle_key_multi(
    key: str,
    state: SidebarState,
    profile: Profile,
    tmux_session: object | None = None,
) -> SidebarState:
    """Handle keypresses in multi-profile mode.

    Uses _build_flat_items_multi and resolves the active profile from
    state.profiles[state.active_profile_index] for menu/resume/add modes.
    """
    import subprocess  # noqa: PLC0415

    flat = _build_flat_items_multi(state.profiles, state.active_windows)

    def _get_active_profile() -> Profile:
        if state.active_profile_index < len(state.profiles):
            return state.profiles[state.active_profile_index]
        return profile

    def _get_tmux_session_for_profile(prof: Profile) -> object | None:
        return state.tmux_sessions.get(prof.name)

    if state.mode == SidebarMode.PROJECT_LIST:
        if key in ("j", readchar.key.DOWN):
            max_idx = max(0, len(flat) - 1)
            state.project_index = min(state.project_index + 1, max_idx)

        elif key in ("k", readchar.key.UP):
            state.project_index = max(state.project_index - 1, 0)

        elif key in ("\r", "\n"):
            if state.project_index < len(flat):
                item_type, item_value = flat[state.project_index]
                if item_type == "profile_header":
                    # Profile headers are not actionable — no-op
                    pass
                elif item_type == "project":
                    pi, proj_idx = item_value  # type: ignore[misc]
                    state.active_profile_index = pi
                    state.project_index = proj_idx
                    state.mode = SidebarMode.PROJECT_MENU
                    state.menu_index = 0
                    # Switch tmux client to this profile's session
                    prof = state.profiles[pi]
                    subprocess.run(
                        ["tmux", "switch-client", "-t", f"=hq-{prof.name}"],
                        check=False,
                        capture_output=True,
                    )
                elif item_type == "session":
                    pi, wkey = item_value  # type: ignore[misc]
                    prof = state.profiles[pi]
                    prefix = f"{prof.name}/"
                    real_wname = wkey[len(prefix):] if wkey.startswith(prefix) else wkey

                    if wkey in state.dead_since:
                        # Dead session: resume instead of creating new
                        pname = state.active_windows.get(wkey)
                        if pname:
                            proj = next((p for p in prof.projects if p.name == pname), None)
                            if proj:
                                abs_path = Path(prof.root) / proj.path
                                # Capture recorded agent type BEFORE popping it
                                resumed_agent = state.window_agent_types.get(wkey)
                                del state.dead_since[wkey]
                                del state.active_windows[wkey]
                                state.window_agent_types.pop(wkey, None)
                                if wkey not in state.manual_labels:
                                    state.session_labels.pop(wkey, None)
                                ts = _get_tmux_session_for_profile(prof)
                                # Try to resume the dead session by matching its ID
                                session_info = _find_session_for_window(real_wname, str(abs_path))
                                if session_info:
                                    _launch_resume_session(state, proj, abs_path, session_info, ts, prof, agent_name=resumed_agent)
                                else:
                                    _launch_new_session(state, proj, abs_path, ts, prof,
                                                        agent_command=_get_agent_command(prof, resumed_agent) if resumed_agent else None)
                                # Re-key the bare window name with the profile
                                # prefix so the session stays visible in the
                                # --all tree and gets status-polled (bug #39)
                                _rekey_new_window(state, prof)
                    else:
                        # Switch tmux client to this profile's session
                        subprocess.run(
                            ["tmux", "switch-client", "-t", f"=hq-{prof.name}"],
                            check=False,
                            capture_output=True,
                        )
                        # Select the window in that session
                        ts = _get_tmux_session_for_profile(prof)
                        if ts is not None:
                            try:
                                wins = ts.windows.filter(window_name=real_wname)  # type: ignore[attr-defined]
                                for win in wins:
                                    ts.select_window(win.window_id)
                                    break
                            except Exception:
                                pass
                elif item_type == "add_project":
                    pi = int(item_value)
                    state.active_profile_index = pi
                    prof = state.profiles[pi]
                    root_path = Path(prof.root).expanduser().resolve()
                    state.mode = SidebarMode.ADD_PROJECT
                    state.browser_path = root_path
                    state.browser_entries = _scan_directories(root_path, prof)
                    state.browser_index = 0

        elif key == "r":
            if state.project_index < len(flat):
                item_type, item_value = flat[state.project_index]
                if item_type == "session":
                    pi, wkey = item_value  # type: ignore[misc]
                    state.active_profile_index = pi
                    state.rename_target = f"session:{wkey}"
                    state.rename_buffer = state.session_labels.get(wkey, wkey)
                    state.mode = SidebarMode.RENAME_INPUT
                elif item_type == "project":
                    pi, proj_idx = item_value  # type: ignore[misc]
                    state.active_profile_index = pi
                    state.rename_target = f"project:{proj_idx}"
                    state.rename_buffer = state.profiles[pi].projects[proj_idx].name
                    state.mode = SidebarMode.RENAME_INPUT

        elif key == "n":
            if state.project_index < len(flat):
                item_type, item_value = flat[state.project_index]
                if item_type == "session":
                    pi, wkey = item_value  # type: ignore[misc]
                    prof = state.profiles[pi]
                    prefix = f"{prof.name}/"
                    pname = state.active_windows.get(wkey)
                    if pname:
                        proj = next((p for p in prof.projects if p.name == pname), None)
                        if proj:
                            abs_path = Path(prof.root) / proj.path
                            claude_dir = project_claude_dir(str(abs_path))
                            # Strip profile prefix for session ID matching
                            bare_wname = wkey[len(prefix):] if wkey.startswith(prefix) else wkey
                            parts = bare_wname.split(":", 1)
                            sid_prefix = parts[1] if len(parts) == 2 else None
                            jsonl_path = None
                            if sid_prefix and claude_dir.exists():
                                matches = sorted(
                                    claude_dir.glob(f"{sid_prefix}*.jsonl"),
                                    key=lambda p: p.stat().st_mtime,
                                    reverse=True,
                                )
                                if matches:
                                    jsonl_path = matches[0]
                            if jsonl_path is None and claude_dir.exists():
                                all_files = sorted(
                                    claude_dir.glob("*.jsonl"),
                                    key=lambda p: p.stat().st_mtime,
                                    reverse=True,
                                )
                                if all_files:
                                    jsonl_path = all_files[0]
                            if jsonl_path is not None:
                                # Do not clear manual_labels here — the AI naming callback
                                # will handle that only if a name successfully resolves.
                                state.session_labels[wkey] = "naming..."
                                request_ai_name(wkey, jsonl_path, state)

    elif state.mode == SidebarMode.RENAME_INPUT:
        active_prof = _get_active_profile()
        if key == readchar.key.ESC:
            state.mode = SidebarMode.PROJECT_LIST
            state.rename_buffer = ""
            state.rename_target = None
        elif key in ("\r", "\n"):
            _apply_rename(state, active_prof)
            state.mode = SidebarMode.PROJECT_LIST
            state.rename_buffer = ""
            state.rename_target = None
        elif key in ("\x7f", "\x08", readchar.key.BACKSPACE):
            state.rename_buffer = state.rename_buffer[:-1]
        elif len(key) == 1 and key.isprintable():
            state.rename_buffer += key

    elif state.mode == SidebarMode.PROJECT_MENU:
        active_prof = _get_active_profile()
        try:
            _mmenu_cfg = load_config()
            _mnum_agents = len(_mmenu_cfg.agents)
        except Exception:
            _mmenu_cfg = None
            _mnum_agents = 1
        if key in ("j", readchar.key.DOWN):
            state.menu_index = min(state.menu_index + 1, _mnum_agents)
        elif key in ("k", readchar.key.UP):
            state.menu_index = max(state.menu_index - 1, 0)
        elif key == readchar.key.ESC:
            state.mode = SidebarMode.PROJECT_LIST
        elif key in ("\r", "\n"):
            if state.project_index < len(active_prof.projects):
                proj = active_prof.projects[state.project_index]
                abs_path = Path(active_prof.root) / proj.path
                ts = _get_tmux_session_for_profile(active_prof)
                if state.menu_index < _mnum_agents:
                    # New session with selected agent
                    agent_cmd = _mmenu_cfg.agents[state.menu_index].command if _mmenu_cfg and _mmenu_cfg.agents else "claude"
                    _launch_new_session(state, proj, abs_path, ts, active_prof, agent_command=agent_cmd)
                    # Prefix the new window key for multi-mode
                    # _launch_new_session already added the bare key; we need to re-key it
                    _rekey_new_window(state, active_prof)
                    state.mode = SidebarMode.PROJECT_LIST
                elif state.menu_index == _mnum_agents:
                    if proj.name not in state.sessions:
                        state.sessions[proj.name] = list_sessions(str(abs_path))
                    state.mode = SidebarMode.RESUME_LIST
                    state.resume_index = 0

    elif state.mode == SidebarMode.RESUME_LIST:
        active_prof = _get_active_profile()
        sessions: list[SessionInfo] = []
        if state.project_index < len(active_prof.projects):
            proj = active_prof.projects[state.project_index]
            sessions = state.sessions.get(proj.name, [])

        if key in ("j", readchar.key.DOWN):
            max_sess = max(0, len(sessions) - 1)
            state.resume_index = min(state.resume_index + 1, max_sess)
        elif key in ("k", readchar.key.UP):
            state.resume_index = max(state.resume_index - 1, 0)
        elif key == readchar.key.ESC:
            state.mode = SidebarMode.PROJECT_MENU
        elif key in ("\r", "\n"):
            if state.project_index < len(active_prof.projects) and sessions:
                if state.resume_index < len(sessions):
                    proj = active_prof.projects[state.project_index]
                    abs_path = Path(active_prof.root) / proj.path
                    info = sessions[state.resume_index]
                    ts = _get_tmux_session_for_profile(active_prof)
                    _launch_resume_session(state, proj, abs_path, info, ts, active_prof, agent_name="claude")
                    _rekey_new_window(state, active_prof)
                    state.mode = SidebarMode.PROJECT_LIST

    elif state.mode == SidebarMode.ADD_PROJECT:
        active_prof = _get_active_profile()
        browser_path = state.browser_path
        if browser_path is None:
            return state

        root_path = Path(active_prof.root).expanduser().resolve()
        at_root = browser_path.resolve() == root_path
        display_entries: list[str] = []
        if not at_root:
            display_entries.append("..")
        display_entries.extend(state.browser_entries)
        total_entries = len(display_entries)

        if key in ("j", readchar.key.DOWN):
            state.browser_index = min(state.browser_index + 1, max(0, total_entries - 1))
        elif key in ("k", readchar.key.UP):
            state.browser_index = max(state.browser_index - 1, 0)
        elif key == readchar.key.ESC:
            state.mode = SidebarMode.PROJECT_LIST
            state.browser_path = None
            state.browser_entries = []
            state.browser_index = 0
        elif key in ("\r", "\n"):
            if total_entries > 0 and state.browser_index < total_entries:
                selected_entry = display_entries[state.browser_index]
                if selected_entry == "..":
                    parent = browser_path.parent
                    if parent != root_path.parent and browser_path != root_path:
                        try:
                            parent.relative_to(root_path)
                            new_path = parent
                        except ValueError:
                            new_path = root_path
                        state.browser_path = new_path
                        state.browser_entries = _scan_directories(new_path, active_prof)
                        state.browser_index = 0
                    else:
                        state.browser_path = root_path
                        state.browser_entries = _scan_directories(root_path, active_prof)
                        state.browser_index = 0
                else:
                    new_path = browser_path / selected_entry
                    state.browser_path = new_path
                    state.browser_entries = _scan_directories(new_path, active_prof)
                    state.browser_index = 0
        elif key == "a":
            try:
                relative_path = browser_path.relative_to(root_path)
            except ValueError:
                return state
            rel_str = str(relative_path)
            registered_paths = {proj.path for proj in active_prof.projects}
            if rel_str not in registered_paths:
                project_name = browser_path.name
                new_project = Project(name=project_name, path=rel_str)
                try:
                    config = load_config()
                    add_project(config, active_prof.name, new_project)
                    save_config(config)
                except Exception:
                    pass
                active_prof.projects.append(new_project)
                state.mode = SidebarMode.PROJECT_LIST
                state.browser_path = None
                state.browser_entries = []
                state.browser_index = 0

    state._dirty = True
    return state


def _rekey_new_window(state: SidebarState, profile: Profile) -> None:
    """Re-key the most recently added window in active_windows to include the profile prefix.

    In multi-mode, _launch_new_session / _launch_resume_session add bare window names
    to active_windows. This function finds any bare keys (without profile prefix) and
    adds the prefix for multi-mode consistency.
    """
    prefix = f"{profile.name}/"
    # A key is already prefixed only if it starts with a known profile prefix —
    # a '/' inside a project-derived window name must not be mistaken for one.
    known_prefixes = tuple(f"{p.name}/" for p in state.profiles) or (prefix,)
    to_rekey: list[tuple[str, str]] = []
    for wname, pname in list(state.active_windows.items()):
        if not wname.startswith(known_prefixes):
            to_rekey.append((wname, pname))
    for old_key, pname in to_rekey:
        new_key = f"{prefix}{old_key}"
        del state.active_windows[old_key]
        state.active_windows[new_key] = pname
        # Migrate labels, statuses, and agent types too
        if old_key in state.session_labels:
            state.session_labels[new_key] = state.session_labels.pop(old_key)
        if old_key in state.agent_statuses:
            state.agent_statuses[new_key] = state.agent_statuses.pop(old_key)
        if old_key in state.window_agent_types:
            state.window_agent_types[new_key] = state.window_agent_types.pop(old_key)
        if old_key in state.manual_labels:
            state.manual_labels.discard(old_key)
            state.manual_labels.add(new_key)


def _find_session_for_window(window_name: str, project_path: str) -> SessionInfo | None:
    """Find the Claude session that was running in a dead tmux window.

    Window names follow the format ``project:suffix`` where suffix is either
    a session_id[:8] (for resumed sessions) or a sha1[:6] (for new sessions).
    Tries prefix match first, then falls back to the most recent session.
    """
    # Extract the suffix after the last ':'
    if ":" not in window_name:
        return None
    suffix = window_name.rsplit(":", 1)[1]

    sessions = list_sessions(project_path, limit=20)
    if not sessions:
        return None

    # Try exact prefix match against Claude session IDs
    for info in sessions:
        if info.session_id.startswith(suffix):
            return info

    # Fallback: return the most recent session (likely the one that just died)
    return sessions[0]


def _get_agent_command(profile: Profile, agent_name: str | None = None) -> str:
    """Get an agent's command from config by name, falling back to the first agent or 'claude'.

    When agent_name is provided, find the matching agent by name in config.agents.
    When None, fall back to agents[0] for backward compatibility.
    If no match found, treat agent_name as a raw command.
    """
    try:
        config = load_config()
        if agent_name is not None:
            for agent in config.agents:
                if agent.name == agent_name:
                    return agent.command
            # No matching agent found — treat agent_name as raw command
            return agent_name
        if config.agents:
            return config.agents[0].command
    except Exception:
        pass
    return "claude"


def _launch_new_session(
    state: SidebarState,
    proj: object,
    abs_path: Path,
    tmux_session: object | None,
    profile: Profile,
    agent_command: str | None = None,
) -> None:
    """Launch a new agent session in a tmux window.

    When agent_command is provided, use it directly instead of looking up from config.
    """
    if tmux_session is None:
        return
    agent_cmd = agent_command if agent_command is not None else _get_agent_command(profile)
    expanded = build_agent_command(agent_cmd, str(abs_path))
    # Use a short unique suffix so multiple new sessions don't collide
    import hashlib  # noqa: PLC0415

    suffix = hashlib.sha1(f"{proj.name}{time.monotonic()}".encode()).hexdigest()[:6]  # type: ignore[attr-defined]  # noqa: S324
    window_name = f"{proj.name}:{suffix}"  # type: ignore[attr-defined]
    try:
        win = tmux_session.new_window(  # type: ignore[attr-defined]
            window_name=window_name,
            start_directory=str(abs_path),
            attach=False,
        )
        win.active_pane.send_keys(expanded, enter=True)
        state.active_windows[window_name] = proj.name  # type: ignore[attr-defined]
        state.window_agent_types[window_name] = agent_cmd.strip().split()[0]  # e.g. "codex", "claude"
        _set_active_tmux_window(state, window_name)
        tmux_session.select_window(win.window_id)  # keep selection in this view
    except Exception:
        pass


def _launch_resume_session(
    state: SidebarState,
    proj: object,
    abs_path: Path,
    info: SessionInfo,
    tmux_session: object | None,
    profile: Profile,
    agent_name: str | None = None,
) -> None:
    """Launch a resume session in a tmux window.

    Selects the agent by ``agent_name`` (the window's recorded agent type, or
    'claude' for sessions discovered from Claude JSONL). Claude uses
    ``--resume {session_id}``; Codex uses ``codex resume --last`` (no JSONL
    session id exists for Codex sessions).
    """
    if tmux_session is None:
        return
    agent_cmd = _get_agent_command(profile, agent_name)
    if agent_name == "codex" or agent_cmd.strip().split()[0] == "codex":
        resume_cmd = "codex resume --last"
    else:
        # Build resume command: append --resume {session_id} to the base command
        resume_template = f"{agent_cmd} --resume {{session_id}}"
        resume_cmd = build_agent_command(resume_template, str(abs_path), session_id=info.session_id)
    window_name = f"{proj.name}:{info.session_id[:8]}"  # type: ignore[attr-defined]
    try:
        win = tmux_session.new_window(  # type: ignore[attr-defined]
            window_name=window_name,
            start_directory=str(abs_path),
            attach=False,
        )
        win.active_pane.send_keys(resume_cmd, enter=True)
        state.active_windows[window_name] = proj.name  # type: ignore[attr-defined]
        # Record canonical name when known; fall back to first token of resolved command.
        state.window_agent_types[window_name] = agent_name if agent_name is not None else agent_cmd.strip().split()[0]
        _set_active_tmux_window(state, window_name)
        tmux_session.select_window(win.window_id)  # keep selection in this view
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Active windows state rebuild (for reattach D-14)
# ---------------------------------------------------------------------------


def _prune_dead_windows(
    state: SidebarState,
    tmux_session: object | None,
    *, live_names: set[str] | None = None,
) -> None:
    """Remove windows from active_windows that no longer exist in tmux.

    Uses DEAD_SESSION_TIMEOUT grace period before final removal.
    During the grace period, windows are tracked in state.dead_since
    so the UI can show a countdown and allow relaunch via Enter.
    """
    if tmux_session is None:
        return
    if live_names is None:
        try:
            live_names = {win.window_name for win in tmux_session.windows}  # type: ignore[attr-defined]
        except Exception:
            return

    now = time.monotonic()
    changed = False

    # Mark newly dead windows (tmux window vanished)
    for wname in list(state.active_windows):
        if wname not in live_names:
            if wname not in state.dead_since:
                state.dead_since[wname] = now
            # The poller only reports windows that still exist, so the last
            # status of a vanished window (e.g. IDLE) would otherwise live on
            # and make _prune_dead_agents treat it as "recovered" every cycle,
            # clearing dead_since and keeping the ghost session forever.
            state.agent_statuses[wname] = AgentStatus.OFFLINE
        else:
            # Window is alive in tmux. Only clear the dead_since anchor if it was
            # set because the tmux window vanished — NOT if it was set by
            # _prune_dead_agents because the agent itself died (OFFLINE/ERRORED).
            # Clearing an agent-death anchor here would reset the grace countdown
            # every poll cycle (bug #28: "28s stuck, never removed").
            if wname in state.dead_since:
                agent_status = state.agent_statuses.get(wname)
                if agent_status not in (AgentStatus.OFFLINE, AgentStatus.ERRORED):
                    del state.dead_since[wname]

    # Remove windows whose grace period has expired. Only windows that really
    # vanished from tmux: a live window with a dead agent belongs to
    # _prune_dead_agents, which also kills it. Dropping it from state here
    # without killing it lets the next poll rediscover the window and restart
    # the countdown forever (dead sessions disappearing and reappearing).
    expired = [
        wname for wname, ts in state.dead_since.items()
        if wname in state.active_windows and wname not in live_names
        and now - ts >= DEAD_SESSION_TIMEOUT
    ]
    for wname in expired:
        del state.active_windows[wname]
        del state.dead_since[wname]
        state.window_agent_types.pop(wname, None)
        # Drop the stale status too, otherwise _prune_dead_agents re-marks the
        # vanished window as dead and keeps it in dead_since for another cycle.
        state.agent_statuses.pop(wname, None)
        # Preserve manual labels — they represent permanent user intent and must
        # survive window disappearance so they reload correctly on next restart.
        if wname not in state.manual_labels:
            state.session_labels.pop(wname, None)
        changed = True

    if changed:
        save_session_labels(state.session_labels, state.manual_labels, state.profile_name)


def _prune_dead_agents(
    state: SidebarState,
    tmux_session: object | None,
) -> None:
    """Auto-remove OFFLINE/ERRORED sessions after DEAD_SESSION_TIMEOUT grace period.

    Unlike _prune_dead_windows (which handles tmux windows that vanished),
    this handles tmux windows that still exist but whose agent process has died.
    Tracks onset time in state.dead_since; removes after timeout; clears on recovery.
    """
    if tmux_session is None:
        return
    now = time.monotonic()
    to_remove: list[str] = []
    for window_name, status in list(state.agent_statuses.items()):
        if status in (AgentStatus.OFFLINE, AgentStatus.ERRORED):
            if window_name not in state.dead_since:
                state.dead_since[window_name] = now
            elif now - state.dead_since[window_name] >= DEAD_SESSION_TIMEOUT:
                to_remove.append(window_name)
        else:
            # Session recovered (WORKING/IDLE) — stop tracking
            state.dead_since.pop(window_name, None)

    for window_name in to_remove:
        # Kill the tmux window
        try:
            matches = tmux_session.windows.filter(window_name=window_name)  # type: ignore[attr-defined]
            if matches:
                matches[0].kill()
        except Exception:
            pass
        # Clean up all state dicts
        state.active_windows.pop(window_name, None)
        state.agent_statuses.pop(window_name, None)
        state.window_agent_types.pop(window_name, None)
        # Preserve manual labels — they represent permanent user intent and must
        # survive agent death so they reload correctly on next restart.
        if window_name not in state.manual_labels:
            state.session_labels.pop(window_name, None)
        state.dead_since.pop(window_name, None)


def _prune_dead_agents_multi(
    state: SidebarState,
    profile_name: str,
    tmux_session: object | None,
) -> None:
    """Auto-remove dead agents in multi-mode, operating on prefixed keys.

    Same logic as _prune_dead_agents but only considers keys starting with
    {profile_name}/ and strips the prefix when killing tmux windows.
    """
    if tmux_session is None:
        return
    prefix = f"{profile_name}/"
    now = time.monotonic()
    to_remove: list[str] = []
    for wkey, status in list(state.agent_statuses.items()):
        if not wkey.startswith(prefix):
            continue
        if status in (AgentStatus.OFFLINE, AgentStatus.ERRORED):
            if wkey not in state.dead_since:
                state.dead_since[wkey] = now
            elif now - state.dead_since[wkey] >= DEAD_SESSION_TIMEOUT:
                to_remove.append(wkey)
        else:
            state.dead_since.pop(wkey, None)

    for wkey in to_remove:
        bare_name = wkey[len(prefix):]
        try:
            matches = tmux_session.windows.filter(window_name=bare_name)  # type: ignore[attr-defined]
            if matches:
                matches[0].kill()
        except Exception:
            pass
        state.active_windows.pop(wkey, None)
        state.agent_statuses.pop(wkey, None)
        state.window_agent_types.pop(wkey, None)
        # Preserve manual labels — they represent permanent user intent and must
        # survive agent death so they reload correctly on next restart.
        if wkey not in state.manual_labels:
            state.session_labels.pop(wkey, None)
        state.dead_since.pop(wkey, None)


def _detect_agent_type_from_pane(win: object) -> str | None:
    """Detect which agent is running in a tmux window pane by inspecting child processes."""
    try:
        pane = win.active_pane  # type: ignore[attr-defined]
        if pane is None:
            return None
        pid_str = pane.pane_pid
        if not pid_str:
            return None
        shell_pid = int(pid_str)
        proc = __import__("psutil").Process(shell_pid)
        for child in proc.children(recursive=True):
            try:
                cmd = " ".join(child.cmdline()).lower()
                if "codex" in cmd:
                    return "codex"
                if "claude" in cmd:
                    return "claude"
            except Exception:
                pass
    except Exception:
        pass
    return None


def _rebuild_active_windows(
    state: SidebarState,
    profile: Profile,
    tmux_session: object,
) -> None:
    """Populate state.active_windows from existing tmux windows (D-14 reattach).

    Windows named __hq_welcome__ are excluded (Pitfall 5 sentinel).
    Windows named __hq_new__{project_name} or {project_name}:{*} are
    mapped to their project.
    """
    project_names = {proj.name for proj in profile.projects}
    try:
        for win in tmux_session.windows:  # type: ignore[attr-defined]
            wname: str = win.window_name or ""
            # Skip the welcome sentinel (Pitfall 5)
            if wname == "__hq_welcome__":
                continue
            if not wname:
                continue
            # Match __hq_new__{project_name}
            if wname.startswith("__hq_new__"):
                pname = wname[len("__hq_new__"):]
                if pname in project_names:
                    state.active_windows[wname] = pname
                    agent_type = (None if wname in state.window_agent_types
                                  else _detect_agent_type_from_pane(win))
                    if agent_type:
                        state.window_agent_types[wname] = agent_type
                continue
            # Match {project_name}:{anything}
            if ":" in wname:
                pname = wname.split(":", 1)[0]
                if pname in project_names:
                    state.active_windows[wname] = pname
                    agent_type = (None if wname in state.window_agent_types
                                  else _detect_agent_type_from_pane(win))
                    if agent_type:
                        state.window_agent_types[wname] = agent_type
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Main run loop
# ---------------------------------------------------------------------------


def _follow_tmux_current_window(
    state: SidebarState, tmux_current: str | None, live_names: set[str],
) -> None:
    """Re-sync the highlighted session when tmux moved this view on its own.

    Only acts when the window we believe is shown no longer exists in tmux
    (killed from another project view, exited, ...). A selection the user made
    in this view is never overridden by an in-flight snapshot.
    """
    if state.active_tmux_window is not None and state.active_tmux_window in live_names:
        return
    if tmux_current is None or tmux_current == state.active_tmux_window:
        return
    if tmux_current not in state.active_windows:
        return
    _set_active_tmux_window(state, tmux_current)


class _SidebarMonitor:
    """Collect tmux/process snapshots off the input thread; merge on that thread."""

    def __init__(self, profile, session, poller, profiles=None, sessions=None):
        self.profile = profile
        self.session = session
        self.poller = poller
        self.profiles = profiles
        self.sessions = sessions or {}
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hq-monitor")
        self.future = None
        self.submitted_windows: set[str] = set()
        self.next_poll = 0.0

    def _collect(self, agent_types, profile, profiles):
        # Work on private state. Never mutate the UI's dictionaries from the worker.
        snapshot = SidebarState(window_agent_types=agent_types)
        live_names = {}
        if profiles is None:
            if self.session is not None:
                _rebuild_active_windows(snapshot, profile, self.session)
                live_names[profile.name] = set(snapshot.active_windows)
                snapshot.agent_statuses = self.poller.poll(snapshot.active_windows, self.session)
                try:
                    # What the right pane really shows. Grouped project views share
                    # windows, so tmux may move this view's current window itself
                    # (e.g. another view killed the window we were on).
                    snapshot.active_tmux_window = self.session.active_window.window_name
                except Exception:
                    snapshot.active_tmux_window = None
            snapshot.other_profile_summaries = get_other_profile_summaries(profile.name)
        else:
            for prof in profiles:
                session = self.sessions.get(prof.name)
                if session is None:
                    continue
                _rebuild_active_windows_multi(snapshot, prof, session)
                prefix = prof.name + "/"
                windows = {k[len(prefix):]: v for k, v in snapshot.active_windows.items()
                           if k.startswith(prefix)}
                live_names[prof.name] = set(windows)
                snapshot.agent_statuses.update(
                    (prefix + k, value) for k, value in self.poller.poll(windows, session).items()
                )
        return snapshot, live_names

    def tick(self, state):
        updated = False
        if self.future is not None and self.future.done():
            future, self.future = self.future, None
            try:
                snapshot, live_names = future.result()
            except Exception:
                # Keep the last known state if tmux is temporarily unavailable.
                self.next_poll = time.monotonic() + 2.0
            else:
                # Don't resurrect sessions deleted while this snapshot was in flight.
                removed = self.submitted_windows - set(state.active_windows)
                for name, project in snapshot.active_windows.items():
                    if name in removed:
                        continue
                    state.active_windows.setdefault(name, project)
                    if name in snapshot.window_agent_types:
                        state.window_agent_types.setdefault(name, snapshot.window_agent_types[name])
                    if name in snapshot.agent_statuses:
                        state.agent_statuses[name] = snapshot.agent_statuses[name]
                # Sessions started during polling must not be marked missing by an older snapshot.
                created = set(state.active_windows) - self.submitted_windows
                if self.profiles is None:
                    names = live_names.get(self.profile.name)
                    if names is not None:
                        _prune_dead_windows(state, self.session, live_names=names | created)
                        _prune_dead_agents(state, self.session)
                        _follow_tmux_current_window(state, snapshot.active_tmux_window, names | created)
                    state.other_profile_summaries = snapshot.other_profile_summaries
                else:
                    for prof in self.profiles:
                        names = live_names.get(prof.name)
                        if names is not None:
                            prefix = prof.name + "/"
                            added = {k[len(prefix):] for k in created if k.startswith(prefix)}
                            _prune_dead_windows_multi(
                                state, prof, self.sessions[prof.name], live_names=names | added,
                            )
                            _prune_dead_agents_multi(state, prof.name, self.sessions[prof.name])
                updated = True
        if self.future is None and time.monotonic() >= self.next_poll:
            self.submitted_windows = set(state.active_windows)
            self.next_poll = time.monotonic() + 2.0
            self.future = self.executor.submit(
                self._collect, dict(state.window_agent_types), self.profile.model_copy(deep=True),
                [p.model_copy(deep=True) for p in self.profiles] if self.profiles is not None else None,
            )
        return updated

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)


def run_sidebar(
    profile: Profile, *, all_profiles: list[Profile] | None = None,
    runtime_key: str | None = None, project_scoped: bool | None = None,
) -> None:
    """Run the sidebar TUI keyboard navigation loop for the given profile.

    When ``all_profiles`` is provided, runs in multi-profile mode: all profiles are
    displayed in a single tree and the sidebar manages tmux sessions for each profile.

    Blocks until the user presses 'q' to quit. Uses alternate screen buffer
    via Live(screen=True) so the terminal is cleanly restored on exit.
    Agents survive sidebar exit (D-13): 'q' detaches from tmux but does NOT
    kill the tmux session or any running agent processes.
    """
    if project_scoped is None:
        project_scoped = runtime_key is not None
    state = SidebarState(project_scoped=project_scoped)
    runtime_key = runtime_key or profile.name

    if all_profiles is not None:
        state.multi_mode = True
        state.profiles = all_profiles
    else:
        # Single-mode: scope label files to this profile so concurrent sidebar
        # processes (one per profile) never overwrite each other's data.
        state.profile_name = runtime_key

    # PID lifecycle (D-09): the long-lived sidebar process owns the PID file.
    # Write our own PID now so is_instance_running detects us correctly.
    # The finally block clears it on exit so stale files are not left behind.
    pid_key = "__ALL__" if all_profiles is not None else runtime_key
    write_pid(pid_key)

    # Connect to libtmux lazily (Pitfall 1: retry if tmux session not yet ready)
    tmux_session = None
    try:
        import libtmux  # noqa: PLC0415

        server = libtmux.Server()

        if state.multi_mode:
            # Multi-mode: connect to all profile tmux sessions
            for prof in all_profiles:  # type: ignore[union-attr]
                session_name = f"hq-{prof.name}"
                for _ in range(5):
                    try:
                        sessions = list(server.sessions.filter(session_name=session_name))
                        if sessions:
                            state.tmux_sessions[prof.name] = sessions[0]
                            break
                    except Exception:
                        pass
                    time.sleep(0.2)
        else:
            # Single-mode: connect to one tmux session
            session_name = f"hq-{runtime_key}"
            for _ in range(5):
                try:
                    sessions = list(server.sessions.filter(session_name=session_name))
                    if sessions:
                        tmux_session = sessions[0]
                        break
                except Exception:
                    pass
                time.sleep(0.2)
    except Exception:
        pass

    # Rebuild active windows from existing tmux windows (D-14 reattach)
    if state.multi_mode:
        for prof in all_profiles:  # type: ignore[union-attr]
            ts = state.tmux_sessions.get(prof.name)
            if ts is not None:
                _rebuild_active_windows_multi(state, prof, ts)
    else:
        if tmux_session is not None:
            _rebuild_active_windows(state, profile, tmux_session)

    if tmux_session is not None and not state.multi_mode:
        try:
            wname = tmux_session.active_window.window_name
            if wname in state.active_windows:
                _set_active_tmux_window(state, wname)
        except Exception:
            pass

    # Load persisted session labels (manual flags preserved across restarts)
    # Manual labels are always loaded — they are user-set and must survive even if
    # active_windows rebuild is incomplete. Auto-resolved labels are only loaded for
    # windows currently in active_windows (they get recomputed each poll cycle).
    saved_labels, saved_manual = load_session_labels(state.profile_name)
    for wname in saved_manual:
        if wname in saved_labels:
            state.session_labels[wname] = saved_labels[wname]
            state.manual_labels.add(wname)
    for wname in state.active_windows:
        if wname in saved_labels and wname not in state.session_labels:
            state.session_labels[wname] = saved_labels[wname]

    if not state.multi_mode:
        state.switch_key = load_config().session_switch_key

    # Ensure status hooks are registered in Claude Code settings
    ensure_status_hooks()

    # Initialize status poller (D-01)
    poller = StatusPoller()
    poller.cleanup_stale()  # D-03: clean stale event files on startup
    KEY_TIMEOUT = 0.25  # 250ms select timeout — reduces idle wakeups

    # Global fast-jump / quick-switch: per-profile FIFO + shared tmux bindings.
    # Each profile gets its own FIFO keyed by profile name so multiple sidebars
    # can coexist.  The tmux binding dynamically resolves the FIFO from the
    # current session name at trigger time (no overwrite on second sidebar).
    _fifo_profile = runtime_key
    fifo_fd = _create_fastjump_fifo(_fifo_profile)
    _tmux_session_name: str | None = None
    if tmux_session is not None:
        _tmux_session_name = f"hq-{runtime_key}"
        _register_tmux_bindings(_tmux_session_name, state.switch_key)
    elif state.multi_mode and state.tmux_sessions:
        for pname in state.tmux_sessions:
            _tmux_session_name = f"hq-{pname}"
            _register_tmux_bindings(_tmux_session_name, None)
            break

    # Put terminal in cbreak mode so keypresses are captured immediately
    # without echoing to screen, while keeping output processing intact
    # for Rich rendering. Raw mode breaks Rich output (\n → \r\n lost).
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    monitor = _SidebarMonitor(profile, tmux_session, poller, all_profiles, state.tmux_sessions)

    def _terminate(signum: int, _frame: object) -> None:
        # A closed window or dropped ssh connection must still run the cleanup
        # below, otherwise the PID file and FIFO outlive the sidebar.
        raise SystemExit(128 + signum)

    import signal  # noqa: PLC0415
    for _sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(_sig, _terminate)
    try:
        tty.setcbreak(fd)
        with Live(
            render_sidebar(profile, state),
            screen=True,
            auto_refresh=False,
        ) as live:
            state._last_marquee = time.monotonic()
            while True:
                # Non-blocking key read with select timeout (RESEARCH Pattern 3)
                # Include the FIFO fd so global Ctrl+F from tmux wakes us instantly.
                watch_fds: list[int] = [fd]
                if fifo_fd is not None:
                    watch_fds.append(fifo_fd)
                ready = select.select(watch_fds, [], [], KEY_TIMEOUT)

                # Check for global triggers from tmux (Ctrl+F / Ctrl+])
                if fifo_fd is not None and fifo_fd in ready[0]:
                    signal = _drain_fifo(fifo_fd)
                    if signal == "]":
                        # Quick-switch: swap to previous session, stay on right panel
                        prev = state.previous_tmux_window
                        if prev and prev in state.active_windows and prev != state.active_tmux_window:
                            _set_active_tmux_window(state, prev)
                            if tmux_session is not None:
                                try:
                                    wins = tmux_session.windows.filter(window_name=prev)
                                    for win in wins:
                                        tmux_session.select_window(win.window_id)
                                        break
                                except Exception:
                                    pass
                            # Update sidebar cursor to reflect the switch
                            pname = state.active_windows.get(prev)
                            if pname:
                                for pi, proj in enumerate(profile.projects):
                                    if proj.name == pname:
                                        state.project_index = pi
                                        state.nav_level = 1
                                        sessions = _get_project_sessions(profile, state.active_windows, pi)
                                        for si, s in enumerate(sessions):
                                            if s == prev:
                                                state.session_index = si
                                                break
                                        break
                            state._dirty = True
                    elif signal == "p" and not state.multi_mode:
                        if state.mode == SidebarMode.PROJECT_LIST:
                            _focus_left_pane()
                            handle_key(chr(ord(state.switch_key[-1]) - ord("a") + 1), state, profile, tmux_session)
                    elif signal == "f":
                        # Fast-jump: activate hint mode as if 'f' was pressed locally
                        _focus_left_pane()
                        handle_key("f", state, profile, tmux_session)

                if fd in ready[0]:
                    ch = os.read(fd, 1)
                    if not ch:
                        continue
                    # Handle escape sequences (arrow keys, etc.)
                    if ch == b"\x1b":
                        # Check if more bytes follow (escape sequence)
                        more = select.select([fd], [], [], 0.05)
                        if more[0]:
                            ch += os.read(fd, 10)
                    # Read a whole UTF-8 character (Czech names included).
                    if ch[0] >= 0xC2:
                        size = 2 if ch[0] < 0xE0 else 3 if ch[0] < 0xF0 else 4
                        while len(ch) < size and select.select([fd], [], [], 0.05)[0]:
                            chunk = os.read(fd, 1)
                            if not chunk:
                                break
                            ch += chunk
                    key = ch.decode("utf-8", errors="replace")
                    # Map common escape sequences to readchar constants
                    if key == "\x1b[A":
                        key = readchar.key.UP
                    elif key == "\x1b[B":
                        key = readchar.key.DOWN
                    elif key == "\x1b[C":
                        key = readchar.key.RIGHT
                    elif key == "\x1b[D":
                        key = readchar.key.LEFT
                    elif key == "\x1b":
                        key = readchar.key.ESC
                    elif key == "\r":
                        key = "\r"

                    if key == "q" and state.mode not in (SidebarMode.RENAME_INPUT, SidebarMode.CONFIRM_DELETE, SidebarMode.SESSION_SWITCHER):
                        # D-13: exit the Live context; tmux session and agents keep running
                        break
                    handle_key(key, state, profile, tmux_session)

                # Monitoring never blocks keyboard input or rendering.
                if monitor.tick(state):
                    collect_ai_names(state)
                    state._dirty = True

                # Advance marquee tick only once per second instead of every loop
                # iteration. This makes scrolling readable and reduces CPU.
                now_ms = time.monotonic()
                if now_ms - state._last_marquee >= 1.0:
                    state.marquee_tick += 1
                    state._last_marquee = now_ms
                    state._dirty = True

                # Only re-render when something changed
                if state._dirty:
                    live.update(render_sidebar(profile, state), refresh=True)
                    state._dirty = False
    finally:
        monitor.close()
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        except termios.error:
            pass  # terminal already gone (hangup)
        # Clear PID file first so is_instance_running returns False immediately
        # after the sidebar exits, even if subsequent cleanup raises.
        clear_pid(pid_key)
        # Clean up this profile's FIFO, then unbind tmux keys only if no
        # other sidebar is still running (checked inside _unregister).
        _cleanup_fastjump_fifo(fifo_fd, _fifo_profile)
        _unregister_tmux_bindings(None if state.multi_mode else state.switch_key)
        # Persist labels on quit so manual names survive restarts
        save_session_labels(state.session_labels, state.manual_labels, state.profile_name)


def _rebuild_active_windows_multi(
    state: SidebarState,
    profile: Profile,
    tmux_session: object,
) -> None:
    """Populate state.active_windows from existing tmux windows in multi-mode.

    Same as _rebuild_active_windows but prefixes window keys with {PROFILE_NAME}/.
    """
    prefix = f"{profile.name}/"
    project_names = {proj.name for proj in profile.projects}
    try:
        for win in tmux_session.windows:  # type: ignore[attr-defined]
            wname: str = win.window_name or ""
            if wname == "__hq_welcome__" or not wname:
                continue
            full_key = f"{prefix}{wname}"
            if wname.startswith("__hq_new__"):
                pname = wname[len("__hq_new__"):]
                if pname in project_names:
                    state.active_windows[full_key] = pname
                    agent_type = (None if full_key in state.window_agent_types
                                  else _detect_agent_type_from_pane(win))
                    if agent_type:
                        state.window_agent_types[full_key] = agent_type
                continue
            if ":" in wname:
                pname = wname.split(":", 1)[0]
                if pname in project_names:
                    state.active_windows[full_key] = pname
                    agent_type = (None if full_key in state.window_agent_types
                                  else _detect_agent_type_from_pane(win))
                    if agent_type:
                        state.window_agent_types[full_key] = agent_type
    except Exception:
        pass


def _poll_multi_mode(
    state: SidebarState,
    all_profiles: list[Profile],
    poller: StatusPoller,
) -> None:
    """Poll status and resolve labels for all profiles in multi-mode."""
    merged_statuses: dict[str, AgentStatus] = {}
    for prof in all_profiles:
        ts = state.tmux_sessions.get(prof.name)
        if ts is not None:
            # Discover windows created from a separate project view too.
            _rebuild_active_windows_multi(state, prof, ts)
            _prune_dead_windows_multi(state, prof, ts)
        # Collect windows for this profile
        prefix = f"{prof.name}/"
        profile_windows: dict[str, str] = {}
        for wkey, pname in state.active_windows.items():
            if wkey.startswith(prefix):
                # Strip prefix for poll (tmux window names are unprefixed)
                bare_key = wkey[len(prefix):]
                profile_windows[bare_key] = pname
        # Poll with bare keys, then re-prefix results
        if profile_windows:
            raw_statuses = poller.poll(profile_windows, ts)
            for bare_key, status in raw_statuses.items():
                merged_statuses[f"{prefix}{bare_key}"] = status
    state.agent_statuses = merged_statuses
    # Prune dead agents across all profiles after statuses are merged
    for prof in all_profiles:
        ts = state.tmux_sessions.get(prof.name)
        _prune_dead_agents_multi(state, prof.name, ts)


def _prune_dead_windows_multi(
    state: SidebarState,
    profile: Profile,
    tmux_session: object,
    *, live_names: set[str] | None = None,
) -> None:
    """Remove dead windows for a specific profile in multi-mode.

    Uses DEAD_SESSION_TIMEOUT grace period, same as _prune_dead_windows.
    """
    if tmux_session is None:
        return
    prefix = f"{profile.name}/"
    if live_names is None:
        try:
            live_names = {win.window_name for win in tmux_session.windows}  # type: ignore[attr-defined]
        except Exception:
            return

    now = time.monotonic()

    # Mark newly dead windows and clear revived ones
    for wkey in list(state.active_windows):
        if not wkey.startswith(prefix):
            continue
        bare_name = wkey[len(prefix):]
        if bare_name not in live_names:
            if wkey not in state.dead_since:
                state.dead_since[wkey] = now
            # See _prune_dead_windows: a vanished window has no live status.
            state.agent_statuses[wkey] = AgentStatus.OFFLINE
        else:
            # Window is alive in tmux. Only clear the dead_since anchor if it was
            # set because the tmux window vanished — NOT if it was set by
            # _prune_dead_agents_multi because the agent itself died (OFFLINE/ERRORED).
            # Clearing an agent-death anchor here would reset the grace countdown
            # every poll cycle (bug #28: "28s stuck, never removed").
            if wkey in state.dead_since:
                agent_status = state.agent_statuses.get(wkey)
                if agent_status not in (AgentStatus.OFFLINE, AgentStatus.ERRORED):
                    del state.dead_since[wkey]

    # Remove windows whose grace period has expired
    expired = [
        wkey for wkey, ts in state.dead_since.items()
        if wkey.startswith(prefix) and wkey in state.active_windows
        # Live windows with a dead agent are killed by _prune_dead_agents_multi.
        and wkey[len(prefix):] not in live_names
        and now - ts >= DEAD_SESSION_TIMEOUT
    ]
    for wkey in expired:
        del state.active_windows[wkey]
        del state.dead_since[wkey]
        state.window_agent_types.pop(wkey, None)
        state.agent_statuses.pop(wkey, None)
        # Preserve manual labels — they represent permanent user intent and must
        # survive window disappearance so they reload correctly on next restart.
        if wkey not in state.manual_labels:
            state.session_labels.pop(wkey, None)


