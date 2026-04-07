"""HQ CLI entry point."""

from typing import Annotated, Optional

import typer
from rich.console import Console

from hq import __version__
from hq.profile_cli import profile_app
from hq.project_cli import project_app

# no_args_is_help removed — bare `hq` shows profile picker (D-07, Pitfall 7)
app = typer.Typer()
app.add_typer(profile_app, name="profile")
app.add_typer(project_app, name="project")

console = Console()


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"hq {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True, context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def main(
    ctx: typer.Context,
    version: Annotated[
        Optional[bool],
        typer.Option(
            "--version",
            "-V",
            callback=_version_callback,
            is_eager=True,
            help="Show version and exit.",
        ),
    ] = None,
) -> None:
    """HQ - Agent Session Headquarters

    Run without arguments to pick a profile interactively.
    Run with a profile name to launch directly: hq PERSONAL
    """
    if ctx.invoked_subcommand is not None:
        return  # delegate to profile/project/doctor subcommands
    # ctx.args contains any extra positional args (the profile name, if given)
    profile_name: Optional[str] = ctx.args[0] if ctx.args else None
    if profile_name is None:
        from hq.launcher import launch_picker

        launch_picker()
    else:
        from hq.launcher import launch_profile

        launch_profile(profile_name)


@app.command()
def doctor() -> None:
    """Check all preconditions: iTerm2, Python API, tmux, dependencies."""
    from hq.doctor import run_doctor

    checks = run_doctor()
    all_ok = all(c.ok for c in checks)
    raise typer.Exit(code=0 if all_ok else 1)


@app.command("_sidebar", hidden=True)
def _sidebar_cmd(
    profile_name: Annotated[str, typer.Argument(help="Profile to display in sidebar")],
) -> None:
    """Internal: run the sidebar TUI for a profile. Called by the launcher."""
    from hq.config import find_profile, load_config
    from hq.sidebar import run_sidebar

    config = load_config()
    profile = find_profile(config, profile_name)
    if profile is None:
        console.print(f"[red]Error:[/] Profile {profile_name.upper()} not found.")
        raise typer.Exit(1)
    run_sidebar(profile)


def entry_point() -> None:
    """Entry point registered in pyproject.toml [project.scripts]."""
    app()
