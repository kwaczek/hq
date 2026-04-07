"""Rich TUI sidebar with keyboard navigation loop."""

from __future__ import annotations

import readchar
from rich.console import RenderableType
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree

from hq.models import Profile

# Rich has no named "orange" — map to RGB per UI-SPEC
RICH_COLOR_MAP: dict[str, str] = {
    "orange": "rgb(255,165,0)",
}


def rich_color(color: str) -> str:
    """Map profile color name to Rich markup color."""
    return RICH_COLOR_MAP.get(color, color)


def render_sidebar(profile: Profile, selected: int) -> RenderableType:
    """Render the sidebar tree for the given profile and selection index.

    Returns a renderable that can be passed to Live.update().
    """
    rc = rich_color(profile.color)

    # Profile header: bold {color} dot + name
    tree = Tree(f"[bold {rc}]● {profile.name}[/bold {rc}]")

    if not profile.projects:
        # Empty state (D-13)
        tree.add("[dim](no projects)[/dim]")
        tree.add(f"[dim]Run: hq project add {profile.name} <name>[/dim]")
    else:
        for i, proj in enumerate(profile.projects):
            if i == selected:
                # Selected row: "> " prefix, bold name (per UI-SPEC)
                label = f"[bold]> {proj.name}[/bold]"
            else:
                # Unselected row: 2-space indent, plain name (per UI-SPEC)
                label = f"  {proj.name}"
            tree.add(label)

    # Help footer (always visible per UI-SPEC Claude's discretion)
    footer = Text(
        "j/k  navigate   Enter  select   q  quit   ?  help",
        style="dim",
    )

    # Sidebar panel wrapping the tree
    sidebar_panel = Panel(tree, border_style="dim")

    # Layout: tree panel at top (ratio=1), footer at bottom (size=1)
    layout = Layout()
    layout.split_column(
        Layout(sidebar_panel, name="tree", ratio=1),
        Layout(footer, name="footer", size=1),
    )

    return layout


def run_sidebar(profile: Profile) -> None:
    """Run the sidebar TUI keyboard navigation loop for the given profile.

    Blocks until the user presses 'q' to quit. Uses alternate screen buffer
    via Live(screen=True) so the terminal is cleanly restored on exit.
    """
    selected = 0

    with Live(
        render_sidebar(profile, selected),
        screen=True,
        refresh_per_second=10,
    ) as live:
        while True:
            key = readchar.readkey()

            if key == "q":
                break

            if key in ("j", readchar.key.DOWN):
                # Clamp at last item — no wrap (per UI-SPEC)
                max_index = max(0, len(profile.projects) - 1)
                selected = min(selected + 1, max_index)

            elif key in ("k", readchar.key.UP):
                # Clamp at first item — no wrap (per UI-SPEC)
                selected = max(selected - 1, 0)

            elif key == "\r":
                # Enter key — Phase 2 no-op (no sessions yet per UI-SPEC)
                pass

            live.update(render_sidebar(profile, selected))
