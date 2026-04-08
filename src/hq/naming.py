"""AI-powered session naming via background claude -p calls."""

from __future__ import annotations

import json
import shutil
import subprocess
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hq.sidebar import SidebarState

# Module-level thread pool — 2 workers handles up to 2 concurrent naming requests
_naming_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai-namer")

# Maps window_name -> in-flight Future
_pending_names: dict[str, Future] = {}  # type: ignore[type-arg]


def extract_naming_context(jsonl_path: Path, max_messages: int = 3) -> str:
    """Extract first N real user messages from a JSONL session file.

    Reads lines from the JSONL, skips meta entries, system entries, and
    tool-result list content. Returns up to max_messages user messages
    (each truncated to 200 chars) joined with ' | '.

    Returns "" on any error or when no matching messages are found.
    """
    try:
        messages: list[str] = []
        for raw in jsonl_path.read_text().splitlines():
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue

            if entry.get("type") != "user":
                continue
            if entry.get("isMeta", False):
                continue

            # Extract content from message dict or direct fields
            message = entry.get("message")
            if isinstance(message, dict):
                content = message.get("content")
            elif isinstance(message, str):
                content = message
            else:
                content = entry.get("content")

            # Skip list content (tool results)
            if isinstance(content, list):
                continue

            # Must be a string
            if not isinstance(content, str):
                continue

            # Skip command/notification XML tags
            if "<command-name>" in content or "<task-notification>" in content:
                continue

            cleaned = content.strip().replace("\n", " ")
            if not cleaned:
                continue

            messages.append(cleaned[:200])
            if len(messages) >= max_messages:
                break

        return " | ".join(messages)

    except Exception:
        return ""


def _run_claude_naming(context: str) -> str | None:
    """Blocking function: runs claude -p to generate a 4-word session name.

    Returns the stripped output (up to 50 chars) if successful, None otherwise.
    Always runs with cwd="/tmp" to avoid polluting any project's JSONL directory.
    """
    if shutil.which("claude") is None:
        return None

    prompt = (
        "Reply with exactly 4 words (no punctuation) that describe what this "
        "coding session is working on.\n\n"
        f"Session context: {context}"
    )
    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=20,
            cwd="/tmp",
        )
        if result.returncode == 0:
            return result.stdout.strip()[:50]
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None


def request_ai_name(window_name: str, jsonl_path: Path) -> None:
    """Submit a background AI naming request for window_name.

    If a request is already in flight, cancels/replaces it (best effort —
    the running thread may not actually stop, but the result will be discarded).
    If the JSONL context is empty, does nothing.
    """
    if window_name in _pending_names:
        existing = _pending_names.pop(window_name)
        existing.cancel()  # best effort — may already be running

    context = extract_naming_context(jsonl_path)
    if not context:
        return

    future = _naming_executor.submit(_run_claude_naming, context)
    _pending_names[window_name] = future


def collect_ai_names(state: SidebarState) -> None:
    """Collect completed AI naming futures and update state.session_labels.

    Iterates _pending_names for done futures, pops them, and updates
    state.session_labels if the label is not None and the window has no
    manual label.
    """
    done_windows = [wn for wn, f in _pending_names.items() if f.done()]
    for window_name in done_windows:
        future = _pending_names.pop(window_name)
        try:
            label = future.result()
            if label is not None and window_name not in state.manual_labels:
                state.session_labels[window_name] = label
        except Exception:
            pass  # silently skip on error


def is_pending(window_name: str) -> bool:
    """Return True if there is an in-flight AI naming request for window_name."""
    return window_name in _pending_names and not _pending_names[window_name].done()
