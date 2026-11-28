"""Remote views: the local iTerm2 layout backed by hq and tmux on another host.

Client side (`hq --host HOST [PROFILE] [PROJECT]`) asks the host to prepare a
view, then opens the usual two-pane window whose panes are ssh connections.
Host side (`hq _remote ...`) owns the tmux work: every client gets its own
session grouped with the profile session, so it shares the windows (agents)
but keeps an independent selection, exactly like project views.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from rich.console import Console
from rich.prompt import Prompt

from hq import __version__

if TYPE_CHECKING:
    import iterm2

    from hq.models import RemoteHost

VIEW_MARK = "--REMOTE--"
JSON_MARK = "HQ-REMOTE-JSON "
# A just-prepared view is unattached until its right pane connects.
STALE_GRACE_SECONDS = 60


class RemoteError(Exception):
    pass


# ---------------------------------------------------------------------------
# Naming
# ---------------------------------------------------------------------------


def client_id(hostname: str) -> str:
    """Stable, tmux/shell/file-safe id of a client machine."""
    short = hostname.split(".")[0].upper()
    return re.sub(r"[^A-Z0-9_]", "_", short).strip("_") or "CLIENT"


def view_key(base_key: str, client: str) -> str:
    return f"{base_key}{VIEW_MARK}{client_id(client)}"


def is_view_session(session_name: str) -> bool:
    return session_name.startswith("hq-") and VIEW_MARK in session_name


def base_session_of(session_name: str) -> str:
    """hq-WORK--PROJECT--X--REMOTE--MBP -> hq-WORK (the session that owns the windows)."""
    return session_name.split(VIEW_MARK)[0].split("--PROJECT--")[0]


# ---------------------------------------------------------------------------
# Host side
# ---------------------------------------------------------------------------


def _has_session(server: object, name: str) -> bool:
    return server.cmd("has-session", "-t", f"={name}").returncode == 0  # type: ignore[attr-defined]


def _stop_view_sidebar(key: str) -> None:
    """Stop the sidebar of a view whose connection is gone; drop its PID file and FIFO."""
    from hq.sidebar import _fifo_path
    from hq.state import clear_pid, is_instance_running, read_pid

    pid = read_pid(key)
    if pid is not None and is_instance_running(key):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    clear_pid(key)
    try:
        _fifo_path(key).unlink(missing_ok=True)
    except OSError:
        pass


def sweep_stale_views(server: object, *, keep: str | None = None, now: float | None = None) -> list[str]:
    """Kill remote view sessions nobody is attached to. Returns the killed names.

    Only the view goes away: its windows stay linked to the profile session.
    A view whose profile session is gone is left alone, because then the view
    would be the last owner of the windows and killing it would kill agents.
    """
    result = server.cmd(  # type: ignore[attr-defined]
        "list-sessions", "-F", "#{session_name}\t#{session_attached}\t#{session_created}",
    )
    if result.returncode:
        return []
    now = time.time() if now is None else now
    rows = [line.split("\t") for line in result.stdout]
    names = {row[0] for row in rows}
    killed = []
    for row in rows:
        if len(row) != 3:
            continue
        name, attached, created = row
        if not is_view_session(name) or name == keep or attached != "0":
            continue
        if base_session_of(name) not in names:
            continue
        try:
            if now - int(created) < STALE_GRACE_SECONDS:
                continue
        except ValueError:
            continue
        if server.cmd("kill-session", "-t", f"={name}").returncode == 0:  # type: ignore[attr-defined]
            _stop_view_sidebar(name.removeprefix("hq-"))
            killed.append(name)
    return killed


def prepare_view(profile_name: str, project_name: str | None, client: str) -> dict:
    """Create (or reset) this client's view of a profile. Never touches agents."""
    import libtmux

    from hq.config import ConfigError, find_profile, load_config

    try:
        config = load_config()
    except ConfigError as exc:
        raise RemoteError(str(exc)) from exc
    profile = find_profile(config, profile_name)
    if profile is None:
        raise RemoteError(f"Profile {profile_name.upper()} not found on this host.")

    base_key = profile.name
    project = None
    if project_name is not None:
        from hq.scope import project_key, select_project
        try:
            project = select_project(profile, project_name)
        except ValueError as exc:
            raise RemoteError(str(exc)) from exc
        base_key = project_key(profile, project)
    key = view_key(base_key, client)
    target = f"hq-{key}"

    server = libtmux.Server()
    sweep_stale_views(server, keep=target)
    # A previous connection of this client may still look alive to tmux (ssh
    # that never noticed the network went away). The new one replaces it.
    if _has_session(server, target):
        server.cmd("detach-client", "-s", f"={target}")
    _stop_view_sidebar(key)

    if project is not None:
        from hq.launcher import _ensure_project_session
        _ensure_project_session(profile.name, key, project.name)
    else:
        base = f"hq-{profile.name}"
        if not _has_session(server, base):
            created = server.cmd("new-session", "-d", "-s", base, "-n", "__hq_welcome__")
            if created.returncode:
                raise RemoteError("Could not create tmux session: " + " ".join(created.stderr))
        if not _has_session(server, target):
            created = server.cmd("new-session", "-d", "-s", target, "-t", base)
            if created.returncode:
                raise RemoteError("Could not create view session: " + " ".join(created.stderr))

    return {
        "version": __version__,
        "key": key,
        "profile": profile.name,
        "project": project.name if project is not None else None,
    }


def list_profiles() -> list[dict]:
    from hq.config import ConfigError, load_config

    try:
        config = load_config()
    except ConfigError as exc:
        raise RemoteError(str(exc)) from exc
    return [
        {"name": p.name, "color": p.color, "root": p.root, "projects": len(p.projects)}
        for p in config.profiles
    ]


def print_json(payload: object) -> None:
    # Marker line: the client ignores anything a login shell prints around it.
    print(JSON_MARK + json.dumps(payload))


# ---------------------------------------------------------------------------
# Client side
# ---------------------------------------------------------------------------

SSH_OPTIONS = ["-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3"]


def host_settings(host: str) -> tuple[str, "RemoteHost"]:
    """Return (ssh destination, settings) for a host alias. Works without any config."""
    from hq.models import RemoteHost

    settings = RemoteHost()
    try:
        from hq.config import load_config
        settings = load_config().hosts.get(host, settings)
    except Exception:  # noqa: BLE001 - a broken local config must not block remote use
        pass
    return settings.ssh or host, settings


def remote_command(settings: "RemoteHost", argv: list[str], *, env: dict[str, str] | None = None) -> str:
    """Shell command line for the host that does not depend on its rc files.

    Non-interactive ssh gets a minimal PATH (no Homebrew, no ~/.local/bin), so
    the directories hq and tmux live in are prepended explicitly.
    """
    parts = ["PATH=" + ":".join(_quote(d) for d in settings.path) + ':"$PATH"',
             'LANG="${LANG:-en_US.UTF-8}"']
    parts += [f"{k}={shlex.quote(v)}" for k, v in (env or {}).items()]
    words = [_quote(argv[0]), *(a if a == "\\;" else _quote(a) for a in argv[1:])]
    return "export " + " ".join(parts) + "; exec " + " ".join(words)


def _quote(word: str) -> str:
    """Quote for the host's login shell (zsh): ~/ still expands, =word never does."""
    if word.startswith("~/"):
        return '"$HOME"' + shlex.quote(word[1:])
    quoted = shlex.quote(word)
    # zsh expands an unquoted leading "=" to a command path (tmux "=session" targets).
    return f"'{word}'" if quoted == word and word.startswith("=") else quoted


def _ssh_json(dest: str, settings: "RemoteHost", argv: list[str]) -> object:
    command = remote_command(settings, [settings.hq, *argv])
    try:
        result = subprocess.run(  # noqa: S603
            ["ssh", *SSH_OPTIONS, "-o", "ConnectTimeout=10", dest, command],
            capture_output=True, text=True, timeout=45, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        raise RemoteError(f"ssh {dest} timed out.") from exc
    for line in reversed(result.stdout.splitlines()):
        if line.startswith(JSON_MARK):
            payload = json.loads(line[len(JSON_MARK):])
            if isinstance(payload, dict) and "error" in payload:
                raise RemoteError(payload["error"])
            return payload
    detail = (result.stderr or result.stdout).strip() or f"exit code {result.returncode}"
    raise RemoteError(f"ssh {dest} failed: {detail}")


def _pick_profile(profiles: list[dict], host: str) -> str:
    from hq.sidebar import rich_color

    console = Console()
    if not profiles:
        raise RemoteError(f"No profiles configured on {host}.")
    console.print(f"\nProfiles on {host}:\n")
    for i, prof in enumerate(profiles, 1):
        rc = rich_color(prof["color"])
        console.print(
            f"  {i}. [{rc}]●[/{rc}] {prof['name']}   {prof['root']}   {prof['projects']} projects"
        )
    console.print()
    choice = Prompt.ask("Select profile (number or name)").strip()
    if choice.isdigit() and 1 <= int(choice) <= len(profiles):
        return profiles[int(choice) - 1]["name"]
    for prof in profiles:
        if prof["name"] == choice.upper():
            return prof["name"]
    raise RemoteError(f"Profile '{choice}' not found on {host}.")


def pane_commands(
    dest: str, settings: "RemoteHost", view: dict, *, hq_bin: str,
) -> tuple[str, str]:
    """Shell lines for the (sidebar, tmux) panes of a remote view."""
    from hq.panefocus import ENV_FLAG

    sidebar = [settings.hq, "_sidebar", view["profile"], "--view", view["key"]]
    if view.get("project"):
        sidebar += ["--project", view["project"]]
    ssh = ["ssh", "-t", *SSH_OPTIONS, dest]
    left = shlex.join([
        hq_bin, "_pane", "--", *ssh, remote_command(settings, sidebar, env={ENV_FLAG: "osc"}),
    ])
    # The view disappears when its client does (window closed, connection lost).
    # keep-last (tmux >= 3.4) only destroys a session that shares its windows
    # with another one, so the view can never take the agents down with it.
    # Set from the attached client: on a detached session the option would
    # destroy the view before anyone could attach.
    attach = ["tmux", "-u", "attach-session", "-t", f"=hq-{view['key']}",
              "\\;", "set-option", "destroy-unattached", "keep-last"]
    right = shlex.join([*ssh, remote_command(settings, attach)])
    return left, right


async def _open_window(
    connection: "iterm2.Connection", window_key: str, left_command: str, right_command: str,
) -> None:
    import iterm2

    from hq.launcher import _focus_existing_window

    if await _focus_existing_window(connection, window_key):
        return
    app = await iterm2.async_get_app(connection)
    window = await iterm2.Window.async_create(connection)
    tab = window.current_tab
    right_session = tab.current_session
    await window.async_set_variable("user.hq_profile", window_key)
    left_session = await right_session.async_split_pane(vertical=True, before=True)
    refreshed = app.get_session_by_id(right_session.session_id)
    if refreshed is not None:
        grid = refreshed.grid_size
        left_session.preferred_size = iterm2.util.Size(max(30, int(grid.width * 0.60)), grid.height)
        await tab.async_update_layout()
    await left_session.async_send_text(left_command + "\n")
    await right_session.async_send_text(right_command + "\n")


def launch_remote(host: str, profile_name: str | None, project_name: str | None) -> None:
    """Open the HQ window locally with both panes running on *host*."""
    import iterm2

    from hq.doctor import check_iterm2_api, check_iterm2_running

    console = Console()
    for check in (check_iterm2_running(), check_iterm2_api()):
        if not check.ok:
            console.print(f"[red]Error:[/] {check.name} failed. {check.hint or ''}")
            raise SystemExit(1)

    dest, settings = host_settings(host)
    try:
        if profile_name is None:
            profile_name = _pick_profile(_ssh_json(dest, settings, ["_remote", "profiles"]), host)  # type: ignore[arg-type]
        argv = ["_remote", "prepare", profile_name, "--client", socket.gethostname()]
        if project_name is not None:
            argv += ["--project", project_name]
        view = _ssh_json(dest, settings, argv)
    except RemoteError as exc:
        console.print(f"[red]Error:[/] {exc}")
        raise SystemExit(1) from exc
    assert isinstance(view, dict)
    if view.get("version") != __version__:
        console.print(
            f"[yellow]Warning:[/] hq {view.get('version')} on {host}, {__version__} here. "
            "Keep both installs on the same version."
        )

    hq_bin = str(Path(sys.executable).parent / "hq")
    left, right = pane_commands(dest, settings, view, hq_bin=hq_bin)

    async def _launch(connection: "iterm2.Connection") -> None:
        await _open_window(connection, f"{host}:{view['key']}", left, right)

    iterm2.run_until_complete(_launch, True)
