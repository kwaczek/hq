"""Tests for hq.state: PID file management and doctor gate."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import hq.state as state_mod


@pytest.fixture(autouse=True)
def patch_state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Redirect all state operations to a tmp_path to avoid polluting real state."""
    monkeypatch.setattr(state_mod, "get_state_dir", lambda: tmp_path)


# ---------------------------------------------------------------------------
# PID file management
# ---------------------------------------------------------------------------


def test_write_read_pid_round_trip(tmp_path: Path) -> None:
    """Write a PID then read it back — should return the same value."""
    state_mod.write_pid("MYPRO", pid=12345)
    result = state_mod.read_pid("MYPRO")
    assert result == 12345


def test_write_pid_uppercases_profile_name(tmp_path: Path) -> None:
    """PID file path should use uppercase profile name."""
    path = state_mod.write_pid("mypro", pid=9999)
    # The returned path should have the uppercase filename
    assert path.name == "MYPRO.pid"


def test_read_pid_missing_file(tmp_path: Path) -> None:
    """read_pid returns None when PID file does not exist."""
    result = state_mod.read_pid("NONEXISTENT")
    assert result is None


def test_read_pid_invalid_content(tmp_path: Path) -> None:
    """read_pid returns None when PID file contains non-integer content."""
    pid_file = tmp_path / "BADPRO.pid"
    pid_file.write_text("garbage")
    result = state_mod.read_pid("BADPRO")
    assert result is None


def test_clear_pid_removes_file(tmp_path: Path) -> None:
    """clear_pid removes the PID file; read_pid returns None after."""
    state_mod.write_pid("DELPRO", pid=42)
    assert (tmp_path / "DELPRO.pid").exists()
    state_mod.clear_pid("DELPRO")
    assert not (tmp_path / "DELPRO.pid").exists()
    assert state_mod.read_pid("DELPRO") is None


def test_clear_pid_missing_file_is_noop(tmp_path: Path) -> None:
    """clear_pid does not raise if PID file does not exist."""
    state_mod.clear_pid("NOTHERE")  # should not raise


def test_is_instance_running_stale_pid_no_such_process(tmp_path: Path) -> None:
    """is_instance_running returns False when the PID no longer exists (NoSuchProcess)."""
    import psutil

    state_mod.write_pid("RUNPRO", pid=99999)
    with patch("psutil.Process", side_effect=psutil.NoSuchProcess(99999)):
        result = state_mod.is_instance_running("RUNPRO")
    assert result is False


def test_is_instance_running_pid_reused_by_unrelated_process(tmp_path: Path) -> None:
    """is_instance_running returns False when PID belongs to an unrelated process."""
    state_mod.write_pid("RUNPRO", pid=99999)
    mock_proc = MagicMock()
    mock_proc.cmdline.return_value = ["python", "some_other_script.py"]
    with patch("psutil.Process", return_value=mock_proc):
        result = state_mod.is_instance_running("RUNPRO")
    assert result is False


def test_is_instance_running_live_sidebar_detected(tmp_path: Path) -> None:
    """is_instance_running returns True for a live hq _sidebar process matching the profile."""
    state_mod.write_pid("MYPRO", pid=99999)
    mock_proc = MagicMock()
    mock_proc.cmdline.return_value = ["hq", "_sidebar", "MYPRO"]
    with patch("psutil.Process", return_value=mock_proc):
        result = state_mod.is_instance_running("MYPRO")
    assert result is True


def test_is_instance_running_live_sidebar_all_profiles(tmp_path: Path) -> None:
    """is_instance_running returns True for multi-mode sidebar with __ALL__ key."""
    state_mod.write_pid("__ALL__", pid=99999)
    mock_proc = MagicMock()
    mock_proc.cmdline.return_value = ["hq", "_sidebar", "--all"]
    with patch("psutil.Process", return_value=mock_proc):
        result = state_mod.is_instance_running("__ALL__")
    assert result is True


def test_is_instance_running_no_pid_file(tmp_path: Path) -> None:
    """is_instance_running returns False when no PID file exists."""
    result = state_mod.is_instance_running("NOPIDPRO")
    assert result is False


def test_is_instance_running_access_denied(tmp_path: Path) -> None:
    """is_instance_running returns False when cmdline() raises AccessDenied (treat as not ours)."""
    import psutil

    state_mod.write_pid("RUNPRO", pid=99999)
    mock_proc = MagicMock()
    mock_proc.cmdline.side_effect = psutil.AccessDenied(99999)
    with patch("psutil.Process", return_value=mock_proc):
        result = state_mod.is_instance_running("RUNPRO")
    assert result is False


# ---------------------------------------------------------------------------
# Doctor gate
# ---------------------------------------------------------------------------


def test_is_doctor_ok_initially_false(tmp_path: Path) -> None:
    """is_doctor_ok returns False when the flag file does not exist."""
    assert state_mod.is_doctor_ok() is False


def test_mark_doctor_ok_creates_flag(tmp_path: Path) -> None:
    """mark_doctor_ok creates the doctor_ok flag file."""
    state_mod.mark_doctor_ok()
    assert (tmp_path / "doctor_ok").exists()
    assert state_mod.is_doctor_ok() is True


def test_run_doctor_gate_skips_if_flag_exists(tmp_path: Path) -> None:
    """run_doctor_gate returns True without calling run_doctor if flag already exists."""
    # Create the flag manually so is_doctor_ok() returns True
    (tmp_path / "doctor_ok").touch()

    # Patch hq.doctor.run_doctor to detect if it's called (run_doctor is imported inside fn)
    with patch("hq.doctor.run_doctor") as mock_run:
        result = state_mod.run_doctor_gate()
        # Short-circuit must have happened — run_doctor should not be called
        mock_run.assert_not_called()

    assert result is True


def test_run_doctor_gate_runs_and_marks_on_success(tmp_path: Path) -> None:
    """run_doctor_gate runs doctor, marks flag, and returns True when all checks pass."""
    ok_check = MagicMock(ok=True)
    with patch("hq.doctor.run_doctor", return_value=[ok_check, ok_check]) as mock_run:
        result = state_mod.run_doctor_gate()

    assert result is True
    assert (tmp_path / "doctor_ok").exists(), "doctor_ok flag should be created on success"
    mock_run.assert_called_once()


def test_run_doctor_gate_fails_without_creating_flag(tmp_path: Path) -> None:
    """run_doctor_gate returns False and does NOT create flag if a check fails."""
    fail_check = MagicMock(ok=False)
    ok_check = MagicMock(ok=True)
    with patch("hq.doctor.run_doctor", return_value=[ok_check, fail_check]):
        result = state_mod.run_doctor_gate()

    assert result is False
    assert not (tmp_path / "doctor_ok").exists(), "doctor_ok flag must NOT be created on failure"
