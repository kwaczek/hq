# Architecture Research

**Domain:** Python CLI tool — iTerm2 session manager for AI agent subprocesses
**Researched:** 2026-04-06
**Confidence:** HIGH (iTerm2 API patterns), MEDIUM (component boundary recommendations)

## Standard Architecture

### System Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        CLI Layer (Typer)                         │
│  ┌───────────────┐  ┌───────────────┐  ┌───────────────┐        │
│  │  hq open      │  │  hq status    │  │  hq inspect   │        │
│  │  hq launch    │  │  hq sessions  │  │  hq config    │        │
│  └───────┬───────┘  └───────┬───────┘  └───────┬───────┘        │
└──────────┼─────────────────┼─────────────────┼──────────────────┘
           │                 │                 │
┌──────────▼─────────────────▼─────────────────▼──────────────────┐
│                     Orchestrator Layer                            │
│  ┌───────────────────┐       ┌──────────────────────────────┐   │
│  │  SessionManager   │       │       ProfileManager         │   │
│  │  (agent lifecycle)│       │  (workspace → window mapping)│   │
│  └─────────┬─────────┘       └──────────────┬───────────────┘   │
│            │                                 │                   │
│  ┌─────────▼─────────┐       ┌──────────────▼───────────────┐   │
│  │  ProcessRegistry  │       │      ConfigManager           │   │
│  │  (pid/state map)  │       │  (YAML read/write/validate)  │   │
│  └─────────┬─────────┘       └──────────────────────────────┘   │
└────────────┼────────────────────────────────────────────────────┘
             │
┌────────────▼────────────────────────────────────────────────────┐
│                      Adapter Layer                               │
│  ┌────────────────────────┐   ┌──────────────────────────────┐  │
│  │    iTerm2Adapter       │   │    ClaudeSessionAdapter      │  │
│  │  (iterm2 pip package)  │   │  (~/.claude/projects/ JSONL) │  │
│  │  windows/tabs/colors   │   │  session list + resume IDs   │  │
│  └────────────────────────┘   └──────────────────────────────┘  │
│  ┌────────────────────────┐   ┌──────────────────────────────┐  │
│  │    HookReceiver        │   │    AgentLauncher             │  │
│  │  (HTTP endpoint or     │   │  (async_send_text to run     │  │
│  │   file-based IPC)      │   │   claude/codex in session)   │  │
│  └────────────────────────┘   └──────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
             │                               │
┌────────────▼───────────────┐  ┌────────────▼────────────────────┐
│      iTerm2 App             │  │    Claude Code Process           │
│  Window → Tab → Session     │  │    (subprocess in tab)          │
│  (macOS native UI)          │  │    hooks → HookReceiver         │
└─────────────────────────────┘  └─────────────────────────────────┘
```

### Component Responsibilities

| Component | Responsibility | Typical Implementation |
|-----------|----------------|------------------------|
| CLI Layer | Parse commands, validate args, print Rich output | Typer app with command groups |
| ProfileManager | CRUD for profiles (name, color, root path, projects) | Reads/writes ConfigManager, owns profile→window mapping |
| SessionManager | Launch, resume, track, clean up agent sessions | Holds ProcessRegistry, coordinates iTerm2Adapter + AgentLauncher |
| ProcessRegistry | In-memory map of `session_id → {pid, state, tab_id, project}` | Python dict, optionally persisted as JSON sidecar |
| ConfigManager | Load and save `~/.config/hq/config.yaml` with validation | Pydantic model + PyYAML, single source of truth |
| iTerm2Adapter | All calls to the `iterm2` pip package (windows, tabs, colors, tab names) | Async class wrapping iterm2 connection; runs as long-running daemon |
| ClaudeSessionAdapter | Read `~/.claude/projects/` JSONL files to list/resume sessions | File scanner, lite-reads head+tail of JSONL for metadata |
| HookReceiver | Receive Claude Code hook events (SessionStart, Stop, PermissionRequest, etc.) | HTTP server on localhost OR file-watch on a named pipe/file |
| AgentLauncher | Send text to iTerm2 session to start `claude` or `codex` subprocess | Wraps `session.async_send_text(cmd + "\r")` |

## Recommended Project Structure

```
hq/
├── __init__.py
├── __main__.py             # Entry point: python -m hq
├── cli/
│   ├── __init__.py
│   ├── app.py              # Typer root app, command group registration
│   ├── open.py             # `hq open [profile]` command
│   ├── launch.py           # `hq launch [project] [agent]` command
│   ├── sessions.py         # `hq sessions` list/resume commands
│   ├── status.py           # `hq status` overview command
│   └── inspect.py          # `hq inspect [project]` config dashboard
├── core/
│   ├── __init__.py
│   ├── config.py           # ConfigManager + Pydantic models (Profile, Project, HQConfig)
│   ├── session_manager.py  # SessionManager: launch, resume, terminate, cleanup
│   ├── profile_manager.py  # ProfileManager: profile CRUD, window assignment
│   └── process_registry.py # ProcessRegistry: pid/state/tab mapping in memory
├── adapters/
│   ├── __init__.py
│   ├── iterm2_adapter.py   # All iterm2 package calls (window, tab, color, title)
│   ├── claude_sessions.py  # Read ~/.claude/projects/ JSONL for session resume
│   ├── hook_receiver.py    # HTTP or file-based receiver for Claude Code hooks
│   └── agent_launcher.py   # Sends launch commands into iTerm2 sessions
├── models/
│   ├── __init__.py
│   ├── config.py           # Pydantic: HQConfig, Profile, ProjectEntry
│   └── session.py          # Pydantic: AgentSession, AgentState enum
└── daemon/
    ├── __init__.py
    └── hq_daemon.py        # Long-running iterm2.run_forever() script for
                            # status badge updates and hook-driven tab refresh
```

### Structure Rationale

- **cli/:** Each command is its own module. Typer subcommand groups keep the entry point thin.
- **core/:** Business logic with zero dependency on iterm2 package. Testable without iTerm2 running.
- **adapters/:** All I/O boundaries — iTerm2 API, filesystem reads, network (hook HTTP). Swappable for testing.
- **models/:** Pydantic models shared across layers. No logic, just types and validation.
- **daemon/:** The long-running `iterm2.run_forever()` script that maintains the websocket connection to iTerm2. Separate from CLI commands because it has a different lifecycle.

## Architectural Patterns

### Pattern 1: Daemon + CLI split (two-process model)

**What:** The iTerm2 Python API requires a persistent websocket connection (`iterm2.run_forever()`). CLI commands are short-lived. These two lifecycles must be separated.

**When to use:** Always — you cannot run `iterm2.run_until_complete()` inside a Typer command and expect it to be fast. The daemon holds the connection; CLI commands talk to the daemon via IPC (a local socket or state file).

**Trade-offs:** Slightly more complexity (daemon must be started). Benefit: CLI commands are instant; daemon handles async updates (tab titles, badge colors) reactively.

**Example:**
```python
# daemon/hq_daemon.py — runs as AutoLaunch script or via `hq daemon start`
import iterm2

async def main(connection):
    # Register hook endpoint, monitor session events
    async with iterm2.NewSessionMonitor(connection) as mon:
        while True:
            session_id = await mon.async_get()
            await update_tab_badge(connection, session_id)

iterm2.run_forever(main)
```

### Pattern 2: Adapter isolation for iTerm2

**What:** All calls to the `iterm2` package are wrapped in `iTerm2Adapter`. No other module imports `iterm2` directly.

**When to use:** Always for this project — separates testable business logic from macOS-specific terminal I/O.

**Trade-offs:** One extra abstraction layer. Benefit: core logic is unit-testable without a running iTerm2 instance; adapter can be mocked.

**Example:**
```python
# adapters/iterm2_adapter.py
class iTerm2Adapter:
    def __init__(self, connection):
        self._connection = connection

    async def create_window(self, profile_name: str) -> str:
        """Returns window_id."""
        window = await iterm2.Window.async_create(self._connection, profile=profile_name)
        return window.window_id

    async def set_tab_color(self, session_id: str, r: int, g: int, b: int) -> None:
        app = await iterm2.async_get_app(self._connection)
        session = app.get_session_by_id(session_id)
        change = iterm2.LocalWriteOnlyProfile()
        change.set_tab_color(iterm2.Color(r, g, b))
        change.set_use_tab_color(True)
        await session.async_set_profile_properties(change)
```

### Pattern 3: Hook-driven state machine for agent status

**What:** Agent state (working, waiting, idle, errored) comes from Claude Code hooks, not process introspection. The HookReceiver updates ProcessRegistry state; iTerm2Adapter reflects that state as tab title/badge.

**When to use:** Always for Claude Code agents — hooks are the only structured channel Claude Code provides for state changes.

**Trade-offs:** State is event-driven, not polled. Gaps exist if hooks miss (e.g. crash). Mitigation: combine with periodic process-existence check (`psutil`).

**Example state flow:**
```
Hook fires: SessionStart {session_id, cwd}
  → HookReceiver parses JSON from stdin
  → ProcessRegistry.update(session_id, state=WORKING, cwd=cwd)
  → iTerm2Adapter.set_tab_title(tab_id, "● working")

Hook fires: Stop {session_id}
  → ProcessRegistry.update(session_id, state=IDLE)
  → iTerm2Adapter.set_tab_title(tab_id, "○ idle")
```

## Data Flow

### Flow 1: `hq open personal` — Open a profile window

```
User: hq open personal
    ↓
CLI: open.py → ProfileManager.get_profile("personal")
    ↓
ProfileManager → ConfigManager.load() → Profile{color, root, projects}
    ↓
ProfileManager → iTerm2Adapter.create_window(profile_name)
    ↓
iTerm2Adapter → iterm2.Window.async_create(connection)
    ↓
iTerm2Adapter → iterm2.Window.set_tab_color(r, g, b)
    ↓
CLI: prints project list via Rich table
```

### Flow 2: `hq launch myproject claude` — Launch an agent

```
User: hq launch myproject claude
    ↓
CLI: launch.py → SessionManager.launch(project="myproject", agent="claude")
    ↓
SessionManager → ClaudeSessionAdapter.list_sessions(project_cwd)
    ↓               (reads ~/.claude/projects/-path-to-project/*.jsonl)
User prompted: [new session] or [resume: session from 2h ago]
    ↓
SessionManager → iTerm2Adapter.create_tab(window_id)  → new tab
    ↓
SessionManager → AgentLauncher.launch(session, cmd="claude", resume_id?)
    ↓               session.async_send_text("cd /path && claude\r")
    ↓               or: session.async_send_text("claude --resume <id>\r")
SessionManager → ProcessRegistry.register(session_id, tab_id, project, state=STARTING)
```

### Flow 3: Hook event — Agent state update

```
Claude Code fires hook: PostToolUse {session_id, cwd}
    ↓
HookReceiver (HTTP POST to localhost:PORT or reads named pipe)
    ↓
ProcessRegistry.update(session_id, state=WORKING)
    ↓
iTerm2Adapter.set_tab_title(tab_id, "● working — myproject")
    ↓
iTerm2Adapter.set_badge(session_id, "WORKING")  [optional]
```

### Flow 4: `hq status` — Overview dashboard

```
User: hq status
    ↓
CLI: status.py → SessionManager.get_all_sessions()
    ↓
SessionManager → ProcessRegistry.snapshot()
    ↓               → for each: verify pid still alive (psutil.pid_exists)
    ↓
CLI: Rich table → profile | project | agent | state | tab | since
```

### State Management

```
ProcessRegistry (in-memory dict + optional JSON sidecar)
    ↑ writes
HookReceiver (Claude Code hook events via HTTP/IPC)
AgentLauncher (on launch: registers new entry)
ProcessMonitor (on cleanup: removes terminated entries)
    ↓ reads
SessionManager (drives UI decisions)
iTerm2Adapter (drives tab title / color updates)
CLI commands (drives Rich output)
```

## Scaling Considerations

This is a single-user local tool. Scaling in the traditional sense does not apply. The relevant concerns are:

| Concern | Approach |
|---------|----------|
| Many concurrent agents (6–10) | ProcessRegistry is a dict — trivial. Tab refresh is async, non-blocking. |
| Daemon crash | CLI detects missing IPC socket and prompts `hq daemon start`. Or auto-restart via launchd plist. |
| iTerm2 restart | Sessions lose tab_id mapping. ProcessRegistry must re-associate via session window scan at daemon reconnect. |
| JSONL session files grow large | ClaudeSessionAdapter does lite-reads (head + tail) — does not parse full history. |

## Anti-Patterns

### Anti-Pattern 1: Importing iterm2 in business logic

**What people do:** Call `iterm2.Window.async_create()` directly inside `SessionManager` or CLI commands.

**Why it's wrong:** Makes the entire core untestable without a running iTerm2 process. Leaks macOS dependency into portable logic.

**Do this instead:** All `iterm2` calls go through `iTerm2Adapter`. Core modules receive the adapter via dependency injection. Tests pass a mock adapter.

### Anti-Pattern 2: Blocking the asyncio event loop in the daemon

**What people do:** Call synchronous file I/O, YAML parsing, or subprocess.run() inside the `iterm2.run_forever()` coroutine.

**Why it's wrong:** The iTerm2 daemon uses asyncio. Blocking calls freeze the event loop, causing iTerm2 API calls to queue up and timeout (default 5s timeout).

**Do this instead:** Use `asyncio.to_thread()` for file I/O in the daemon. Keep YAML parsing in the CLI (synchronous) path, not in the daemon event loop.

### Anti-Pattern 3: Using `iterm2.run_until_complete()` in CLI commands

**What people do:** Wrap every CLI command in its own `iterm2.run_until_complete()` to get an iTerm2 connection on demand.

**Why it's wrong:** Each call opens a new websocket connection to iTerm2, adds ~200–500ms latency per command, and state is not shared between invocations.

**Do this instead:** Run the daemon persistently. CLI commands talk to the daemon via a local Unix socket or shared state file. The daemon owns the single iTerm2 connection.

### Anti-Pattern 4: Relying on hooks alone for process liveness

**What people do:** Track agent state exclusively from hook events, assuming Stop means the process is gone.

**Why it's wrong:** Crashed agents do not fire Stop. The ProcessRegistry becomes stale.

**Do this instead:** Combine hook state events with periodic `psutil.pid_exists(pid)` checks. When a pid disappears without a Stop hook, mark state as CRASHED.

## Integration Points

### External Services

| Service | Integration Pattern | Notes |
|---------|---------------------|-------|
| iTerm2 app | `iterm2` pip package, websocket over localhost | Requires "Enable Python API server" in iTerm2 prefs. Async-only API. |
| Claude Code | Hooks via `~/.claude/settings.json` — HTTP type pointing to HookReceiver | HTTP hooks POST JSON to `http://localhost:PORT/hooks`. Daemon must bind port before agents launch. |
| Claude Code sessions | Filesystem reads of `~/.claude/projects/<encoded-cwd>/*.jsonl` | Lite-read pattern: scan first/last lines for session_id and timestamp. No SDK needed. |
| Codex / other agents | `async_send_text` only — no hook integration available | State tracking limited to process-existence checks for non-Claude agents. |

### Internal Boundaries

| Boundary | Communication | Notes |
|----------|---------------|-------|
| CLI ↔ Daemon | Unix socket or lockfile + state JSON | CLI is synchronous (Typer); daemon is async (iterm2 event loop). IPC bridges them. |
| HookReceiver ↔ ProcessRegistry | Direct method call (same process as daemon) | HookReceiver runs inside the daemon process; calls ProcessRegistry.update() synchronously. |
| ProcessRegistry ↔ iTerm2Adapter | Direct method call (same process) | Registry state changes trigger adapter calls for tab title/badge updates. |
| ConfigManager ↔ all | Read-only after startup; file-watched for live reload | Write operations (profile add/remove) go through ConfigManager only, never direct YAML edits from other modules. |

## Build Order (Phase Dependencies)

The components have clear dependency chains that dictate build order:

```
1. models/ + ConfigManager         ← no dependencies, foundation for everything
        ↓
2. iTerm2Adapter (basic)           ← depends on models; enables iTerm2 interaction
        ↓
3. CLI skeleton + ProfileManager   ← depends on ConfigManager + iTerm2Adapter
        ↓
4. ClaudeSessionAdapter            ← depends on models; filesystem reads, independent
        ↓
5. AgentLauncher + SessionManager  ← depends on iTerm2Adapter + ClaudeSessionAdapter
        ↓
6. HookReceiver + ProcessRegistry  ← depends on SessionManager; enables state tracking
        ↓
7. Status badges + tab titles      ← depends on all above; pure enhancement layer
        ↓
8. Daemon split + IPC              ← refactor from run_until_complete to run_forever
                                     defer until basic launch flow works synchronously
```

**Key insight:** Start with `iterm2.run_until_complete()` in early phases — it's simpler and sufficient for window/tab creation and command launching. Refactor to the daemon model (run_forever + IPC) only when reactive state updates (hook-driven badge changes) are needed. This avoids premature complexity.

## Sources

- [iTerm2 Python API — Introduction](https://iterm2.com/python-api/tutorial/index.html) — HIGH confidence
- [iTerm2 Python API — Hooks](https://iterm2.com/python-api/tutorial/hooks.html) — HIGH confidence
- [iTerm2 Python API — Lifecycle / Monitors](https://iterm2.com/python-api/lifecycle.html) — HIGH confidence
- [iTerm2 Python API — Session](https://iterm2.com/python-api/session.html) — HIGH confidence
- [iTerm2 Python API — Set Tab Color example](https://iterm2.com/python-api/examples/settabcolor.html) — HIGH confidence
- [iTerm2 Python API — RPCs](https://iterm2.com/python-api/tutorial/rpcs.html) — HIGH confidence
- [Claude Code Hooks Reference](https://code.claude.com/docs/en/hooks) — HIGH confidence
- [it2 CLI tool on GitHub (mkusaka/it2)](https://github.com/mkusaka/it2) — MEDIUM confidence (reference architecture)
- [Claude Code session JSONL storage pattern](https://deepwiki.com/daaain/claude-code-log) — MEDIUM confidence
- [Python Typer CLI best practices 2025](https://typer.tiangolo.com/tutorial/commands/) — HIGH confidence
- [Pydantic YAML config management](https://pypi.org/project/pydantic-yaml/) — MEDIUM confidence

---
*Architecture research for: iTerm2 CLI agent session manager (hq)*
*Researched: 2026-04-06*
