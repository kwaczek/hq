---
status: partial
phase: 02-profiles-sidebar
source: [02-VERIFICATION.md]
started: 2026-04-07T11:55:00Z
updated: 2026-04-07T11:55:00Z
---

## Current Test

[awaiting human testing]

## Tests

### 1. Launch split-pane UI
expected: New iTerm2 window split ~30/70 with sidebar (left) and tmux (right). Left shows colored dot header, project list, help footer.
result: passed (verified during checkpoint)

### 2. Sidebar keyboard navigation
expected: j/k moves selection with clamping, q exits cleanly, tmux survives
result: passed (verified during checkpoint)

### 3. Profile picker (bare hq)
expected: Shows numbered profile list with color dots, prompts for selection, launches chosen profile
result: [pending]

### 4. Single-instance detection
expected: Second `hq TESTPROF` focuses existing window instead of duplicating
result: [pending]

### 5. Doctor gate on first launch
expected: Deleting ~/.local/share/hq/doctor_ok triggers doctor checks before launch
result: [pending]

## Summary

total: 5
passed: 2
issues: 0
pending: 3
skipped: 0
blocked: 0

## Gaps
