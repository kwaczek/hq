"""Rich TUI sidebar with keyboard navigation loop and state machine."""

from __future__ import annotations

import os
import select
import sys
import termios
import time
import tty
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path

import readchar
from rich.console import RenderableType
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree

from hq.agents import build_agent_command
from hq.config import add_project, find_profile, load_config, save_config
from hq.models import Profile, Project
from hq.naming import collect_ai_names, is_pending, request_ai_name
from hq.sessions import SessionInfo, get_session_topic, list_sessions, project_claude_dir
from hq.status import AgentStatus, BADGE, StatusPoller, get_other_profile_summaries

# Rich has no named "orange" — map to RGB per UI-SPEC
RICH_COLOR_MAP: dict[str, str] = {
    "orange": "rgb(255,165,0)",
}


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


# ---------------------------------------------------------------------------
# Marquee / truncation helpers
# ---------------------------------------------------------------------------

MARQUEE_MAX_LEN = 50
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


def _build_status_summary(agent_statuses: dict[str, AgentStatus]) -> str:
    """Build compact status count string: '  (3: 2● 1○)' per D-07.

    Only rendered when at least one session is WORKING or IDLE.
    OFFLINE sessions are excluded from the total count.
    """
    if not agent_statuses:
        return ""
    working = sum(1 for s in agent_statuses.values() if s == AgentStatus.WORKING)
    idle = sum(1 for s in agent_statuses.values() if s == AgentStatus.IDLE)
    errored = sum(1 for s in agent_statuses.values() if s == AgentStatus.ERRORED)
    # Only show when at least one session is WORKING or IDLE (per UI-SPEC)
    active = working + idle
    if active == 0:
        return ""
    total = working + idle + errored  # exclude OFFLINE from total count
    parts = []
    if working:
        parts.append(f"{working}[green]●[/green]")
    if idle:
        parts.append(f"{idle}[yellow]○[/yellow]")
    if errored:
        parts.append(f"{errored}[red]✘[/red]")
    return f"  ({total}: {' '.join(parts)})"


def render_sidebar(profile: Profile, state: SidebarState | int) -> RenderableType:
    """Render the sidebar tree for the given profile and state.

    Returns a renderable that can be passed to Live.update().

    ``state`` can be a SidebarState (new API) or an int (legacy compat — treated as
    SidebarState(project_index=state) in PROJECT_LIST mode).
    """
    if isinstance(state, int):
        _state = SidebarState(project_index=state)
    else:
        _state = state

    rc = rich_color(profile.color)

    # Profile header: bold {color} dot + name + compact status count (D-07)
    status_summary = _build_status_summary(_state.agent_statuses)
    tree = Tree(f"[bold {rc}]● {profile.name}[/bold {rc}]{status_summary}")

    if _state.mode == SidebarMode.ADD_PROJECT:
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
    other_profiles = get_other_profile_summaries(profile.name)
    if other_profiles:
        footer_lines.append(Text("─" * 17, style="dim"))
        for op in other_profiles:
            counts = op["counts"]
            total_active = sum(
                v for k, v in counts.items()
                if k in (AgentStatus.WORKING, AgentStatus.IDLE, AgentStatus.ERRORED)
            )
            if total_active == 0:
                continue
            # Determine dominant badge (WORKING > IDLE > ERRORED > OFFLINE)
            if counts.get(AgentStatus.WORKING, 0) > 0:
                dom_badge = BADGE[AgentStatus.WORKING]
            elif counts.get(AgentStatus.IDLE, 0) > 0:
                dom_badge = BADGE[AgentStatus.IDLE]
            elif counts.get(AgentStatus.ERRORED, 0) > 0:
                dom_badge = BADGE[AgentStatus.ERRORED]
            else:
                dom_badge = BADGE[AgentStatus.OFFLINE]
            # Build count parts
            count_parts = []
            w = counts.get(AgentStatus.WORKING, 0)
            i = counts.get(AgentStatus.IDLE, 0)
            e = counts.get(AgentStatus.ERRORED, 0)
            if w:
                count_parts.append(f"{w}●")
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

    # Help footer — h/l for hierarchy, j/k for list traversal
    footer = Text(
        "j/k nav  h/l level  Enter select  r rename  n name  Esc back  q quit",
        style="dim",
    )

    # Sidebar panel wrapping the tree
    sidebar_panel = Panel(tree, border_style="dim")

    # Build cross-profile footer panel if there are other profiles to show
    if footer_lines:
        from rich.console import Group  # noqa: PLC0415

        cross_profile_group = Group(*footer_lines)
        cross_profile_panel = Panel(cross_profile_group, border_style="dim", padding=(0, 1))
        layout = Layout()
        layout.split_column(
            Layout(sidebar_panel, name="tree", ratio=1),
            Layout(cross_profile_panel, name="cross_profile", size=len(footer_lines) + 2),
            Layout(footer, name="footer", size=1),
        )
    else:
        # Layout: tree panel at top (ratio=1), footer at bottom (size=1)
        layout = Layout()
        layout.split_column(
            Layout(sidebar_panel, name="tree", ratio=1),
            Layout(footer, name="footer", size=1),
        )

    return layout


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
            label = f"[bold]> \\[renaming: {state.rename_buffer}|][/bold]"
        else:
            display_name = marquee_text(proj.name, state.marquee_tick)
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
            badge = BADGE[agent_status]
            display_label = state.session_labels.get(wname)

            is_rename_target = (
                state.rename_target is not None
                and state.rename_target == f"session:{wname}"
            )
            if is_rename_target:
                session_label = f"[bold]{badge} \\[renaming: {state.rename_buffer}|][/bold]"
            else:
                if display_label is not None:
                    node_text = f"{proj.name}: {display_label}"
                else:
                    node_text = wname
                node_text = marquee_text(node_text, state.marquee_tick)
                is_selected = (
                    state.nav_level == 1
                    and state.project_index == proj_idx
                    and state.session_index == sess_i
                )
                if is_selected:
                    session_label = f"[bold]{badge} {node_text}[/bold]"
                else:
                    session_label = f"{badge} {node_text}"

            project_node = project_nodes.get(proj_idx)
            if project_node is not None:
                project_node.add(session_label)  # type: ignore[attr-defined]

    # [+] Add project row (non-interactive in rename mode)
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

    # Render project nodes
    project_nodes: dict[int, object] = {}
    for proj_idx, proj in enumerate(profile.projects):
        is_selected = (
            state.nav_level == 0 and state.project_index == proj_idx
        ) or (
            state.nav_level == 1 and state.project_index == proj_idx
        )
        display_name = marquee_text(proj.name, state.marquee_tick)
        if is_selected:
            label = f"[bold]> {display_name}[/bold]"
        else:
            label = f"[bold]  {display_name}[/bold]"
        node = tree.add(label)
        project_nodes[proj_idx] = node

    # Render session nodes as children under their project nodes
    for proj_idx, proj in enumerate(profile.projects):
        sessions = _get_project_sessions(profile, state.active_windows, proj_idx)
        for sess_i, wname in enumerate(sessions):
            agent_status = state.agent_statuses.get(wname, AgentStatus.OFFLINE)
            badge = BADGE[agent_status]
            display_label = state.session_labels.get(wname)
            if display_label is not None:
                node_text = f"{proj.name}: {display_label}"
            else:
                node_text = wname
            node_text = marquee_text(node_text, state.marquee_tick)
            is_session_selected = (
                state.nav_level == 1
                and state.project_index == proj_idx
                and state.session_index == sess_i
            )
            if is_session_selected:
                session_label = f"[bold]{badge} {node_text}[/bold]"
            else:
                session_label = f"{badge} {node_text}"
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
    if is_on_add_project:
        tree.add("[bold]> [+] Add project[/bold]")
    else:
        tree.add("[dim]  [+] Add project[/dim]")


def _render_project_menu(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render PROJECT_MENU mode: project list with inline menu under selected project."""
    menu_items = ["New session", "Resume session"]
    for i, proj in enumerate(profile.projects):
        display_name = marquee_text(proj.name, state.marquee_tick)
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
        display_name = marquee_text(proj.name, state.marquee_tick)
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
            tree.add(f"[bold]  {proj.name}[/bold]")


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
            if is_selected:
                label = f"[bold]> {entry}[/bold]{suffix}"
            else:
                label = f"[dim]  {entry}[/dim]{suffix}"
        tree.add(label)

    # Hint line
    tree.add("[dim]Enter=open  a=add here  Esc=cancel[/dim]")


def _format_resume_entry(info: SessionInfo, selected: bool) -> str:
    """Format a session entry for the resume list inline display."""
    duration_mins = int((info.last_ts - info.first_ts).total_seconds() / 60)
    ts_display = info.last_ts.strftime("%m-%d %H:%M")
    prompt_preview = info.last_prompt[:30].replace("\n", " ") if info.last_prompt else "\u2014"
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
                if p is not None and proj_idx < len(p.projects):
                    p.projects[proj_idx].name = new_name
                    save_config(config)
            except Exception:
                pass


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
    """
    flat = _build_flat_items(profile, state.active_windows)
    num_projects = len(profile.projects)

    if state.mode == SidebarMode.PROJECT_LIST:
        if key in ("j", readchar.key.DOWN):
            if state.nav_level == 0:
                # Navigate within project level (projects + add_project button)
                max_idx = num_projects  # add_project is at index num_projects
                state.project_index = min(state.project_index + 1, max_idx)
            elif state.nav_level == 1:
                # Navigate within sessions + add_session button
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                max_sess = len(sessions)  # add_session is at index len(sessions)
                state.session_index = min(state.session_index + 1, max_sess)

        elif key in ("k", readchar.key.UP):
            if state.nav_level == 0:
                state.project_index = max(state.project_index - 1, 0)
            elif state.nav_level == 1:
                state.session_index = max(state.session_index - 1, 0)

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
                    state.mode = SidebarMode.PROJECT_MENU
                    state.menu_index = 0
                elif state.project_index == num_projects:
                    # Enter on add_project -> ADD_PROJECT folder browser
                    root_path = Path(profile.root).expanduser().resolve()
                    state.mode = SidebarMode.ADD_PROJECT
                    state.browser_path = root_path
                    state.browser_entries = _scan_directories(root_path, profile)
                    state.browser_index = 0
            elif state.nav_level == 1:
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                if state.session_index == len(sessions):
                    # Enter on add_session -> launch new session
                    if state.project_index < num_projects:
                        proj = profile.projects[state.project_index]
                        abs_path = Path(profile.root) / proj.path
                        _launch_new_session(state, proj, abs_path, tmux_session, profile)
                elif state.session_index < len(sessions):
                    # Enter on a session -> switch tmux window
                    wname = sessions[state.session_index]
                    if tmux_session is not None:
                        try:
                            wins = tmux_session.windows.filter(window_name=wname)
                            for win in wins:
                                win.select()
                                break
                        except Exception:
                            pass

        elif key == "r":
            if state.nav_level == 1:
                sessions = _get_project_sessions(profile, state.active_windows, state.project_index)
                if sessions and state.session_index < len(sessions):
                    wname = sessions[state.session_index]
                    state.rename_target = f"session:{wname}"
                    state.rename_buffer = state.session_labels.get(wname, wname)
                    state.mode = SidebarMode.RENAME_INPUT
            elif state.nav_level == 0 and state.project_index < num_projects:
                proj_idx = state.project_index
                state.rename_target = f"project:{proj_idx}"
                state.rename_buffer = profile.projects[proj_idx].name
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
                                state.session_labels[wname] = "naming..."
                                request_ai_name(wname, jsonl_path)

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

    elif state.mode == SidebarMode.RENAME_INPUT:
        if key == readchar.key.ESC:
            # Cancel rename
            state.mode = SidebarMode.PROJECT_LIST
            state.rename_buffer = ""
            state.rename_target = None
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
        if key in ("j", readchar.key.DOWN):
            state.menu_index = min(state.menu_index + 1, 1)

        elif key in ("k", readchar.key.UP):
            state.menu_index = max(state.menu_index - 1, 0)

        elif key == readchar.key.ESC:
            state.mode = SidebarMode.PROJECT_LIST

        elif key in ("\r", "\n"):
            if state.project_index < len(profile.projects):
                proj = profile.projects[state.project_index]
                abs_path = Path(profile.root) / proj.path

                if state.menu_index == 0:
                    # New session
                    _launch_new_session(state, proj, abs_path, tmux_session, profile)
                    state.mode = SidebarMode.PROJECT_LIST

                elif state.menu_index == 1:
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
                    _launch_resume_session(state, proj, abs_path, info, tmux_session, profile)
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

    return state


def _get_agent_command(profile: Profile) -> str:
    """Get the first agent's command from config, falling back to 'claude'."""
    try:
        config = load_config()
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
) -> None:
    """Launch a new agent session in a tmux window."""
    if tmux_session is None:
        return
    agent_cmd = _get_agent_command(profile)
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
        win.select()  # auto-focus the new session in the right panel
    except Exception:
        pass


def _launch_resume_session(
    state: SidebarState,
    proj: object,
    abs_path: Path,
    info: SessionInfo,
    tmux_session: object | None,
    profile: Profile,
) -> None:
    """Launch a resume session in a tmux window."""
    if tmux_session is None:
        return
    agent_cmd = _get_agent_command(profile)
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
        win.select()  # auto-focus the resumed session in the right panel
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Active windows state rebuild (for reattach D-14)
# ---------------------------------------------------------------------------


def _prune_dead_windows(
    state: SidebarState,
    tmux_session: object | None,
) -> None:
    """Remove windows from active_windows that no longer exist in tmux."""
    if tmux_session is None:
        return
    try:
        live_names = {win.window_name for win in tmux_session.windows}  # type: ignore[attr-defined]
    except Exception:
        return
    dead = [wname for wname in state.active_windows if wname not in live_names]
    for wname in dead:
        del state.active_windows[wname]
        state.session_labels.pop(wname, None)
        state.manual_labels.discard(wname)


def _resolve_session_labels(
    state: SidebarState,
    profile: Profile,
    poller: StatusPoller | None = None,
) -> None:
    """Resolve display labels for active windows from JSONL content.

    For each window in active_windows, extracts the last real user message
    from the corresponding Claude Code JSONL file and stores it in
    state.session_labels. Re-resolves every poll cycle so labels stay
    current as the conversation progresses.

    Uses the poller's PID cache to find the exact JSONL file per window
    (via psutil open_files). Falls back to session_id_prefix matching
    or most-recent-file when PID lookup fails.

    Called every 2 seconds from the poll cycle (run_sidebar).
    """
    import psutil  # noqa: PLC0415

    for window_name, project_name in state.active_windows.items():
        # Skip windows that have a manually set label — don't overwrite user intent
        if window_name in state.manual_labels:
            continue
        # Don't overwrite "naming..." placeholder while AI request is in flight
        if is_pending(window_name):
            continue
        # Find the matching project to get its absolute path
        proj = next((p for p in profile.projects if p.name == project_name), None)
        if proj is None:
            continue
        abs_path = Path(profile.root) / proj.path

        # Try to find the JSONL via Claude PID's open files
        jsonl_session_id: str | None = None
        if poller is not None:
            claude_pid = poller._pid_cache.get(window_name)
            if claude_pid is not None:
                try:
                    proc = psutil.Process(claude_pid)
                    for f in proc.open_files():
                        if f.path.endswith(".jsonl"):
                            jsonl_session_id = Path(f.path).stem
                            break
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

        # Use the JSONL session ID if found, otherwise fall back to window suffix
        if jsonl_session_id:
            prefix = jsonl_session_id
        else:
            parts = window_name.split(":", 1)
            prefix = parts[1] if len(parts) == 2 else None

        label = get_session_topic(str(abs_path), session_id_prefix=prefix)
        if label is not None:
            state.session_labels[window_name] = label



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
                continue
            # Match {project_name}:{anything}
            if ":" in wname:
                pname = wname.split(":", 1)[0]
                if pname in project_names:
                    state.active_windows[wname] = pname
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Main run loop
# ---------------------------------------------------------------------------


def run_sidebar(profile: Profile) -> None:
    """Run the sidebar TUI keyboard navigation loop for the given profile.

    Blocks until the user presses 'q' to quit. Uses alternate screen buffer
    via Live(screen=True) so the terminal is cleanly restored on exit.
    Agents survive sidebar exit (D-13): 'q' detaches from tmux but does NOT
    kill the tmux session or any running agent processes.
    """
    state = SidebarState()

    # Connect to libtmux lazily (Pitfall 1: retry if tmux session not yet ready)
    tmux_session = None
    try:
        import libtmux  # noqa: PLC0415

        server = libtmux.Server()
        session_name = f"hq-{profile.name}"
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
    if tmux_session is not None:
        _rebuild_active_windows(state, profile, tmux_session)

    # Initialize status poller (D-01)
    poller = StatusPoller()
    poller.cleanup_stale()  # D-03: clean stale event files on startup
    last_poll = 0.0
    POLL_INTERVAL = 2.0
    KEY_TIMEOUT = 0.1  # 100ms select timeout

    # Put terminal in cbreak mode so keypresses are captured immediately
    # without echoing to screen, while keeping output processing intact
    # for Rich rendering. Raw mode breaks Rich output (\n → \r\n lost).
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        with Live(
            render_sidebar(profile, state),
            screen=True,
            refresh_per_second=10,
        ) as live:
            while True:
                # Non-blocking key read with 100ms timeout (RESEARCH Pattern 3)
                ready = select.select([fd], [], [], KEY_TIMEOUT)
                if ready[0]:
                    ch = os.read(fd, 1)
                    if not ch:
                        continue
                    # Handle escape sequences (arrow keys, etc.)
                    if ch == b"\x1b":
                        # Check if more bytes follow (escape sequence)
                        more = select.select([fd], [], [], 0.05)
                        if more[0]:
                            ch += os.read(fd, 10)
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

                    if key == "q" and state.mode != SidebarMode.RENAME_INPUT:
                        # D-13: exit the Live context; tmux session and agents keep running
                        break
                    handle_key(key, state, profile, tmux_session)

                # Poll event files every 2 seconds (D-01)
                now = time.monotonic()
                if now - last_poll >= POLL_INTERVAL:
                    state.agent_statuses = poller.poll(state.active_windows, tmux_session)
                    _resolve_session_labels(state, profile, poller)
                    collect_ai_names(state)
                    last_poll = now

                # Advance marquee tick for scrolling long names
                state.marquee_tick += 1

                live.update(render_sidebar(profile, state))
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
