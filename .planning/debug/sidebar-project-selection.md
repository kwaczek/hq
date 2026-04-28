---
status: awaiting_human_verify
trigger: "sidebar-project-menu-offset — sidebar project selection broken for profiles with multiple projects"
created: 2026-04-07T00:00:00Z
updated: 2026-04-08T00:01:00Z
---

## Current Focus

hypothesis: CONFIRMED — handle_key PROJECT_LIST Enter handler sets mode=PROJECT_MENU without remapping state.project_index from a flat-list index to a profile.projects index.
test: CONFIRMED — regression test passes; all 88 tests pass.
fix: Added `state.project_index = int(item_value)` before `state.mode = SidebarMode.PROJECT_MENU` in handle_key (sidebar.py line ~560).
next_action: await human verification that all 4 projects work in the live sidebar

## Symptoms

expected: Clicking any project in the sidebar shows inline PROJECT_MENU with "New session" and "Resume session" options for THAT project
actual: Under WORK profile with 4 projects (gladly-fgt, sql, gooddata, PROD): Gladly works correctly. SQL jumps to Good Data's new session menu. Good Data does nothing. Prod does nothing.
errors: None visible
reproduction: Open sidebar with WORK profile containing 4 projects where 3 have active sessions. Click on projects other than the first one.
timeline: Previous similar fix was described in this file but was never actually applied to the code.

## Eliminated

- hypothesis: rendering bug in _render_project_menu
  evidence: _render_project_menu correctly uses `i == state.project_index` where i is from enumerate(profile.projects) — this is a project index, not flat index. The render logic is correct; the bug is upstream in handle_key.
  timestamp: 2026-04-07

- hypothesis: fix was already applied
  evidence: Reading sidebar.py lines 558-561 shows Enter on project row only does `state.mode = SidebarMode.PROJECT_MENU; state.menu_index = 0` — no remapping of state.project_index. The previous debug session described the fix but it was never committed.
  timestamp: 2026-04-08

## Evidence

- timestamp: 2026-04-07
  checked: handle_key() PROJECT_LIST Enter handler
  found: When Enter is pressed, item_type and item_value are read from flat[state.project_index]. If item_type == "project", mode transitions to PROJECT_MENU but state.project_index is NOT updated.
  implication: state.project_index retains the flat list index after mode transition

- timestamp: 2026-04-07
  checked: _render_project_menu() comparison
  found: Uses `is_selected = state.project_index == i` where i is from enumerate(profile.projects) — this is a zero-based project index, NOT a flat list index
  implication: MISMATCH — state.project_index stores flat list position but _render_project_menu treats it as a project index

- timestamp: 2026-04-08
  checked: _build_flat_items output for WORK profile (4 projects, 3 with sessions)
  found: flat = [("project",0), ("session","gladly-win"), ("project",1), ("session","sql-win"), ("project",2), ("session","gd-win"), ("project",3), ("add_project",-1)]. Navigating to "sql" sets state.project_index=2. Enter: item_value=1, but project_index stays 2. In _render_project_menu i=2 is gooddata — wrong project shown.
  implication: SQL shows gooddata's menu (off by 1 session node). Gooddata flat_idx=4, no i==4 in [0,1,2,3] — nothing shown. PROD flat_idx=6, same — nothing shown. Exactly matches reported symptoms.

- timestamp: 2026-04-08
  checked: Previous debug session resolution vs current code
  found: The previous session described adding `state.project_index = int(item_value)` as the fix and marked verification: "confirmed". But the code at lines 558-561 does NOT have this line.
  implication: The fix was described/planned but never committed to the file. This is a case of incomplete implementation from the previous session.

## Resolution

root_cause: In handle_key() PROJECT_LIST Enter handler (sidebar.py line ~558), when a project row is selected and mode transitions to PROJECT_MENU, state.project_index is NOT remapped from its flat-list index to the project's index in profile.projects. Since active sessions are inserted as extra rows in the flat list, any project after a project-with-sessions has a flat index higher than its profile.projects index. _render_project_menu uses state.project_index as a profile.projects index (via enumerate), so it compares the wrong value and either shows the wrong project's menu or shows nothing.
fix: Add `state.project_index = int(item_value)` immediately before `state.mode = SidebarMode.PROJECT_MENU` in handle_key. The flat tuple's item_value already stores the correct profile.projects index.
verification: 88/88 tests pass including new regression test test_state_machine_project_list_to_menu_with_sessions_offset. Awaiting live confirmation.
files_changed: [src/hq/sidebar.py, tests/test_sidebar.py]
