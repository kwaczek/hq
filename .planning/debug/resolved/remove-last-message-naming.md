---
status: awaiting_human_verify
trigger: "remove-last-message-naming"
created: 2026-04-09T00:00:00Z
updated: 2026-04-09T00:01:00Z
---

## Current Focus

hypothesis: CONFIRMED — last-message text is fetched via `get_session_topic()` in sessions.py, which reads JSONL files for the last user message, and this is called every 2 seconds by `_resolve_session_labels()` and `_resolve_session_labels_multi()` in sidebar.py. The result is stored in `state.session_labels` for any non-manual window.
test: Complete code trace completed
expecting: Remove get_session_topic calls from _resolve_session_labels and _resolve_session_labels_multi; remove or update dependent tests; ensure display falls back to tmux window name
next_action: Apply removals now

## Symptoms

expected: Session display priority should be: manual rename (R) > AI name (N) > default tmux ID (e.g. hq:06001a). No last-message text should ever appear as a session name.
actual: Sessions show truncated agent output as their display name. Examples: "NAL: No, I understand that I have a", "sistant: Yes, sorry, I moved it to"
errors: No errors — this is a feature that needs to be removed.
reproduction: Start HQ, open a session with an active agent, observe the session name changing to fragments of agent output.
started: Feature has existed since early development. It was intended to show context but produces unreadable names.

## Eliminated

(none yet)

## Evidence

- timestamp: 2026-04-09T00:00:30Z
  checked: sessions.py — get_session_topic()
  found: Reads JSONL and returns the last real user message (truncated to 30 chars) as a string. Produces garbage like "NAL: No, I understand..." because it reads any matching text including partial words at boundaries.
  implication: This is the function generating the unreadable names.

- timestamp: 2026-04-09T00:00:45Z
  checked: sidebar.py — _resolve_session_labels() and _resolve_session_labels_multi()
  found: Both functions call get_session_topic() every 2 seconds (poll cycle) for every window not in manual_labels, storing result in state.session_labels[window_name].
  implication: These are the two call sites. Removing them stops the feature entirely.

- timestamp: 2026-04-09T00:01:00Z
  checked: All test files
  found: TestGetSessionTopic (13 tests in test_sessions.py), TestManualLabelsSkip (1 test) and 2 test_resolve_session_labels_* tests in test_sidebar.py were all tied to this feature.
  implication: All must be removed.

## Resolution

root_cause: get_session_topic() in sessions.py reads the last real user message from Claude Code JSONL files and _resolve_session_labels()/_resolve_session_labels_multi() in sidebar.py call it every 2 seconds, storing truncated agent output as session display names for any non-manually-labeled window.
fix: Removed get_session_topic() from sessions.py entirely. Removed _resolve_session_labels() and _resolve_session_labels_multi() from sidebar.py. Removed their two call sites in the poll loop. Removed the get_session_topic import from sidebar.py. Removed all related tests (TestGetSessionTopic, TestManualLabelsSkip, two test_resolve_session_labels_* tests). Updated a stale docstring in naming.py.
verification: uv run pytest tests/ — 453 passed, 0 failures. No remaining references to removed symbols.
files_changed:
  - src/hq/sessions.py
  - src/hq/sidebar.py
  - src/hq/naming.py
  - tests/test_sessions.py
  - tests/test_sidebar.py
