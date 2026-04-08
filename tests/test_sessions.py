"""Tests for JSONL session parsing, session sorting, and edge cases."""

import json
import pytest
from datetime import datetime, timezone
from pathlib import Path


def _write_jsonl(path: Path, entries: list[dict]) -> None:
    """Write a list of dicts as JSONL to path."""
    with path.open("w") as f:
        for entry in entries:
            f.write(json.dumps(entry) + "\n")


class TestSessionInfoDataclass:
    def test_session_info_has_required_fields(self):
        from hq.sessions import SessionInfo

        fields = SessionInfo.__dataclass_fields__.keys()
        assert "session_id" in fields
        assert "first_ts" in fields
        assert "last_ts" in fields
        assert "user_msg_count" in fields
        assert "last_prompt" in fields

    def test_session_info_construction(self):
        from hq.sessions import SessionInfo

        ts = datetime(2026, 4, 7, 14, 23, 0)
        info = SessionInfo(
            session_id="abc-123",
            first_ts=ts,
            last_ts=ts,
            user_msg_count=5,
            last_prompt="Hello world",
        )
        assert info.session_id == "abc-123"
        assert info.first_ts == ts
        assert info.last_ts == ts
        assert info.user_msg_count == 5
        assert info.last_prompt == "Hello world"


class TestProjectClaudeDir:
    def test_path_conversion_slashes_to_dashes(self):
        from hq.sessions import project_claude_dir, CLAUDE_PROJECTS_DIR

        result = project_claude_dir("/Users/miro/Workspace/PERSONAL/hq")
        expected = CLAUDE_PROJECTS_DIR / "-Users-miro-Workspace-PERSONAL-hq"
        assert result == expected

    def test_path_conversion_simple(self):
        from hq.sessions import project_claude_dir, CLAUDE_PROJECTS_DIR

        result = project_claude_dir("/tmp/proj")
        assert result == CLAUDE_PROJECTS_DIR / "-tmp-proj"


class TestListSessions:
    def test_returns_empty_when_dir_does_not_exist(self, tmp_path, monkeypatch):
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import list_sessions

        result = list_sessions("/nonexistent/project")
        assert result == []

    def test_returns_session_info_from_jsonl(self, tmp_path, monkeypatch):
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import list_sessions

        proj_key = "-tmp-myproject"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        session_file = proj_dir / "sess-001.jsonl"
        _write_jsonl(session_file, [
            {
                "type": "user",
                "timestamp": "2026-04-07T14:00:00.000000Z",
                "isMeta": False,
                "content": "Hello",
            },
            {
                "type": "assistant",
                "timestamp": "2026-04-07T14:01:00.000000Z",
                "content": "Hi there",
            },
            {
                "type": "last-prompt",
                "timestamp": "2026-04-07T14:01:30.000000Z",
                "lastPrompt": "Hello",
            },
        ])

        result = list_sessions("/tmp/myproject")
        assert len(result) == 1
        assert result[0].session_id == "sess-001"
        assert result[0].user_msg_count == 1
        assert result[0].last_prompt == "Hello"
        assert result[0].first_ts == datetime(2026, 4, 7, 14, 0, 0)
        assert result[0].last_ts == datetime(2026, 4, 7, 14, 1, 30)

    def test_sorts_by_last_ts_descending(self, tmp_path, monkeypatch):
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import list_sessions

        proj_key = "-tmp-sorttest"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()

        # Older session
        _write_jsonl(proj_dir / "sess-old.jsonl", [
            {"type": "user", "timestamp": "2026-04-06T10:00:00.000000Z", "isMeta": False},
        ])

        # Newer session
        _write_jsonl(proj_dir / "sess-new.jsonl", [
            {"type": "user", "timestamp": "2026-04-07T10:00:00.000000Z", "isMeta": False},
        ])

        result = list_sessions("/tmp/sorttest")
        assert len(result) == 2
        assert result[0].session_id == "sess-new"
        assert result[1].session_id == "sess-old"

    def test_limits_to_10_by_default(self, tmp_path, monkeypatch):
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import list_sessions

        proj_key = "-tmp-limittest"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()

        for i in range(15):
            _write_jsonl(proj_dir / f"sess-{i:03d}.jsonl", [
                {
                    "type": "user",
                    "timestamp": f"2026-04-07T{i:02d}:00:00.000000Z",
                    "isMeta": False,
                },
            ])

        result = list_sessions("/tmp/limittest")
        assert len(result) == 10

    def test_custom_limit(self, tmp_path, monkeypatch):
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import list_sessions

        proj_key = "-tmp-limitcustom"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()

        for i in range(5):
            _write_jsonl(proj_dir / f"sess-{i}.jsonl", [
                {
                    "type": "user",
                    "timestamp": f"2026-04-0{i+1}T10:00:00.000000Z",
                    "isMeta": False,
                },
            ])

        result = list_sessions("/tmp/limitcustom", limit=3)
        assert len(result) == 3

    def test_skips_jsonl_with_no_valid_timestamps(self, tmp_path, monkeypatch):
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import list_sessions

        proj_key = "-tmp-notimestamp"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()

        _write_jsonl(proj_dir / "no-ts.jsonl", [
            {"type": "user", "content": "no timestamp here"},
        ])

        result = list_sessions("/tmp/notimestamp")
        assert result == []

    def test_handles_malformed_json_lines_gracefully(self, tmp_path, monkeypatch):
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import list_sessions

        proj_key = "-tmp-malformed"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()

        session_file = proj_dir / "malformed.jsonl"
        with session_file.open("w") as f:
            f.write("not valid json\n")
            f.write(json.dumps({"type": "user", "timestamp": "2026-04-07T10:00:00.000000Z", "isMeta": False}) + "\n")
            f.write("{broken}\n")

        result = list_sessions("/tmp/malformed")
        assert len(result) == 1
        assert result[0].user_msg_count == 1

    def test_skips_meta_user_messages(self, tmp_path, monkeypatch):
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import list_sessions

        proj_key = "-tmp-meta"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()

        _write_jsonl(proj_dir / "meta-test.jsonl", [
            {"type": "user", "timestamp": "2026-04-07T10:00:00.000000Z", "isMeta": True},
            {"type": "user", "timestamp": "2026-04-07T10:01:00.000000Z", "isMeta": False},
        ])

        result = list_sessions("/tmp/meta")
        assert result[0].user_msg_count == 1


class TestFormatSessionEntry:
    def _make_session(self, first_ts, last_ts, user_msg_count, last_prompt):
        from hq.sessions import SessionInfo
        return SessionInfo(
            session_id="test-id",
            first_ts=first_ts,
            last_ts=last_ts,
            user_msg_count=user_msg_count,
            last_prompt=last_prompt,
        )

    def test_format_matches_ui_spec(self):
        from hq.sessions import format_session_entry

        info = self._make_session(
            first_ts=datetime(2026, 4, 7, 14, 5, 0),
            last_ts=datetime(2026, 4, 7, 14, 23, 0),
            user_msg_count=12,
            last_prompt="Add the new auth flow",
        )
        result = format_session_entry(info, selected=False)
        assert "04-07 14:23" in result
        assert "18m" in result
        assert "12 msgs" in result
        assert "Add the new auth flow" in result

    def test_selected_uses_bold_style(self):
        from hq.sessions import format_session_entry

        info = self._make_session(
            first_ts=datetime(2026, 4, 7, 14, 0, 0),
            last_ts=datetime(2026, 4, 7, 14, 5, 0),
            user_msg_count=3,
            last_prompt="Fix bug",
        )
        result = format_session_entry(info, selected=True)
        assert "[bold]" in result
        assert ">" in result

    def test_unselected_uses_dim_style(self):
        from hq.sessions import format_session_entry

        info = self._make_session(
            first_ts=datetime(2026, 4, 7, 14, 0, 0),
            last_ts=datetime(2026, 4, 7, 14, 5, 0),
            user_msg_count=3,
            last_prompt="Fix bug",
        )
        result = format_session_entry(info, selected=False)
        assert "[dim]" in result

    def test_last_prompt_truncated_to_30_chars(self):
        from hq.sessions import format_session_entry

        long_prompt = "A" * 50
        info = self._make_session(
            first_ts=datetime(2026, 4, 7, 14, 0, 0),
            last_ts=datetime(2026, 4, 7, 14, 5, 0),
            user_msg_count=1,
            last_prompt=long_prompt,
        )
        result = format_session_entry(info, selected=False)
        assert "A" * 30 in result
        assert "A" * 31 not in result

    def test_empty_last_prompt_shows_em_dash(self):
        from hq.sessions import format_session_entry

        info = self._make_session(
            first_ts=datetime(2026, 4, 7, 14, 0, 0),
            last_ts=datetime(2026, 4, 7, 14, 5, 0),
            user_msg_count=1,
            last_prompt="",
        )
        result = format_session_entry(info, selected=False)
        assert "\u2014" in result

    def test_newlines_replaced_with_space(self):
        from hq.sessions import format_session_entry

        info = self._make_session(
            first_ts=datetime(2026, 4, 7, 14, 0, 0),
            last_ts=datetime(2026, 4, 7, 14, 5, 0),
            user_msg_count=1,
            last_prompt="line one\nline two",
        )
        result = format_session_entry(info, selected=False)
        assert "\n" not in result


class TestGetSessionTopic:
    def test_returns_first_user_message(self, tmp_path, monkeypatch):
        """Returns truncated first real user message from JSONL."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-topictest"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        session_file = proj_dir / "sess-001.jsonl"
        _write_jsonl(session_file, [
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:00:00.000000Z",
                "message": {"role": "user", "content": "fix the sidebar bug"},
            },
        ])

        result = get_session_topic("/tmp/topictest", "sess-001")
        assert result == "fix the sidebar bug"

    def test_returns_none_when_dir_missing(self, tmp_path, monkeypatch):
        """Returns None when project directory does not exist."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        result = get_session_topic("/tmp/nonexistent")
        assert result is None

    def test_returns_none_when_no_matching_jsonl(self, tmp_path, monkeypatch):
        """Returns None when no JSONL file matches the prefix."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-nomatch"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()

        result = get_session_topic("/tmp/nomatch", "xxxxxxxx")
        assert result is None

    def test_skips_meta_messages(self, tmp_path, monkeypatch):
        """Skips isMeta=True messages and finds next real user message."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-metatopic"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        session_file = proj_dir / "sess-meta.jsonl"
        _write_jsonl(session_file, [
            {
                "type": "user",
                "isMeta": True,
                "timestamp": "2026-04-07T14:00:00.000000Z",
                "message": {"role": "user", "content": "meta message skip me"},
            },
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:01:00.000000Z",
                "message": {"role": "user", "content": "real user message"},
            },
        ])

        result = get_session_topic("/tmp/metatopic", "sess-meta")
        assert result == "real user message"

    def test_skips_list_content(self, tmp_path, monkeypatch):
        """Skips messages where content is a list (tool results)."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-listcontent"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        session_file = proj_dir / "sess-list.jsonl"
        _write_jsonl(session_file, [
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:00:00.000000Z",
                "message": {"role": "user", "content": [{"type": "tool_result", "content": "some tool output"}]},
            },
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:01:00.000000Z",
                "message": {"role": "user", "content": "a real text message"},
            },
        ])

        result = get_session_topic("/tmp/listcontent", "sess-list")
        assert result == "a real text message"

    def test_skips_command_name_xml_content(self, tmp_path, monkeypatch):
        """Skips messages whose content contains <command-name> XML tags."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-xmltag"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        session_file = proj_dir / "sess-xml.jsonl"
        _write_jsonl(session_file, [
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:00:00.000000Z",
                "message": {"role": "user", "content": "<command-name>compact</command-name>"},
            },
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:01:00.000000Z",
                "message": {"role": "user", "content": "after the command"},
            },
        ])

        result = get_session_topic("/tmp/xmltag", "sess-xml")
        assert result == "after the command"

    def test_truncates_to_30_chars(self, tmp_path, monkeypatch):
        """Truncates content to 30 characters."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-truncate"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        session_file = proj_dir / "sess-long.jsonl"
        long_msg = "A" * 50
        _write_jsonl(session_file, [
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:00:00.000000Z",
                "message": {"role": "user", "content": long_msg},
            },
        ])

        result = get_session_topic("/tmp/truncate", "sess-long")
        assert result == "A" * 30

    def test_replaces_newlines_with_spaces(self, tmp_path, monkeypatch):
        """Replaces newlines with spaces in result."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-newline"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        session_file = proj_dir / "sess-nl.jsonl"
        _write_jsonl(session_file, [
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:00:00.000000Z",
                "message": {"role": "user", "content": "line one\nline two"},
            },
        ])

        result = get_session_topic("/tmp/newline", "sess-nl")
        assert result is not None
        assert "\n" not in result

    def test_handles_empty_jsonl(self, tmp_path, monkeypatch):
        """Returns None for empty JSONL file."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-emptyfile"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        (proj_dir / "sess-empty.jsonl").write_text("")

        result = get_session_topic("/tmp/emptyfile", "sess-empty")
        assert result is None

    def test_handles_malformed_json_gracefully(self, tmp_path, monkeypatch):
        """Returns None when all lines are malformed JSON."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-badtopic"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        (proj_dir / "sess-bad.jsonl").write_text("not json\n{broken}\n")

        result = get_session_topic("/tmp/badtopic", "sess-bad")
        assert result is None

    def test_prefix_matching_with_8_char_prefix(self, tmp_path, monkeypatch):
        """Matches JSONL file by 8-char prefix."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic

        proj_key = "-tmp-prefixtest"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()
        full_session_id = "abcdef12-1234-5678-abcd-ef1234567890"
        session_file = proj_dir / f"{full_session_id}.jsonl"
        _write_jsonl(session_file, [
            {
                "type": "user",
                "isMeta": False,
                "timestamp": "2026-04-07T14:00:00.000000Z",
                "message": {"role": "user", "content": "topic from prefix match"},
            },
        ])

        result = get_session_topic("/tmp/prefixtest", "abcdef12")
        assert result == "topic from prefix match"

    def test_no_prefix_uses_most_recent_file(self, tmp_path, monkeypatch):
        """Without a prefix, picks the most recently modified JSONL file."""
        from hq import sessions
        monkeypatch.setattr(sessions, "CLAUDE_PROJECTS_DIR", tmp_path)

        from hq.sessions import get_session_topic
        import time

        proj_key = "-tmp-noprefix"
        proj_dir = tmp_path / proj_key
        proj_dir.mkdir()

        older = proj_dir / "old-session.jsonl"
        _write_jsonl(older, [
            {"type": "user", "isMeta": False, "timestamp": "2026-04-07T14:00:00.000000Z",
             "message": {"role": "user", "content": "old topic"}},
        ])
        time.sleep(0.01)
        newer = proj_dir / "new-session.jsonl"
        _write_jsonl(newer, [
            {"type": "user", "isMeta": False, "timestamp": "2026-04-07T14:01:00.000000Z",
             "message": {"role": "user", "content": "new topic"}},
        ])

        result = get_session_topic("/tmp/noprefix")
        assert result == "new topic"
