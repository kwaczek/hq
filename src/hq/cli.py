"""HQ CLI entry point."""

from typing import Annotated, Optional

import click
import typer
import typer.core
from rich.console import Console

from hq import __version__
from hq.profile_cli import profile_app
from hq.project_cli import project_app


class _HQGroup(typer.core.TyperGroup):
    """Treat unknown subcommands as profile names for ``hq PROFILE``."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        if args and not args[0].startswith("-"):
            maybe_cmd = args[0]
            if self.get_command(ctx, maybe_cmd) is None:
                ctx.ensure_object(dict)
                ctx.obj = {"profile_name": maybe_cmd}
                args = list(args[1:])
                if args and not args[0].startswith("-"):
                    ctx.obj["project_name"] = args.pop(0)
                if args and not args[0].startswith("-"):
                    raise click.UsageError("Expected hq PROFILE [PROJECT]", ctx)
        return super().parse_args(ctx, args)


app = typer.Typer(cls=_HQGroup)
app.add_typer(profile_app, name="profile")
app.add_typer(project_app, name="project")

console = Console()


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"hq {__version__}")
        raise typer.Exit()


@app.callback(invoke_without_command=True)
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
    Run with a profile and optional project: hq PERSONAL [PROJECT]
    """
    if ctx.invoked_subcommand is not None:
        return
    profile_name: str | None = None
    if ctx.obj and isinstance(ctx.obj, dict):
        profile_name = ctx.obj.get("profile_name")
    if profile_name is None:
        from hq.launcher import launch_picker

        launch_picker()
    else:
        from hq.launcher import launch_profile

        if ctx.obj.get("project_name") is not None:
            launch_profile(profile_name, project_name=ctx.obj["project_name"])
        else:
            launch_profile(profile_name)


@app.command()
def doctor() -> None:
    """Check all preconditions: iTerm2, Python API, tmux, dependencies."""
    from hq.doctor import run_doctor

    checks = run_doctor()
    all_ok = all(c.ok for c in checks)
    raise typer.Exit(code=0 if all_ok else 1)


@app.command()
def stop(
    profile_name: Annotated[str, typer.Argument(help="Profile to stop")],
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="Skip confirmation prompt"),
    ] = False,
) -> None:
    """Stop a profile and terminate all running agents."""
    from hq.launcher import stop_profile

    name_display = profile_name.upper()

    if not yes:
        confirm = typer.confirm(
            f"Stop profile {name_display} and terminate all running agents?",
            default=False,
        )
        if not confirm:
            console.print("Aborted.")
            raise typer.Exit(0)

    try:
        stop_profile(profile_name)
        console.print(f"Stopping {name_display}... done.")
    except ValueError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)


@app.command()
def inspect(
    project: Annotated[str, typer.Argument(help="Project name or path to inspect")],
) -> None:
    """Show effective Claude Code configuration for a project."""
    from hq.inspector import run_inspector

    try:
        run_inspector(project)
    except ValueError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)


@app.command("_sidebar", hidden=True)
def _sidebar_cmd(
    profile_name: Annotated[Optional[str], typer.Argument(help="Profile to display")] = None,
    all_profiles: Annotated[bool, typer.Option("--all", help="Show all profiles")] = False,
    project: Annotated[Optional[str], typer.Option("--project", help="Limit to one project")] = None,
) -> None:
    """Internal: run the sidebar TUI for a profile. Called by the launcher."""
    from hq.config import find_profile, load_config_or_exit
    from hq.sidebar import run_sidebar

    if all_profiles:
        config = load_config_or_exit()
        if not config.profiles:
            console.print("[red]Error:[/] No profiles configured.")
            raise typer.Exit(1)
        run_sidebar(config.profiles[0], all_profiles=config.profiles)
    else:
        if profile_name is None:
            console.print("[red]Error:[/] Profile name required (or use --all).")
            raise typer.Exit(1)
        config = load_config_or_exit()
        profile = find_profile(config, profile_name)
        if profile is None:
            console.print(f"[red]Error:[/] Profile {profile_name.upper()} not found.")
            raise typer.Exit(1)
        if project is not None:
            from hq.scope import project_key, select_project
            try:
                selected = select_project(profile, project)
            except ValueError as exc:
                console.print(f"[red]Error:[/] {exc}")
                raise typer.Exit(1)
            key = project_key(profile, selected)
            scoped = profile.model_copy(update={"projects": [selected]})
            run_sidebar(scoped, runtime_key=key)
        else:
            run_sidebar(profile)


def entry_point() -> None:
    """Entry point registered in pyproject.toml [project.scripts]."""
    app()
