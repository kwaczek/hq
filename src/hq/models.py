"""Pydantic models for HQ configuration."""

from pydantic import BaseModel


class HQConfig(BaseModel):
    """Root configuration schema for ~/.config/hq/config.yaml."""

    schema_version: int = 1
    profiles: list[dict] = []
