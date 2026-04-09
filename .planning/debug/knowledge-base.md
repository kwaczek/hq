# GSD Debug Knowledge Base

Resolved debug sessions. Used by `gsd-debugger` to surface known-pattern hypotheses at the start of new investigations.

---

## naming-persistence — Manual labels silently revert to tmux IDs after HQ restart
- **Date:** 2026-04-09
- **Error patterns:** label reverts, session name, manual rename, persist, restart, tmux ID, session_labels, manual_labels, R rename, N naming
- **Root cause:** Batch #9 fix added manual_labels guards to 4 prune functions but missed 2 dead-session resume handlers (Enter key in single-mode handle_key and multi-mode _handle_key_multi). Both unconditionally wiped session_labels and discarded manual_labels when user pressed Enter to resume a dead/offline session. Secondary: N key handler cleared manual_labels before AI resolved, leaving orphaned labels that lost protection on next save.
- **Fix:** Added `if wname not in state.manual_labels:` guard to both resume handlers (removed unconditional discard). Removed manual_labels.discard from N key handler. Updated collect_ai_names to allow AI result through when label is "naming..." and to clear the placeholder on AI failure.
- **Files changed:** src/hq/sidebar.py, src/hq/naming.py, tests/test_sidebar.py, tests/test_naming.py
---

## remove-last-message-naming — Session names show truncated agent output instead of tmux ID
- **Date:** 2026-04-09
- **Error patterns:** session name, display name, last message, JSONL polling, get_session_topic, unreadable name, garbage name
- **Root cause:** get_session_topic() in sessions.py read the last real user message from Claude Code JSONL files every 2 seconds via _resolve_session_labels()/_resolve_session_labels_multi() in sidebar.py, storing truncated agent output as session display names for any non-manually-labeled window.
- **Fix:** Removed get_session_topic() from sessions.py, removed _resolve_session_labels() and _resolve_session_labels_multi() from sidebar.py, removed their call sites in the poll loop, removed the import, and removed all related tests.
- **Files changed:** src/hq/sessions.py, src/hq/sidebar.py, src/hq/naming.py, tests/test_sessions.py, tests/test_sidebar.py
---

