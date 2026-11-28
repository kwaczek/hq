"""Pydantic models for HQ configuration."""

import re

from pydantic import BaseModel, ConfigDict, field_validator

PRESET_COLORS: set[str] = {
    "blue",
    "green",
    "cyan",
    "magenta",
    "yellow",
    "red",
    "orange",
    "white",
}


class Project(BaseModel):
    """A project registered under a profile."""

    name: str
    path: str  # relative to profile root (per D-04)


class Profile(BaseModel):
    """A named profile mapping a root folder and color to a set of projects."""

    # Re-run field validators on attribute assignment so e.g.
    # `hq profile edit --color` can't write an invalid color to disk (#37).
    model_config = ConfigDict(validate_assignment=True)

    name: str
    root: str
    color: str
    projects: list[Project] = []

    @field_validator("name", mode="before")
    @classmethod
    def uppercase_name(cls, v: str) -> str:
        # Profile names flow into tmux session names, shell commands, FIFO
        # and label file paths — restrict to characters safe in all of them.
        name = v.upper() if isinstance(v, str) else v
        if not isinstance(name, str) or not re.fullmatch(r"[A-Z0-9_-]+", name):
            raise ValueError(
                "Profile name may only contain letters, digits, '_' and '-'"
            )
        return name

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str) -> str:
        if v not in PRESET_COLORS:
            raise ValueError(
                f"Color must be one of: {', '.join(sorted(PRESET_COLORS))}"
            )
        return v


class Agent(BaseModel):
    """A configured agent command (per D-03)."""

    name: str
    command: str  # supports {project_path}, {session_id} placeholders


class RemoteHost(BaseModel):
    """How to reach hq on another machine (`hq --host NAME`). All fields optional."""

    ssh: str | None = None  # ssh destination; defaults to the host name itself
    hq: str = "hq"  # hq executable on the host
    # Prepended to PATH on the host: non-interactive ssh does not read rc files.
    path: list[str] = ["/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin"]


class HQConfig(BaseModel):
    """Root configuration schema for ~/.config/hq/config.yaml."""

    session_switch_key: str = "C-p"

    @field_validator("session_switch_key")
    @classmethod
    def validate_session_switch_key(cls, value: str) -> str:
        if not re.fullmatch(r"C-[a-z]", value) or value in {"C-f", "C-c", "C-d", "C-h", "C-i", "C-j", "C-m", "C-o", "C-q", "C-s", "C-z"}:
            raise ValueError("Use C-<letter>, excluding reserved terminal keys c/d/f/h/i/j/m/o/q/s/z")
        return value

    schema_version: int = 1
    profiles: list[Profile] = []
    hosts: dict[str, RemoteHost] = {}
    agents: list[Agent] = [
        Agent(name="claude", command="claude"),
        Agent(name="codex", command="codex"),
    ]
