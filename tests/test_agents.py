"""Tests for agent command building and placeholder expansion."""

import pytest


class TestBuildAgentCommand:
    def test_simple_command_no_placeholders(self):
        from hq.agents import build_agent_command

        result = build_agent_command("claude", project_path="/tmp/proj", session_id=None)
        assert result == "claude"

    def test_session_id_placeholder_expanded(self):
        from hq.agents import build_agent_command

        result = build_agent_command(
            "claude --resume {session_id}",
            project_path="/tmp/proj",
            session_id="abc-123",
        )
        assert result == "claude --resume abc-123"

    def test_project_path_placeholder_expanded(self):
        from hq.agents import build_agent_command

        result = build_agent_command(
            "codex {project_path}",
            project_path="/tmp/proj",
            session_id=None,
        )
        assert result == "codex /tmp/proj"

    def test_session_id_not_expanded_when_none(self):
        from hq.agents import build_agent_command

        result = build_agent_command(
            "claude --resume {session_id}",
            project_path="/tmp/proj",
            session_id=None,
        )
        # Placeholder stays unexpanded when session_id is None
        assert "{session_id}" in result

    def test_both_placeholders_expanded(self):
        from hq.agents import build_agent_command

        result = build_agent_command(
            "run {project_path} --resume {session_id}",
            project_path="/Users/miro/Workspace/PERSONAL/my-proj",
            session_id="deadbeef-1234",
        )
        assert result == "run /Users/miro/Workspace/PERSONAL/my-proj --resume deadbeef-1234"

    def test_command_without_placeholders_unchanged(self):
        from hq.agents import build_agent_command

        result = build_agent_command(
            "claude --no-resume",
            project_path="/tmp/proj",
            session_id="some-id",
        )
        assert result == "claude --no-resume"

    def test_empty_project_path(self):
        from hq.agents import build_agent_command

        result = build_agent_command(
            "codex {project_path}",
            project_path="",
            session_id=None,
        )
        assert result == "codex "
