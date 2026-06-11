"""JSONL session parsing and display formatting."""

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from rich.markup import escape

CLAUDE_PROJECTS_DIR = Path.home() / ".claude" / "projects"

_TS_FORMAT_UTC = "%Y-%m-%dT%H:%M:%S.%fZ"
_TS_FORMAT_TZ = "%Y-%m-%dT%H:%M:%S.%f%z"


@dataclass
class SessionInfo:
    session_id: str
    first_ts: datetime
    last_ts: datetime
    user_msg_count: int
    last_prompt: str


def project_claude_dir(project_absolute_path: str) -> Path:
    """Return the ~/.claude/projects/ directory for a given absolute project path.

    Claude encodes every character outside [A-Za-z0-9-] as '-', not just '/'.
    e.g. /Users/miro/Workspace/cc_master -> -Users-miro-Workspace-cc-master
    """
    key = re.sub(r"[^A-Za-z0-9-]", "-", project_absolute_path)
    return CLAUDE_PROJECTS_DIR / key


def _parse_timestamp(ts_str: str) -> datetime | None:
    """Parse a Claude JSONL timestamp string to a naive datetime (UTC)."""
    try:
        return datetime.strptime(ts_str, _TS_FORMAT_UTC)
    except ValueError:
        pass
    try:
        dt = datetime.strptime(ts_str, _TS_FORMAT_TZ)
        # Strip tzinfo to keep comparisons consistent (all are UTC)
        return dt.replace(tzinfo=None)
    except ValueError:
        return None


def list_sessions(project_path: str, limit: int = 10) -> list[SessionInfo]:
    """Scan ~/.claude/projects/ JSONL files and return sorted SessionInfo list.

    Sessions are sorted by last_ts descending (most recent first).
    Results are limited to `limit` (default 10, per D-07).

    Threat mitigations (T-03-01, T-03-02):
    - Wraps every json.loads() in try/except JSONDecodeError (T-03-01)
    - Pre-filters files by mtime, scans only top limit*2 files (T-03-02)
    """
    claude_dir = project_claude_dir(project_path)
    if not claude_dir.exists():
        return []

    # Pre-filter: sort by mtime descending, take top limit*2 to avoid scanning
    # thousands of stale files (Pitfall 3 / T-03-02)
    jsonl_files = sorted(
        claude_dir.glob("*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )[: limit * 2]

    sessions = []
    for jsonl_file in jsonl_files:
        session_id = jsonl_file.stem
        timestamps: list[datetime] = []
        user_count = 0
        last_prompt = ""

        for raw in jsonl_file.read_text().splitlines():
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue

            if ts_str := entry.get("timestamp"):
                dt = _parse_timestamp(ts_str)
                if dt is not None:
                    timestamps.append(dt)

            entry_type = entry.get("type")
            if entry_type == "user" and not entry.get("isMeta", False):
                user_count += 1
            if entry_type == "last-prompt":
                last_prompt = entry.get("lastPrompt", "")

        if not timestamps:
            continue

        timestamps.sort()
        sessions.append(
            SessionInfo(
                session_id=session_id,
                first_ts=timestamps[0],
                last_ts=timestamps[-1],
                user_msg_count=user_count,
                last_prompt=last_prompt,
            )
        )

    sessions.sort(key=lambda s: s.last_ts, reverse=True)
    return sessions[:limit]


def format_session_entry(info: SessionInfo, selected: bool) -> str:
    """Format a SessionInfo for display in the resume list (UI-SPEC State 3).

    Format: [style]{prefix} {MM-DD HH:MM}  {duration_mins}m  {N} msgs  {prompt}[/style]
    """
    duration_mins = int((info.last_ts - info.first_ts).total_seconds() / 60)
    ts_display = info.last_ts.strftime("%m-%d %H:%M")
    if info.last_prompt:
        prompt_preview = escape(info.last_prompt[:30].replace("\n", " "))
    else:
        prompt_preview = escape("\u2014")  # em dash

    style = "bold" if selected else "dim"
    prefix = ">" if selected else " "
    return (
        f"[{style}]{prefix} {ts_display}  {duration_mins}m  "
        f"{info.user_msg_count} msgs  {prompt_preview}[/{style}]"
    )
