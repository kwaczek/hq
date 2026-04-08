---
phase: quick-260408-erx
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - src/hq/sidebar.py
  - src/hq/cli.py
  - src/hq/launcher.py
  - tests/test_sidebar.py
autonomous: true

must_haves:
  truths:
    - "Running `hq` bare shows a picker with an 'all profiles' option when 2+ profiles exist"
    - "Selecting 'all profiles' opens one iTerm2 window with a sidebar showing ALL profiles in a tree"
    - "Each profile appears as a separate header node with its color dot and projects nested underneath"
    - "Selecting a project from profile X switches the right pane to that profile's tmux session"
    - "Running `hq PROFILE` still works exactly as before (single-profile mode)"
    - "Status polling works across all tmux sessions in multi-profile mode"
  artifacts:
    - path: "src/hq/sidebar.py"
      provides: "Multi-profile sidebar rendering and navigation"
      contains: "_build_flat_items_multi"
    - path: "src/hq/cli.py"
      provides: "_sidebar_cmd with --all flag"
      contains: "all_profiles"
    - path: "src/hq/launcher.py"
      provides: "launch_all_profiles function"
      contains: "launch_all_profiles"
  key_links:
    - from: "src/hq/launcher.py"
      to: "src/hq/cli.py"
      via: "launch_all_profiles sends 'hq _sidebar --all' to left pane"
      pattern: "_sidebar --all"
    - from: "src/hq/sidebar.py"
      to: "tmux sessions"
      via: "handle_key switches tmux client on cross-profile selection"
      pattern: "switch-client"
---

<objective>
Multi-profile sidebar: show all profiles in one sidebar tree.

Purpose: Currently each profile launches its own window with its own sidebar. Users want a single window where the sidebar shows ALL profiles in one tree, with the right panel switching between profile tmux sessions as they navigate.

Output: Modified sidebar.py (multi-profile rendering + navigation), cli.py (--all flag), launcher.py (launch_all_profiles + picker update), and tests.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@src/hq/sidebar.py
@src/hq/cli.py
@src/hq/launcher.py
@src/hq/models.py
@src/hq/status.py
@tests/test_sidebar.py

<interfaces>
<!-- Key types and contracts the executor needs -->

From src/hq/models.py:
```python
class Project(BaseModel):
    name: str
    path: str  # relative to profile root

class Profile(BaseModel):
    name: str
    root: str
    color: str
    projects: list[Project] = []

class HQConfig(BaseModel):
    schema_version: int = 1
    profiles: list[Profile] = []
    agents: list[Agent] = [Agent(name="claude", command="claude")]
```

From src/hq/sidebar.py:
```python
class SidebarMode(Enum):
    PROJECT_LIST = auto()
    PROJECT_MENU = auto()
    RESUME_LIST = auto()
    ADD_PROJECT = auto()
    RENAME_INPUT = auto()

@dataclass
class SidebarState:
    mode: SidebarMode = SidebarMode.PROJECT_LIST
    project_index: int = 0
    menu_index: int = 0
    resume_index: int = 0
    sessions: dict[str, list] = field(default_factory=dict)
    active_windows: dict[str, str] = field(default_factory=dict)
    agent_statuses: dict[str, AgentStatus] = field(default_factory=dict)
    session_labels: dict[str, str] = field(default_factory=dict)
    browser_path: Path | None = None
    browser_index: int = 0
    browser_entries: list[str] = field(default_factory=list)
    rename_buffer: str = ""
    rename_target: str | None = None
    manual_labels: set[str] = field(default_factory=set)

def _build_flat_items(profile, active_windows) -> list[tuple[str, int | str]]:
    # Returns: ("project", idx), ("session", wname), ("add_project", -1)

def render_sidebar(profile: Profile, state: SidebarState | int) -> RenderableType:
def handle_key(key, state, profile, tmux_session=None) -> SidebarState:
def run_sidebar(profile: Profile) -> None:
```

From src/hq/status.py:
```python
class StatusPoller:
    def poll(self, active_windows: dict[str, str], tmux_session: object | None) -> dict[str, AgentStatus]:
    def _resolve_claude_pid(self, window_name: str, tmux_session: object | None) -> int | None:

def get_other_profile_summaries(own_profile_name: str) -> list[dict]:
```

From src/hq/launcher.py:
```python
def launch_profile(profile_name: str) -> None:
def launch_picker() -> None:
async def _create_hq_window(connection, profile) -> None:
```
</interfaces>
</context>

<tasks>

<task type="auto">
  <name>Task 1: Multi-profile sidebar data model, rendering, and key handling</name>
  <files>src/hq/sidebar.py</files>
  <action>
Modify sidebar.py to support multi-profile mode while preserving backward compat for single-profile mode.

**SidebarState changes:**
- Add field `profiles: list[Profile] = field(default_factory=list)` — all profiles in multi mode, empty list in single mode.
- Add field `active_profile_index: int = 0` — tracks which profile the current selection belongs to.
- Add field `multi_mode: bool = False` — flag to distinguish single vs multi-profile rendering.
- Add field `tmux_sessions: dict[str, object] = field(default_factory=dict)` — maps profile name to its libtmux Session object (only used in multi-mode).

**`_build_flat_items` changes:**
Create a new function `_build_flat_items_multi(profiles: list[Profile], active_windows: dict[str, str]) -> list[tuple[str, int | str | tuple]]`:
- Build items across ALL profiles in order:
  ```
  ("profile_header", 0)       # PERSONAL header — profile index
  ("project", (0, 0))         # profile 0, project 0
  ("session", (0, "wname"))   # profile 0, session wname
  ("project", (0, 1))         # profile 0, project 1
  ("add_project", 0)          # add project to profile 0
  ("profile_header", 1)       # WORK header — profile index
  ("project", (1, 0))         # profile 1, project 0
  ("add_project", 1)          # add project to profile 1
  ```
- Session matching: In multi-mode, `active_windows` keys are prefixed with `{profile_name}/` to prevent collision (e.g., `"PERSONAL/myproj:abc123"`). When matching windows to projects, strip the profile prefix first.
- Leave the existing `_build_flat_items(profile, active_windows)` untouched for single-profile backward compat.

**`render_sidebar` changes:**
- Add an optional `profiles: list[Profile] | None = None` parameter. When provided (multi-mode), ignore the first `profile` arg and render ALL profiles.
- Create a new internal `_render_multi_profile_list(root_tree, profiles, state)` function:
  - For each profile in `state.profiles`, create a colored header node: `[bold {rc}]● {profile.name}[/bold {rc}]{status_summary_for_profile}`
  - Under each profile header, render that profile's projects and sessions (same visual as single-mode but nested under profile header).
  - Render `[+] Add project` under each profile.
  - Use `_build_flat_items_multi` for cursor positioning — the `state.project_index` is now a flat index into the multi-profile list.
- When `state.multi_mode is True`, call `_render_multi_profile_list` instead of `_render_project_list`.
- When `state.multi_mode is False`, existing single-profile rendering is unchanged.
- In multi-mode, the cross-profile footer (`get_other_profile_summaries`) is SKIPPED since all profiles are visible in the main tree.
- The root Tree label in multi-mode should be `"[bold]HQ[/bold]"` (neutral, not a specific profile).

**`handle_key` changes:**
- Accept new optional param `tmux_sessions: dict[str, object] | None = None` (in addition to existing `tmux_session`).
- When `state.multi_mode is True`:
  - Use `_build_flat_items_multi` instead of `_build_flat_items`.
  - On Enter for a `("project", (pi, proj_idx))`: Resolve the profile at index `pi` from `state.profiles`. Switch the right pane to that profile's tmux session via `subprocess.run(["tmux", "switch-client", "-t", f"hq-{profile_name}"], check=False)`. Then transition to PROJECT_MENU as before, but track `state.active_profile_index = pi` so menu/resume modes know which profile is active.
  - On Enter for a `("session", (pi, wname))`: Same tmux switch to profile's session, then select the window. The actual window name in tmux is the part after the `{profile_name}/` prefix in `active_windows`.
  - On Enter for `("add_project", pi)`: Set up folder browser with `state.profiles[pi]` root.
  - On Enter for `("profile_header", pi)`: No action (profile headers are not actionable, they just provide structure). Cursor passes through them during j/k navigation.
  - PROJECT_MENU, RESUME_LIST, ADD_PROJECT, RENAME_INPUT modes: Use `state.profiles[state.active_profile_index]` instead of `profile` parameter to get the active profile. Resolve tmux session from `tmux_sessions[profile_name]`.
  - `_launch_new_session` and `_launch_resume_session` calls: pass the profile-specific tmux session from `state.tmux_sessions.get(profile_name)`.
  - After launching a new session, the window key in `active_windows` must be prefixed: `f"{profile_name}/{window_name}"`.
- When `state.multi_mode is False`: existing behavior unchanged (uses `tmux_session` param and `_build_flat_items`).

**`run_sidebar` changes:**
- Change signature to `run_sidebar(profile: Profile, *, all_profiles: list[Profile] | None = None) -> None`.
- When `all_profiles` is provided (multi-mode):
  - Set `state.multi_mode = True`, `state.profiles = all_profiles`.
  - Connect to ALL tmux sessions: for each profile in `all_profiles`, connect to `hq-{profile.name}` and store in `state.tmux_sessions[profile.name]`. Use same retry logic as current single-session connect.
  - `_rebuild_active_windows` for each profile — but prefix window keys with `{profile_name}/`.
  - During poll loop: iterate all tmux sessions. For each, call `_prune_dead_windows` and status polling. Merge results.
  - For `_resolve_session_labels`: iterate per-profile, using the correct tmux session for PID resolution.
  - Pass `tmux_sessions=state.tmux_sessions` to `handle_key` in addition to `tmux_session=None`.
  - For `StatusPoller.poll()`: call once per tmux session with the subset of `active_windows` for that profile (strip prefix), then re-prefix the results. OR simpler: modify the poll call to accept multiple sessions. Prefer the simpler approach: iterate profiles, call `poller.poll(profile_windows, profile_tmux_session)` for each, merge into `state.agent_statuses` with prefixed keys.
- When `all_profiles` is None: existing single-profile behavior unchanged.

**`active_windows` key convention in multi-mode:**
- Key format: `"{PROFILE_NAME}/{window_name}"` (e.g., `"PERSONAL/myproj:abc123"`)
- This prevents collision when two profiles have identically-named projects.
- All code paths that read/write `active_windows` in multi-mode must use this prefix.
- `_build_flat_items_multi` parses the prefix to group windows under their profile.
- Rendering strips the prefix for display (user sees `myproj: abc123`, not `PERSONAL/myproj:abc123`).

**Status summary per profile header in multi-mode:**
- Compute `_build_status_summary` per-profile by filtering `state.agent_statuses` to keys starting with `{profile_name}/`.
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sidebar.py -x -q 2>&1 | tail -20</automated>
  </verify>
  <done>
- Multi-profile rendering shows all profiles as colored header nodes with projects nested underneath
- Single-profile mode (no `all_profiles`) works identically to before — no regression
- `handle_key` in multi-mode switches tmux sessions on cross-profile navigation
- `_build_flat_items_multi` produces correct flat list with profile-indexed tuples
- `active_windows` keys in multi-mode use `{PROFILE}/{window_name}` format to prevent collision
  </done>
</task>

<task type="auto">
  <name>Task 2: CLI --all flag and launcher launch_all_profiles()</name>
  <files>src/hq/cli.py, src/hq/launcher.py</files>
  <action>
**cli.py — `_sidebar_cmd` changes:**
- Add `--all` / `--all-profiles` boolean flag (default False).
- When `--all` is True: load ALL profiles from config via `load_config().profiles`, then call `run_sidebar(profiles[0], all_profiles=profiles)`. The first positional `profile_name` arg should become optional when `--all` is set. Implementation: make `profile_name` optional (default None). If `--all` is True and `profile_name` is None, load all profiles. If `--all` is False and `profile_name` is None, error.
- When `--all` is False: existing single-profile behavior unchanged.

Revised `_sidebar_cmd` signature:
```python
@app.command("_sidebar", hidden=True)
def _sidebar_cmd(
    profile_name: Annotated[Optional[str], typer.Argument(help="Profile to display")] = None,
    all_profiles: Annotated[bool, typer.Option("--all", help="Show all profiles")] = False,
) -> None:
```

When `all_profiles=True`:
```python
config = load_config()
if not config.profiles:
    console.print("[red]Error:[/] No profiles configured.")
    raise typer.Exit(1)
run_sidebar(config.profiles[0], all_profiles=config.profiles)
```

When `all_profiles=False`:
```python
if profile_name is None:
    console.print("[red]Error:[/] Profile name required (or use --all).")
    raise typer.Exit(1)
config = load_config()
profile = find_profile(config, profile_name)
if profile is None:
    console.print(f"[red]Error:[/] Profile {profile_name.upper()} not found.")
    raise typer.Exit(1)
run_sidebar(profile)
```

**launcher.py — Add `launch_all_profiles()` function:**

```python
def launch_all_profiles() -> None:
    """Launch a single HQ window showing all profiles in one sidebar."""
    import iterm2

    if not run_doctor_gate():
        Console().print(
            "[bold red]hq doctor[/bold red] checks failed..."
        )
        raise SystemExit(1)

    config = load_config()
    if not config.profiles:
        Console().print("No profiles configured.")
        raise SystemExit(0)

    async def _launch(connection: iterm2.Connection) -> None:
        await _create_all_profiles_window(connection, config.profiles)

    iterm2.run_until_complete(_launch, True)
```

**launcher.py — Add `_create_all_profiles_window()` async function:**

Similar to `_create_hq_window` but:
1. Creates ONE iTerm2 window.
2. Sets window variable `user.hq_profile` to `"__ALL__"` for single-instance detection.
3. Splits: left pane runs `hq _sidebar --all`, right pane creates ALL tmux sessions.
4. For each profile: create tmux session `hq-{profile.name}` (if not already existing — skip existing ones to support reattach).
5. Right pane attaches to FIRST profile's tmux session initially: `tmux attach -t hq-{profiles[0].name}`.
6. The sidebar handles switching between sessions via `tmux switch-client`.

```python
async def _create_all_profiles_window(
    connection: "iterm2.Connection", profiles: list["Profile"]
) -> None:
    import iterm2
    import libtmux
    import sys
    import time

    app = await iterm2.async_get_app(connection)
    window = await iterm2.Window.async_create(connection)
    tab = window.current_tab
    right_session = tab.current_session

    await window.async_set_variable("user.hq_profile", "__ALL__")

    left_session = await right_session.async_split_pane(vertical=True, before=True)

    # 30/70 split
    right_session_refreshed = app.get_session_by_id(right_session.session_id)
    if right_session_refreshed is not None:
        grid = right_session_refreshed.grid_size
        sidebar_cols = max(30, int(grid.width * 0.30))
        left_session.preferred_size = iterm2.util.Size(sidebar_cols, grid.height)
        await tab.async_update_layout()

    # Start sidebar with --all flag
    hq_bin = Path(sys.executable).parent / "hq"
    await left_session.async_send_text(f"{hq_bin} _sidebar --all\n")

    # Create tmux sessions for ALL profiles
    try:
        server = libtmux.Server()
        for prof in profiles:
            tmux_name = f"hq-{prof.name}"
            existing = list(server.sessions.filter(session_name=tmux_name))
            if not existing:
                # Create new session detached
                server.new_session(
                    session_name=tmux_name,
                    window_name="__hq_welcome__",
                    detach=True,
                )
    except Exception:
        pass

    # Attach right pane to first profile's tmux session
    first_tmux = f"hq-{profiles[0].name}"
    await right_session.async_send_text(f"tmux attach -t {first_tmux}\n")

    time.sleep(0.5)
```

**launcher.py — Modify `launch_picker()`:**
- After displaying the numbered profile list, add option "0" when 2+ profiles: `console.print("  0. Launch all profiles")`.
- Handle choice "0" or "all" (case-insensitive): call `launch_all_profiles()` instead of `launch_profile()`.
- Move the "0. Launch all profiles" line BEFORE the numbered profiles so it appears first.
- Modified picker display:
  ```
  Available profiles:

    0. Launch all profiles

    1. ● PERSONAL   /Users/miro/...   3 projects
    2. ● WORK       /Users/miro/...   2 projects

  Select profile (number, name, or 0 for all):
  ```
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -c "from hq.launcher import launch_all_profiles; print('import ok')" && python -c "from hq.cli import _sidebar_cmd; print('import ok')"</automated>
  </verify>
  <done>
- `hq _sidebar --all` loads all profiles and passes them to `run_sidebar` in multi-mode
- `hq _sidebar PERSONAL` still works as before (single-profile)
- `launch_all_profiles()` creates one iTerm2 window, multiple tmux sessions, sidebar with --all
- `launch_picker()` shows "0. Launch all profiles" option when 2+ profiles exist
- Single-profile `hq PERSONAL` path is unchanged
  </done>
</task>

<task type="auto">
  <name>Task 3: Tests for multi-profile sidebar rendering, navigation, and flat items</name>
  <files>tests/test_sidebar.py</files>
  <action>
Add tests to `tests/test_sidebar.py` covering the new multi-profile behavior. Follow the existing test patterns (using `_make_profile`, `_render_to_str`, `SidebarState`, `handle_key`).

**Import the new function:**
Add `_build_flat_items_multi` to the import from `hq.sidebar`.

**Tests to add (after existing tests, in a new section `# Multi-profile sidebar`):**

1. `test_build_flat_items_multi_two_profiles`:
   - Create two profiles with 2 projects each.
   - Call `_build_flat_items_multi([prof_a, prof_b], {})`.
   - Assert result contains: `("profile_header", 0)`, `("project", (0, 0))`, `("project", (0, 1))`, `("add_project", 0)`, `("profile_header", 1)`, `("project", (1, 0))`, `("project", (1, 1))`, `("add_project", 1)`.

2. `test_build_flat_items_multi_with_sessions`:
   - Two profiles, profile 0 has a session.
   - `active_windows = {"PROF_A/myproj:abc": "myproj"}`
   - Assert the session item appears after the project: `("session", (0, "PROF_A/myproj:abc"))`.

3. `test_build_flat_items_multi_empty_profile`:
   - One profile with projects, one profile with no projects.
   - Assert the empty profile still gets header + add_project rows.

4. `test_render_multi_profile_shows_both_headers`:
   - Create two profiles with different colors.
   - Create `SidebarState(multi_mode=True, profiles=[prof_a, prof_b])`.
   - Render via `render_sidebar(prof_a, state)` (or update `_render_to_str` if needed to accept multi-mode state).
   - Assert both profile names appear in output.

5. `test_render_multi_profile_cursor_on_second_profile_project`:
   - Two profiles, navigate cursor to a project in the second profile.
   - Assert `>` cursor marker appears next to the correct project.

6. `test_handle_key_multi_navigate_across_profiles`:
   - Two profiles (2 projects each). `state.multi_mode = True`.
   - Press `j` enough times to move from profile 0 projects into profile 1 header and projects.
   - Assert `state.project_index` advances through profile headers, projects, and add_project rows correctly.

7. `test_handle_key_multi_enter_on_project_sets_active_profile`:
   - Two profiles. Cursor on profile 1's first project.
   - Press Enter.
   - Assert `state.active_profile_index == 1` and `state.mode == SidebarMode.PROJECT_MENU`.

8. `test_handle_key_multi_profile_header_skips_on_enter`:
   - Cursor on a `profile_header` item.
   - Press Enter.
   - Assert no mode change (profile headers are not actionable).

9. `test_multi_mode_no_cross_profile_footer`:
   - In multi-mode, the cross-profile footer section should NOT be rendered since all profiles are visible in the tree.
   - Render in multi-mode, assert the "─" separator line from `get_other_profile_summaries` does NOT appear (or mock it to return data and confirm it's still not rendered).

10. `test_active_windows_prefix_no_collision`:
    - Two profiles, each has a project named "shared-name".
    - Create windows: `{"PROF_A/shared-name:abc": "shared-name", "PROF_B/shared-name:def": "shared-name"}`.
    - Call `_build_flat_items_multi` and assert each window is grouped under its correct profile.

For the `_render_to_str` helper: if needed, update it to handle multi-mode by checking `state.multi_mode` and passing the state's profiles. Alternatively, add a new helper `_render_multi_to_str(profiles, state)`.

All tests should be pure unit tests (no tmux, no iTerm2, no file I/O). Mock any external calls if needed.
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sidebar.py -x -q 2>&1 | tail -20</automated>
  </verify>
  <done>
- At least 10 new tests covering multi-profile flat items, rendering, navigation, and key handling
- All existing tests still pass (no regressions)
- Tests cover edge cases: empty profiles, session collision prevention, profile header non-actionable
- No external dependencies needed (pure unit tests)
  </done>
</task>

</tasks>

<threat_model>
## Trust Boundaries

| Boundary | Description |
|----------|-------------|
| tmux session names | Profile names used in tmux session names (hq-{NAME}) — already validated by Pydantic uppercase |
| active_windows keys | New prefix format could be injected if profile names contain `/` — but Profile.name is uppercased alpha only |

## STRIDE Threat Register

| Threat ID | Category | Component | Disposition | Mitigation Plan |
|-----------|----------|-----------|-------------|-----------------|
| T-erx-01 | T (Tampering) | active_windows prefix | accept | Profile names are uppercased by Pydantic validator and don't contain `/`, so prefix format `PROFILE/window` is safe. No user-controlled injection path. |
| T-erx-02 | D (DoS) | StatusPoller multi-session | accept | Polling N profiles = N tmux session queries every 2s. With typical 2-3 profiles, overhead is negligible. |
| T-erx-03 | I (Info Disclosure) | tmux switch-client | accept | Switching between own tmux sessions reveals no new information — user already has access to all profiles. |
</threat_model>

<verification>
1. Run full test suite: `python -m pytest tests/test_sidebar.py -x -q`
2. Import check: `python -c "from hq.sidebar import _build_flat_items_multi, render_sidebar, handle_key; print('ok')"`
3. CLI help check: `python -m hq _sidebar --help` shows --all flag
4. Existing single-profile tests still pass (no regressions)
</verification>

<success_criteria>
- `hq _sidebar --all` renders all profiles in a single tree with colored headers
- `hq _sidebar PROFILE` works exactly as before (backward compat)
- `launch_picker()` shows "0. Launch all profiles" option when 2+ profiles
- `launch_all_profiles()` creates one window with all tmux sessions
- Navigation with j/k traverses across profile boundaries
- Enter on a project in profile X switches tmux client to hq-X session
- Active windows use profile-prefixed keys to prevent name collision
- All existing tests pass, 10+ new multi-profile tests pass
</success_criteria>

<output>
After completion, create `.planning/quick/260408-erx-multi-profile-sidebar-show-all-profiles-/260408-erx-SUMMARY.md`
</output>
