"""Inspector module — discover and display effective Claude Code configuration for a project."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Union

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from hq.config import load_config_or_exit

console = Console()


def collect_claude_mds(project_path: str) -> list[tuple[str, Path]]:
    """Walk up the directory tree from project_path collecting all CLAUDE.md files.

    Labels:
    - "project" for the project directory itself
    - "parent" for intermediate ancestor directories
    - "global" for ~/.claude/CLAUDE.md (added separately if not already found during walk)

    Returns list of (source_label, path) tuples, project first then parents then global.
    """
    results: list[tuple[str, Path]] = []
    start = Path(project_path).resolve()
    global_claude = Path.home() / ".claude" / "CLAUDE.md"

    found_paths: set[Path] = set()
    current = start
    first = True

    while True:
        candidate = current / "CLAUDE.md"
        if candidate.exists():
            label = "project" if first else "parent"
            results.append((label, candidate))
            found_paths.add(candidate.resolve())
        # Move up one level
        parent = current.parent
        if parent == current:
            # Reached filesystem root
            break
        current = parent
        first = False

    # Separately check global ~/.claude/CLAUDE.md
    if global_claude.exists() and global_claude.resolve() not in found_paths:
        results.append(("global", global_claude))

    return results


def discover_skills(project_path: str) -> list[tuple[str, Path, list[str]]]:
    """Discover skills subdirectories from project, parent dirs, and global.

    Returns list of (source_label, skills_dir_path, [skill_name1, ...]) tuples.
    Labels: "project" for project path, "parent" for ancestors, "global" for ~/.claude/skills/.
    """
    results: list[tuple[str, Path, list[str]]] = []
    start = Path(project_path).resolve()
    global_skills = Path.home() / ".claude" / "skills"

    visited_paths: set[Path] = set()
    current = start
    first = True

    while True:
        skills_dir = current / ".claude" / "skills"
        if skills_dir.is_dir() and skills_dir.resolve() not in visited_paths:
            skill_names = sorted(
                entry.name for entry in skills_dir.iterdir() if entry.is_dir()
            )
            if skill_names:
                label = "project" if first else "parent"
                results.append((label, skills_dir, skill_names))
                visited_paths.add(skills_dir.resolve())

        parent = current.parent
        if parent == current:
            break
        current = parent
        first = False

    # Global ~/.claude/skills/
    if global_skills.is_dir() and global_skills.resolve() not in visited_paths:
        skill_names = sorted(
            entry.name for entry in global_skills.iterdir() if entry.is_dir()
        )
        if skill_names:
            results.append(("global", global_skills, skill_names))

    return results


def discover_hooks(project_path: str) -> list[tuple[str, str, str]]:
    """Discover hook configurations from settings.json files.

    Checks:
    - {project_path}/.claude/settings.json (source="project")
    - ~/.claude/settings.json (source="global")

    Returns list of (event_name, command_string, source) tuples.
    Handles missing files and malformed JSON gracefully.
    """
    results: list[tuple[str, str, str]] = []

    locations: list[tuple[Path, str]] = [
        (Path(project_path) / ".claude" / "settings.json", "project"),
        (Path.home() / ".claude" / "settings.json", "global"),
    ]

    for settings_path, source in locations:
        if not settings_path.exists():
            continue
        try:
            data = json.loads(settings_path.read_text())
        except (json.JSONDecodeError, OSError):
            continue

        hooks = data.get("hooks", {})
        if not isinstance(hooks, dict):
            continue

        for event_name, hook_list in hooks.items():
            if not isinstance(hook_list, list):
                continue
            for hook_entry in hook_list:
                if not isinstance(hook_entry, dict):
                    continue
                inner_hooks = hook_entry.get("hooks")
                if isinstance(inner_hooks, list):
                    # Claude Code schema: commands nest one level deeper
                    for inner in inner_hooks:
                        if not isinstance(inner, dict):
                            continue
                        command = inner.get("command", "")
                        if command:
                            results.append((event_name, command, source))
                else:
                    # Legacy/flat entry with a top-level command
                    command = hook_entry.get("command", "")
                    if command:
                        results.append((event_name, command, source))

    return results


def discover_mcp_servers(project_path: str) -> list[tuple[str, str, dict]]:
    """Discover MCP server configurations from all known locations.

    Checks in order:
    1. {project_path}/.mcp.json (source="project")
    2. ~/.claude.json (source="global (~/.claude.json)")
    3. ~/.claude/.mcp.json (source="global (~/.claude/.mcp.json)")

    Returns list of (source_label, server_name, server_config) tuples.
    Handles missing files and malformed JSON gracefully.
    """
    results: list[tuple[str, str, dict]] = []

    locations: list[tuple[Path, str]] = [
        (Path(project_path) / ".mcp.json", "project"),
        (Path.home() / ".claude.json", "global (~/.claude.json)"),
        (Path.home() / ".claude" / ".mcp.json", "global (~/.claude/.mcp.json)"),
    ]

    for mcp_path, source in locations:
        if not mcp_path.exists():
            continue
        try:
            data = json.loads(mcp_path.read_text())
        except (json.JSONDecodeError, OSError):
            continue

        for name, cfg in data.get("mcpServers", {}).items():
            if isinstance(cfg, dict):
                results.append((source, name, cfg))

    return results


def _render_claude_md_panel(items: list[tuple[str, Path]]) -> Panel:
    """Render the CLAUDE.md Rules panel.

    Per T-04-11: uses Text() for CLAUDE.md content display (not raw console.print)
    to prevent Rich markup injection from arbitrary file content.
    """
    content = Text()

    if not items:
        content.append("(no CLAUDE.md files found)", style="dim")
    else:
        for idx, (source, path) in enumerate(items):
            if idx > 0:
                content.append("\n")
            # Label line
            content.append(f"{source}: ", style="dim")
            content.append(str(path) + "\n")

            # Read file content safely
            try:
                file_content = path.read_text()
            except OSError:
                content.append("  (unreadable)\n", style="dim")
                continue

            if not file_content.strip():
                content.append("  (empty)\n", style="dim")
                continue

            # Extract first 5 heading lines
            headings = re.findall(r"^#{1,6}.+", file_content, re.MULTILINE)[:5]
            if headings:
                for heading in headings:
                    # Use Text.from_markup is risky — use plain text to avoid injection
                    content.append(f"  {heading}\n")
            else:
                line_count = len(file_content.splitlines())
                content.append(f"  ({line_count} lines)\n", style="dim")

    return Panel(content, title="CLAUDE.md Rules")


def _render_skills_panel(items: list[tuple[str, Path, list[str]]]) -> Panel:
    """Render the Skills panel."""
    if not items:
        content = Text("(no skills directories found)", style="dim")
        return Panel(content, title="Skills")

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 1))
    table.add_column("Source")
    table.add_column("Path")
    table.add_column("Skills")

    for source, path, skill_names in items:
        table.add_row(source, str(path), ", ".join(skill_names))

    return Panel(table, title="Skills")


def _render_hooks_panel(items: list[tuple[str, str, str]]) -> Panel:
    """Render the Hooks panel."""
    if not items:
        content = Text("(no hooks configured)", style="dim")
        return Panel(content, title="Hooks")

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 1))
    table.add_column("Event")
    table.add_column("Command")
    table.add_column("Source")

    for event, command, source in items:
        table.add_row(event, command, source)

    return Panel(table, title="Hooks")


def _render_mcp_panel(items: list[tuple[str, str, dict]]) -> Panel:
    """Render the MCP Servers panel."""
    if not items:
        content = Text("(no MCP servers configured)", style="dim")
        return Panel(content, title="MCP Servers")

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 1))
    table.add_column("Name")
    table.add_column("Command / URL")
    table.add_column("Source")

    for source, name, cfg in items:
        # Extract command or URL from server config
        cmd = cfg.get("command", cfg.get("url", ""))
        args = cfg.get("args", [])
        if isinstance(cmd, list):
            cmd = " ".join(cmd)
        if args and isinstance(args, list):
            cmd = f"{cmd} {' '.join(str(a) for a in args)}"
        table.add_row(name, cmd, source)

    return Panel(table, title="MCP Servers")


def _resolve_project_path(project_arg: str) -> str:
    """Resolve a project argument to an absolute filesystem path.

    Resolution order:
    1. Try as a registered project name (look up in config, return resolved path)
    2. Try as a filesystem path (absolute or relative via Path.resolve())
    3. Raise ValueError if path doesn't exist

    Per T-04-07: Path(project_arg).resolve() normalizes path traversal attempts.
    Existence is validated via is_dir() check.
    """
    config = load_config_or_exit()

    # 1. Try as a registered project name
    for profile in config.profiles:
        for project in profile.projects:
            if project.name == project_arg:
                resolved = Path(profile.root) / project.path
                return str(resolved)

    # 2. Try as a filesystem path
    candidate = Path(project_arg).resolve()
    if candidate.exists():
        return str(candidate)

    # 3. Not found — raise with appropriate error messages per UI-SPEC Copywriting Contract
    # Check if it looked like a project name (no path separators, no leading slash)
    if not project_arg.startswith("/") and "/" not in project_arg and "\\" not in project_arg:
        raise ValueError(
            f'Project "{project_arg}" not found. Run `hq project list` to see registered projects.'
        )
    else:
        raise ValueError(f'Path "{project_arg}" does not exist.')


def run_inspector(project_arg: str) -> None:
    """Main entry point for `hq inspect <project>`.

    Resolves project path, runs all 4 discovery functions, renders Rich panels.
    Panels rendered in order: CLAUDE.md Rules, Skills, Hooks, MCP Servers.
    """
    project_path = _resolve_project_path(project_arg)

    claude_mds = collect_claude_mds(project_path)
    skills = discover_skills(project_path)
    hooks = discover_hooks(project_path)
    mcp_servers = discover_mcp_servers(project_path)

    console.print(_render_claude_md_panel(claude_mds))
    console.print(_render_skills_panel(skills))
    console.print(_render_hooks_panel(hooks))
    console.print(_render_mcp_panel(mcp_servers))
