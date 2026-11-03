"""Stable identities for independent project views of a profile."""

import hashlib

from hq.models import Profile, Project


def select_project(profile: Profile, name: str) -> Project:
    matches = [p for p in profile.projects if p.name == name or p.path == name]
    if len(matches) != 1:
        raise ValueError(f"Project {name!r} not found uniquely in profile {profile.name}.")
    return matches[0]


def project_key(profile: Profile, project: Project) -> str:
    # Paths survive display-name changes. Hashes keep shell, tmux and file names safe.
    digest = hashlib.sha256(project.path.encode()).hexdigest()[:20].upper()
    return f"{profile.name}--PROJECT--{digest}"
