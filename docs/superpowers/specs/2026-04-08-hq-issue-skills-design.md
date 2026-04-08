# HQ Issue Reporting & Execution Skills

Two project-scoped Claude Code skills for capturing and fixing issues in the HQ codebase.

## Overview

- `/hq-report` — rapid-fire issue capture from free-form natural language
- `/hq-fix` — orchestrated issue execution with parallel agents

Both skills share a single file: `.planning/BACKLOG.yaml`.

## BACKLOG.yaml Schema

```yaml
next_id: 1
issues:
  - id: 1
    title: "Short summary"
    description: "Detailed context"
    type: bug          # bug | feature
    size: small        # small | medium | large
    area: sidebar      # auto-detected from src/hq/*.py modules
    status: pending    # pending | in-progress | completed | wont-fix
    created: "2026-04-08"
    completed: null    # date string when resolved, null otherwise
    history:           # audit trail, timestamped strings
      - "2026-04-08: Created"
```

**Fields:**
- `next_id`: monotonically increasing, used for new issues
- `type`: `bug` (something broken) or `feature` (something new)
- `size`: determines execution strategy (see `/hq-fix` section)
- `area`: auto-detected by mapping the issue description to the closest `src/hq/*.py` module (sidebar, config, launcher, sessions, naming, models, cli, etc.)
- `history`: append-only log of state changes, reopens, and context additions

## /hq-report Skill

### Purpose
Capture issues from free-form conversational input. The user talks naturally — one issue or many in a single message — and the skill parses, categorizes, and persists them.

### Flow

1. **Parse input** — split free-form text into individual issues. Handle one or many per message.
2. **Scan codebase** — read `src/hq/*.py` module names to determine valid area categories.
3. **Analyze existing backlog** — load `.planning/BACKLOG.yaml` and compare each parsed issue against ALL existing issues (pending, in-progress, and completed):
   - **Clear match to existing issue** — update it. If completed, reopen (set status to `pending`, clear `completed` date). Append new context to description. Add history entry.
   - **Ambiguous match (multiple candidates)** — ask the user: "This sounds related to #4 and #7 — which one, or is this new?"
   - **No match** — create new issue.
4. **Auto-categorize new issues:**
   - `type`: bug or feature, inferred from language ("crashes", "doesn't work", "broken" → bug; "add", "support", "allow", "new" → feature)
   - `size`: small (single-file fix, simple logic), medium (touches 2-3 files, moderate complexity), large (new capability, cross-cutting, requires planning)
   - `area`: closest matching `src/hq/*.py` module name
5. **Save** `.planning/BACKLOG.yaml` (create if missing).
6. **Show summary** of what was done:

```
Backlog updated:
 Reopened #4  [bug/small]     sidebar   Crashes when project list empty
                                         + "also crashes with single profile, no projects"
 New #8       [bug/small]     sessions  Rename doesn't update tmux title
```

### Key behaviors
- Never blindly appends — always analyzes existing backlog first
- No questions about categorization — auto-detects. User can say "change #4 to medium" to correct.
- Stays in the session for continued rapid-fire reporting
- Creates `.planning/BACKLOG.yaml` on first use if it doesn't exist

## /hq-fix Skill

### Purpose
Read the backlog, group issues by area, spawn parallel agents in worktrees, merge results, and clean up. The user kicks it off and only gets involved for genuine clarification questions.

### Invocation
- `/hq-fix` — fix all pending issues
- `/hq-fix sidebar` — fix pending issues in a specific area
- `/hq-fix 3` — fix a single issue by ID

### Flow

#### Step 1: Load and filter
- Read `.planning/BACKLOG.yaml`
- Filter to target issues based on args (all pending, by area, or by ID)
- Skip issues that are already `in-progress` (from a previous run) unless targeted by specific ID
- If nothing pending in the filter, report "No pending issues" and exit

#### Step 2: Group by area
- Cluster filtered issues by `area` field
- E.g. `sidebar: [#4, #5, #9]`, `sessions: [#8]`

#### Step 3: Size-based strategy per group
Within each area group, split by size into separate agent assignments:

- **Large issues** get their own dedicated agent. That agent uses `/gsd-plan-phase` to plan, then `/gsd-execute-phase` to build.
- **Small and medium issues** in the same area get batched into one agent. Small issues are fixed directly (read code, fix, test, commit). Medium issues use `/gsd-quick`.

Example for `sidebar: [#4 small, #5 large, #9 small]`:
- Agent 1 (worktree): #4 + #9 — direct fixes
- Agent 2 (worktree): #5 — full GSD workflow

#### Step 4: Spawn agents in parallel
Each agent receives:
- Its issue list with full descriptions
- Relevant source file paths for its area (e.g. `src/hq/sidebar.py`, `tests/test_sidebar.py`)
- Execution strategy instruction (direct fix / `/gsd-quick` / `/gsd-plan-phase` + `/gsd-execute-phase`)
- Instruction: "If anything is ambiguous, return your questions instead of guessing"

All agents launch in parallel via the Agent tool with `isolation: "worktree"`.
Mark all targeted issues as `in-progress` in BACKLOG.yaml.

#### Step 5: Collect results and handle questions
As agents complete:
- **Agent returned questions** — coordinator collects questions from all agents, presents them to the user grouped by issue, waits for answers, sends answers back via `SendMessage`, agent continues.
- **Agent returned completed work** — worktree branch merges back to current branch automatically. If merge conflict occurs, coordinator attempts resolution; flags user only if it cannot resolve.

#### Step 6: Update backlog and summarize
- Mark completed issues as `completed` with date in BACKLOG.yaml
- Add history entries
- Show summary:

```
Completed 4 of 5 issues:
 completed #4  [bug/small]     sidebar   Crashes when project list empty
 completed #8  [bug/small]     sessions  Rename doesn't update tmux title
 completed #9  [bug/small]     sidebar   Color not applied on first render
 completed #5  [feature/large] sidebar   Add search/filter (3 commits)
 blocked  #11  [feature/med]   config    Needs your input (see questions above)
```

## File Structure

```
.claude/skills/
  hq-report/
    SKILL.md          # Skill definition (prompt-based, no code)
  hq-fix/
    SKILL.md          # Skill definition (prompt-based, no code)

.planning/
  BACKLOG.yaml        # Shared issue backlog (created by /hq-report on first use)
```

Skills are pure prompt instructions in SKILL.md files following the standard frontmatter format. No Python scripts, no build steps. Claude uses its existing tools (Read, Write, Edit, Agent, SendMessage, Glob, Grep) to execute the logic described in the skill.

## Area Detection

Areas are derived dynamically from `src/hq/*.py` module names at runtime:
- `sidebar.py` → area `sidebar`
- `config.py` → area `config`
- `launcher.py` → area `launcher`
- `sessions.py` → area `sessions`
- `naming.py` → area `naming`
- `models.py` → area `models`
- `cli.py` → area `cli`
- `profile_cli.py` → area `profile_cli`
- `project_cli.py` → area `project_cli`
- `inspector.py` → area `inspector`
- `doctor.py` → area `doctor`
- `state.py` → area `state`
- `status.py` → area `status`
- `agents.py` → area `agents`

If an issue doesn't map cleanly to a single module, the skill picks the closest match or uses `general` as a fallback.

## Execution Strategy by Size

| Size   | Strategy                                    | Typical scope                          |
|--------|---------------------------------------------|----------------------------------------|
| small  | Direct fix — read, change, test, commit     | Single-file bug, typo, missing guard   |
| medium | `/gsd-quick` — atomic commits, state tracking | 2-3 file change, moderate complexity  |
| large  | `/gsd-plan-phase` then `/gsd-execute-phase` | New capability, cross-cutting feature  |
