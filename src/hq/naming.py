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

# Legacy shared labels file (used by single-process installs before per-profile fix)
_LEGACY_LABELS_FILE = Path.home() / ".config" / "hq" / "session_labels.json"

# Keep for backward compat with tests that patch _LABELS_FILE directly
_LABELS_FILE = _LEGACY_LABELS_FILE


def _labels_file(profile_name: str) -> Path:
    """Return the per-profile labels file path.

    Each profile writes to its own file so concurrent sidebar processes
    (one per profile) never overwrite each other's data.
    """
    return Path.home() / ".config" / "hq" / f"session_labels_{profile_name}.json"


def _load_from_file(path: Path) -> tuple[dict[str, str], set[str]] | None:
    """Read and parse one labels file.  Returns None on missing / corrupt file."""
    try:
        if path.exists():
            data = json.loads(path.read_text())
            if isinstance(data, dict) and "labels" in data:
                labels = data.get("labels", {})
                manual = set(data.get("manual_labels", []))
                return labels, manual
            # Migration: old flat-dict format — treat all as manual
            if isinstance(data, dict):
                return data, set(data.keys())
    except (json.JSONDecodeError, OSError):
        pass
    return None


def load_session_labels(profile_name: str = "") -> tuple[dict[str, str], set[str]]:
    """Load persisted session labels and manual flags from disk.

    Returns (labels_dict, manual_set). The manual_set contains window names
    whose labels were explicitly set by the user (R rename) or AI naming (N).

    When ``profile_name`` is provided, reads from the per-profile file
    (``session_labels_{profile_name}.json``).  Falls back to the legacy shared
    file for one-time migration if the per-profile file doesn't exist yet.

    Handles migration from the old flat-dict format (all labels treated as manual).
    """
    if profile_name:
        result = _load_from_file(_labels_file(profile_name))
        if result is not None:
            return result
        # Per-profile file absent — try legacy shared file for migration
        result = _load_from_file(_LEGACY_LABELS_FILE)
        if result is not None:
            return result
        return {}, set()

    # Fallback: no profile_name — use legacy shared file (tests / old callers)
    result = _load_from_file(_LEGACY_LABELS_FILE)
    return result if result is not None else ({}, set())


def save_session_labels(
    labels: dict[str, str],
    manual_labels: set[str] | None = None,
    profile_name: str = "",
) -> None:
    """Persist session labels and manual flags to disk.

    Args:
        labels: All session labels (manual + auto-resolved).
        manual_labels: Window names with manually set labels. If None,
            all labels are assumed manual (backward compat).
        profile_name: When provided, writes to the per-profile file so
            concurrent sidebar processes don't overwrite each other.
    """
    target = _labels_file(profile_name) if profile_name else _LEGACY_LABELS_FILE
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if manual_labels is None:
            manual_labels = set(labels.keys())
        data = {
            "labels": labels,
            "manual_labels": sorted(manual_labels & set(labels.keys())),
        }
        target.write_text(json.dumps(data, indent=2))
    except OSError:
        pass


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
        "Reply with exactly 3 lowercase words (no punctuation, no verbs, no gerunds) "
        "that label this coding session's topic. Use only nouns and adjectives. "
        "Examples: 'customer wait times', 'sidebar rendering fix', 'api auth tokens'.\n\n"
        f"Session context: {context}"
    )
    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=60,
            cwd="/tmp",
            start_new_session=True,  # detach from parent process group
        )
        if result.returncode == 0:
            return result.stdout.strip()[:50]
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None


def request_ai_name(window_name: str, jsonl_path: Path, state: SidebarState | None = None) -> None:
    """Submit a background AI naming request for window_name.

    If a request is already in flight, cancels/replaces it (best effort —
    the running thread may not actually stop, but the result will be discarded).
    If the JSONL context is empty, sets label to "new session".
    """
    if window_name in _pending_names:
        existing = _pending_names.pop(window_name)
        existing.cancel()  # best effort — may already be running

    context = extract_naming_context(jsonl_path)
    if not context:
        if state is not None:
            state.session_labels[window_name] = "new session"
            state.manual_labels.add(window_name)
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
            # Allow update when:
            # - window has no manual label (normal AI naming path), OR
            # - label is currently "naming..." meaning the user explicitly pressed N
            #   to request a fresh AI name (manual flag is preserved from before N was pressed)
            currently_naming = state.session_labels.get(window_name) == "naming..."
            if label is not None and (window_name not in state.manual_labels or currently_naming):
                state.session_labels[window_name] = label
                state.manual_labels.add(window_name)
                profile_name = getattr(state, "profile_name", "")
                save_session_labels(state.session_labels, state.manual_labels, profile_name)
            elif label is None and currently_naming:
                # AI naming failed — restore the window to its tmux ID display
                # by removing the placeholder, so the fallback display_wname is used
                state.session_labels.pop(window_name, None)
        except Exception:
            pass  # silently skip on error


def is_pending(window_name: str) -> bool:
    """Return True if there is an in-flight AI naming request for window_name."""
    return window_name in _pending_names and not _pending_names[window_name].done()
