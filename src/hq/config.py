"""Config file management: load, save, ensure, validate."""

from pathlib import Path
from typing import Any

from pydantic import ValidationError
from ruamel.yaml import YAML
from xdg_base_dirs import xdg_config_home

from hq.models import HQConfig

_CONFIG_DIR = xdg_config_home() / "hq"
_CONFIG_PATH = _CONFIG_DIR / "config.yaml"

_DEFAULT_YAML = """\
# HQ configuration
# https://github.com/miro/hq
schema_version: 1
profiles: []
"""


def get_config_path() -> Path:
    """Return the resolved config file path."""
    return _CONFIG_PATH


def ensure_config(path: Path | None = None) -> Path:
    """Create default config if it does not exist. Returns the config path."""
    p = path or _CONFIG_PATH
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_DEFAULT_YAML)
    return p


def load_config(path: Path | None = None) -> HQConfig:
    """Load and validate config. Auto-creates if missing. Exits on invalid."""
    p = ensure_config(path)
    yaml = YAML()
    raw: Any = yaml.load(p.read_text()) or {}
    try:
        return HQConfig.model_validate(dict(raw) if raw else {})
    except ValidationError as e:
        raise SystemExit(
            f"[hq] Config error in {p}:\n{e}\n\nFix the config or delete it to reset."
        ) from e


def save_config(config: HQConfig, path: Path | None = None) -> None:
    """Save config preserving existing comments via ruamel.yaml round-trip."""
    p = path or _CONFIG_PATH
    yaml = YAML()
    if p.exists():
        existing = yaml.load(p.read_text())
        if existing is None:
            existing = {}
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        existing = {}
    existing["schema_version"] = config.schema_version
    existing["profiles"] = [dict(prof) for prof in config.profiles]
    with p.open("w") as f:
        yaml.dump(existing, f)
