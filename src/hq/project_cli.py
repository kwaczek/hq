"""Project subcommand group: add, rm, list."""

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

project_app = typer.Typer(help="Manage projects within a profile.")
console = Console()


@project_app.command("add")
def project_add(
    profile_name: Annotated[str, typer.Argument(help="Profile name")],
    project_name: Annotated[str, typer.Argument(help="Project name (relative to profile root)")],
) -> None:
    """Register a project directory under a profile."""
    from hq.config import add_project, find_profile, load_config_or_exit, save_config
    from hq.models import Project

    config = load_config_or_exit()
    profile = find_profile(config, profile_name)
    if profile is None:
        console.print(f"[red]Error:[/] Profile {profile_name.upper()} not found.")
        raise typer.Exit(1)

    # Resolve path from profile root (D-04: relative name resolution)
    profile_root = Path(profile.root).expanduser().resolve()
    resolved = profile_root / project_name

    # Validate D-03: descendant check (symlinks resolved first per threat model T-02-03)
    try:
        resolved.resolve().relative_to(profile_root.resolve())
    except ValueError:
        console.print(
            f"[red]Error:[/] {resolved} is not under the {profile.name} root ({profile.root})."
        )
        raise typer.Exit(1)

    # Validate path exists
    if not resolved.exists():
        console.print(f"[red]Error:[/] {resolved} does not exist.")
        raise typer.Exit(1)

    project = Project(name=project_name, path=project_name)
    try:
        add_project(config, profile.name, project)
    except ValueError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)

    save_config(config)
    console.print(f"Project {project_name} registered under {profile.name} ({resolved})")


@project_app.command("rm")
def project_rm(
    profile_name: Annotated[str, typer.Argument(help="Profile name")],
    project_name: Annotated[str, typer.Argument(help="Project name to remove")],
) -> None:
    """Remove a registered project from a profile (config only — folder is not deleted)."""
    from hq.config import find_profile, load_config_or_exit, remove_project, save_config

    config = load_config_or_exit()
    profile = find_profile(config, profile_name)
    if profile is None:
        console.print(f"[red]Error:[/] Profile {profile_name.upper()} not found.")
        raise typer.Exit(1)

    try:
        remove_project(config, profile.name, project_name)
    except ValueError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)

    save_config(config)
    console.print(f"Project {project_name} removed from {profile.name}.")


@project_app.command("list")
def project_list(
    profile_name: Annotated[str, typer.Argument(help="Profile name")],
) -> None:
    """List all projects registered under a profile."""
    from hq.config import find_profile, load_config_or_exit

    config = load_config_or_exit()
    profile = find_profile(config, profile_name)
    if profile is None:
        console.print(f"[red]Error:[/] Profile {profile_name.upper()} not found.")
        raise typer.Exit(1)

    if not profile.projects:
        console.print(
            f"No projects registered under {profile.name}. "
            f"Run: hq project add {profile.name} <name>"
        )
        return

    profile_root = Path(profile.root).expanduser().resolve()
    for project in profile.projects:
        resolved = profile_root / project.path
        console.print(f"  {project.name}  ({resolved})")
