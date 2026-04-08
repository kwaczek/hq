# HQ Issue Skills Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create two project-scoped Claude Code skills (`/hq-report` and `/hq-fix`) for rapid issue capture and orchestrated parallel execution.

**Architecture:** Pure prompt-based skills — each is a SKILL.md file in `.claude/skills/`. No Python code. The skills instruct Claude to use its existing tools (Read, Write, Edit, Agent, Glob, etc.) to implement the logic. Both skills share `.planning/BACKLOG.yaml` as the data store.

**Tech Stack:** Claude Code skills (SKILL.md), YAML (backlog file), Agent tool with worktree isolation.

---

## File Structure

```
Create: .claude/skills/hq-report/SKILL.md   — issue reporting skill definition
Create: .claude/skills/hq-fix/SKILL.md      — issue execution skill definition
```

No test files — these are prompt-based skills, not Python code. Verification is done by invoking the skills and checking behavior.

---

### Task 1: Create /hq-report skill

**Files:**
- Create: `.claude/skills/hq-report/SKILL.md`

- [ ] **Step 1: Create the skill directory**

```bash
mkdir -p .claude/skills/hq-report
```

- [ ] **Step 2: Write the SKILL.md file**

Create `.claude/skills/hq-report/SKILL.md` with this exact content:

````markdown
---
name: hq-report
description: "Rapid-fire issue reporting for the HQ project. Captures bugs and features from free-form natural language, auto-categorizes them, and saves to .planning/BACKLOG.yaml. Use when describing bugs, issues, features, or improvements — one or many at a time."
---

# HQ Issue Reporter

Capture bugs and features from free-form conversational input. The user talks naturally — one issue or many in a single message. You parse, categorize, and persist them.

## Invocation

The user's message after `/hq-report` is free-form text describing one or more issues. Examples:

- "sidebar crashes when the project list is empty"
- "add profile search, also the rename command doesn't update the tmux window title, and color codes look wrong in dark mode"
- "change #4 to medium" (update an existing issue's categorization)

## Step-by-step flow

### 1. Scan codebase for valid areas

Use the Glob tool to list `src/hq/*.py` files. Strip the `.py` extension to get valid area names. These are the areas you can assign issues to:

```
sidebar, config, launcher, sessions, naming, models, cli, profile_cli, project_cli, inspector, doctor, state, status, agents
```

If an issue doesn't map to any module, use `general`.

### 2. Load existing backlog

Read `.planning/BACKLOG.yaml` using the Read tool. If the file doesn't exist, start with this empty structure:

```yaml
next_id: 1
issues: []
```

### 3. Parse the user's input

Split the user's free-form message into individual issues. Look for natural boundaries: commas, "also", "and", "another thing", sentence breaks, or topic shifts. Each distinct bug or feature request is one issue.

**Special commands** — detect and handle these instead of creating issues:
- "change #N to SIZE" → update issue N's size field
- "change #N to TYPE" → update issue N's type field
- "change #N area to AREA" → update issue N's area field
- "delete #N" or "remove #N" → set issue N's status to `wont-fix`

### 4. Match against existing issues

For each parsed issue, compare it against ALL existing issues in the backlog (pending, in-progress, AND completed). Compare by title, description, and area similarity.

- **Clear match to an existing issue** → update that issue:
  - If status is `completed`: set status back to `pending`, clear the `completed` field, append the user's new context to `description`, add a history entry like `"2026-04-08: Reopened — <new context>"`
  - If status is `pending` or `in-progress`: append the user's new context to `description`, add a history entry like `"2026-04-08: Updated — <new context>"`
- **Ambiguous match (could be 2+ existing issues)** → ask the user: "This sounds related to #4 and #7 — which one, or is this new?"
- **No match** → create a new issue (proceed to step 5)

### 5. Auto-categorize new issues

For each new issue (no match found):

**type** — infer from language:
- Bug signals: "crashes", "broken", "doesn't work", "fails", "error", "wrong", "missing" (when something should be there), "bug", "fix"
- Feature signals: "add", "support", "allow", "new", "implement", "enable", "would be nice", "should be able to"

**size** — infer from scope:
- `small`: single-file fix, simple logic change, guard clause, typo, missing check
- `medium`: touches 2-3 files, moderate complexity, needs some thought
- `large`: new capability, cross-cutting concern, requires planning, multiple components

**area** — map to the closest `src/hq/*.py` module based on the issue's subject matter:
- Anything about the TUI display, tree rendering, keyboard navigation → `sidebar`
- Config file loading, saving, validation → `config`
- Starting agents, launching sessions → `launcher`
- Session listing, session state, tmux → `sessions`
- CLI commands, argument parsing → `cli`
- Profile management → `profile_cli`
- Project management → `project_cli`
- AI naming, session labels → `naming`
- Data models, schemas → `models`
- Agent commands, agent config → `agents`
- Status polling, badges → `status`
- Health checks → `doctor`
- State management → `state`
- Process inspection → `inspector`
- Doesn't fit any module → `general`

### 6. Save the backlog

For each new issue, create an entry:

```yaml
- id: <next_id>
  title: "<concise summary, max ~60 chars>"
  description: "<the user's original words, lightly cleaned up>"
  type: bug|feature
  size: small|medium|large
  area: <detected area>
  status: pending
  created: "<today's date YYYY-MM-DD>"
  completed: null
  history:
    - "<today's date>: Created"
```

Increment `next_id` for each new issue. Write the updated YAML back to `.planning/BACKLOG.yaml` using the Write tool. Preserve existing issues — append new ones to the `issues` list.

### 7. Show summary

Display a summary table of what was done. Format:

```
Backlog updated:
 New #1       [bug/small]     sidebar   Crashes when project list empty
 New #2       [feature/large] sidebar   Add search/filter to project list
 Reopened #4  [bug/small]     sessions  Rename doesn't update tmux title
                                         + "also affects profile rename"
 Updated #5   [feature/med]   config    Added note about YAML comments
```

## Important rules

- **Never blindly append.** Always load and analyze existing backlog first.
- **No questions about categorization.** Auto-detect everything. User corrects after if needed.
- **Stay in session.** After reporting, the user may continue with more issues. Be ready.
- **Be concise.** The summary table is the main output. Don't add extra commentary.
- **Preserve YAML structure.** Use consistent formatting, quoted strings for titles/descriptions.
````

- [ ] **Step 3: Commit**

```bash
git add .claude/skills/hq-report/SKILL.md
git commit -m "feat: add /hq-report skill for rapid issue capture"
```

---

### Task 2: Create /hq-fix skill

**Files:**
- Create: `.claude/skills/hq-fix/SKILL.md`

- [ ] **Step 1: Create the skill directory**

```bash
mkdir -p .claude/skills/hq-fix
```

- [ ] **Step 2: Write the SKILL.md file**

Create `.claude/skills/hq-fix/SKILL.md` with this exact content:

````markdown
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

Skip issues with `status: in-progress` unless targeted by specific ID.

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

- **Large issues** → each gets its own dedicated agent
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

For each issue, use the /gsd-quick skill to execute the fix. This gives you atomic commits and state tracking.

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
- Send answers back to the agent via SendMessage with the agent's name
- The agent continues working after receiving answers

**Agent completed successfully:**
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
````

- [ ] **Step 3: Commit**

```bash
git add .claude/skills/hq-fix/SKILL.md
git commit -m "feat: add /hq-fix skill for orchestrated issue execution"
```

---

### Task 3: Verify skills are discoverable

- [ ] **Step 1: Verify skill files exist**

```bash
ls -la .claude/skills/hq-report/SKILL.md .claude/skills/hq-fix/SKILL.md
```

Expected: both files exist with non-zero size.

- [ ] **Step 2: Verify SKILL.md frontmatter is valid**

```bash
head -4 .claude/skills/hq-report/SKILL.md
head -4 .claude/skills/hq-fix/SKILL.md
```

Expected: both start with `---` followed by `name:` and `description:` fields.

- [ ] **Step 3: Confirm skills appear in project skill listing**

The skills should appear in the CLAUDE.md "Project Skills" section and in the Claude Code skills list on next session start. Verify by checking that `.claude/skills/` contains exactly the two skill directories:

```bash
find .claude/skills -name "SKILL.md" -type f
```

Expected output:
```
.claude/skills/hq-report/SKILL.md
.claude/skills/hq-fix/SKILL.md
```
