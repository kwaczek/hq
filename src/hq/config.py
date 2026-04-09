"""Config file management: load, save, ensure, validate."""

from pathlib import Path
from typing import Any

from pydantic import ValidationError
from ruamel.yaml import YAML
from xdg_base_dirs import xdg_config_home

from hq.models import HQConfig, Profile, Project

_CONFIG_DIR = xdg_config_home() / "hq"
_CONFIG_PATH = _CONFIG_DIR / "config.yaml"

_DEFAULT_YAML = """\
# HQ configuration
# https://github.com/miro/hq
schema_version: 1
profiles: []
agents:
  - name: claude
    command: claude
  - name: codex
    command: codex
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
    existing["profiles"] = [p.model_dump() for p in config.profiles]
    existing["agents"] = [a.model_dump() for a in config.agents]
    with p.open("w") as f:
        yaml.dump(existing, f)


def find_profile(config: HQConfig, name: str) -> Profile | None:
    """Return the Profile matching name (case-insensitive), or None if not found."""
    normalized = name.upper()
    for profile in config.profiles:
        if profile.name == normalized:
            return profile
    return None


def add_profile(config: HQConfig, profile: Profile) -> None:
    """Add a profile to config. Raises ValueError if a profile with the same name exists."""
    if find_profile(config, profile.name) is not None:
        raise ValueError(f"Profile {profile.name} already exists")
    config.profiles.append(profile)


def remove_profile(config: HQConfig, name: str) -> Profile:
    """Remove and return the named profile. Raises ValueError if not found."""
    profile = find_profile(config, name)
    if profile is None:
        raise ValueError(f"Profile {name.upper()} not found")
    config.profiles.remove(profile)
    return profile


def update_profile(config: HQConfig, name: str, **kwargs: Any) -> Profile:
    """Update editable fields (root, color) of a profile. Raises ValueError if not found."""
    profile = find_profile(config, name)
    if profile is None:
        raise ValueError(f"Profile {name.upper()} not found")
    for key, value in kwargs.items():
        if value is not None and key in ("root", "color"):
            setattr(profile, key, value)
    return profile


def add_project(config: HQConfig, profile_name: str, project: Project) -> None:
    """Add a project to a profile. Raises ValueError if profile not found or project already exists."""
    profile = find_profile(config, profile_name)
    if profile is None:
        raise ValueError(f"Profile {profile_name.upper()} not found")
    for existing in profile.projects:
        if existing.name == project.name:
            raise ValueError(f"Project {project.name} already exists in {profile.name}")
    profile.projects.append(project)


def remove_project(config: HQConfig, profile_name: str, project_name: str) -> Project:
    """Remove and return a project from a profile. Raises ValueError if not found."""
    profile = find_profile(config, profile_name)
    if profile is None:
        raise ValueError(f"Profile {profile_name.upper()} not found")
    for project in profile.projects:
        if project.name == project_name:
            profile.projects.remove(project)
            return project
    raise ValueError(f"Project {project_name} not found in {profile.name}")
