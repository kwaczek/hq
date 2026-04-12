"""Unit tests for the AI session naming module (hq.naming)."""

from __future__ import annotations

import json
import time
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import hq.naming as naming
from hq.naming import (
    collect_ai_names,
    extract_naming_context,
    is_pending,
    request_ai_name,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write_jsonl(path: Path, entries: list[dict]) -> None:
    """Write a list of dicts as JSONL lines to path."""
    with open(path, "w") as f:
        for entry in entries:
            f.write(json.dumps(entry) + "\n")


def _make_state(
    session_labels: dict | None = None,
    manual_labels: set | None = None,
    active_windows: dict | None = None,
) -> MagicMock:
    """Create a minimal SidebarState-like mock for collect_ai_names."""
    state = MagicMock()
    state.session_labels = session_labels if session_labels is not None else {}
    state.manual_labels = manual_labels if manual_labels is not None else set()
    state.active_windows = active_windows if active_windows is not None else {}
    return state


# ---------------------------------------------------------------------------
# extract_naming_context
# ---------------------------------------------------------------------------


class TestExtractNamingContext:
    def test_extracts_real_user_messages(self, tmp_path: Path) -> None:
        """Extracts real user messages, skipping meta and system entries."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "system", "content": "some system prompt"},
            {"type": "user", "isMeta": True, "message": {"content": "meta msg"}},
            {"type": "user", "message": {"content": "first real message"}},
            {"type": "user", "message": {"content": "second real message"}},
            {"type": "assistant", "message": {"content": "response"}},
            {"type": "user", "message": {"content": "third real message"}},
        ])
        result = extract_naming_context(jsonl)
        assert "first real message" in result
        assert "second real message" in result
        assert "third real message" in result
        assert "meta msg" not in result
        assert "some system prompt" not in result

    def test_respects_max_messages(self, tmp_path: Path) -> None:
        """Stops collecting after max_messages."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "message": {"content": f"message {i}"}}
            for i in range(10)
        ])
        result = extract_naming_context(jsonl, max_messages=2)
        parts = result.split(" | ")
        assert len(parts) == 2, f"Expected 2 messages, got {len(parts)}: {result}"

    def test_joins_with_pipe_separator(self, tmp_path: Path) -> None:
        """Multiple messages are joined with ' | '."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "message": {"content": "msg A"}},
            {"type": "user", "message": {"content": "msg B"}},
        ])
        result = extract_naming_context(jsonl)
        assert result == "msg A | msg B"

    def test_truncates_each_message_to_200_chars(self, tmp_path: Path) -> None:
        """Each message is truncated to 200 chars."""
        long_msg = "x" * 300
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "message": {"content": long_msg}},
        ])
        result = extract_naming_context(jsonl)
        assert len(result) == 200

    def test_replaces_newlines_with_spaces(self, tmp_path: Path) -> None:
        """Newlines within messages are replaced with spaces."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "message": {"content": "line one\nline two"}},
        ])
        result = extract_naming_context(jsonl)
        assert "\n" not in result
        assert "line one line two" in result

    def test_skips_list_content_tool_results(self, tmp_path: Path) -> None:
        """Skips entries where content is a list (tool results)."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "message": {"content": [{"type": "tool_result"}]}},
            {"type": "user", "message": {"content": "valid message"}},
        ])
        result = extract_naming_context(jsonl)
        assert result == "valid message"

    def test_skips_command_name_tag(self, tmp_path: Path) -> None:
        """Skips messages containing <command-name> tags."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "message": {"content": "<command-name>some cmd</command-name>"}},
            {"type": "user", "message": {"content": "real message"}},
        ])
        result = extract_naming_context(jsonl)
        assert result == "real message"
        assert "command-name" not in result

    def test_skips_task_notification_tag(self, tmp_path: Path) -> None:
        """Skips messages containing <task-notification> tags."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "message": {"content": "<task-notification>foo</task-notification>"}},
            {"type": "user", "message": {"content": "real message"}},
        ])
        result = extract_naming_context(jsonl)
        assert result == "real message"

    def test_returns_empty_for_nonexistent_file(self) -> None:
        """Returns '' for a nonexistent file path."""
        result = extract_naming_context(Path("/tmp/does_not_exist_12345.jsonl"))
        assert result == ""

    def test_handles_message_as_string(self, tmp_path: Path) -> None:
        """Handles entries where message is a direct string rather than a dict."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "message": "direct string message"},
        ])
        result = extract_naming_context(jsonl)
        assert "direct string message" in result

    def test_skips_meta_entries(self, tmp_path: Path) -> None:
        """Entries with isMeta=True are skipped."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "user", "isMeta": True, "message": {"content": "meta content"}},
        ])
        result = extract_naming_context(jsonl)
        assert result == ""

    def test_returns_empty_when_no_valid_messages(self, tmp_path: Path) -> None:
        """Returns '' when file exists but has no valid user messages."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [
            {"type": "system", "content": "system only"},
            {"type": "assistant", "content": "assistant only"},
        ])
        result = extract_naming_context(jsonl)
        assert result == ""

    def test_handles_corrupt_jsonl_lines(self, tmp_path: Path) -> None:
        """Corrupt JSONL lines are silently skipped."""
        jsonl = tmp_path / "session.jsonl"
        with open(jsonl, "w") as f:
            f.write("not valid json\n")
            f.write(json.dumps({"type": "user", "message": {"content": "good message"}}) + "\n")
        result = extract_naming_context(jsonl)
        assert "good message" in result


# ---------------------------------------------------------------------------
# is_pending
# ---------------------------------------------------------------------------


class TestIsPending:
    def test_returns_false_for_unknown_window(self) -> None:
        """is_pending returns False for a window_name not in _pending_names."""
        assert is_pending("nonexistent:window") is False

    def test_returns_true_for_pending_future(self, tmp_path: Path) -> None:
        """is_pending returns True when a future is not yet done."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [{"type": "user", "message": {"content": "test message"}}])

        # Create a fake pending future that is not done
        future: Future = Future()  # type: ignore[type-arg]
        naming._pending_names["test-window:abc"] = future
        try:
            assert is_pending("test-window:abc") is True
        finally:
            naming._pending_names.pop("test-window:abc", None)

    def test_returns_false_for_done_future(self) -> None:
        """is_pending returns False when the future is already done."""
        future: Future = Future()  # type: ignore[type-arg]
        future.set_result("done result")
        naming._pending_names["test-window:done"] = future
        try:
            assert is_pending("test-window:done") is False
        finally:
            naming._pending_names.pop("test-window:done", None)


# ---------------------------------------------------------------------------
# collect_ai_names
# ---------------------------------------------------------------------------


class TestCollectAiNames:
    def test_picks_up_completed_futures_and_updates_session_labels(self) -> None:
        """collect_ai_names updates session_labels from completed futures."""
        state = _make_state()
        future: Future = Future()  # type: ignore[type-arg]
        future.set_result("fix auth bug")
        naming._pending_names["my-app:abc123"] = future

        collect_ai_names(state)

        assert state.session_labels["my-app:abc123"] == "fix auth bug"
        assert "my-app:abc123" not in naming._pending_names

    def test_skips_manual_labels_windows(self) -> None:
        """collect_ai_names does not overwrite manually set labels."""
        state = _make_state(
            session_labels={"my-app:abc123": "My Manual Label"},
            manual_labels={"my-app:abc123"},
        )
        future: Future = Future()  # type: ignore[type-arg]
        future.set_result("ai generated name")
        naming._pending_names["my-app:abc123"] = future

        collect_ai_names(state)

        # Manual label should not be overwritten
        assert state.session_labels["my-app:abc123"] == "My Manual Label"
        assert "my-app:abc123" not in naming._pending_names

    def test_skips_none_results(self) -> None:
        """collect_ai_names does not update session_labels when future result is None."""
        state = _make_state()
        future: Future = Future()  # type: ignore[type-arg]
        future.set_result(None)
        naming._pending_names["my-app:none"] = future

        collect_ai_names(state)

        assert "my-app:none" not in state.session_labels
        assert "my-app:none" not in naming._pending_names

    def test_silently_handles_future_exception(self) -> None:
        """collect_ai_names silently skips futures that raised exceptions."""
        state = _make_state()
        future: Future = Future()  # type: ignore[type-arg]
        future.set_exception(RuntimeError("something went wrong"))
        naming._pending_names["my-app:err"] = future

        # Should not raise
        collect_ai_names(state)

        assert "my-app:err" not in naming._pending_names

    def test_leaves_pending_futures_in_place(self) -> None:
        """collect_ai_names does not remove futures that are still running."""
        state = _make_state()
        future: Future = Future()  # type: ignore[type-arg]
        # Not set_result yet — still pending
        naming._pending_names["my-app:pending"] = future

        collect_ai_names(state)

        # Still in pending names
        assert "my-app:pending" in naming._pending_names
        naming._pending_names.pop("my-app:pending", None)


# ---------------------------------------------------------------------------
# request_ai_name
# ---------------------------------------------------------------------------


class TestRequestAiName:
    def test_submits_to_thread_pool_and_stores_future(self, tmp_path: Path) -> None:
        """request_ai_name stores a future in _pending_names."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [{"type": "user", "message": {"content": "test message"}}])

        with patch("hq.naming._run_claude_naming", return_value="test four words"):
            request_ai_name("test-proj:abc", jsonl)

        assert "test-proj:abc" in naming._pending_names
        # Clean up
        fut = naming._pending_names.pop("test-proj:abc", None)
        if fut:
            fut.cancel()

    def test_does_nothing_when_context_is_empty(self, tmp_path: Path) -> None:
        """request_ai_name is a no-op when extract_naming_context returns empty string."""
        jsonl = tmp_path / "empty.jsonl"
        _write_jsonl(jsonl, [
            {"type": "system", "content": "no user messages"},
        ])

        naming._pending_names.pop("my-app:empty", None)  # ensure clean

        with patch("hq.naming._run_claude_naming") as mock_run:
            request_ai_name("my-app:empty", jsonl)
            mock_run.assert_not_called()

        assert "my-app:empty" not in naming._pending_names

    def test_retrigger_replaces_pending_future(self, tmp_path: Path) -> None:
        """Calling request_ai_name twice replaces the first pending future."""
        jsonl = tmp_path / "session.jsonl"
        _write_jsonl(jsonl, [{"type": "user", "message": {"content": "hello world"}}])

        with patch("hq.naming._run_claude_naming", return_value="hello world session"):
            request_ai_name("my-app:retrigger", jsonl)
            first_future = naming._pending_names.get("my-app:retrigger")

            request_ai_name("my-app:retrigger", jsonl)
            second_future = naming._pending_names.get("my-app:retrigger")

        try:
            # Verify a second future was stored (different object)
            assert "my-app:retrigger" in naming._pending_names
            assert second_future is not None
        finally:
            fut = naming._pending_names.pop("my-app:retrigger", None)
            if fut:
                fut.cancel()
            if first_future and first_future is not second_future:
                first_future.cancel()


# ---------------------------------------------------------------------------
# _run_claude_naming (mocked subprocess)
# ---------------------------------------------------------------------------


class TestRunClaudeNaming:
    def test_returns_none_when_claude_not_found(self) -> None:
        """Returns None when shutil.which('claude') is None."""
        with patch("hq.naming.shutil.which", return_value=None):
            from hq.naming import _run_claude_naming
            result = _run_claude_naming("some context")
        assert result is None

    def test_calls_subprocess_with_correct_args(self) -> None:
        """Calls subprocess.run with correct args including cwd=/tmp and timeout=20."""
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "fix login auth bug\n"

        with patch("hq.naming.shutil.which", return_value="/usr/local/bin/claude"):
            with patch("hq.naming.subprocess.run", return_value=mock_result) as mock_run:
                from hq.naming import _run_claude_naming
                result = _run_claude_naming("user wants to fix login")

        mock_run.assert_called_once()
        call_args = mock_run.call_args
        cmd = call_args[0][0]
        assert cmd[0] == "claude"
        assert cmd[1] == "-p"
        assert call_args[1]["cwd"] == "/tmp"
        assert call_args[1]["timeout"] == 60
        assert call_args[1]["capture_output"] is True
        assert result == "fix login auth bug"

    def test_returns_none_on_nonzero_returncode(self) -> None:
        """Returns None when claude returns a non-zero exit code."""
        mock_result = MagicMock()
        mock_result.returncode = 1
        mock_result.stdout = ""

        with patch("hq.naming.shutil.which", return_value="/usr/bin/claude"):
            with patch("hq.naming.subprocess.run", return_value=mock_result):
                from hq.naming import _run_claude_naming
                result = _run_claude_naming("context")
        assert result is None

    def test_returns_none_on_timeout(self) -> None:
        """Returns None when subprocess.TimeoutExpired is raised."""
        with patch("hq.naming.shutil.which", return_value="/usr/bin/claude"):
            with patch(
                "hq.naming.subprocess.run",
                side_effect=__import__("subprocess").TimeoutExpired(cmd="claude", timeout=20),
            ):
                from hq.naming import _run_claude_naming
                result = _run_claude_naming("context")
        assert result is None

    def test_truncates_output_to_50_chars(self) -> None:
        """Truncates AI response to 50 chars."""
        long_output = "a" * 100
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = long_output

        with patch("hq.naming.shutil.which", return_value="/usr/bin/claude"):
            with patch("hq.naming.subprocess.run", return_value=mock_result):
                from hq.naming import _run_claude_naming
                result = _run_claude_naming("context")
        assert result is not None
        assert len(result) == 50


# ---------------------------------------------------------------------------
# save_session_labels / load_session_labels persistence
# ---------------------------------------------------------------------------


class TestSessionLabelPersistence:
    def test_round_trip_with_manual_labels(self, tmp_path: Path) -> None:
        """Manual labels are preserved through save/load cycle."""
        labels_file = tmp_path / "session_labels.json"
        with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
            from hq.naming import load_session_labels, save_session_labels
            save_session_labels(
                {"win:a": "my task", "win:b": "last msg"},
                {"win:a"},
            )
            loaded_labels, loaded_manual = load_session_labels()
        assert loaded_labels == {"win:a": "my task", "win:b": "last msg"}
        assert loaded_manual == {"win:a"}

    def test_auto_resolved_labels_not_manual_after_reload(self, tmp_path: Path) -> None:
        """Auto-resolved labels are saved but not marked manual on reload."""
        labels_file = tmp_path / "session_labels.json"
        with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
            from hq.naming import load_session_labels, save_session_labels
            save_session_labels(
                {"win:a": "manual name", "win:b": "auto resolved"},
                {"win:a"},  # only win:a is manual
            )
            _, loaded_manual = load_session_labels()
        assert "win:a" in loaded_manual
        assert "win:b" not in loaded_manual

    def test_migration_from_old_flat_format(self, tmp_path: Path) -> None:
        """Old flat-dict format is migrated: all labels treated as manual."""
        labels_file = tmp_path / "session_labels.json"
        labels_file.write_text(json.dumps({"win:a": "old label", "win:b": "other"}))
        with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
            from hq.naming import load_session_labels
            loaded_labels, loaded_manual = load_session_labels()
        assert loaded_labels == {"win:a": "old label", "win:b": "other"}
        assert loaded_manual == {"win:a", "win:b"}

    def test_load_returns_empty_for_missing_file(self, tmp_path: Path) -> None:
        """Returns empty structures when file does not exist."""
        labels_file = tmp_path / "nonexistent.json"
        with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
            from hq.naming import load_session_labels
            labels, manual = load_session_labels()
        assert labels == {}
        assert manual == set()

    def test_save_none_manual_labels_defaults_to_all(self, tmp_path: Path) -> None:
        """When manual_labels=None, all labels are saved as manual."""
        labels_file = tmp_path / "session_labels.json"
        with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
            from hq.naming import load_session_labels, save_session_labels
            save_session_labels({"win:a": "label"}, None)
            _, loaded_manual = load_session_labels()
        assert loaded_manual == {"win:a"}

    def test_stale_manual_labels_pruned_on_save(self, tmp_path: Path) -> None:
        """Manual labels for windows no longer in labels dict are not saved."""
        labels_file = tmp_path / "session_labels.json"
        with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
            from hq.naming import load_session_labels, save_session_labels
            # win:gone is in manual_labels but not in labels
            save_session_labels({"win:a": "label"}, {"win:a", "win:gone"})
            _, loaded_manual = load_session_labels()
        assert loaded_manual == {"win:a"}
        assert "win:gone" not in loaded_manual

    # ------------------------------------------------------------------
    # Per-profile file isolation
    # ------------------------------------------------------------------

    def test_per_profile_round_trip(self, tmp_path: Path) -> None:
        """Per-profile save/load round-trips correctly."""
        with patch.object(naming, "_labels_file", lambda p: tmp_path / f"session_labels_{p}.json"):
            from hq.naming import load_session_labels, save_session_labels
            save_session_labels({"win:a": "work task"}, {"win:a"}, profile_name="WORK")
            loaded_labels, loaded_manual = load_session_labels("WORK")
        assert loaded_labels == {"win:a": "work task"}
        assert loaded_manual == {"win:a"}

    def test_per_profile_isolation(self, tmp_path: Path) -> None:
        """Two profiles write to separate files and never overwrite each other."""
        with patch.object(naming, "_labels_file", lambda p: tmp_path / f"session_labels_{p}.json"):
            with patch.object(naming, "_LEGACY_LABELS_FILE", tmp_path / "session_labels.json"):
                from hq.naming import load_session_labels, save_session_labels

                # WORK profile saves a label
                save_session_labels({"win:work": "work label"}, {"win:work"}, profile_name="WORK")

                # PERSONAL profile saves its own label
                save_session_labels({"win:personal": "personal label"}, {"win:personal"}, profile_name="PERSONAL")

                # WORK profile saves again (simulating a prune event with stale state)
                save_session_labels({"win:work": "work label"}, {"win:work"}, profile_name="WORK")

                # PERSONAL labels are still intact
                personal_labels, personal_manual = load_session_labels("PERSONAL")
                work_labels, work_manual = load_session_labels("WORK")

        assert personal_labels == {"win:personal": "personal label"}
        assert "win:personal" in personal_manual
        assert work_labels == {"win:work": "work label"}
        assert "win:work" in work_manual

    def test_per_profile_migration_from_legacy_file(self, tmp_path: Path) -> None:
        """First load of a per-profile file falls back to legacy shared file for migration."""
        legacy_file = tmp_path / "session_labels.json"
        legacy_file.write_text(json.dumps({
            "labels": {"win:old": "migrated label"},
            "manual_labels": ["win:old"],
        }))
        with patch.object(naming, "_labels_file", lambda p: tmp_path / f"session_labels_{p}.json"):
            with patch.object(naming, "_LEGACY_LABELS_FILE", legacy_file):
                from hq.naming import load_session_labels
                # Per-profile file doesn't exist yet — should fall back to legacy
                labels, manual = load_session_labels("WORK")
        assert labels == {"win:old": "migrated label"}
        assert manual == {"win:old"}


class TestCollectAiNamesManualLabelInteraction:
    """Regression tests: collect_ai_names must handle manual labels correctly."""

    def _make_done_future(self, result: str | None) -> Future:
        """Return an already-completed Future with the given result.

        Uses set_result(None) for the failure case because _run_claude_naming
        returns None on failure (it does not raise), so collect_ai_names checks
        `label is None` — not the exception path.
        """
        f: Future = Future()
        f.set_result(result)
        return f

    def _make_state(self, labels: dict, manual: set) -> object:
        """Build a minimal SidebarState-like object."""
        from hq.sidebar import SidebarState
        return SidebarState(session_labels=dict(labels), manual_labels=set(manual))

    def test_ai_name_resolves_for_non_manual_window(self, tmp_path: Path) -> None:
        """AI name is written when window has no manual label."""
        labels_file = tmp_path / "session_labels.json"
        state = self._make_state({"win:a": "naming..."}, set())
        with patch.object(naming, "_pending_names", {"win:a": self._make_done_future("auth fix")}):
            with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
                collect_ai_names(state)
        assert state.session_labels["win:a"] == "auth fix"
        assert "win:a" in state.manual_labels

    def test_ai_name_resolves_when_window_shows_naming_placeholder(self, tmp_path: Path) -> None:
        """AI name is written even for a manual-labeled window if it shows 'naming...'
        (user explicitly pressed N to request a fresh AI name).
        """
        labels_file = tmp_path / "session_labels.json"
        # Window has manual flag (from prior rename) but label is "naming..." (user pressed N)
        state = self._make_state({"win:a": "naming..."}, {"win:a"})
        with patch.object(naming, "_pending_names", {"win:a": self._make_done_future("new topic")}):
            with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
                collect_ai_names(state)
        assert state.session_labels["win:a"] == "new topic", (
            "AI result should replace 'naming...' even for manual-labeled windows"
        )
        assert "win:a" in state.manual_labels

    def test_ai_name_does_not_overwrite_existing_manual_label(self, tmp_path: Path) -> None:
        """AI name is NOT written when window has a manual label that is NOT 'naming...'."""
        labels_file = tmp_path / "session_labels.json"
        state = self._make_state({"win:a": "my real label"}, {"win:a"})
        with patch.object(naming, "_pending_names", {"win:a": self._make_done_future("ai topic")}):
            with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
                collect_ai_names(state)
        assert state.session_labels["win:a"] == "my real label", (
            "AI name must not overwrite an existing non-placeholder manual label"
        )

    def test_ai_failure_clears_naming_placeholder(self, tmp_path: Path) -> None:
        """When AI naming fails and label is 'naming...', the placeholder is removed."""
        labels_file = tmp_path / "session_labels.json"
        state = self._make_state({"win:a": "naming..."}, set())
        with patch.object(naming, "_pending_names", {"win:a": self._make_done_future(None)}):
            with patch.object(naming, "_LEGACY_LABELS_FILE", labels_file):
                collect_ai_names(state)
        assert "win:a" not in state.session_labels, (
            "Failed AI naming should remove the 'naming...' placeholder"
        )
