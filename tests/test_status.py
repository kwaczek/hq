"""Tests for the status polling engine: AgentStatus, BADGE, StatusPoller, cross-profile scanning."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from hq.status import (
    BADGE,
    CODEX_BADGE,
    EVENTS_DIR,
    KNOWN_AGENT_BINARIES,
    AgentStatus,
    StatusPoller,
    _EVENT_TO_STATUS,
    _STATUS_HOOK_EVENTS,
    _find_agent_child,
    _install_bundled_hook,
    ensure_status_hooks,
    get_other_profile_summaries,
)


# ---------------------------------------------------------------------------
# AgentStatus enum
# ---------------------------------------------------------------------------


def test_agent_status_has_five_members() -> None:
    """AgentStatus enum has exactly 5 members: WORKING, WAITING, IDLE, OFFLINE, ERRORED."""
    members = {s.name for s in AgentStatus}
    assert members == {"WORKING", "WAITING", "IDLE", "OFFLINE", "ERRORED"}
    assert len(list(AgentStatus)) == 5


def test_agent_status_values() -> None:
    """AgentStatus members have correct string values."""
    assert AgentStatus.WORKING.value == "working"
    assert AgentStatus.WAITING.value == "waiting"
    assert AgentStatus.IDLE.value == "idle"
    assert AgentStatus.OFFLINE.value == "offline"
    assert AgentStatus.ERRORED.value == "errored"


# ---------------------------------------------------------------------------
# BADGE dict
# ---------------------------------------------------------------------------


def test_badge_has_entries_for_all_statuses() -> None:
    """BADGE dict has entries for all 4 AgentStatus values."""
    assert set(BADGE.keys()) == set(AgentStatus)


def test_badge_working_markup() -> None:
    assert BADGE[AgentStatus.WORKING] == "[green]●[/green]"


def test_badge_waiting_markup() -> None:
    assert BADGE[AgentStatus.WAITING] == "[blue]?[/blue]"


def test_badge_idle_markup() -> None:
    assert BADGE[AgentStatus.IDLE] == "[yellow]○[/yellow]"


def test_badge_errored_markup() -> None:
    assert BADGE[AgentStatus.ERRORED] == "[red]✘[/red]"


def test_badge_offline_markup() -> None:
    assert BADGE[AgentStatus.OFFLINE] == "[dim]◌[/dim]"


def test_codex_badge_is_distinct() -> None:
    """CODEX_BADGE is a magenta diamond, distinct from all Claude status badges."""
    assert CODEX_BADGE == "[magenta]◆[/magenta]"
    assert CODEX_BADGE not in BADGE.values()


# ---------------------------------------------------------------------------
# _EVENT_TO_STATUS dict
# ---------------------------------------------------------------------------


def test_event_to_status_user_prompt_submit() -> None:
    assert _EVENT_TO_STATUS["UserPromptSubmit"] == AgentStatus.WORKING


def test_event_to_status_stop() -> None:
    assert _EVENT_TO_STATUS["Stop"] == AgentStatus.IDLE


def test_event_to_status_session_end() -> None:
    assert _EVENT_TO_STATUS["SessionEnd"] == AgentStatus.OFFLINE


def test_event_to_status_permission_request_maps_to_waiting() -> None:
    """PermissionRequest event maps to WAITING status."""
    assert _EVENT_TO_STATUS["PermissionRequest"] == AgentStatus.WAITING


def test_event_to_status_unknown_event_defaults_to_working() -> None:
    """Unknown events (e.g. SubagentStart) fall through to WORKING."""
    assert _EVENT_TO_STATUS.get("SubagentStart", AgentStatus.WORKING) == AgentStatus.WORKING
    assert _EVENT_TO_STATUS.get("PostToolUseFailure", AgentStatus.WORKING) == AgentStatus.WORKING


def test_event_to_status_session_start_maps_to_idle() -> None:
    """SessionStart event maps to IDLE status (new session, agent at prompt)."""
    assert _EVENT_TO_STATUS["SessionStart"] == AgentStatus.IDLE


def test_event_to_status_has_exactly_six_keys() -> None:
    """_EVENT_TO_STATUS maps the 6 known events (added Notification for real permission prompts)."""
    assert set(_EVENT_TO_STATUS.keys()) == {
        "SessionStart", "UserPromptSubmit", "PermissionRequest", "Notification", "Stop", "SessionEnd"
    }


def test_event_to_status_notification_maps_to_waiting() -> None:
    """Notification event maps to WAITING status (Claude Code's actual permission prompt event)."""
    assert _EVENT_TO_STATUS["Notification"] == AgentStatus.WAITING


def test_notification_registered_as_hook_event() -> None:
    """Notification must be in _STATUS_HOOK_EVENTS so the hook captures it."""
    assert "Notification" in _STATUS_HOOK_EVENTS


def test_read_status_returns_waiting_for_notification_event(tmp_path: Path) -> None:
    """_read_status() returns WAITING for event 'Notification' when PID is alive."""
    pid = 12345
    event_file = tmp_path / f"{pid}.json"
    event_file.write_text(json.dumps({"event": "Notification"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=True):
        result = poller._read_status(pid)
    assert result == AgentStatus.WAITING


def test_read_status_clears_waiting_on_post_tool_use(tmp_path: Path) -> None:
    """After a Notification event, PostToolUse overwrites the file and clears waiting to WORKING."""
    pid = 12345
    event_file = tmp_path / f"{pid}.json"
    # First: Notification puts the agent in WAITING
    event_file.write_text(json.dumps({"event": "Notification"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=True):
        assert poller._read_status(pid) == AgentStatus.WAITING

    # Then: PostToolUse overwrites and clears waiting
    event_file.write_text(json.dumps({"event": "PostToolUse"}))
    with patch("psutil.pid_exists", return_value=True):
        result = poller._read_status(pid)
    assert result == AgentStatus.WORKING


# ---------------------------------------------------------------------------
# EVENTS_DIR constant
# ---------------------------------------------------------------------------


def test_events_dir_constant() -> None:
    """EVENTS_DIR points to ~/.claude-control/events/."""
    assert EVENTS_DIR == Path.home() / ".claude-control" / "events"


def test_known_agent_binaries_contains_claude_and_codex() -> None:
    """KNOWN_AGENT_BINARIES includes both 'claude' and 'codex'."""
    assert "claude" in KNOWN_AGENT_BINARIES
    assert "codex" in KNOWN_AGENT_BINARIES


# ---------------------------------------------------------------------------
# StatusPoller.cleanup_stale()
# ---------------------------------------------------------------------------


def test_cleanup_stale_removes_dead_pid_file(tmp_path: Path) -> None:
    """cleanup_stale() removes event files where PID no longer exists."""
    dead_pid = 99999
    event_file = tmp_path / f"{dead_pid}.json"
    event_file.write_text(json.dumps({"event": "Stop"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=False):
        poller.cleanup_stale()

    assert not event_file.exists(), "File for dead PID should be removed"


def test_cleanup_stale_keeps_alive_pid_file(tmp_path: Path) -> None:
    """cleanup_stale() keeps event files where PID is alive."""
    alive_pid = 12345
    event_file = tmp_path / f"{alive_pid}.json"
    event_file.write_text(json.dumps({"event": "Stop"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=True):
        poller.cleanup_stale()

    assert event_file.exists(), "File for alive PID should be kept"


def test_cleanup_stale_skips_non_integer_filenames(tmp_path: Path) -> None:
    """cleanup_stale() skips files with non-integer stems (e.g., 'notes.json')."""
    notes_file = tmp_path / "notes.json"
    notes_file.write_text("{}")

    poller = StatusPoller(events_dir=tmp_path)
    # psutil.pid_exists should never be called for non-integer filenames
    with patch("psutil.pid_exists") as mock_pid:
        poller.cleanup_stale()
        mock_pid.assert_not_called()

    assert notes_file.exists(), "Non-integer filename should not be deleted"


def test_cleanup_stale_handles_missing_events_dir() -> None:
    """cleanup_stale() should not crash if events dir doesn't exist."""
    poller = StatusPoller(events_dir=Path("/nonexistent/path/that/does/not/exist"))
    poller.cleanup_stale()  # Should not raise


# ---------------------------------------------------------------------------
# StatusPoller._read_status()
# ---------------------------------------------------------------------------


def test_read_status_returns_idle_when_no_event_file_but_pid_alive(tmp_path: Path) -> None:
    """_read_status() returns IDLE when event file missing but PID is alive (new session)."""
    alive_pid = 12345
    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=True):
        result = poller._read_status(alive_pid)
    assert result == AgentStatus.IDLE


def test_read_status_returns_errored_when_pid_dead_and_last_event_is_stop(tmp_path: Path) -> None:
    """_read_status() returns ERRORED when PID dead and last event is Stop."""
    dead_pid = 99999
    event_file = tmp_path / f"{dead_pid}.json"
    event_file.write_text(json.dumps({"event": "Stop"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=False):
        result = poller._read_status(dead_pid)
    assert result == AgentStatus.ERRORED


def test_read_status_returns_offline_when_pid_dead_and_last_event_is_session_end(tmp_path: Path) -> None:
    """_read_status() returns OFFLINE when PID dead and last event is SessionEnd."""
    dead_pid = 99999
    event_file = tmp_path / f"{dead_pid}.json"
    event_file.write_text(json.dumps({"event": "SessionEnd"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=False):
        result = poller._read_status(dead_pid)
    assert result == AgentStatus.OFFLINE


def test_read_status_returns_working_for_user_prompt_submit_event(tmp_path: Path) -> None:
    """_read_status() returns WORKING for known event 'UserPromptSubmit'."""
    pid = 12345
    event_file = tmp_path / f"{pid}.json"
    event_file.write_text(json.dumps({"event": "UserPromptSubmit"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=True):
        result = poller._read_status(pid)
    assert result == AgentStatus.WORKING


def test_read_status_returns_waiting_for_permission_request_event(tmp_path: Path) -> None:
    """_read_status() returns WAITING for known event 'PermissionRequest' when PID is alive."""
    pid = 12345
    event_file = tmp_path / f"{pid}.json"
    event_file.write_text(json.dumps({"event": "PermissionRequest"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=True):
        result = poller._read_status(pid)
    assert result == AgentStatus.WAITING


def test_read_status_returns_idle_for_stop_event_alive_pid(tmp_path: Path) -> None:
    """_read_status() returns IDLE for known event 'Stop' when PID is alive."""
    pid = 12345
    event_file = tmp_path / f"{pid}.json"
    event_file.write_text(json.dumps({"event": "Stop"}))

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=True):
        result = poller._read_status(pid)
    assert result == AgentStatus.IDLE


def test_read_status_handles_malformed_json(tmp_path: Path) -> None:
    """_read_status() returns WORKING on malformed event file (T-04-01: Tampering)."""
    pid = 12345
    event_file = tmp_path / f"{pid}.json"
    event_file.write_text("not valid json {{{")

    poller = StatusPoller(events_dir=tmp_path)
    with patch("psutil.pid_exists", return_value=True):
        result = poller._read_status(pid)
    assert result == AgentStatus.WORKING


# ---------------------------------------------------------------------------
# StatusPoller.poll()
# ---------------------------------------------------------------------------


def test_poll_returns_offline_when_no_claude_pid_found(tmp_path: Path) -> None:
    """poll() returns OFFLINE for windows where no Claude PID is found."""
    poller = StatusPoller(events_dir=tmp_path)
    active_windows = {"my-app:abc123": "my-app"}

    with patch.object(poller, "_resolve_claude_pid", return_value=None):
        result = poller.poll(active_windows, tmux_session=None)

    assert result["my-app:abc123"] == AgentStatus.OFFLINE


def test_poll_returns_status_when_claude_pid_found(tmp_path: Path) -> None:
    """poll() returns correct status when Claude PID is found and event file exists."""
    pid = 12345
    event_file = tmp_path / f"{pid}.json"
    event_file.write_text(json.dumps({"event": "UserPromptSubmit"}))

    poller = StatusPoller(events_dir=tmp_path)
    active_windows = {"my-app:abc123": "my-app"}

    with patch.object(poller, "_resolve_claude_pid", return_value=pid):
        with patch("psutil.pid_exists", return_value=True):
            result = poller.poll(active_windows, tmux_session=None)

    assert result["my-app:abc123"] == AgentStatus.WORKING


def test_poll_returns_empty_for_empty_active_windows(tmp_path: Path) -> None:
    """poll() returns empty dict for empty active_windows."""
    poller = StatusPoller(events_dir=tmp_path)
    result = poller.poll({}, tmux_session=None)
    assert result == {}


# ---------------------------------------------------------------------------
# StatusPoller._pid_cache eviction
# ---------------------------------------------------------------------------


def test_pid_cache_evicts_dead_pids(tmp_path: Path) -> None:
    """_pid_cache evicts entries for dead PIDs."""
    poller = StatusPoller(events_dir=tmp_path)
    poller._pid_cache["my-app:abc123"] = 99999  # cache a PID

    # Simulate pid_exists returning False (dead PID)
    with patch("psutil.pid_exists", return_value=False):
        result = poller._resolve_claude_pid("my-app:abc123", tmux_session=None)

    # Cache should be cleared for this window
    assert "my-app:abc123" not in poller._pid_cache


# ---------------------------------------------------------------------------
# get_other_profile_summaries()
# ---------------------------------------------------------------------------


def test_get_other_profile_summaries_returns_empty_on_exception() -> None:
    """get_other_profile_summaries() returns empty list on libtmux exception."""
    with patch("libtmux.Server", side_effect=Exception("tmux not available")):
        result = get_other_profile_summaries("PERSONAL")
    assert result == []


def test_get_other_profile_summaries_excludes_own_profile() -> None:
    """get_other_profile_summaries() excludes own profile (case-insensitive)."""
    mock_server = MagicMock()
    mock_session = MagicMock()
    mock_session.session_name = "hq-PERSONAL"
    mock_server.sessions = [mock_session]

    with patch("libtmux.Server", return_value=mock_server):
        result = get_other_profile_summaries("PERSONAL")

    assert result == []


def test_get_other_profile_summaries_excludes_own_profile_case_insensitive() -> None:
    """get_other_profile_summaries() excludes own profile case-insensitively."""
    mock_server = MagicMock()
    mock_session = MagicMock()
    mock_session.session_name = "hq-personal"
    mock_server.sessions = [mock_session]

    with patch("libtmux.Server", return_value=mock_server):
        result = get_other_profile_summaries("PERSONAL")

    assert result == []


# ---------------------------------------------------------------------------
# ensure_status_hooks()
# ---------------------------------------------------------------------------


def test_ensure_status_hooks_adds_missing_hooks(tmp_path: Path) -> None:
    """ensure_status_hooks() adds hook entries for all required event types."""
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({"hooks": {}}))
    hook_script = tmp_path / "status-hook.sh"
    hook_script.write_text("#!/bin/bash\n")

    with patch("hq.status.CLAUDE_SETTINGS", settings_file), \
         patch("hq.status.HOOK_SCRIPT", hook_script):
        ensure_status_hooks()

    data = json.loads(settings_file.read_text())
    for event_type in _STATUS_HOOK_EVENTS:
        assert event_type in data["hooks"], f"Missing hook for {event_type}"
        commands = [h["command"] for entry in data["hooks"][event_type] for h in entry.get("hooks", [])]
        assert any(str(hook_script) in c for c in commands), f"Hook command not found for {event_type}"


def test_ensure_status_hooks_preserves_existing_hooks(tmp_path: Path) -> None:
    """ensure_status_hooks() does not duplicate or remove existing hooks."""
    existing_hook = {
        "matcher": "*",
        "hooks": [{"type": "command", "command": "bash /some/other/hook.sh"}]
    }
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({"hooks": {"SessionStart": [existing_hook]}}))
    hook_script = tmp_path / "status-hook.sh"
    hook_script.write_text("#!/bin/bash\n")

    with patch("hq.status.CLAUDE_SETTINGS", settings_file), \
         patch("hq.status.HOOK_SCRIPT", hook_script):
        ensure_status_hooks()

    data = json.loads(settings_file.read_text())
    # Original hook preserved + new status hook added
    assert len(data["hooks"]["SessionStart"]) == 2
    commands = [h["command"] for entry in data["hooks"]["SessionStart"] for h in entry.get("hooks", [])]
    assert "bash /some/other/hook.sh" in commands


def test_ensure_status_hooks_skips_if_already_registered(tmp_path: Path) -> None:
    """ensure_status_hooks() is idempotent — does not duplicate entries."""
    hook_script = tmp_path / "status-hook.sh"
    hook_script.write_text("#!/bin/bash\n")
    hook_command = f"bash {hook_script}"
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({
        "hooks": {
            "SessionStart": [{"hooks": [{"type": "command", "command": hook_command}]}],
        }
    }))

    with patch("hq.status.CLAUDE_SETTINGS", settings_file), \
         patch("hq.status.HOOK_SCRIPT", hook_script):
        ensure_status_hooks()

    data = json.loads(settings_file.read_text())
    # SessionStart should still have exactly 1 entry (not duplicated)
    assert len(data["hooks"]["SessionStart"]) == 1


def test_ensure_status_hooks_creates_hooks_key_if_missing(tmp_path: Path) -> None:
    """ensure_status_hooks() creates 'hooks' key if settings has none."""
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({"env": {}}))
    hook_script = tmp_path / "status-hook.sh"
    hook_script.write_text("#!/bin/bash\n")

    with patch("hq.status.CLAUDE_SETTINGS", settings_file), \
         patch("hq.status.HOOK_SCRIPT", hook_script):
        ensure_status_hooks()

    data = json.loads(settings_file.read_text())
    assert "hooks" in data
    assert len(data["hooks"]) == len(_STATUS_HOOK_EVENTS)


def test_ensure_status_hooks_noop_if_hook_script_missing_and_install_fails(tmp_path: Path) -> None:
    """ensure_status_hooks() does nothing if hook is missing AND bundled install fails."""
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({}))
    missing_script = tmp_path / "nonexistent.sh"

    with patch("hq.status.CLAUDE_SETTINGS", settings_file), \
         patch("hq.status.HOOK_SCRIPT", missing_script), \
         patch("hq.status._install_bundled_hook", return_value=False):
        ensure_status_hooks()

    # Settings should be untouched when install fails and script is still missing
    data = json.loads(settings_file.read_text())
    assert "hooks" not in data


# ---------------------------------------------------------------------------
# _install_bundled_hook()
# ---------------------------------------------------------------------------


def test_install_bundled_hook_creates_script(tmp_path: Path) -> None:
    """_install_bundled_hook() copies the bundled script, makes it executable."""
    import os

    dest = tmp_path / "hooks" / "status-hook.sh"
    with patch("hq.status.HOOK_SCRIPT", dest):
        result = _install_bundled_hook()

    assert result is True, "Expected _install_bundled_hook() to return True"
    assert dest.exists(), "Hook script should be created"
    assert os.access(dest, os.X_OK), "Hook script should be executable"
    assert "hook_event_name" in dest.read_text(), "Hook script should contain hook_event_name"


def test_ensure_status_hooks_installs_bundled_when_missing(tmp_path: Path) -> None:
    """ensure_status_hooks() installs the bundled hook and registers Notification when script is missing."""
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(json.dumps({}))
    missing_script = tmp_path / "hooks" / "status-hook.sh"

    with patch("hq.status.CLAUDE_SETTINGS", settings_file), \
         patch("hq.status.HOOK_SCRIPT", missing_script):
        ensure_status_hooks()

    assert missing_script.exists(), "Bundled hook script should be installed"
    data = json.loads(settings_file.read_text())
    assert "hooks" in data, "hooks key should be written to settings"
    assert "Notification" in data["hooks"], "Notification event should be registered"
