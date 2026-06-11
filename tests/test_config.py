"""Tests for HQ config system."""

import pytest
from pathlib import Path
from hq.models import HQConfig
from hq.config import load_config, save_config, ensure_config
from hq import config as config_module


class TestHQConfigModel:
    def test_defaults(self):
        config = HQConfig()
        assert config.schema_version == 1
        assert config.profiles == []

    def test_validate_empty_dict(self):
        config = HQConfig.model_validate({})
        assert config.schema_version == 1
        assert config.profiles == []

    def test_validate_invalid_schema_version(self):
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            HQConfig.model_validate({"schema_version": "not_a_number"})


class TestEnsureConfig:
    def test_creates_missing_config(self, tmp_path):
        config_path = tmp_path / "hq" / "config.yaml"
        result = ensure_config(config_path)
        assert result == config_path
        assert config_path.exists()
        content = config_path.read_text()
        assert "schema_version: 1" in content
        assert "profiles: []" in content

    def test_preserves_existing_config(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        config_path.write_text("schema_version: 2\nprofiles: []\n")
        ensure_config(config_path)
        assert "schema_version: 2" in config_path.read_text()


class TestLoadConfig:
    def test_load_creates_and_returns_defaults(self, tmp_path):
        config_path = tmp_path / "hq" / "config.yaml"
        config = load_config(config_path)
        assert config.schema_version == 1
        assert config.profiles == []
        assert config_path.exists()

    def test_load_valid_config(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        config_path.write_text("schema_version: 2\nprofiles: []\n")
        config = load_config(config_path)
        assert config.schema_version == 2

    def test_load_empty_yaml_returns_defaults(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        config_path.write_text("")
        config = load_config(config_path)
        assert config.schema_version == 1
        assert config.profiles == []

    def test_load_invalid_config_exits(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        config_path.write_text("schema_version: not_a_number\n")
        from hq.config import ConfigError
        with pytest.raises(ConfigError, match="Config error"):
            load_config(config_path)

    def test_load_malformed_yaml_raises_config_error(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        config_path.write_text("profiles: [unclosed\n")
        from hq.config import ConfigError
        with pytest.raises(ConfigError):
            load_config(config_path)

    def test_load_non_dict_root_raises_config_error(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        config_path.write_text("- a\n- b\n")
        from hq.config import ConfigError
        with pytest.raises(ConfigError):
            load_config(config_path)

    def test_config_error_is_exception_subclass(self):
        from hq.config import ConfigError
        assert issubclass(ConfigError, Exception)
        assert not issubclass(ConfigError, SystemExit)


class TestSaveConfig:
    def test_save_preserves_comments(self, tmp_path):
        config_path = tmp_path / "config.yaml"
        config_path.write_text("# My custom comment\nschema_version: 1\nprofiles: []\n")
        config = HQConfig(schema_version=1, profiles=[])
        save_config(config, config_path)
        content = config_path.read_text()
        assert "# My custom comment" in content
        assert "schema_version: 1" in content

    def test_save_creates_file_if_missing(self, tmp_path):
        config_path = tmp_path / "new" / "config.yaml"
        config = HQConfig()
        save_config(config, config_path)
        assert config_path.exists()
        content = config_path.read_text()
        assert "schema_version: 1" in content


class TestCLIBoundary:
    def test_load_config_or_exit_clean_exit(self, tmp_path, capsys):
        """load_config_or_exit converts ConfigError to SystemExit(1) at CLI boundaries."""
        from hq.config import load_config_or_exit

        config_path = tmp_path / "config.yaml"
        config_path.write_text("schema_version: not_a_number\n")

        with pytest.raises(SystemExit) as exc_info:
            load_config_or_exit(config_path)

        assert exc_info.value.code == 1
        captured = capsys.readouterr()
        assert "Config error" in captured.err


class TestSidebarSurvival:
    def test_sidebar_reload_survives_invalid_config(self, tmp_path):
        """Sidebar reload pattern: except Exception catches ConfigError so TUI loop survives.

        This is the crux of the bug fix — ConfigError is an Exception subclass,
        so the sidebar's existing `except Exception` guards catch it without change.
        """
        bad_path = tmp_path / "config.yaml"
        bad_path.write_text("schema_version: not_a_number\n")

        def _reload():
            try:
                return load_config(bad_path)
            except Exception:
                return "fallback"

        assert _reload() == "fallback"
