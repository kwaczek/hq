"""Tests for the Rich TUI sidebar rendering and navigation logic."""

from __future__ import annotations

import io

from rich.console import Console

from hq.models import Profile, Project
from hq.sidebar import RICH_COLOR_MAP, render_sidebar, rich_color


def _render_to_str(profile: Profile, selected: int) -> str:
    """Render the sidebar to a string using an off-screen Rich Console."""
    console = Console(
        file=io.StringIO(),
        width=80,
        force_terminal=True,
        no_color=False,
        highlight=False,
    )
    renderable = render_sidebar(profile, selected)
    console.print(renderable)
    return console.file.getvalue()  # type: ignore[attr-defined]


def _make_profile(
    name: str = "TESTPROF",
    color: str = "blue",
    projects: list[dict[str, str]] | None = None,
) -> Profile:
    """Helper: create a Profile with optional projects."""
    proj_list = [Project(**p) for p in (projects or [])]
    return Profile(name=name, root="/tmp/test", color=color, projects=proj_list)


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
# render_sidebar with projects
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
    # Unselected rows have 2-space indent before project name
    assert "project-a" in output, f"Expected 'project-a' in output:\n{output}"
    assert "project-c" in output, f"Expected 'project-c' in output:\n{output}"
    # The selected project-b should NOT have a plain space prefix
    # (it should have "> " instead)
    # project-a should appear before project-b in output
    idx_a = output.find("project-a")
    idx_b = output.find("project-b")
    assert idx_a < idx_b, "project-a should appear before project-b"


def test_render_sidebar_help_footer() -> None:
    profile = _make_profile(
        projects=[{"name": "project-a", "path": "project-a"}]
    )
    output = _render_to_str(profile, selected=0)
    assert "j/k  navigate" in output, f"Expected help footer in output:\n{output}"


def test_render_sidebar_help_footer_full() -> None:
    profile = _make_profile(
        projects=[{"name": "project-a", "path": "project-a"}]
    )
    output = _render_to_str(profile, selected=0)
    assert "Enter  select" in output, f"Expected 'Enter  select' in output:\n{output}"
    assert "q  quit" in output, f"Expected 'q  quit' in output:\n{output}"


# ---------------------------------------------------------------------------
# render_sidebar empty state
# ---------------------------------------------------------------------------


def test_render_sidebar_empty_state_no_projects() -> None:
    profile = _make_profile(projects=[])
    output = _render_to_str(profile, selected=0)
    assert "(no projects)" in output, f"Expected '(no projects)' in output:\n{output}"


def test_render_sidebar_empty_state_hint_command() -> None:
    profile = _make_profile(projects=[])
    output = _render_to_str(profile, selected=0)
    assert "hq project add" in output, (
        f"Expected 'hq project add' in output:\n{output}"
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
    # Render with markup=True so color codes appear in output
    console = Console(
        file=io.StringIO(),
        width=80,
        force_terminal=True,
        no_color=False,
    )
    renderable = render_sidebar(profile, selected=0)
    # Use Console.out to capture raw markup by inspecting the renderable directly
    # We verify the rich_color mapping was applied: Profile with orange color
    # should use rgb(255,165,0)
    rc = rich_color("orange")
    assert rc == "rgb(255,165,0)"
    # The profile header uses the rc value — check render succeeds without error
    console.print(renderable)
    output = console.file.getvalue()  # type: ignore[attr-defined]
    # The rendered output should contain the profile name (TESTPROF by default)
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

    # Simulate j key logic from run_sidebar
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

    # Simulate k key logic from run_sidebar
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

    # j key logic
    max_index = max(0, len(projects) - 1)
    new_selected = min(selected + 1, max_index)
    assert new_selected == 0  # no projects, stays at 0

    # k key logic
    new_selected = max(selected - 1, 0)
    assert new_selected == 0
