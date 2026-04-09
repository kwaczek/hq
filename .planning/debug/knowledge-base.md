# GSD Debug Knowledge Base

Resolved debug sessions. Used by `gsd-debugger` to surface known-pattern hypotheses at the start of new investigations.

---

## remove-last-message-naming — Session names show truncated agent output instead of tmux ID
- **Date:** 2026-04-09
- **Error patterns:** session name, display name, last message, JSONL polling, get_session_topic, unreadable name, garbage name
- **Root cause:** get_session_topic() in sessions.py read the last real user message from Claude Code JSONL files every 2 seconds via _resolve_session_labels()/_resolve_session_labels_multi() in sidebar.py, storing truncated agent output as session display names for any non-manually-labeled window.
- **Fix:** Removed get_session_topic() from sessions.py, removed _resolve_session_labels() and _resolve_session_labels_multi() from sidebar.py, removed their call sites in the poll loop, removed the import, and removed all related tests.
- **Files changed:** src/hq/sessions.py, src/hq/sidebar.py, src/hq/naming.py, tests/test_sessions.py, tests/test_sidebar.py
---

