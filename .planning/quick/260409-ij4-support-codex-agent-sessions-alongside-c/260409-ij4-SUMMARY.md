---
phase: quick-260409-ij4
plan: "01"
subsystem: sidebar, status, models, config
tags: [multi-agent, codex, agent-selection, process-detection]
dependency_graph:
  requires: []
  provides: [multi-agent-session-launch, agent-agnostic-process-detection]
  affects: [sidebar, status, models, config]
tech_stack:
  added: []
  patterns: [dynamic-menu-from-config, agent-agnostic-process-detection]
key_files:
  created: []
  modified:
    - src/hq/status.py
    - src/hq/models.py
    - src/hq/config.py
    - src/hq/sidebar.py
    - tests/test_status.py
    - tests/test_models.py
    - tests/test_sidebar.py
decisions:
  - "Keep _find_claude_child as backward-compatible alias to _find_agent_child to avoid breaking any external callers"
  - "Codex resume uses 'codex resume --last' since Codex has no JSONL session IDs like Claude"
  - "Menu items are now 'New <agent name>' per agent + 'Resume session', driven by config.agents list"
  - "menu_index bounds are now dynamic: 0..(num_agents-1) = new session, num_agents = resume"
metrics:
  duration_minutes: 15
  completed_date: "2026-04-09"
  tasks_completed: 2
  files_changed: 7
---

# Phase quick-260409-ij4 Plan 01: Multi-Agent Codex Support Summary

**One-liner:** Agent-agnostic process detection with KNOWN_AGENT_BINARIES constant and dynamic sidebar PROJECT_MENU showing "New claude"/"New codex" per configured agent.

## What Was Built

Multi-agent support for the HQ sidebar: users can now launch OpenAI Codex CLI sessions alongside Claude Code sessions from the same PROJECT_MENU. The system is now agent-agnostic from process detection through to session launch.

## Tasks Completed

| Task | Description | Commit |
|------|-------------|--------|
| 1 | Agent-agnostic process detection and default config updates | 5307b96 |
| 2 | Dynamic PROJECT_MENU with per-agent launch and updated tests | 0ca04bf |

## Changes by File

### `src/hq/status.py`
- Added `KNOWN_AGENT_BINARIES = ("claude", "codex")` module-level constant
- Renamed `_find_claude_child` to `_find_agent_child`; detects any binary in `KNOWN_AGENT_BINARIES`
- Added `_find_claude_child = _find_agent_child` backward-compatible alias
- Updated all internal usages: `_resolve_claude_pid` and `get_other_profile_summaries`

### `src/hq/models.py`
- Changed `HQConfig.agents` default from `[Agent(name="claude", command="claude")]` to include both claude and codex

### `src/hq/config.py`
- Updated `_DEFAULT_YAML` template to include both agents in the default config file

### `src/hq/sidebar.py`
- Updated `_kill_session_process` import from `_find_claude_child` to `_find_agent_child`
- Updated `_get_agent_command` to accept optional `agent_name` parameter for named lookup
- Updated `_launch_new_session` to accept optional `agent_command` parameter (caller-resolved command)
- Updated `_render_project_menu` to build dynamic menu: `[f"New {a.name}" for a in config.agents] + ["Resume session"]`
- Updated `_render_multi_profile_list_with_menu` with same dynamic menu logic
- Updated single-profile PROJECT_MENU key handler: `menu_index < num_agents` = new session, `menu_index == num_agents` = resume
- Updated multi-profile PROJECT_MENU key handler with same dynamic bounds
- Updated `_launch_resume_session`: codex uses `codex resume --last` instead of `--resume {session_id}`

### Test files
- `tests/test_status.py`: import `_find_agent_child`, `KNOWN_AGENT_BINARIES`; added binaries membership test
- `tests/test_models.py`: updated default agents assertion from len=1 to len=2, added codex YAML assertion
- `tests/test_sidebar.py`: updated "New session" → "New claude" labels; fixed menu_index bounds (Resume at index 2 now); fixed navigation clamp test for 3-item menu

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Updated existing sidebar tests asserting old "New session" label**
- **Found during:** Task 2 verification
- **Issue:** Three tests in `test_sidebar.py` still asserted `"New session"` and `"> New session"` which no longer exist; menu items are now named after agents
- **Fix:** Updated assertions to `"New claude"` and `"> New claude"` to match new dynamic labels
- **Files modified:** `tests/test_sidebar.py`
- **Commit:** 0ca04bf

**2. [Rule 1 - Bug] Fixed menu_index=1 references for "Resume session" transition test**
- **Found during:** Task 2 verification
- **Issue:** `test_state_machine_menu_to_resume_list` used `menu_index=1` for "Resume session"; with 2 agents, Resume is now at index 2
- **Fix:** Updated to `menu_index=2`
- **Files modified:** `tests/test_sidebar.py`
- **Commit:** 0ca04bf

**3. [Rule 1 - Bug] Fixed j/k navigation clamp test for expanded menu**
- **Found during:** Task 2 verification
- **Issue:** `test_state_machine_menu_j_k_navigation` expected max clamp at 1 (old 2-item menu); now 3 items so max is 2
- **Fix:** Updated test to navigate through all 3 items and verify clamp at 2
- **Files modified:** `tests/test_sidebar.py`
- **Commit:** 0ca04bf

## Decisions Made

1. **Backward-compatible alias:** `_find_claude_child = _find_agent_child` alias kept so any external code referencing the old name continues working without immediate breakage.

2. **Codex resume strategy:** Codex CLI uses `codex resume --last` rather than `--resume {session_id}`. Codex sessions don't write JSONL files to `~/.claude/projects/` so they won't appear in the Resume list — only Claude sessions appear there. This is correct behavior requiring no special handling.

3. **Dynamic menu bounds:** Both single-profile and multi-profile PROJECT_MENU handlers load config fresh on each keypress to determine `num_agents`. This ensures the menu bounds always reflect the user's current config without requiring a restart.

## Known Stubs

None. The feature is fully wired: the agents list in `HQConfig` drives the menu items, and each menu item passes the resolved `agent_command` directly to `_launch_new_session`.

## Threat Flags

None. No new network endpoints, auth paths, or schema changes at trust boundaries introduced.

## Self-Check: PASSED

Files modified exist:
- `src/hq/status.py` - contains `KNOWN_AGENT_BINARIES` and `_find_agent_child`
- `src/hq/models.py` - contains 2 default agents
- `src/hq/config.py` - contains codex in `_DEFAULT_YAML`
- `src/hq/sidebar.py` - contains `_find_agent_child` import and dynamic menu
- `tests/test_status.py` - imports `_find_agent_child`, `KNOWN_AGENT_BINARIES`
- `tests/test_models.py` - asserts 2 default agents
- `tests/test_sidebar.py` - asserts "New claude", updated menu_index bounds

Commits exist: `5307b96`, `0ca04bf` (verified via `git log`)

All 454 tests pass.
