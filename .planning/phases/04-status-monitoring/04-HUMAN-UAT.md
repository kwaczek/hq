---
status: partial
phase: 04-status-monitoring
source: [04-VERIFICATION.md]
started: 2026-04-07T21:46:00Z
updated: 2026-04-07T21:46:00Z
---

## Current Test

[awaiting human testing]

## Tests

### 1. Live Status Badge Transitions
expected: Badge changes from dim dotted circle (OFFLINE) to green filled (WORKING) within 2 seconds when a UserPromptSubmit event is written, then to yellow hollow (IDLE) when a Stop event appears — all without pressing any key.
result: [pending]

### 2. Cross-Profile Footer in Live Environment
expected: Each profile's sidebar shows the other profile's name with aggregated counts in the cross-profile footer. The separator line appears above the footer entries.
result: [pending]

### 3. `hq inspect` with Real Project Configuration
expected: Four Rich panels appear in correct order. CLAUDE.md panel shows first 5 headings. Hooks panel shows Event/Command/Source table. MCP Servers panel shows server names with command strings. Source labels correctly say "project" for project-level files.
result: [pending]

## Summary

total: 3
passed: 0
issues: 0
pending: 3
skipped: 0
blocked: 0

## Gaps
