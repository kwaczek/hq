"""Tests for hq profile CLI subcommands."""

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


class TestProfileAdd:
    def test_profile_add_success(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(app, ["profile", "add", "personal", "--root", str(tmp_path), "--color", "blue"])
        assert result.exit_code == 0, result.output
        assert "Profile PERSONAL created" in result.output

    def test_profile_add_nonexistent_root_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(
            app,
            ["profile", "add", "personal", "--root", str(tmp_path / "missing"), "--color", "blue"],
        )
        assert result.exit_code == 1
        assert "does not exist" in result.output

    def test_profile_add_invalid_color_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(
            app,
            ["profile", "add", "personal", "--root", str(tmp_path), "--color", "purple"],
        )
        assert result.exit_code == 1
        assert "Error" in result.output

    def test_profile_add_duplicate_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        runner.invoke(app, ["profile", "add", "PERSONAL", "--root", str(tmp_path), "--color", "blue"])
        result = runner.invoke(
            app,
            ["profile", "add", "personal", "--root", str(tmp_path), "--color", "green"],
        )
        assert result.exit_code == 1
        assert "already exists" in result.output

    def test_profile_add_stores_uppercase_name(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(app, ["profile", "add", "work", "--root", str(tmp_path), "--color", "green"])
        assert result.exit_code == 0, result.output
        assert "WORK" in result.output


class TestProfileList:
    def test_profile_list_empty(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(app, ["profile", "list"])
        assert result.exit_code == 0
        assert "No profiles configured" in result.output

    def test_profile_list_shows_profiles(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        runner.invoke(app, ["profile", "add", "PERSONAL", "--root", str(tmp_path), "--color", "blue"])
        result = runner.invoke(app, ["profile", "list"])
        assert result.exit_code == 0
        assert "PERSONAL" in result.output
        # dot indicator present somewhere
        assert "●" in result.output

    def test_profile_list_shows_multiple(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        runner.invoke(app, ["profile", "add", "P1", "--root", str(tmp_path), "--color", "blue"])
        runner.invoke(app, ["profile", "add", "P2", "--root", str(tmp_path), "--color", "green"])
        result = runner.invoke(app, ["profile", "list"])
        assert result.exit_code == 0
        assert "P1" in result.output
        assert "P2" in result.output


class TestProfileEdit:
    def test_profile_edit_color(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        runner.invoke(app, ["profile", "add", "PERSONAL", "--root", str(tmp_path), "--color", "blue"])
        result = runner.invoke(app, ["profile", "edit", "PERSONAL", "--color", "green"])
        assert result.exit_code == 0, result.output
        assert "updated" in result.output

    def test_profile_edit_no_options_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        runner.invoke(app, ["profile", "add", "PERSONAL", "--root", str(tmp_path), "--color", "blue"])
        result = runner.invoke(app, ["profile", "edit", "PERSONAL"])
        assert result.exit_code == 1

    def test_profile_edit_not_found_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(app, ["profile", "edit", "NONEXISTENT", "--color", "red"])
        assert result.exit_code == 1
        assert "Error" in result.output

    def test_profile_edit_invalid_color_fails_and_config_stays_loadable(self, tmp_path):
        """Regression #37: an invalid --color must not be written to disk."""
        from hq.config import load_config

        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        runner.invoke(app, ["profile", "add", "PERSONAL", "--root", str(tmp_path), "--color", "blue"])
        result = runner.invoke(app, ["profile", "edit", "PERSONAL", "--color", "purple"])
        assert result.exit_code == 1
        assert "Error" in result.output
        # Config on disk must still load and keep the original color
        config = load_config()
        assert config.profiles[0].color == "blue"


class TestProfileRm:
    def test_profile_rm_confirms_and_removes(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        runner.invoke(app, ["profile", "add", "PERSONAL", "--root", str(tmp_path), "--color", "blue"])
        result = runner.invoke(app, ["profile", "rm", "PERSONAL"], input="y\n")
        assert result.exit_code == 0, result.output
        assert "removed" in result.output

    def test_profile_rm_abort_does_nothing(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        runner.invoke(app, ["profile", "add", "PERSONAL", "--root", str(tmp_path), "--color", "blue"])
        result = runner.invoke(app, ["profile", "rm", "PERSONAL"], input="n\n")
        assert result.exit_code == 0
        # profile should still exist
        list_result = runner.invoke(app, ["profile", "list"])
        assert "PERSONAL" in list_result.output

    def test_profile_rm_not_found_fails(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        app = _make_app(config_path)
        result = runner.invoke(app, ["profile", "rm", "NONEXISTENT"], input="y\n")
        assert result.exit_code == 1
        assert "Error" in result.output
