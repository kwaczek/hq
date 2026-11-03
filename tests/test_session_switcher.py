"""Session search and switching without a live terminal or tmux server."""

import io
from unittest.mock import MagicMock, patch

import pytest
import readchar
from pydantic import ValidationError
from rich.console import Console

from hq.models import HQConfig, Profile, Project
from hq.sidebar import (
    SidebarMode,
    SidebarState,
    _SessionSwitcher,
    _set_active_tmux_window,
    _switcher_results,
    handle_key,
)


@pytest.fixture
def profile():
    return Profile(
        name="test",
        root="/tmp",
        color="blue",
        projects=[
            Project(name="hq", path="hq"),
            Project(name="backend", path="backend"),
        ],
    )


@pytest.fixture
def state():
    return SidebarState(
        active_windows={"a": "hq", "b": "backend", "c": "hq"},
        session_labels={"a": "Navigation", "b": "Přihlášení", "c": "Queue"},
        active_tmux_window="a",
        recent_windows=["a", "c", "b"],
    )


def test_search_across_projects_and_labels(state):
    state.switch_query = "BACK prihlas"
    assert _switcher_results(state) == ["b"]
    state.switch_query = "hq que"
    assert _switcher_results(state) == ["c"]


def test_recent_order_current_last_and_dead_removed(state):
    assert _switcher_results(state) == ["c", "b", "a"]
    state.dead_since["c"] = 1
    state.recent_windows.insert(0, "removed")
    assert _switcher_results(state) == ["b", "a"]


def test_browsing_and_cancelling_preserve_session_and_history(state, profile):
    history = state.recent_windows.copy()
    handle_key("\x10", state, profile)
    handle_key(readchar.key.DOWN, state, profile)
    for key in "queue":
        handle_key(key, state, profile)
    assert state.switch_query == "queue"  # q must not quit
    with patch("hq.sidebar._focus_right_pane") as focus:
        handle_key(readchar.key.ESC, state, profile)
        focus.assert_called_once()
    assert state.mode == SidebarMode.PROJECT_LIST
    assert state.active_tmux_window == "a"
    assert state.recent_windows == history


def test_confirm_selects_session_updates_cursor_and_history(state, profile):
    tmux = MagicMock()
    win = MagicMock()
    tmux.windows.filter.return_value = [win]
    handle_key("\x10", state, profile)
    handle_key("pri", state, profile)
    with patch("hq.sidebar._focus_right_pane") as focus:
        handle_key("\r", state, profile, tmux)
        focus.assert_called_once()
    tmux.windows.filter.assert_called_once_with(window_name="b")
    tmux.select_window.assert_called_once_with(win.window_id)
    win.select.assert_not_called()
    assert state.active_tmux_window == "b"
    assert state.previous_tmux_window == "a"
    assert state.recent_windows == ["b", "a", "c"]
    assert (state.project_index, state.nav_level, state.session_index) == (1, 1, 0)


def test_failed_switch_does_not_change_active_or_history(state, profile):
    tmux = MagicMock()
    tmux.windows.filter.return_value = []
    handle_key("\x10", state, profile)
    history = state.recent_windows.copy()
    with patch("hq.sidebar._focus_right_pane") as focus:
        handle_key("\r", state, profile, tmux)
        focus.assert_not_called()
    assert state.mode == SidebarMode.SESSION_SWITCHER
    assert state.active_tmux_window == "a"
    assert state.recent_windows == history
    assert state.switch_error


def test_empty_results_and_backspace(state, profile):
    handle_key("\x10", state, profile)
    handle_key("zz", state, profile)
    handle_key(readchar.key.DOWN, state, profile)
    handle_key("\r", state, profile)
    assert state.mode == SidebarMode.SESSION_SWITCHER
    handle_key("\x7f", state, profile)
    assert state.switch_query == "z"
    assert state.switch_index == 0


def test_selection_clamped_when_sessions_disappear(state, profile):
    handle_key("\x10", state, profile)
    state.switch_index = 2
    state.active_windows = {"b": "backend"}
    tmux = MagicMock()
    tmux.windows.filter.return_value = [MagicMock()]
    with patch("hq.sidebar._focus_right_pane"):
        handle_key("\r", state, profile, tmux)
    assert state.active_tmux_window == "b"


def test_viewport_shows_selection_in_small_terminal():
    state = SidebarState(active_windows={str(i): "hq" for i in range(100)}, switch_index=80)
    stream = io.StringIO()
    Console(file=stream, width=40, height=12, force_terminal=False).print(_SessionSwitcher(state))
    output = stream.getvalue()
    assert "hq / 80" in output
    assert "81/100" in output
    assert "hq / 0\n" not in output
    assert len(output.splitlines()) <= 12


def test_markup_is_literal(state):
    state.session_labels["c"] = "[red]literal[/red]"
    stream = io.StringIO()
    Console(file=stream, width=80, height=20).print(_SessionSwitcher(state))
    assert "[red]literal[/red]" in stream.getvalue()


def test_custom_shortcut_and_unchanged_fastjump(state, profile):
    state.switch_key = "C-g"
    handle_key("\x07", state, profile)
    assert state.mode == SidebarMode.SESSION_SWITCHER
    with patch("hq.sidebar._focus_right_pane"):
        handle_key(readchar.key.ESC, state, profile)
    handle_key("f", state, profile)
    assert state.hint_mode


def test_history_tracks_existing_switch_paths(state):
    _set_active_tmux_window(state, "b")
    _set_active_tmux_window(state, "c")
    assert _switcher_results(state) == ["b", "a", "c"]


@pytest.mark.parametrize("key", ["C-f", "C-m", "C-c", "bad; command"])
def test_reserved_or_invalid_shortcuts_rejected(key):
    with pytest.raises(ValidationError):
        HQConfig(session_switch_key=key)


def test_binding_uses_configured_key_without_replacing_fastjump():
    from hq.sidebar import _register_tmux_bindings

    with patch("hq.sidebar.subprocess.run") as run:
        _register_tmux_bindings("hq-TEST", "C-g")
    calls = [call.args[0] for call in run.call_args_list]
    assert [args[3] for args in calls] == ["C-f", "C-]", "C-g"]
    assert "echo p >" in calls[-1][6]
    assert calls[-1][7] == "send-keys C-g"


def test_shortcut_config_round_trip(tmp_path):
    from hq.config import load_config, save_config

    path = tmp_path / "config.yaml"
    save_config(HQConfig(session_switch_key="C-g"), path)
    assert load_config(path).session_switch_key == "C-g"
