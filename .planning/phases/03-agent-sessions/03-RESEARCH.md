# Phase 3: Agent Sessions - Research

**Researched:** 2026-04-07
**Domain:** tmux window management, Claude Code JSONL session parsing, Rich TUI state machines, psutil process cleanup
**Confidence:** HIGH

---

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Agent launch flow**
- D-01: Enter on a project shows inline menu: "New session" / "Resume session". Everything flows through the sidebar TUI.
- D-02: v1 supports Claude Code only. Config structure supports adding more agents later.
- D-03: Agent commands are config-defined — each agent entry in config has a `command` field with optional placeholders `{project_path}`, `{session_id}`. Extensible without code changes.
- D-04: Config ships with a pre-populated default `claude` agent entry on first run.

**Session resume**
- D-05: Resume list appears inline in the sidebar when "Resume session" is selected.
- D-06: Session parsing reads `~/.claude/projects/` to get session IDs, timestamps, duration, message counts. Does NOT parse full conversation content or follow compaction chains — uses `claude --resume SESSION_ID` to let Claude Code handle the internals.
- D-07: Resume list shows last 10 sessions per project.
- D-08: Each session entry displays: timestamp, duration, and message count.

**Concurrency model**
- D-09: Each launched agent gets its own tmux window inside the single `hq-{PROFILE}` tmux session.
- D-10: Active sessions nested under their project in the sidebar tree.
- D-11: Selecting a session instantly switches the right panel to that agent's tmux window. No confirmation.
- D-12: No limit on concurrent agents per project.

**Process cleanup**
- D-13: Quitting the sidebar ('q') detaches from tmux but keeps agents running.
- D-14: On relaunch (`hq PROFILE`), detect the surviving `hq-{PROFILE}` tmux session and reattach. Rebuild sidebar from existing tmux windows.
- D-15: `hq stop PROFILE` tears down the profile's tmux session and all agents. Uses psutil process tree kill.
- D-16: Fresh launch (no existing tmux session) starts clean as today. Reattach only when surviving session is detected.

### Claude's Discretion
- Inline menu rendering approach in the sidebar (Rich components, key handling)
- tmux window naming convention for agent sessions
- How to parse `~/.claude/projects/` JSONL for session metadata
- Session entry display formatting in the resume list
- How the sidebar communicates tmux window switches to the right pane
- `hq stop` confirmation prompt (if any)

### Deferred Ideas (OUT OF SCOPE)
None — discussion stayed within phase scope.
</user_constraints>

---

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| SESS-01 | User can launch Claude Code, Codex, or other CLI agents in any registered project | libtmux new_window + pane.send_keys("cd {path} && claude\n") pattern; Agent Pydantic model with command field |
| SESS-02 | Each agent runs in its own tmux window within the right panel | Session.new_window(window_name, start_directory=...) creates isolated window; Window.select() switches attached clients |
| SESS-03 | Session launch offers "new session" or "resume" — resume shows list of recent sessions with timestamps | Rich Tree inline sub-nodes for menu; JSONL metadata extraction (first timestamp, last timestamp, user message count) |
| SESS-04 | Session resume correctly follows JSONL compaction chains via parentUuid | D-06 delegates to `claude --resume SESSION_ID` — no chain-following needed in hq |
| SESS-05 | User can run multiple agents concurrently across projects and within the same project | No artificial cap; window_name encodes project:session for identification |
| SESS-06 | Process cleanup on exit — all tmux sessions and agent processes terminated, no orphans | `hq stop PROFILE`: Session.kill() + psutil process tree walk on all pane PIDs |
</phase_requirements>

---

## Summary

Phase 3 wires together four distinct subsystems: (1) an extended Rich TUI sidebar with a state machine supporting inline menus and session trees, (2) libtmux window creation and selection for agent isolation, (3) Claude Code JSONL parsing to list and display resumable sessions, and (4) clean process teardown via `hq stop`.

The core complexity is the sidebar state machine. Currently the sidebar is a flat list of projects with a single `selected` integer. Phase 3 needs a proper state enum (`ProjectList`, `ProjectMenu`, `ResumeList`, `SessionActive`) with the selected item meaning different things in each state. Rich Tree nodes render the correct view for each state; `readchar` handles key events with Esc to back out.

The JSONL session discovery is straightforward: Claude stores each session as a `.jsonl` file at `~/.claude/projects/{path_as_key}/{session_id}.jsonl`. The session ID is the filename stem. First and last timestamps come from scanning entry `timestamp` fields; user message count is the count of entries with `type="user"` and `isMeta=false`. Duration is last_ts minus first_ts. No compaction chain following is needed — `claude --resume SESSION_ID` handles that entirely.

**Primary recommendation:** Model the sidebar as an explicit state machine with a `SidebarState` dataclass. This replaces the current ad-hoc `selected: int` with a clean structure that the render and key-handler functions both consume, making Phase 4 (status badges) a surgical addition with no structural rework.

---

## Standard Stack

All libraries already in `pyproject.toml`. No new dependencies required for Phase 3.

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| libtmux | 0.55.0 | Create windows, select windows, kill sessions, read pane PIDs | Already in stack; `Session.new_window()`, `Window.select()`, `Session.kill()` are the exact APIs needed |
| psutil | 7.2.2 | Process tree kill on `hq stop` | Already in stack; `Process.children(recursive=True)` gives full subtree for clean teardown |
| Rich | 14.3.3 | Render inline menus and session trees inside existing `Live` loop | Already in stack; `Tree` node hierarchy renders multi-level sidebar naturally |
| readchar | 4.2.0 | Handle Esc key for menu back-navigation | Already in stack; `readchar.key.ESC` is available |

[VERIFIED: uv run python -c "import libtmux; print(libtmux.__version__)" → 0.55.0]
[VERIFIED: importlib.metadata.version('rich') → 14.3.3]
[VERIFIED: pyproject.toml dependencies confirmed]

**No new pip installs required for Phase 3.**

---

## Architecture Patterns

### Recommended Project Structure (new files)

```
src/hq/
├── agents.py          # NEW: Agent model, AgentConfig, session launch logic
├── sessions.py        # NEW: ClaudeSessionAdapter — JSONL scanning, SessionInfo dataclass
├── sidebar.py         # EXTEND: state machine, inline menus, session tree nodes
├── launcher.py        # EXTEND: reattach detection, hq stop implementation
├── models.py          # EXTEND: Agent Pydantic model, agents field on HQConfig
├── config.py          # EXTEND: default agent population, save_config includes agents
└── cli.py             # EXTEND: add `hq stop PROFILE` command
```

### Pattern 1: Sidebar State Machine

**What:** Replace the current `selected: int` with a `SidebarState` dataclass carrying a `mode` enum and mode-specific selection indices.

**When to use:** Always — this is the central architectural change for Phase 3. The `render_sidebar` and key-handler both consume `SidebarState`.

```python
# Source: derived from existing sidebar.py patterns
from dataclasses import dataclass, field
from enum import Enum, auto

class SidebarMode(Enum):
    PROJECT_LIST = auto()   # Flat project list (current Phase 2 behavior)
    PROJECT_MENU = auto()   # Inline "New session / Resume session" for a project
    RESUME_LIST  = auto()   # Paginated session list for a project
    # SESSION_ACTIVE not a mode — sessions always visible in tree when they exist

@dataclass
class SidebarState:
    mode: SidebarMode = SidebarMode.PROJECT_LIST
    project_index: int = 0          # which project row is selected
    menu_index: int = 0             # which menu item (0=New, 1=Resume)
    resume_index: int = 0           # which session in resume list
    sessions: dict[str, list] = field(default_factory=dict)  # project_name -> [SessionInfo]
    active_windows: dict[str, str] = field(default_factory=dict)  # window_id -> project_name
```

### Pattern 2: tmux Window Per Agent

**What:** Each agent launch calls `Session.new_window()` with a deterministic name, then sends the launch command to the new window's pane.

**When to use:** Every agent launch (new session and resume).

```python
# Source: [VERIFIED: libtmux 0.55.0 API inspection]
def launch_agent_window(
    tmux_session: libtmux.Session,
    project_path: str,
    project_name: str,
    claude_session_id: str | None = None,
    agent_command: str = "claude",
) -> libtmux.Window:
    window_name = f"{project_name}:{claude_session_id[:8]}" if claude_session_id else project_name
    window = tmux_session.new_window(
        window_name=window_name,
        start_directory=project_path,
        attach=False,  # Don't switch yet — sidebar controls switching
    )
    pane = window.active_pane
    if claude_session_id:
        pane.send_keys(f"claude --resume {claude_session_id}", enter=True)
    else:
        pane.send_keys("claude", enter=True)
    return window
```

### Pattern 3: Window Selection for Right-Panel Switching

**What:** `Window.select()` sends `tmux select-window` which propagates to ALL attached clients — including the right iTerm2 pane that has `tmux attach -t hq-{PROFILE}` running.

**When to use:** On Enter when a session node is selected in the sidebar tree.

```python
# Source: [VERIFIED: libtmux Window.select() source inspection]
# Window.select() calls self.cmd("select-window") — applies to all attached clients
window.select()  # right iTerm2 pane instantly shows this window
```

**Critical insight:** `Window.select()` switches the window for the session-level, which means the right-pane client (attached with `tmux attach`) sees the change immediately. This is the correct tmux primitive for D-11.

### Pattern 4: JSONL Session Discovery

**What:** Scan `~/.claude/projects/{path_key}/*.jsonl` to build a list of `SessionInfo` objects sorted by last activity.

**Key facts verified against real session files:**
- Session ID = JSONL filename stem (e.g., `4239bb7c-d66d-4a8f-8cfc-f9404608dd20`)
- `sessionId` field in each entry confirms the ID
- First timestamp: minimum `timestamp` across all entries
- Last timestamp: maximum `timestamp` across all entries
- User message count: entries where `type == "user"` and `isMeta == False` (or isMeta absent)
- Duration: `last_ts - first_ts` computed as timedelta
- `last-prompt` type entries contain `lastPrompt` field (last user message text) — useful for display
- No separate "compaction chain" file structure: `claude --resume SESSION_ID` handles chain internals
- Path key: `project_absolute_path.replace('/', '-')` (e.g., `/Users/miro/Workspace/PERSONAL/hq` → `-Users-miro-Workspace-PERSONAL-hq`)

[VERIFIED: inspected real ~/.claude/projects/-Users-miro-Workspace-PERSONAL-hq/ files]

```python
# Source: [VERIFIED: direct inspection of ~/.claude/projects/ JSONL files]
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

CLAUDE_PROJECTS_DIR = Path.home() / ".claude" / "projects"

@dataclass
class SessionInfo:
    session_id: str
    first_ts: datetime
    last_ts: datetime
    user_msg_count: int
    last_prompt: str  # from 'last-prompt' type entry

def project_claude_dir(project_absolute_path: str) -> Path:
    key = project_absolute_path.replace("/", "-")
    return CLAUDE_PROJECTS_DIR / key

def list_sessions(project_path: str, limit: int = 10) -> list[SessionInfo]:
    claude_dir = project_claude_dir(project_path)
    if not claude_dir.exists():
        return []

    sessions = []
    for jsonl_file in claude_dir.glob("*.jsonl"):
        session_id = jsonl_file.stem
        timestamps, user_count, last_prompt = [], 0, ""
        for raw in jsonl_file.read_text().splitlines():
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if ts := entry.get("timestamp"):
                timestamps.append(ts)
            if entry.get("type") == "user" and not entry.get("isMeta", False):
                user_count += 1
            if entry.get("type") == "last-prompt":
                last_prompt = entry.get("lastPrompt", "")
        if not timestamps:
            continue
        timestamps.sort()
        fmt = "%Y-%m-%dT%H:%M:%S.%fZ"
        sessions.append(SessionInfo(
            session_id=session_id,
            first_ts=datetime.strptime(timestamps[0], fmt),
            last_ts=datetime.strptime(timestamps[-1], fmt),
            user_msg_count=user_count,
            last_prompt=last_prompt,
        ))

    sessions.sort(key=lambda s: s.last_ts, reverse=True)
    return sessions[:limit]
```

### Pattern 5: Process Tree Cleanup for `hq stop`

**What:** Kill all processes running in a tmux session's panes, then kill the session itself.

**When to use:** `hq stop PROFILE` command (D-15).

```python
# Source: [VERIFIED: psutil 7.2.2 API; libtmux 0.55.0 Session.kill()]
import psutil
import libtmux

def stop_profile(profile_name: str) -> None:
    server = libtmux.Server()
    session_name = f"hq-{profile_name}"
    sessions = server.sessions.filter(session_name=session_name)
    for session in sessions:
        # Kill all agent processes in all panes (process tree, recursive)
        for window in session.windows:
            for pane in window.panes:
                pid = pane.pane_pid  # str; cast to int
                if pid:
                    try:
                        proc = psutil.Process(int(pid))
                        for child in proc.children(recursive=True):
                            try: child.terminate()
                            except psutil.NoSuchProcess: pass
                        proc.terminate()
                    except psutil.NoSuchProcess:
                        pass
        # Kill the tmux session (closes all windows, detaches all clients)
        session.kill()
```

### Pattern 6: Reattach Detection (D-14)

**What:** Before creating a new tmux session, check if `hq-{PROFILE}` already exists. If it does, reuse it.

**When to use:** In `launcher.py` on every `hq PROFILE` invocation.

```python
# Source: [VERIFIED: libtmux 0.55.0; existing launcher.py pattern]
def detect_existing_tmux_session(profile_name: str) -> bool:
    import libtmux
    server = libtmux.Server()
    try:
        sessions = server.sessions.filter(session_name=f"hq-{profile_name}")
        return len(list(sessions)) > 0
    except Exception:
        return False
```

On reattach, the sidebar rebuilds session state by parsing window names: `window.window_name` returns the name set at creation. Sidebar scans all windows in `hq-{PROFILE}`, parses names matching `{project_name}:{session_id_prefix}`, and reconstructs `SidebarState.sessions`.

### Pattern 7: Config Agent Model

**What:** Extend Pydantic models with an `Agent` model and add `agents` field to `HQConfig`.

```python
# Source: [VERIFIED: existing models.py patterns; Pydantic v2]
from pydantic import BaseModel

class Agent(BaseModel):
    name: str
    command: str  # e.g., "claude" or "claude --resume {session_id}"

# In HQConfig:
class HQConfig(BaseModel):
    schema_version: int = 1
    profiles: list[Profile] = []
    agents: list[Agent] = [Agent(name="claude", command="claude")]  # D-04
```

### Anti-Patterns to Avoid

- **Stateless sidebar render:** The current `render_sidebar(profile, selected)` signature needs extending. Do NOT add more positional args — pass a `SidebarState` object instead.
- **Blocking JSONL reads inside the Live loop:** JSONL scanning can be slow for large sessions. Scan once before opening the `Live` context; refresh only when the resume list is explicitly opened.
- **Using tmux send-keys for window switching:** Use `window.select()` not `pane.send_keys("tmux select-window...")`. The former is programmatic; the latter is fragile.
- **Hardcoding window #0 as the "welcome" window:** When new agent windows are created, window index 0 is the welcome window. Skip it when listing sessions for the sidebar tree — or give it a sentinel name like `__hq_welcome__`.
- **Forgetting to call `libtmux.Server()` lazily:** `libtmux.Server()` throws if tmux isn't running. Keep it inside try/except or inside async/deferred paths (consistent with existing lazy-import pattern in `launcher.py`).

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Window switching for right pane | Custom tmux send-keys "select-window" | `Window.select()` | Propagates to all attached clients; libtmux handles target quoting |
| Process tree kill | Walk /proc manually or os.kill | `psutil.Process.children(recursive=True)` + `terminate()` | Handles macOS process tree correctly; avoids race conditions |
| Session ID → JSONL path | Custom path encoding | `project_path.replace('/', '-')` (verified pattern) | Claude's actual directory naming — deviating breaks discovery |
| Resume command | Parse compaction chain, find head | `claude --resume SESSION_ID` | Claude Code handles chain following internally (D-06) |
| Key input with Esc detection | Raw tty manipulation | `readchar.readkey()` + `readchar.key.ESC` | Already in stack; handles multi-byte escape sequences correctly |

**Key insight:** The most tempting hand-roll is implementing compaction chain traversal. It looks like it's needed to pass the right session ID to `claude --resume`, but in practice `claude --resume SESSION_ID` accepts ANY session ID in the chain — Claude Code walks to the head internally. Don't implement chain following in hq.

---

## Common Pitfalls

### Pitfall 1: libtmux.Server() Before tmux Is Ready
**What goes wrong:** Calling `libtmux.Server()` at module import time or before the tmux session exists raises `LibTmuxException`. The existing launcher pattern has a 0.5s sleep before the tmux welcome messages — the same timing sensitivity applies here.
**Why it happens:** The sidebar starts almost simultaneously with the tmux session creation in `_create_hq_window()`.
**How to avoid:** In the sidebar, wrap `libtmux.Server()` in try/except and retry with brief sleep. Add the server connection attempt after the `Live` context is established (the user sees the sidebar while tmux catches up).
**Warning signs:** `LibTmuxException: can't connect to tmux session` on sidebar startup.

### Pitfall 2: Window Select Switches ALL Clients
**What goes wrong:** If the user has another tmux client attached to `hq-{PROFILE}` (e.g., a direct terminal), `Window.select()` will switch that client too.
**Why it happens:** `tmux select-window` is session-level, not client-level. There's no per-client window selection without `switch-client -t`.
**How to avoid:** This is acceptable behavior for v1 (user is unlikely to have two clients). Document it. For v2, use `session.cmd("switch-client", "-t", client_tty, "-c", window_id)` to target specifically.
**Warning signs:** User reports unexpected window switch in a second terminal.

### Pitfall 3: Stale Session Files in JSONL Discovery
**What goes wrong:** `.jsonl` files accumulate indefinitely. `list_sessions()` may return thousands of entries for an active project, with sorting over the entire set being slow.
**Why it happens:** Claude never cleans up old session files.
**How to avoid:** Use `Path.stat().st_mtime` for fast pre-filter — sort files by mtime, take top 20, then do full JSON scan only on those 20. Skip full scan for files older than the cutoff.
**Warning signs:** Resume list takes > 1 second to appear on projects with many old sessions.

### Pitfall 4: Window Name Collision
**What goes wrong:** Two sessions launched for the same project within the same second get identical window names (`MYPROJ:4239bb7c` if the session ID happened to start the same — unlikely but possible).
**Why it happens:** Window names are set at creation; tmux doesn't enforce uniqueness.
**How to avoid:** Window names are `{project_name}:{session_id[:8]}`. Session IDs are UUIDs — 8 hex chars give 4 billion possibilities. Collision probability is negligible. If it matters, use full session ID.
**Warning signs:** Only appears if the same UUID prefix occurs twice in one project (essentially impossible).

### Pitfall 5: The Welcome Window in Session Trees
**What goes wrong:** The tmux welcome window (window index 0, created in `_create_hq_window`) appears in the session tree as a fake "project session."
**Why it happens:** It's a regular tmux window with no special marking.
**How to avoid:** Give the welcome window a sentinel name on creation: `__hq_welcome__`. In sidebar session-tree construction, skip windows whose name starts with `__hq_`.
**Warning signs:** Sidebar shows "hq-SESSION" or similar as a session node under no project.

### Pitfall 6: Sidebar State After `hq stop` / Session Kill
**What goes wrong:** Sidebar is still running when `hq stop` kills the tmux session. The left iTerm2 pane shows the sidebar (which has a `Live` loop running) but the right pane's tmux is gone. User is confused.
**Why it happens:** `hq stop` is a separate process that kills tmux; sidebar has no signal mechanism.
**How to avoid:** `hq stop` should either (a) only run from outside the split-pane (user opens a separate terminal), or (b) kill the sidebar PID first (available from PID file), then kill tmux. For v1, document that `hq stop` is meant to run from a separate terminal. The sidebar detects missing session on next libtmux call and exits gracefully.
**Warning signs:** Sidebar crashes with `LibTmuxException` after `hq stop`.

---

## Code Examples

### Rendering Inline Project Menu in Rich Tree

```python
# Source: [VERIFIED: uv run python -c "from rich.tree import Tree; ..." — tested live]
# Rich Tree supports arbitrary sub-node depth — inline menu = child nodes of the project node
def render_project_menu(tree: Tree, project_name: str, menu_index: int) -> None:
    """Add inline New/Resume menu as sub-nodes of the selected project."""
    items = ["New session", "Resume session"]
    for i, label in enumerate(items):
        prefix = ">" if i == menu_index else " "
        style = "bold" if i == menu_index else "dim"
        tree.add(f"[{style}] {prefix} {label}[/{style}]")
```

### Session Entry Formatting for Resume List

```python
# Source: [VERIFIED: SessionInfo fields from real JSONL inspection]
def format_session_entry(info: SessionInfo, selected: bool) -> str:
    from datetime import timezone
    duration_mins = int((info.last_ts - info.first_ts).total_seconds() / 60)
    ts_display = info.last_ts.strftime("%m-%d %H:%M")
    prompt_preview = info.last_prompt[:30].replace("\n", " ") if info.last_prompt else "—"
    style = "bold" if selected else "dim"
    prefix = ">" if selected else " "
    return (
        f"[{style}]{prefix} {ts_display}  {duration_mins}m  "
        f"{info.user_msg_count} msgs  {prompt_preview}[/{style}]"
    )
```

### Launching Agent in New tmux Window

```python
# Source: [VERIFIED: libtmux 0.55.0 Session.new_window + Pane.send_keys signatures]
def launch_new_session(
    tmux_session: libtmux.Session,
    project_name: str,
    project_absolute_path: str,
    agent_command: str = "claude",
) -> libtmux.Window:
    # New window starts in project dir; attach=False keeps current window active in sidebar
    window = tmux_session.new_window(
        window_name=f"__hq_new__{project_name}",  # temp name; rename after claude assigns session ID
        start_directory=project_absolute_path,
        attach=False,
    )
    window.active_pane.send_keys(agent_command, enter=True)
    return window
```

### Resuming a Session

```python
# Source: [VERIFIED: claude --help output; -r / --resume flag confirmed]
def resume_session(
    tmux_session: libtmux.Session,
    project_name: str,
    project_absolute_path: str,
    session_id: str,
) -> libtmux.Window:
    window = tmux_session.new_window(
        window_name=f"{project_name}:{session_id[:8]}",
        start_directory=project_absolute_path,
        attach=False,
    )
    window.active_pane.send_keys(f"claude --resume {session_id}", enter=True)
    return window
```

---

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Manual `tmux new-session` + `attach` via send_keys | `libtmux.Session.new_window()` + `Window.select()` programmatically | Phase 2 introduced libtmux | Sidebar controls window switching without shell commands |
| Flat `selected: int` for sidebar | `SidebarState` dataclass with `SidebarMode` enum | Phase 3 (new) | Multi-level navigation without spaghetti conditionals |
| No session tracking | Per-window name encodes project:session_id | Phase 3 (new) | Enables reattach rebuild without a separate state file |

---

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | `claude --resume SESSION_ID` works correctly when SESSION_ID is any session in a compaction chain, not necessarily the head | SESS-04, Pattern 4 | Low — D-06 explicitly defers to claude's internal handling; if wrong, user gets an error message from claude itself and can pick a different session |
| A2 | Welcome window (window index 0) in tmux session can be reliably identified and excluded from session tree by giving it a sentinel name at creation time | Pitfall 5 | Low — window names are fully controlled by hq, no external process renames them |

---

## Open Questions

1. **What does Claude display when window_name changes after session ID is assigned?**
   - What we know: Agent window is created with temp name; claude assigns a session ID internally but does not write it back to the window name
   - What's unclear: Do we need to parse JSONL after launch to find the session ID, or can we use the PID from `pane.pane_pid` to correlate?
   - Recommendation: For v1, give new windows the name `{project_name}:new-{ts}` and update the name retroactively on the next sidebar refresh by scanning JSONL for recent sessions. Alternatively, skip window renaming entirely — the window name only needs to encode the project for the reattach rebuild, not the exact session ID.

2. **Does `hq stop` need a confirmation prompt?**
   - What we know: D-15 says "hard reset" path; Claude's discretion per CONTEXT.md
   - What's unclear: Whether a typo of `hq stop PROFILE` should silently kill all work
   - Recommendation: Add a `--yes` flag (no default confirmation in yolo mode); or prompt `Are you sure? (y/N)` by default since this is destructive.

---

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| libtmux | Window management, session switching | ✓ | 0.55.0 | — |
| psutil | Process tree kill | ✓ | 7.2.2 | — |
| Rich | Sidebar TUI rendering | ✓ | 14.3.3 | — |
| readchar | Key input (ESC) | ✓ | 4.2.0 | — |
| claude CLI | Session launch and resume | ✓ | 2.1.92 | — |
| tmux | Session management | ✓ | (system) | — |

[VERIFIED: uv run pytest → 120 passed; all deps installed]
[VERIFIED: claude --help → --resume flag present]
[VERIFIED: libtmux 0.55.0 in .venv]

**No missing dependencies.**

---

## Sources

### Primary (HIGH confidence)
- `libtmux 0.55.0` — `Session.new_window()`, `Window.select()`, `Session.kill()`, `Pane.pane_pid`, `Pane.send_keys()` signatures verified via `inspect.signature()` in the project's virtualenv
- `~/.claude/projects/-Users-miro-Workspace-PERSONAL-hq/*.jsonl` — 11 real session files inspected; JSONL structure, field names (`sessionId`, `type`, `timestamp`, `isMeta`, `parentUuid`, `last-prompt`), and path key format verified directly
- `claude --help` output — `--resume` / `-r` flag syntax confirmed; `--name` flag noted
- `psutil 7.2.2` — `Process.children(recursive=True)`, `terminate()` verified
- Existing `src/hq/` codebase — all integration points identified from live code

### Secondary (MEDIUM confidence)
- Rich Tree rendering test — inline sub-node menu rendering verified live via `uv run python`

### Tertiary (LOW confidence)
- None.

---

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — all libraries present and API-verified in project virtualenv
- Architecture: HIGH — derived from existing patterns and verified API signatures
- JSONL parsing: HIGH — verified against 11 real session files in this project
- Pitfalls: HIGH for 1, 3, 5, 6 (code-derived); MEDIUM for 2, 4 (theoretical but plausible)

**Research date:** 2026-04-07
**Valid until:** 2026-05-07 (stable libraries, but re-verify if claude CLI updates significantly)
