# Quick Task 260611-dst Summary

**Task:** Fix bug #31 — Rich markup injection from session content crashes sidebar
**Date:** 2026-06-11
**Status:** Complete (3/3 tasks)

## What was done

Externally-sourced strings (prompt previews from JSONL, session labels, rename
buffers, project/profile names, folder-browser entries) were interpolated raw
into Rich markup. A prompt containing `[/...]` raised `MarkupError` inside the
Live loop and killed the TUI; bracketed text like `[config]` was silently
swallowed from display.

- `src/hq/sessions.py` — `rich.markup.escape()` on prompt preview in
  `format_session_entry`
- `src/hq/sidebar.py` — `escape()` applied at all render sites (project names,
  profile names, session labels, marquee output, resume entries,
  folder-browser entries). Escaping happens at render time only — stored state
  (`session_labels`, config, `rename_buffer`) stays raw.
- `rename_buffer` uses `replace('[', r'\[')` instead of `escape()` because
  Rich's `escape()` does not handle a bare `[` without a closing `]` — a
  pattern that appears in partial user input like `[wip`.
- Marquee ordering: truncate/marquee the raw string first, then escape the
  final display substring, so length-sensitive marquee logic never sees escape
  sequences.

## Tests

- 10 new tests in `tests/test_sidebar.py` (`TestSidebarMarkupSafety`)
- 3 new tests in `tests/test_sessions.py` (`TestFormatSessionEntryMarkupSafety`)
- Both failure modes proven: `[/]` renders without `MarkupError`, `[config]`
  displays literally. Structural tags (`[bold]`, `[dim]`, badges) stay
  functional.

## Commits

- `be35a95` test+fix: markup-safety for prompt previews (sessions.py, _format_resume_entry)
- `8945c87` test: failing markup safety tests for sidebar render sites (RED)
- `3095f08` feat: apply escape() at all sidebar render sites (GREEN)
- `156c5dd` fix: restore #12/#30 work reverted by stale worktree base (orchestrator correction)

## Note

The executor worktree was created from a stale base commit; its first commit
silently reverted prior work (bug #12 status-hook bundling and bug #30
kill() fix). The orchestrator restored those files in `156c5dd`.
