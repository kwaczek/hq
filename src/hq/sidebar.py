"""Rich TUI sidebar with keyboard navigation loop and state machine."""

from __future__ import annotations

import os
import select
import subprocess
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
from hq.config import load_config
from hq.models import Profile
from hq.sessions import SessionInfo, get_session_topic, list_sessions
from hq.status import AgentStatus, BADGE, StatusPoller, get_other_profile_summaries

def _focus_right_pane() -> None:
    """Simulate iTerm2 Cmd+] (Select Next Pane) to move focus to the right tmux pane."""
    try:
        subprocess.run(
            ["osascript", "-e",
             'tell application "System Events" to keystroke "]" using command down'],
            capture_output=True,
        )
    except Exception:
        pass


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
    """
    items: list[tuple[str, int | str]] = []
    for i, proj in enumerate(profile.projects):
        items.append(("project", i))
        for wname, pname in active_windows.items():
            if pname == proj.name:
                items.append(("session", wname))
    return items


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

    if not profile.projects:
        # Empty state
        tree.add("[dim](no projects)[/dim]")
        tree.add(f"[dim]Run: hq project add {profile.name} <name>[/dim]")
    else:
        if _state.mode == SidebarMode.PROJECT_LIST:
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

    # Help footer — updated to include Tab  panel for pane switching
    footer = Text(
        "j/k  navigate   Enter  select   Esc  back   Tab  panel   q  detach   Q  quit all",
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


def _render_project_list(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render PROJECT_LIST mode: flat project list with optional session nodes."""
    flat = _build_flat_items(profile, state.active_windows)

    # First pass: build project-level Tree nodes and record their positions
    project_nodes: dict[int, object] = {}
    for item_type, item_value in flat:
        if item_type == "project":
            proj_idx = int(item_value)
            flat_idx = flat.index(("project", proj_idx))
            proj = profile.projects[proj_idx]
            is_selected = state.project_index == flat_idx
            if is_selected:
                label = f"[bold]> {proj.name}[/bold]"
            else:
                label = f"  {proj.name}"
            node = tree.add(label)
            project_nodes[proj_idx] = node

    # Second pass: add session nodes as children under their project nodes
    for flat_idx, (item_type, item_value) in enumerate(flat):
        if item_type != "session":
            continue
        wname = str(item_value)
        pname = state.active_windows[wname]
        # Find which project index owns this session
        proj_idx_for_session = None
        for pi, proj in enumerate(profile.projects):
            if proj.name == pname:
                proj_idx_for_session = pi
                break
        if proj_idx_for_session is None:
            continue
        is_selected = state.project_index == flat_idx
        # Dynamic status badge per D-06, UI-SPEC Session Nodes
        agent_status = state.agent_statuses.get(wname, AgentStatus.OFFLINE)
        badge = BADGE[agent_status]
        # Use resolved display label if available; fall back to raw window name
        display_label = state.session_labels.get(wname)
        if display_label is not None:
            node_text = f"{pname}: {display_label}"
        else:
            node_text = wname
        if is_selected:
            session_label = f"[bold]{badge} {node_text}[/bold]"
        else:
            session_label = f"{badge} {node_text}"
        project_node = project_nodes.get(proj_idx_for_session)
        if project_node is not None:
            project_node.add(session_label)  # type: ignore[attr-defined]


def _render_project_menu(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render PROJECT_MENU mode: project list with inline menu under selected project."""
    menu_items = ["New session", "Resume session"]
    for i, proj in enumerate(profile.projects):
        is_selected = state.project_index == i
        if is_selected:
            label = f"[bold]> {proj.name}[/bold]"
            proj_node = tree.add(label)
            for mi, menu_label in enumerate(menu_items):
                if mi == state.menu_index:
                    proj_node.add(f"[bold]> {menu_label}[/bold]")
                else:
                    proj_node.add(f"[dim]  {menu_label}[/dim]")
        else:
            tree.add(f"  {proj.name}")


def _render_resume_list(
    tree: Tree,
    profile: Profile,
    state: SidebarState,
) -> None:
    """Render RESUME_LIST mode: project list with session entries under selected project."""
    for i, proj in enumerate(profile.projects):
        is_selected = state.project_index == i
        if is_selected:
            label = f"[bold]> {proj.name}[/bold]"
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
            tree.add(f"  {proj.name}")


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

    if state.mode == SidebarMode.PROJECT_LIST:
        if key in ("j", readchar.key.DOWN):
            max_idx = max(0, len(flat) - 1)
            state.project_index = min(state.project_index + 1, max_idx)

        elif key in ("k", readchar.key.UP):
            state.project_index = max(state.project_index - 1, 0)

        elif key in ("\r", "\n"):
            if state.project_index < len(flat):
                item_type, item_value = flat[state.project_index]
                if item_type == "project":
                    # Transition to PROJECT_MENU.
                    # item_value is the project's index in profile.projects.
                    # state.project_index is a flat-list index and must be
                    # remapped to the project index so that PROJECT_MENU
                    # rendering (which iterates enumerate(profile.projects))
                    # finds the correct selected row.
                    state.project_index = int(item_value)
                    state.mode = SidebarMode.PROJECT_MENU
                    state.menu_index = 0
                elif item_type == "session":
                    # Switch right panel to this tmux window (D-11)
                    if tmux_session is not None:
                        wname = str(item_value)
                        try:
                            wins = tmux_session.windows.filter(window_name=wname)
                            for win in wins:
                                win.select()
                                break
                        except Exception:
                            pass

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


def _resolve_session_labels(state: SidebarState, profile: Profile) -> None:
    """Lazily resolve display labels for active windows from JSONL content.

    For each window in active_windows that has no label yet, extracts the
    first real user message from the corresponding Claude Code JSONL file
    and stores it in state.session_labels. Already-resolved windows are
    skipped (cache hit).

    Called every 2 seconds from the poll cycle (run_sidebar).
    """
    for window_name, project_name in state.active_windows.items():
        # Skip already-resolved labels (lazy cache)
        if window_name in state.session_labels:
            continue
        # Find the matching project to get its absolute path
        proj = next((p for p in profile.projects if p.name == project_name), None)
        if proj is None:
            continue
        abs_path = Path(profile.root) / proj.path
        # Parse suffix from window name: "{project_name}:{suffix}"
        parts = window_name.split(":", 1)
        suffix = parts[1] if len(parts) == 2 else None
        label = get_session_topic(str(abs_path), session_id_prefix=suffix)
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
                    elif key == "\x1b":
                        key = readchar.key.ESC
                    elif key == "\r":
                        key = "\r"

                    if key == "q":
                        # D-13: exit the Live context; tmux session and agents keep running
                        break
                    if key == "Q":
                        # Quit all: detach tmux (agents survive), close window
                        if tmux_session is not None:
                            try:
                                import subprocess as _sp  # noqa: PLC0415
                                session_name = f"hq-{profile.name}"
                                _sp.run(
                                    ["tmux", "detach-client", "-s", session_name],
                                    capture_output=True,
                                )
                            except Exception:
                                pass
                        from hq.state import clear_pid  # noqa: PLC0415
                        clear_pid(profile.name)
                        break
                    if key == "\t":
                        _focus_right_pane()
                        continue
                    handle_key(key, state, profile, tmux_session)

                # Poll event files every 2 seconds (D-01)
                now = time.monotonic()
                if now - last_poll >= POLL_INTERVAL:
                    _prune_dead_windows(state, tmux_session)
                    state.agent_statuses = poller.poll(state.active_windows, tmux_session)
                    _resolve_session_labels(state, profile)
                    last_poll = now

                live.update(render_sidebar(profile, state))
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
