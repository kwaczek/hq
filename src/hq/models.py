"""Pydantic models for HQ configuration."""

from pydantic import BaseModel, field_validator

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

    name: str
    root: str
    color: str
    projects: list[Project] = []

    @field_validator("name", mode="before")
    @classmethod
    def uppercase_name(cls, v: str) -> str:
        return v.upper()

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


class HQConfig(BaseModel):
    """Root configuration schema for ~/.config/hq/config.yaml."""

    schema_version: int = 1
    profiles: list[Profile] = []
    agents: list[Agent] = [
        Agent(name="claude", command="claude"),
        Agent(name="codex", command="codex"),
    ]
