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
