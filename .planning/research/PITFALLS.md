# Pitfalls Research

**Domain:** iTerm2 Python API CLI session manager for AI coding agents
**Researched:** 2026-04-06
**Confidence:** MEDIUM-HIGH (iTerm2 API pitfalls HIGH from official docs; Claude Code hooks HIGH from official docs; subprocess/process management HIGH from Python docs; agent state tracking MEDIUM from community sources)

---

## Critical Pitfalls

### Pitfall 1: Silently Swallowed Exceptions in Async Tasks

**What goes wrong:**
The iTerm2 Python API is entirely async. Python silently discards exceptions raised inside asyncio tasks that are not explicitly awaited and wrapped in try/except. A tab creation fails, a color setting throws, an RPC registration errors — and the script continues running without any indication of failure. The tool appears to work but silently skips operations.

**Why it happens:**
asyncio's design: unawaited coroutines and unhandled task exceptions produce no output by default. Developers familiar with synchronous Python expect exceptions to propagate; they do not in async contexts unless you explicitly catch them.

**How to avoid:**
Wrap every `async` function body in a top-level `try/except Exception`. Never fire-and-forget `asyncio.create_task()` without attaching a `.add_done_callback()` that checks for exceptions. Test failure paths explicitly — iTerm2 not running, permission denied, stale session ID.

**Warning signs:**
- Script "runs fine" but tabs, colors, or titles are not applied
- No error output despite expected failures
- Intermittent behavior that cannot be reproduced

**Phase to address:**
Foundation / iTerm2 integration phase. Establish async error handling conventions before any feature code is written. A wrapper utility like `safe_task()` should be created once and used everywhere.

---

### Pitfall 2: Stale Session and Tab References

**What goes wrong:**
The iTerm2 Python API returns Window, Tab, and Session objects. These objects are snapshots — they do not update when the user closes a tab, kills a session, or iTerm2 redraws. Any operation on a stale reference raises an exception (often silently, see Pitfall 1). For a session manager that tracks agent sessions across time, cached references become invalid constantly.

**Why it happens:**
Developers store the `session` object returned at creation time and use it later. The object's session ID becomes invalid once the user closes the tab or the agent process exits. The API provides no "is this still valid?" check.

**How to avoid:**
Never store iTerm2 object references beyond the immediate call that created them. Instead, store session IDs (strings) and re-resolve them via `app.async_get_app()` at each operation. Use `get_session_by_id()` and handle `None` returns. Use optional references (the `?` suffix in RPC contexts) for properties that may not exist.

**Warning signs:**
- Operations silently fail on sessions that have been open for more than a few seconds
- Works on first run, fails on second
- Errors mentioning invalid session or tab IDs

**Phase to address:**
Foundation / iTerm2 integration phase. Define a `resolve_session(session_id)` helper that always fetches fresh objects rather than relying on stored references.

---

### Pitfall 3: Orphan Agent Processes on Exit

**What goes wrong:**
The tool launches Claude Code (or other CLI agents) as subprocesses. When `hq` exits or crashes — or when the user force-quits iTerm2 — child processes become orphaned. They continue running, consuming API quota, burning context, and potentially writing to disk. The user has no visibility and no way to clean them up without manual `ps aux | grep`.

**Why it happens:**
`subprocess.Popen` with `shell=True` creates an intermediate shell; killing the Python process kills the shell, not the actual agent command. Without process groups or explicit cleanup, subprocesses outlive their parent by design on Unix.

**How to avoid:**
Use `subprocess.Popen` with `shell=False` and track process group IDs. Use `psutil` to walk the process tree and terminate child groups. Register `atexit` handlers and `signal.signal(signal.SIGTERM, cleanup)` and `signal.signal(signal.SIGINT, cleanup)`. Store PIDs in a runtime state file so cleanup can happen on next startup too (detect orphans from previous run).

**Warning signs:**
- `ps aux | grep claude` shows processes after `hq` exits
- API costs accumulate between sessions
- iTerm2 tabs close but agents keep writing to disk

**Phase to address:**
Agent launch phase. Process lifecycle management must be designed upfront — retrofitting cleanup onto an existing subprocess model is painful. Use `psutil` from the start.

---

### Pitfall 4: iTerm2 Python API Requires Manual Permission Grant

**What goes wrong:**
Running a Python script that uses the `iterm2` pip package from outside iTerm2's own script runner requires an explicit macOS Automation permission grant AND iTerm2's "Enable Python API" must be enabled. On first run, the user sees a permission dialog. On subsequent runs without the dialog, a 401 error is silently raised. If the user denies permission once, the script fails with no clear error message.

**Why it happens:**
The iTerm2 Python API communicates over a local WebSocket with cookie-based authentication. The cookie is obtained via AppleScript, which requires the calling process to have macOS Automation permission for iTerm2. This is a macOS security model requirement, not a bug.

**How to avoid:**
Detect 401 / connection refused at startup and surface a clear, actionable error: "iTerm2 Python API is not enabled. Go to iTerm2 > Preferences > General > Magic > Enable Python API server." Add a `hq doctor` command that checks all preconditions (iTerm2 running, API enabled, Python runtime installed) before first use.

**Warning signs:**
- Script silently does nothing on first run
- No tab or window is created despite successful-looking output
- 401 errors in the iTerm2 Script Console

**Phase to address:**
Foundation phase — precondition checking must be the first thing implemented. Never assume the API is available.

---

### Pitfall 5: Blocking Calls Freeze the Entire iTerm2 Integration

**What goes wrong:**
The iTerm2 Python API runs on asyncio. Any blocking operation inside the async event loop — reading YAML config with blocking I/O, parsing JSONL files synchronously, calling `subprocess.run()` (blocking), even `time.sleep()` — freezes the entire connection to iTerm2. During the freeze, no API calls complete, no events fire, and iTerm2 may time out the script connection.

**Why it happens:**
asyncio runs on a single thread. A blocking call occupies that thread and starves all pending coroutines. Developers who are not asyncio-native mix synchronous code into async functions without realizing the consequence.

**How to avoid:**
Use `asyncio.to_thread()` for any file I/O, JSONL parsing, or subprocess launching. Never call `subprocess.run()` inside a coroutine — use `asyncio.create_subprocess_exec()` instead. For config reads, use `aiofiles` or offload to a thread. Profile startup time; any operation over 50ms in the async path is a red flag.

**Warning signs:**
- iTerm2 operations feel sluggish or time out with large configs
- Script connection drops after performing file operations
- Tab creation works in isolation but fails when combined with session loading

**Phase to address:**
Foundation phase (establish async discipline) and session loading phase (JSONL parsing must be offloaded).

---

### Pitfall 6: Claude Code Hook Stdout Injected Into Agent Context

**What goes wrong:**
`SessionStart` and `UserPromptSubmit` hook stdout is injected directly into Claude's visible context. If `hq` writes status information to stdout inside a hook (e.g., to update a status badge), that text becomes part of Claude's conversation context. Claude will read it, respond to it, and potentially act on it — polluting the agent's working context with session manager internals.

**Why it happens:**
Hooks use stdout for two purposes: JSON output for Claude Code to parse, and context injection for specific events. Developers write logging or status output to stdout assuming it is invisible to the agent.

**How to avoid:**
Never write anything to stdout in hooks that is not intentional JSON for Claude Code. All logging, debugging, and status writes go to stderr or to a dedicated log file. Validate hook output by running hooks manually and inspecting stdout with `| cat`.

**Warning signs:**
- Claude references session manager state or file paths unexpectedly
- Agent responses change character when `hq` hooks are active
- Claude asks about or tries to modify `hq` config files

**Phase to address:**
Hooks integration phase. Establish stdout/stderr discipline as a code review rule before shipping any hooks.

---

### Pitfall 7: YAML Config File Corruption from Concurrent Writes

**What goes wrong:**
Multiple `hq` invocations running concurrently (launching agents in different tabs, updating session state from hooks simultaneously) can race on reads and writes to `~/.config/hq/config.yaml`. A partial write produces invalid YAML that fails to parse, losing all registered profiles and projects.

**Why it happens:**
YAML write is not atomic. The typical pattern of `open(path, 'w')` followed by `yaml.dump()` is a multi-step operation that can be interrupted mid-write, leaving a truncated or partially-overwritten file. Real-world example: Claude Code itself has a documented bug (issue #29036) where concurrent sessions corrupt `.claude.json` via this exact mechanism.

**How to avoid:**
Write to a temp file first, then `os.replace()` (atomic rename on POSIX). Use `filelock` for a process-level lock around all config reads and writes. Keep a `config.yaml.bak` that is always the last known-good state. At startup, if config parse fails, attempt to restore from backup.

**Warning signs:**
- Config parse errors after concurrent operations
- Profiles disappear after running multiple `hq` commands simultaneously
- YAML file contains truncated content

**Phase to address:**
Config management phase. Atomic write + lock must be implemented before any multi-session workflow.

---

### Pitfall 8: Session Resume Breaks on JSONL Compaction and Continuation Files

**What goes wrong:**
Claude Code creates a new JSONL session file when a conversation is compacted. The old file ends; the new file begins with a `compact_boundary` record and a `parentUuid` pointer. If `hq` lists sessions by scanning `~/.claude/projects/` and picking the most-recent file, it presents the wrong file to resume — either a pre-compaction snapshot or a dangling continuation. The user resumes the wrong session point.

**Why it happens:**
The JSONL format is a linked list across multiple files, not a single file per conversation. Simple "pick newest file" logic misses this structure. Additionally, duplicate message entries appear when `--input-format stream-json` is used, causing incorrect session length or last-message calculations.

**How to avoid:**
Follow `parentUuid` chains when building session lists. Identify the "head" of a conversation by finding the file whose `compact_boundary` is not referenced as a parent by any other file. Deduplicate entries by message UUID before displaying session summaries. Test specifically with compacted sessions and multi-turn conversations.

**Warning signs:**
- Resume shows truncated conversations
- Session timestamps appear older than expected
- The same message appears multiple times in session preview

**Phase to address:**
Session resume phase. Invest time here — naive file scanning will appear to work in testing but fail on real long-running agent sessions.

---

## Technical Debt Patterns

| Shortcut | Immediate Benefit | Long-term Cost | When Acceptable |
|----------|-------------------|----------------|-----------------|
| Store iTerm2 object references (Window/Tab/Session) instead of IDs | Simpler code, fewer API calls | Stale references cause silent failures; hard to debug | Never — always re-resolve by ID |
| `subprocess.run()` inside async functions | Less code, synchronous simplicity | Freezes iTerm2 connection; timeouts under load | Never in async context |
| Read/write config without a file lock | No dependency on filelock | Race conditions corrupt config under concurrent use | Never if multiple processes can run |
| Assume iTerm2 API is always available | Skip error handling boilerplate | 401 errors silently break all operations for new users | Never — first-run UX depends on this |
| Write session status to stdout in hooks | Easy debugging | Text injected into Claude's context; agent behavior changes | Never in production hooks |
| Parse JSONL sessions by newest file timestamp | Fast to implement | Breaks with compacted sessions; shows wrong resume point | MVP only if compaction is explicitly out of scope |
| Poll JSONL files on a timer for agent state | No IPC complexity | Introduces latency in status updates; wastes I/O | Only if hooks-based approach proves unreliable |

---

## Integration Gotchas

| Integration | Common Mistake | Correct Approach |
|-------------|----------------|------------------|
| iTerm2 Python API | Calling `iterm2.run_until_complete()` for a long-lived session manager | Use `iterm2.run_forever()` for daemon-style scripts that need to stay connected |
| iTerm2 Python API | Using escape sequences (`\033]50;SetProfile=...`) for color changes | Use the Python API's `async_set_color_preset()` on the Session object — escape sequences broke in iTerm2 3.0+ |
| Claude Code hooks | Using exit code 1 expecting it to block tool calls | Only exit code 2 blocks; exit 1 is non-blocking and continues execution |
| Claude Code hooks | Returning JSON output with exit code 2 | Claude Code discards stdout on exit 2; only stderr is read as the error message |
| Claude Code JSONL | Reading session files while Claude Code is actively writing | Claude Code appends to JSONL live; use append-safe reads (line-by-line), never load the whole file at once |
| subprocess / agent launch | Using `shell=True` with process tree cleanup | `shell=True` makes kill unreliable; use `shell=False` with explicit args list and `psutil` for tree termination |
| iTerm2 API permission | Running `hq` from a non-iTerm2 terminal (e.g., VS Code integrated terminal) | The websocket connection will be refused or unauthorized; `hq` must be invoked from within iTerm2 or use `it2run` |

---

## Performance Traps

| Trap | Symptoms | Prevention | When It Breaks |
|------|----------|------------|----------------|
| Parsing all JSONL session files at startup | Slow `hq open` as project count grows | Parse only the last N lines of each file; cache session summaries with modification time check | At ~50 projects with large session histories |
| Re-fetching the full `iterm2.app` object on every operation | Sluggish tab/window operations under heavy use | Cache `app` reference within a single command invocation; re-fetch only after connection reset | Under concurrent operations |
| Polling process status via `psutil` in a tight loop for all agents | CPU spike while monitoring 6+ agents | Poll at 2-5s intervals in a background thread, not continuously | At 3+ concurrent agents with tight poll loops |
| Loading all project configs for the dashboard on every open | Config inspector becomes slow with complex projects | Lazy-load per-project config only when that project is selected | At 10+ projects with large config trees |

---

## Security Mistakes

| Mistake | Risk | Prevention |
|---------|------|------------|
| Storing Claude API keys or tokens in `~/.config/hq/config.yaml` | Keys in plaintext, leaked in backups, visible in config inspector | Never store credentials in config; reference environment variable names only, not values |
| Executing project paths from config as shell commands without validation | Path traversal if config is tampered with; arbitrary code execution | Validate all paths from config are under the registered profile root; use `pathlib.Path.resolve()` and check prefix |
| Writing agent stdout/stderr to a shared log file | One agent's output overwrites or pollutes another's | Use per-session log files named by session ID; never share a single log path across concurrent agents |
| Trusting JSONL session data as safe input without validation | Malformed JSONL crashes the session lister with unhandled exceptions | Always wrap JSONL parsing in try/except per line; skip and warn on invalid lines |

---

## UX Pitfalls

| Pitfall | User Impact | Better Approach |
|---------|-------------|-----------------|
| Showing raw session IDs (UUID strings) in resume list | User cannot identify which session was which work | Show: project name + timestamp + last Claude message snippet (first 80 chars) |
| Launching agent with no feedback until the tab is ready | Feels broken; user types again or runs command twice | Show "Opening tab for project-name..." immediately; update once iTerm2 confirms |
| Silent failure when iTerm2 is not running | User sees nothing; `hq open` exits with no output | Check iTerm2 is running as the first step; print a clear message with instructions |
| Mixing "new session" and "resume" in the same picker with no visual distinction | User accidentally resumes when they wanted fresh context | Separate into two distinct flows with explicit new vs resume selection |
| Applying window tint color to the wrong window | Colors bleed across profiles; mental model breaks | Verify window ID after creation before applying tint; do not assume the last-created window is the right one |
| No confirmation before killing an active agent | User loses in-progress work | Detect running (non-idle) agent status and prompt before `hq kill` |

---

## "Looks Done But Isn't" Checklist

- [ ] **Tab creation:** The tab exists in iTerm2 — verify the agent process actually launched inside it, not just that the tab was created
- [ ] **Color tinting:** The window shows the correct color — verify by re-reading the color back from the session profile, not just trusting the set call succeeded
- [ ] **Session resume:** The "resume" option shows the correct last session — test specifically after a compaction event, not just a fresh short session
- [ ] **Process cleanup on exit:** `hq` exits cleanly — verify with `ps aux | grep claude` that no agent processes remain after `hq` shutdown
- [ ] **Hook-based status tracking:** Status badge updates — verify the hook fires for all event types (SessionStart, Stop, PermissionRequest) not just the first one tested
- [ ] **Config save:** Profile added successfully — verify the YAML file is valid parseable YAML after the write, not just that no exception was raised
- [ ] **Orphan detection on startup:** Previous-run orphan agents are detected — test by killing `hq` with SIGKILL (not graceful) and then re-running

---

## Recovery Strategies

| Pitfall | Recovery Cost | Recovery Steps |
|---------|---------------|----------------|
| Config file corruption | MEDIUM | Restore from `config.yaml.bak`; if absent, user must re-register profiles manually — data loss |
| Orphan agent processes | LOW | `ps aux | grep claude` plus kill by PID; add `hq cleanup` command for user-triggered orphan reaping |
| Stale iTerm2 references causing silent failures | LOW | Restart `hq` session; all references re-resolved on next command invocation |
| Permission denied (401) from iTerm2 API | LOW | Guide user to iTerm2 Preferences > General > Magic > Permissions; `hq doctor` output handles this |
| AsyncIO event loop freeze (blocking call) | HIGH | Requires code fix and redeployment; workaround is to kill and restart `hq` |
| Wrong session resumed (JSONL chain issue) | MEDIUM | User manually identifies correct session file in `~/.claude/projects/`; `hq` shows raw session ID as fallback |

---

## Pitfall-to-Phase Mapping

| Pitfall | Prevention Phase | Verification |
|---------|------------------|--------------|
| Silently swallowed async exceptions | Foundation / iTerm2 integration | Run deliberately broken API calls; confirm errors surface visibly |
| Stale session/tab references | Foundation / iTerm2 integration | Close a tab mid-operation; confirm graceful error, not silent failure |
| Orphan agent processes | Agent launch | Kill `hq` with SIGKILL; confirm `ps aux | grep claude` is clean afterward |
| iTerm2 API permission requirement | Foundation (first thing) | Run on a machine with API disabled; confirm clear error message shown |
| Blocking calls freezing event loop | Foundation | Profile startup plus session load paths; nothing over 50ms in the async path |
| Hook stdout polluting Claude context | Hooks integration | Run with hooks active; inspect what Claude sees in context |
| YAML config corruption | Config management | Run two `hq` processes simultaneously writing config; config remains valid YAML |
| JSONL session resume on compacted sessions | Session resume | Test resume after a compacted long session; confirm correct head file is selected |

---

## Sources

- [iTerm2 Python API Troubleshooting](https://iterm2.com/python-api/tutorial/troubleshooting.html) — official
- [iTerm2 Python API Security Model](https://iterm2.com/python-api-auth.html) — official
- [iTerm2 Connection API](https://iterm2.com/python-api/connection.html) — official
- [iTerm2 Python API General Feedback Issue #8224](https://gitlab.com/gnachman/iterm2/-/issues/8224) — community issue tracker
- [Claude Code Hooks Reference](https://code.claude.com/docs/en/hooks) — official
- [SessionStart Hooks Not Working Issue #10373](https://github.com/anthropics/claude-code/issues/10373) — Claude Code issue tracker
- [PostToolUse Hook Exit Code 1 Blocks Execution Issue #4809](https://github.com/anthropics/claude-code/issues/4809) — Claude Code issue tracker
- [Claude Code Session JSONL Format](https://blog.fsck.com/releases/2026/02/22/claude-code-session-continuation/) — community blog
- [Duplicate Entries in JSONL Issue #5034](https://github.com/anthropics/claude-code/issues/5034) — Claude Code issue tracker
- [Orphan Processes with shell=True](https://sqlpey.com/python/top-10-effective-techniques-to-terminate-a-python-subprocess-launched-with-shell-true/) — technical reference
- [Python Signal Handling](https://docs.python.org/3/library/signal.html) — official Python docs
- [psutil Documentation](https://psutil.readthedocs.io/) — official
- [Race Condition Config Corruption Claude Code Issue #29036](https://github.com/anthropics/claude-code/issues/29036) — real-world example

---
*Pitfalls research for: iTerm2 CLI agent session manager (hq)*
*Researched: 2026-04-06*
