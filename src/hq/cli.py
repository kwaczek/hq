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
        # `hq --host titan PROFILE`: keep the leading option out of the way of
        # the profile detection below and hand it back to click afterwards.
        host_args: list[str] = []
        if len(args) >= 2 and args[0] in ("--host", "-H"):
            host_args, args = list(args[:2]), list(args[2:])
        elif args and args[0].startswith("--host="):
            host_args, args = [args[0]], list(args[1:])
        return super().parse_args(ctx, host_args + self._extract_profile(ctx, args))

    def _extract_profile(self, ctx: click.Context, args: list[str]) -> list[str]:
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
        return args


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
    host: Annotated[
        Optional[str],
        typer.Option(
            "--host", "-H",
            help="Open the window here, backed by hq sessions on another Mac over SSH.",
        ),
    ] = None,
) -> None:
    """HQ - Agent Session Headquarters

    Run without arguments to pick a profile interactively.
    Run with a profile and optional project: hq PERSONAL [PROJECT]
    Add --host NAME to work with the sessions of another Mac: hq --host titan WORK
    """
    if ctx.invoked_subcommand is not None:
        return
    profile_name: str | None = None
    if ctx.obj and isinstance(ctx.obj, dict):
        profile_name = ctx.obj.get("profile_name")
    if host is not None:
        from hq.remote import launch_remote

        project_name = ctx.obj.get("project_name") if isinstance(ctx.obj, dict) else None
        launch_remote(host, profile_name, project_name)
        return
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
    view: Annotated[Optional[str], typer.Option("--view", help="Remote view key")] = None,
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
            if not _view_matches(view, key):
                console.print("[red]Error:[/] --view does not belong to this project.")
                raise typer.Exit(1)
            run_sidebar(scoped, runtime_key=view or key)
        elif view is not None:
            if not _view_matches(view, profile.name):
                console.print("[red]Error:[/] --view does not belong to this profile.")
                raise typer.Exit(1)
            run_sidebar(profile, runtime_key=view, project_scoped=False)
        else:
            run_sidebar(profile)


def _view_matches(view: str | None, base_key: str) -> bool:
    """A view key is the profile/project key plus --REMOTE--<client>."""
    import re

    from hq.remote import VIEW_MARK

    if view is None:
        return True
    prefix = base_key + VIEW_MARK
    return view.startswith(prefix) and re.fullmatch(r"[A-Z0-9_]+", view[len(prefix):]) is not None


remote_app = typer.Typer(hidden=True)
app.add_typer(remote_app, name="_remote", hidden=True)


@remote_app.command("profiles")
def _remote_profiles() -> None:
    """Internal: list profiles for a remote client."""
    from hq.remote import RemoteError, list_profiles, print_json

    try:
        print_json(list_profiles())
    except RemoteError as exc:
        print_json({"error": str(exc)})
        raise typer.Exit(1)


@remote_app.command("prepare")
def _remote_prepare(
    profile_name: Annotated[str, typer.Argument()],
    client: Annotated[str, typer.Option("--client")],
    project: Annotated[Optional[str], typer.Option("--project")] = None,
) -> None:
    """Internal: create the tmux view of a remote client."""
    from hq.remote import RemoteError, prepare_view, print_json

    try:
        print_json(prepare_view(profile_name, project, client))
    except RemoteError as exc:
        print_json({"error": str(exc)})
        raise typer.Exit(1)


@app.command(
    "_pane", hidden=True,
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def _pane_cmd(ctx: typer.Context) -> None:
    """Internal: run a command in this iTerm2 pane and serve its focus requests."""
    from hq.panefocus import run_pane

    raise typer.Exit(run_pane(list(ctx.args)))


def entry_point() -> None:
    """Entry point registered in pyproject.toml [project.scripts]."""
    app()
