"""Tests for hq.launcher — logic paths that don't require a live iTerm2 connection."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

import hq.launcher as launcher_mod


# ---------------------------------------------------------------------------
# launch_profile: pre-iTerm2 logic paths
# ---------------------------------------------------------------------------


def test_launch_profile_fails_doctor_gate() -> None:
    """launch_profile raises SystemExit(1) when doctor gate fails."""
    with patch("hq.launcher.run_doctor_gate", return_value=False):
        with pytest.raises(SystemExit) as exc_info:
            launcher_mod.launch_profile("TESTPROF")
    assert exc_info.value.code == 1


def test_launch_profile_missing_profile_exits() -> None:
    """launch_profile raises SystemExit(1) when profile name is not found in config."""
    mock_config = MagicMock()
    mock_config.profiles = []

    with patch("hq.launcher.run_doctor_gate", return_value=True), \
         patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=None):
        with pytest.raises(SystemExit) as exc_info:
            launcher_mod.launch_profile("NONEXISTENT")
    assert exc_info.value.code == 1


def test_launch_profile_calls_iterm2_run_until_complete_when_no_instance() -> None:
    """launch_profile calls iterm2.run_until_complete for a fresh launch."""
    import iterm2

    mock_profile = MagicMock()
    mock_profile.name = "TESTPROF"
    mock_config = MagicMock()

    with patch("hq.launcher.run_doctor_gate", return_value=True), \
         patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=mock_profile), \
         patch("hq.launcher.is_instance_running", return_value=False), \
         patch("hq.launcher.write_pid"), \
         patch.object(iterm2, "run_until_complete") as mock_run:
        launcher_mod.launch_profile("TESTPROF")

    mock_run.assert_called_once()
    # Second arg should be True (retry until iTerm2 is running)
    assert mock_run.call_args[0][1] is True


def test_launch_profile_focuses_existing_when_instance_running() -> None:
    """launch_profile calls iterm2.run_until_complete for focus attempt when instance exists."""
    import iterm2

    mock_profile = MagicMock()
    mock_profile.name = "TESTPROF"
    mock_config = MagicMock()

    with patch("hq.launcher.run_doctor_gate", return_value=True), \
         patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=mock_profile), \
         patch("hq.launcher.is_instance_running", return_value=True), \
         patch.object(iterm2, "run_until_complete") as mock_run:
        launcher_mod.launch_profile("TESTPROF")

    mock_run.assert_called_once()


# ---------------------------------------------------------------------------
# launch_picker: pre-iTerm2 logic paths
# ---------------------------------------------------------------------------


def test_launch_picker_no_profiles_exits() -> None:
    """launch_picker raises SystemExit(0) when no profiles are configured."""
    mock_config = MagicMock()
    mock_config.profiles = []

    with patch("hq.launcher.load_config", return_value=mock_config):
        with pytest.raises(SystemExit) as exc_info:
            launcher_mod.launch_picker()
    assert exc_info.value.code == 0


def test_launch_picker_selects_by_number() -> None:
    """launch_picker calls launch_profile for the numbered selection."""
    mock_profile = MagicMock()
    mock_profile.name = "PERSONAL"
    mock_profile.root = "/Users/test"
    mock_profile.color = "blue"
    mock_profile.projects = []

    mock_config = MagicMock()
    mock_config.profiles = [mock_profile]

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.Prompt.ask", return_value="1"), \
         patch("hq.launcher.launch_profile") as mock_launch:
        launcher_mod.launch_picker()

    mock_launch.assert_called_once_with("PERSONAL")


def test_launch_picker_selects_by_name() -> None:
    """launch_picker accepts a profile name (case-insensitive) as input."""
    mock_profile = MagicMock()
    mock_profile.name = "PERSONAL"
    mock_profile.root = "/Users/test"
    mock_profile.color = "green"
    mock_profile.projects = []

    mock_config = MagicMock()
    mock_config.profiles = [mock_profile]

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.Prompt.ask", return_value="personal"), \
         patch("hq.launcher.launch_profile") as mock_launch:
        launcher_mod.launch_picker()

    mock_launch.assert_called_once_with("PERSONAL")


def test_launch_picker_invalid_choice_exits() -> None:
    """launch_picker raises SystemExit(1) for an unrecognized selection."""
    mock_profile = MagicMock()
    mock_profile.name = "PERSONAL"
    mock_profile.root = "/Users/test"
    mock_profile.color = "blue"
    mock_profile.projects = []

    mock_config = MagicMock()
    mock_config.profiles = [mock_profile]

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.Prompt.ask", return_value="99"):
        with pytest.raises(SystemExit) as exc_info:
            launcher_mod.launch_picker()
    assert exc_info.value.code == 1


def test_launch_picker_selects_all_by_zero() -> None:
    """Entering '0' with 2+ profiles calls launch_profile for each."""
    prof1 = MagicMock()
    prof1.name = "PERSONAL"
    prof1.root = "/Users/test"
    prof1.color = "green"
    proj_a = MagicMock()
    proj_a.name = "project-a"
    prof1.projects = [proj_a]

    prof2 = MagicMock()
    prof2.name = "WORK"
    prof2.root = "/Users/work"
    prof2.color = "blue"
    prof2.projects = []

    mock_config = MagicMock()
    mock_config.profiles = [prof1, prof2]

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.Prompt.ask", return_value="0"), \
         patch("hq.launcher.launch_profile") as mock_launch:
        launcher_mod.launch_picker()

    assert mock_launch.call_count == 2
    mock_launch.assert_any_call("PERSONAL")
    mock_launch.assert_any_call("WORK")


def test_launch_picker_selects_all_by_name() -> None:
    """Entering 'all' with 2+ profiles calls launch_profile for each."""
    prof1 = MagicMock()
    prof1.name = "PERSONAL"
    prof1.root = "/Users/test"
    prof1.color = "green"
    proj_a = MagicMock()
    proj_a.name = "project-a"
    prof1.projects = [proj_a]

    prof2 = MagicMock()
    prof2.name = "WORK"
    prof2.root = "/Users/work"
    prof2.color = "blue"
    prof2.projects = []

    mock_config = MagicMock()
    mock_config.profiles = [prof1, prof2]

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.Prompt.ask", return_value="all"), \
         patch("hq.launcher.launch_profile") as mock_launch:
        launcher_mod.launch_picker()

    assert mock_launch.call_count == 2
    mock_launch.assert_any_call("PERSONAL")
    mock_launch.assert_any_call("WORK")


def test_launch_picker_zero_with_single_profile_is_error() -> None:
    """Entering '0' with only 1 profile raises SystemExit(1)."""
    prof = MagicMock()
    prof.name = "PERSONAL"
    prof.root = "/Users/test"
    prof.color = "green"
    prof.projects = []

    mock_config = MagicMock()
    mock_config.profiles = [prof]

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.Prompt.ask", return_value="0"):
        with pytest.raises(SystemExit) as exc_info:
            launcher_mod.launch_picker()
    assert exc_info.value.code == 1


# ---------------------------------------------------------------------------
# detect_existing_tmux_session (D-14, Pattern 6)
# ---------------------------------------------------------------------------


def test_detect_existing_tmux_session_returns_true_when_session_exists() -> None:
    """detect_existing_tmux_session returns True when hq-PROFILE session exists."""
    mock_session = MagicMock()
    mock_sessions = [mock_session]

    mock_server = MagicMock()
    mock_server.sessions.filter.return_value = mock_sessions

    with patch("libtmux.Server", return_value=mock_server):
        result = launcher_mod.detect_existing_tmux_session("TESTPROF")

    assert result is True
    mock_server.sessions.filter.assert_called_once_with(session_name="hq-TESTPROF")


def test_detect_existing_tmux_session_returns_false_when_no_session() -> None:
    """detect_existing_tmux_session returns False when no matching session exists."""
    mock_server = MagicMock()
    mock_server.sessions.filter.return_value = []

    with patch("libtmux.Server", return_value=mock_server):
        result = launcher_mod.detect_existing_tmux_session("TESTPROF")

    assert result is False


def test_detect_existing_tmux_session_returns_false_on_exception() -> None:
    """detect_existing_tmux_session returns False when libtmux raises (e.g., tmux not running)."""
    with patch("libtmux.Server", side_effect=Exception("tmux not running")):
        result = launcher_mod.detect_existing_tmux_session("TESTPROF")

    assert result is False


# ---------------------------------------------------------------------------
# _create_hq_window: sentinel window name (Pitfall 5)
# ---------------------------------------------------------------------------


def test_create_hq_window_names_welcome_window_with_sentinel() -> None:
    """_create_hq_window sends __hq_welcome__ sentinel in the tmux new-session command."""
    import inspect
    import ast

    source = inspect.getsource(launcher_mod._create_hq_window)
    assert "__hq_welcome__" in source, (
        "_create_hq_window must name the welcome window __hq_welcome__ (Pitfall 5)"
    )


# ---------------------------------------------------------------------------
# launch_profile: reattach vs fresh-launch (D-14, D-16)
# ---------------------------------------------------------------------------


def test_launch_profile_reattaches_when_tmux_session_exists() -> None:
    """launch_profile calls iterm2.run_until_complete with reattach path when session exists."""
    import iterm2

    mock_profile = MagicMock()
    mock_profile.name = "TESTPROF"
    mock_config = MagicMock()

    with patch("hq.launcher.run_doctor_gate", return_value=True), \
         patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=mock_profile), \
         patch("hq.launcher.is_instance_running", return_value=False), \
         patch("hq.launcher.detect_existing_tmux_session", return_value=True), \
         patch("hq.launcher.write_pid"), \
         patch.object(iterm2, "run_until_complete") as mock_run:
        launcher_mod.launch_profile("TESTPROF")

    mock_run.assert_called_once()
    assert mock_run.call_args[0][1] is True


def test_launch_profile_fresh_launch_when_no_tmux_session() -> None:
    """launch_profile calls iterm2.run_until_complete with fresh-launch path when no session."""
    import iterm2

    mock_profile = MagicMock()
    mock_profile.name = "TESTPROF"
    mock_config = MagicMock()

    with patch("hq.launcher.run_doctor_gate", return_value=True), \
         patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=mock_profile), \
         patch("hq.launcher.is_instance_running", return_value=False), \
         patch("hq.launcher.detect_existing_tmux_session", return_value=False), \
         patch("hq.launcher.write_pid"), \
         patch.object(iterm2, "run_until_complete") as mock_run:
        launcher_mod.launch_profile("TESTPROF")

    mock_run.assert_called_once()


# ---------------------------------------------------------------------------
# stop_profile (D-15, Pattern 5)
# ---------------------------------------------------------------------------


def _make_mock_pane(pid: str) -> MagicMock:
    pane = MagicMock()
    pane.pane_pid = pid
    return pane


def _make_mock_session(pane_pids: list[str]) -> MagicMock:
    pane = _make_mock_pane(pane_pids[0]) if pane_pids else MagicMock()
    window = MagicMock()
    window.panes = [_make_mock_pane(pid) for pid in pane_pids]
    session = MagicMock()
    session.windows = [window]
    return session


def test_stop_profile_kills_child_processes_and_session() -> None:
    """stop_profile walks process tree and calls session.kill()."""
    import psutil

    mock_profile = MagicMock()
    mock_profile.name = "TESTPROF"
    mock_config = MagicMock()

    mock_child = MagicMock()
    mock_proc = MagicMock()
    mock_proc.children.return_value = [mock_child]

    mock_session = _make_mock_session(["1234"])

    mock_server = MagicMock()
    mock_server.sessions.filter.return_value = [mock_session]

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=mock_profile), \
         patch("libtmux.Server", return_value=mock_server), \
         patch("psutil.Process", return_value=mock_proc), \
         patch("hq.launcher.clear_pid") as mock_clear:
        launcher_mod.stop_profile("TESTPROF")

    mock_proc.children.assert_called_once_with(recursive=True)
    mock_child.terminate.assert_called_once()
    mock_proc.terminate.assert_called_once()
    mock_session.kill.assert_called_once()
    mock_clear.assert_called_once_with("TESTPROF")


def test_stop_profile_raises_value_error_when_profile_not_found() -> None:
    """stop_profile raises ValueError when profile is not in config."""
    mock_config = MagicMock()

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=None):
        with pytest.raises(ValueError, match="not found"):
            launcher_mod.stop_profile("NONEXISTENT")


def test_stop_profile_raises_value_error_when_no_tmux_session() -> None:
    """stop_profile raises ValueError when no tmux session found for profile."""
    mock_profile = MagicMock()
    mock_profile.name = "TESTPROF"
    mock_config = MagicMock()

    mock_server = MagicMock()
    mock_server.sessions.filter.return_value = []

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=mock_profile), \
         patch("libtmux.Server", return_value=mock_server):
        with pytest.raises(ValueError, match="No running session"):
            launcher_mod.stop_profile("TESTPROF")


def test_stop_profile_handles_no_such_process_gracefully() -> None:
    """stop_profile skips processes that have already exited."""
    import psutil

    mock_profile = MagicMock()
    mock_profile.name = "TESTPROF"
    mock_config = MagicMock()

    mock_proc = MagicMock()
    mock_proc.children.side_effect = psutil.NoSuchProcess(pid=1234)

    mock_session = _make_mock_session(["1234"])
    mock_server = MagicMock()
    mock_server.sessions.filter.return_value = [mock_session]

    with patch("hq.launcher.load_config", return_value=mock_config), \
         patch("hq.launcher.find_profile", return_value=mock_profile), \
         patch("libtmux.Server", return_value=mock_server), \
         patch("psutil.Process", return_value=mock_proc), \
         patch("hq.launcher.clear_pid"):
        # Should not raise
        launcher_mod.stop_profile("TESTPROF")

    mock_session.kill.assert_called_once()
