---
name: hq-fix
description: "Execute pending issues from .planning/BACKLOG.yaml. Shows pending issues, user picks one, skill fixes it in the current session. Use with: no args (list pending), issue ID (e.g. '3'), area name (e.g. 'sidebar'), or --last (show last batch)."
---

# HQ Issue Executor

List pending issues, let the user pick one, and fix it right here in the current session. No sub-agents — all work happens inline so the user sees full progress.

## Invocation

- `/hq-fix` — list all pending issues
- `/hq-fix sidebar` — list pending issues in a specific area
- `/hq-fix 3` — immediately start fixing issue #3
- `/hq-fix --last` — show summary of the most recent batch (highest batch number)

Parse the args after `/hq-fix`:
- If arg is `--last` → show summary of issues with the highest `batch` number, then stop
- If arg is a number → skip listing, go straight to fixing that issue
- If arg is a string → list pending issues filtered by that area
- If no args → list all pending issues

## Step-by-step flow

### 1. Load the backlog

Read `.planning/BACKLOG.yaml`. If the file doesn't exist, report "No backlog found. Use /hq-report to add issues first." and stop.

### 2. List pending issues

Show all matching pending issues:

```
Pending issues:
 #1  [bug/small]     sidebar   Crashes when project list empty
 #3  [feature/large] sidebar   Add search/filter
 #5  [bug/small]     sessions  Rename doesn't update tmux title
 #8  [bug/medium]    config    YAML comments stripped on save

Pick an issue number to fix.
```

Wait for the user to pick an issue ID. If the user provided an ID as an arg, skip this step.

### 3. Claim a batch number

Read `next_batch` from BACKLOG.yaml (defaults to `1` if not present). This is your batch number for this run. Increment `next_batch` and save immediately — this reserves the number even if another `/hq-fix` session starts concurrently.

If this session already claimed a batch number (user is fixing multiple issues in one session), reuse the same batch number — do not increment again.

Display: `Batch #<N>`

### 4. Mark issue as in-progress

Re-read `.planning/BACKLOG.yaml` fresh, then update only this issue:
- Set `status: in-progress`
- Set `batch: <your batch number>`
- Add history entry: `"<today>: Started by /hq-fix (batch #<N>)"`
- Leave all other issues untouched
- Save the file

### 5. Fix the issue

Based on the issue's `size`, use the appropriate strategy:

**Small** — fix it directly:
1. Scan codebase for valid areas: glob `src/hq/*.py` to get module names
2. Read the relevant source file (`src/hq/<area>.py`) and test file (`tests/test_<area>.py`)
3. Understand the bug or feature from the issue description
4. Write a failing test if appropriate
5. Implement the minimal fix
6. Run tests: `pytest tests/test_<area>.py -v`
7. Commit with message: `"fix: <short description> (closes #<id>)"`

**Medium** — implement directly in the current session with appropriate tests.

**Large** — outline the approach, then implement directly in the current session and validate each meaningful change. GSD is no longer used.

### 6. Update backlog and summarize

Re-read `.planning/BACKLOG.yaml` fresh, then update only this issue:
- Set `status: completed`
- Set `completed: "<today>"`
- Set `batch: <your batch number>`
- Add history entry: `"<today>: Completed by /hq-fix (batch #<N>)"`
- Leave all other issues untouched
- Save the file

Show result:

```
completed #1  [bug/small]  sidebar  Crashes when project list empty (batch #3)

Remaining pending issues: 7
Pick another issue number, or /clear to start fresh.
```

Wait for the user to pick another issue or end the session.

## Important rules

- **No sub-agents.** All work happens in the current session. The user sees full progress.
- **One issue at a time.** Fix one, update backlog, then the user picks the next.
- **Always re-read before writing.** Re-read BACKLOG.yaml fresh before every write to avoid overwriting changes from other sessions.
- **Concurrency-safe writes.** Only modify the specific issue ID you're working on — never rewrite the full file from a cached copy.
- **Batch consistency.** Claim a batch number once per session. Reuse it for all issues fixed in that session.
- **Size drives depth.** Implement all sizes directly. Scale planning and validation to complexity; do not invoke GSD.
- **Stay in session.** After completing an issue, show remaining pending issues and wait for the user to pick the next one.
