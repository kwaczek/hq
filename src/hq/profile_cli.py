"""Profile subcommand group: add, edit, rm, list."""

from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table

profile_app = typer.Typer(help="Manage profiles.")
console = Console()

# Rich has no named "orange" color — use rgb value per UI-SPEC
_COLOR_MARKUP = {
    "orange": "[rgb(255,165,0)]",
}


def _color_dot(color: str) -> str:
    """Return a Rich markup string for the colored dot indicator."""
    markup = _COLOR_MARKUP.get(color, f"[{color}]")
    return f"{markup}●[/]"


@profile_app.command("add")
def profile_add(
    name: Annotated[str, typer.Argument(help="Profile name (stored uppercase)")],
    root: Annotated[str, typer.Option("--root", help="Root folder path")] = ...,  # type: ignore[assignment]
    color: Annotated[str, typer.Option("--color", help="Color from preset palette")] = ...,  # type: ignore[assignment]
) -> None:
    """Create a new profile."""
    from pydantic import ValidationError

    from hq.config import add_profile, load_config_or_exit, save_config
    from hq.models import Profile

    # Validate root path exists
    resolved_root = Path(root).expanduser().resolve()
    if not resolved_root.exists():
        console.print(f"[red]Error:[/] Root path {root} does not exist.")
        raise typer.Exit(1)

    # Build profile — Pydantic validators handle uppercase + color validation
    try:
        profile = Profile(name=name, root=str(resolved_root), color=color)
    except ValidationError as e:
        for err in e.errors():
            console.print(f"[red]Error:[/] {err['msg']}")
        raise typer.Exit(1)

    config = load_config_or_exit()
    try:
        add_profile(config, profile)
    except ValueError:
        console.print(f"[red]Error:[/] Profile {name.upper()} already exists.")
        raise typer.Exit(1)

    save_config(config)
    console.print(f"Profile {profile.name} created ({color}, {root})")


@profile_app.command("list")
def profile_list() -> None:
    """List all configured profiles."""
    from hq.config import load_config_or_exit

    config = load_config_or_exit()
    if not config.profiles:
        console.print(
            "No profiles configured. Run: hq profile add <NAME> --root <path> --color <color>"
        )
        return

    table = Table()
    table.add_column("Color")
    table.add_column("Name")
    table.add_column("Root")
    table.add_column("Projects")

    for profile in config.profiles:
        table.add_row(
            _color_dot(profile.color),
            profile.name,
            profile.root,
            str(len(profile.projects)),
        )

    console.print(table)


@profile_app.command("edit")
def profile_edit(
    name: Annotated[str, typer.Argument(help="Profile name to edit")],
    root: Annotated[Optional[str], typer.Option("--root", help="New root folder path")] = None,
    color: Annotated[Optional[str], typer.Option("--color", help="New color")] = None,
) -> None:
    """Edit an existing profile's root or color."""
    from hq.config import load_config_or_exit, save_config, update_profile

    if root is None and color is None:
        console.print("Provide at least one of --root or --color to update.")
        raise typer.Exit(1)

    # Validate new root if provided
    if root is not None:
        resolved_root = Path(root).expanduser().resolve()
        if not resolved_root.exists():
            console.print(f"[red]Error:[/] Root path {root} does not exist.")
            raise typer.Exit(1)
        root = str(resolved_root)

    config = load_config_or_exit()
    try:
        kwargs = {}
        if root is not None:
            kwargs["root"] = root
        if color is not None:
            kwargs["color"] = color
        update_profile(config, name, **kwargs)
    except ValueError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)

    save_config(config)
    console.print(f"Profile {name.upper()} updated.")


@profile_app.command("rm")
def profile_rm(
    name: Annotated[str, typer.Argument(help="Profile name to remove")],
) -> None:
    """Remove a profile and all its registered projects."""
    from hq.config import find_profile, load_config_or_exit, remove_profile, save_config

    config = load_config_or_exit()
    profile = find_profile(config, name)
    if profile is None:
        console.print(f"[red]Error:[/] Profile {name.upper()} not found.")
        raise typer.Exit(1)

    project_count = len(profile.projects)
    confirmed = typer.confirm(
        f"Remove profile {profile.name} and all {project_count} registered projects?",
        default=False,
    )
    if not confirmed:
        return

    remove_profile(config, name)
    save_config(config)
    console.print(f"Profile {profile.name} removed.")
