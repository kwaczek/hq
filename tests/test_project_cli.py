"""Tests for hq project CLI subcommands."""

import pytest
from pathlib import Path
from typer.testing import CliRunner

runner = CliRunner()


def _make_app(config_path: Path):
    """Return the CLI app with config patched to use tmp config_path."""
    import hq.config as cfg_module

    cfg_module._CONFIG_PATH = config_path
    from hq.cli import app

    return app


def _setup_profile(app, tmp_path: Path, config_path: Path, name: str = "PERSONAL", color: str = "blue"):
    """Helper: create a profile pointing at tmp_path."""
    return runner.invoke(app, ["profile", "add", name, "--root", str(tmp_path), "--color", color])


class TestProjectAdd:
    def test_project_add_success(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        _setup_profile(app, tmp_path, config_path)

        # Create a real subdirectory
        project_dir = tmp_path / "my-app"
        project_dir.mkdir()

        result = runner.invoke(app, ["project", "add", "PERSONAL", "my-app"])
        assert result.exit_code == 0, result.output
        assert "registered under PERSONAL" in result.output

    def test_project_add_nonexistent_profile_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(app, ["project", "add", "NONEXISTENT", "my-app"])
        assert result.exit_code == 1
        assert "not found" in result.output

    def test_project_add_path_outside_root_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)

        # Profile root is tmp_path/profile_root
        profile_root = tmp_path / "profile_root"
        profile_root.mkdir()
        runner.invoke(app, ["profile", "add", "PERSONAL", "--root", str(profile_root), "--color", "blue"])

        # Try to add a path using traversal outside profile root
        result = runner.invoke(app, ["project", "add", "PERSONAL", "../outside"])
        assert result.exit_code == 1
        assert "is not under" in result.output

    def test_project_add_nonexistent_path_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        _setup_profile(app, tmp_path, config_path)

        result = runner.invoke(app, ["project", "add", "PERSONAL", "nonexistent-dir"])
        assert result.exit_code == 1
        assert "does not exist" in result.output

    def test_project_add_duplicate_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        _setup_profile(app, tmp_path, config_path)

        project_dir = tmp_path / "my-app"
        project_dir.mkdir()

        runner.invoke(app, ["project", "add", "PERSONAL", "my-app"])
        result = runner.invoke(app, ["project", "add", "PERSONAL", "my-app"])
        assert result.exit_code == 1
        assert "Error" in result.output

    def test_project_add_case_insensitive_profile(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        _setup_profile(app, tmp_path, config_path)

        project_dir = tmp_path / "my-app"
        project_dir.mkdir()

        result = runner.invoke(app, ["project", "add", "personal", "my-app"])
        assert result.exit_code == 0, result.output
        assert "PERSONAL" in result.output


class TestProjectRm:
    def test_project_rm_success(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        _setup_profile(app, tmp_path, config_path)

        project_dir = tmp_path / "my-app"
        project_dir.mkdir()
        runner.invoke(app, ["project", "add", "PERSONAL", "my-app"])

        result = runner.invoke(app, ["project", "rm", "PERSONAL", "my-app"])
        assert result.exit_code == 0, result.output
        assert "removed from" in result.output
        assert "PERSONAL" in result.output

    def test_project_rm_nonexistent_profile_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(app, ["project", "rm", "NONEXISTENT", "my-app"])
        assert result.exit_code == 1
        assert "not found" in result.output

    def test_project_rm_nonexistent_project_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        _setup_profile(app, tmp_path, config_path)

        result = runner.invoke(app, ["project", "rm", "PERSONAL", "nonexistent"])
        assert result.exit_code == 1
        assert "Error" in result.output


class TestProjectList:
    def test_project_list_with_projects(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        _setup_profile(app, tmp_path, config_path)

        project_dir = tmp_path / "my-app"
        project_dir.mkdir()
        runner.invoke(app, ["project", "add", "PERSONAL", "my-app"])

        result = runner.invoke(app, ["project", "list", "PERSONAL"])
        assert result.exit_code == 0, result.output
        assert "my-app" in result.output

    def test_project_list_empty(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        _setup_profile(app, tmp_path, config_path)

        result = runner.invoke(app, ["project", "list", "PERSONAL"])
        assert result.exit_code == 0
        assert "No projects registered" in result.output

    def test_project_list_nonexistent_profile_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(app, ["project", "list", "NONEXISTENT"])
        assert result.exit_code == 1
        assert "not found" in result.output
