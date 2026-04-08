"""JSONL session parsing and display formatting."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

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

    Claude encodes paths by replacing '/' with '-'.
    e.g. /Users/miro/Workspace/PERSONAL/hq -> -Users-miro-Workspace-PERSONAL-hq
    """
    key = project_absolute_path.replace("/", "-")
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


def get_session_topic(
    project_path: str,
    session_id_prefix: str | None = None,
) -> str | None:
    """Extract the last real user message from a Claude Code JSONL session file.

    Args:
        project_path: Absolute path to the project directory.
        session_id_prefix: Optional prefix (typically 6-8 chars) to match against
            JSONL filenames. If provided, globs for ``{prefix}*.jsonl``. If None
            or no match, picks the most recently modified JSONL file.

    Returns:
        The last non-meta, non-list, non-command-tag user message content,
        stripped, newlines replaced with spaces, truncated to 30 chars.
        Returns None if no matching file, no valid message, or on any error.
    """
    try:
        claude_dir = project_claude_dir(project_path)
        if not claude_dir.exists():
            return None

        # Resolve target JSONL file
        target: Path | None = None
        if session_id_prefix:
            matches = sorted(
                claude_dir.glob(f"{session_id_prefix}*.jsonl"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if matches:
                target = matches[0]

        if target is None:
            # Fall back to most recently modified JSONL in directory
            all_files = sorted(
                claude_dir.glob("*.jsonl"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            if not all_files:
                return None
            target = all_files[0]

        # Read and scan the JSONL for the last valid user message
        last_topic: str | None = None
        for raw in target.read_text().splitlines():
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue

            if entry.get("type") != "user":
                continue
            if entry.get("isMeta", False):
                continue

            # Extract content from message dict or direct string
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

            # Must be a string at this point
            if not isinstance(content, str):
                continue

            # Skip command-name XML tags
            if "<command-name>" in content:
                continue

            # Clean and truncate
            cleaned = content.strip().replace("\n", " ")
            if not cleaned:
                continue
            last_topic = cleaned[:30]

        return last_topic

    except Exception:
        pass

    return None


def format_session_entry(info: SessionInfo, selected: bool) -> str:
    """Format a SessionInfo for display in the resume list (UI-SPEC State 3).

    Format: [style]{prefix} {MM-DD HH:MM}  {duration_mins}m  {N} msgs  {prompt}[/style]
    """
    duration_mins = int((info.last_ts - info.first_ts).total_seconds() / 60)
    ts_display = info.last_ts.strftime("%m-%d %H:%M")
    if info.last_prompt:
        prompt_preview = info.last_prompt[:30].replace("\n", " ")
    else:
        prompt_preview = "\u2014"  # em dash

    style = "bold" if selected else "dim"
    prefix = ">" if selected else " "
    return (
        f"[{style}]{prefix} {ts_display}  {duration_mins}m  "
        f"{info.user_msg_count} msgs  {prompt_preview}[/{style}]"
    )
