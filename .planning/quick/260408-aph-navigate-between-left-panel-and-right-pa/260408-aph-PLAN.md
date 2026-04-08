---
phase: quick
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - src/hq/sidebar.py
  - src/hq/launcher.py
  - tests/test_sidebar.py
autonomous: true
must_haves:
  truths:
    - "User can press Tab in the sidebar to move focus to the right tmux panel"
    - "User can press a key in the tmux panel to move focus back to the sidebar"
    - "Help footer shows the Tab keybinding for panel switching"
  artifacts:
    - path: "src/hq/sidebar.py"
      provides: "Tab key handler that switches iTerm2 pane focus to the right"
      contains: "focus_right_pane"
    - path: "src/hq/launcher.py"
      provides: "tmux keybinding setup for returning focus to sidebar"
    - path: "tests/test_sidebar.py"
      provides: "Tests for Tab key handling in sidebar"
  key_links:
    - from: "src/hq/sidebar.py"
      to: "iTerm2 pane focus"
      via: "osascript Cmd+] shortcut simulation"
---

<objective>
Add keyboard-driven navigation between the left sidebar pane and the right tmux panel in the HQ split-pane layout.

Purpose: The user currently needs a mouse or knowledge of iTerm2 shortcuts (Cmd+]/Cmd+[) to switch between the sidebar and the agent panel. This adds a discoverable `Tab` key in the sidebar and a tmux keybinding to switch back, making the entire workflow mouse-free.

Output: Updated sidebar.py with Tab handler, updated launcher.py with tmux keybinding, updated tests.
</objective>

<context>
@./CLAUDE.md
@src/hq/sidebar.py
@src/hq/launcher.py
@tests/test_sidebar.py
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add Tab key handler in sidebar and tmux return keybinding in launcher</name>
  <files>src/hq/sidebar.py, src/hq/launcher.py, tests/test_sidebar.py</files>
  <action>
**In src/hq/sidebar.py:**

1. Add a helper function `_focus_right_pane()` that uses `subprocess.run` to execute:
   ```
   osascript -e 'tell application "System Events" to keystroke "]" using command down'
   ```
   This simulates iTerm2's "Select Next Pane" shortcut (Cmd+]) to move focus from the sidebar pane to the right tmux pane. Wrap in try/except to silently handle failures (e.g., if Accessibility permissions aren't granted). Import subprocess at the top of the file alongside the existing os import.

2. In the `run_sidebar()` function's key handling block (around line 641, after the `Q` handler and before `handle_key()`), add a handler for Tab (`\t`):
   ```python
   if key == "\t":
       _focus_right_pane()
       continue
   ```
   Tab must be handled BEFORE `handle_key()` is called, since Tab is a global sidebar action (not state-machine dependent). Place it after the `Q` block, before the `handle_key(key, state, profile, tmux_session)` call.

3. Update the help footer text (around line 189) to include `Tab  focus panel` before `q  detach`:
   ```python
   footer = Text(
       "j/k  navigate   Enter  select   Esc  back   Tab  panel   q  detach   Q  quit all",
       style="dim",
   )
   ```

**In src/hq/launcher.py:**

4. In `_create_hq_window()`, after the tmux session is created and the welcome message is sent (after the `time.sleep(0.5)` block around line 93), add a tmux keybinding for the HQ session that lets the user press `prefix + Tab` (or just bind Tab directly at the tmux level) to switch focus back to the sidebar:
   ```python
   # Set up Tab keybinding to return focus to sidebar pane (Cmd+[)
   try:
       import subprocess as sp
       sp.run(
           ["tmux", "bind-key", "-t", tmux_session_name,
            "Tab",
            "run-shell",
            "osascript -e 'tell application \"System Events\" to keystroke \"[\" using command down'"],
           capture_output=True,
       )
   except Exception:
       pass
   ```
   
   Wait -- tmux `bind-key -t` is for key tables, not sessions. For session-scoped behavior, we should set the binding on the server level since the HQ tmux session is isolated. Use:
   ```python
   try:
       import subprocess as sp
       # Bind Ctrl+Tab equivalent: use F12 or bind Tab after prefix.
       # Most practical: bind Tab in the root key table for this session.
       # Since HQ tmux sessions are isolated (hq-PROFILE), a global bind is safe.
       sp.run(
           ["tmux", "bind-key", "-n", "BTab",
            "run-shell",
            "osascript -e 'tell application \"System Events\" to keystroke \"[\" using command down'"],
           capture_output=True,
       )
   except Exception:
       pass
   ```
   
   Actually, using `-n` binds in the root table (no prefix needed). Use `BTab` (Shift+Tab / Backtab) for the return direction so that:
   - `Tab` in sidebar -> focuses right panel
   - `Shift+Tab` (BTab) in tmux -> focuses left sidebar
   
   This gives a natural Tab / Shift+Tab bidirectional flow.

   Add the same binding in `_reattach_hq_window()` too (after the tmux attach command, around line 142):
   ```python
   try:
       import subprocess as sp
       sp.run(
           ["tmux", "bind-key", "-n", "BTab",
            "run-shell",
            "osascript -e 'tell application \"System Events\" to keystroke \"[\" using command down'"],
           capture_output=True,
       )
   except Exception:
       pass
   ```

**In tests/test_sidebar.py:**

5. Add a test for the updated help footer:
   ```python
   def test_render_sidebar_help_footer_includes_tab_panel():
       """Help footer should include 'Tab  panel' for pane switching."""
       profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
       state = SidebarState()
       output = _render_to_str(profile, state)
       assert "Tab  panel" in output, f"Expected 'Tab  panel' in footer:\n{output}"
   ```

6. Update existing test `test_render_sidebar_help_footer_full` to also check for `Tab  panel` or at minimum ensure it still passes (the existing assertions check for `q  quit` which will change to `q  detach` -- but looking at the actual footer text, it already says `q  detach`. The test checks `q  quit` which may need fixing. Check the actual assertion: it checks `"q  quit" in output`. The current footer says `"q  detach   Q  quit all"`. So `"q  quit"` would match `"Q  quit all"` via substring. The test should still pass.)

7. Add a test verifying Tab key is handled at the run_sidebar level (not in handle_key state machine). Since Tab bypasses handle_key, test that handle_key does NOT process Tab (it should be a no-op):
   ```python
   def test_handle_key_ignores_tab():
       """Tab key is not handled by handle_key (handled at run_sidebar level)."""
       profile = _make_profile(projects=[{"name": "my-app", "path": "my-app"}])
       state = SidebarState(mode=SidebarMode.PROJECT_LIST, project_index=0)
       result = handle_key("\t", state, profile, tmux_session=None)
       # State should be unchanged
       assert result.mode == SidebarMode.PROJECT_LIST
       assert result.project_index == 0
   ```
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && uv run pytest tests/test_sidebar.py -x -q</automated>
  </verify>
  <done>
    - Tab key in sidebar triggers osascript to simulate Cmd+] (focus right pane)
    - Shift+Tab (BTab) in tmux triggers osascript to simulate Cmd+[ (focus left pane)
    - Help footer shows "Tab  panel" keybinding
    - All existing and new sidebar tests pass
    - handle_key state machine is unaffected by Tab (no-op passthrough)
  </done>
</task>

</tasks>

<verification>
- `uv run pytest tests/test_sidebar.py -x -q` -- all tests pass including new footer and Tab tests
- `uv run ruff check src/hq/sidebar.py src/hq/launcher.py` -- no lint errors
- Manual: launch HQ, press Tab in sidebar, confirm focus moves to right panel. Press Shift+Tab in tmux, confirm focus returns to sidebar.
</verification>

<success_criteria>
- Pressing Tab in the sidebar moves iTerm2 focus to the right tmux panel
- Pressing Shift+Tab in the tmux panel moves iTerm2 focus back to the sidebar
- Help footer displays the Tab keybinding
- All tests pass, no regressions
</success_criteria>

<output>
After completion, verify the feature works end-to-end by launching HQ and testing Tab / Shift+Tab navigation.
</output>
