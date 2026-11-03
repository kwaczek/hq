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
    LazyPpidMap,
    ShellAgentCache,
    _descendant_pids,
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


def _mock_tmux_server(lines: list[str]) -> MagicMock:
    """Server whose ``cmd('list-panes', ...)`` returns the given stdout lines."""
    server = MagicMock()
    server.cmd.return_value.stdout = lines
    return server


def test_get_other_profile_summaries_excludes_own_profile() -> None:
    """get_other_profile_summaries() excludes own profile (case-insensitive)."""
    server = _mock_tmux_server(["hq-PERSONAL\tmy-app:abc\t1\t100"])

    with patch("libtmux.Server", return_value=server), \
            patch("hq.status._find_agent_child") as find:
        result = get_other_profile_summaries("PERSONAL", ShellAgentCache())

    assert result == []
    find.assert_not_called()


def test_get_other_profile_summaries_excludes_own_profile_case_insensitive() -> None:
    """get_other_profile_summaries() excludes own profile case-insensitively."""
    server = _mock_tmux_server(["hq-personal\tmy-app:abc\t1\t100"])

    with patch("libtmux.Server", return_value=server):
        result = get_other_profile_summaries("PERSONAL", ShellAgentCache())

    assert result == []


def test_get_other_profile_summaries_counts_other_profile(tmp_path: Path) -> None:
    """Counts agent statuses of the other profile from one list-panes call.

    Skips the __hq_welcome__ sentinel, inactive panes, non-hq sessions,
    --PROJECT-- views and windows without an agent.
    """
    server = _mock_tmux_server([
        "hq-WORK\t__hq_welcome__\t1\t10",
        "hq-WORK\tapi:aaa\t1\t11",       # agent 111 -> WORKING
        "hq-WORK\tweb:bbb\t1\t12",       # agent 112 -> IDLE
        "hq-WORK\tweb:bbb\t0\t13",       # inactive pane, ignored
        "hq-WORK\tshell:ccc\t1\t14",     # plain shell, no agent
        "hq-WORK--PROJECT--api\tapi:aaa\t1\t11",
        "hq-PERSONAL\tmine:ddd\t1\t15",
        "scratch\tbash\t1\t16",
    ])
    agents = {11: 111, 12: 112}
    (tmp_path / "111.json").write_text(json.dumps({"event": "UserPromptSubmit"}))
    (tmp_path / "112.json").write_text(json.dumps({"event": "Stop"}))

    with patch("libtmux.Server", return_value=server), \
            patch("hq.status.EVENTS_DIR", tmp_path), \
            patch("hq.status._build_ppid_map", return_value={}), \
            patch("hq.status._find_agent_child", side_effect=lambda pid, m=None: agents.get(pid)) as find, \
            patch("psutil.pid_exists", return_value=True):
        result = get_other_profile_summaries("PERSONAL", ShellAgentCache())

    assert [r["name"] for r in result] == ["WORK"]
    counts = result[0]["counts"]
    assert counts[AgentStatus.WORKING] == 1
    assert counts[AgentStatus.IDLE] == 1
    assert counts[AgentStatus.WAITING] == 0
    assert sorted(c.args[0] for c in find.call_args_list) == [11, 12, 14]
    assert server.cmd.call_count == 1


def test_get_other_profile_summaries_second_call_does_not_rescan(tmp_path: Path) -> None:
    """Second poll cycle: cached agents and negative entries mean zero tree walks."""
    server = _mock_tmux_server([
        "hq-WORK\tapi:aaa\t1\t11",
        "hq-WORK\tshell:ccc\t1\t14",
    ])
    (tmp_path / "111.json").write_text(json.dumps({"event": "Stop"}))
    cache = ShellAgentCache()

    with patch("libtmux.Server", return_value=server), \
            patch("hq.status.EVENTS_DIR", tmp_path), \
            patch("hq.status._build_ppid_map", return_value={}) as build, \
            patch("hq.status._find_agent_child", side_effect=lambda pid, m=None: {11: 111}.get(pid)) as find, \
            patch("psutil.pid_exists", return_value=True):
        first = get_other_profile_summaries("PERSONAL", cache)
        assert find.call_count == 2
        assert build.call_count == 1  # one snapshot shared by both lookups
        second = get_other_profile_summaries("PERSONAL", cache)

    assert find.call_count == 2  # no new scans
    assert build.call_count == 1
    assert first == second
    assert second[0]["counts"][AgentStatus.IDLE] == 1


def test_get_other_profile_summaries_skips_malformed_lines() -> None:
    """Lines with the wrong field count or non-numeric PIDs are ignored."""
    server = _mock_tmux_server([
        "garbage",
        "hq-WORK\tapi:aaa\t1\tnot-a-pid",
        "hq-WORK\tweb:bbb\t1",
        "hq-WORK\tok:eee\t1\t14",
    ])
    with patch("libtmux.Server", return_value=server), \
            patch("hq.status._build_ppid_map", return_value={}), \
            patch("hq.status._find_agent_child", return_value=None) as find:
        result = get_other_profile_summaries("PERSONAL", ShellAgentCache())

    assert result == [{"name": "WORK", "counts": {s: 0 for s in AgentStatus}}]
    assert [c.args[0] for c in find.call_args_list] == [14]


# ---------------------------------------------------------------------------
# Process-tree helpers: _descendant_pids, _find_agent_child, LazyPpidMap
# ---------------------------------------------------------------------------

#   1 (launchd)
#   └─ 10 (tmux server)
#      ├─ 20 (shell A) ─ 30 (claude) ─ 40 (helper)
#      └─ 21 (shell B)
_PPID_MAP = {10: 1, 20: 10, 21: 10, 30: 20, 40: 30, 99: 1}


def test_descendant_pids_walks_whole_subtree_breadth_first() -> None:
    assert _descendant_pids(20, _PPID_MAP) == [30, 40]
    assert _descendant_pids(10, _PPID_MAP) == [20, 21, 30, 40]


def test_descendant_pids_empty_for_leaf_or_unknown() -> None:
    assert _descendant_pids(21, _PPID_MAP) == []
    assert _descendant_pids(12345, _PPID_MAP) == []


def _fake_process_factory(cmdlines: dict[int, list[str]]):
    def factory(pid: int) -> MagicMock:
        if pid not in cmdlines:
            raise psutil_mod.NoSuchProcess(pid)
        proc = MagicMock()
        proc.pid = pid
        proc.cmdline.return_value = cmdlines[pid]
        return proc
    return factory


import psutil as psutil_mod  # noqa: E402


def test_find_agent_child_with_ppid_map_does_not_scan() -> None:
    """With a ppid map, the agent is found from the map; children() is never called."""
    cmdlines = {30: ["node", "/usr/local/bin/claude"], 40: ["sh", "-c", "sleep 1"]}
    with patch("hq.status.psutil.Process", side_effect=_fake_process_factory(cmdlines)) as proc:
        assert _find_agent_child(20, _PPID_MAP) == 30
        assert _find_agent_child(21, _PPID_MAP) is None
    for call in proc.return_value.method_calls:
        assert call[0] != "children"


def test_find_agent_child_with_ppid_map_unknown_shell_returns_none() -> None:
    """A shell PID missing from the snapshot returns None without touching psutil."""
    with patch("hq.status.psutil.Process") as proc:
        assert _find_agent_child(555, _PPID_MAP) is None
    proc.assert_not_called()


def test_find_agent_child_with_ppid_map_skips_vanished_processes() -> None:
    """A descendant that exits mid-walk is skipped, the walk continues."""
    cmdlines = {40: ["codex"]}  # 30 vanished
    with patch("hq.status.psutil.Process", side_effect=_fake_process_factory(cmdlines)):
        assert _find_agent_child(20, _PPID_MAP) == 40


def test_find_agent_child_without_map_falls_back_to_children() -> None:
    """Legacy path (no map): psutil.Process(shell).children(recursive=True)."""
    child = MagicMock(pid=30)
    child.cmdline.return_value = ["claude"]
    proc = MagicMock()
    proc.children.return_value = [child]
    with patch("hq.status.psutil.Process", return_value=proc):
        assert _find_agent_child(20) == 30
    proc.children.assert_called_once_with(recursive=True)


def test_lazy_ppid_map_builds_once_and_only_on_demand() -> None:
    with patch("hq.status._build_ppid_map", return_value={1: 0}) as build:
        lazy = LazyPpidMap()
        build.assert_not_called()
        assert lazy() == {1: 0}
        assert lazy() == {1: 0}
    assert build.call_count == 1


def test_lazy_ppid_map_caches_failure_too() -> None:
    """If the snapshot cannot be built, don't retry within the same cycle."""
    with patch("hq.status._build_ppid_map", return_value=None) as build:
        lazy = LazyPpidMap()
        assert lazy() is None
        assert lazy() is None
    assert build.call_count == 1


# ---------------------------------------------------------------------------
# ShellAgentCache
# ---------------------------------------------------------------------------


def test_shell_agent_cache_positive_hit_only_checks_pid_exists() -> None:
    cache = ShellAgentCache()
    with patch("hq.status._find_agent_child", return_value=30) as find, \
            patch("psutil.pid_exists", return_value=True):
        assert cache.resolve(20) == 30
        assert cache.resolve(20) == 30
        assert cache.resolve(20) == 30
    assert find.call_count == 1


def test_shell_agent_cache_evicts_dead_agent_and_rescans() -> None:
    cache = ShellAgentCache()
    with patch("hq.status._find_agent_child", side_effect=[30, 31]) as find, \
            patch("psutil.pid_exists", side_effect=[False]):
        assert cache.resolve(20) == 30
        assert cache.resolve(20) == 31  # old agent gone -> rescan finds the new one
    assert find.call_count == 2


def test_shell_agent_cache_negative_entry_blocks_rescan_until_ttl() -> None:
    cache = ShellAgentCache(negative_ttl=30.0)
    clock = [1000.0]
    with patch("hq.status.time.monotonic", side_effect=lambda: clock[0]), \
            patch("hq.status._find_agent_child", side_effect=[None, None, 30]) as find:
        assert cache.resolve(20) is None
        clock[0] += 2
        assert cache.resolve(20) is None  # served from negative cache
        assert find.call_count == 1
        clock[0] += 29  # 31 s after the miss -> expired
        assert cache.resolve(20) is None
        assert find.call_count == 2
        clock[0] += 31
        assert cache.resolve(20) == 30
    assert find.call_count == 3


def test_shell_agent_cache_passes_shared_map_to_finder() -> None:
    cache = ShellAgentCache()
    snapshot = {20: 10}
    with patch("hq.status._find_agent_child", return_value=None) as find:
        cache.resolve(20, lambda: snapshot)
    find.assert_called_once_with(20, snapshot)


def test_shell_agent_cache_retain_drops_gone_shells() -> None:
    cache = ShellAgentCache()
    with patch("hq.status._find_agent_child", side_effect=[30, None]), \
            patch("psutil.pid_exists", return_value=True):
        cache.resolve(20)
        cache.resolve(21)
    cache.retain({21})
    assert 20 not in cache._agent_by_shell
    assert 21 in cache._no_agent_until
    cache.retain(set())
    assert cache._agent_by_shell == {} and cache._no_agent_until == {}


# ---------------------------------------------------------------------------
# StatusPoller shares one ppid snapshot per poll()
# ---------------------------------------------------------------------------


def _mock_tmux_session(windows: dict[str, str]) -> MagicMock:
    wins = []
    for name, pid in windows.items():
        win = MagicMock()
        win.window_name = name
        win.active_pane.pane_pid = pid
        wins.append(win)
    session = MagicMock()
    session.windows = wins
    return session


def test_poll_builds_ppid_map_once_for_all_uncached_windows(tmp_path: Path) -> None:
    poller = StatusPoller(events_dir=tmp_path)
    session = _mock_tmux_session({"a:1": "11", "b:2": "12", "c:3": "13"})
    snapshot = {11: 1, 12: 1, 13: 1}
    with patch("hq.status._build_ppid_map", return_value=snapshot) as build, \
            patch("hq.status._find_agent_child", side_effect=lambda pid, m=None: {11: 111}.get(pid)) as find, \
            patch("psutil.pid_exists", return_value=True):
        result = poller.poll({"a:1": "a", "b:2": "b", "c:3": "c"}, session)

    assert build.call_count == 1
    assert all(call.args[1] is snapshot for call in find.call_args_list)
    assert result["a:1"] == AgentStatus.IDLE  # agent found, no event file yet
    assert result["b:2"] == AgentStatus.OFFLINE
    assert poller._pid_cache == {"a:1": 111}


def test_poll_does_not_build_ppid_map_when_all_windows_cached(tmp_path: Path) -> None:
    poller = StatusPoller(events_dir=tmp_path)
    poller._pid_cache = {"a:1": 111}
    with patch("hq.status._build_ppid_map") as build, \
            patch("psutil.pid_exists", return_value=True):
        poller.poll({"a:1": "a"}, _mock_tmux_session({"a:1": "11"}))
    build.assert_not_called()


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
