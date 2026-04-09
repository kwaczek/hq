---
phase: quick-260409-mme
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - src/hq/sidebar.py
  - tests/test_sidebar.py
autonomous: true
requirements: []
must_haves:
  truths:
    - "Sidebar idle CPU usage drops from 22-45% per process to <5%"
    - "Sidebar still re-renders immediately on key press"
    - "Sidebar still re-renders when poll cycle detects status changes"
    - "Marquee scrolling still works for long names but advances slower"
    - "All existing sidebar tests pass without modification"
  artifacts:
    - path: "src/hq/sidebar.py"
      provides: "Dirty-flag gated render loop with reduced idle overhead"
      contains: "_dirty"
  key_links:
    - from: "handle_key / _handle_key_multi"
      to: "state._dirty"
      via: "flag set on every key handler return"
      pattern: "state\\._dirty\\s*=\\s*True"
    - from: "poll cycle"
      to: "state._dirty"
      via: "flag set when poll detects changes"
      pattern: "_dirty.*True"
    - from: "main loop"
      to: "live.update"
      via: "only called when _dirty is True"
      pattern: "if.*_dirty"
---

<objective>
Fix excessive CPU usage in the sidebar process. Currently each sidebar instance consumes
22-45% CPU because the main loop in `run_sidebar()` unconditionally calls
`render_sidebar()` + `live.update()` every 100ms iteration (10 full re-renders/second),
and the marquee tick advances every iteration making it scroll too fast.

Purpose: Reduce idle CPU from ~45% to <5% by only re-rendering when state actually changes.
Output: Modified `src/hq/sidebar.py` with dirty-flag gated rendering.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@src/hq/sidebar.py
@tests/test_sidebar.py
</context>

<tasks>

<task type="auto">
  <name>Task 1: Add dirty flag to SidebarState and gate rendering</name>
  <files>src/hq/sidebar.py</files>
  <action>
Three changes to src/hq/sidebar.py:

**1. Add `_dirty` field to `SidebarState` dataclass (line ~82, after `marquee_tick`):**
```python
_dirty: bool = True  # True = needs re-render; starts True for initial draw
```

**2. Set `_dirty = True` in all state-mutation paths:**

a) At the END of `handle_key()` (around line 1146) — add `state._dirty = True` as the
   very last line before `return state`. This covers single-profile mode.

b) At the END of `_handle_key_multi()` — add `state._dirty = True` as the very last
   line before `return state`. This covers multi-profile mode.

c) In the poll cycle block inside `run_sidebar()` (lines ~2418-2428), after the poll
   logic runs and after `collect_ai_names(state)`, add:
   ```python
   state._dirty = True  # poll may have changed statuses/windows
   ```

**3. Restructure the main loop tail (lines ~2430-2433) to gate rendering on dirty flag:**

Replace:
```python
# Advance marquee tick for scrolling long names
state.marquee_tick += 1

live.update(render_sidebar(profile, state))
```

With:
```python
# Advance marquee tick only once per second (every ~4 loop iterations at 250ms)
# instead of every 100ms. This makes scrolling readable and reduces CPU.
old_marquee = state.marquee_tick
now_ms = time.monotonic()
if not hasattr(state, '_last_marquee') or now_ms - state._last_marquee >= 1.0:
    state.marquee_tick += 1
    state._last_marquee = now_ms
    if state.marquee_tick != old_marquee:
        # Check if any displayed name actually needs marquee scrolling
        state._dirty = True

# Only re-render when something changed
if state._dirty:
    live.update(render_sidebar(profile, state))
    state._dirty = False
```

**4. Increase KEY_TIMEOUT from 0.1 to 0.25 (line ~2371):**
```python
KEY_TIMEOUT = 0.25  # 250ms select timeout — reduces idle wakeups
```

**5. Reduce `refresh_per_second` from 10 to 4 (line ~2383):**
```python
refresh_per_second=4,
```
This is the Rich Live internal refresh rate. Since we control updates via `live.update()`,
this only matters as a ceiling. Setting it to 4 prevents Rich from doing its own
unnecessary redraws between our explicit updates.

**Do NOT use `_last_marquee` as a dataclass field** — use `hasattr` check or initialize it
in `run_sidebar` before the loop (preferred). Initialize it right before the `while True:`:
```python
state._last_marquee = time.monotonic()
```
And remove the `hasattr` check in favor of the direct comparison. This is cleaner.

**Why these specific values:**
- KEY_TIMEOUT=0.25: 4 wakeups/sec idle vs 10. Still responsive enough that keypresses
  feel instant (250ms worst-case latency, typically much less).
- Marquee at 1 tick/sec: readable scroll speed. At 10 ticks/sec it was a blur.
- refresh_per_second=4: matches our update cadence. Rich won't waste cycles.
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sidebar.py -x -q 2>&1 | tail -5</automated>
  </verify>
  <done>
    - SidebarState has `_dirty: bool = True` field
    - handle_key and _handle_key_multi both set `state._dirty = True`
    - Poll cycle sets `state._dirty = True`
    - Main loop only calls `live.update()` when `state._dirty` is True
    - KEY_TIMEOUT is 0.25 (was 0.1)
    - refresh_per_second is 4 (was 10)
    - Marquee advances once per second (was every 100ms)
    - All existing tests pass
  </done>
</task>

<task type="auto">
  <name>Task 2: Add unit tests for dirty-flag behavior</name>
  <files>tests/test_sidebar.py</files>
  <action>
Add tests to `tests/test_sidebar.py` that verify the dirty-flag mechanism:

**Test 1: `test_dirty_flag_initial_state_is_true`**
- Create a fresh `SidebarState()`
- Assert `state._dirty is True` (ensures first render happens)

**Test 2: `test_dirty_flag_set_by_handle_key`**
- Create a `SidebarState(_dirty=False)` with a profile that has at least one project
- Call `handle_key("j", state, profile)`
- Assert `state._dirty is True`

**Test 3: `test_dirty_flag_set_by_handle_key_multi`**
- Create a `SidebarState(_dirty=False, multi_mode=True)` with profiles set
- Call `handle_key("j", state, profile)` (which dispatches to `_handle_key_multi`)
- Assert `state._dirty is True`

Use the existing test patterns in the file (look at how `make_profile` and other fixtures
are set up around line 1-100). Follow the same style.
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sidebar.py -x -q -k "dirty" 2>&1 | tail -5</automated>
  </verify>
  <done>
    - Three new tests exist and pass
    - Tests verify dirty flag starts True, is set by handle_key, and is set by handle_key in multi mode
  </done>
</task>

</tasks>

<verification>
1. All existing sidebar tests pass: `pytest tests/test_sidebar.py -x -q`
2. New dirty-flag tests pass: `pytest tests/test_sidebar.py -x -q -k "dirty"`
3. Manual smoke test: run `hq open` or `hq sidebar`, observe CPU in Activity Monitor.
   Idle CPU should be <5% per sidebar process (was 22-45%). Keypresses should still
   feel instant. Marquee scrolling on long names should be smooth at ~1 char/sec.
</verification>

<success_criteria>
- Sidebar idle CPU drops from 22-45% to <5% per process
- All 3 dirty-flag tests pass
- All existing tests pass (no regressions)
- Keypresses remain responsive (no perceptible delay)
- Marquee animation still works at readable speed
</success_criteria>

<output>
After completion, create `.planning/quick/260409-mme-fix-sidebar-cpu-usage-unconditional-10hz/260409-mme-SUMMARY.md`
</output>
