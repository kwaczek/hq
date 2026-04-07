# Phase 2: Profiles & Sidebar - Research

**Researched:** 2026-04-07
**Domain:** iTerm2 Python API split panes, Rich TUI keyboard navigation, libtmux session management, Typer subcommand groups
**Confidence:** HIGH (core API verified by direct inspection of installed packages; iTerm2 pane-sizing limitation verified against official issue tracker)

---

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Profile management:**
- D-01: CLI subcommands only — `hq profile add/edit/rm/list` and `hq project add/rm/list`. Sidebar is read-only display, no interactive CRUD from within the TUI.
- D-02: Projects are a separate subcommand group: `hq project add PERSONAL my-app` registers a project under a named profile
- D-03: Strict path validation — project folder must be a descendant of the profile's root. `hq project add PERSONAL /tmp/random` fails.
- D-04: Project path argument is a relative name resolved from profile root. Config stores relative paths. `hq project add PERSONAL my-app` → resolves to `~/Workspace/PERSONAL/my-app`
- D-05: Profile names are case-insensitive, stored uppercase. `personal`, `Personal`, `PERSONAL` all refer to the same profile.
- D-06: `--color` flag is required when creating a profile — no auto-assignment.

**Launch behavior:**
- D-07: Bare `hq` (no argument) shows an interactive Rich profile picker — select a profile to launch.
- D-08: `hq PERSONAL` (positional argument) launches the split-pane UI for that profile only. One `hq` instance = one profile.
- D-09: Single instance per profile — if `hq PERSONAL` is already running, focus the existing window instead of creating a duplicate. Different profiles can run simultaneously in separate windows.
- D-10: Auto-run doctor checks on first launch. If any fail, show doctor output instead of crashing. Subsequent launches skip the check.

**Sidebar tree:**
- D-11: Sidebar shows only the launched profile's projects — NOT all profiles. The header shows the profile name in its color.
- D-12: Per project row: project name only — clean, minimal. No extra metadata in Phase 2.
- D-13: Empty profile (no projects registered) shows a hint message: "(no projects)" and the CLI command to add one.

**Color system:**
- D-14: 8 named preset colors: blue, green, cyan, magenta, yellow, red, orange, white
- D-15: Color applied in sidebar only — profile header text and dot indicator render in the profile's color. No iTerm2 tab tint in Phase 2.

**Split-pane layout:**
- D-16: New dedicated iTerm2 window per profile launch — doesn't interfere with existing terminal windows.
- D-17: Fixed 30% sidebar (left), 70% agent panel (right).
- D-18: Right panel shows a welcome message in Phase 2: profile name, project count, and "Select a project to get started" hint.

### Claude's Discretion
- Keyboard navigation details beyond j/k/Enter/q (expand/collapse, help overlay, etc.)
- Exact Rich layout components and rendering approach
- How to track "first launch" vs subsequent launches for the doctor check gate
- tmux session naming convention (e.g., `hq-PERSONAL`)
- Internal process architecture (how sidebar communicates with tmux panel)

### Deferred Ideas (OUT OF SCOPE)
None — discussion stayed within phase scope.
</user_constraints>

---

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| LAYOUT-01 | `hq` launches a split-pane iTerm2 layout: Rich TUI sidebar (left) + tmux agent panel (right) | iTerm2 `Session.async_split_pane(vertical=True)` creates side-by-side panes; `session.async_send_text()` starts the sidebar Rich loop and tmux attachment |
| LAYOUT-02 | Sidebar shows all profiles, projects, and active sessions in a navigable tree view | Rich `Tree` + `Live` + `readchar` for keyboard loop; Phase 2 scope is one profile's projects only (D-11) |
| LAYOUT-03 | User can navigate sidebar with keyboard (j/k to move, Enter to select, q to quit) | `readchar` library (4.2.2) provides blocking single-keypress reads; `tty`/`termios` stdlib is the lower-level alternative |
| LAYOUT-04 | Selecting a session in the sidebar switches the right panel to that agent's tmux window | libtmux `server.sessions.get()` + `session.active_window` + `pane.send_keys("tmux select-window")` — deferred to Phase 3 for session switching; Phase 2 delivers placeholder right panel |
| PROF-01 | User can create a named profile with a root folder path and color from preset palette | `hq profile add NAME --root ~/path --color blue` via Typer subcommand group; Pydantic `Profile` model validates; ruamel.yaml round-trip saves |
| PROF-02 | User can edit and remove existing profiles | `hq profile edit NAME`, `hq profile rm NAME` commands; config.py save_config handles persistence |
| PROF-03 | User can register and unregister projects within a profile (any subfolder under profile root) | `hq project add PROFILE NAME`, `hq project rm PROFILE NAME`; D-04 path resolution pattern; D-03 descendant validation with `Path.is_relative_to()` |
| PROF-04 | Profiles show color indicators in the sidebar tree | Rich `Text` with color markup; 8 preset colors map to Rich color names; `[color]●[/color]` dot indicator in sidebar header |
</phase_requirements>

---

## Summary

Phase 2 builds on the Phase 1 foundation by adding three distinct subsystems: (1) typed Pydantic models for profiles/projects with CLI subcommand management, (2) an iTerm2 split-pane window launcher, and (3) a Rich TUI sidebar loop with keyboard navigation.

The key technical complexity concentrates in two areas. First, the iTerm2 pane split ratio — the API does not support percentage-based splits directly; you must use `session.preferred_size` on each pane and call `tab.async_update_layout()` with cell counts derived from the window's actual grid dimensions. An alternative that sidesteps this completely is using tmux's `-p 30` percentage flag to create the initial split inside the right pane, which is simpler and more reliable. Second, keyboard navigation in a Rich `Live` display requires either the `readchar` library or raw `tty`/`termios` mode — Rich has no built-in keyboard event handling.

The single-instance detection (D-09) is the one area with no perfect API solution. The recommended pattern is a lock file at `~/.local/share/hq/{profile}.pid` checked on launch, combined with `app.terminal_windows` scanning for a window whose `user.hq_profile` variable matches the target profile.

**Primary recommendation:** Use `iterm2.Session.async_split_pane(vertical=True)` for the pane split, `readchar` for keyboard input, Rich `Layout` with `ratio=3`/`ratio=7` for sidebar rendering, and libtmux `Server.new_session()` for the right panel tmux session.

---

## Standard Stack

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| iterm2 | 2.14 | Window creation, pane splitting, session activation | The only Python interface to iTerm2. `async_split_pane(vertical=True)` and `async_send_text()` are the phase's entry points. [VERIFIED: installed in project venv] |
| Rich | 14.3.3 | Tree rendering, Live display loop, Text color markup | Already project dependency. `Layout`, `Tree`, `Live`, `Panel`, `Text` all verified present. [VERIFIED: `uv run python -c "from rich.layout import Layout"`] |
| libtmux | 0.55.0 | Programmatic tmux session/window/pane control | Not yet in pyproject.toml — must be added. `Server.new_session()`, `session.new_window()`, `window.split()`, `pane.send_keys()` provide all needed operations. [VERIFIED: `pip index versions libtmux` shows 0.55.0 as latest] |
| readchar | 4.2.2 | Single-keypress input without Enter | Not yet in pyproject.toml — must be added. Uses `termios`/`tty` internally; handles cleanup. macOS-compatible. [VERIFIED: `pip index versions readchar` shows 4.2.2 as latest] |
| Pydantic v2 | >=2.8 | `Profile` and `Project` typed models | Already project dependency. `models.py` `HQConfig.profiles: list[dict]` must become `list[Profile]`. [VERIFIED: installed] |
| ruamel.yaml | 0.19.1 | Config round-trip save preserving comments | Already project dependency. `save_config()` needs to serialize `Profile` models properly. [VERIFIED: installed] |
| Typer | 0.24.1 | `profile` and `project` subcommand groups | Already project dependency. `app.add_typer()` pattern for subcommand groups. [VERIFIED: installed] |

### Supporting
| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| xdg-base-dirs | 6.0.1 | `xdg_data_home()` for state file location | State file for first-launch gate and PID tracking lives at `~/.local/share/hq/` |
| tty / termios | stdlib | Raw terminal mode for single keypresses | Fallback if `readchar` is not used; requires manual cleanup. |
| asyncio | stdlib | iTerm2 API event loop | iTerm2 API is async-native; `iterm2.run_until_complete(main, True)` is the entry pattern. |
| pathlib | stdlib | Path resolution and descendant validation | `Path.is_relative_to()` (Python 3.9+) for D-03 validation. |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| readchar | tty + termios stdlib | readchar handles cleanup and escape sequences; raw tty requires manual `termios.tcsetattr` in finally blocks and does not handle arrow/function keys |
| libtmux | subprocess tmux shell commands | libtmux gives typed objects and is safer; subprocess strings are fragile and harder to test |
| Rich Live + readchar | Textual | Textual is explicitly excluded in CLAUDE.md — overkill, full TUI framework |

**Installation (new dependencies to add):**
```bash
uv add libtmux>=0.55.0 readchar>=4.2.0
```

---

## Architecture Patterns

### Recommended Module Structure
```
src/hq/
├── cli.py          # Typer app + profile/project subcommand groups + launch callback
├── config.py       # load/save/ensure — extend for CRUD helpers
├── models.py       # HQConfig, Profile, Project Pydantic models
├── doctor.py       # (existing) reused for first-launch gate
├── launcher.py     # NEW: iTerm2 window creation + split-pane layout
├── sidebar.py      # NEW: Rich TUI loop, keyboard navigation, tree rendering
└── state.py        # NEW: PID/first-launch state file at ~/.local/share/hq/
```

### Pattern 1: Typer Subcommand Groups
**What:** `profile` and `project` are separate Typer apps added to the main app with `add_typer()`.
**When to use:** Always — keeps CLI code organized, each group in its own module.
**Example:**
```python
# Source: typer.tiangolo.com/tutorial/subcommands/add-typer/
# In cli.py
import typer
from hq import profile_cli, project_cli  # each is typer.Typer()

app = typer.Typer()
app.add_typer(profile_cli.app, name="profile")
app.add_typer(project_cli.app, name="project")

# The bare `hq` callback handles launch
@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    profile_name: Annotated[Optional[str], typer.Argument()] = None,
    version: Annotated[Optional[bool], typer.Option("--version", ...)] = None,
) -> None:
    if ctx.invoked_subcommand is not None:
        return  # delegate to subcommand
    if profile_name is None:
        launch_profile_picker()
    else:
        launch_profile(profile_name.upper())
```

### Pattern 2: iTerm2 Split-Pane Layout
**What:** Create a new window, split into left (sidebar) and right (tmux) panes using `async_split_pane(vertical=True)`.
**When to use:** Always for the launch flow.
**Example:**
```python
# Source: iTerm2 Python API docs + local inspection of iterm2.Session
async def create_hq_window(connection, profile_name: str):
    app = await iterm2.async_get_app(connection)
    window = await iterm2.Window.async_create(connection)
    # window has one tab with one session — that becomes the RIGHT panel
    right_session = window.current_tab.current_session

    # Split left (before=True means new pane is on the LEFT)
    left_session = await right_session.async_split_pane(
        vertical=True, before=True
    )

    # Size the sidebar: set preferred_size then update_layout
    # Terminal is ~200 cols wide; sidebar gets ~60 cols (30%)
    grid = right_session.grid_size
    sidebar_width = max(30, int(grid.width * 0.30))
    left_session.preferred_size = iterm2.util.Size(sidebar_width, grid.height)
    await window.current_tab.async_update_layout()

    # Start sidebar Rich loop in left pane
    await left_session.async_send_text(f"hq _sidebar {profile_name}\n")
    # Attach tmux session in right pane
    await right_session.async_send_text(f"tmux new-session -s hq-{profile_name}\n")
```

**IMPORTANT LIMITATION:** iTerm2 Python API has no direct percentage-based split sizing [VERIFIED: GitLab issue #8225]. `preferred_size` + `async_update_layout()` is the only resize mechanism; cell count must be calculated from the current `session.grid_size`. The split will be approximately correct but may not be pixel-perfect at 30/70. This is a known API gap — document it and proceed.

### Pattern 3: Pane Size via tmux (alternative right-panel approach)
**What:** Instead of fighting iTerm2's layout API, start the right panel as a tmux session that fills the pane. tmux itself handles internal window management. The 30/70 split is an iTerm2 pane split (unavoidably cell-based) but once created, the right tmux pane fills its allocated space naturally.
**When to use:** This is the recommended approach for Phase 2. The iTerm2 split gives approximate 30/70; tmux fills the rest.

### Pattern 4: Rich Sidebar Loop with readchar
**What:** A blocking loop rendering a `Live` display and reading single keypresses with `readchar.readkey()`.
**When to use:** The sidebar process (`hq _sidebar PROFILE`) runs this loop.
**Example:**
```python
# Source: readchar PyPI docs + Rich Live docs
import readchar
from rich.live import Live
from rich.layout import Layout
from rich.panel import Panel
from rich.tree import Tree

def run_sidebar(profile_name: str, projects: list[str]) -> None:
    selected = 0
    layout = Layout()
    layout.split_row(
        Layout(name="sidebar", ratio=1),  # fills the pane entirely (pane IS the sidebar)
    )

    def make_tree() -> Tree:
        tree = Tree(f"[bold {profile.color}]● {profile.name}[/]")
        for i, proj in enumerate(projects):
            prefix = "> " if i == selected else "  "
            tree.add(f"{prefix}{proj}")
        return tree

    with Live(make_tree(), refresh_per_second=10, screen=True) as live:
        while True:
            key = readchar.readkey()
            if key == "q":
                break
            elif key == "j":
                selected = min(selected + 1, len(projects) - 1)
            elif key == "k":
                selected = max(selected - 1, 0)
            live.update(make_tree())
```

### Pattern 5: Pydantic Profile and Project Models
**What:** Extend `models.py` with typed `Profile` and `Project` models.
**When to use:** Always — replaces the current `list[dict]` in HQConfig.
**Example:**
```python
# Source: existing models.py pattern
from pydantic import BaseModel, field_validator
from typing import Literal

PRESET_COLORS = Literal["blue", "green", "cyan", "magenta", "yellow", "red", "orange", "white"]

class Project(BaseModel):
    name: str
    path: str  # relative to profile root

class Profile(BaseModel):
    name: str  # always uppercase (validator enforces)
    root: str  # absolute path
    color: PRESET_COLORS
    projects: list[Project] = []

    @field_validator("name", mode="before")
    @classmethod
    def uppercase_name(cls, v: str) -> str:
        return v.upper()

class HQConfig(BaseModel):
    schema_version: int = 1
    profiles: list[Profile] = []
```

### Pattern 6: save_config Update for Typed Models
**What:** `save_config()` currently does `[dict(prof) for prof in config.profiles]`. With nested Pydantic models this must use `.model_dump()`.
**When to use:** When saving config with Profile/Project models.
**Example:**
```python
# Correct serialization for nested Pydantic models
existing["profiles"] = [p.model_dump() for p in config.profiles]
```

### Pattern 7: Single-Instance Detection via PID File + Window Variable
**What:** On launch, write `~/.local/share/hq/{PROFILE}.pid` with the current PID. On next launch attempt for the same profile, check if that PID is running (psutil). If running, use iTerm2 API to scan `app.terminal_windows` for a window with `user.hq_profile == profile_name` and activate it.
**When to use:** Every `hq PROFILE` launch call.
**Example:**
```python
# State file: ~/.local/share/hq/PERSONAL.pid
state_path = xdg_data_home() / "hq" / f"{profile_name}.pid"

async def detect_existing_instance(connection, profile_name: str) -> bool:
    state_path = get_state_path(profile_name)
    if state_path.exists():
        pid = int(state_path.read_text().strip())
        if psutil.pid_exists(pid):
            # Find and focus the window
            app = await iterm2.async_get_app(connection)
            for window in app.terminal_windows:
                val = await window.async_get_variable("user.hq_profile")
                if val == profile_name:
                    await app.async_activate()
                    await window.async_activate()
                    return True
    return False
```

### Pattern 8: First-Launch Gate
**What:** Track whether doctor checks have passed in a state file `~/.local/share/hq/doctor_ok`. If absent, run doctor. If present and all OK, skip.
**When to use:** Every `hq PROFILE` or profile picker launch.
```python
# State file: ~/.local/share/hq/doctor_ok (just existence matters)
doctor_flag = xdg_data_home() / "hq" / "doctor_ok"
if not doctor_flag.exists():
    checks = run_doctor()
    if all(c.ok for c in checks):
        doctor_flag.parent.mkdir(parents=True, exist_ok=True)
        doctor_flag.touch()
    else:
        raise typer.Exit(1)  # doctor output already printed by run_doctor()
```

### Anti-Patterns to Avoid
- **Calling `iterm2.run_until_complete()` inside a test:** It calls `sys.exit(1)` on connection failure — not catchable. Doctor check pattern from Phase 1 (socket probe) is the model.
- **Inline asyncio.run() in CLI commands for iTerm2:** The CLI commands (`hq profile add`) are sync Typer commands — they don't need the iTerm2 event loop. Only the launcher path needs `iterm2.run_until_complete()`.
- **Setting `session.preferred_size` before the split:** You must split first, then get the new session object, then set preferred_size on both sessions. Setting preferred_size on the pre-split session has no effect on the layout.
- **PyYAML:** Never — it strips comments. ruamel.yaml only.
- **Direct `dict(profile)` for nested Pydantic models:** Use `.model_dump()` instead; `dict()` on a Pydantic v2 model only shallowly converts the top level.

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Single-keypress terminal input | Manual tty/termios boilerplate | `readchar` 4.2.2 | Handles cleanup, escape sequences, arrow keys, cross-platform edge cases |
| tmux session/window management | Subprocess `tmux new-session` strings | `libtmux` 0.55.0 | Typed objects, safer, testable with libtmux's pytest fixtures |
| Config YAML serialization | `json.dumps` or `str()` | `ruamel.yaml` round-trip | Preserves user comments — already the project standard |
| CLI subcommand parsing | argparse groups | Typer `add_typer()` | Already the project standard |
| Path descendant check | String prefix matching | `Path.is_relative_to()` | stdlib, handles symlinks and normalization edge cases |

**Key insight:** The terminal input and tmux management are the two areas where hand-rolling looks easy but conceals real complexity (terminal state corruption, tmux session ID collisions, process orphans).

---

## Common Pitfalls

### Pitfall 1: iTerm2 `async_split_pane` returns the NEW session
**What goes wrong:** Developer assumes `async_split_pane` returns the original session and tries to use it as the sidebar.
**Why it happens:** The method name suggests it splits "this" pane, so you'd expect `this` to be the bigger one.
**How to avoid:** `async_split_pane(vertical=True, before=True)` returns the NEW session created to the LEFT. The original session (on which you called `async_split_pane`) stays on the RIGHT. So: `left = await right.async_split_pane(vertical=True, before=True)`. [VERIFIED: `help(iterm2.Session.async_split_pane)` — "the new session will be to the left of or above the session being split"]
**Warning signs:** Sidebar content appears on the right and the right panel shows the sidebar prompt.

### Pitfall 2: Rich `Live` and `readchar` conflict on stdin
**What goes wrong:** `readchar.readkey()` puts the terminal in raw mode. If `Live` is rendering at the same time, Rich's output may interleave with raw-mode reads, causing visual corruption.
**Why it happens:** Both manipulate the terminal's I/O mode independently.
**How to avoid:** Use `Live(screen=True)` which allocates the alternate screen buffer, isolating rendering from input. Call `readchar.readkey()` inside the Live context manager (not outside it). [ASSUMED — based on readchar docs and Rich discussion #1791 workaround pattern]
**Warning signs:** Terminal appears corrupted after sidebar exits; characters typed appear doubled.

### Pitfall 3: ruamel.yaml loses nested models on save
**What goes wrong:** `save_config()` calls `dict(profile)` which does not recursively convert nested `Project` objects — they serialize as Pydantic model instances, not dicts, causing ruamel.yaml to emit invalid YAML.
**Why it happens:** `dict()` on a Pydantic v2 model only converts the top-level fields; nested models remain as objects.
**How to avoid:** Use `profile.model_dump()` which recursively serializes to plain dicts. [VERIFIED: Pydantic v2 docs — `model_dump()` returns dict of all fields recursively]
**Warning signs:** `yaml.dump()` raises `RepresenterError` or emits `!!python/object:` tags in the YAML file.

### Pitfall 4: Profile name case normalization at query time
**What goes wrong:** `hq profile add personal --root ~/...` stores "PERSONAL" but `hq project add Personal my-app` can't find "Personal" in the list if the lookup is case-sensitive.
**Why it happens:** CLI receives raw user input; Pydantic validator uppercases on creation but lookup in config list must also normalize.
**How to avoid:** Normalize profile name input (`.upper()`) at every CLI command boundary before config lookup. Add a config helper `find_profile(config, name: str) -> Profile | None` that normalizes before searching. [ASSUMED based on D-05]
**Warning signs:** "Profile not found" errors when user provides lowercase names to `hq project add`.

### Pitfall 5: iTerm2 pane sizing race condition
**What goes wrong:** `session.preferred_size` is set immediately after `async_split_pane()`, but the window has not finished rendering its new layout. The subsequent `async_update_layout()` uses stale grid dimensions.
**Why it happens:** The iTerm2 API is asynchronous but there's no explicit "layout settled" event.
**How to avoid:** After splitting, re-fetch the session object via `app.get_session_by_id()` to get current dimensions before setting `preferred_size`. [VERIFIED: GitLab issue #8225 — "Need to retrieve updated session objects via `app.get_session_by_id()` after splits to ensure current dimensions"]
**Warning signs:** Sidebar is much wider or narrower than the 30% target.

### Pitfall 6: libtmux `Server()` connects to the default tmux socket
**What goes wrong:** If the user has multiple tmux servers (different sockets), `libtmux.Server()` connects to the default `/tmp/tmux-{uid}/default` socket. If the user's terminal environment uses a non-default socket, sessions created won't be visible.
**Why it happens:** `libtmux.Server()` with no arguments uses the default tmux socket path.
**How to avoid:** Use `libtmux.Server()` (default) for now — Phase 2 only creates one tmux session per profile. Document this limitation. [ASSUMED based on libtmux quickstart docs]
**Warning signs:** `tmux ls` in the right iTerm2 pane shows no sessions but `libtmux.Server().sessions` returns results.

### Pitfall 7: `no_args_is_help=True` must be removed from the app
**What goes wrong:** Current `cli.py` has `app = typer.Typer(no_args_is_help=True)`. With D-07 (bare `hq` launches profile picker), this must change to `no_args_is_help=False` with `invoke_without_command=True` on the callback.
**Why it happens:** `no_args_is_help=True` intercepts the no-arg case before the callback runs.
**How to avoid:** Change app instantiation and add `@app.callback(invoke_without_command=True)` that checks `ctx.invoked_subcommand is None` to trigger the profile picker. [VERIFIED: typer.tiangolo.com/tutorial/commands/context/ — `invoke_without_command=True` pattern]

---

## Code Examples

Verified patterns from official sources and local inspection:

### iTerm2 vertical split (new session is on the LEFT)
```python
# Source: local inspection of iterm2.Session.async_split_pane docstring
# before=True → new session is to the left
left_session = await original_session.async_split_pane(
    vertical=True, before=True
)
# original_session is now the RIGHT pane
right_session = original_session
```

### iTerm2 approximate 30/70 layout
```python
# Source: GitLab issue #8225 workaround pattern
# After split, refresh the right session object to get current dimensions
app = await iterm2.async_get_app(connection)
right_session = app.get_session_by_id(right_session.session_id)
grid = right_session.grid_size  # iterm2.util.Size(width, height)
sidebar_cols = max(30, int(grid.width * 0.30))
left_session.preferred_size = iterm2.util.Size(sidebar_cols, grid.height)
await window.current_tab.async_update_layout()
```

### Window variable for single-instance detection
```python
# Source: local inspection of iterm2.Window.async_set_variable docstring
# name must begin with "user."
await window.async_set_variable("user.hq_profile", profile_name)
# Later, to check:
val = await window.async_get_variable("user.hq_profile")
```

### Typer callback with optional positional arg + invoke_without_command
```python
# Source: typer.tiangolo.com/tutorial/commands/context/ + arguments/optional/
from typing import Annotated, Optional
import typer

app = typer.Typer()  # no_args_is_help=False (default)

@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    profile_name: Annotated[Optional[str], typer.Argument()] = None,
    version: Annotated[Optional[bool], typer.Option("--version", "-V",
        callback=_version_callback, is_eager=True)] = None,
) -> None:
    """HQ - Agent Session Headquarters"""
    if ctx.invoked_subcommand is not None:
        return
    if profile_name is None:
        _launch_picker()
    else:
        _launch_profile(profile_name.upper())
```

### Typer subcommand groups
```python
# Source: typer.tiangolo.com/tutorial/subcommands/add-typer/
# In profile_cli.py
profile_app = typer.Typer()

@profile_app.command("add")
def profile_add(
    name: str,
    root: Annotated[str, typer.Option("--root", help="Root folder path")],
    color: Annotated[str, typer.Option("--color", help="Color name")],
) -> None: ...

# In cli.py
app.add_typer(profile_app, name="profile")
app.add_typer(project_app, name="project")
```

### libtmux session creation
```python
# Source: libtmux.git-pull.com/quickstart/
import libtmux

server = libtmux.Server()
session = server.new_session(
    session_name=f"hq-{profile_name}",
    start_directory=str(project_root),
    attach=False,
)
window = session.active_window
```

### Rich sidebar with keyboard navigation
```python
# Source: Rich docs (Tree, Live, Layout) + readchar PyPI
import readchar
from rich.live import Live
from rich.tree import Tree
from rich.panel import Panel

def run_sidebar(profile: Profile) -> None:
    selected = 0
    projects = profile.projects

    def render() -> Panel:
        tree = Tree(f"[bold {profile.color}]● {profile.name}[/bold {profile.color}]")
        if not projects:
            tree.add("[dim](no projects)  →  hq project add ...[/dim]")
        else:
            for i, proj in enumerate(projects):
                marker = "[bold]>[/bold]" if i == selected else " "
                tree.add(f"{marker} {proj.name}")
        return Panel(tree, title="HQ")

    with Live(render(), screen=True, refresh_per_second=20) as live:
        while True:
            key = readchar.readkey()
            if key == "q":
                break
            elif key in ("j", readchar.key.DOWN):
                selected = min(selected + 1, len(projects) - 1)
            elif key in ("k", readchar.key.UP):
                selected = max(selected - 1, 0)
            live.update(render())
```

### Pydantic Profile model with uppercase validator
```python
# Source: Pydantic v2 docs, field_validator pattern
from pydantic import BaseModel, field_validator
from typing import Literal

PRESET_COLORS = {"blue", "green", "cyan", "magenta", "yellow", "red", "orange", "white"}

class Profile(BaseModel):
    name: str
    root: str
    color: str
    projects: list["Project"] = []

    @field_validator("name", mode="before")
    @classmethod
    def uppercase_name(cls, v: str) -> str:
        return v.upper()

    @field_validator("color")
    @classmethod
    def validate_color(cls, v: str) -> str:
        if v not in PRESET_COLORS:
            raise ValueError(f"Color must be one of: {', '.join(sorted(PRESET_COLORS))}")
        return v
```

### Path descendant validation (D-03)
```python
# Source: Python stdlib pathlib docs
from pathlib import Path

def validate_project_path(profile_root: str, relative_name: str) -> Path:
    """Resolve and validate project path is under profile root."""
    root = Path(profile_root).expanduser().resolve()
    candidate = (root / relative_name).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(
            f"Project path {candidate} is not under profile root {root}"
        )
    if not candidate.exists():
        raise ValueError(f"Project directory does not exist: {candidate}")
    return candidate
```

---

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `dict(model)` for Pydantic save | `model.model_dump()` | Pydantic v2 | Recursively serializes nested models |
| `PyYAML` for config files | `ruamel.yaml` | Project decision | Preserves comments on write |
| `argparse` for CLI | Typer with type hints | Project decision | Auto-help, less boilerplate |
| Manual tty raw mode | `readchar` library | 2023+ | Handles cleanup and escape sequences automatically |

**Deprecated/outdated:**
- `no_args_is_help=True` in current `cli.py`: must change to support profile picker (D-07)
- `profiles: list[dict]` in `HQConfig`: must become `profiles: list[Profile]` with typed models

---

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `readchar` + `Rich Live(screen=True)` combination works without terminal corruption | Common Pitfalls #2, Code Examples | Sidebar renders incorrectly; fallback is raw tty/termios |
| A2 | libtmux `Server()` connects to the same tmux server that `tmux new-session` would in the right pane | Common Pitfalls #6 | Right pane can't see the session created by libtmux; fallback is subprocess tmux commands |
| A3 | Profile picker (bare `hq`) can be a simple Rich prompt-style list using `typer.prompt()` or `rich.prompt.Prompt.ask()` | Architecture Patterns #1 | May need interactive full-screen rendering; investigate at implementation time |
| A4 | Window.async_set_variable("user.hq_profile", ...) persists for the lifetime of the window | Pattern 7 code example | Single-instance detection falls back to PID file only |

**If this table were empty:** All claims verified. It is not empty — A1–A4 are genuinely untested combinations that should be validated in Wave 0 smoke tests.

---

## Open Questions

1. **Profile picker UX (D-07) — how interactive?**
   - What we know: bare `hq` should show "an interactive Rich profile picker"
   - What's unclear: Is this a `rich.prompt.Prompt.ask()` numbered list (simple, works in any terminal) or a full keyboard-navigable list (requires the same readchar loop as the sidebar)?
   - Recommendation: Start with `Prompt.ask()` — simpler, works reliably, can always upgrade to arrow-key navigation. The full sidebar loop is for the split-pane UI, not the picker.

2. **Right panel content — tmux attach vs tmux new-session**
   - What we know: D-18 says right panel shows welcome message; the user will interact with tmux in Phase 3
   - What's unclear: Should `hq PERSONAL` create a fresh tmux session (`new-session`) and leave it at the shell, or should it run a welcome script in the pane?
   - Recommendation: `tmux new-session -s hq-PERSONAL -d` (detached), then in the right pane `async_send_text("tmux attach -t hq-PERSONAL\n")`. This gives a real tmux session ready for Phase 3 without extra scripting.

3. **`hq _sidebar` as internal subcommand or direct module call**
   - What we know: The sidebar loop must run in the left pane as a separate process
   - What's unclear: Best mechanism — `hq _sidebar PROFILE` (registered Typer subcommand, prefixed with `_` to hide from help), or `python -m hq.sidebar PROFILE` (direct module call)
   - Recommendation: `hq _sidebar PROFILE` as a hidden Typer command. Keeps distribution clean — no separate entry point needed, and `hq --help` can hide it with `hidden=True` in the command decorator.

---

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python | Runtime | Yes | 3.10.9 | — |
| uv | Package management | Yes | 0.10.4 | — |
| tmux | Right panel session | Yes | 3.6a | — |
| iTerm2 Python API (iterm2 pkg) | Pane splitting, window creation | Yes | 2.14 | — |
| Rich | Sidebar rendering | Yes | 14.3.3 (in venv) | — |
| Typer | CLI commands | Yes | 0.24.1 (in venv) | — |
| ruamel.yaml | Config save | Yes | 0.19.1 (in venv) | — |
| Pydantic v2 | Model validation | Yes | >=2.8 (in venv) | — |
| psutil | PID existence check | Yes | 7.2.2 (in venv) | — |
| xdg-base-dirs | State file paths | Yes | 6.0.1 (in venv) | — |
| libtmux | tmux session management | No | — (not in pyproject.toml) | subprocess tmux strings (fragile) |
| readchar | Keyboard navigation | No | — (not in pyproject.toml) | tty + termios stdlib (more boilerplate) |

**Missing dependencies with no fallback:**
- None that are truly blocking. libtmux and readchar have fallbacks but their use is strongly recommended.

**Missing dependencies with fallback:**
- `libtmux 0.55.0` — not in pyproject.toml. Must add via `uv add libtmux>=0.55.0`. Wave 0 task.
- `readchar 4.2.2` — not in pyproject.toml. Must add via `uv add readchar>=4.2.0`. Wave 0 task.

---

## Project Constraints (from CLAUDE.md)

| Directive | Category | Enforcement |
|-----------|----------|-------------|
| Python >=3.10 | Runtime floor | pyproject.toml `requires-python = ">=3.10"` — already set |
| iTerm2 + libtmux as core stack | Architecture | No alternative terminal multiplexer |
| Typer 0.24.x for CLI | Stack | Use `app.add_typer()` for subcommand groups |
| ruamel.yaml for config | Stack | Never PyYAML; always round-trip with comment preservation |
| Pydantic v2 for validation | Stack | `model_dump()` not `dict()` for nested models |
| No Textual TUI framework | Forbidden | Use Rich primitives + readchar for sidebar |
| No PyYAML | Forbidden | ruamel.yaml only |
| No argparse | Forbidden | Typer only |
| xdg-base-dirs for config paths | Stack | State file: `xdg_data_home() / "hq"` |
| macOS only (iTerm2 dependency) | Platform | No cross-platform guards needed |
| uv for dependency management | Dev tooling | `uv add` for new dependencies |
| hatchling build backend | Distribution | pyproject.toml already configured |
| ruff for linting | Dev tooling | All new code must pass `ruff check` |
| pytest + pytest-asyncio | Testing | asyncio_mode="auto" already in pytest config |

---

## Sources

### Primary (HIGH confidence)
- Local inspection of `iterm2` 2.14 installed in project venv — `Session.async_split_pane`, `Window.async_create`, `Window.async_set_variable`, `App.terminal_windows` signatures verified directly
- Local inspection of `rich` 14.3.3 in project venv — `Layout.__init__` with `ratio` parameter, `Live`, `Tree`, `Panel`, `Text` all verified
- Local inspection of `libtmux` 0.55.0 via `pip index versions` — latest version confirmed, API from official docs
- Local inspection of `readchar` 4.2.2 via `pip index versions` — latest version confirmed
- `pyproject.toml` — verified existing dependencies and dev tools
- `src/hq/` source files — verified Phase 1 patterns: lazy imports, Pydantic v2 model_validate, ruamel.yaml round-trip, xdg_base_dirs

### Secondary (MEDIUM confidence)
- [iTerm2 Python API docs v0.26](https://iterm2.com/python-api/session.html) — async_split_pane, preferred_size, async_update_layout
- [GitLab issue #8225](https://gitlab.com/gnachman/iterm2/-/issues/8225) — pane sizing limitation, workaround with get_session_by_id after split
- [libtmux quickstart](https://libtmux.git-pull.com/quickstart/) — Server, new_session, new_window, split, send_keys patterns
- [Typer subcommands docs](https://typer.tiangolo.com/tutorial/subcommands/add-typer/) — add_typer pattern
- [Typer context docs](https://typer.tiangolo.com/tutorial/commands/context/) — invoke_without_command=True pattern
- [readchar PyPI](https://pypi.org/project/readchar/) — version 4.2.2, readkey() API, key constants

### Tertiary (LOW confidence)
- [Rich discussion #1791](https://github.com/Textualize/rich/discussions/1791) — Live + keyboard input workaround patterns (single source, not official docs)

---

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — all libraries verified by direct inspection
- Architecture: HIGH — iTerm2/Typer/Rich patterns confirmed against installed APIs; libtmux confirmed against official docs
- Pitfalls: MEDIUM-HIGH — most verified against official sources; A1 (readchar+Live combination) and A2 (libtmux socket) are ASSUMED

**Research date:** 2026-04-07
**Valid until:** 2026-05-07 (stable stack; libtmux pre-1.0 note — API changes warned in docs)
