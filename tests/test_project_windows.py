"""Independent project views, including real tmux session-group behavior."""

import asyncio
import io
import tempfile
from unittest.mock import AsyncMock, MagicMock, patch

import libtmux
import pytest
from rich.console import Console
from typer.testing import CliRunner

from hq.cli import app
from hq.launcher import _ensure_project_session, _reattach_hq_window, launch_profile, stop_profile
from hq.models import HQConfig, Profile, Project
from hq.scope import project_key, select_project
from hq.sidebar import (
    SidebarMode,
    SidebarState,
    _apply_rename,
    _rebuild_active_windows,
    handle_key,
    render_sidebar,
)


@pytest.fixture
def profile():
    return Profile(
        name="personal",
        root="/tmp",
        color="blue",
        projects=[
            Project(name="first", path="first"),
            Project(name="my project", path="nested/second"),
        ],
    )


def test_cli_project_even_when_named_like_command():
    with patch("hq.launcher.launch_profile") as launch:
        result = CliRunner().invoke(app, ["personal", "doctor"])
    assert result.exit_code == 0, result.output
    launch.assert_called_once_with("personal", project_name="doctor")


def test_cli_preserves_profile_only_launch():
    with patch("hq.launcher.launch_profile") as launch:
        result = CliRunner().invoke(app, ["personal"])
    assert result.exit_code == 0
    launch.assert_called_once_with("personal")


def test_project_identity_is_path_based_and_shell_safe(profile):
    project = select_project(profile, "nested/second")
    key = project_key(profile, project)
    assert key != project_key(profile, profile.projects[0])
    project.name = "renamed; $(unsafe)"
    assert project_key(profile, project) == key
    assert key.replace("-", "").isalnum()


def test_invalid_project_does_not_open_window(profile):
    with (
        patch("hq.launcher.run_doctor_gate", return_value=True),
        patch("hq.launcher.load_config_or_exit", return_value=HQConfig(profiles=[profile])),
        patch("iterm2.run_until_complete") as run,
    ):
        with pytest.raises(SystemExit):
            launch_profile("personal", project_name="missing")
    run.assert_not_called()


@pytest.mark.parametrize("existing", [True, False])
def test_launch_focus_or_reattach_project(profile, existing):
    key = project_key(profile, profile.projects[1])
    focus = AsyncMock(return_value=existing)
    attach = AsyncMock()

    def run(callback, retry):
        asyncio.run(callback("connection"))

    with (
        patch("hq.launcher.run_doctor_gate", return_value=True),
        patch("hq.launcher.load_config_or_exit", return_value=HQConfig(profiles=[profile])),
        patch("iterm2.run_until_complete", side_effect=run),
        patch("hq.launcher._focus_existing_window", focus),
        patch("hq.launcher._ensure_project_session") as ensure,
        patch("hq.launcher._reattach_hq_window", attach),
    ):
        launch_profile("personal", project_name="nested/second")
    focus.assert_awaited_once_with("connection", key)
    if existing:
        ensure.assert_not_called()
        attach.assert_not_awaited()
    else:
        ensure.assert_called_once_with("PERSONAL", key, "my project")
        attach.assert_awaited_once_with(
            "connection",
            profile,
            project_name="my project",
            runtime_key=key,
        )


async def test_reattach_quotes_project_and_uses_own_identity(profile):
    window = MagicMock()
    window.async_set_variable = AsyncMock()
    window.current_tab.async_update_layout = AsyncMock()
    right = window.current_tab.current_session
    left = MagicMock()
    left.async_send_text = AsyncMock()
    right.async_send_text = AsyncMock()
    right.async_split_pane = AsyncMock(return_value=left)
    app_mock = MagicMock()
    app_mock.get_session_by_id.return_value = None
    with (
        patch("iterm2.async_get_app", AsyncMock(return_value=app_mock)),
        patch("iterm2.Window.async_create", AsyncMock(return_value=window)),
    ):
        await _reattach_hq_window(
            "connection",
            profile,
            project_name="my project",
            runtime_key="PROJECT_KEY",
        )
    window.async_set_variable.assert_awaited_once_with("user.hq_profile", "PROJECT_KEY")
    assert "--project 'my project'" in left.async_send_text.call_args.args[0]
    right.async_send_text.assert_awaited_once_with("tmux attach -t '=hq-PROJECT_KEY'\n")


def test_sidebar_command_scopes_without_changing_config(profile):
    with (
        patch("hq.config.load_config_or_exit", return_value=HQConfig(profiles=[profile])),
        patch("hq.sidebar.run_sidebar") as sidebar,
    ):
        result = CliRunner().invoke(app, ["_sidebar", "PERSONAL", "--project", "nested/second"])
    assert result.exit_code == 0, result.output
    scoped = sidebar.call_args.args[0]
    assert scoped.name == "PERSONAL"
    assert [p.name for p in scoped.projects] == ["my project"]
    assert len(profile.projects) == 2
    assert sidebar.call_args.kwargs["runtime_key"] == project_key(profile, profile.projects[1])


def test_project_sidebar_hides_add_project_and_filters_sessions(profile):
    scoped = profile.model_copy(update={"projects": [profile.projects[1]]})
    state = SidebarState(project_scoped=True)
    tmux = MagicMock()
    tmux.windows = [MagicMock(window_name="first:abc"), MagicMock(window_name="my project:xyz")]
    _rebuild_active_windows(state, scoped, tmux)
    assert state.active_windows == {"my project:xyz": "my project"}
    output = io.StringIO()
    Console(file=output, width=100).print(render_sidebar(scoped, state))
    assert "Add project" not in output.getvalue()
    handle_key("j", state, scoped)
    assert state.project_index == 0
    handle_key("\r", state, scoped)
    assert state.mode == SidebarMode.PROJECT_MENU


def test_rename_scoped_second_project_preserves_first(profile):
    scoped = profile.model_copy(deep=True, update={"projects": [profile.projects[1].model_copy()]})
    state = SidebarState(rename_target="project:0", rename_buffer="renamed")
    config = HQConfig(profiles=[profile])
    with patch("hq.sidebar.load_config", return_value=config), patch("hq.sidebar.save_config"):
        _apply_rename(state, scoped)
    assert [p.name for p in config.profiles[0].projects] == ["first", "renamed"]


def test_real_tmux_project_views_share_windows_but_select_independently(profile):
    # This isolated socket never connects to the user's tmux server.
    with tempfile.TemporaryDirectory(prefix="hq-project-", dir="/tmp") as folder:
        server = libtmux.Server(socket_path=folder + "/s", config_file="/dev/null")
        try:
            with patch("libtmux.Server", return_value=server):
                key = project_key(profile, profile.projects[1])
                _ensure_project_session(profile.name, key, "my project")
                base = server.sessions.get(session_name="hq-PERSONAL")
                view = server.sessions.get(session_name="hq-" + key)
                first = base.new_window(window_name="first:abc", attach=True)
                second = base.new_window(window_name="my project:xyz", attach=False)
                _ensure_project_session(profile.name, key, "my project")
                assert base.active_window.window_id == first.window_id
                assert view.active_window.window_id == second.window_id
                third = view.new_window(window_name="my project:new", attach=True)
                assert third.window_id in {w.window_id for w in base.windows}
                assert base.active_window.window_id == first.window_id
                # Recover an existing view without creating duplicate agents/windows.
                count = len(list(base.windows))
                _ensure_project_session(profile.name, key, "my project")
                assert len(list(base.windows)) == count
                assert len(list(server.sessions)) == 2
                # Stop all views and terminate each shared pane process once.
                pane_count = sum(len(list(w.panes)) for w in base.windows)
                with (
                    patch(
                        "hq.launcher.load_config_or_exit", return_value=HQConfig(profiles=[profile])
                    ),
                    patch("hq.launcher.clear_pid"),
                    patch("psutil.Process") as processes,
                ):
                    stop_profile("personal")
                assert processes.call_count == pane_count
                assert not list(server.sessions)
        finally:
            server.cmd("kill-server")


def test_extra_arguments_cannot_run_another_command():
    with patch("hq.launcher.stop_profile") as stop:
        result = CliRunner().invoke(app, ["personal", "first", "stop", "personal", "-y"])
    assert result.exit_code != 0
    stop.assert_not_called()


def test_real_sidebar_launch_and_switch_stay_in_originating_view(profile):
    from pathlib import Path
    import subprocess
    from hq.sidebar import _launch_new_session

    with tempfile.TemporaryDirectory(prefix="hq-routing-", dir="/tmp") as folder:
        server = libtmux.Server(socket_path=folder + "/s", config_file="/dev/null")
        try:
            with patch("libtmux.Server", return_value=server):
                key = project_key(profile, profile.projects[1])
                _ensure_project_session(profile.name, key, "my project")
                base = server.sessions.get(session_name="hq-PERSONAL")
                view = server.sessions.get(session_name="hq-" + key)
                original = base.active_window.window_id
                scoped = profile.model_copy(update={"projects": [profile.projects[1]]})
                # An attached client in the other session exposes ambiguous @window targets.
                client = subprocess.Popen(
                    ["tmux", "-S", folder + "/s", "-C", "attach", "-t", "hq-PERSONAL"],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                import time
                for _ in range(50):
                    if server.cmd("list-clients").stdout:
                        break
                    time.sleep(0.01)
                state = SidebarState(project_scoped=True)
                _launch_new_session(state, scoped.projects[0], Path("/tmp"), view, scoped,
                                    agent_command="echo test-agent")
                name = state.active_tmux_window
                assert view.active_window.window_name == name
                assert base.active_window.window_id == original
                view.select_window(original)
                state.nav_level = 1
                with patch("hq.sidebar._focus_right_pane"):
                    handle_key("\r", state, scoped, view)
                assert view.active_window.window_name == name
                assert base.active_window.window_id == original
        finally:
            server.cmd("kill-server")
            if "client" in locals():
                client.communicate(timeout=3)


def test_real_attach_target_is_exact_not_prefix(profile):
    """`attach -t hq-X` prefix-matches hq-X--PROJECT--... when hq-X is gone; `=hq-X` must not."""
    import subprocess
    import time

    with tempfile.TemporaryDirectory(prefix="hq-exact-", dir="/tmp") as folder:
        sock = folder + "/s"
        server = libtmux.Server(socket_path=sock, config_file="/dev/null")
        try:
            with patch("libtmux.Server", return_value=server):
                key = project_key(profile, profile.projects[1])
                _ensure_project_session(profile.name, key, "my project")
            # Only the project view remains (base killed by hand / crash).
            server.sessions.get(session_name="hq-PERSONAL").kill()
            assert [s.session_name for s in server.sessions] == ["hq-" + key]

            loose = subprocess.Popen(
                ["tmux", "-S", sock, "-C", "attach", "-t", "hq-PERSONAL"],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            for _ in range(100):
                if server.cmd("list-clients").stdout:
                    break
                time.sleep(0.01)
            assert server.cmd("list-clients", "-F", "#{client_session}").stdout == ["hq-" + key]
            loose.stdin.close()
            loose.wait(timeout=3)

            exact = subprocess.run(
                ["tmux", "-S", sock, "attach", "-t", "=hq-PERSONAL"],
                capture_output=True, text=True, timeout=3,
            )
            assert exact.returncode != 0
            assert "can't find session" in exact.stderr
        finally:
            server.cmd("kill-server")


def test_follow_tmux_current_window_only_when_highlighted_window_vanished():
    from hq.sidebar import _follow_tmux_current_window

    state = SidebarState(active_windows={"p:a": "p", "p:b": "p"}, active_tmux_window="p:a")
    # Our window is alive: an in-flight snapshot must not override the user's selection.
    _follow_tmux_current_window(state, "p:b", {"p:a", "p:b"})
    assert state.active_tmux_window == "p:a"
    # Our window was killed from another view and tmux moved us to p:b.
    _follow_tmux_current_window(state, "p:b", {"p:b"})
    assert state.active_tmux_window == "p:b"
    assert state.previous_tmux_window == "p:a"
    # tmux landed on a window this view does not list (welcome window): keep state.
    _follow_tmux_current_window(state, "__hq_welcome__", set())
    assert state.active_tmux_window == "p:b"


def test_monitor_tick_resyncs_highlight_after_window_killed_elsewhere():
    from concurrent.futures import Future
    from hq.sidebar import _SidebarMonitor

    prof = Profile(name="personal", root="/tmp", color="blue",
                   projects=[Project(name="p", path="p")])
    state = SidebarState(active_windows={"p:a": "p", "p:b": "p"}, active_tmux_window="p:a")
    monitor = _SidebarMonitor(prof, MagicMock(), MagicMock())
    monitor.submitted_windows = set(state.active_windows)
    snapshot = SidebarState(active_windows={"p:b": "p"}, active_tmux_window="p:b")
    done = Future()
    done.set_result((snapshot, {"PERSONAL": {"p:b"}}))
    monitor.future = done
    try:
        with patch("hq.sidebar._prune_dead_agents"), patch("hq.sidebar.save_session_labels"):
            assert monitor.tick(state) is True
    finally:
        monitor.close()
    assert state.active_tmux_window == "p:b"
    assert "p:a" in state.dead_since  # grace period countdown still shown


def test_vanished_window_leaves_no_stale_status_after_grace():
    """A window killed from another view is fully forgotten once the grace period ends."""
    import time as _time
    from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents, _prune_dead_windows
    from hq.status import AgentStatus

    state = SidebarState(
        active_windows={"p:a": "p"},
        agent_statuses={"p:a": AgentStatus.OFFLINE},
        dead_since={"p:a": _time.monotonic() - DEAD_SESSION_TIMEOUT - 1},
    )
    with patch("hq.sidebar.save_session_labels"):
        _prune_dead_windows(state, MagicMock(), live_names=set())
        _prune_dead_agents(state, MagicMock())
    assert state.active_windows == {}
    assert state.agent_statuses == {}
    assert state.dead_since == {}


def test_window_killed_in_other_view_is_not_kept_alive_by_stale_idle_status():
    """Regression: ghost sessions with a yellow IDLE badge that never disappear.

    The monitor polls statuses only for windows that still exist, so a window
    killed from another project view keeps its last status (IDLE). Before the
    fix, _prune_dead_windows marked it dead and _prune_dead_agents immediately
    un-marked it as "recovered", every cycle, forever.
    """
    import time as _time
    from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents, _prune_dead_windows
    from hq.status import AgentStatus

    state = SidebarState(
        active_windows={"restrial:f76537": "restrial", "restrial:fd569d": "restrial"},
        agent_statuses={"restrial:f76537": AgentStatus.IDLE, "restrial:fd569d": AgentStatus.WAITING},
    )
    live = {"restrial:fd569d"}
    with patch("hq.sidebar.save_session_labels"):
        _prune_dead_windows(state, MagicMock(), live_names=live)
        _prune_dead_agents(state, MagicMock())
        assert "restrial:f76537" in state.dead_since  # countdown is showing
        assert state.agent_statuses["restrial:f76537"] == AgentStatus.OFFLINE
        assert "restrial:fd569d" not in state.dead_since
        # Second cycle must not reset the countdown.
        started = state.dead_since["restrial:f76537"]
        _prune_dead_windows(state, MagicMock(), live_names=live)
        _prune_dead_agents(state, MagicMock())
        assert state.dead_since["restrial:f76537"] == started
        # After the grace period the ghost is gone and nothing is left behind.
        state.dead_since["restrial:f76537"] = _time.monotonic() - DEAD_SESSION_TIMEOUT - 1
        _prune_dead_windows(state, MagicMock(), live_names=live)
        _prune_dead_agents(state, MagicMock())
    assert list(state.active_windows) == ["restrial:fd569d"]
    assert "restrial:f76537" not in state.agent_statuses
    assert "restrial:f76537" not in state.dead_since


def test_multi_mode_window_killed_elsewhere_is_not_kept_alive_by_stale_status():
    import time as _time
    from hq.sidebar import (
        DEAD_SESSION_TIMEOUT, _prune_dead_agents_multi, _prune_dead_windows_multi,
    )
    from hq.status import AgentStatus

    prof = Profile(name="work", root="/tmp", color="blue", projects=[Project(name="r", path="r")])
    state = SidebarState(
        multi_mode=True, profiles=[prof],
        active_windows={"WORK/r:gone": "r", "WORK/r:live": "r"},
        agent_statuses={"WORK/r:gone": AgentStatus.IDLE, "WORK/r:live": AgentStatus.IDLE},
    )
    with patch("hq.sidebar.save_session_labels"):
        _prune_dead_windows_multi(state, prof, MagicMock(), live_names={"r:live"})
        _prune_dead_agents_multi(state, prof.name, MagicMock())
        assert "WORK/r:gone" in state.dead_since
        state.dead_since["WORK/r:gone"] = _time.monotonic() - DEAD_SESSION_TIMEOUT - 1
        _prune_dead_windows_multi(state, prof, MagicMock(), live_names={"r:live"})
        _prune_dead_agents_multi(state, prof.name, MagicMock())
    assert list(state.active_windows) == ["WORK/r:live"]
    assert "WORK/r:gone" not in state.agent_statuses


def test_live_window_with_dead_agent_is_killed_not_just_forgotten():
    """Regression: dead sessions disappearing and reappearing every 30 s.

    The agent exited but its tmux window (a plain shell) is still alive. After
    the grace period _prune_dead_windows used to drop the window from state
    without killing it, so _prune_dead_agents had nothing left to kill and the
    next poll rediscovered the window and restarted the countdown.
    """
    import time as _time
    from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents, _prune_dead_windows
    from hq.status import AgentStatus

    state = SidebarState(
        active_windows={"saline:3d3ac7": "saline"},
        agent_statuses={"saline:3d3ac7": AgentStatus.OFFLINE},
        dead_since={"saline:3d3ac7": _time.monotonic() - DEAD_SESSION_TIMEOUT - 1},
    )
    window = MagicMock()
    tmux = MagicMock()
    tmux.windows.filter.return_value = [window]
    with patch("hq.sidebar.save_session_labels"):
        _prune_dead_windows(state, tmux, live_names={"saline:3d3ac7"})
        _prune_dead_agents(state, tmux)
    tmux.windows.filter.assert_called_once_with(window_name="saline:3d3ac7")
    window.kill.assert_called_once()
    assert state.active_windows == {}
    assert state.dead_since == {}


def test_multi_mode_live_window_with_dead_agent_is_killed():
    import time as _time
    from hq.sidebar import (
        DEAD_SESSION_TIMEOUT, _prune_dead_agents_multi, _prune_dead_windows_multi,
    )
    from hq.status import AgentStatus

    prof = MagicMock()
    prof.name = "WORK"
    state = SidebarState(
        active_windows={"WORK/r:dead": "r"},
        agent_statuses={"WORK/r:dead": AgentStatus.ERRORED},
        dead_since={"WORK/r:dead": _time.monotonic() - DEAD_SESSION_TIMEOUT - 1},
    )
    window = MagicMock()
    tmux = MagicMock()
    tmux.windows.filter.return_value = [window]
    with patch("hq.sidebar.save_session_labels"):
        _prune_dead_windows_multi(state, prof, tmux, live_names={"r:dead"})
        _prune_dead_agents_multi(state, prof.name, tmux)
    tmux.windows.filter.assert_called_once_with(window_name="r:dead")
    window.kill.assert_called_once()
    assert state.active_windows == {}
    assert state.dead_since == {}
