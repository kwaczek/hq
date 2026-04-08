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

Use the Glob tool to list `src/hq/*.py` files. Strip the `.py` extension (and exclude `__init__`) to get valid area names. The glob result is your authoritative area list — do not use a hardcoded list.

If an issue doesn't map to any module from the glob result, use `general`.

### 2. Load existing backlog

Read `.planning/BACKLOG.yaml` using the Read tool. If the file doesn't exist, start with this empty structure:

```yaml
next_id: 1
issues: []
```

### 3. Parse the user's input

Split the user's free-form message into individual issues. Look for natural boundaries: commas, "also", "and", "another thing", sentence breaks, or topic shifts. Each distinct bug or feature request is one issue.

**Special commands** — detect and handle these instead of creating issues:
- "change #N size to VALUE" → update issue N's size field
- "change #N type to VALUE" → update issue N's type field
- "change #N area to AREA" → update issue N's area field
- "delete #N" or "remove #N" → set issue N's status to `wont-fix`

After processing any special command, save the updated BACKLOG.yaml immediately and show a confirmation (e.g., "Updated #4: size → medium"). Then stop — do not continue to steps 4-7.

### 4. Match against existing issues

For each parsed issue, compare it against ALL existing issues in the backlog (pending, in-progress, AND completed). Compare by title, description, and area similarity.

- **Clear match to an existing issue** → update that issue:
  - If status is `completed`: set status back to `pending`, set `completed` to `null`, append the user's new context to `description`, add a history entry like `"2026-04-08: Reopened — <new context>"`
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
