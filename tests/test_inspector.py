"""Tests for HQ inspector module — discovery functions and Rich panel rendering."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest


# ---------------------------------------------------------------------------
# collect_claude_mds
# ---------------------------------------------------------------------------


class TestCollectClaudeMds:
    def test_finds_claude_md_at_project_level(self, tmp_path: Path) -> None:
        """collect_claude_mds finds CLAUDE.md at the project root with label 'project'."""
        from hq.inspector import collect_claude_mds

        claude_md = tmp_path / "CLAUDE.md"
        claude_md.write_text("# Project Instructions\n")

        with patch("hq.inspector.Path") as mock_path_cls:
            # Avoid polluting with real home dir; patch home() to a non-existent path
            pass

        # Use a subdirectory so the walk finds exactly one level
        project_dir = tmp_path / "project"
        project_dir.mkdir()
        project_claude = project_dir / "CLAUDE.md"
        project_claude.write_text("# Project\n")

        # Patch home() so global check doesn't pick up real ~/.claude/CLAUDE.md
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = collect_claude_mds(str(project_dir))

        # Check that the project-level file is labeled "project"
        sources = [label for label, _ in results]
        paths = [p for _, p in results]
        assert "project" in sources
        assert project_claude in paths

    def test_walks_up_directories_finding_parent_files(self, tmp_path: Path) -> None:
        """collect_claude_mds finds CLAUDE.md in parent directories labeled 'parent'."""
        from hq.inspector import collect_claude_mds

        # Structure: tmp_path/parent/CLAUDE.md  AND  tmp_path/parent/project/
        parent_dir = tmp_path / "parent"
        parent_dir.mkdir()
        parent_claude = parent_dir / "CLAUDE.md"
        parent_claude.write_text("# Parent Rules\n")

        project_dir = parent_dir / "project"
        project_dir.mkdir()
        # No CLAUDE.md in project_dir itself

        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = collect_claude_mds(str(project_dir))

        sources = [label for label, _ in results]
        paths = [p for _, p in results]
        # Parent level should be labeled "parent"
        assert "parent" in sources
        assert parent_claude in paths

    def test_finds_global_claude_md(self, tmp_path: Path) -> None:
        """collect_claude_mds finds ~/.claude/CLAUDE.md labeled 'global'."""
        from hq.inspector import collect_claude_mds

        # Create a project dir under tmp_path so global check works independently
        project_dir = tmp_path / "myproject"
        project_dir.mkdir()

        # Create fake home with ~/.claude/CLAUDE.md
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        claude_dir = fake_home / ".claude"
        claude_dir.mkdir()
        global_claude = claude_dir / "CLAUDE.md"
        global_claude.write_text("# Global Rules\n")

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = collect_claude_mds(str(project_dir))

        sources = [label for label, _ in results]
        paths = [p for _, p in results]
        assert "global" in sources
        assert global_claude in paths

    def test_returns_empty_when_no_claude_md_exists(self, tmp_path: Path) -> None:
        """collect_claude_mds returns empty list when no CLAUDE.md files exist."""
        from hq.inspector import collect_claude_mds

        project_dir = tmp_path / "empty_project"
        project_dir.mkdir()

        # Fake home with no .claude/CLAUDE.md
        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = collect_claude_mds(str(project_dir))

        assert results == []

    def test_does_not_duplicate_when_project_is_under_home(self, tmp_path: Path) -> None:
        """collect_claude_mds does not duplicate global if project is nested under ~/.claude/."""
        from hq.inspector import collect_claude_mds

        fake_home = tmp_path / "home"
        fake_home.mkdir()
        claude_dir = fake_home / ".claude"
        claude_dir.mkdir()
        global_claude = claude_dir / "CLAUDE.md"
        global_claude.write_text("# Global\n")

        # Project path IS inside the home directory
        project_dir = fake_home / "myproject"
        project_dir.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = collect_claude_mds(str(project_dir))

        # global should appear at most once
        global_paths = [p for _, p in results if p == global_claude]
        assert len(global_paths) <= 1


# ---------------------------------------------------------------------------
# discover_skills
# ---------------------------------------------------------------------------


class TestDiscoverSkills:
    def test_finds_skills_at_project_level(self, tmp_path: Path) -> None:
        """discover_skills finds skill subdirectories under {project}/.claude/skills/."""
        from hq.inspector import discover_skills

        project_dir = tmp_path / "project"
        project_dir.mkdir()
        skills_dir = project_dir / ".claude" / "skills"
        skills_dir.mkdir(parents=True)
        (skills_dir / "my-skill").mkdir()
        (skills_dir / "another-skill").mkdir()

        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_skills(str(project_dir))

        assert len(results) >= 1
        project_result = next((r for r in results if r[0] == "project"), None)
        assert project_result is not None
        skill_names = project_result[2]
        assert "my-skill" in skill_names
        assert "another-skill" in skill_names

    def test_returns_empty_when_no_skills_directories_exist(self, tmp_path: Path) -> None:
        """discover_skills returns empty list when no skills directories found."""
        from hq.inspector import discover_skills

        project_dir = tmp_path / "project"
        project_dir.mkdir()

        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_skills(str(project_dir))

        assert results == []


# ---------------------------------------------------------------------------
# discover_hooks
# ---------------------------------------------------------------------------


class TestDiscoverHooks:
    def test_parses_settings_json_hooks_correctly(self, tmp_path: Path) -> None:
        """discover_hooks parses hooks from settings.json."""
        from hq.inspector import discover_hooks

        project_dir = tmp_path / "project"
        project_dir.mkdir()
        settings_dir = project_dir / ".claude"
        settings_dir.mkdir()
        settings_json = settings_dir / "settings.json"
        # Real Claude Code schema: commands nest inside entry["hooks"] —
        # the same format HQ's ensure_status_hooks writes.
        settings_json.write_text(json.dumps({
            "hooks": {
                "Stop": [
                    {"matcher": "", "hooks": [
                        {"type": "command", "command": "/path/to/hook.sh"}
                    ]}
                ],
                "UserPromptSubmit": [
                    {"matcher": "", "hooks": [
                        {"type": "command", "command": "/path/to/other-hook.sh"},
                        {"type": "command", "command": "/path/to/second-hook.sh"},
                    ]}
                ]
            }
        }))

        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_hooks(str(project_dir))

        assert len(results) == 3
        events = [event for event, _, _ in results]
        assert "Stop" in events
        assert events.count("UserPromptSubmit") == 2
        commands = [cmd for _, cmd, _ in results]
        assert "/path/to/hook.sh" in commands
        assert "/path/to/second-hook.sh" in commands

    def test_parses_legacy_flat_hook_entries(self, tmp_path: Path) -> None:
        """Flat entries with a top-level command are still tolerated."""
        from hq.inspector import discover_hooks

        project_dir = tmp_path / "project"
        project_dir.mkdir()
        settings_dir = project_dir / ".claude"
        settings_dir.mkdir()
        (settings_dir / "settings.json").write_text(json.dumps({
            "hooks": {
                "Stop": [
                    {"type": "command", "command": "/path/to/flat-hook.sh"}
                ]
            }
        }))

        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_hooks(str(project_dir))

        assert results == [("Stop", "/path/to/flat-hook.sh", "project")]

    def test_returns_empty_when_settings_json_missing(self, tmp_path: Path) -> None:
        """discover_hooks returns empty list when no settings.json exists."""
        from hq.inspector import discover_hooks

        project_dir = tmp_path / "project"
        project_dir.mkdir()

        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_hooks(str(project_dir))

        assert results == []

    def test_handles_malformed_json_gracefully(self, tmp_path: Path) -> None:
        """discover_hooks handles malformed settings.json without crashing."""
        from hq.inspector import discover_hooks

        project_dir = tmp_path / "project"
        project_dir.mkdir()
        settings_dir = project_dir / ".claude"
        settings_dir.mkdir()
        (settings_dir / "settings.json").write_text("{ INVALID JSON }")

        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            # Should not raise
            results = discover_hooks(str(project_dir))

        assert isinstance(results, list)

    def test_reads_global_settings_json(self, tmp_path: Path) -> None:
        """discover_hooks reads hooks from ~/.claude/settings.json as 'global'."""
        from hq.inspector import discover_hooks

        project_dir = tmp_path / "project"
        project_dir.mkdir()

        fake_home = tmp_path / "home"
        fake_home.mkdir()
        claude_dir = fake_home / ".claude"
        claude_dir.mkdir()
        global_settings = claude_dir / "settings.json"
        global_settings.write_text(json.dumps({
            "hooks": {
                "Stop": [{"type": "command", "command": "/global/hook.sh"}]
            }
        }))

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_hooks(str(project_dir))

        assert len(results) == 1
        event, command, source = results[0]
        assert event == "Stop"
        assert source == "global"


# ---------------------------------------------------------------------------
# discover_mcp_servers
# ---------------------------------------------------------------------------


class TestDiscoverMcpServers:
    def test_reads_from_claude_json_mcp_servers_key(self, tmp_path: Path) -> None:
        """discover_mcp_servers reads mcpServers from ~/.claude.json."""
        from hq.inspector import discover_mcp_servers

        project_dir = tmp_path / "project"
        project_dir.mkdir()

        fake_home = tmp_path / "home"
        fake_home.mkdir()
        claude_json = fake_home / ".claude.json"
        claude_json.write_text(json.dumps({
            "mcpServers": {
                "context7": {"command": "npx", "args": ["@context7/mcp"]},
                "firecrawl": {"command": "npx", "args": ["firecrawl-mcp"]}
            }
        }))

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_mcp_servers(str(project_dir))

        names = [name for _, name, _ in results]
        assert "context7" in names
        assert "firecrawl" in names

    def test_checks_project_level_mcp_json(self, tmp_path: Path) -> None:
        """discover_mcp_servers reads project-level .mcp.json."""
        from hq.inspector import discover_mcp_servers

        project_dir = tmp_path / "project"
        project_dir.mkdir()
        mcp_json = project_dir / ".mcp.json"
        mcp_json.write_text(json.dumps({
            "mcpServers": {
                "my-mcp": {"command": "node", "args": ["server.js"]}
            }
        }))

        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_mcp_servers(str(project_dir))

        names = [name for _, name, _ in results]
        assert "my-mcp" in names
        # Project source label
        sources = [src for src, _, _ in results]
        assert "project" in sources

    def test_returns_empty_when_no_mcp_config_files_exist(self, tmp_path: Path) -> None:
        """discover_mcp_servers returns empty list when no MCP config files exist."""
        from hq.inspector import discover_mcp_servers

        project_dir = tmp_path / "project"
        project_dir.mkdir()

        fake_home = tmp_path / "home"
        fake_home.mkdir()

        with patch("hq.inspector.Path.home", return_value=fake_home):
            results = discover_mcp_servers(str(project_dir))

        assert results == []


# ---------------------------------------------------------------------------
# _resolve_project_path
# ---------------------------------------------------------------------------


class TestResolveProjectPath:
    def test_resolves_registered_project_names_from_config(self, tmp_path: Path) -> None:
        """_resolve_project_path resolves a registered project name to its absolute path."""
        from hq.inspector import _resolve_project_path
        from hq.models import HQConfig, Profile, Project

        project_dir = tmp_path / "workspace" / "my-app"
        project_dir.mkdir(parents=True)

        config = HQConfig(
            profiles=[
                Profile(
                    name="PERSONAL",
                    root=str(tmp_path / "workspace"),
                    color="blue",
                    projects=[Project(name="my-app", path="my-app")]
                )
            ]
        )

        with patch("hq.inspector.load_config_or_exit", return_value=config):
            result = _resolve_project_path("my-app")

        assert result == str(project_dir)

    def test_accepts_absolute_paths(self, tmp_path: Path) -> None:
        """_resolve_project_path accepts an absolute path directly."""
        from hq.inspector import _resolve_project_path
        from hq.models import HQConfig

        project_dir = tmp_path / "myproject"
        project_dir.mkdir()

        config = HQConfig(profiles=[])
        with patch("hq.inspector.load_config_or_exit", return_value=config):
            result = _resolve_project_path(str(project_dir))

        assert result == str(project_dir)

    def test_raises_value_error_for_nonexistent_paths(self, tmp_path: Path) -> None:
        """_resolve_project_path raises ValueError when path does not exist."""
        from hq.inspector import _resolve_project_path
        from hq.models import HQConfig

        nonexistent = str(tmp_path / "does-not-exist")
        config = HQConfig(profiles=[])

        with patch("hq.inspector.load_config_or_exit", return_value=config):
            with pytest.raises(ValueError):
                _resolve_project_path(nonexistent)


# ---------------------------------------------------------------------------
# Panel rendering — empty state messages
# ---------------------------------------------------------------------------


class TestRenderPanels:
    def test_render_claude_md_panel_shows_empty_state(self) -> None:
        """_render_claude_md_panel shows empty state message when no items."""
        from hq.inspector import _render_claude_md_panel
        from rich.panel import Panel

        panel = _render_claude_md_panel([])
        assert isinstance(panel, Panel)
        # The panel title should be present
        assert panel.title is not None
        # Render to string to verify empty state text
        from rich.console import Console
        from io import StringIO
        buf = StringIO()
        console = Console(file=buf, width=80)
        console.print(panel)
        output = buf.getvalue()
        assert "no CLAUDE.md files found" in output

    def test_render_hooks_panel_shows_empty_state(self) -> None:
        """_render_hooks_panel shows empty state message when no items."""
        from hq.inspector import _render_hooks_panel
        from rich.panel import Panel

        panel = _render_hooks_panel([])
        assert isinstance(panel, Panel)
        from rich.console import Console
        from io import StringIO
        buf = StringIO()
        console = Console(file=buf, width=80)
        console.print(panel)
        output = buf.getvalue()
        assert "no hooks configured" in output

    def test_render_skills_panel_shows_empty_state(self) -> None:
        """_render_skills_panel shows empty state message when no items."""
        from hq.inspector import _render_skills_panel
        from rich.panel import Panel

        panel = _render_skills_panel([])
        assert isinstance(panel, Panel)
        from rich.console import Console
        from io import StringIO
        buf = StringIO()
        console = Console(file=buf, width=80)
        console.print(panel)
        output = buf.getvalue()
        assert "no skills directories found" in output

    def test_render_mcp_panel_shows_empty_state(self) -> None:
        """_render_mcp_panel shows empty state message when no items."""
        from hq.inspector import _render_mcp_panel
        from rich.panel import Panel

        panel = _render_mcp_panel([])
        assert isinstance(panel, Panel)
        from rich.console import Console
        from io import StringIO
        buf = StringIO()
        console = Console(file=buf, width=80)
        console.print(panel)
        output = buf.getvalue()
        assert "no MCP servers configured" in output

    def test_render_claude_md_panel_shows_headings(self, tmp_path: Path) -> None:
        """_render_claude_md_panel shows first 5 headings from CLAUDE.md content."""
        from hq.inspector import _render_claude_md_panel

        claude_file = tmp_path / "CLAUDE.md"
        claude_file.write_text("# First Heading\n## Second\n### Third\nsome text\n# Fourth\n# Fifth\n# Sixth\n")

        items = [("project", claude_file)]
        panel = _render_claude_md_panel(items)

        from rich.console import Console
        from io import StringIO
        buf = StringIO()
        console = Console(file=buf, width=100)
        console.print(panel)
        output = buf.getvalue()
        assert "First Heading" in output
