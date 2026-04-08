---
name: hq-fix
description: "Execute pending issues from .planning/BACKLOG.yaml. Groups issues by area, spawns parallel agents in worktrees, merges results. Use with: no args (all pending), area name (e.g. 'sidebar'), or issue ID (e.g. '3')."
---

# HQ Issue Executor

Read the backlog, group issues by codebase area, spawn parallel agents in isolated worktrees, merge results, and clean up. The user kicks this off and only gets involved for genuine clarification questions.

## Invocation

- `/hq-fix` — fix all pending issues
- `/hq-fix sidebar` — fix pending issues in a specific area
- `/hq-fix 3` — fix a single issue by ID

Parse the args after `/hq-fix`:
- If arg is a number → filter by that issue ID
- If arg is a string → filter by that area name
- If no args → target all pending issues

## Step-by-step flow

### 1. Load and filter the backlog

Read `.planning/BACKLOG.yaml`. If the file doesn't exist, report "No backlog found. Use /hq-report to add issues first." and stop.

Filter issues based on the invocation:
- **All pending**: select issues where `status: pending`
- **By area**: select issues where `status: pending` AND `area` matches the arg
- **By ID**: select the issue with that ID regardless of status (allows retrying in-progress issues)

Skip issues with `status: in-progress`, `completed`, or `wont-fix` unless targeted by specific ID. Area matching is exact string match against the `area` field.

If no issues match the filter, report "No pending issues found." and stop.

Show what will be worked on:

```
Found 4 pending issues:
 #4  [bug/small]     sidebar   Crashes when project list empty
 #5  [feature/large] sidebar   Add search/filter
 #8  [bug/small]     sessions  Rename doesn't update tmux title
 #9  [bug/small]     sidebar   Color not applied on first render
```

### 2. Group by area

Cluster the filtered issues by their `area` field. Example:

```
sidebar: [#4 small, #5 large, #9 small]
sessions: [#8 small]
```

### 3. Create agent assignments based on size

Within each area group, split into agent assignments:

- **Large issues** → each gets exactly one dedicated agent. Never batch multiple large issues together.
- **Small and medium issues** in the same area → batched into one agent

Example for the sidebar group above:
- Assignment A: `[#4 small, #9 small]` → one agent, direct fixes
- Assignment B: `[#5 large]` → one agent, full GSD workflow

### 4. Mark issues as in-progress

Update `.planning/BACKLOG.yaml`:
- Set `status: in-progress` for all targeted issues
- Add history entry: `"<today>: Started by /hq-fix"`
- Save the file

### 5. Spawn agents in parallel

For each agent assignment, spawn an Agent using the Agent tool with `isolation: "worktree"`.

**Agent prompt template for SMALL issues (direct fix):**

```
You are fixing issues in the HQ project — a Python CLI tool for managing AI coding agent sessions.

## Issues to fix

<for each issue in the assignment>
### Issue #<id>: <title>
Type: <type> | Size: <size>
Description: <description>
</for each>

## Relevant files

Primary source: src/hq/<area>.py
Primary test: tests/test_<area>.py

Read both files to understand the current code before making changes.

## Instructions

For each issue:
1. Read the relevant source and test files
2. Understand the bug or feature
3. Write a failing test if appropriate
4. Implement the minimal fix
5. Run tests: pytest tests/test_<area>.py -v
6. Commit with message: "fix: <short description> (closes #<id>)"

When all issues are done, end your response with:
DONE: #<id>, #<id>

If anything is ambiguous — if you're unsure what the user wants or there are multiple valid approaches — DO NOT GUESS. Instead, return your questions in this format:

QUESTIONS:
- Issue #<id>: <your question>
- Issue #<id>: <your question>

Do not make code changes if you have questions. Return the questions and wait.
```

**Agent prompt template for MEDIUM issues (gsd-quick):**

```
You are fixing issues in the HQ project — a Python CLI tool for managing AI coding agent sessions.

## Issues to fix

<for each issue in the assignment>
### Issue #<id>: <title>
Type: <type> | Size: <size>
Description: <description>
</for each>

## Relevant files

Primary source: src/hq/<area>.py
Primary test: tests/test_<area>.py

Read both files to understand the current code before making changes.

## Instructions

For each issue independently, invoke /gsd-quick once with the issue description as the task. This gives you atomic commits and state tracking.

When all issues are done, end your response with:
DONE: #<id>, #<id>

If anything is ambiguous — if you're unsure what the user wants or there are multiple valid approaches — DO NOT GUESS. Instead, return your questions in this format:

QUESTIONS:
- Issue #<id>: <your question>
- Issue #<id>: <your question>

Do not make code changes if you have questions. Return the questions and wait.
```

**Agent prompt template for LARGE issues (full GSD):**

```
You are implementing a feature in the HQ project — a Python CLI tool for managing AI coding agent sessions.

## Issue #<id>: <title>
Type: <type> | Size: <size>
Description: <description>

## Relevant files

Primary source: src/hq/<area>.py
Primary test: tests/test_<area>.py

Read both files and explore related files to understand the codebase before planning.

## Instructions

This is a large feature. Follow the full GSD workflow:
1. Use /gsd-plan-phase to create a detailed plan
2. Use /gsd-execute-phase to implement the plan

If anything is ambiguous — if you're unsure what the user wants or there are multiple valid approaches — DO NOT GUESS. Instead, return your questions in this format:

QUESTIONS:
- Issue #<id>: <your question>

Do not start planning if you have questions. Return the questions and wait.
```

Launch all agent assignments in parallel using multiple Agent tool calls in a single message. Use `isolation: "worktree"` for each agent. Set descriptive names like `fix-sidebar-small` or `fix-sessions-large`.

### 6. Handle agent results

As each agent completes, check its result:

**Agent returned QUESTIONS:**
- Collect questions from all agents that returned questions
- Present them to the user grouped by issue:

```
Questions from agents:

Issue #5 (sidebar): "Add search/filter"
  Agent asks: Should search filter by project name only, or also by path?

Issue #8 (sessions): "Rename doesn't update tmux title"
  Agent asks: Should the title update immediately or on next refresh?
```

- Wait for the user to answer
- Re-dispatch a new agent with the original prompt plus an appended "## Answers to your questions" section containing the user's answers. Use the same isolation and strategy as the original agent.

**Agent returned DONE:**
- Parse the `DONE: #<id>, #<id>` line to identify completed issues
- The worktree auto-merges if the agent made changes
- If merge conflict occurs, attempt resolution. If unresolvable, flag to user.

### 7. Update backlog and summarize

After all agents finish:
- Read `.planning/BACKLOG.yaml` again (it may have been modified by agents in worktrees)
- For issues that were completed: set `status: completed`, set `completed: "<today>"`, add history entry `"<today>: Completed by /hq-fix"`
- For issues still waiting on user answers: keep as `in-progress`
- Save the file

Show summary:

```
Completed 3 of 4 issues:
 completed #4  [bug/small]     sidebar   Crashes when project list empty
 completed #8  [bug/small]     sessions  Rename doesn't update tmux title
 completed #9  [bug/small]     sidebar   Color not applied on first render
 blocked  #5   [feature/large] sidebar   Needs your input (see questions above)
```

## Important rules

- **Always load the backlog first.** Never assume what's in it.
- **Parallel agents.** Launch all agent assignments in a single message with multiple Agent tool calls.
- **Worktree isolation.** Always use `isolation: "worktree"` for agents.
- **Don't guess for agents.** Instruct agents to ask questions rather than make assumptions.
- **Update the YAML.** Keep `status` and `history` fields accurate throughout the flow.
- **Be a coordinator, not a doer.** You orchestrate — agents do the code work.
