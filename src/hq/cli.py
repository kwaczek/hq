"""HQ CLI entry point."""

from typing import Annotated, Optional

import typer

from hq import __version__
from hq.profile_cli import profile_app
from hq.project_cli import project_app

app = typer.Typer(no_args_is_help=True)
app.add_typer(profile_app, name="profile")
app.add_typer(project_app, name="project")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"hq {__version__}")
        raise typer.Exit()


@app.callback()
def main(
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
    """HQ - Agent Session Headquarters"""


@app.command()
def doctor() -> None:
    """Check all preconditions: iTerm2, Python API, tmux, dependencies."""
    from hq.doctor import run_doctor

    checks = run_doctor()
    all_ok = all(c.ok for c in checks)
    raise typer.Exit(code=0 if all_ok else 1)


def entry_point() -> None:
    """Entry point registered in pyproject.toml [project.scripts]."""
    app()
