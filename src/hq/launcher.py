"""iTerm2 split-pane launcher and profile picker for HQ."""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import TYPE_CHECKING

# Module-level imports for functions that need to be patchable in tests.
# iterm2 and libtmux are kept as local imports inside async functions because
# they are heavy macOS-only dependencies not needed during module import.
from hq.config import find_profile, load_config_or_exit
from hq.sidebar import rich_color
from hq.state import clear_pid, is_instance_running, run_doctor_gate
from rich.console import Console
from rich.prompt import Prompt

if TYPE_CHECKING:
    import iterm2

    from hq.models import Profile


def detect_existing_tmux_session(profile_name: str) -> bool:
    """Check if an hq-{PROFILE} tmux session already exists (D-14).

    Returns True if a surviving tmux session is found, False otherwise.
    Handles the case where tmux server is not running (returns False).
    """
    try:
        import libtmux
        server = libtmux.Server()
        sessions = server.sessions.filter(session_name=f"hq-{profile_name}")
        return len(list(sessions)) > 0
    except Exception:
        return False


async def _create_hq_window(
    connection: "iterm2.Connection", profile: "Profile"
) -> None:
    """Create split-pane iTerm2 window with sidebar (left) and tmux panel (right)."""
    import iterm2
    import libtmux

    app = await iterm2.async_get_app(connection)

    # Create new dedicated window — D-16: doesn't interfere with existing windows
    window = await iterm2.Window.async_create(connection)
    tab = window.current_tab
    right_session = tab.current_session

    # Set window variable for single-instance detection (D-09)
    await window.async_set_variable("user.hq_profile", profile.name)

    # Split: new pane on LEFT (before=True) — Pitfall 1: async_split_pane returns the NEW left session
    left_session = await right_session.async_split_pane(vertical=True, before=True)

    # Approximate 60/40 split — Pitfall 5: refresh session ref after split
    right_session_refreshed = app.get_session_by_id(right_session.session_id)
    if right_session_refreshed is not None:
        grid = right_session_refreshed.grid_size
        sidebar_cols = max(30, int(grid.width * 0.60))
        left_session.preferred_size = iterm2.util.Size(sidebar_cols, grid.height)
        await tab.async_update_layout()

    # Start sidebar in left pane — use the full path to the hq executable
    # since the new iTerm2 pane won't have the project virtualenv activated
    import sys
    hq_bin = Path(sys.executable).parent / "hq"
    await left_session.async_send_text(f"{hq_bin} _sidebar {profile.name}\n")

    # Set up tmux session in right pane (D-18 welcome message)
    tmux_session_name = f"hq-{profile.name}"
    try:
        server = libtmux.Server()
        # Kill existing orphaned session with same name before creating new one
        existing = server.sessions.filter(session_name=tmux_session_name)
        for s in existing:
            s.kill()
    except Exception:
        pass  # tmux server may not be running yet — that's OK

    # Attach tmux session in the right pane (-n __hq_welcome__ names the initial window
    # with the sentinel so the sidebar can exclude it from the session tree, Pitfall 5)
    await right_session.async_send_text(
        f"tmux new-session -s {tmux_session_name} -n __hq_welcome__ -d && tmux attach -t '={tmux_session_name}'\n"
    )

    # Send welcome message to tmux pane (D-18)
    import time

    time.sleep(0.5)  # brief pause for tmux to initialize
    try:
        server = libtmux.Server()
        session = server.sessions.get(session_name=tmux_session_name)
        if session:
            pane = session.active_window.active_pane
            project_count = len(profile.projects)
            pane.send_keys(f"echo 'HQ - {profile.name}'", enter=True)
            pane.send_keys(f"echo '{project_count} projects registered'", enter=True)
            pane.send_keys("echo ''", enter=True)
            pane.send_keys("echo 'Select a project to get started'", enter=True)
            pane.send_keys("clear", enter=True)
    except Exception:
        pass  # Welcome message is nice-to-have, not critical


async def _reattach_hq_window(
    connection: "iterm2.Connection", profile: "Profile", *,
    project_name: str | None = None, runtime_key: str | None = None,
) -> None:
    """Reattach to an existing hq-{PROFILE} tmux session (D-14).

    Creates a new iTerm2 window with the split-pane layout but attaches
    to the existing tmux session instead of creating a new one.
    """
    import iterm2
    import sys

    app = await iterm2.async_get_app(connection)
    window = await iterm2.Window.async_create(connection)
    tab = window.current_tab
    right_session = tab.current_session

    await window.async_set_variable("user.hq_profile", runtime_key or profile.name)

    left_session = await right_session.async_split_pane(vertical=True, before=True)

    right_session_refreshed = app.get_session_by_id(right_session.session_id)
    if right_session_refreshed is not None:
        grid = right_session_refreshed.grid_size
        sidebar_cols = max(30, int(grid.width * 0.60))
        left_session.preferred_size = iterm2.util.Size(sidebar_cols, grid.height)
        await tab.async_update_layout()

    hq_bin = Path(sys.executable).parent / "hq"
    command = [str(hq_bin), "_sidebar", profile.name]
    if project_name is not None:
        command.extend(["--project", project_name])
    await left_session.async_send_text(shlex.join(command) + "\n")

    # Attach to EXISTING tmux session (not create new). The leading "=" forces
    # an exact name match: without it tmux falls back to prefix matching, so a
    # missing hq-PERSONAL would silently attach to hq-PERSONAL--PROJECT--....
    # Single quotes are required: zsh expands an unquoted =word to a command path.
    tmux_session_name = f"hq-{runtime_key or profile.name}"
    await right_session.async_send_text(
        f"tmux attach -t '={tmux_session_name}'\n"
    )


async def _focus_existing_window(
    connection: "iterm2.Connection", profile_name: str
) -> bool:
    """If an hq window for this profile exists, focus it and return True."""
    import iterm2

    app = await iterm2.async_get_app(connection)
    for window in app.terminal_windows:
        try:
            val = await window.async_get_variable("user.hq_profile")
            if val == profile_name:
                await app.async_activate()
                await window.async_activate()
                return True
        except Exception:
            continue
    return False


def stop_profile(profile_name: str) -> None:
    """Terminate all agents and kill the tmux session for a profile (D-15).

    Walks the process tree of every pane in the hq-{PROFILE} tmux session,
    terminates all child processes (recursive), then kills the tmux session.
    Finally clears the PID file.

    Raises ValueError if profile not found in config or no tmux session exists.
    """
    import libtmux
    import psutil

    # Verify profile exists in config
    config = load_config_or_exit()
    profile = find_profile(config, profile_name)
    if profile is None:
        raise ValueError(f"Profile {profile_name.upper()} not found")

    # Find the tmux session
    tmux_session_name = f"hq-{profile.name}"
    try:
        server = libtmux.Server()
        sessions = list(server.sessions.filter(session_name=tmux_session_name))
        # Project and remote views are grouped with the profile session; left
        # alive they would keep every window (and agent) of the profile running.
        sessions.extend(s for s in server.sessions if
                        (s.session_name or "").startswith(
                            (tmux_session_name + "--PROJECT--", tmux_session_name + "--REMOTE--")))
    except Exception:
        sessions = []

    if not sessions:
        raise ValueError(f"No running session found for {profile.name}")

    seen_panes: set[str] = set()
    project_pid_keys = [s.session_name.removeprefix("hq-") for s in sessions
                        if isinstance(s.session_name, str) and
                        s.session_name.startswith(
                            (tmux_session_name + "--PROJECT--", tmux_session_name + "--REMOTE--"))]
    for session in sessions:
        # Kill all agent processes in all panes (process tree, recursive)
        for window in session.windows:
            for pane in window.panes:
                if pane.pane_id in seen_panes:
                    continue
                seen_panes.add(pane.pane_id)
                pid_str = pane.pane_pid
                if pid_str:
                    try:
                        proc = psutil.Process(int(pid_str))
                        children = proc.children(recursive=True)
                        for child in children:
                            try:
                                child.terminate()
                            except psutil.NoSuchProcess:
                                pass
                        proc.terminate()
                    except psutil.NoSuchProcess:
                        pass
                    except (ValueError, TypeError):
                        pass  # invalid PID string
        # Kill the tmux session (closes all windows, detaches all clients)
        session.kill()

    # Clean up PID file
    clear_pid(profile.name)
    for key in project_pid_keys:
        clear_pid(key)


def _ensure_project_session(profile_name: str, key: str, project_name: str) -> None:
    """Group project views with the profile: shared windows, independent selection."""
    import libtmux

    server = libtmux.Server()
    base = f"hq-{profile_name}"
    target = f"hq-{key}"
    if not list(server.sessions.filter(session_name=base)):
        server.new_session(session_name=base, window_name="__hq_welcome__", detach=True)
    if not list(server.sessions.filter(session_name=target)):
        result = server.cmd("new-session", "-d", "-s", target, "-t", base)
        if result.returncode:
            raise RuntimeError("Could not create project tmux session: " + " ".join(result.stderr))

    session = server.sessions.get(session_name=target)

    def belongs(name: str) -> bool:
        return name.startswith(project_name + ":") or name == "__hq_new__" + project_name

    if not belongs(session.active_window.window_name or ""):
        windows = list(session.windows)
        selected = next((w for w in windows if belongs(w.window_name or "")), None)
        if selected is None:
            selected = next((w for w in windows if w.window_name == "__hq_welcome__"), None)
        if selected is None:
            selected = session.new_window(window_name="__hq_welcome__", attach=False)
        session.select_window(selected.window_id)


def launch_profile(profile_name: str, *, project_name: str | None = None) -> None:
    """Launch the split-pane HQ window for a profile.

    Runs doctor gate on first launch. Detects existing instance and focuses it
    instead of creating a duplicate (D-09, D-10).
    """
    import iterm2

    # Doctor gate (D-10): block if checks fail on first launch
    if not run_doctor_gate():
        Console().print(
            "[bold red]hq doctor[/bold red] checks failed — fix the issues above before launching.\n"
            "Run [bold]hq doctor[/bold] to see current status."
        )
        raise SystemExit(1)

    config = load_config_or_exit()
    profile = find_profile(config, profile_name)
    if profile is None:
        Console().print(f"[red]Error:[/] Profile {profile_name.upper()} not found.")
        raise SystemExit(1)

    if project_name is not None:
        from hq.scope import select_project, project_key
        try:
            project = select_project(profile, project_name)
        except ValueError as exc:
            Console().print(f"[red]Error:[/] {exc}")
            raise SystemExit(1)
        key = project_key(profile, project)

        async def _project_window(connection: iterm2.Connection) -> None:
            if await _focus_existing_window(connection, key):
                return
            _ensure_project_session(profile.name, key, project.name)
            await _reattach_hq_window(
                connection, profile, project_name=project.name, runtime_key=key,
            )

        iterm2.run_until_complete(_project_window, True)
        return

    # Single-instance check (D-09)
    if is_instance_running(profile.name):
        # Try to focus existing window via iTerm2 API
        async def _try_focus(connection: iterm2.Connection) -> None:
            focused = await _focus_existing_window(connection, profile.name)
            if not focused:
                # PID exists but matching window not found — stale PID, proceed with launch
                clear_pid(profile.name)
                if detect_existing_tmux_session(profile.name):
                    await _reattach_hq_window(connection, profile)
                else:
                    await _create_hq_window(connection, profile)
            # If focused, exit — existing window is now active
            # NOTE: write_pid is NOT called here — the sidebar process (hq _sidebar)
            # writes its own PID in run_sidebar so the recorded PID is the long-lived
            # sidebar process, not this short-lived CLI launcher.

        iterm2.run_until_complete(_try_focus, True)
    else:
        # Check for surviving tmux session (D-14)
        if detect_existing_tmux_session(profile.name):
            async def _reattach(connection: iterm2.Connection) -> None:
                await _reattach_hq_window(connection, profile)
            iterm2.run_until_complete(_reattach, True)
        else:
            # Fresh launch (D-16)
            async def _launch(connection: iterm2.Connection) -> None:
                await _create_hq_window(connection, profile)
            iterm2.run_until_complete(_launch, True)


def launch_all_profiles() -> None:
    """Launch a single HQ window showing all profiles in one sidebar."""
    import iterm2

    if not run_doctor_gate():
        Console().print(
            "[bold red]hq doctor[/bold red] checks failed — fix the issues above before launching.\n"
            "Run [bold]hq doctor[/bold] to see current status."
        )
        raise SystemExit(1)

    config = load_config_or_exit()
    if not config.profiles:
        Console().print("No profiles configured.")
        raise SystemExit(0)

    async def _launch(connection: iterm2.Connection) -> None:
        await _create_all_profiles_window(connection, config.profiles)

    iterm2.run_until_complete(_launch, True)


async def _create_all_profiles_window(
    connection: "iterm2.Connection", profiles: list["Profile"]
) -> None:
    """Create split-pane iTerm2 window with multi-profile sidebar and tmux sessions."""
    import iterm2
    import libtmux
    import sys
    import time

    app = await iterm2.async_get_app(connection)
    window = await iterm2.Window.async_create(connection)
    tab = window.current_tab
    right_session = tab.current_session

    await window.async_set_variable("user.hq_profile", "__ALL__")

    left_session = await right_session.async_split_pane(vertical=True, before=True)

    # 30/70 split
    right_session_refreshed = app.get_session_by_id(right_session.session_id)
    if right_session_refreshed is not None:
        grid = right_session_refreshed.grid_size
        sidebar_cols = max(30, int(grid.width * 0.30))
        left_session.preferred_size = iterm2.util.Size(sidebar_cols, grid.height)
        await tab.async_update_layout()

    # Start sidebar with --all flag
    hq_bin = Path(sys.executable).parent / "hq"
    await left_session.async_send_text(f"{hq_bin} _sidebar --all\n")

    # Create tmux sessions for ALL profiles (skip existing ones for reattach support)
    try:
        server = libtmux.Server()
        for prof in profiles:
            tmux_name = f"hq-{prof.name}"
            existing = list(server.sessions.filter(session_name=tmux_name))
            if not existing:
                server.new_session(
                    session_name=tmux_name,
                    window_name="__hq_welcome__",
                    detach=True,
                )
    except Exception:
        pass

    # Attach right pane to first profile's tmux session
    first_tmux = f"hq-{profiles[0].name}"
    await right_session.async_send_text(f"tmux attach -t '={first_tmux}'\n")

    time.sleep(0.5)


def launch_picker() -> None:
    """Show interactive profile picker and launch selected profile (D-07).

    Bare `hq` (no argument) calls this to let the user choose a profile.
    When 2+ profiles exist, option "0" launches all profiles in one window.
    """
    console = Console()
    config = load_config_or_exit()

    if not config.profiles:
        console.print(
            "No profiles configured. Run: hq profile add <NAME> --root <path> --color <color>"
        )
        raise SystemExit(0)

    # Display profiles per UI-SPEC profile picker layout
    console.print("\nAvailable profiles:\n")

    # Show "launch all" option when 2+ profiles exist
    has_all_option = len(config.profiles) >= 2
    if has_all_option:
        console.print("  0. Launch all profiles\n")

    for i, prof in enumerate(config.profiles):
        rc = rich_color(prof.color)
        num = i + 1
        proj_count = len(prof.projects)
        console.print(
            f"  {num}. [{rc}]●[/{rc}] {prof.name}   {prof.root}   {proj_count} projects"
        )

    console.print()
    if has_all_option:
        choice = Prompt.ask("Select profile (number, name, or 0 for all)")
    else:
        choice = Prompt.ask("Select profile (number or name)")

    # Check for "all" option
    if has_all_option and choice.strip().lower() in ("0", "all"):
        launch_all_profiles()
        return

    # Try as number first
    try:
        idx = int(choice) - 1
        if 0 <= idx < len(config.profiles):
            launch_profile(config.profiles[idx].name)
            return
    except ValueError:
        pass

    # Try as name (case-insensitive)
    name = choice.upper()
    for prof in config.profiles:
        if prof.name == name:
            launch_profile(prof.name)
            return

    console.print(f"[red]Error:[/] Profile '{choice}' not found.")
    raise SystemExit(1)
