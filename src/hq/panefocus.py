"""Pane focus switching that works across SSH.

A sidebar running on another host cannot script the local iTerm2. Instead it
prints a custom iTerm2 control sequence; the bytes travel through ssh to the
terminal that displays the pane. ``run_pane`` wraps the command of that pane
on the local side, listens for the sequence through the iTerm2 Python API and
moves focus to the requested pane of the same tab.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys

# Shared "sender identity" of the control sequence (iTerm2 calls it a secret;
# all it guards here is a focus change inside our own tab).
IDENTITY = "hq"
FOCUS_SELF = "focus-self"    # the pane that printed the sequence (the sidebar)
FOCUS_OTHER = "focus-other"  # the other pane of its tab (the tmux panel)
# Set in the environment of a sidebar whose terminal is an `hq _pane` wrapper.
ENV_FLAG = "HQ_PANE_FOCUS"


def remote_focus_enabled() -> bool:
    return os.environ.get(ENV_FLAG) == "osc"


def focus_sequence(payload: str) -> str:
    return f"\033]1337;Custom=id={IDENTITY}:{payload}\a"


def emit_focus(payload: str) -> None:
    """Ask the terminal showing this pane to focus it (FOCUS_SELF) or its neighbour."""
    try:
        # /dev/tty, not stdout: Rich Live owns stdout and buffers its frames.
        with open("/dev/tty", "w") as tty:
            tty.write(focus_sequence(payload))
    except OSError:
        pass


def _own_session_id() -> str | None:
    # iTerm2 exports e.g. "w0t0p1:6C1A...-UUID" into every session it starts.
    value = os.environ.get("ITERM_SESSION_ID", "")
    return value.rsplit(":", 1)[-1] or None


async def _focus_pane(app: object, session_id: str, payload: str) -> bool:
    for window in app.terminal_windows:  # type: ignore[attr-defined]
        for tab in window.tabs:
            sessions = tab.sessions
            if any(s.session_id == session_id for s in sessions):
                wanted = (lambda s: s.session_id == session_id) if payload == FOCUS_SELF \
                    else (lambda s: s.session_id != session_id)
                target = next((s for s in sessions if wanted(s)), None)
                if target is None:
                    return False
                await target.async_activate()
                return True
    return False


async def _watch_focus_requests(session_id: str) -> None:
    import iterm2

    connection = await iterm2.Connection.async_create()
    app = await iterm2.async_get_app(connection)
    async with iterm2.CustomControlSequenceMonitor(
        connection, IDENTITY, rf"^({FOCUS_SELF}|{FOCUS_OTHER})$", session_id,
    ) as monitor:
        while True:
            match = await monitor.async_get()
            await _focus_pane(app, session_id, match.group(1))


async def _run(argv: list[str]) -> int:
    session_id = _own_session_id()
    watcher: asyncio.Task | None = None
    if session_id is not None:
        watcher = asyncio.ensure_future(_watch_focus_requests(session_id))
    # The child shares our terminal and foreground process group, so it gets
    # Ctrl-C and resizes directly; the wrapper only has to outlive it.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    child = await asyncio.create_subprocess_exec(*argv)
    code = await child.wait()
    if watcher is not None:
        watcher.cancel()
        try:
            await watcher
        except BaseException:  # noqa: BLE001 - no iTerm2 API just means no focus switching
            pass
    return code


def run_pane(argv: list[str]) -> int:
    """Run *argv* in this pane and serve its focus requests. Returns its exit code."""
    if not argv:
        print("hq _pane: command required", file=sys.stderr)
        return 2
    try:
        return asyncio.run(_run(argv))
    except FileNotFoundError:
        print(f"hq _pane: command not found: {argv[0]}", file=sys.stderr)
        return 127
