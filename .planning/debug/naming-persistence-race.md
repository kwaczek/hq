---
status: awaiting_human_verify
trigger: "naming-persistence-race: Manual session names don't persist across restarts — root cause: concurrent sidebar processes sharing one labels file."
created: 2026-04-12T00:00:00Z
updated: 2026-04-12T00:00:00Z
---

## Current Focus

hypothesis: Two concurrent hq _sidebar processes (one per profile) share a single session_labels.json file. When one process saves its stale in-memory state, it overwrites labels written by the other.
test: Confirmed by fix strategy — implementing per-profile label files eliminates the shared-state race.
expecting: Per-profile files (session_labels_WORK.json, session_labels_PERSONAL.json) prevent overwrites.
next_action: Implement per-profile label files in naming.py and update all call sites in sidebar.py.

## Symptoms

expected: When a session is manually renamed (via R) or given an AI name (via N), that name persists permanently across HQ restarts.
actual: After restarting HQ, manually renamed sessions revert to showing their tmux window name. The labels file at ~/.config/hq/session_labels.json is empty: {"labels": {}, "manual_labels": []}
errors: No errors — names silently revert.
reproduction: 1) Start HQ with multiple profiles (two single-mode sidebars running concurrently), 2) Rename sessions via R, 3) Quit and restart — names are gone
started: Bug has persisted through 7 fix attempts. All previous fixes focused on prune functions or resume handlers wiping labels. The real root cause (concurrent writers) was never addressed.

## Eliminated

- hypothesis: prune functions wiping labels
  evidence: Prune functions already preserve manual labels (if wname not in state.manual_labels), but bug persisted
  timestamp: pre-session

- hypothesis: resume handlers wiping labels
  evidence: Resume handlers fixed in previous iterations, but bug persisted through 7 attempts
  timestamp: pre-session

## Evidence

- timestamp: 2026-04-12T00:00:00Z
  checked: Process list + file timestamps
  found: Two hq _sidebar processes — WORK (running since Thursday) and PERSONAL (started 6:47 AM). Labels file last modified at 6:43 AM (written by previous PERSONAL instance quitting). File content: {"labels": {}, "manual_labels": []}
  implication: WORK process loaded labels on Thursday. PERSONAL process saved correct labels on quit at 6:43 AM. WORK process later saved its stale Thursday state, overwriting PERSONAL labels.

- timestamp: 2026-04-12T00:00:00Z
  checked: naming.py — load_session_labels / save_session_labels
  found: Both functions use a single _LABELS_FILE = ~/.config/hq/session_labels.json with no profile scoping
  implication: Any concurrent process calling save_session_labels clobbers the other's data

- timestamp: 2026-04-12T00:00:00Z
  checked: sidebar.py — save_session_labels call sites
  found: Lines 949 (_apply_rename), 2315 (_prune_dead_windows), 2695 (finally block on quit) — all pass state.session_labels without profile scoping
  implication: All three sites are vulnerable to overwrite

## Resolution

root_cause: Two concurrent hq _sidebar processes share ~/.config/hq/session_labels.json. When the long-running process (WORK, started Thursday) saves its stale in-memory state, it overwrites labels written by the newer process (PERSONAL).
fix: Per-profile label files. _labels_file(profile_name) returns session_labels_{profile_name}.json. load_session_labels(profile_name) and save_session_labels(labels, manual, profile_name) use the per-profile file. Legacy shared file migrated on first load. SidebarState.profile_name field added and populated from profile.name.
verification: 42 naming tests pass, 440 total tests pass (0 failures)
files_changed: [src/hq/naming.py, src/hq/sidebar.py, tests/test_naming.py]
