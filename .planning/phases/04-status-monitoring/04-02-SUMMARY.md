---
phase: 04-status-monitoring
plan: 02
subsystem: inspector
tags: [inspector, cli, rich, discovery, configuration]
dependency_graph:
  requires: []
  provides: [hq-inspect-command, inspector-module]
  affects: [src/hq/cli.py]
tech_stack:
  added: []
  patterns: [walk-up-discovery, rich-panels, lazy-import, Text-for-injection-safety]
key_files:
  created:
    - src/hq/inspector.py
    - tests/test_inspector.py
  modified:
    - src/hq/cli.py
    - tests/test_cli.py
decisions:
  - "Use Text() not raw markup for CLAUDE.md content display (T-04-11 — prevents Rich markup injection)"
  - "Check ~/.claude.json as primary MCP source per RESEARCH Pitfall 5 (not just ~/.claude/.mcp.json)"
  - "Walk to filesystem root during collect_claude_mds, add global check separately to avoid duplicates"
metrics:
  duration: 3 minutes
  completed: 2026-04-07
  tasks: 2
  files: 4
---

# Phase 04 Plan 02: Inspector Command Summary

**One-liner:** `hq inspect <project>` discovers and renders CLAUDE.md rules, skills, hooks, and MCP servers as Rich panels using directory walk-up with project/parent/global source annotations.

## What Was Built

### src/hq/inspector.py (new)

Four discovery functions that walk the filesystem collecting configuration:

- **`collect_claude_mds(project_path)`** — Walks from project up to filesystem root, labeling CLAUDE.md files as `project`, `parent`, or `global`. Separately checks `~/.claude/CLAUDE.md` as global to avoid duplicates when project is nested under home.

- **`discover_skills(project_path)`** — Finds `.claude/skills/` directories at project level, parent dirs, and `~/.claude/skills/`. Returns (source, path, [skill_names]) tuples.

- **`discover_hooks(project_path)`** — Reads `{project}/.claude/settings.json` and `~/.claude/settings.json`, extracts event/command pairs from the hooks dict. Wraps all file reads in try/except for JSONDecodeError, OSError.

- **`discover_mcp_servers(project_path)`** — Checks three locations: `{project}/.mcp.json`, `~/.claude.json` (primary per RESEARCH Pitfall 5), and `~/.claude/.mcp.json`. Returns (source, name, config) tuples.

Four Rich panel renderers:

- **`_render_claude_md_panel()`** — Uses `Text()` for CLAUDE.md content (T-04-11: prevents Rich markup injection). Shows first 5 headings or line count if no headings.
- **`_render_skills_panel()`** — Rich Table with Source/Path/Skills columns.
- **`_render_hooks_panel()`** — Rich Table with Event/Command/Source columns.
- **`_render_mcp_panel()`** — Rich Table with Name/Command-URL/Source columns.

All panels show `[dim](no ... found)[/dim]` empty state messages per UI-SPEC copywriting contract.

**`_resolve_project_path(project_arg)`** — Tries config lookup first, then absolute path, raises `ValueError` with UI-SPEC error message strings for not-found cases.

**`run_inspector(project_arg)`** — Main entry point: resolves path, calls all 4 discovery functions, prints all 4 panels.

### src/hq/cli.py (modified)

Added `hq inspect` command following established patterns:

```python
@app.command()
def inspect(
    project: Annotated[str, typer.Argument(help="Project name or path to inspect")],
) -> None:
    """Show effective Claude Code configuration for a project."""
    from hq.inspector import run_inspector
    try:
        run_inspector(project)
    except ValueError as e:
        console.print(f"[red]Error:[/] {e}")
        raise typer.Exit(1)
```

### tests/test_inspector.py (new, 22 tests)

Covers all discovery functions, panel renderers, and path resolution with `tmp_path` fixtures and `patch("hq.inspector.Path.home", ...)` to isolate from real user filesystem.

### tests/test_cli.py (modified, +4 tests)

Added tests for: inspect with valid path, ValueError handling, --help appearance, argument description.

## Test Results

- `uv run pytest tests/test_inspector.py tests/test_cli.py`: **31/31 passed**
- `uv run pytest tests/`: **238/238 passed** (no regressions)

## Deviations from Plan

None - plan executed exactly as written.

## Known Stubs

None. All discovery functions return real data from filesystem traversal.

## Threat Flags

No new threat surface beyond what is documented in the plan's threat model. All mitigations from T-04-07 through T-04-11 implemented:
- T-04-07: `Path(project_arg).resolve()` normalizes path traversal attempts, `path.exists()` check before walking
- T-04-08: `discover_hooks` wraps all reads in try/except, uses `.get()` on all dict keys, never executes commands
- T-04-09: Same JSON safety as T-04-08 in `discover_mcp_servers`
- T-04-11: `_render_claude_md_panel` uses `Text()` objects, not raw `console.print()` with file content

## Self-Check: PASSED

| Item | Status |
|------|--------|
| src/hq/inspector.py | FOUND |
| tests/test_inspector.py | FOUND |
| Commit e2c6c4b (RED tests) | FOUND |
| Commit 9fc442e (inspector.py) | FOUND |
| Commit 1203654 (CLI + tests) | FOUND |
| 238 tests passing | VERIFIED |
