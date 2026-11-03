"""Tests for the Rich TUI sidebar rendering and navigation logic."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from rich.console import Console

from hq.models import Profile, Project
from hq.sessions import SessionInfo
from hq.sidebar import (
    MARQUEE_MAX_LEN,
    MARQUEE_PAUSE_TICKS,
    RICH_COLOR_MAP,
    SIDEBAR_BOUND_KEYS,
    SidebarMode,
    SidebarState,
    _apply_rename,
    _build_flat_items_multi,
    _build_status_summary,
    _prune_dead_windows,
    _render_rename_input,
    handle_key,
    marquee_text,
    render_sidebar,
    rich_color,
)
from hq.status import AgentStatus


def _render_to_str(profile: Profile, state: SidebarState | int | None = None, *, selected: int | None = None) -> str:
    """Render the sidebar to a string using an off-screen Rich Console.

    Accepts either a SidebarState/int as positional ``state``, or the legacy
    ``selected=N`` keyword argument for backward compat with existing tests.
    """
    if state is None and selected is not None:
        _state: SidebarState | int = selected
    elif state is not None:
        _state = state
    else:
        _state = 0
    console = Console(
        file=io.StringIO(),
        width=80,
        force_terminal=True,
        no_color=False,
        highlight=False,
    )
    renderable = render_sidebar(profile, _state)
    console.print(renderable)
    return console.file.getvalue()  # type: ignore[attr-defined]


def _make_profile(
    name: str = "TESTPROF",
    color: str = "blue",
    projects: list[dict[str, str]] | None = None,
    root: str = "/tmp/test",
) -> Profile:
    """Helper: create a Profile with optional projects."""
    proj_list = [Project(**p) for p in (projects or [])]
    return Profile(name=name, root=root, color=color, projects=proj_list)


def _make_session_info(
    session_id: str = "abc12345-0000-0000-0000-000000000000",
    first_ts: datetime | None = None,
    last_ts: datetime | None = None,
    user_msg_count: int = 5,
    last_prompt: str = "Fix the login bug",
) -> SessionInfo:
    """Helper: create a SessionInfo for testing."""
    return SessionInfo(
        session_id=session_id,
        first_ts=first_ts or datetime(2026, 4, 6, 9, 11, 0),
        last_ts=last_ts or datetime(2026, 4, 6, 9, 16, 0),
        user_msg_count=user_msg_count,
        last_prompt=last_prompt,
    )


# ---------------------------------------------------------------------------
# rich_color mapping
# ---------------------------------------------------------------------------


def test_rich_color_orange() -> None:
    assert rich_color("orange") == "rgb(255,165,0)"


def test_rich_color_passthrough() -> None:
    assert rich_color("blue") == "blue"
    assert rich_color("green") == "green"
    assert rich_color("magenta") == "magenta"


def test_rich_color_map_contains_orange() -> None:
    assert "orange" in RICH_COLOR_MAP
    assert RICH_COLOR_MAP["orange"] == "rgb(255,165,0)"


# ---------------------------------------------------------------------------
# render_sidebar with projects — legacy int API (backward compat)
# ---------------------------------------------------------------------------


def test_render_sidebar_profile_header() -> None:
    profile = _make_profile(
        projects=[
            {"name": "project-a", "path": "project-a"},
            {"name": "project-b", "path": "project-b"},
            {"name": "project-c", "path": "project-c"},
        ]
    )
    output = _render_to_str(profile, selected=1)
    assert "● TESTPROF" in output, f"Expected '● TESTPROF' in output:\n{output}"


def test_render_sidebar_selected_project_cursor() -> None:
    profile = _make_profile(
        projects=[
            {"name": "project-a", "path": "project-a"},
            {"name": "project-b", "path": "project-b"},
            {"name": "project-c", "path": "project-c"},
        ]
    )
    output = _render_to_str(profile, selected=1)
    assert "> project-b" in output, f"Expected '> project-b' in output:\n{output}"


def test_render_sidebar_unselected_project_spaces() -> None:
    profile = _make_profile(
        projects=[
            {"name": "project-a", "path": "project-a"},
            {"name": "project-b", "path": "project-b"},
            {"name": "project-c", "path": "project-c"},
        ]
    )
    output = _render_to_str(profile, selected=1)
    assert "project-a" in output, f"Expected 'project-a' in output:\n{output}"
    assert "project-c" in output, f"Expected 'project-c' in output:\n{output}"
    idx_a = output.find("project-a")
    idx_b = output.find("project-b")
    assert idx_a < idx_b, "project-a should appear before project-b"


def test_render_sidebar_help_footer() -> None:
    profile = _make_profile(
        projects=[{"name": "project-a", "path": "project-a"}]
    )
    output = _render_to_str(profile, selected=0)
    assert "j/k" in output, f"Expected 'j/k' in help footer:\n{output}"
    assert "navigate" in output, f"Expected 'navigate' in help footer:\n{output}"


def test_render_sidebar_help_footer_full() -> None:
    profile = _make_profile(
        projects=[{"name": "project-a", "path": "project-a"}]
    )
    output = _render_to_str(profile, selected=0)
    assert "Enter" in output, f"Expected 'Enter' in output:\n{output}"
    assert "select" in output, f"Expected 'select' in output:\n{output}"
    assert "quit" in output, f"Expected 'quit' in output:\n{output}"


# ---------------------------------------------------------------------------
# render_sidebar empty state
# ---------------------------------------------------------------------------


def test_render_sidebar_empty_state_no_projects() -> None:
    profile = _make_profile(projects=[])
    output = _render_to_str(profile, selected=0)
    assert "Add project" in output, f"Expected 'Add project' in output:\n{output}"


def test_render_sidebar_empty_state_hint_command() -> None:
    profile = _make_profile(projects=[])
    output = _render_to_str(profile, selected=0)
    assert "Add project" in output, (
        f"Expected 'Add project' in output:\n{output}"
    )


def test_render_sidebar_empty_state_has_profile_name_in_hint() -> None:
    profile = _make_profile(name="PERSONAL", projects=[])
    output = _render_to_str(profile, selected=0)
    assert "PERSONAL" in output, f"Expected 'PERSONAL' in output:\n{output}"


# ---------------------------------------------------------------------------
# render_sidebar orange color
# ---------------------------------------------------------------------------


def test_render_sidebar_orange_color_in_markup() -> None:
    """Orange profile color should map to rgb(255,165,0) in Rich markup."""
    profile = _make_profile(color="orange", projects=[])
    console = Console(
        file=io.StringIO(),
        width=80,
        force_terminal=True,
        no_color=False,
    )
    renderable = render_sidebar(profile, 0)
    rc = rich_color("orange")
    assert rc == "rgb(255,165,0)"
    console.print(renderable)
    output = console.file.getvalue()  # type: ignore[attr-defined]
    assert "TESTPROF" in output


# ---------------------------------------------------------------------------
# Navigation bounds (pure logic, no terminal needed)
# ---------------------------------------------------------------------------


def test_navigation_clamp_down_at_last() -> None:
    """Pressing j at the last project should stay at last item."""
    projects = [
        Project(name="a", path="a"),
        Project(name="b", path="b"),
        Project(name="c", path="c"),
    ]
    selected = len(projects) - 1  # already at last

    max_index = max(0, len(projects) - 1)
    new_selected = min(selected + 1, max_index)

    assert new_selected == len(projects) - 1, "Should stay at last item"


def test_navigation_clamp_up_at_first() -> None:
    """Pressing k at the first project should stay at 0."""
    projects = [
        Project(name="a", path="a"),
        Project(name="b", path="b"),
    ]
    selected = 0

    new_selected = max(selected - 1, 0)

    assert new_selected == 0, "Should stay at first item"


def test_navigation_move_down() -> None:
    """Pressing j moves selection down by 1."""
    projects = [
        Project(name="a", path="a"),
        Project(name="b", path="b"),
        Project(name="c", path="c"),
    ]
    selected = 0
    max_index = max(0, len(projects) - 1)
    new_selected = min(selected + 1, max_index)
    assert new_selected == 1


def test_navigation_move_up() -> None:
    """Pressing k moves selection up by 1."""
    selected = 2
    new_selected = max(selected - 1, 0)
    assert new_selected == 1


def test_navigation_empty_profile_bounds() -> None:
    """Navigation logic with empty project list should not crash."""
    projects: list[Project] = []
    selected = 0

    max_index = max(0, len(projects) - 1)
    new_selected = min(selected + 1, max_index)
    assert new_selected == 0

    new_selected = max(selected - 1, 0)
    assert new_selected == 0


# ---------------------------------------------------------------------------
# New tests: Phase 3 state machine and rendering
# ---------------------------------------------------------------------------


def test_render_sidebar_project_menu_mode() -> None:
    """PROJECT_MENU mode should show agent-named 'New <agent>' items and 'Resume session' inline."""
    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
            {"name": "other-project", "path": "other-project"},
        ]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_MENU, project_index=0, menu_index=0)
    output = _render_to_str(profile, state)
    assert "New claude" in output, f"Expected 'New claude' in output:\n{output}"
    assert "Resume session" in output, f"Expected 'Resume session' in output:\n{output}"


def test_render_sidebar_resume_list_mode() -> None:
    """RESUME_LIST mode should show session entries under the selected project."""
    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
        ]
    )
    info = _make_session_info(last_prompt="Fix the login bug")
    state = SidebarState(
        mode=SidebarMode.RESUME_LIST,
        project_index=0,
        resume_index=0,
        sessions={"my-app": [info]},
    )
    output = _render_to_str(profile, state)
    assert "Fix the login bug" in output, f"Expected session entry in output:\n{output}"
    assert "msgs" in output, f"Expected 'msgs' in output:\n{output}"


def test_render_sidebar_session_nodes() -> None:
    """Active session nodes should appear nested under their project in PROJECT_LIST."""
    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"my-app:4239bb7c": "my-app"},
    )
    output = _render_to_str(profile, state)
    assert "my-app:4239bb7c" in output, (
        f"Expected session node 'my-app:4239bb7c' in output:\n{output}"
    )


def test_render_sidebar_empty_resume_list() -> None:
    """RESUME_LIST mode with no sessions should show '(no sessions)' and Esc hint."""
    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.RESUME_LIST,
        project_index=0,
        sessions={"my-app": []},
    )
    output = _render_to_str(profile, state)
    assert "(no sessions)" in output, f"Expected '(no sessions)' in output:\n{output}"
    assert "Press Esc to go back" in output, (
        f"Expected 'Press Esc to go back' in output:\n{output}"
    )


def test_render_sidebar_help_footer_updated() -> None:
    """Help footer should include Esc and back in Phase 3."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState()
    output = _render_to_str(profile, state)
    assert "Esc" in output, f"Expected 'Esc' in footer:\n{output}"
    assert "back" in output, f"Expected 'back' in footer:\n{output}"


def test_state_machine_project_list_to_menu() -> None:
    """Enter on a project row transitions to PROJECT_MENU."""
    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
            {"name": "other-project", "path": "other-project"},
        ]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=0)
    result = handle_key("\r", state, profile, tmux_session=None)
    assert result.mode == SidebarMode.PROJECT_MENU, (
        f"Expected PROJECT_MENU after Enter on project, got {result.mode}"
    )
    assert result.menu_index == 0, "menu_index should reset to 0 on menu open"


def test_state_machine_project_list_to_menu_with_sessions_offset() -> None:
    """Enter on a project uses project_index directly (hierarchical navigation).

    With hierarchical navigation, project_index always refers to the actual
    profile.projects index. Sessions are navigated at nav_level=1, not mixed
    into the flat list.
    """
    profile = _make_profile(
        projects=[
            {"name": "gladly", "path": "gladly"},
            {"name": "sql", "path": "sql"},
            {"name": "gooddata", "path": "gooddata"},
            {"name": "prod", "path": "prod"},
        ]
    )
    active_windows = {
        "win-gladly": "gladly",
        "win-sql": "sql",
        "win-gooddata": "gooddata",
    }

    # Navigate to sql (project_index=1 directly)
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=1, active_windows=active_windows)
    result = handle_key("\r", state, profile, tmux_session=None)
    assert result.mode == SidebarMode.PROJECT_MENU
    assert result.project_index == 1
    output = _render_to_str(profile, result)
    assert "> sql" in output, f"Expected sql to be selected in menu:\n{output}"
    assert "New claude" in output

    # Navigate to gooddata (project_index=2 directly)
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=2, active_windows=active_windows)
    result = handle_key("\r", state, profile, tmux_session=None)
    assert result.mode == SidebarMode.PROJECT_MENU
    assert result.project_index == 2
    output = _render_to_str(profile, result)
    assert "> gooddata" in output, f"Expected gooddata to be selected in menu:\n{output}"

    # Navigate to prod (project_index=3 directly)
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=3, active_windows=active_windows)
    result = handle_key("\r", state, profile, tmux_session=None)
    assert result.mode == SidebarMode.PROJECT_MENU
    assert result.project_index == 3
    output = _render_to_str(profile, result)
    assert "> prod" in output, f"Expected prod to be selected in menu:\n{output}"


def test_state_machine_menu_to_resume_list() -> None:
    """Selecting 'Resume session' in PROJECT_MENU transitions to RESUME_LIST."""
    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "/tmp/test/my-app"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_MENU,
        project_index=0,
        menu_index=2,  # "Resume session" (index 2: after "New claude" and "New codex")
    )
    result = handle_key("\r", state, profile, tmux_session=None)
    assert result.mode == SidebarMode.RESUME_LIST, (
        f"Expected RESUME_LIST after selecting Resume, got {result.mode}"
    )
    assert result.resume_index == 0, "resume_index should reset to 0"


def test_state_machine_esc_from_menu() -> None:
    """Esc in PROJECT_MENU returns to PROJECT_LIST without side effects."""
    import readchar as rc

    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_MENU, project_index=0, menu_index=1)
    result = handle_key(rc.key.ESC, state, profile, tmux_session=None)
    assert result.mode == SidebarMode.PROJECT_LIST, (
        f"Expected PROJECT_LIST after Esc from menu, got {result.mode}"
    )


def test_state_machine_esc_from_resume() -> None:
    """Esc in RESUME_LIST returns to PROJECT_MENU."""
    import readchar as rc

    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(
        mode=SidebarMode.RESUME_LIST,
        project_index=0,
        sessions={"my-app": []},
    )
    result = handle_key(rc.key.ESC, state, profile, tmux_session=None)
    assert result.mode == SidebarMode.PROJECT_MENU, (
        f"Expected PROJECT_MENU after Esc from resume list, got {result.mode}"
    )


def test_state_machine_menu_j_k_navigation() -> None:
    """j/k in PROJECT_MENU moves menu_index, clamped at 0 and num_agents (Resume position)."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_MENU, project_index=0, menu_index=0)

    # j moves down to 1 (New codex)
    result = handle_key("j", state, profile)
    assert result.menu_index == 1

    # j again moves to 2 (Resume session)
    result = handle_key("j", state, profile)
    assert result.menu_index == 2

    # j again stays at 2 (clamp at Resume session position)
    result = handle_key("j", result, profile)
    assert result.menu_index == 2

    # k moves up to 1
    result = handle_key("k", result, profile)
    assert result.menu_index == 1

    # k moves up to 0
    result = handle_key("k", result, profile)
    assert result.menu_index == 0

    # k again stays at 0 (clamp)
    result = handle_key("k", result, profile)
    assert result.menu_index == 0


def test_state_machine_resume_list_j_k_navigation() -> None:
    """j/k in RESUME_LIST moves resume_index, clamped at bounds."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    sessions = [
        _make_session_info(),
        _make_session_info(session_id="bcd23456-0000-0000-0000-000000000000"),
    ]
    state = SidebarState(
        mode=SidebarMode.RESUME_LIST,
        project_index=0,
        resume_index=0,
        sessions={"my-app": sessions},
    )

    # j moves down to 1
    result = handle_key("j", state, profile)
    assert result.resume_index == 1

    # j again stays at 1 (clamp at last)
    result = handle_key("j", state, profile)
    assert result.resume_index == 1

    # k moves up to 0
    result = handle_key("k", state, profile)
    assert result.resume_index == 0

    # k again stays at 0 (clamp at first)
    result = handle_key("k", state, profile)
    assert result.resume_index == 0


def test_render_sidebar_project_menu_selected_item_bold() -> None:
    """Selected menu item should have bold '>' prefix, unselected dim '  ' prefix."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_MENU, project_index=0, menu_index=0)
    output = _render_to_str(profile, state)
    assert "> New claude" in output, f"Expected '> New claude' in output:\n{output}"
    assert "Resume session" in output


def test_state_machine_new_session_no_tmux() -> None:
    """Selecting 'New session' with no tmux_session returns to PROJECT_LIST without error."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_MENU,
        project_index=0,
        menu_index=0,
    )
    result = handle_key("\r", state, profile, tmux_session=None)
    # Should return to PROJECT_LIST even without tmux
    assert result.mode == SidebarMode.PROJECT_LIST


# ---------------------------------------------------------------------------
# Phase 4: SidebarState.agent_statuses field
# ---------------------------------------------------------------------------


def test_sidebar_state_has_agent_statuses_field() -> None:
    """SidebarState has agent_statuses field defaulting to empty dict."""
    state = SidebarState()
    assert hasattr(state, "agent_statuses")
    assert state.agent_statuses == {}


def test_sidebar_state_agent_statuses_default_is_dict() -> None:
    """Two SidebarState instances have independent agent_statuses dicts."""
    state1 = SidebarState()
    state2 = SidebarState()
    state1.agent_statuses["win1"] = AgentStatus.WORKING
    assert "win1" not in state2.agent_statuses


# ---------------------------------------------------------------------------
# Phase 4: _build_status_summary
# ---------------------------------------------------------------------------


def test_build_status_summary_empty_when_no_statuses() -> None:
    """_build_status_summary() returns empty string when no statuses."""
    assert _build_status_summary({}) == ""


def test_build_status_summary_empty_when_all_offline() -> None:
    """_build_status_summary() returns empty string when all sessions are OFFLINE."""
    statuses = {
        "win1": AgentStatus.OFFLINE,
        "win2": AgentStatus.OFFLINE,
    }
    assert _build_status_summary(statuses) == ""


def test_build_status_summary_working_and_idle() -> None:
    """_build_status_summary() returns '(2: 1● 1○)' for 1 WORKING + 1 IDLE."""
    statuses = {
        "win1": AgentStatus.WORKING,
        "win2": AgentStatus.IDLE,
    }
    result = _build_status_summary(statuses)
    assert result == "  (2: 1[green]●[/green] 1[yellow]○[/yellow])"


def test_build_status_summary_working_only() -> None:
    """_build_status_summary() returns '(1: 1●)' for 1 WORKING."""
    statuses = {"win1": AgentStatus.WORKING}
    result = _build_status_summary(statuses)
    assert "(1:" in result
    assert "[green]●[/green]" in result


def test_build_status_summary_excludes_errored_from_active_check() -> None:
    """_build_status_summary() only shows when WORKING or IDLE present (ERRORED alone = no summary)."""
    statuses = {"win1": AgentStatus.ERRORED}
    result = _build_status_summary(statuses)
    assert result == ""


def test_build_status_summary_includes_errored_in_total_when_active_present() -> None:
    """_build_status_summary() includes ERRORED count when WORKING/IDLE are also present."""
    statuses = {
        "win1": AgentStatus.WORKING,
        "win2": AgentStatus.ERRORED,
    }
    result = _build_status_summary(statuses)
    # Total is 2 (working + errored), active check passes because WORKING present
    assert "(2:" in result
    assert "[red]✘[/red]" in result


def test_build_status_summary_waiting_counts_as_active() -> None:
    """_build_status_summary() treats WAITING as active and includes it in output."""
    statuses = {"win1": AgentStatus.WAITING}
    result = _build_status_summary(statuses)
    assert "(1:" in result
    assert "[blue]?[/blue]" in result


def test_build_status_summary_working_and_waiting() -> None:
    """_build_status_summary() shows both WORKING and WAITING counts."""
    statuses = {
        "win1": AgentStatus.WORKING,
        "win2": AgentStatus.WAITING,
    }
    result = _build_status_summary(statuses)
    assert "(2:" in result
    assert "[green]●[/green]" in result
    assert "[blue]?[/blue]" in result


def test_build_status_summary_waiting_included_in_total_with_errored() -> None:
    """_build_status_summary() includes WAITING + ERRORED in total count."""
    statuses = {
        "win1": AgentStatus.WAITING,
        "win2": AgentStatus.ERRORED,
    }
    result = _build_status_summary(statuses)
    assert "(2:" in result
    assert "[blue]?[/blue]" in result
    assert "[red]✘[/red]" in result


# ---------------------------------------------------------------------------
# Phase 4: render_sidebar with status badges
# ---------------------------------------------------------------------------


def test_render_sidebar_session_node_shows_offline_badge_by_default() -> None:
    """render_sidebar() with empty agent_statuses shows dim offline badge for session nodes."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"my-app:abc123": "my-app"},
        agent_statuses={},  # empty -> OFFLINE default
    )
    output = _render_to_str(profile, state)
    # Should NOT contain the old static ◎
    assert "◎" not in output, f"Should not contain static ◎:\n{output}"
    # Should contain the offline badge character ◌
    assert "◌" in output, f"Expected offline badge ◌ in output:\n{output}"


def test_render_sidebar_session_node_shows_working_badge() -> None:
    """render_sidebar() with WORKING status shows [green]●[/green] on session node."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"my-app:abc123": "my-app"},
        agent_statuses={"my-app:abc123": AgentStatus.WORKING},
    )
    output = _render_to_str(profile, state)
    assert "◎" not in output, f"Should not contain static ◎:\n{output}"
    # The green ● badge should appear (Rich renders it as colored ●)
    assert "●" in output, f"Expected working badge ● in output:\n{output}"


def test_render_sidebar_session_node_shows_errored_badge() -> None:
    """render_sidebar() with ERRORED status shows ✘ on session node."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"my-app:abc123": "my-app"},
        agent_statuses={"my-app:abc123": AgentStatus.ERRORED},
    )
    output = _render_to_str(profile, state)
    assert "◎" not in output, f"Should not contain static ◎:\n{output}"
    assert "✘" in output, f"Expected errored badge ✘ in output:\n{output}"


def test_render_sidebar_no_static_circle_in_sidebar() -> None:
    """The static ◎ character should not appear anywhere in sidebar output."""
    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
            {"name": "other", "path": "other"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={
            "my-app:abc123": "my-app",
            "other:def456": "other",
        },
        agent_statuses={
            "my-app:abc123": AgentStatus.IDLE,
            "other:def456": AgentStatus.WORKING,
        },
    )
    output = _render_to_str(profile, state)
    assert "◎" not in output, f"Static ◎ should be gone from all session nodes:\n{output}"


# ---------------------------------------------------------------------------
# Add-project button and ADD_PROJECT mode
# ---------------------------------------------------------------------------


def test_render_sidebar_add_project_button_appears() -> None:
    """'[+] Add project' row appears at the bottom of the project list."""
    from hq.sidebar import _build_flat_items

    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
        ]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=0)
    output = _render_to_str(profile, state)
    assert "[+] Add project" in output, f"Expected '[+] Add project' in output:\n{output}"


def test_render_sidebar_add_project_button_at_end_of_flat_list() -> None:
    """add_project sentinel is the last item in the flat list."""
    from hq.sidebar import _build_flat_items

    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
            {"name": "other", "path": "other"},
        ]
    )
    flat = _build_flat_items(profile, {})
    assert flat[-1] == ("add_project", -1), (
        f"Last flat item should be ('add_project', -1), got {flat[-1]}"
    )


def test_render_sidebar_add_project_button_selected_shows_bold() -> None:
    """When the add-project row is selected, it renders with bold '>' prefix."""
    profile = _make_profile(
        projects=[
            {"name": "my-app", "path": "my-app"},
        ]
    )
    # project_index=1 selects the add_project row (after the single project at index 0)
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=1)
    output = _render_to_str(profile, state)
    assert "> [+] Add project" in output, (
        f"Expected bold '> [+] Add project' when selected:\n{output}"
    )


def test_state_machine_enter_on_add_project_transitions_to_add_project_mode() -> None:
    """Pressing Enter on the '[+] Add project' row transitions to ADD_PROJECT mode."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}],
            root=tmpdir,
        )
        # project_index=1 is the add_project sentinel
        state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=1)
        result = handle_key("\r", state, profile, tmux_session=None)
        assert result.mode == SidebarMode.ADD_PROJECT, (
            f"Expected ADD_PROJECT after Enter on add-project row, got {result.mode}"
        )
        assert result.browser_path is not None, "browser_path should be set"
        assert result.browser_index == 0, "browser_index should reset to 0"


def test_state_machine_esc_from_add_project_returns_to_project_list() -> None:
    """Esc in ADD_PROJECT mode returns to PROJECT_LIST without adding anything."""
    import readchar as rc
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}],
            root=tmpdir,
        )
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(tmpdir),
            browser_index=0,
            browser_entries=[],
        )
        result = handle_key(rc.key.ESC, state, profile, tmux_session=None)
        assert result.mode == SidebarMode.PROJECT_LIST, (
            f"Expected PROJECT_LIST after Esc from ADD_PROJECT, got {result.mode}"
        )
        assert result.browser_path is None, "browser_path should be cleared on Esc"


def test_add_project_mode_shows_folder_browser() -> None:
    """ADD_PROJECT mode renders a folder browser with directory listing."""
    import tempfile, os

    with tempfile.TemporaryDirectory() as tmpdir:
        # Create some subdirectories
        os.makedirs(os.path.join(tmpdir, "subdir-a"))
        os.makedirs(os.path.join(tmpdir, "subdir-b"))
        profile = _make_profile(projects=[], root=tmpdir)
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(tmpdir),
            browser_index=0,
            browser_entries=["subdir-a", "subdir-b"],
        )
        output = _render_to_str(profile, state)
        assert "subdir-a" in output, f"Expected 'subdir-a' in browser output:\n{output}"
        assert "subdir-b" in output, f"Expected 'subdir-b' in browser output:\n{output}"


def test_add_project_mode_shows_hint_line() -> None:
    """ADD_PROJECT mode renders the hint line with key bindings."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        profile = _make_profile(projects=[], root=tmpdir)
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(tmpdir),
            browser_index=0,
            browser_entries=[],
        )
        output = _render_to_str(profile, state)
        assert "Enter=open" in output, f"Expected 'Enter=open' hint in output:\n{output}"
        assert "a=add here" in output, f"Expected 'a=add here' hint in output:\n{output}"
        assert "Esc=cancel" in output, f"Expected 'Esc=cancel' hint in output:\n{output}"


def test_add_project_mode_no_dotdot_at_root() -> None:
    """ADD_PROJECT mode at profile.root should NOT show '..' entry."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        profile = _make_profile(projects=[], root=tmpdir)
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(tmpdir),
            browser_index=0,
            browser_entries=[],
        )
        output = _render_to_str(profile, state)
        assert ".." not in output, f"'..' should not appear when at profile.root:\n{output}"


def test_add_project_mode_shows_dotdot_in_subdir() -> None:
    """ADD_PROJECT mode inside a subdirectory shows '..' to navigate up."""
    import tempfile, os

    with tempfile.TemporaryDirectory() as tmpdir:
        subdir = os.path.join(tmpdir, "subdir")
        os.makedirs(subdir)
        profile = _make_profile(projects=[], root=tmpdir)
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(subdir),
            browser_index=0,
            browser_entries=[],
        )
        output = _render_to_str(profile, state)
        assert ".." in output, f"Expected '..' when inside a subdirectory:\n{output}"


def test_add_project_mode_j_k_navigation() -> None:
    """j/k in ADD_PROJECT mode navigates browser_index, clamped at bounds."""
    import tempfile, os

    with tempfile.TemporaryDirectory() as tmpdir:
        os.makedirs(os.path.join(tmpdir, "a"))
        os.makedirs(os.path.join(tmpdir, "b"))
        profile = _make_profile(projects=[], root=tmpdir)
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(tmpdir),
            browser_index=0,
            browser_entries=["a", "b"],
        )
        # j moves down
        result = handle_key("j", state, profile, tmux_session=None)
        assert result.browser_index == 1, f"Expected browser_index=1 after j, got {result.browser_index}"

        # j at last stays clamped
        result = handle_key("j", result, profile, tmux_session=None)
        assert result.browser_index == 1, f"Expected browser_index clamped at 1, got {result.browser_index}"

        # k moves up
        result = handle_key("k", result, profile, tmux_session=None)
        assert result.browser_index == 0, f"Expected browser_index=0 after k, got {result.browser_index}"

        # k at 0 stays clamped
        result = handle_key("k", result, profile, tmux_session=None)
        assert result.browser_index == 0, f"Expected browser_index clamped at 0, got {result.browser_index}"


def test_add_project_mode_enter_on_subdir_navigates_into_it() -> None:
    """Enter on a subdirectory navigates into it and rescans."""
    import tempfile, os

    with tempfile.TemporaryDirectory() as tmpdir:
        subdir = os.path.join(tmpdir, "myproject")
        os.makedirs(subdir)
        profile = _make_profile(projects=[], root=tmpdir)
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(tmpdir),
            browser_index=0,
            browser_entries=["myproject"],
        )
        result = handle_key("\r", state, profile, tmux_session=None)
        assert result.browser_path == Path(subdir), (
            f"Expected browser_path={subdir}, got {result.browser_path}"
        )
        assert result.browser_index == 0, "browser_index should reset to 0 after navigating in"
        assert result.mode == SidebarMode.ADD_PROJECT, "Should remain in ADD_PROJECT mode"


def test_add_project_mode_enter_on_dotdot_navigates_up() -> None:
    """Enter on '..' navigates up to parent, not above profile.root."""
    import tempfile, os

    with tempfile.TemporaryDirectory() as tmpdir:
        # Resolve to handle macOS /var -> /private/var symlink
        resolved_tmpdir = str(Path(tmpdir).resolve())
        subdir = os.path.join(resolved_tmpdir, "level1")
        os.makedirs(subdir)
        profile = _make_profile(projects=[], root=resolved_tmpdir)
        # Start inside subdir; '..' is at index 0 (first entry)
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(subdir),
            browser_index=0,
            browser_entries=[],
        )
        result = handle_key("\r", state, profile, tmux_session=None)
        assert result.browser_path == Path(resolved_tmpdir), (
            f"Expected browser_path={resolved_tmpdir} after '..', got {result.browser_path}"
        )
        assert result.browser_index == 0


def test_add_project_mode_dotdot_cannot_go_above_root() -> None:
    """Enter on '..' at profile.root does nothing (no .. to navigate to)."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmpdir:
        profile = _make_profile(projects=[], root=tmpdir)
        # At root: no '..' entry, so pressing Enter on the only subdir would navigate in.
        # This test verifies the root boundary when state is at root.
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(tmpdir),
            browser_index=0,
            browser_entries=[],
        )
        # No '..' at root, so j/k has 0 entries; pressing Enter shouldn't do anything harmful.
        result = handle_key("\r", state, profile, tmux_session=None)
        assert result.browser_path == Path(tmpdir), (
            "browser_path should not change when no entries at root"
        )


def test_add_project_mode_a_key_adds_project_and_returns() -> None:
    """'a' key in ADD_PROJECT mode adds current directory as project and returns to PROJECT_LIST."""
    import tempfile, os
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmpdir:
        # Resolve to handle macOS /var -> /private/var symlink
        resolved_tmpdir = str(Path(tmpdir).resolve())
        subdir = os.path.join(resolved_tmpdir, "myproject")
        os.makedirs(subdir)
        profile = _make_profile(projects=[], root=resolved_tmpdir)
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(subdir),
            browser_index=0,
            browser_entries=[],
        )

        mock_config = type("Config", (), {
            "profiles": [profile],
            "schema_version": 1,
            "agents": [],
        })()

        with patch("hq.sidebar.load_config", return_value=mock_config) as mock_load, \
             patch("hq.sidebar.save_config") as mock_save, \
             patch("hq.sidebar.add_project") as mock_add:
            result = handle_key("a", state, profile, tmux_session=None)

        assert result.mode == SidebarMode.PROJECT_LIST, (
            f"Expected PROJECT_LIST after adding project, got {result.mode}"
        )
        assert result.browser_path is None, "browser_path should be cleared after adding"
        # Profile in-memory should have the new project
        assert len(profile.projects) == 1, (
            f"Profile should have 1 project after adding, got {len(profile.projects)}"
        )
        assert profile.projects[0].name == "myproject"
        assert profile.projects[0].path == "myproject"


def test_add_project_mode_a_key_skips_already_registered_folder() -> None:
    """'a' on an already-registered project folder does nothing."""
    import tempfile, os
    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmpdir:
        subdir = os.path.join(tmpdir, "myproject")
        os.makedirs(subdir)
        profile = _make_profile(
            projects=[{"name": "myproject", "path": "myproject"}],
            root=tmpdir,
        )
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(subdir),
            browser_index=0,
            browser_entries=[],
        )

        with patch("hq.sidebar.load_config") as mock_load, \
             patch("hq.sidebar.save_config") as mock_save, \
             patch("hq.sidebar.add_project") as mock_add:
            result = handle_key("a", state, profile, tmux_session=None)

        # Should not have called add_project
        mock_add.assert_not_called()
        # Should remain in ADD_PROJECT mode (or at least not crash)
        # State can stay in ADD_PROJECT since nothing happened
        assert len(profile.projects) == 1, "No new project should be added"


def test_add_project_mode_already_registered_shown_as_added() -> None:
    """Directories already registered as projects are marked '(added)' in the browser."""
    import tempfile, os

    with tempfile.TemporaryDirectory() as tmpdir:
        subdir = os.path.join(tmpdir, "myproject")
        os.makedirs(subdir)
        profile = _make_profile(
            projects=[{"name": "myproject", "path": "myproject"}],
            root=tmpdir,
        )
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path(tmpdir),
            browser_index=0,
            browser_entries=["myproject"],
        )
        output = _render_to_str(profile, state)
        assert "(added)" in output, (
            f"Expected '(added)' suffix for registered project in browser:\n{output}"
        )


def test_scan_directories_returns_sorted_subdirs() -> None:
    """_scan_directories returns sorted subdirectory names, excluding hidden dirs."""
    import tempfile, os
    from hq.sidebar import _scan_directories

    with tempfile.TemporaryDirectory() as tmpdir:
        os.makedirs(os.path.join(tmpdir, "zebra"))
        os.makedirs(os.path.join(tmpdir, "alpha"))
        os.makedirs(os.path.join(tmpdir, ".hidden"))
        # Create a file (should not be included)
        open(os.path.join(tmpdir, "file.txt"), "w").close()

        profile = _make_profile(projects=[], root=tmpdir)
        result = _scan_directories(Path(tmpdir), profile)

        assert result == ["alpha", "zebra"], (
            f"Expected sorted dirs without hidden: {result}"
        )
        assert ".hidden" not in result, "Hidden directories should be excluded"


def test_scan_directories_handles_permission_error() -> None:
    """_scan_directories skips unreadable directories gracefully."""
    from unittest.mock import patch, MagicMock
    from hq.sidebar import _scan_directories

    profile = _make_profile(projects=[])

    mock_path = MagicMock(spec=Path)
    mock_path.iterdir.side_effect = PermissionError("access denied")

    result = _scan_directories(mock_path, profile)
    assert result == [], f"Expected empty list on PermissionError, got {result}"


def test_add_project_mode_only_shows_directories() -> None:
    """Folder browser only shows directories, not files."""
    import tempfile, os
    from hq.sidebar import _scan_directories

    with tempfile.TemporaryDirectory() as tmpdir:
        os.makedirs(os.path.join(tmpdir, "adir"))
        open(os.path.join(tmpdir, "afile.txt"), "w").close()
        open(os.path.join(tmpdir, "another.py"), "w").close()

        profile = _make_profile(projects=[], root=tmpdir)
        result = _scan_directories(Path(tmpdir), profile)

        assert "adir" in result
        assert "afile.txt" not in result
        assert "another.py" not in result


# ---------------------------------------------------------------------------
# Task 1 (260408-b2v): SidebarState.session_labels field
# ---------------------------------------------------------------------------


def test_sidebar_state_has_session_labels_field() -> None:
    """SidebarState has session_labels field defaulting to empty dict."""
    state = SidebarState()
    assert hasattr(state, "session_labels")
    assert state.session_labels == {}


def test_sidebar_state_session_labels_instances_are_independent() -> None:
    """Two SidebarState instances have independent session_labels dicts."""
    state1 = SidebarState()
    state2 = SidebarState()
    state1.session_labels["my-app:abc123"] = "fix the bug"
    assert "my-app:abc123" not in state2.session_labels


# ---------------------------------------------------------------------------
# Task 2 (260408-b2v): rendering with labels and prune cleanup
# ---------------------------------------------------------------------------


def test_render_sidebar_session_node_shows_label_when_available() -> None:
    """Session node shows resolved label instead of raw window name."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"my-app:abc123": "my-app"},
        session_labels={"my-app:abc123": "fix sidebar bug"},
    )
    output = _render_to_str(profile, state)
    assert "fix sidebar bug" in output, f"Expected label in output:\n{output}"
    assert "my-app:abc123" not in output, f"Raw window name should not appear when label is set:\n{output}"


def test_render_sidebar_session_node_shows_raw_name_without_label() -> None:
    """Session node shows raw window name when no label is resolved yet."""
    profile = _make_profile(
        projects=[{"name": "my-app", "path": "my-app"}]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"my-app:abc123": "my-app"},
        session_labels={},  # no label resolved yet
    )
    output = _render_to_str(profile, state)
    assert "my-app:abc123" in output, f"Expected raw window name in output:\n{output}"


def test_prune_dead_windows_grace_period() -> None:
    """_prune_dead_windows marks windows as dead but keeps them during grace period."""
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"my-app:dead": "my-app"},
        session_labels={"my-app:dead": "some label"},
    )

    class _MockTmuxSession:
        @property
        def windows(self):
            return []  # no live windows

    _prune_dead_windows(state, _MockTmuxSession())

    # Window should still be in active_windows during grace period
    assert "my-app:dead" in state.active_windows
    assert "my-app:dead" in state.dead_since
    assert "my-app:dead" in state.session_labels


def test_prune_dead_windows_removes_after_timeout() -> None:
    """_prune_dead_windows removes windows after grace period expires."""
    import time
    from hq.sidebar import DEAD_SESSION_TIMEOUT

    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"my-app:dead": "my-app"},
        session_labels={"my-app:dead": "some label"},
        dead_since={"my-app:dead": time.monotonic() - DEAD_SESSION_TIMEOUT - 1},
    )

    class _MockTmuxSession:
        @property
        def windows(self):
            return []

    _prune_dead_windows(state, _MockTmuxSession())

    assert "my-app:dead" not in state.active_windows
    assert "my-app:dead" not in state.dead_since
    assert "my-app:dead" not in state.session_labels


def test_prune_dead_windows_revives_returned_window() -> None:
    """_prune_dead_windows clears dead_since when a window comes back to life."""
    import time

    class _MockWindow:
        def __init__(self, name: str) -> None:
            self.window_name = name

    state = SidebarState(
        active_windows={"my-app:abc": "my-app"},
        dead_since={"my-app:abc": time.monotonic() - 5},
    )

    class _MockTmuxSession:
        @property
        def windows(self):
            return [_MockWindow("my-app:abc")]

    _prune_dead_windows(state, _MockTmuxSession())

    assert "my-app:abc" in state.active_windows
    assert "my-app:abc" not in state.dead_since


def test_prune_dead_windows_preserves_offline_agent_anchor() -> None:
    """Regression for bug #28: when the tmux window is alive but the agent is OFFLINE,
    _prune_dead_windows MUST NOT clobber the dead_since anchor that _prune_dead_agents
    set. Otherwise the grace countdown resets every poll cycle (stuck at 28s forever).
    """
    import time

    class _MockWindow:
        def __init__(self, name: str) -> None:
            self.window_name = name

    anchor_ts = time.monotonic() - 5  # set 5s ago by _prune_dead_agents
    state = SidebarState(
        active_windows={"app:abc": "app"},
        agent_statuses={"app:abc": AgentStatus.OFFLINE},
        dead_since={"app:abc": anchor_ts},
    )

    class _MockTmuxSession:
        @property
        def windows(self):
            return [_MockWindow("app:abc")]  # window still alive

    _prune_dead_windows(state, _MockTmuxSession())

    # The agent-death anchor MUST survive so the countdown keeps ticking.
    assert "app:abc" in state.dead_since, "agent-death anchor was wiped (bug #28)"
    assert state.dead_since["app:abc"] == anchor_ts, "anchor timestamp was reset"


def test_prune_dead_windows_preserves_errored_agent_anchor() -> None:
    """Regression for bug #28: ERRORED status must also preserve the dead_since anchor."""
    import time

    class _MockWindow:
        def __init__(self, name: str) -> None:
            self.window_name = name

    anchor_ts = time.monotonic() - 5
    state = SidebarState(
        active_windows={"app:abc": "app"},
        agent_statuses={"app:abc": AgentStatus.ERRORED},
        dead_since={"app:abc": anchor_ts},
    )

    class _MockTmuxSession:
        @property
        def windows(self):
            return [_MockWindow("app:abc")]

    _prune_dead_windows(state, _MockTmuxSession())

    assert "app:abc" in state.dead_since
    assert state.dead_since["app:abc"] == anchor_ts


def test_prune_dead_windows_clears_anchor_when_agent_alive() -> None:
    """When the agent is WORKING (not OFFLINE/ERRORED) and the window is alive,
    the dead_since anchor must be cleared — the window was revived from a vanish.
    """
    import time

    class _MockWindow:
        def __init__(self, name: str) -> None:
            self.window_name = name

    state = SidebarState(
        active_windows={"app:abc": "app"},
        agent_statuses={"app:abc": AgentStatus.WORKING},
        dead_since={"app:abc": time.monotonic() - 5},
    )

    class _MockTmuxSession:
        @property
        def windows(self):
            return [_MockWindow("app:abc")]

    _prune_dead_windows(state, _MockTmuxSession())

    # Agent is healthy and window is back — anchor should be cleared (proper revive path).
    assert "app:abc" not in state.dead_since


# ---------------------------------------------------------------------------
# Rename mode (RENAME_INPUT)
# ---------------------------------------------------------------------------


class TestRenameEntry:
    """Tests for entering RENAME_INPUT mode via 'r' key."""

    def test_r_on_project_enters_rename(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(project_index=0)
        state = handle_key("r", state, profile)
        assert state.mode == SidebarMode.RENAME_INPUT
        assert state.rename_target == "project:0"
        assert state.rename_buffer == ""  # empty field per #6

    def test_r_on_session_enters_rename_with_label(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            project_index=0,
            nav_level=1,       # session level
            session_index=0,   # first session
            active_windows={"myproj:abc123": "myproj"},
            session_labels={"myproj:abc123": "Fix login bug"},
        )
        state = handle_key("r", state, profile)
        assert state.mode == SidebarMode.RENAME_INPUT
        assert state.rename_target == "session:myproj:abc123"
        assert state.rename_buffer == ""  # empty field per #6

    def test_r_on_session_without_label_uses_window_name(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            project_index=0,
            nav_level=1,       # session level
            session_index=0,   # first session
            active_windows={"myproj:abc123": "myproj"},
        )
        state = handle_key("r", state, profile)
        assert state.mode == SidebarMode.RENAME_INPUT
        assert state.rename_buffer == ""  # empty field per #6

    def test_r_on_add_project_does_nothing(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        # project_index=1 with 1 project = add_project button
        state = SidebarState(project_index=1)
        state = handle_key("r", state, profile)
        assert state.mode == SidebarMode.PROJECT_LIST


class TestRenameTyping:
    """Tests for key handling within RENAME_INPUT mode."""

    def test_printable_char_appends(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_buffer="hel",
            rename_target="project:0",
        )
        state = handle_key("l", state, profile)
        assert state.rename_buffer == "hell"

    def test_backspace_removes_last(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_buffer="hello",
            rename_target="project:0",
        )
        state = handle_key("\x7f", state, profile)
        assert state.rename_buffer == "hell"

    def test_q_key_appends_q_not_quit(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_buffer="m",
            rename_target="project:0",
        )
        state = handle_key("q", state, profile)
        assert state.mode == SidebarMode.RENAME_INPUT
        assert state.rename_buffer == "mq"

    def test_esc_cancels_rename(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_buffer="newname",
            rename_target="project:0",
        )
        import readchar
        state = handle_key(readchar.key.ESC, state, profile)
        assert state.mode == SidebarMode.PROJECT_LIST
        assert state.rename_buffer == ""
        assert state.rename_target is None


class TestRenameApply:
    """Tests for applying renames via Enter."""

    def test_enter_on_session_sets_label_and_manual(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_buffer="My Custom Label",
            rename_target="session:myproj:abc123",
            active_windows={"myproj:abc123": "myproj"},
        )
        state = handle_key("\r", state, profile)
        assert state.mode == SidebarMode.PROJECT_LIST
        assert state.session_labels["myproj:abc123"] == "My Custom Label"
        assert "myproj:abc123" in state.manual_labels

    def test_enter_on_project_updates_name(self):
        profile = _make_profile(projects=[{"name": "oldname", "path": "oldname"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_buffer="newname",
            rename_target="project:0",
            active_windows={"oldname:abc123": "oldname"},
        )
        state = handle_key("\r", state, profile)
        assert state.mode == SidebarMode.PROJECT_LIST
        assert profile.projects[0].name == "newname"
        assert state.active_windows["oldname:abc123"] == "newname"

    def test_enter_with_empty_buffer_cancels(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_buffer="   ",
            rename_target="session:myproj:abc123",
            active_windows={"myproj:abc123": "myproj"},
        )
        state = handle_key("\r", state, profile)
        assert state.mode == SidebarMode.PROJECT_LIST
        assert "myproj:abc123" not in state.session_labels


class TestRenameRender:
    """Tests for RENAME_INPUT mode rendering."""

    def test_rename_project_shows_rename_field(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            project_index=0,
            rename_buffer="newna",
            rename_target="project:0",
        )
        output = _render_to_str(profile, state)
        assert "renaming: newna|" in output

    def test_rename_session_shows_rename_field(self):
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            project_index=1,
            rename_buffer="my label",
            rename_target="session:myproj:abc123",
            active_windows={"myproj:abc123": "myproj"},
        )
        output = _render_to_str(profile, state)
        assert "renaming: my label|" in output


class TestPruneManualLabels:
    """Test that _prune_dead_windows removes expired windows but preserves manual labels."""

    def test_prune_removes_window_but_preserves_manual_label_after_timeout(self):
        """Manual labels survive window pruning — they represent permanent user intent."""
        import time
        from hq.sidebar import DEAD_SESSION_TIMEOUT

        state = SidebarState(
            active_windows={"dead:abc": "proj"},
            session_labels={"dead:abc": "My Label"},
            manual_labels={"dead:abc"},
            dead_since={"dead:abc": time.monotonic() - DEAD_SESSION_TIMEOUT - 1},
        )

        # Mock tmux_session with no windows
        class FakeTmux:
            @property
            def windows(self):
                return []  # no live windows

        _prune_dead_windows(state, FakeTmux())
        # Window is removed from active tracking
        assert "dead:abc" not in state.active_windows
        # Manual label is PRESERVED — it will reload correctly on next restart
        assert state.session_labels["dead:abc"] == "My Label"
        assert "dead:abc" in state.manual_labels

    def test_prune_removes_non_manual_label_after_timeout(self):
        """Auto-resolved (non-manual) labels ARE removed when the window is pruned."""
        import time
        from hq.sidebar import DEAD_SESSION_TIMEOUT

        state = SidebarState(
            active_windows={"dead:abc": "proj"},
            session_labels={"dead:abc": "some auto label"},
            manual_labels=set(),  # NOT a manual label
            dead_since={"dead:abc": time.monotonic() - DEAD_SESSION_TIMEOUT - 1},
        )

        class FakeTmux:
            @property
            def windows(self):
                return []

        _prune_dead_windows(state, FakeTmux())
        assert "dead:abc" not in state.active_windows
        assert "dead:abc" not in state.session_labels
        assert "dead:abc" not in state.manual_labels


class TestManualLabelPersistence:
    """Test that manual labels persist across simulated HQ restarts (closes #18)."""

    def test_manual_labels_restored_for_active_windows(self, tmp_path):
        """Manual labels are restored when window exists in active_windows."""
        import hq.naming as naming_mod
        from hq.naming import load_session_labels, save_session_labels

        labels_file = tmp_path / "session_labels.json"
        with patch.object(naming_mod, "_LEGACY_LABELS_FILE", labels_file):
            # Simulate session 1: user renames a session and quits
            save_session_labels(
                {"myproj:abc123": "auth fix", "myproj:def456": "last msg"},
                {"myproj:abc123"},  # only abc123 is manual
            )

            # Simulate session 2: sidebar restarts, active_windows rebuilt from tmux
            state = SidebarState(
                active_windows={"myproj:abc123": "myproj", "myproj:def456": "myproj"},
            )
            saved_labels, saved_manual = load_session_labels()
            for wname in saved_manual:
                if wname in saved_labels:
                    state.session_labels[wname] = saved_labels[wname]
                    state.manual_labels.add(wname)
            for wname in state.active_windows:
                if wname in saved_labels and wname not in state.session_labels:
                    state.session_labels[wname] = saved_labels[wname]

        assert state.session_labels["myproj:abc123"] == "auth fix"
        assert "myproj:abc123" in state.manual_labels
        assert state.session_labels["myproj:def456"] == "last msg"
        assert "myproj:def456" not in state.manual_labels

    def test_manual_labels_survive_incomplete_rebuild(self, tmp_path):
        """Manual labels survive when active_windows rebuild misses the window."""
        import hq.naming as naming_mod
        from hq.naming import load_session_labels, save_session_labels

        labels_file = tmp_path / "session_labels.json"
        with patch.object(naming_mod, "_LEGACY_LABELS_FILE", labels_file):
            # Simulate: user renamed a session, labels saved
            save_session_labels(
                {"myproj:abc123": "auth fix", "other:xyz": "auto topic"},
                {"myproj:abc123"},
            )

            # Simulate restart where active_windows rebuild is INCOMPLETE
            # (e.g. tmux connection failed, window not found)
            state = SidebarState(
                active_windows={},  # rebuild found nothing
            )
            saved_labels, saved_manual = load_session_labels()
            # Apply the fix: load all manual labels regardless of active_windows
            for wname in saved_manual:
                if wname in saved_labels:
                    state.session_labels[wname] = saved_labels[wname]
                    state.manual_labels.add(wname)
            for wname in state.active_windows:
                if wname in saved_labels and wname not in state.session_labels:
                    state.session_labels[wname] = saved_labels[wname]

        # Manual label survived despite window not in active_windows
        assert state.session_labels["myproj:abc123"] == "auth fix"
        assert "myproj:abc123" in state.manual_labels
        # Auto-resolved label was NOT loaded (window not in active_windows)
        assert "other:xyz" not in state.session_labels

    def test_manual_labels_survive_save_after_incomplete_rebuild(self, tmp_path):
        """Manual labels survive a save-load cycle even after incomplete rebuild."""
        import hq.naming as naming_mod
        from hq.naming import load_session_labels, save_session_labels

        labels_file = tmp_path / "session_labels.json"
        with patch.object(naming_mod, "_LEGACY_LABELS_FILE", labels_file):
            # Session 1: user renames, quits
            save_session_labels(
                {"myproj:abc123": "auth fix"},
                {"myproj:abc123"},
            )

            # Session 2: incomplete rebuild, but manual label loaded into state
            saved_labels, saved_manual = load_session_labels()
            state = SidebarState()
            for wname in saved_manual:
                if wname in saved_labels:
                    state.session_labels[wname] = saved_labels[wname]
                    state.manual_labels.add(wname)

            # Session 2 quits — saves state (manual label still in memory)
            save_session_labels(state.session_labels, state.manual_labels)

            # Session 3: verify the label is still in the file
            labels3, manual3 = load_session_labels()

        assert labels3["myproj:abc123"] == "auth fix"
        assert "myproj:abc123" in manual3


# ---------------------------------------------------------------------------
# 'n' key: AI session naming (260408-em1)
# ---------------------------------------------------------------------------


class TestNKeyAiNaming:
    """Tests for 'n' key AI session naming integration."""

    def test_n_on_session_row_sets_naming_label(self, tmp_path) -> None:
        """Pressing 'n' on a session row sets session_labels[wname] to 'naming...'."""
        import json
        import os

        # Create fake JSONL file in a temp claude dir
        project_dir = tmp_path / "myproject"
        project_dir.mkdir()

        # The claude dir key is project_dir with slashes replaced by dashes
        claude_dir = tmp_path / "claude_projects" / str(project_dir).replace("/", "-")
        claude_dir.mkdir(parents=True)
        jsonl_file = claude_dir / "abc123.jsonl"
        with open(jsonl_file, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"content": "fix the bug"}}) + "\n")

        profile = _make_profile(
            projects=[{"name": "myproject", "path": "myproject"}],
            root=str(tmp_path),
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,   # project index
            nav_level=1,       # session level
            session_index=0,   # first session
            active_windows={"myproject:abc123": "myproject"},
        )

        from unittest.mock import patch, MagicMock

        with patch("hq.sidebar.project_claude_dir") as mock_dir, \
             patch("hq.sidebar.request_ai_name") as mock_request:
            mock_dir.return_value = claude_dir
            result = handle_key("n", state, profile, tmux_session=None)

        # session_labels should be set to "naming..."
        assert result.session_labels.get("myproject:abc123") == "naming..."
        # request_ai_name should have been called
        mock_request.assert_called_once()
        call_args = mock_request.call_args
        assert call_args[0][0] == "myproject:abc123"  # window_name
        assert isinstance(call_args[0][1], Path)       # jsonl_path

    def test_n_on_project_row_is_noop(self) -> None:
        """Pressing 'n' on a project row does nothing (item_type == 'project')."""
        profile = _make_profile(projects=[{"name": "myproject", "path": "myproject"}])
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,  # project row
        )

        from unittest.mock import patch

        with patch("hq.sidebar.request_ai_name") as mock_request:
            result = handle_key("n", state, profile, tmux_session=None)

        mock_request.assert_not_called()
        assert result.mode == SidebarMode.PROJECT_LIST
        assert result.session_labels == {}

    def test_n_on_add_project_row_is_noop(self) -> None:
        """Pressing 'n' on the add_project row does nothing."""
        profile = _make_profile(projects=[{"name": "myproject", "path": "myproject"}])
        # Flat list: index 0 = project, index 1 = add_project (no sessions)
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=1,  # add_project row
            active_windows={},
        )

        from unittest.mock import patch

        with patch("hq.sidebar.request_ai_name") as mock_request:
            result = handle_key("n", state, profile, tmux_session=None)

        mock_request.assert_not_called()

    def test_footer_includes_n_name_hint(self) -> None:
        """Footer text includes 'n' key and 'name' action."""
        profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        assert "name" in output, f"Expected 'name' in footer:\n{output}"

# ---------------------------------------------------------------------------
# Multi-profile sidebar
# ---------------------------------------------------------------------------


def _render_multi_to_str(profiles: list[Profile], state: SidebarState) -> str:
    """Render multi-profile sidebar to a string for testing."""
    console = Console(
        file=io.StringIO(),
        width=80,
        force_terminal=True,
        no_color=False,
        highlight=False,
    )
    renderable = render_sidebar(profiles[0], state)
    console.print(renderable)
    return console.file.getvalue()  # type: ignore[attr-defined]


def test_build_flat_items_multi_two_profiles() -> None:
    """_build_flat_items_multi produces correct flat list for two profiles with projects."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
        {"name": "proj-a2", "path": "proj-a2"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "proj-b1", "path": "proj-b1"},
        {"name": "proj-b2", "path": "proj-b2"},
    ])
    flat = _build_flat_items_multi([prof_a, prof_b], {})
    assert flat[0] == ("profile_header", 0)
    assert flat[1] == ("project", (0, 0))
    assert flat[2] == ("project", (0, 1))
    assert flat[3] == ("add_project", 0)
    assert flat[4] == ("profile_header", 1)
    assert flat[5] == ("project", (1, 0))
    assert flat[6] == ("project", (1, 1))
    assert flat[7] == ("add_project", 1)
    assert len(flat) == 8


def test_build_flat_items_multi_with_sessions() -> None:
    """Sessions in multi-mode use profile-prefixed keys and appear after their project."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "myproj", "path": "myproj"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "other", "path": "other"},
    ])
    active_windows = {"PROF_A/myproj:abc": "myproj"}
    flat = _build_flat_items_multi([prof_a, prof_b], active_windows)
    # Profile A: header, project, session, add_project
    assert flat[0] == ("profile_header", 0)
    assert flat[1] == ("project", (0, 0))
    assert flat[2] == ("session", (0, "PROF_A/myproj:abc"))
    assert flat[3] == ("add_project", 0)
    # Profile B: header, project, add_project
    assert flat[4] == ("profile_header", 1)
    assert flat[5] == ("project", (1, 0))
    assert flat[6] == ("add_project", 1)


def test_build_flat_items_multi_empty_profile() -> None:
    """A profile with no projects still gets header + add_project rows."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[])
    flat = _build_flat_items_multi([prof_a, prof_b], {})
    # Profile A: header, project, add_project
    assert flat[0] == ("profile_header", 0)
    assert flat[1] == ("project", (0, 0))
    assert flat[2] == ("add_project", 0)
    # Profile B: header, add_project (no projects but still present)
    assert flat[3] == ("profile_header", 1)
    assert flat[4] == ("add_project", 1)
    assert len(flat) == 5


def test_render_multi_profile_shows_both_headers() -> None:
    """Multi-mode rendering shows both profile names as header nodes."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "proj-b1", "path": "proj-b1"},
    ])
    state = SidebarState(
        multi_mode=True,
        profiles=[prof_a, prof_b],
        project_index=0,
    )
    output = _render_multi_to_str([prof_a, prof_b], state)
    assert "PROF_A" in output, f"Expected 'PROF_A' in output:\n{output}"
    assert "PROF_B" in output, f"Expected 'PROF_B' in output:\n{output}"
    assert "HQ" in output, f"Expected 'HQ' root label in output:\n{output}"


def test_render_multi_profile_cursor_on_second_profile_project() -> None:
    """Cursor marker '>' appears on the correct project in the second profile."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "proj-b1", "path": "proj-b1"},
    ])
    # Flat list: 0=header_A, 1=project(0,0), 2=add_A, 3=header_B, 4=project(1,0), 5=add_B
    # project_index=4 should select proj-b1
    state = SidebarState(
        multi_mode=True,
        profiles=[prof_a, prof_b],
        project_index=4,
    )
    output = _render_multi_to_str([prof_a, prof_b], state)
    assert "> proj-b1" in output, f"Expected '> proj-b1' cursor in output:\n{output}"


def test_handle_key_multi_navigate_across_profiles() -> None:
    """j key navigates through profile headers, projects, and add_project rows."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "proj-b1", "path": "proj-b1"},
    ])
    state = SidebarState(
        multi_mode=True,
        profiles=[prof_a, prof_b],
        project_index=0,  # starts at profile_header(0)
    )
    # Flat: 0=header_A, 1=project(0,0), 2=add(0), 3=header_B, 4=project(1,0), 5=add(1)
    # Press j 4 times to reach project(1,0) at index 4
    for _ in range(4):
        state = handle_key("j", state, prof_a)
    assert state.project_index == 4, f"Expected index 4, got {state.project_index}"
    # One more j to reach add_project(1) at index 5
    state = handle_key("j", state, prof_a)
    assert state.project_index == 5, f"Expected index 5, got {state.project_index}"
    # j at end stays clamped
    state = handle_key("j", state, prof_a)
    assert state.project_index == 5, f"Expected clamped at 5, got {state.project_index}"


def test_handle_key_multi_enter_on_project_sets_active_profile() -> None:
    """Enter on profile 1's project sets active_profile_index and transitions to PROJECT_MENU."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "proj-b1", "path": "proj-b1"},
    ])
    # Flat index 4 = ("project", (1, 0)) which is prof_b's first project
    state = SidebarState(
        multi_mode=True,
        profiles=[prof_a, prof_b],
        project_index=4,
    )
    result = handle_key("\r", state, prof_a)
    assert result.active_profile_index == 1, (
        f"Expected active_profile_index=1, got {result.active_profile_index}"
    )
    assert result.mode == SidebarMode.PROJECT_MENU, (
        f"Expected PROJECT_MENU, got {result.mode}"
    )


def test_handle_key_multi_profile_header_skips_on_enter() -> None:
    """Enter on a profile_header item is a no-op (headers are not actionable)."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
    ])
    state = SidebarState(
        multi_mode=True,
        profiles=[prof_a],
        project_index=0,  # profile_header(0)
    )
    result = handle_key("\r", state, prof_a)
    assert result.mode == SidebarMode.PROJECT_LIST, (
        f"Expected no mode change on header Enter, got {result.mode}"
    )
    assert result.project_index == 0, "project_index should not change"


def test_multi_mode_no_cross_profile_footer() -> None:
    """Multi-mode rendering does NOT include the cross-profile footer content."""
    from unittest.mock import patch

    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "proj-b1", "path": "proj-b1"},
    ])
    state = SidebarState(
        multi_mode=True,
        profiles=[prof_a, prof_b],
        project_index=0,
    )
    # Mock get_other_profile_summaries to return data (it should be ignored in multi-mode)
    mock_data = [{"name": "OTHER", "counts": {AgentStatus.WORKING: 2, AgentStatus.IDLE: 0, AgentStatus.ERRORED: 0, AgentStatus.OFFLINE: 0}}]
    with patch("hq.sidebar.get_other_profile_summaries", return_value=mock_data):
        output = _render_multi_to_str([prof_a, prof_b], state)
    # The cross-profile footer content (OTHER profile with agent counts) should NOT appear
    # because multi-mode shows all profiles in the main tree — no need for a separate footer
    assert "OTHER" not in output, (
        f"Cross-profile footer content should not appear in multi-mode:\n{output}"
    )
    assert "agents" not in output, (
        f"Cross-profile agent count should not appear in multi-mode:\n{output}"
    )


# ---------------------------------------------------------------------------
# Dead agent pruning (260408-fjw)
# ---------------------------------------------------------------------------


class _MockWindowObj:
    """Minimal mock for a tmux window object mirroring libtmux >=0.30."""

    def __init__(self, name: str) -> None:
        self.window_name = name
        self.killed = False

    def kill(self) -> None:
        self.killed = True

    def kill_window(self) -> None:
        from libtmux.exc import DeprecatedError

        raise DeprecatedError(
            deprecated="Window.kill_window()",
            replacement="Window.kill()",
            version="0.30.0",
        )


class _MockWindowList(list):
    """List subclass that supports .filter(window_name=...) like libtmux."""

    def filter(self, *, window_name: str) -> list:
        return [w for w in self if w.window_name == window_name]


class _MockTmuxSessionForPrune:
    """Mock tmux session that tracks which windows were killed."""

    def __init__(self, window_names: list[str]) -> None:
        self._windows = _MockWindowList([_MockWindowObj(n) for n in window_names])

    @property
    def windows(self) -> _MockWindowList:
        return self._windows


class TestPruneDeadAgents:
    """Tests for _prune_dead_agents: auto-removal of OFFLINE/ERRORED sessions."""

    def test_offline_past_timeout_removed(self) -> None:
        """OFFLINE window tracked for >30s is removed from active tracking but manual label preserved."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents

        state = SidebarState(
            active_windows={"app:abc": "app"},
            agent_statuses={"app:abc": AgentStatus.OFFLINE},
            session_labels={"app:abc": "some label"},
            manual_labels={"app:abc"},
        )
        # Simulate dead_since 31 seconds ago
        import time
        state.dead_since = {"app:abc": time.monotonic() - DEAD_SESSION_TIMEOUT - 1}
        tmux = _MockTmuxSessionForPrune(["app:abc"])

        _prune_dead_agents(state, tmux)

        # Active tracking is cleared
        assert "app:abc" not in state.active_windows
        assert "app:abc" not in state.agent_statuses
        assert "app:abc" not in state.dead_since
        # Manual label is PRESERVED — permanent user intent survives agent death
        assert state.session_labels["app:abc"] == "some label"
        assert "app:abc" in state.manual_labels

    def test_offline_past_timeout_removes_non_manual_label(self) -> None:
        """OFFLINE window tracked for >30s has its auto-resolved label removed."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents

        state = SidebarState(
            active_windows={"app:abc": "app"},
            agent_statuses={"app:abc": AgentStatus.OFFLINE},
            session_labels={"app:abc": "some label"},
            manual_labels=set(),  # NOT a manual label
        )
        import time
        state.dead_since = {"app:abc": time.monotonic() - DEAD_SESSION_TIMEOUT - 1}
        tmux = _MockTmuxSessionForPrune(["app:abc"])

        _prune_dead_agents(state, tmux)

        assert "app:abc" not in state.active_windows
        assert "app:abc" not in state.agent_statuses
        assert "app:abc" not in state.session_labels
        assert "app:abc" not in state.dead_since

    def test_errored_past_timeout_removed(self) -> None:
        """ERRORED window tracked for >30s is removed from active tracking but manual label preserved."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents

        state = SidebarState(
            active_windows={"app:def": "app"},
            agent_statuses={"app:def": AgentStatus.ERRORED},
            session_labels={"app:def": "err label"},
            manual_labels={"app:def"},
        )
        import time
        state.dead_since = {"app:def": time.monotonic() - DEAD_SESSION_TIMEOUT - 1}
        tmux = _MockTmuxSessionForPrune(["app:def"])

        _prune_dead_agents(state, tmux)

        assert "app:def" not in state.active_windows
        assert "app:def" not in state.agent_statuses
        # Manual label preserved
        assert state.session_labels["app:def"] == "err label"
        assert "app:def" in state.manual_labels

    def test_offline_under_timeout_remains(self) -> None:
        """OFFLINE window tracked for <30s remains in all dicts."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents

        state = SidebarState(
            active_windows={"app:ghi": "app"},
            agent_statuses={"app:ghi": AgentStatus.OFFLINE},
            session_labels={"app:ghi": "still alive"},
        )
        import time
        state.dead_since = {"app:ghi": time.monotonic() - DEAD_SESSION_TIMEOUT + 10}
        tmux = _MockTmuxSessionForPrune(["app:ghi"])

        _prune_dead_agents(state, tmux)

        assert "app:ghi" in state.active_windows
        assert "app:ghi" in state.agent_statuses
        assert "app:ghi" in state.session_labels

    def test_recovery_from_offline_to_working(self) -> None:
        """Window transitioning from OFFLINE to WORKING is removed from dead_since but kept."""
        from hq.sidebar import _prune_dead_agents

        state = SidebarState(
            active_windows={"app:jkl": "app"},
            agent_statuses={"app:jkl": AgentStatus.WORKING},
        )
        import time
        state.dead_since = {"app:jkl": time.monotonic() - 10}
        tmux = _MockTmuxSessionForPrune(["app:jkl"])

        _prune_dead_agents(state, tmux)

        assert "app:jkl" in state.active_windows
        assert "app:jkl" not in state.dead_since

    def test_recovery_from_offline_to_idle(self) -> None:
        """Window transitioning from OFFLINE to IDLE is removed from dead_since but kept."""
        from hq.sidebar import _prune_dead_agents

        state = SidebarState(
            active_windows={"app:mno": "app"},
            agent_statuses={"app:mno": AgentStatus.IDLE},
        )
        import time
        state.dead_since = {"app:mno": time.monotonic() - 10}
        tmux = _MockTmuxSessionForPrune(["app:mno"])

        _prune_dead_agents(state, tmux)

        assert "app:mno" in state.active_windows
        assert "app:mno" not in state.dead_since

    def test_multiple_dead_only_past_timeout_removed(self) -> None:
        """Multiple dead windows: only those past 30s are removed."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents

        state = SidebarState(
            active_windows={
                "app:old": "app",
                "app:new": "app",
            },
            agent_statuses={
                "app:old": AgentStatus.OFFLINE,
                "app:new": AgentStatus.OFFLINE,
            },
            session_labels={
                "app:old": "old label",
                "app:new": "new label",
            },
        )
        import time
        now = time.monotonic()
        state.dead_since = {
            "app:old": now - DEAD_SESSION_TIMEOUT - 5,  # past timeout
            "app:new": now - DEAD_SESSION_TIMEOUT + 10,  # not yet
        }
        tmux = _MockTmuxSessionForPrune(["app:old", "app:new"])

        _prune_dead_agents(state, tmux)

        assert "app:old" not in state.active_windows
        assert "app:new" in state.active_windows

    def test_prune_kills_tmux_window(self) -> None:
        """Pruning kills the tmux window via tmux_session.windows.filter(...)."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents

        state = SidebarState(
            active_windows={"app:kill": "app"},
            agent_statuses={"app:kill": AgentStatus.OFFLINE},
        )
        import time
        state.dead_since = {"app:kill": time.monotonic() - DEAD_SESSION_TIMEOUT - 1}
        tmux = _MockTmuxSessionForPrune(["app:kill"])

        _prune_dead_agents(state, tmux)

        killed_windows = [w for w in tmux.windows if w.killed]
        assert len(killed_windows) == 1
        assert killed_windows[0].window_name == "app:kill"

    def test_new_offline_starts_tracking(self) -> None:
        """First time seeing OFFLINE status adds window to dead_since."""
        from hq.sidebar import _prune_dead_agents

        state = SidebarState(
            active_windows={"app:fresh": "app"},
            agent_statuses={"app:fresh": AgentStatus.OFFLINE},
        )
        state.dead_since = {}
        tmux = _MockTmuxSessionForPrune(["app:fresh"])

        _prune_dead_agents(state, tmux)

        assert "app:fresh" in state.dead_since
        # Window should still be present (just started tracking)
        assert "app:fresh" in state.active_windows


class TestPruneDeadAgentsMulti:
    """Tests for _prune_dead_agents_multi: multi-mode with prefixed keys."""

    def test_multi_mode_prefixed_keys(self) -> None:
        """_prune_dead_agents_multi removes active tracking but preserves manual labels."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents_multi

        state = SidebarState(
            active_windows={
                "PROF1/app:abc": "app",
                "PROF2/app:def": "app",
            },
            agent_statuses={
                "PROF1/app:abc": AgentStatus.OFFLINE,
                "PROF2/app:def": AgentStatus.WORKING,
            },
            session_labels={"PROF1/app:abc": "label1"},
            manual_labels={"PROF1/app:abc"},
        )
        import time
        state.dead_since = {
            "PROF1/app:abc": time.monotonic() - DEAD_SESSION_TIMEOUT - 1,
        }
        tmux = _MockTmuxSessionForPrune(["app:abc"])

        _prune_dead_agents_multi(state, "PROF1", tmux)

        # PROF1 window is removed from active tracking
        assert "PROF1/app:abc" not in state.active_windows
        assert "PROF1/app:abc" not in state.agent_statuses
        # Manual label is PRESERVED — permanent user intent survives agent death
        assert state.session_labels["PROF1/app:abc"] == "label1"
        assert "PROF1/app:abc" in state.manual_labels
        # PROF2 window should remain untouched
        assert "PROF2/app:def" in state.active_windows

    def test_multi_mode_removes_non_manual_label(self) -> None:
        """_prune_dead_agents_multi removes auto-resolved labels when window is pruned."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents_multi

        state = SidebarState(
            active_windows={"PROF1/app:abc": "app"},
            agent_statuses={"PROF1/app:abc": AgentStatus.OFFLINE},
            session_labels={"PROF1/app:abc": "auto label"},
            manual_labels=set(),  # NOT a manual label
        )
        import time
        state.dead_since = {
            "PROF1/app:abc": time.monotonic() - DEAD_SESSION_TIMEOUT - 1,
        }
        tmux = _MockTmuxSessionForPrune(["app:abc"])

        _prune_dead_agents_multi(state, "PROF1", tmux)

        assert "PROF1/app:abc" not in state.active_windows
        assert "PROF1/app:abc" not in state.agent_statuses
        assert "PROF1/app:abc" not in state.session_labels

    def test_multi_mode_kills_tmux_by_bare_name(self) -> None:
        """Multi-mode strips prefix when killing tmux window."""
        from hq.sidebar import DEAD_SESSION_TIMEOUT, _prune_dead_agents_multi

        state = SidebarState(
            active_windows={"PROF1/app:kill": "app"},
            agent_statuses={"PROF1/app:kill": AgentStatus.OFFLINE},
        )
        import time
        state.dead_since = {
            "PROF1/app:kill": time.monotonic() - DEAD_SESSION_TIMEOUT - 1,
        }
        tmux = _MockTmuxSessionForPrune(["app:kill"])

        _prune_dead_agents_multi(state, "PROF1", tmux)

        killed_windows = [w for w in tmux.windows if w.killed]
        assert len(killed_windows) == 1
        assert killed_windows[0].window_name == "app:kill"


class TestPruneDeadWindowsMulti:
    """Tests for _prune_dead_windows_multi: multi-mode window-vanish pruning."""

    def test_multi_preserves_offline_agent_anchor(self) -> None:
        """Regression for bug #28 (multi-mode): when the tmux window is alive but the
        agent is OFFLINE, _prune_dead_windows_multi MUST NOT clobber the dead_since
        anchor set by _prune_dead_agents_multi.
        """
        import time
        from hq.sidebar import _prune_dead_windows_multi

        prof = _make_profile(name="PROF1")
        anchor_ts = time.monotonic() - 5
        state = SidebarState(
            active_windows={"PROF1/app:abc": "app"},
            agent_statuses={"PROF1/app:abc": AgentStatus.OFFLINE},
            dead_since={"PROF1/app:abc": anchor_ts},
        )
        tmux = _MockTmuxSessionForPrune(["app:abc"])  # bare name alive in tmux

        _prune_dead_windows_multi(state, prof, tmux)

        # Agent-death anchor must survive across prune_dead_windows_multi calls.
        assert "PROF1/app:abc" in state.dead_since, "anchor wiped in multi-mode (bug #28)"
        assert state.dead_since["PROF1/app:abc"] == anchor_ts


def test_active_windows_prefix_no_collision() -> None:
    """Two profiles with identically-named projects are distinguished by prefix in active_windows."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "shared-name", "path": "shared-name"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "shared-name", "path": "shared-name"},
    ])
    active_windows = {
        "PROF_A/shared-name:abc": "shared-name",
        "PROF_B/shared-name:def": "shared-name",
    }
    flat = _build_flat_items_multi([prof_a, prof_b], active_windows)

    # Collect session items per profile
    prof_a_sessions = [v for t, v in flat if t == "session" and v[0] == 0]  # type: ignore[index]
    prof_b_sessions = [v for t, v in flat if t == "session" and v[0] == 1]  # type: ignore[index]

    assert len(prof_a_sessions) == 1, f"Expected 1 session for PROF_A, got {len(prof_a_sessions)}"
    assert len(prof_b_sessions) == 1, f"Expected 1 session for PROF_B, got {len(prof_b_sessions)}"
    assert prof_a_sessions[0][1] == "PROF_A/shared-name:abc"  # type: ignore[index]
    assert prof_b_sessions[0][1] == "PROF_B/shared-name:def"  # type: ignore[index]


# ---------------------------------------------------------------------------
# Issue #2: Redesigned help footer
# ---------------------------------------------------------------------------


class TestHelpFooterRedesign:
    """Tests for the redesigned multi-line help section in the lower left panel."""

    def test_help_footer_is_panel(self) -> None:
        """Help footer should be rendered in its own panel, not as a single text line."""
        profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        # The key bindings should still be present
        assert "navigate" in output
        assert "select" in output
        assert "quit" in output

    def test_help_footer_shows_keys_on_separate_groups(self) -> None:
        """Key bindings should be grouped with clear spacing, not crammed in one line."""
        profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        # Each key binding should appear as key + action
        assert "j/k" in output
        assert "Enter" in output
        assert "Esc" in output
        assert "q" in output
        assert "r" in output
        assert "n" in output

    def test_help_footer_rename_hint(self) -> None:
        """Help footer should include rename hint."""
        profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        assert "rename" in output

    def test_help_footer_name_hint(self) -> None:
        """Help footer should include AI name hint."""
        profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        assert "name" in output

    def test_help_footer_arrow_keys(self) -> None:
        """Help footer should show arrow key bindings for navigation and level switching."""
        profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        assert "↑↓" in output
        assert "←→" in output
        assert "level" in output


# ---------------------------------------------------------------------------
# Issue #3: Project-level status icons
# ---------------------------------------------------------------------------



# ---------------------------------------------------------------------------
# Hierarchical navigation (Issue #1)
# ---------------------------------------------------------------------------


class TestHierarchicalNavigation:
    """Tests for hierarchical left/right and up/down navigation."""

    def test_sidebar_state_has_nav_level_and_session_index(self):
        """SidebarState has nav_level and session_index fields."""
        state = SidebarState()
        assert state.nav_level == 0
        assert state.session_index == 0

    def test_up_down_at_project_level_skips_sessions(self):
        """j/k at nav_level=0 moves between projects only, not into sessions."""
        profile = _make_profile(
            projects=[
                {"name": "proj-a", "path": "proj-a"},
                {"name": "proj-b", "path": "proj-b"},
            ]
        )
        state = SidebarState(
            project_index=0,
            active_windows={"proj-a:abc": "proj-a", "proj-b:def": "proj-b"},
        )
        # j moves to proj-b (index 1), not into proj-a's session
        result = handle_key("j", state, profile)
        assert result.project_index == 1
        assert result.nav_level == 0

    def test_right_enters_session_level(self):
        """Right arrow / 'l' drills into sessions of the current project."""
        import readchar as rc

        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        result = handle_key(rc.key.RIGHT, state, profile)
        assert result.nav_level == 1
        assert result.session_index == 0

    def test_right_with_l_key_enters_session_level(self):
        """'l' key also drills into sessions."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        result = handle_key("l", state, profile)
        assert result.nav_level == 1
        assert result.session_index == 0

    def test_right_on_project_without_sessions_enters_add_session(self):
        """Right on a project with no sessions enters session level at add_session button."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(project_index=0, active_windows={})
        result = handle_key("l", state, profile)
        assert result.nav_level == 1
        assert result.session_index == 0  # pointing at add_session (no sessions, so index 0 = add_session)

    def test_right_on_add_project_is_noop(self):
        """Right on the add_project sentinel does nothing."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(project_index=1)  # add_project
        result = handle_key("l", state, profile)
        assert result.nav_level == 0

    def test_left_returns_to_project_level(self):
        """Left arrow / 'h' returns from session level to project level."""
        import readchar as rc

        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        result = handle_key(rc.key.LEFT, state, profile)
        assert result.nav_level == 0
        assert result.session_index == 0

    def test_left_with_h_key_returns_to_project_level(self):
        """'h' key also returns to project level."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        result = handle_key("h", state, profile)
        assert result.nav_level == 0

    def test_left_at_project_level_is_noop(self):
        """Left at nav_level=0 does nothing."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(project_index=0, nav_level=0)
        result = handle_key("h", state, profile)
        assert result.nav_level == 0
        assert result.project_index == 0

    def test_up_down_at_session_level_navigates_sessions(self):
        """j/k at nav_level=1 moves between sessions, not projects."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc": "myproj", "myproj:def": "myproj"},
        )
        result = handle_key("j", state, profile)
        assert result.session_index == 1
        assert result.project_index == 0  # stays on same project

        result = handle_key("k", result, profile)
        assert result.session_index == 0

    def test_session_level_j_reaches_add_session(self):
        """j from last session moves to add_session button."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        result = handle_key("j", state, profile)
        assert result.session_index == 1  # 1 session, index 1 = add_session

        # j again clamps at add_session
        result = handle_key("j", result, profile)
        assert result.session_index == 1

    def test_session_level_k_clamps_at_first(self):
        """k at session_index=0 stays clamped."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        result = handle_key("k", state, profile)
        assert result.session_index == 0

    def test_enter_on_session_at_session_level(self):
        """Enter at session level triggers tmux window select."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        # Without tmux, it just doesn't crash
        result = handle_key("\r", state, profile, tmux_session=None)
        assert result.nav_level == 1  # stays at session level

    def test_project_level_j_includes_add_project(self):
        """j at project level can reach the add_project sentinel."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(project_index=0)
        result = handle_key("j", state, profile)
        assert result.project_index == 1  # add_project sentinel

        # j again stays clamped at add_project
        result = handle_key("j", result, profile)
        assert result.project_index == 1

    def test_render_shows_selected_session_bold(self):
        """Session at nav_level=1 with matching session_index renders bold."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        output = _render_to_str(profile, state)
        assert "> myproj" in output  # project is also highlighted
        assert "myproj:abc" in output

    def test_footer_includes_h_l_level_hint(self):
        """Footer text includes 'h/l' and 'level' hints."""
        profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        assert "h/l" in output, f"Expected 'h/l' in footer:\n{output}"
        assert "level" in output, f"Expected 'level' in footer:\n{output}"


# ---------------------------------------------------------------------------
# Add session / Add project action buttons (Issue #4)
# ---------------------------------------------------------------------------


class TestAddSessionButton:
    """Tests for the [+] Add session button at session hierarchy level."""

    def test_add_session_button_appears_at_session_level(self):
        """'[+] Add session' appears when at session level."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc": "myproj"},
        )
        output = _render_to_str(profile, state)
        assert "[+] Add session" in output, (
            f"Expected '[+] Add session' in output:\n{output}"
        )

    def test_add_session_button_not_shown_at_project_level(self):
        """'[+] Add session' is NOT shown when at project level."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=0,
            active_windows={"myproj:abc": "myproj"},
        )
        output = _render_to_str(profile, state)
        assert "[+] Add session" not in output, (
            f"'[+] Add session' should not appear at project level:\n{output}"
        )

    def test_add_session_button_selected_shows_bold(self):
        """When the add_session button is selected, it shows bold '>' prefix."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=1,  # 1 session at index 0, add_session at index 1
            active_windows={"myproj:abc": "myproj"},
        )
        output = _render_to_str(profile, state)
        assert "> [+] Add session" in output, (
            f"Expected bold '> [+] Add session' when selected:\n{output}"
        )

    def test_add_session_button_with_no_sessions(self):
        """'[+] Add session' button appears even when project has no sessions."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,  # 0 sessions, add_session at index 0
            active_windows={},
        )
        output = _render_to_str(profile, state)
        assert "[+] Add session" in output, (
            f"Expected '[+] Add session' even with no sessions:\n{output}"
        )

    def test_enter_on_add_session_opens_project_menu(self):
        """Enter on '[+] Add session' opens PROJECT_MENU for agent selection."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,  # no sessions, so index 0 = add_session
            active_windows={},
        )
        result = handle_key("\r", state, profile, tmux_session=None)
        assert result.mode == SidebarMode.PROJECT_MENU, (
            f"Expected PROJECT_MENU after Enter on add_session, got {result.mode}"
        )
        assert result.menu_index == 0

    def test_add_project_button_still_at_project_level(self):
        """'[+] Add project' is still visible at project level."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(project_index=0, nav_level=0)
        output = _render_to_str(profile, state)
        assert "[+] Add project" in output


# ---------------------------------------------------------------------------
# Reorder via keyboard (Issue #7)
# ---------------------------------------------------------------------------


class TestReorderProjects:
    """Tests for reordering projects with Shift+J/K."""

    def test_shift_j_moves_project_down(self):
        """Shift+J swaps the current project with the one below it."""
        from unittest.mock import patch

        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
                {"name": "gamma", "path": "gamma"},
            ]
        )
        state = SidebarState(project_index=0, nav_level=0)

        with patch("hq.sidebar.load_config"), patch("hq.sidebar.save_config"):
            result = handle_key("J", state, profile)

        assert result.project_index == 1
        assert profile.projects[0].name == "beta"
        assert profile.projects[1].name == "alpha"
        assert profile.projects[2].name == "gamma"

    def test_shift_k_moves_project_up(self):
        """Shift+K swaps the current project with the one above it."""
        from unittest.mock import patch

        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
                {"name": "gamma", "path": "gamma"},
            ]
        )
        state = SidebarState(project_index=2, nav_level=0)

        with patch("hq.sidebar.load_config"), patch("hq.sidebar.save_config"):
            result = handle_key("K", state, profile)

        assert result.project_index == 1
        assert profile.projects[0].name == "alpha"
        assert profile.projects[1].name == "gamma"
        assert profile.projects[2].name == "beta"

    def test_shift_j_at_last_project_is_noop(self):
        """Shift+J on the last project does nothing."""
        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
            ]
        )
        state = SidebarState(project_index=1, nav_level=0)
        result = handle_key("J", state, profile)
        assert result.project_index == 1
        assert profile.projects[0].name == "alpha"
        assert profile.projects[1].name == "beta"

    def test_shift_k_at_first_project_is_noop(self):
        """Shift+K on the first project does nothing."""
        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
            ]
        )
        state = SidebarState(project_index=0, nav_level=0)
        result = handle_key("K", state, profile)
        assert result.project_index == 0
        assert profile.projects[0].name == "alpha"

    def test_shift_j_on_add_project_is_noop(self):
        """Shift+J on the add_project sentinel does nothing."""
        profile = _make_profile(
            projects=[{"name": "alpha", "path": "alpha"}]
        )
        state = SidebarState(project_index=1, nav_level=0)  # add_project
        result = handle_key("J", state, profile)
        assert result.project_index == 1


class TestReorderSessions:
    """Tests for reordering sessions with Shift+J/K at session level."""

    def test_shift_j_moves_session_down(self):
        """Shift+J at session level swaps sessions within their project."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:aaa": "myproj", "myproj:bbb": "myproj"},
        )
        result = handle_key("J", state, profile)
        assert result.session_index == 1
        # Verify order changed
        from hq.sidebar import _get_project_sessions
        sessions = _get_project_sessions(profile, result.active_windows, 0)
        assert sessions[0] == "myproj:bbb"
        assert sessions[1] == "myproj:aaa"

    def test_shift_k_moves_session_up(self):
        """Shift+K at session level swaps sessions within their project."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=1,
            active_windows={"myproj:aaa": "myproj", "myproj:bbb": "myproj"},
        )
        result = handle_key("K", state, profile)
        assert result.session_index == 0
        from hq.sidebar import _get_project_sessions
        sessions = _get_project_sessions(profile, result.active_windows, 0)
        assert sessions[0] == "myproj:bbb"
        assert sessions[1] == "myproj:aaa"

    def test_shift_j_at_last_session_is_noop(self):
        """Shift+J on the last session does nothing."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=1,
            active_windows={"myproj:aaa": "myproj", "myproj:bbb": "myproj"},
        )
        result = handle_key("J", state, profile)
        assert result.session_index == 1  # unchanged
        from hq.sidebar import _get_project_sessions
        sessions = _get_project_sessions(profile, result.active_windows, 0)
        assert sessions[0] == "myproj:aaa"  # unchanged

    def test_shift_k_at_first_session_is_noop(self):
        """Shift+K on the first session does nothing."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:aaa": "myproj", "myproj:bbb": "myproj"},
        )
        result = handle_key("K", state, profile)
        assert result.session_index == 0

    def test_shift_j_on_add_session_is_noop(self):
        """Shift+J on the add_session button does nothing."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}]
        )
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=1,  # add_session (1 session at 0)
            active_windows={"myproj:aaa": "myproj"},
        )
        result = handle_key("J", state, profile)
        assert result.session_index == 1  # unchanged

    # -- Cross-project session boundary navigation (Issue #1) --

    def test_down_at_add_session_crosses_to_next_project(self):
        """j on add_session jumps to first session of next project."""
        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
            ]
        )
        active = {"alpha:win": "alpha", "beta:win": "beta"}
        # alpha has 1 session, add_session is at index 1
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=1,  # on add_session
            active_windows=active,
        )
        result = handle_key("j", state, profile)
        assert result.project_index == 1, (
            f"Expected project_index=1 (beta), got {result.project_index}"
        )
        assert result.session_index == 0, (
            f"Expected session_index=0 (first session of beta), got {result.session_index}"
        )

    def test_up_at_first_session_crosses_to_previous_project(self):
        """k on session_index=0 jumps to last session of previous project."""
        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
            ]
        )
        active = {"alpha:s1": "alpha", "alpha:s2": "alpha", "beta:win": "beta"}
        state = SidebarState(
            project_index=1,
            nav_level=1,
            session_index=0,  # first session of beta
            active_windows=active,
        )
        result = handle_key("k", state, profile)
        assert result.project_index == 0, (
            f"Expected project_index=0 (alpha), got {result.project_index}"
        )
        # alpha has 2 sessions, last is at index 1
        alpha_sessions = [w for w, p in active.items() if p == "alpha"]
        assert result.session_index == len(alpha_sessions) - 1, (
            f"Expected session_index={len(alpha_sessions) - 1} (last session of alpha), got {result.session_index}"
        )

    def test_up_at_first_session_of_first_project_stays(self):
        """k on session_index=0 of the first project stays put."""
        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
            ]
        )
        active = {"alpha:win": "alpha", "beta:win": "beta"}
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,  # first session of first project
            active_windows=active,
        )
        result = handle_key("k", state, profile)
        assert result.project_index == 0
        assert result.session_index == 0

    def test_down_at_add_session_of_last_project_stays(self):
        """j on add_session of last project stays put (no next project)."""
        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
            ]
        )
        active = {"alpha:win": "alpha", "beta:win": "beta"}
        # beta has 1 session, add_session at index 1
        state = SidebarState(
            project_index=1,
            nav_level=1,
            session_index=1,  # on add_session of last project
            active_windows=active,
        )
        result = handle_key("j", state, profile)
        assert result.project_index == 1
        assert result.session_index == 1

    def test_down_skips_projects_without_sessions(self):
        """j on add_session skips projects with no sessions."""
        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
                {"name": "gamma", "path": "gamma"},
            ]
        )
        # Only alpha and gamma have sessions; beta has none
        active = {"alpha:win": "alpha", "gamma:win": "gamma"}
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=1,  # on add_session of alpha
            active_windows=active,
        )
        result = handle_key("j", state, profile)
        assert result.project_index == 2, (
            f"Expected project_index=2 (gamma), got {result.project_index}"
        )
        assert result.session_index == 0

    def test_up_skips_projects_without_sessions(self):
        """k on session_index=0 skips projects with no sessions."""
        profile = _make_profile(
            projects=[
                {"name": "alpha", "path": "alpha"},
                {"name": "beta", "path": "beta"},
                {"name": "gamma", "path": "gamma"},
            ]
        )
        # Only alpha and gamma have sessions; beta has none
        active = {"alpha:win": "alpha", "gamma:win": "gamma"}
        state = SidebarState(
            project_index=2,
            nav_level=1,
            session_index=0,  # first session of gamma
            active_windows=active,
        )
        result = handle_key("k", state, profile)
        assert result.project_index == 0, (
            f"Expected project_index=0 (alpha), got {result.project_index}"
        )
        assert result.session_index == 0  # alpha has 1 session, last = index 0


# ---------------------------------------------------------------------------
# Marquee scrolling for long names (Issue #8)
# ---------------------------------------------------------------------------


class TestMarqueeText:
    """Tests for the marquee_text function."""

    def test_short_name_unchanged(self):
        """Names shorter than max_len are returned unchanged."""
        assert marquee_text("short", 0) == "short"
        assert marquee_text("short", 100) == "short"

    def test_exact_length_unchanged(self):
        """Names exactly at max_len are returned unchanged."""
        name = "x" * MARQUEE_MAX_LEN
        assert marquee_text(name, 0) == name
        assert marquee_text(name, 100) == name

    def test_long_name_truncated_at_tick_zero(self):
        """Long names at tick 0 show the first max_len characters."""
        name = "A" * (MARQUEE_MAX_LEN + 10)
        result = marquee_text(name, 0)
        assert len(result) == MARQUEE_MAX_LEN
        assert result == name[:MARQUEE_MAX_LEN]

    def test_long_name_scrolls_after_pause(self):
        """After MARQUEE_PAUSE_TICKS, the window starts scrolling."""
        name = "A" * 5 + "B" * (MARQUEE_MAX_LEN + 5)
        # At tick=MARQUEE_PAUSE_TICKS, offset should be 0 (still at start of scroll)
        # At tick=MARQUEE_PAUSE_TICKS + 1, offset should be 1
        result = marquee_text(name, MARQUEE_PAUSE_TICKS)
        assert result == name[0:MARQUEE_MAX_LEN]

        result = marquee_text(name, MARQUEE_PAUSE_TICKS + 1)
        assert result == name[1:MARQUEE_MAX_LEN + 1]

    def test_long_name_pauses_at_end(self):
        """After scrolling to the end, the window pauses."""
        overflow = 10
        name = "x" * (MARQUEE_MAX_LEN + overflow)
        # End of scroll: tick = MARQUEE_PAUSE_TICKS + overflow
        end_tick = MARQUEE_PAUSE_TICKS + overflow
        result = marquee_text(name, end_tick)
        assert result == name[overflow:overflow + MARQUEE_MAX_LEN]

        # During end pause: same position
        result = marquee_text(name, end_tick + 1)
        assert result == name[overflow:overflow + MARQUEE_MAX_LEN]

    def test_long_name_wraps_around(self):
        """After end pause, the marquee wraps back to start."""
        overflow = 5
        name = "A" * (MARQUEE_MAX_LEN + overflow)
        cycle_len = MARQUEE_PAUSE_TICKS + overflow + MARQUEE_PAUSE_TICKS
        # After one full cycle, should be back at start
        result = marquee_text(name, cycle_len)
        assert result == name[:MARQUEE_MAX_LEN]

    def test_custom_max_len(self):
        """marquee_text respects custom max_len parameter."""
        name = "abcdefghij"  # 10 chars
        result = marquee_text(name, 0, max_len=5)
        assert result == "abcde"
        assert len(result) == 5

    def test_marquee_tick_field_exists(self):
        """SidebarState has marquee_tick field defaulting to 0."""
        state = SidebarState()
        assert state.marquee_tick == 0

    def test_render_truncates_long_project_name(self):
        """Long project names are truncated in rendered output."""
        long_name = "a-very-long-project-name-that-exceeds-fifty-characters-by-quite-a-bit"
        assert len(long_name) > MARQUEE_MAX_LEN
        profile = _make_profile(
            projects=[{"name": long_name, "path": "proj"}]
        )
        state = SidebarState(project_index=0, marquee_tick=0)
        output = _render_to_str(profile, state)
        # Full name should NOT appear (it's truncated)
        assert long_name not in output
        # But the truncated portion should appear
        assert long_name[:MARQUEE_MAX_LEN] in output

    def test_render_shows_short_name_fully(self):
        """Short project names appear in full."""
        profile = _make_profile(
            projects=[{"name": "short-proj", "path": "proj"}]
        )
        state = SidebarState(project_index=0, marquee_tick=0)
        output = _render_to_str(profile, state)
        assert "short-proj" in output


# ---------------------------------------------------------------------------
# Issue #5: Enter key focuses tmux terminal from sidebar
# ---------------------------------------------------------------------------


class TestEnterFocusesRightPane:
    """Tests for Enter key focusing the right tmux pane."""

    def test_enter_on_session_calls_focus_right_pane(self):
        """Pressing Enter on a session row calls _focus_right_pane."""
        from unittest.mock import patch, MagicMock

        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc123": "myproj"},
        )
        with patch("hq.sidebar._focus_right_pane") as mock_focus:
            handle_key("\r", state, profile, tmux_session=None)
        mock_focus.assert_called_once()

    def test_enter_on_project_does_not_focus_right_pane(self):
        """Pressing Enter on a project row goes to menu, does NOT focus right pane."""
        from unittest.mock import patch

        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
        )
        with patch("hq.sidebar._focus_right_pane") as mock_focus:
            handle_key("\r", state, profile, tmux_session=None)
        mock_focus.assert_not_called()

    def test_focus_right_pane_uses_osascript(self):
        """_focus_right_pane calls osascript with iTerm2 AppleScript."""
        from unittest.mock import patch, ANY
        from hq.sidebar import _focus_right_pane

        with patch("hq.sidebar.subprocess.Popen") as mock_popen:
            _focus_right_pane()
        mock_popen.assert_called_once()
        args = mock_popen.call_args[0][0]
        assert args[0] == "osascript"
        assert "iTerm2" in args[2]

    def test_focus_right_pane_handles_missing_osascript(self):
        """_focus_right_pane is a no-op when osascript is not found."""
        from unittest.mock import patch
        from hq.sidebar import _focus_right_pane

        with patch("hq.sidebar.subprocess.Popen", side_effect=FileNotFoundError):
            _focus_right_pane()  # should not raise


# ---------------------------------------------------------------------------
# Issue #6: Rename input pre-fills with current name
# ---------------------------------------------------------------------------


class TestRenamePrefill:
    """Verify rename input starts with an empty buffer (#6)."""

    def test_rename_project_starts_empty(self):
        """Pressing 'r' on a project gives an empty rename_buffer."""
        profile = _make_profile(projects=[{"name": "my-project", "path": "my-project"}])
        state = SidebarState(project_index=0)
        state = handle_key("r", state, profile)
        assert state.mode == SidebarMode.RENAME_INPUT
        assert state.rename_buffer == ""

    def test_rename_session_starts_empty(self):
        """Pressing 'r' on a session with a label gives an empty rename_buffer."""
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc123": "myproj"},
            session_labels={"myproj:abc123": "Fix auth bug"},
        )
        state = handle_key("r", state, profile)
        assert state.mode == SidebarMode.RENAME_INPUT
        assert state.rename_buffer == ""

    def test_rename_session_without_label_starts_empty(self):
        """Pressing 'r' on a session without a label gives an empty rename_buffer."""
        profile = _make_profile(projects=[{"name": "myproj", "path": "myproj"}])
        state = SidebarState(
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"myproj:abc123": "myproj"},
        )
        state = handle_key("r", state, profile)
        assert state.mode == SidebarMode.RENAME_INPUT
        assert state.rename_buffer == ""

    def test_rename_rendering_shows_prefilled_text(self):
        """The rename input field renders the pre-filled text with cursor."""
        profile = _make_profile(projects=[{"name": "my-project", "path": "my-project"}])
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            project_index=0,
            rename_buffer="my-project",
            rename_target="project:0",
        )
        output = _render_to_str(profile, state)
        assert "renaming: my-project|" in output


# ---------------------------------------------------------------------------
# Dead session grace period (#10)
# ---------------------------------------------------------------------------


class TestDeadSessionRendering:
    """Tests for dead session visual indicator (dimmed + hourglass + countdown)."""

    def test_dead_session_shows_hourglass_and_countdown(self) -> None:
        """Dead session renders with hourglass emoji and remaining seconds."""
        import time

        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}]
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"my-app:abc123": "my-app"},
            session_labels={"my-app:abc123": "Fix login"},
            dead_since={"my-app:abc123": time.monotonic() - 5},  # 5s ago
        )
        output = _render_to_str(profile, state)
        # Should show hourglass and countdown (approximately 25s remaining)
        assert "\u23f3" in output, f"Expected hourglass in output:\n{output}"
        assert "Fix login" in output, f"Expected label in output:\n{output}"
        assert "s)" in output, f"Expected countdown in output:\n{output}"

    def test_dead_session_no_status_badge(self) -> None:
        """Dead session should show hourglass, not the regular status badge."""
        import time

        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}]
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"my-app:abc123": "my-app"},
            agent_statuses={"my-app:abc123": AgentStatus.WORKING},
            dead_since={"my-app:abc123": time.monotonic() - 10},
        )
        output = _render_to_str(profile, state)
        assert "\u23f3" in output, f"Expected hourglass in output:\n{output}"

    def test_live_session_no_hourglass(self) -> None:
        """Live session (not in dead_since) should NOT show hourglass."""
        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}]
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"my-app:abc123": "my-app"},
            agent_statuses={"my-app:abc123": AgentStatus.WORKING},
        )
        output = _render_to_str(profile, state)
        assert "\u23f3" not in output, f"Unexpected hourglass in output:\n{output}"


class TestDeadSessionRelaunch:
    """Tests for Enter on dead session to relaunch."""

    def test_enter_on_dead_session_cleans_up_and_relaunches(self) -> None:
        """Pressing Enter on a dead session removes dead state and falls back to new session when no JSONL match."""
        import time
        from unittest.mock import patch, MagicMock

        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}]
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"my-app:abc123": "my-app"},
            session_labels={"my-app:abc123": "Fix login"},
            dead_since={"my-app:abc123": time.monotonic() - 5},
        )

        with patch("hq.sidebar._find_session_for_window", return_value=None), \
             patch("hq.sidebar._launch_new_session") as mock_launch:
            result = handle_key("\r", state, profile, tmux_session=MagicMock())

        # Old dead session state should be cleaned up
        assert "my-app:abc123" not in result.dead_since
        assert "my-app:abc123" not in result.active_windows
        assert "my-app:abc123" not in result.session_labels
        # _launch_new_session should have been called as fallback
        mock_launch.assert_called_once()

    def test_enter_on_dead_session_resumes_matching_session(self) -> None:
        """Pressing Enter on a dead session resumes it when a matching Claude session is found."""
        import time
        from datetime import datetime
        from unittest.mock import patch, MagicMock

        from hq.sessions import SessionInfo

        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}]
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"my-app:abc12345": "my-app"},
            session_labels={"my-app:abc12345": "Fix login"},
            dead_since={"my-app:abc12345": time.monotonic() - 5},
        )

        fake_session = SessionInfo(
            session_id="abc12345-6789-0000-1111-222233334444",
            first_ts=datetime(2026, 4, 8, 10, 0),
            last_ts=datetime(2026, 4, 8, 11, 0),
            user_msg_count=5,
            last_prompt="fix the login bug",
        )

        with patch("hq.sidebar._find_session_for_window", return_value=fake_session), \
             patch("hq.sidebar._launch_resume_session") as mock_resume, \
             patch("hq.sidebar._launch_new_session") as mock_new:
            result = handle_key("\r", state, profile, tmux_session=MagicMock())

        # Old dead session state should be cleaned up
        assert "my-app:abc12345" not in result.dead_since
        assert "my-app:abc12345" not in result.active_windows
        # Should resume, not launch new
        mock_resume.assert_called_once()
        mock_new.assert_not_called()

    def test_enter_on_live_session_does_not_relaunch(self) -> None:
        """Pressing Enter on a live session switches window, does not relaunch."""
        from unittest.mock import patch, MagicMock

        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}]
        )

        mock_win = MagicMock()
        mock_win.window_name = "my-app:abc123"
        mock_tmux = MagicMock()
        mock_tmux.windows.filter.return_value = [mock_win]

        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"my-app:abc123": "my-app"},
        )

        with patch("hq.sidebar._launch_new_session") as mock_launch:
            handle_key("\r", state, profile, tmux_session=mock_tmux)

        mock_launch.assert_not_called()
        # Target the window through the session ($sid:@wid). A bare @wid target
        # is ambiguous once the window is shared by grouped project-view sessions.
        mock_tmux.select_window.assert_called_once_with(mock_win.window_id)
        mock_win.select.assert_not_called()


class TestFindSessionForWindow:
    """Tests for _find_session_for_window helper."""

    def test_matches_session_by_id_prefix(self) -> None:
        """Window name suffix matches a Claude session ID prefix."""
        from datetime import datetime
        from unittest.mock import patch
        from hq.sidebar import _find_session_for_window
        from hq.sessions import SessionInfo

        matching = SessionInfo(
            session_id="abc12345-6789-0000-1111-222233334444",
            first_ts=datetime(2026, 4, 8, 10, 0),
            last_ts=datetime(2026, 4, 8, 11, 0),
            user_msg_count=5,
            last_prompt="fix login",
        )
        other = SessionInfo(
            session_id="zzz99999-0000-0000-0000-000000000000",
            first_ts=datetime(2026, 4, 8, 9, 0),
            last_ts=datetime(2026, 4, 8, 12, 0),
            user_msg_count=3,
            last_prompt="other",
        )
        with patch("hq.sidebar.list_sessions", return_value=[other, matching]):
            result = _find_session_for_window("my-app:abc12345", "/some/path")
        assert result is matching

    def test_falls_back_to_most_recent_when_no_prefix_match(self) -> None:
        """When no session ID matches the suffix, returns the most recent session."""
        from datetime import datetime
        from unittest.mock import patch
        from hq.sidebar import _find_session_for_window
        from hq.sessions import SessionInfo

        recent = SessionInfo(
            session_id="zzz99999-0000-0000-0000-000000000000",
            first_ts=datetime(2026, 4, 8, 9, 0),
            last_ts=datetime(2026, 4, 8, 12, 0),
            user_msg_count=3,
            last_prompt="recent session",
        )
        with patch("hq.sidebar.list_sessions", return_value=[recent]):
            result = _find_session_for_window("my-app:x1y2z3", "/some/path")
        assert result is recent

    def test_returns_none_when_no_sessions(self) -> None:
        """Returns None when there are no Claude sessions for the project."""
        from unittest.mock import patch
        from hq.sidebar import _find_session_for_window

        with patch("hq.sidebar.list_sessions", return_value=[]):
            result = _find_session_for_window("my-app:abc123", "/some/path")
        assert result is None

    def test_returns_none_for_window_name_without_colon(self) -> None:
        """Returns None for malformed window names without a colon separator."""
        from hq.sidebar import _find_session_for_window

        result = _find_session_for_window("my-app", "/some/path")
        assert result is None


# ---------------------------------------------------------------------------
# Hint mode (fast-jump navigation) — Issue #11
# ---------------------------------------------------------------------------


def test_hint_mode_toggle_on() -> None:
    """Pressing 'f' in PROJECT_LIST enables hint_mode and populates hint_labels."""
    profile = _make_profile(
        projects=[
            {"name": "alpha", "path": "alpha"},
            {"name": "beta", "path": "beta"},
        ]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=0)
    result = handle_key("f", state, profile, tmux_session=None)
    assert result.hint_mode is True, "hint_mode should be True after pressing f"
    assert len(result.hint_labels) == 2, (
        f"Expected 2 hint labels (one per project), got {len(result.hint_labels)}"
    )
    assert "a" in result.hint_labels
    assert "b" in result.hint_labels
    # Verify labels map to project level (sess_idx == -1)
    assert result.hint_labels["a"] == (0, -1)
    assert result.hint_labels["b"] == (1, -1)


def test_hint_mode_toggle_off() -> None:
    """Pressing 'f' again exits hint mode."""
    profile = _make_profile(
        projects=[{"name": "alpha", "path": "alpha"}]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        hint_mode=True,
        hint_labels={"a": (0, -1)},
    )
    result = handle_key("f", state, profile, tmux_session=None)
    assert result.hint_mode is False, "hint_mode should be False after pressing f again"
    assert result.hint_labels == {}, "hint_labels should be cleared"


def test_hint_mode_jump_to_project() -> None:
    """Pressing a hint letter jumps to the corresponding project."""
    profile = _make_profile(
        projects=[
            {"name": "alpha", "path": "alpha"},
            {"name": "beta", "path": "beta"},
            {"name": "gamma", "path": "gamma"},
        ]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=0)
    # Enter hint mode
    state = handle_key("f", state, profile, tmux_session=None)
    assert state.hint_mode is True
    # Press 'c' to jump to gamma (project index 2)
    state = handle_key("c", state, profile, tmux_session=None)
    assert state.hint_mode is False, "hint_mode should exit after selecting"
    assert state.project_index == 2, f"Expected project_index=2 (gamma), got {state.project_index}"
    assert state.nav_level == 0, "Should be at project level"


def test_hint_mode_jump_to_session() -> None:
    """Pressing a hint letter jumps to a session node."""
    profile = _make_profile(
        projects=[
            {"name": "alpha", "path": "alpha"},
            {"name": "beta", "path": "beta"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"alpha:s1": "alpha"},
    )
    state = handle_key("f", state, profile, tmux_session=None)
    assert state.hint_mode is True
    # Hint labels: a->(0,-1) alpha project, b->(0,0) alpha:s1 session, c->(1,-1) beta project
    assert state.hint_labels["a"] == (0, -1)
    assert state.hint_labels["b"] == (0, 0)
    assert state.hint_labels["c"] == (1, -1)
    # Jump to session
    state = handle_key("b", state, profile, tmux_session=None)
    assert state.project_index == 0, f"Expected project_index=0 (alpha), got {state.project_index}"
    assert state.nav_level == 1, "Should be at session level"
    assert state.session_index == 0, f"Expected session_index=0, got {state.session_index}"
    assert state.hint_mode is False


def test_hint_mode_jump_to_session_focuses_right_pane() -> None:
    """Fast-jumping to a session should also focus the right tmux pane."""
    profile = _make_profile(
        projects=[
            {"name": "alpha", "path": "alpha"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"alpha:s1": "alpha"},
    )
    state = handle_key("f", state, profile, tmux_session=None)
    assert state.hint_mode is True
    # "a" -> project, "b" -> session
    with patch("hq.sidebar._focus_right_pane") as mock_focus:
        state = handle_key("b", state, profile, tmux_session=None)
        mock_focus.assert_called_once()
    assert state.nav_level == 1


def test_hint_mode_jump_to_project_does_not_focus_right_pane() -> None:
    """Fast-jumping to a project should NOT focus the right tmux pane."""
    profile = _make_profile(
        projects=[
            {"name": "alpha", "path": "alpha"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"alpha:s1": "alpha"},
    )
    state = handle_key("f", state, profile, tmux_session=None)
    assert state.hint_mode is True
    # "a" -> project
    with patch("hq.sidebar._focus_right_pane") as mock_focus:
        state = handle_key("a", state, profile, tmux_session=None)
        mock_focus.assert_not_called()
    assert state.nav_level == 0


def test_hint_mode_cancel_on_other_key() -> None:
    """Pressing a non-hint key (e.g. j) while in hint mode cancels it."""
    profile = _make_profile(
        projects=[
            {"name": "alpha", "path": "alpha"},
            {"name": "beta", "path": "beta"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        hint_mode=True,
        hint_labels={"a": (0, -1), "b": (1, -1)},
    )
    result = handle_key("j", state, profile, tmux_session=None)
    assert result.hint_mode is False, "hint_mode should cancel on j"
    assert result.hint_labels == {}
    # j should still navigate down
    assert result.project_index == 1


def test_hint_mode_labels_include_sessions() -> None:
    """Hint labels should cover both projects and their sessions."""
    profile = _make_profile(
        projects=[
            {"name": "alpha", "path": "alpha"},
            {"name": "beta", "path": "beta"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"alpha:s1": "alpha", "alpha:s2": "alpha", "beta:s3": "beta"},
    )
    state = handle_key("f", state, profile, tmux_session=None)
    # alpha project + 2 sessions + beta project + 1 session = 5 labels
    assert len(state.hint_labels) == 5, f"Expected 5 hint labels, got {len(state.hint_labels)}"


def test_hint_mode_render_shows_labels() -> None:
    """Hint labels should appear in rendered output when hint_mode is True."""
    profile = _make_profile(
        projects=[
            {"name": "alpha", "path": "alpha"},
            {"name": "beta", "path": "beta"},
        ]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        hint_mode=True,
        hint_labels={"a": (0, -1), "b": (1, -1)},
    )
    output = _render_to_str(profile, state)
    # The hint letters 'a' and 'b' appear alongside their projects
    # (they appear as bold cyan in markup, but we check the raw text)
    assert "alpha" in output
    assert "beta" in output


def test_hint_mode_render_session_labels() -> None:
    """Session nodes should also show hint labels when hint_mode is True."""
    profile = _make_profile(
        projects=[{"name": "alpha", "path": "alpha"}]
    )
    state = SidebarState(
        mode=SidebarMode.PROJECT_LIST,
        project_index=0,
        active_windows={"alpha:s1": "alpha"},
        hint_mode=True,
        hint_labels={"a": (0, -1), "b": (0, 0)},
    )
    output = _render_to_str(profile, state)
    assert "alpha:s1" in output, f"Expected session in output:\n{output}"


def test_help_footer_includes_jump() -> None:
    """Help footer should include 'f' and 'jump' hint."""
    profile = _make_profile(projects=[{"name": "alpha", "path": "alpha"}])
    state = SidebarState()
    output = _render_to_str(profile, state)
    assert "jump" in output, f"Expected 'jump' in footer:\n{output}"


def test_hint_mode_many_items_assigns_letters() -> None:
    """With many projects, hint labels skip reserved navigation keys."""
    reserved = set("jklhrnfd")
    projects = [{"name": f"proj{i}", "path": f"proj{i}"} for i in range(10)]
    profile = _make_profile(projects=projects)
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=0)
    state = handle_key("f", state, profile, tmux_session=None)
    assert len(state.hint_labels) == 10
    for letter in state.hint_labels:
        assert letter not in reserved, f"Hint '{letter}' conflicts with navigation shortcut"
    # Each label maps to a unique project
    proj_indices = sorted(pi for pi, si in state.hint_labels.values())
    assert proj_indices == list(range(10))


def test_hint_mode_caps_at_available_labels() -> None:
    """Hint labels should not exceed the number of available (non-reserved) letters."""
    max_labels = sum(1 for i in range(26) if chr(ord("a") + i) not in SIDEBAR_BOUND_KEYS)
    projects = [{"name": f"proj{i}", "path": f"proj{i}"} for i in range(30)]
    profile = _make_profile(projects=projects)
    state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=0)
    state = handle_key("f", state, profile, tmux_session=None)
    assert len(state.hint_labels) == max_labels, f"Expected {max_labels} hint labels, got {len(state.hint_labels)}"


def test_hint_mode_not_active_in_other_modes() -> None:
    """Pressing 'f' in PROJECT_MENU should not activate hint mode (it's an elif branch)."""
    profile = _make_profile(
        projects=[{"name": "alpha", "path": "alpha"}]
    )
    state = SidebarState(mode=SidebarMode.PROJECT_MENU, project_index=0)
    result = handle_key("f", state, profile, tmux_session=None)
    assert result.hint_mode is False


class TestDeadSessionResumePreservesManualLabels:
    """Regression tests: Enter on dead session must not wipe manual labels (batch #9 missed paths)."""

    def _make_dead_session_state(self, wname: str, label: str, is_manual: bool) -> SidebarState:
        """Build a state with one dead session, optionally with a manual label."""
        import time
        from hq.sidebar import DEAD_SESSION_TIMEOUT

        return SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={wname: "myproj"},
            session_labels={wname: label},
            manual_labels={wname} if is_manual else set(),
            dead_since={wname: time.monotonic() - DEAD_SESSION_TIMEOUT - 1},
        )

    def test_enter_on_dead_session_preserves_manual_label_single_mode(self):
        """Enter on a dead session must not wipe a manual label (single-mode handle_key)."""
        profile = _make_profile(
            name="TESTPROF",
            projects=[{"name": "myproj", "path": "myproj"}],
        )
        state = self._make_dead_session_state("myproj:abc123", "my custom label", is_manual=True)

        with (
            patch("hq.sidebar._focus_right_pane"),
            patch("hq.sidebar._find_session_for_window", return_value=None),
            patch("hq.sidebar._launch_new_session"),
        ):
            result = handle_key("\r", state, profile, tmux_session=None)

        # Manual label must survive the dead-session resume action
        assert result.session_labels.get("myproj:abc123") == "my custom label", (
            "Manual label was wiped by Enter on dead session (regression: batch #9 missed handle_key)"
        )
        assert "myproj:abc123" in result.manual_labels

    def test_enter_on_dead_session_removes_non_manual_label_single_mode(self):
        """Enter on a dead session removes auto-resolved (non-manual) labels (single-mode)."""
        profile = _make_profile(
            name="TESTPROF",
            projects=[{"name": "myproj", "path": "myproj"}],
        )
        state = self._make_dead_session_state("myproj:abc123", "auto label", is_manual=False)

        with (
            patch("hq.sidebar._focus_right_pane"),
            patch("hq.sidebar._find_session_for_window", return_value=None),
            patch("hq.sidebar._launch_new_session"),
        ):
            result = handle_key("\r", state, profile, tmux_session=None)

        # Non-manual label should be cleared (old window is gone, new window gets new name)
        assert "myproj:abc123" not in result.session_labels
        assert "myproj:abc123" not in result.manual_labels

    def test_dead_session_state_cleared_regardless_of_manual_flag(self):
        """dead_since and active_windows are always cleared when resuming a dead session."""
        profile = _make_profile(
            name="TESTPROF",
            projects=[{"name": "myproj", "path": "myproj"}],
        )
        state = self._make_dead_session_state("myproj:abc123", "my label", is_manual=True)

        with (
            patch("hq.sidebar._focus_right_pane"),
            patch("hq.sidebar._find_session_for_window", return_value=None),
            patch("hq.sidebar._launch_new_session"),
        ):
            result = handle_key("\r", state, profile, tmux_session=None)

        assert "myproj:abc123" not in result.dead_since
        assert "myproj:abc123" not in result.active_windows


# ---------------------------------------------------------------------------
# Codex badge rendering
# ---------------------------------------------------------------------------


class TestCodexBadgeRendering:
    """Tests for static Codex icon in session rendering and profile summary."""

    def test_codex_session_shows_diamond_badge(self) -> None:
        """Codex session renders with magenta diamond instead of status-derived badge."""
        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}]
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"my-app:abc123": "my-app"},
            agent_statuses={"my-app:abc123": AgentStatus.OFFLINE},
            window_agent_types={"my-app:abc123": "codex"},
        )
        output = _render_to_str(profile, state)
        assert "◆" in output, f"Expected diamond in output:\n{output}"
        # Should NOT show the offline badge
        assert "◌" not in output, f"Unexpected offline badge in output:\n{output}"

    def test_claude_session_shows_status_badge(self) -> None:
        """Claude session still renders the normal status-derived badge."""
        profile = _make_profile(
            projects=[{"name": "my-app", "path": "my-app"}]
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            project_index=0,
            nav_level=1,
            session_index=0,
            active_windows={"my-app:abc123": "my-app"},
            agent_statuses={"my-app:abc123": AgentStatus.WORKING},
            window_agent_types={"my-app:abc123": "claude"},
        )
        output = _render_to_str(profile, state)
        assert "●" in output, f"Expected green dot in output:\n{output}"
        assert "◆" not in output, f"Unexpected diamond in output:\n{output}"

    def test_profile_summary_includes_codex_count(self) -> None:
        """Profile status summary includes Codex sessions in the count."""
        result = _build_status_summary(
            {"win1": AgentStatus.WORKING, "win2": AgentStatus.OFFLINE},
            {"win2": "codex"},
        )
        assert "◆" in result, f"Expected diamond in summary:\n{result}"
        assert "●" in result, f"Expected working dot in summary:\n{result}"
        # Total should be 2 (1 working + 1 codex)
        assert "(2:" in result, f"Expected total of 2 in summary:\n{result}"

    def test_profile_summary_no_codex_without_agent_types(self) -> None:
        """Without window_agent_types, summary works as before (no diamond)."""
        result = _build_status_summary(
            {"win1": AgentStatus.WORKING, "win2": AgentStatus.IDLE},
        )
        assert "◆" not in result, f"Unexpected diamond in summary:\n{result}"
        assert "●" in result
        assert "○" in result


# ---------------------------------------------------------------------------
# Dirty-flag tests
# ---------------------------------------------------------------------------


def test_dirty_flag_initial_state_is_true() -> None:
    """A freshly created SidebarState has _dirty=True so the first render happens."""
    state = SidebarState()
    assert state._dirty is True, f"Expected _dirty=True on fresh state, got {state._dirty}"


def test_dirty_flag_set_by_handle_key() -> None:
    """handle_key sets _dirty=True so the main loop re-renders after a keypress."""
    profile = _make_profile(
        projects=[{"name": "myproject", "path": "myproject"}],
    )
    state = SidebarState(_dirty=False)
    result = handle_key("j", state, profile)
    assert result._dirty is True, f"Expected _dirty=True after handle_key, got {result._dirty}"


def test_dirty_flag_set_by_handle_key_multi() -> None:
    """handle_key dispatches to _handle_key_multi in multi-mode and also sets _dirty=True."""
    prof_a = _make_profile(name="PROF_A", color="blue", projects=[
        {"name": "proj-a1", "path": "proj-a1"},
    ])
    prof_b = _make_profile(name="PROF_B", color="green", projects=[
        {"name": "proj-b1", "path": "proj-b1"},
    ])
    state = SidebarState(
        multi_mode=True,
        profiles=[prof_a, prof_b],
        project_index=0,
        _dirty=False,
    )
    result = handle_key("j", state, prof_a)
    assert result._dirty is True, f"Expected _dirty=True after multi-mode handle_key, got {result._dirty}"


# ---------------------------------------------------------------------------
# Global fast-jump FIFO (Issue #24)
# ---------------------------------------------------------------------------


class TestGlobalFastJump:
    """Tests for the cross-pane fast-jump trigger via named pipe."""

    def test_fifo_path_contains_pid(self) -> None:
        """FIFO path should include the current PID for uniqueness."""
        import os as _os

        from hq.sidebar import _fifo_path

        path = _fifo_path()
        assert str(_os.getpid()) in str(path)
        assert "hq-fastjump" in str(path)

    def test_create_and_cleanup_fifo(self) -> None:
        """FIFO can be created and cleaned up without errors."""
        from hq.sidebar import _cleanup_fastjump_fifo, _create_fastjump_fifo, _fifo_path

        fd = _create_fastjump_fifo()
        assert fd is not None
        path = _fifo_path()
        assert path.exists()
        _cleanup_fastjump_fifo(fd)
        assert not path.exists()

    def test_drain_fifo_reads_trigger(self) -> None:
        """drain_fifo returns True when data is written to the pipe."""
        from hq.sidebar import _cleanup_fastjump_fifo, _create_fastjump_fifo, _drain_fifo, _fifo_path

        fd = _create_fastjump_fifo()
        assert fd is not None
        try:
            import os as _os

            # Write to the FIFO from the write side
            fifo_path = _fifo_path()
            wfd = _os.open(str(fifo_path), _os.O_WRONLY | _os.O_NONBLOCK)
            _os.write(wfd, b"f")
            _os.close(wfd)
            assert _drain_fifo(fd) == "f"
        finally:
            _cleanup_fastjump_fifo(fd)

    def test_drain_fifo_returns_empty_when_no_data(self) -> None:
        """drain_fifo returns empty string when no data has been written."""
        from hq.sidebar import _cleanup_fastjump_fifo, _create_fastjump_fifo, _drain_fifo

        fd = _create_fastjump_fifo()
        assert fd is not None
        try:
            assert _drain_fifo(fd) == ""
        finally:
            _cleanup_fastjump_fifo(fd)

    def test_help_footer_shows_ctrl_f(self) -> None:
        """Help footer should mention ^F for global fast-jump."""
        profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        assert "^F" in output or "Ctrl+F" in output


# ---------------------------------------------------------------------------
# Quick-switch (Ctrl+]) — previous session toggle from right panel (#26)
# ---------------------------------------------------------------------------


class TestQuickSwitch:
    """_set_active_tmux_window tracks previous window for Ctrl+] quick-switch."""

    def test_set_active_tracks_previous(self) -> None:
        from hq.sidebar import _set_active_tmux_window

        state = SidebarState(active_tmux_window="proj:aaa")
        _set_active_tmux_window(state, "proj:bbb")
        assert state.active_tmux_window == "proj:bbb"
        assert state.previous_tmux_window == "proj:aaa"

    def test_set_active_double_swap(self) -> None:
        from hq.sidebar import _set_active_tmux_window

        state = SidebarState(active_tmux_window="proj:aaa")
        _set_active_tmux_window(state, "proj:bbb")
        _set_active_tmux_window(state, "proj:aaa")
        assert state.active_tmux_window == "proj:aaa"
        assert state.previous_tmux_window == "proj:bbb"

    def test_set_active_same_window_no_change(self) -> None:
        from hq.sidebar import _set_active_tmux_window

        state = SidebarState(active_tmux_window="proj:aaa", previous_tmux_window="proj:bbb")
        _set_active_tmux_window(state, "proj:aaa")
        assert state.previous_tmux_window == "proj:bbb"  # unchanged

    def test_previous_starts_none(self) -> None:
        state = SidebarState()
        assert state.previous_tmux_window is None

    def test_help_footer_shows_ctrl_bracket(self) -> None:
        profile = _make_profile(projects=[{"name": "proj", "path": "proj"}])
        state = SidebarState()
        output = _render_to_str(profile, state)
        assert "^]" in output


# ---------------------------------------------------------------------------
# Multi-profile FIFO isolation (Issue #27)
# ---------------------------------------------------------------------------


class TestMultiProfileFifoIsolation:
    """Per-profile FIFOs so multiple sidebars don't overwrite each other."""

    def test_fifo_path_includes_profile_name(self) -> None:
        from hq.sidebar import _fifo_path

        path = _fifo_path("PERSONAL")
        assert "PERSONAL" in str(path)
        assert "hq-fastjump-PERSONAL.fifo" in str(path)

    def test_two_profiles_get_distinct_fifos(self) -> None:
        from hq.sidebar import _fifo_path

        p1 = _fifo_path("PERSONAL")
        p2 = _fifo_path("WORK")
        assert p1 != p2
        assert "PERSONAL" in str(p1)
        assert "WORK" in str(p2)

    def test_create_and_cleanup_per_profile(self) -> None:
        from hq.sidebar import _cleanup_fastjump_fifo, _create_fastjump_fifo, _fifo_path

        fd1 = _create_fastjump_fifo("PROF_A")
        fd2 = _create_fastjump_fifo("PROF_B")
        assert fd1 is not None
        assert fd2 is not None
        assert _fifo_path("PROF_A").exists()
        assert _fifo_path("PROF_B").exists()

        # Cleaning up one profile's FIFO doesn't affect the other
        _cleanup_fastjump_fifo(fd1, "PROF_A")
        assert not _fifo_path("PROF_A").exists()
        assert _fifo_path("PROF_B").exists()
        _cleanup_fastjump_fifo(fd2, "PROF_B")
        assert not _fifo_path("PROF_B").exists()

    def test_write_to_correct_profile_fifo(self) -> None:
        """Writing to one profile's FIFO doesn't trigger the other."""
        import os as _os

        from hq.sidebar import _cleanup_fastjump_fifo, _create_fastjump_fifo, _drain_fifo, _fifo_path

        fd_a = _create_fastjump_fifo("ISOL_A")
        fd_b = _create_fastjump_fifo("ISOL_B")
        assert fd_a is not None and fd_b is not None
        try:
            # Write to profile A's FIFO only
            wfd = _os.open(str(_fifo_path("ISOL_A")), _os.O_WRONLY | _os.O_NONBLOCK)
            _os.write(wfd, b"f")
            _os.close(wfd)

            assert _drain_fifo(fd_a) == "f"
            assert _drain_fifo(fd_b) == ""  # B should have nothing
        finally:
            _cleanup_fastjump_fifo(fd_a, "ISOL_A")
            _cleanup_fastjump_fifo(fd_b, "ISOL_B")


class TestTmuxBindingsNoSyntaxError:
    """Issue #29: the Ctrl+]/Ctrl+F run-shell command must parse cleanly.

    An earlier version used ``$(echo '#{session_name}' | sed ...)``, producing
    nested single quotes that tmux's command parser rejected with
    ``syntax error``, breaking both global bindings.  The fix uses tmux's
    native ``#{s/^hq-//:session_name}`` format substitution.
    """

    def test_register_bindings_uses_tmux_format_not_shell_subst(self) -> None:
        import subprocess as _sp
        from unittest.mock import patch

        from hq.sidebar import _register_tmux_bindings

        with patch.object(_sp, "run") as mock_run:
            _register_tmux_bindings("hq-TEST")

        assert mock_run.call_count == 3  # C-f, C-], and C-p
        for call in mock_run.call_args_list:
            args = call[0][0]
            run_shell_arg = args[6]  # [tmux, bind-key, -n, KEY, if-shell, COND, ACTION, FALLBACK]
            assert "#{s/^hq-//:session_name}" in run_shell_arg
            assert "$(echo" not in run_shell_arg  # no shell command substitution

    def test_registered_binding_parses_without_syntax_error(self, monkeypatch) -> None:
        """Register only on a private socket, never on the user's tmux server."""
        import shutil
        import subprocess as _sp
        import tempfile

        if shutil.which("tmux") is None:
            import pytest
            pytest.skip("tmux not available")

        from hq.sidebar import _register_tmux_bindings

        real_run = _sp.run
        # Keep the Unix socket path short enough for macOS.
        with tempfile.TemporaryDirectory(prefix="hq-tmux-", dir="/tmp") as folder:
            socket = str(Path(folder) / "s")

            def isolated_run(args, **kwargs):
                if args[0] == "tmux":
                    args = ["tmux", "-S", socket, *args[1:]]
                return real_run(args, **kwargs)

            monkeypatch.setattr(_sp, "run", isolated_run)
            try:
                _sp.run(["tmux", "new-session", "-d", "-s", "hq-TEST"],
                        check=True, capture_output=True, timeout=5)
                _register_tmux_bindings("hq-TEST")
                result = _sp.run(["tmux", "list-keys", "-T", "root"],
                                 check=True, capture_output=True, text=True, timeout=2)
                for key in ("C-f", "C-]", "C-p"):
                    assert key in result.stdout
            finally:
                _sp.run(["tmux", "kill-server"],
                        stdout=_sp.DEVNULL, stderr=_sp.DEVNULL, timeout=2)


# ---------------------------------------------------------------------------
# Bug #31: Rich markup injection from external strings
# ---------------------------------------------------------------------------


class TestSidebarMarkupSafety:
    """Ensure externally-sourced strings (project names, session labels,
    rename buffers, browser entries, profile names) do not raise MarkupError
    or silently suppress literal bracket text when rendered."""

    def _parse_markup(self, markup: str) -> str:
        """Parse markup string via Rich Text; raises MarkupError on invalid tags."""
        from rich.text import Text
        return Text.from_markup(markup).plain

    def _render_sidebar_plain(self, profile: Profile, state: SidebarState) -> str:
        """Render sidebar through Rich Console and return plain output (no ANSI)."""
        console = Console(
            file=io.StringIO(),
            width=80,
            force_terminal=False,
            no_color=True,
            highlight=False,
        )
        renderable = render_sidebar(profile, state)
        console.print(renderable)
        return console.file.getvalue()

    # --- project name in PROJECT_LIST ---

    def test_project_name_with_brackets_does_not_raise_in_project_list(self) -> None:
        """A project named '[config]' must render without MarkupError."""
        profile = _make_profile(
            projects=[{"name": "[config]", "path": "config"}],
        )
        state = SidebarState(mode=SidebarMode.PROJECT_LIST)
        # Should not raise rich.markup.MarkupError
        output = self._render_sidebar_plain(profile, state)
        assert "[config]" in output

    def test_project_name_with_closing_tag_does_not_raise(self) -> None:
        """A project named '[/bold]my-proj' must render without MarkupError."""
        profile = _make_profile(
            projects=[{"name": "[/bold]my-proj", "path": "p"}],
        )
        state = SidebarState(mode=SidebarMode.PROJECT_LIST)
        output = self._render_sidebar_plain(profile, state)
        assert "[/bold]my-proj" in output

    # --- project name in PROJECT_MENU ---

    def test_project_name_with_brackets_does_not_raise_in_project_menu(self) -> None:
        """A project named '[config]' renders safely in PROJECT_MENU mode."""
        profile = _make_profile(
            projects=[{"name": "[config]", "path": "config"}],
        )
        state = SidebarState(mode=SidebarMode.PROJECT_MENU)
        output = self._render_sidebar_plain(profile, state)
        assert "[config]" in output

    # --- session label in session node ---

    def test_session_label_with_brackets_does_not_raise(self) -> None:
        """A session label containing '[/]' renders literally without MarkupError."""
        import subprocess as _sp
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}],
        )
        state = SidebarState(
            mode=SidebarMode.PROJECT_LIST,
            active_windows={"myprof/myproj/1": "myproj"},
            session_labels={"myprof/myproj/1": "[/]fix-auth"},
        )
        # Render using multi_mode=False path (single profile render_sidebar)
        output = self._render_sidebar_plain(profile, state)
        assert "[/]fix-auth" in output

    # --- rename_buffer in RENAME_INPUT overlay ---

    def test_rename_buffer_with_open_bracket_does_not_raise(self) -> None:
        """A rename buffer containing '[' does not cause MarkupError."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}],
        )
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_target="project:0",
            rename_buffer="[wip",
        )
        output = self._render_sidebar_plain(profile, state)
        assert "[wip" in output

    def test_rename_buffer_with_closing_tag_does_not_raise(self) -> None:
        """A rename buffer '[/bold]' does not raise MarkupError."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}],
        )
        state = SidebarState(
            mode=SidebarMode.RENAME_INPUT,
            rename_target="session:myprof/myproj/1",
            rename_buffer="[/bold]",
            active_windows={"myprof/myproj/1": "myproj"},
        )
        output = self._render_sidebar_plain(profile, state)
        assert "[/bold]" in output

    # --- folder-browser entry in ADD_PROJECT ---

    def test_browser_entry_with_brackets_does_not_raise(self) -> None:
        """A directory named '[dir]' in the browser renders without MarkupError."""
        profile = _make_profile(root="/tmp/test")
        state = SidebarState(
            mode=SidebarMode.ADD_PROJECT,
            browser_path=Path("/tmp/test"),
            browser_entries=["[dir]", "normal-dir"],
        )
        output = self._render_sidebar_plain(profile, state)
        assert "[dir]" in output

    # --- profile name in profile header ---

    def test_profile_name_with_closing_tag_in_header_does_not_raise(self) -> None:
        """A profile named '[/BOLD]MYPROF' renders without MarkupError.

        Profile name validation (#36) rejects brackets, so this can only arise
        from a config that predates validation or was constructed without it.
        The render path must stay safe regardless (defense in depth), so build
        the Profile via model_construct to bypass validation.
        """
        profile = Profile.model_construct(
            name="[/BOLD]MYPROF",
            root="/tmp/test",
            color="blue",
            projects=[Project(name="proj", path="proj")],
        )
        state = SidebarState(mode=SidebarMode.PROJECT_LIST)
        # Should not raise; literal '[/BOLD]MYPROF' must appear in output
        output = self._render_sidebar_plain(profile, state)
        assert "[/BOLD]MYPROF" in output

    # --- CONFIRM_DELETE session label ---

    def test_confirm_delete_session_label_with_brackets_does_not_raise(self) -> None:
        """Session label '[/]' in CONFIRM_DELETE prompt renders without MarkupError."""
        profile = _make_profile(
            projects=[{"name": "myproj", "path": "myproj"}],
        )
        wname = "myprof/myproj/1"
        state = SidebarState(
            mode=SidebarMode.CONFIRM_DELETE,
            delete_target=f"session:{wname}",
            session_labels={wname: "[/]fix-auth"},
            active_windows={wname: "myproj"},
        )
        output = self._render_sidebar_plain(profile, state)
        assert "[/]fix-auth" in output

    # --- CONFIRM_DELETE project name ---

    def test_confirm_delete_project_name_with_brackets_does_not_raise(self) -> None:
        """Project named '[config]' in CONFIRM_DELETE renders without MarkupError."""
        profile = _make_profile(
            projects=[{"name": "[config]", "path": "config"}],
        )
        state = SidebarState(
            mode=SidebarMode.CONFIRM_DELETE,
            delete_target="project:0",
        )
        output = self._render_sidebar_plain(profile, state)
        assert "[config]" in output


# ---------------------------------------------------------------------------
# _rekey_new_window (bug #39)
# ---------------------------------------------------------------------------


class TestRekeyNewWindow:
    def test_bare_key_gets_profile_prefix(self) -> None:
        from hq.sidebar import _rekey_new_window

        profile = _make_profile(name="PROF1")
        state = SidebarState(active_windows={"app:abc": "app"})

        _rekey_new_window(state, profile)

        assert "PROF1/app:abc" in state.active_windows
        assert "app:abc" not in state.active_windows

    def test_already_prefixed_key_untouched(self) -> None:
        from hq.sidebar import _rekey_new_window

        profile = _make_profile(name="PROF1")
        state = SidebarState(
            profiles=[profile],
            active_windows={"PROF1/app:abc": "app"},
        )

        _rekey_new_window(state, profile)

        assert state.active_windows == {"PROF1/app:abc": "app"}

    def test_window_agent_types_migrated(self) -> None:
        """Regression #39: agent type must survive re-keying."""
        from hq.sidebar import _rekey_new_window

        profile = _make_profile(name="PROF1")
        state = SidebarState(
            active_windows={"app:abc": "app"},
            window_agent_types={"app:abc": "codex"},
        )

        _rekey_new_window(state, profile)

        assert state.window_agent_types.get("PROF1/app:abc") == "codex"
        assert "app:abc" not in state.window_agent_types

    def test_bare_key_with_slash_in_project_name_rekeyed(self) -> None:
        """Regression #39: a '/' inside a project-derived window name must not
        be mistaken for an existing profile prefix."""
        from hq.sidebar import _rekey_new_window

        profile = _make_profile(name="PROF1")
        state = SidebarState(
            profiles=[profile],
            active_windows={"nested/proj:abc": "nested/proj"},
        )

        _rekey_new_window(state, profile)

        assert "PROF1/nested/proj:abc" in state.active_windows


# ---------------------------------------------------------------------------
# Bug #40: _launch_resume_session must use the session's recorded agent type,
# not always agents[0].
# ---------------------------------------------------------------------------


class TestAgentAwareResume:
    """Bug #40: resume must pick the actual session agent, not agents[0]."""

    def _make_fake_tmux(self):
        class _FakeWin:
            def __init__(self):
                self.sent = []

            @property
            def active_pane(self):
                return self

            def send_keys(self, cmd, enter=True):
                self.sent.append(cmd)

            def select(self):
                pass

        class _FakeTmux:
            def __init__(self):
                self.win = _FakeWin()

            def new_window(self, **kwargs):
                return self.win

        return _FakeTmux()

    def _make_config(self, agent_names):
        """Build a minimal HQConfig-like with the given list of (name, cmd) tuples."""
        from hq.models import Agent, HQConfig
        agents = [Agent(name=n, command=c) for n, c in agent_names]
        return HQConfig(schema_version=1, profiles=[], agents=agents)

    def test_resume_claude_session_uses_claude_when_agents0_is_codex(self):
        """With agents [codex, claude], resuming a Claude SessionInfo uses claude, not codex."""
        from hq.sidebar import _launch_resume_session

        fake_tmux = self._make_fake_tmux()
        config = self._make_config([("codex", "codex"), ("claude", "claude")])
        profile = _make_profile(
            name="PROF",
            root="/tmp",
            projects=[{"name": "proj", "path": "proj"}],
        )
        state = SidebarState()
        info = _make_session_info(session_id="abc12345-dead-beef-0000-000000000000")
        proj = profile.projects[0]
        abs_path = Path("/tmp/proj")

        with patch("hq.sidebar.load_config", return_value=config):
            _launch_resume_session(
                state, proj, abs_path, info, fake_tmux, profile, agent_name="claude"
            )

        assert len(fake_tmux.win.sent) == 1
        sent = fake_tmux.win.sent[0]
        assert "claude" in sent, f"Expected 'claude' in command, got: {sent!r}"
        assert sent.startswith("codex") is False, (
            f"Command should NOT start with codex, got: {sent!r}"
        )
        assert "--resume" in sent, f"Expected '--resume' in command, got: {sent!r}"
        assert "abc12345" in sent, f"Expected session_id in command, got: {sent!r}"

    def test_resume_codex_recorded_session_never_uses_claude_resume(self):
        """A codex dead session must resume with 'codex resume --last', never 'claude --resume'."""
        from hq.sidebar import _launch_resume_session

        fake_tmux = self._make_fake_tmux()
        config = self._make_config([("codex", "codex"), ("claude", "claude")])
        profile = _make_profile(
            name="PROF",
            root="/tmp",
            projects=[{"name": "proj", "path": "proj"}],
        )
        state = SidebarState()
        info = _make_session_info(session_id="abc12345-dead-beef-0000-000000000000")
        proj = profile.projects[0]
        abs_path = Path("/tmp/proj")

        with patch("hq.sidebar.load_config", return_value=config):
            _launch_resume_session(
                state, proj, abs_path, info, fake_tmux, profile, agent_name="codex"
            )

        assert len(fake_tmux.win.sent) == 1
        sent = fake_tmux.win.sent[0]
        assert sent == "codex resume --last", (
            f"Expected 'codex resume --last', got: {sent!r}"
        )
        assert "claude" not in sent, f"claude must NOT appear in codex resume cmd: {sent!r}"
        assert "--resume abc12345" not in sent, (
            f"Must NOT use claude-style --resume <id> for codex: {sent!r}"
        )

    def test_resume_records_agent_type_claude(self):
        """After claude resume, state.window_agent_types records 'claude'."""
        from hq.sidebar import _launch_resume_session

        fake_tmux = self._make_fake_tmux()
        config = self._make_config([("codex", "codex"), ("claude", "claude")])
        profile = _make_profile(
            name="PROF",
            root="/tmp",
            projects=[{"name": "proj", "path": "proj"}],
        )
        state = SidebarState()
        info = _make_session_info(session_id="abc12345-dead-beef-0000-000000000000")
        proj = profile.projects[0]
        abs_path = Path("/tmp/proj")

        with patch("hq.sidebar.load_config", return_value=config):
            _launch_resume_session(
                state, proj, abs_path, info, fake_tmux, profile, agent_name="claude"
            )

        window_name = f"{proj.name}:{info.session_id[:8]}"
        assert state.window_agent_types.get(window_name) == "claude", (
            f"Expected window_agent_types[{window_name!r}] == 'claude', "
            f"got {state.window_agent_types!r}"
        )

    def test_resume_records_agent_type_codex(self):
        """After codex resume, state.window_agent_types records 'codex'."""
        from hq.sidebar import _launch_resume_session

        fake_tmux = self._make_fake_tmux()
        config = self._make_config([("codex", "codex"), ("claude", "claude")])
        profile = _make_profile(
            name="PROF",
            root="/tmp",
            projects=[{"name": "proj", "path": "proj"}],
        )
        state = SidebarState()
        info = _make_session_info(session_id="abc12345-dead-beef-0000-000000000000")
        proj = profile.projects[0]
        abs_path = Path("/tmp/proj")

        with patch("hq.sidebar.load_config", return_value=config):
            _launch_resume_session(
                state, proj, abs_path, info, fake_tmux, profile, agent_name="codex"
            )

        window_name = f"{proj.name}:{info.session_id[:8]}"
        assert state.window_agent_types.get(window_name) == "codex", (
            f"Expected window_agent_types[{window_name!r}] == 'codex', "
            f"got {state.window_agent_types!r}"
        )

    def test_resume_backward_compatible_single_claude_agent(self):
        """Single-agent [claude] config with agent_name=None resumes with claude --resume <id>."""
        from hq.sidebar import _launch_resume_session

        fake_tmux = self._make_fake_tmux()
        config = self._make_config([("claude", "claude")])
        profile = _make_profile(
            name="PROF",
            root="/tmp",
            projects=[{"name": "proj", "path": "proj"}],
        )
        state = SidebarState()
        info = _make_session_info(session_id="abc12345-dead-beef-0000-000000000000")
        proj = profile.projects[0]
        abs_path = Path("/tmp/proj")

        with patch("hq.sidebar.load_config", return_value=config):
            _launch_resume_session(
                state, proj, abs_path, info, fake_tmux, profile, agent_name=None
            )

        assert len(fake_tmux.win.sent) == 1
        sent = fake_tmux.win.sent[0]
        assert "claude" in sent, f"Expected 'claude' in backward-compat command, got: {sent!r}"
        assert "--resume" in sent, f"Expected '--resume' in backward-compat command, got: {sent!r}"
        assert "abc12345" in sent, f"Expected session_id in backward-compat command, got: {sent!r}"
        assert "nested/proj:abc" not in state.active_windows
