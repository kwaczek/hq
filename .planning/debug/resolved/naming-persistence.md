---
status: resolved
trigger: "naming-persistence-regression"
created: 2026-04-09T00:00:00Z
updated: 2026-04-09T14:30:00Z
---

## Current Focus

hypothesis: CONFIRMED — batch #9 fix was INCOMPLETE. Dead session resume handlers (Enter key on dead session) unconditionally wipe manual labels — same pattern as the 4 prune functions that batch #9 fixed, but missed in 2 interactive key handlers.
test: Code read at lines 1243-1246 (single-mode handle_key) and 1681-1684 (multi-mode _handle_key_multi) — no `manual_labels` guard present
expecting: Fix requires same guard as prune functions: `if wname not in state.manual_labels: state.session_labels.pop(wname, None)` and stop discarding from manual_labels
next_action: DIAGNOSE ONLY — root cause identified, awaiting fix implementation

## Symptoms

expected: When a user renames a session via R (manual rename) or N (AI name), that name persists permanently across HQ restarts. Display priority: manual name > AI name > tmux ID.
actual: After restarting HQ, manually renamed sessions revert to showing their tmux window name (e.g. `hq:06001a`) instead of the user-assigned label.
errors: No errors — the name just silently reverts.
reproduction: 1) Start HQ, 2) Create a session, 3) Press R to rename it to something like "reporter", 4) Quit HQ, 5) Restart HQ — the name reverts to the tmux ID.
started: Broken since initial implementation. 6 fix attempts, all failed.

## Eliminated

- hypothesis: tmux auto-rename changes window names (keys diverge between save and load)
  evidence: tmux windows retain their project:hash names in practice despite automatic-rename on; confirmed by inspecting live tmux session
  timestamp: 2026-04-09T12:20:00Z

- hypothesis: single-mode fresh launch kills tmux session and wipes window state
  evidence: User runs multi-mode (launch_all_profiles); multi-mode does NOT kill existing sessions — only creates if not exists
  timestamp: 2026-04-09T12:25:00Z

- hypothesis: batch #9 fix fully resolved all label-wiping paths
  evidence: Dead session resume handlers at lines 1243-1246 (single-mode) and 1681-1684 (multi-mode) were NOT touched by batch #9. Both unconditionally call state.session_labels.pop(wname, None) and state.manual_labels.discard(wname) with no guard.
  timestamp: 2026-04-09T14:00:00Z

- hypothesis: concurrent AI naming thread causes state corruption
  evidence: naming.py collect_ai_names only calls save_session_labels when AI name resolves AND window is not in manual_labels — it never wipes existing labels
  timestamp: 2026-04-09T14:05:00Z

- hypothesis: startup label loading fails silently before main loop
  evidence: Labels are loaded at lines 2294-2315, BEFORE the try: block at line 2332. No exception can occur between load and use.
  timestamp: 2026-04-09T14:10:00Z

- hypothesis: SidebarState mutable default causes shared state across instances
  evidence: All mutable fields use field(default_factory=dict/set) — confirmed at lines 60-90 of sidebar.py
  timestamp: 2026-04-09T14:12:00Z

## Evidence

- timestamp: 2026-04-09T12:07:00Z
  checked: ~/.config/hq/session_labels.json
  found: File is completely empty: {"labels": {}, "manual_labels": []}
  implication: Something called save_session_labels({}, set()) — state was wiped from memory before quit

- timestamp: 2026-04-09T12:20:00Z
  checked: sidebar.py _prune_dead_agents (lines 2094-2107) and _prune_dead_agents_multi (lines 2136-2148)
  found: Both functions call state.session_labels.pop(window_name, None) and state.manual_labels.discard(window_name) on every expired dead agent — but NEVER call save_session_labels
  implication: Labels wiped from in-memory state; when finally block (line 2401) saves on quit, the wipe is committed to disk permanently

- timestamp: 2026-04-09T12:22:00Z
  checked: sidebar.py save_session_labels call sites (grep confirmed)
  found: Only 3 call sites in sidebar.py: line 910 (_apply_rename), line 2067 (_prune_dead_windows), line 2401 (finally block). _prune_dead_agents has zero.
  implication: The prune-then-quit sequence never saves the correct state — it saves the wipe

- timestamp: 2026-04-09T12:25:00Z
  checked: sidebar.py _prune_dead_windows_multi (lines 2505-2509) and _prune_dead_windows (lines 2059-2063)
  found: Both also wipe session_labels and manual_labels unconditionally
  implication: Same bug affects all four prune functions

- timestamp: 2026-04-09T12:30:00Z
  checked: Startup label loading (lines 2313-2324)
  found: Loop 1 loads manual labels first (wname in saved_manual); Loop 2 loads auto labels for active windows. If saved file is empty, nothing loads.
  implication: Confirms the disk state is the source of truth — if disk is wiped, restart shows bare tmux IDs

- timestamp: 2026-04-09T12:35:00Z
  checked: Display path at line 462 and _render_multi_profile_list
  found: display_label = state.session_labels.get(wkey) -> None -> falls back to display_wname (bare window name like hq:06001a)
  implication: Exactly matches the symptom: label reverts to tmux ID

- timestamp: 2026-04-09T12:50:00Z
  checked: Test suite after fix
  found: 468 passed, 0 failed
  implication: Fix is correct and non-regressive

- timestamp: 2026-04-09T14:00:00Z
  checked: sidebar.py lines 1243-1246 — single-mode dead session resume (handle_key, Enter on dead session)
  found: |
    del state.dead_since[wname]
    del state.active_windows[wname]
    state.session_labels.pop(wname, None)   # NO manual_labels guard
    state.manual_labels.discard(wname)       # ALWAYS discarded
    # New session launched → new window name → no label
  implication: When user presses Enter to resume a dead session, the manually-assigned label is unconditionally wiped. The new session starts with no label. On quit, save_session_labels writes the wiped state to disk. Next restart: bare tmux ID shown.

- timestamp: 2026-04-09T14:02:00Z
  checked: sidebar.py lines 1681-1684 — multi-mode dead session resume (_handle_key_multi, Enter on dead session)
  found: |
    del state.dead_since[wkey]
    del state.active_windows[wkey]
    state.session_labels.pop(wkey, None)    # NO manual_labels guard
    state.manual_labels.discard(wkey)        # ALWAYS discarded
  implication: Identical bug in multi-mode path. Same consequence.

- timestamp: 2026-04-09T14:05:00Z
  checked: sidebar.py lines 1769-1772 — N key handler (trigger AI naming on any session)
  found: |
    state.manual_labels.discard(wkey)        # clears manual flag BEFORE AI name resolves
    state.session_labels[wkey] = "naming..."  # overwrites existing manual label
    request_ai_name(wkey, jsonl_path)
    # If AI naming returns None: label stuck as "naming...", no manual flag
    # save_session_labels: manual_labels & set(labels.keys()) drops the key from manual list
    # Next restart: key only loaded via active_windows path (not unconditionally)
  implication: Secondary bug path — pressing N on a manually-labeled session clears its manual protection. If AI naming fails, the label is orphaned and will not survive a fresh HQ launch.

- timestamp: 2026-04-09T14:08:00Z
  checked: naming.py lines 60-64 — save_session_labels intersection logic
  found: manual_labels saved as `sorted(manual_labels & set(labels.keys()))` — any key in manual_labels but absent from labels is silently dropped from saved file
  implication: Amplifier bug — any code that gets manual_labels and labels out of sync (e.g., label popped but manual flag kept) silently loses the manual designation on next save

- timestamp: 2026-04-09T14:15:00Z
  checked: All other call sites that modify session_labels or manual_labels
  found: |
    - line 910 _apply_rename: correctly adds to both, calls save_session_labels — SAFE
    - line 995-1000 delete handler: unconditionally removes both — correct (deliberate delete)
    - lines 2069-2114 _prune_dead_windows: batch #9 guard present — SAFE
    - lines 2117-2156 _prune_dead_agents: batch #9 guard present — SAFE
    - lines 2159-2199 _prune_dead_agents_multi: batch #9 guard present — SAFE
    - lines 2455-2498 _prune_dead_windows_multi: batch #9 guard present — SAFE
    - lines 2294-2315 startup load: safe, unconditional load for manual labels — SAFE
    - line 2401 finally block: saves current in-memory state — only dangerous if state was wiped earlier
  implication: The 4 prune functions batch #9 fixed are now correct. The 2 resume handlers are the remaining bugs.

- timestamp: 2026-04-09T14:20:00Z
  checked: launcher.py lines 76-81 — fresh launch behavior
  found: On every non-reattach launch, existing tmux session is killed (s.kill()). All windows destroyed. _rebuild_active_windows finds nothing on next HQ start. active_windows is empty.
  implication: After a fresh launch + new tmux session, auto labels (non-manual) are never reloaded because they're loaded via active_windows path which is empty. Manual labels survive because they're loaded unconditionally. This makes the manual_labels protection even more critical — it's the ONLY path that reloads labels after a fresh launch.

## Resolution

root_cause: |
  Batch #9 fix was INCOMPLETE. It correctly added `if wname not in state.manual_labels:` guards to
  all 4 prune functions, but missed 2 interactive key handlers that contain the same unconditional
  label-wiping pattern:

  1. PRIMARY — Dead session resume, single-mode (sidebar.py lines 1243-1246, handle_key):
     When the user presses Enter on a DEAD/OFFLINE session to re-launch it, the handler unconditionally
     calls `state.session_labels.pop(wname, None)` and `state.manual_labels.discard(wname)` with NO
     guard for manual labels. The new session launched after this gets a new tmux window name and
     inherits no label. On quit, save_session_labels writes the wiped state. Next restart shows bare
     tmux IDs.

  2. PRIMARY — Dead session resume, multi-mode (sidebar.py lines 1681-1684, _handle_key_multi):
     Identical bug in the multi-mode key handler.

  This explains the "intermittent after 2-3 restarts" pattern:
  - Restart 1: Session alive, reattach works, label loads fine from disk.
  - Restart 2: Agent process finishes → session goes OFFLINE → enters dead_since after 30s.
  - Restart 3 / user action: User presses Enter to resume the dead session → label wiped instantly →
    new session has no label → quit → empty/label-less file saved to disk → all future restarts bare.

  3. SECONDARY — N key handler (sidebar.py lines 1769-1772):
     Pressing N (trigger AI naming) on a manually-labeled session calls
     `state.manual_labels.discard(wkey)` BEFORE the AI name resolves, clearing the manual protection.
     If AI naming returns None (failure/timeout), the label is stuck as "naming..." with no manual flag.
     save_session_labels uses `manual_labels & set(labels.keys())` intersection — the key is in labels
     but not in manual_labels, so it's saved without manual designation. Next fresh launch (which kills
     tmux): active_windows is empty, so the non-manual load path never loads the label.

fix: |
  Applied same guard as batch #9 prune fix to both missed resume handlers, and fixed the N key
  secondary bug in collect_ai_names:

  1. sidebar.py handle_key (~line 1243, single-mode dead session resume):
     Replaced unconditional `state.session_labels.pop(wname, None)` + `state.manual_labels.discard(wname)`
     with `if wname not in state.manual_labels: state.session_labels.pop(wname, None)`.
     Removed the discard entirely — manual flag persists.

  2. sidebar.py _handle_key_multi (~line 1681, multi-mode dead session resume):
     Same change for wkey.

  3. sidebar.py N key handler (~line 1769):
     Removed `state.manual_labels.discard(wkey)` from the request site entirely.
     Manual flag is now preserved when pressing N.

  4. naming.py collect_ai_names:
     Updated guard from `window_name not in state.manual_labels` to also allow update when
     `session_labels[window_name] == "naming..."` (explicitly-triggered AI naming via N key).
     Added failure path: when AI returns None and label is "naming...", placeholder is cleared
     (restores fallback display_wname).

verification: |
  461 tests pass (0 failures). New regression tests added:
  - TestDeadSessionResumePreservesManualLabels (3 tests) in test_sidebar.py
  - TestCollectAiNamesManualLabelInteraction (4 tests) in test_naming.py

files_changed:
  - src/hq/sidebar.py
  - src/hq/naming.py
  - tests/test_sidebar.py
  - tests/test_naming.py
