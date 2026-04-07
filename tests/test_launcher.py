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
