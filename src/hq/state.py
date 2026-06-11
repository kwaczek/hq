"""State management: PID files for single-instance detection and doctor gate flag."""

from __future__ import annotations

import os
from pathlib import Path


def get_state_dir() -> Path:
    """Return ~/.local/share/hq/ (XDG data home)."""
    from xdg_base_dirs import xdg_data_home

    d = xdg_data_home() / "hq"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# PID file management (single-instance detection, D-09)
# ---------------------------------------------------------------------------


def write_pid(profile_name: str, pid: int | None = None) -> Path:
    """Write current PID to ~/.local/share/hq/{PROFILE}.pid."""
    state_path = get_state_dir() / f"{profile_name.upper()}.pid"
    state_path.write_text(str(pid if pid is not None else os.getpid()))
    return state_path


def read_pid(profile_name: str) -> int | None:
    """Read PID from state file. Returns None if file missing or invalid."""
    state_path = get_state_dir() / f"{profile_name.upper()}.pid"
    if not state_path.exists():
        return None
    try:
        return int(state_path.read_text().strip())
    except (ValueError, OSError):
        return None


def clear_pid(profile_name: str) -> None:
    """Remove PID file for profile."""
    state_path = get_state_dir() / f"{profile_name.upper()}.pid"
    state_path.unlink(missing_ok=True)


def is_instance_running(profile_name: str) -> bool:
    """Check if an hq sidebar process for this profile is still running.

    Validates the PID via psutil cmdline to distinguish live sidebar processes
    from stale PID files and unrelated processes that have reused the PID.

    For normal profiles, requires both "_sidebar" and the profile name in the
    cmdline.  For the multi-mode marker ("__ALL__"), requires "--all" instead.
    """
    import psutil

    pid = read_pid(profile_name)
    if pid is None:
        return False
    try:
        proc = psutil.Process(pid)
        cmdline = proc.cmdline()
    except psutil.NoSuchProcess:
        return False
    except psutil.AccessDenied:
        # Cannot inspect — assume not ours, do not block launch
        return False

    # Require the process to be a live hq _sidebar invocation
    cmdline_str = " ".join(cmdline)
    if "_sidebar" not in cmdline_str:
        return False

    # Profile-specific token check (case-insensitive for normal profiles)
    if profile_name.upper() == "__ALL__":
        return "--all" in cmdline_str
    return profile_name.lower() in cmdline_str.lower()


# ---------------------------------------------------------------------------
# Doctor gate (D-10): first-launch flag to skip repeated doctor checks
# ---------------------------------------------------------------------------


def is_doctor_ok() -> bool:
    """Check if doctor checks have passed previously."""
    flag = get_state_dir() / "doctor_ok"
    return flag.exists()


def mark_doctor_ok() -> None:
    """Mark doctor checks as passed."""
    flag = get_state_dir() / "doctor_ok"
    flag.touch()


def run_doctor_gate() -> bool:
    """Run doctor checks if not previously passed. Returns True if OK.

    If checks already passed (doctor_ok flag exists), skip and return True.
    Otherwise run doctor, and if all pass, create flag. If any fail, return False.
    """
    if is_doctor_ok():
        return True
    from hq.doctor import run_doctor

    checks = run_doctor()
    if all(c.ok for c in checks):
        mark_doctor_ok()
        return True
    return False
