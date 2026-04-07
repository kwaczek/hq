"""Doctor command: verify all HQ preconditions."""

import asyncio
import importlib.metadata
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psutil
from rich.console import Console

console = Console()

ITERM2_SOCKET = (
    Path.home() / "Library" / "Application Support" / "iTerm2" / "private" / "socket"
)

REQUIRED_PACKAGES = ["iterm2", "typer", "rich", "ruamel.yaml", "pydantic", "psutil"]

CHECK_PASS = "[green]OK [/green]"
CHECK_FAIL = "[red]FAIL[/red]"


@dataclass
class CheckResult:
    """Result of a single doctor check."""

    name: str
    ok: bool
    hint: str | None = None


def check_iterm2_running() -> CheckResult:
    """Check if iTerm2 process is running via psutil."""
    running = any(
        "iTerm2" in (p.info["name"] or "")
        for p in psutil.process_iter(["name"])
    )
    return CheckResult(
        name="iTerm2 running",
        ok=running,
        hint="Open iTerm2.app" if not running else None,
    )


async def _probe_iterm2_socket() -> bool:
    """Probe the iTerm2 Python API unix socket with a 2-second timeout."""
    if not ITERM2_SOCKET.exists():
        return False
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(str(ITERM2_SOCKET)),
            timeout=2.0,
        )
        writer.close()
        await writer.wait_closed()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


def check_iterm2_api() -> CheckResult:
    """Check if iTerm2 Python API is reachable via unix socket probe.

    IMPORTANT: Do NOT use iterm2.run_until_complete() here — it calls
    sys.exit(1) on connection failure, which cannot be caught.
    """
    ok = asyncio.run(_probe_iterm2_socket())
    return CheckResult(
        name="iTerm2 Python API enabled",
        ok=ok,
        hint="Enable in iTerm2 > Settings > General > Magic > Enable Python API"
        if not ok
        else None,
    )


def check_tmux() -> CheckResult:
    """Check if tmux is installed by running tmux -V."""
    try:
        result = subprocess.run(
            ["tmux", "-V"], capture_output=True, text=True, timeout=5
        )
        ok = result.returncode == 0
    except FileNotFoundError:
        ok = False
    return CheckResult(
        name="tmux installed",
        ok=ok,
        hint="Install with: brew install tmux" if not ok else None,
    )


def check_dependencies() -> CheckResult:
    """Check that all required Python packages are installed."""
    missing: list[str] = []
    for pkg in REQUIRED_PACKAGES:
        try:
            importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            missing.append(pkg)
    ok = len(missing) == 0
    return CheckResult(
        name="Python dependencies",
        ok=ok,
        hint=f"Run: uv sync  (missing: {', '.join(missing)})" if not ok else None,
    )


def run_doctor() -> list[CheckResult]:
    """Run all doctor checks and print Rich-formatted results.

    Returns the list of CheckResult for programmatic use (e.g., testing).
    """
    checks = [
        check_iterm2_running(),
        check_iterm2_api(),
        check_tmux(),
        check_dependencies(),
    ]

    console.print()
    console.print("[bold]HQ Doctor[/bold]")
    console.print()

    for check in checks:
        status = CHECK_PASS if check.ok else CHECK_FAIL
        console.print(f"  {status} {check.name}")
        if check.hint and not check.ok:
            console.print(f"    [yellow]-> {check.hint}[/yellow]")

    console.print()
    all_ok = all(c.ok for c in checks)
    if all_ok:
        console.print("[green]All checks passed.[/green]")
    else:
        failed = sum(1 for c in checks if not c.ok)
        console.print(f"[red]{failed} check(s) failed.[/red]")

    return checks
