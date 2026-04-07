"""Tests for HQ CLI commands — hq stop and related."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from hq.cli import app

runner = CliRunner()


# ---------------------------------------------------------------------------
# hq stop: confirmation prompt behavior
# ---------------------------------------------------------------------------


def test_stop_aborts_on_no_confirmation() -> None:
    """hq stop PROFILE aborts when user declines the confirmation prompt."""
    with patch("hq.launcher.stop_profile") as mock_stop:
        result = runner.invoke(app, ["stop", "TESTPROF"], input="n\n")

    assert result.exit_code == 0
    assert "Aborted." in result.output
    mock_stop.assert_not_called()


def test_stop_yes_flag_skips_confirmation() -> None:
    """hq stop PROFILE --yes skips the confirmation prompt and stops the profile."""
    with patch("hq.launcher.stop_profile") as mock_stop:
        result = runner.invoke(app, ["stop", "TESTPROF", "--yes"])

    assert result.exit_code == 0
    assert "done" in result.output.lower()
    mock_stop.assert_called_once_with("TESTPROF")


def test_stop_short_yes_flag_skips_confirmation() -> None:
    """hq stop PROFILE -y skips the confirmation prompt."""
    with patch("hq.launcher.stop_profile") as mock_stop:
        result = runner.invoke(app, ["stop", "TESTPROF", "-y"])

    assert result.exit_code == 0
    mock_stop.assert_called_once_with("TESTPROF")


def test_stop_nonexistent_profile_shows_error() -> None:
    """hq stop NONEXISTENT shows an error message when profile is not found."""
    with patch("hq.launcher.stop_profile", side_effect=ValueError("Profile NONEXISTENT not found")):
        result = runner.invoke(app, ["stop", "NONEXISTENT", "--yes"])

    assert result.exit_code == 1
    assert "Error" in result.output


def test_stop_proceeds_on_yes_confirmation() -> None:
    """hq stop PROFILE proceeds when user confirms with y."""
    with patch("hq.launcher.stop_profile") as mock_stop:
        result = runner.invoke(app, ["stop", "TESTPROF"], input="y\n")

    assert result.exit_code == 0
    assert "done" in result.output.lower()
    mock_stop.assert_called_once_with("TESTPROF")


# ---------------------------------------------------------------------------
# hq inspect: command registration and behavior
# ---------------------------------------------------------------------------


def test_inspect_calls_run_inspector_with_project_arg(tmp_path: pytest.TempdirFactory) -> None:
    """hq inspect <path> calls run_inspector with the given path."""
    with patch("hq.inspector.run_inspector") as mock_inspect:
        result = runner.invoke(app, ["inspect", "/some/project/path"])

    assert result.exit_code == 0
    mock_inspect.assert_called_once_with("/some/project/path")


def test_inspect_shows_error_and_exits_1_on_value_error() -> None:
    """hq inspect <name> prints error message and exits with code 1 when ValueError is raised."""
    with patch("hq.inspector.run_inspector", side_effect=ValueError('Project "fake" not found. Run `hq project list` to see registered projects.')):
        result = runner.invoke(app, ["inspect", "fake"])

    assert result.exit_code == 1
    assert "Error" in result.output


def test_inspect_appears_in_help_output() -> None:
    """hq --help output includes the inspect command."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "inspect" in result.output


def test_inspect_help_shows_project_argument() -> None:
    """hq inspect --help shows the project argument description."""
    result = runner.invoke(app, ["inspect", "--help"])
    assert result.exit_code == 0
    assert "Project name or path to inspect" in result.output
