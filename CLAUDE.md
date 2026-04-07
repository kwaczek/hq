<!-- GSD:project-start source:PROJECT.md -->
## Project

**HQ — Agent Session Headquarters**

A Python CLI tool that turns iTerm2 into a unified command center for managing AI coding agent sessions. One iTerm2 window splits into two: a persistent Rich TUI sidebar on the left showing all profiles, projects, and live agent status — and a tmux-managed panel on the right where real agent sessions run. Select a session in the sidebar, the right panel switches instantly. You see everything at a glance without leaving your terminal.

**Core Value:** One command gets you from terminal to working with an agent in any project — and you never lose track of what's running where.

### Constraints

- **Stack**: Python — iTerm2 Python API and libtmux are Python-native
- **Terminal multiplexer**: tmux — manages agent sessions, enables switching without killing processes
- **Config format**: YAML (~/.config/hq/config.yaml) — human-readable, easy to hand-edit
- **Distribution**: pip install or brew — standard Python packaging
- **Platform**: macOS only (iTerm2 dependency)
- **Agent state**: Limited to what hooks and process monitoring can provide — no internal agent APIs exist
<!-- GSD:project-end -->

<!-- GSD:stack-start source:research/STACK.md -->
## Technology Stack

## Recommended Stack
### Core Technologies
| Technology | Version | Purpose | Why Recommended |
|------------|---------|---------|-----------------|
| Python | >=3.10 | Runtime | Required floor for Typer 0.24+ and PyObjC 12+; asyncio subprocess improvements in 3.10+ are needed for iTerm2 API patterns |
| iterm2 | 2.14 | Window/tab/color/session control | The only Python interface to iTerm2's native API. async-native, officially maintained by iTerm2 author. No alternative exists. |
| Typer | 0.24.1 | CLI argument parsing and subcommands | Type-hint-native, bundles Rich for output formatting, auto-generates help text, lower boilerplate than Click for greenfield tools. Click 38% market share but Typer wins for new projects. |
| Rich | 14.3.3 | Terminal output: tables, colors, prompts | Bundled as Typer dependency, but used directly for interactive pickers, status badges, and profile/session lists. Industry standard for terminal UI in 2025. |
| ruamel.yaml | 0.19.1 | Config file read/write | Preserves comments and formatting on round-trip load-modify-save. Config files are hand-edited by users — PyYAML strips comments on write, ruamel.yaml does not. YAML 1.2 compliant. |
| psutil | 7.2.2 | Process monitoring and cleanup | Track PIDs of launched agent processes, detect crashes, orphan cleanup on exit. Only library with reliable cross-process monitoring on macOS. `psutil.Popen` wraps subprocess for combined management. |
| Pydantic v2 | >=2.8 | Config schema validation | Validate loaded YAML config against a typed schema before use. Catches malformed configs with clear error messages. Works cleanly on top of ruamel.yaml load output. |
### Supporting Libraries
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pyobjc-framework-Cocoa | 12.1 | Launch iTerm2 if not running via NSWorkspace | Only needed for the `hq open` cold-start path where iTerm2 may not be running yet. `iterm2` pip package uses it internally; explicit dependency only if calling `NSWorkspace.sharedWorkspace().launchApplication_()` directly. |
| asyncio | stdlib | Event loop for iTerm2 API | iTerm2 Python API is async-native (`run_until_complete`, `run_forever`). No external lib needed; stdlib asyncio is the foundation. |
| subprocess | stdlib | Launch agent processes (Claude Code, Codex) | Start agent CLI processes in iTerm2 tabs via `async_send_text`. Track via psutil. |
| pathlib | stdlib | Config file path management | `~/.config/hq/config.yaml` resolution, project directory traversal. Prefer over `os.path` throughout. |
| xdg-base-dirs | 6.0.1 | XDG config path resolution | Resolves `~/.config/hq/` properly across macOS environments. Lightweight, avoids hardcoding paths. |
### Development Tools
| Tool | Purpose | Notes |
|------|---------|-------|
| uv | Dependency management and packaging | Fastest Python package manager as of 2025; replaces pip + virtualenv. `uv sync` for dev, `uv build` for distribution. Generates lockfiles. |
| hatchling | Build backend | Standard pyproject.toml build backend for `pip install` and `brew` distribution. Declare `[project.scripts]` entry point for `hq` command. |
| pyproject.toml | Project metadata and packaging | Single source of truth for dependencies, version, entry points. Required for pip-installable distribution. |
| pytest | Test runner | Standard. Use `pytest-asyncio` for testing iTerm2 API interaction paths. |
| ruff | Linting + formatting | Replaces flake8 + black + isort in one tool; extremely fast. Standard for Python projects in 2025. |
## Installation
# Core runtime dependencies
# macOS launch support (only if calling NSWorkspace directly)
# XDG paths
# Dev tools (not distributed)
## Alternatives Considered
| Recommended | Alternative | When to Use Alternative |
|-------------|-------------|-------------------------|
| Typer 0.24 | Click 8.x | If you need a plugin ecosystem or are migrating an existing Click app. For greenfield, Typer's type-hint ergonomics win. |
| ruamel.yaml | PyYAML | Never for config files users hand-edit. PyYAML strips comments on write, breaking user customizations. PyYAML is fine for read-only parsing pipelines. |
| ruamel.yaml | tomllib + TOML | If config never needs inline comments and users prefer TOML syntax. YAML reads more naturally for non-developers; stick with YAML given PROJECT.md decision. |
| psutil | subprocess only | If you only need to launch and forget. psutil is needed the moment you need process lifecycle tracking, PID reuse detection, or cleanup-on-exit. |
| Pydantic v2 | dataclasses + manual validation | Only for extremely simple, never-changing configs. Pydantic v2 is fast enough (Rust core) to not need this tradeoff. |
| uv | Poetry | Poetry is slower and uses its own resolver. uv is the 2025 standard for new projects. |
## What NOT to Use
| Avoid | Why | Use Instead |
|-------|-----|-------------|
| PyYAML | Strips comments from YAML on write. Users hand-edit `~/.config/hq/config.yaml` — losing their comments destroys trust. Also YAML 1.1 only (interprets `yes`/`no` as booleans). | ruamel.yaml |
| argparse | No type hints, verbose boilerplate, manual help text. Fine for stdlib scripts; wrong for a distributed tool. | Typer |
| Click (directly) | More boilerplate than Typer for greenfield. Typer wraps Click — you get all of Click's power with 60% less code. | Typer (which uses Click under the hood) |
| Textual | Full TUI framework — overkill when iTerm2 IS the interface. iTerm2's tab/window system replaces a TUI. Adds 30MB+ dependency for nothing gained. | Rich for simple lists/tables, iTerm2 API for the UI shell |
| asyncio.subprocess directly | Lower-level than psutil.Popen. Doesn't give you process-tree visibility, CPU/memory monitoring, or reliable orphan detection. | psutil.Popen + asyncio |
| Hardcoded `~/.config` path | Breaks if XDG_CONFIG_HOME is set or home directory is non-standard. | xdg-base-dirs |
| iterm2 daemon scripts (auto-launch) | iTerm2 auto-launch scripts run inside iTerm2's embedded Python interpreter, not your project's virtualenv. CLI tools should use `iterm2.run_until_complete()` invoked from the user's shell, not daemon auto-launch. | `iterm2.run_until_complete(main)` called from your `hq` entry point |
## Stack Patterns by Variant
- Use `iterm2.run_until_complete(main, True)` — the `True` means retry until iTerm2 is running
- Use `pyobjc-framework-Cocoa` to launch iTerm2 via `NSWorkspace` if not already open
- Create window with `iterm2.Window.async_create(connection)`
- Set window tint per profile via `LocalWriteOnlyProfile.set_tab_color()` on each session
- Use `session.async_send_text("claude\n")` to start an agent in an existing iTerm2 session
- Track the launched process via `psutil` by inspecting the session's child processes
- Store PID in config/state file tied to the tab ID
- Claude Code hooks (already in place per PROJECT.md) write state to `~/.claude/projects/`
- Poll those JSONL files with `asyncio` rather than adding subprocess stdout parsing
- Use iTerm2's `session.async_set_name()` to update tab titles with status badges
- Load with `ruamel.yaml.YAML().load()` into a dict
- Validate with Pydantic v2 model: `HQConfig.model_validate(raw_dict)`
- Write back with `ruamel.yaml.YAML().dump()` — comments preserved
## Version Compatibility
| Package | Compatible With | Notes |
|---------|-----------------|-------|
| iterm2 2.14 | Python >=3.6 (classifiers), works on >=3.10 | Test with Python 3.11+; 3.10 is the effective floor from Typer/PyObjC |
| Typer 0.24.1 | Python >=3.10 | Hard requirement — do not target Python 3.9 |
| PyObjC 12.1 | Python >=3.10 | Matches Typer floor; all three agree on 3.10 minimum |
| ruamel.yaml 0.19.1 | Python >=3.9, so 3.10 fine | No conflicts |
| psutil 7.2.2 | Python >=3.6 | No conflicts |
| pydantic v2 | Python >=3.8 | No conflicts |
| Rich 14.3.3 | Python >=3.8 | No conflicts; bundled by Typer |
## iTerm2 API Key Notes
## Sources
- [iterm2 on PyPI](https://pypi.org/project/iterm2/) — version 2.14 confirmed (released 2026-02-26)
- [iTerm2 Python API docs v0.26](https://iterm2.com/python-api/) — capabilities verified (Window, Tab, Color, Session classes)
- [Set Tab Color example](https://iterm2.com/python-api/examples/settabcolor.html) — `LocalWriteOnlyProfile` + `iterm2.Color` pattern confirmed
- [Launch and Run example](https://iterm2.com/python-api/examples/launch_and_run.html) — `iterm2.Window.async_create`, PyObjC NSWorkspace pattern confirmed
- [Typer on PyPI](https://pypi.org/project/typer/) — version 0.24.1, Python >=3.10 confirmed (released 2026-02-21)
- [Rich docs](https://rich.readthedocs.io/en/stable/introduction.html) — version 14.3.3 confirmed
- [ruamel.yaml on PyPI](https://pypi.org/project/ruamel.yaml/) — version 0.19.1, Python >=3.9 confirmed
- [psutil on PyPI](https://pypi.org/project/psutil/) — version 7.2.2 confirmed (released 2026-01-28)
- [PyObjC on PyPI](https://pypi.org/project/pyobjc/) — version 12.1, Python >=3.10 confirmed (released 2025-11-14)
- [Python Packaging User Guide](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/) — pyproject.toml + hatchling pattern (HIGH confidence)
- [dasroot.net — CLI Tools 2025](https://dasroot.net/posts/2025/12/building-cli-tools-python-click-typer-argparse/) — Typer vs Click comparison (MEDIUM confidence, corroborated by PyPI stats)
- [ruamel.yaml vs PyYAML comparison](https://www.oreateai.com/blog/choosing-between-ruamelyaml-and-pyyaml-a-comprehensive-comparison/2ca85e856751622588a46a00a9a8e664) — comment preservation confirmed (HIGH confidence)
<!-- GSD:stack-end -->

<!-- GSD:conventions-start source:CONVENTIONS.md -->
## Conventions

Conventions not yet established. Will populate as patterns emerge during development.
<!-- GSD:conventions-end -->

<!-- GSD:architecture-start source:ARCHITECTURE.md -->
## Architecture

Architecture not yet mapped. Follow existing patterns found in the codebase.
<!-- GSD:architecture-end -->

<!-- GSD:skills-start source:skills/ -->
## Project Skills

No project skills found. Add skills to any of: `.claude/skills/`, `.agents/skills/`, `.cursor/skills/`, or `.github/skills/` with a `SKILL.md` index file.
<!-- GSD:skills-end -->

<!-- GSD:workflow-start source:GSD defaults -->
## GSD Workflow Enforcement

Before using Edit, Write, or other file-changing tools, start work through a GSD command so planning artifacts and execution context stay in sync.

Use these entry points:
- `/gsd-quick` for small fixes, doc updates, and ad-hoc tasks
- `/gsd-debug` for investigation and bug fixing
- `/gsd-execute-phase` for planned phase work

Do not make direct repo edits outside a GSD workflow unless the user explicitly asks to bypass it.
<!-- GSD:workflow-end -->



<!-- GSD:profile-start -->
## Developer Profile

> Profile not yet configured. Run `/gsd-profile-user` to generate your developer profile.
> This section is managed by `generate-claude-profile` -- do not edit manually.
<!-- GSD:profile-end -->
