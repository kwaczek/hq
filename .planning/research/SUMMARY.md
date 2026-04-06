# Project Research Summary

**Project:** hq — iTerm2 session manager for AI coding agents
**Domain:** macOS-native Python CLI tool, iTerm2 Python API integration, AI agent orchestration
**Researched:** 2026-04-06
**Confidence:** HIGH

## Executive Summary

`hq` is a macOS-specific Python CLI tool that uses the iTerm2 Python API to manage windows, tabs, colors, and session lifecycle for AI coding agents (primarily Claude Code). This is a niche but well-defined category: several competitors exist (Canopy, herdr, agent-deck, Gastown), all solving the "running multiple agents simultaneously is chaotic" problem. The distinguishing bet for `hq` is being iTerm2-native — no separate GUI, no TUI overlay, no cross-platform abstraction — which simultaneously limits the audience and enables the deepest integration possible within that audience. The entire architecture is dictated by this choice.

The recommended approach is a layered Python project: a Typer CLI as the user-facing layer, adapter isolation for all iTerm2 API calls, a clean core with Pydantic-validated config, and a two-process model (CLI commands + a long-running daemon) for the reactive features (status badges, hook-driven tab titles). The iTerm2 Python API is async-native throughout, which means async discipline must be established at the foundation or it becomes a persistent maintenance burden. The most time-sensitive architectural decision is whether to start with `iterm2.run_until_complete()` (simpler, per-command) or `iterm2.run_forever()` (daemon, more powerful); research recommends starting simple and refactoring to the daemon model only when reactive status updates are needed.

The primary risks are: (1) the entire tool is dead if the user has not enabled iTerm2's Python API in preferences — precondition checking and a `hq doctor` command must be the first things built; (2) orphan agent processes if the cleanup model is not designed upfront; (3) Claude Code's JSONL session format has a linked-list structure across compaction events that naive "pick newest file" logic will get wrong in real usage; (4) async event loop blocking is a constant risk given the mix of file I/O, YAML parsing, and subprocess launching that must happen alongside iTerm2 API calls. Each of these has a known mitigation and must be addressed in the phase where it first appears.

## Key Findings

### Recommended Stack

The stack is almost entirely dictated by hard constraints: the `iterm2` pip package (2.14) is the only Python interface to iTerm2's native API and has no alternative. Python 3.10 is the effective floor driven by Typer 0.24 and PyObjC 12.1 alignment. Typer (0.24.1) is the right CLI choice over Click directly for a greenfield tool — it bundles Rich, uses type hints natively, and generates help text automatically. `ruamel.yaml` (0.19.1, not PyYAML) is mandatory for the config file: PyYAML strips comments on write, which destroys user customizations. Pydantic v2 validates the loaded YAML config against a typed schema before any feature code touches it.

**Core technologies:**
- `iterm2` 2.14: window/tab/color/session control — the only Python interface to iTerm2's API; async-native
- Typer 0.24.1: CLI argument parsing — type-hint-native, bundles Rich, less boilerplate than Click for greenfield
- `ruamel.yaml` 0.19.1: config file read/write — preserves user comments on round-trip (PyYAML does not)
- Pydantic v2 (>=2.8): config schema validation — catches malformed configs with clear errors on top of ruamel output
- `psutil` 7.2.2: process monitoring and cleanup — reliable cross-process monitoring; `psutil.Popen` wraps subprocess
- Rich 14.3.3: terminal output (tables, colors, interactive pickers) — bundled by Typer, used directly for UI
- `uv`: dependency management and packaging — the 2025 standard for Python projects; `uv sync` + `uv build`

**Critical version constraint:** Python >=3.10 is a hard floor (Typer 0.24 + PyObjC 12.1 both require it). Do not target 3.9.

### Expected Features

Research identified 9 table-stakes features (what users assume exist) and 7 differentiators. The full list is in FEATURES.md. The MVP is deliberately focused.

**Must have (table stakes) — v1:**
- Profile YAML config (name, root path, color) — foundation everything else builds on
- `hq open <profile>` opening a color-coded iTerm2 window — the core UX premise
- Project picker within a profile — lists registered projects interactively
- New vs resume session picker — lists recent Claude Code sessions with timestamps
- Launch agent in a named iTerm2 tab — the primary friction-reduction feature
- Multiple concurrent agents via multiple tabs — the stated use case
- Process cleanup on exit — orphan prevention; must be designed upfront

**Should have (competitive) — v1.x after validation:**
- Status badges on iTerm2 tab titles via Claude Code hook integration — "is it stuck?" is the #1 reported pain
- `hq status` cross-profile overview — needed once 4+ concurrent agents becomes the norm
- Config inspector (`hq inspect <project>`) — CLAUDE.md / hooks / MCP server viewer; no competitor has this

**Defer (v2+):**
- Cross-profile mission control — needs status system proven first
- Autopilot agent routing — explicitly out of scope per PROJECT.md
- Session persistence across terminal restarts — JSONL resume covers the real need
- Codex and other agent support — validate Claude Code workflow first

**Anti-features to avoid:** auto-discovery of projects (creates noise), onboarding wizard (power users skip it), cross-platform support (defeats the architectural premise), real-time token cost tracking (duplicates Claude Code's own `/cost` command), web UI (scope creep).

### Architecture Approach

The architecture follows four layers: CLI (Typer), Orchestrator (SessionManager + ProfileManager + ProcessRegistry), Adapters (iTerm2Adapter, ClaudeSessionAdapter, HookReceiver, AgentLauncher), and Models (Pydantic types). The critical pattern is adapter isolation: no module other than `iTerm2Adapter` imports the `iterm2` package, making all core logic testable without a running iTerm2 instance. The two-process model (CLI commands + persistent daemon) is the right long-term architecture but should be deferred: start with `iterm2.run_until_complete()` per command for phases 1-3, then refactor to `iterm2.run_forever()` daemon when reactive status badge updates require a persistent websocket.

**Major components:**
1. `ConfigManager` + Pydantic models — YAML load/validate/write; foundation with zero external dependencies
2. `iTerm2Adapter` — all `iterm2` package calls (windows, tabs, colors, tab names); adapter isolation boundary
3. `ProfileManager` — profile CRUD, window assignment; reads ConfigManager, drives iTerm2Adapter
4. `SessionManager` + `ProcessRegistry` — agent lifecycle (launch, resume, track, clean up); coordinates adapters
5. `ClaudeSessionAdapter` — reads `~/.claude/projects/` JSONL for session resume; filesystem-only, testable standalone
6. `HookReceiver` — receives Claude Code hook events (HTTP or file-based IPC); updates ProcessRegistry
7. `AgentLauncher` — sends `claude` or `codex` commands into iTerm2 sessions via `async_send_text`

**Build order enforced by dependencies:** models + ConfigManager first, then iTerm2Adapter, then CLI skeleton + ProfileManager, then ClaudeSessionAdapter, then AgentLauncher + SessionManager, then HookReceiver + ProcessRegistry, then status badges, then daemon refactor.

### Critical Pitfalls

1. **Silently swallowed async exceptions** — asyncio discards exceptions in unawaited tasks; the script appears to work while silently skipping operations. Wrap every async function body in `try/except`; create a `safe_task()` wrapper for all `asyncio.create_task()` calls. Address in the foundation phase before any feature code.

2. **Stale iTerm2 object references** — Window/Tab/Session objects are snapshots; they go invalid when the user closes a tab. Never store object references; always store session IDs and re-resolve via `app.get_session_by_id()` at each operation. Address in the foundation phase.

3. **Orphan agent processes on exit** — Claude Code subprocesses survive `hq` crashes without explicit cleanup. Use `shell=False` with psutil for process tree termination; register `atexit` and signal handlers; write PIDs to a state file for cleanup-on-next-start. Must be designed upfront in the agent launch phase.

4. **iTerm2 Python API requires manual permission grant** — "Enable Python API" is off by default in iTerm2 preferences; first-run failure is silent. Build `hq doctor` as the very first feature to surface clear actionable errors before any other command is attempted.

5. **JSONL compaction breaks naive session resume** — Claude Code creates linked JSONL files across compaction events; picking the newest file gives the wrong resume point. Follow `parentUuid` chains to find the conversation head; deduplicate entries by UUID. This works in testing on short sessions but breaks on real long-running agents.

6. **Hook stdout injected into Claude's context** — anything written to stdout in a hook becomes visible to Claude. All hook logging goes to stderr or a log file, never stdout. Enforce as a code review rule before shipping hooks.

7. **YAML config corruption from concurrent writes** — multiple `hq` invocations racing on config writes can corrupt the YAML file. Write to temp file then `os.replace()` (atomic rename); add `filelock` around all config reads and writes; keep `config.yaml.bak`.

## Implications for Roadmap

Based on research, the architecture's build-order dependency chain is the primary driver of phase structure. Eight phases are suggested.

### Phase 1: Foundation and Preconditions

**Rationale:** The entire tool is inoperable if iTerm2's Python API is not enabled. This must be detected and surfaced before any feature code runs. Simultaneously, the async error handling conventions must be established here — retrofitting them is painful. These two concerns have no dependencies themselves and enable everything else.

**Delivers:** `hq doctor` command verifying iTerm2 is running with API enabled; `safe_task()` async error wrapper; project scaffolding with `pyproject.toml`, `uv`, `hatchling`; async connection bootstrap.

**Addresses:** Table-stakes prerequisite (precondition checking); FEATURES.md: iTerm2-native architecture.

**Avoids:** Pitfall 4 (silent 401 errors on first run); Pitfall 1 (swallowed async exceptions from the start).

**Research flag:** Standard patterns — well-documented iTerm2 API auth model and asyncio error handling.

### Phase 2: Config Management

**Rationale:** Config is the foundation everything else reads. Profile data, project paths, and colors all live here. Getting atomic writes and Pydantic validation right before any other code touches the config prevents corruption downstream.

**Delivers:** `~/.config/hq/config.yaml` with `ruamel.yaml` load/write; Pydantic `HQConfig`, `Profile`, `ProjectEntry` models; atomic write with `filelock`; `config.yaml.bak` recovery; `hq config` subcommands (add/remove/list profiles).

**Uses:** `ruamel.yaml` 0.19.1, Pydantic v2, `filelock`, `xdg-base-dirs`.

**Avoids:** Pitfall 7 (YAML config corruption from concurrent writes).

**Research flag:** Standard patterns — well-documented Pydantic + ruamel.yaml combination.

### Phase 3: iTerm2 Window and Profile Management

**Rationale:** The first user-visible feature is opening a color-coded window for a profile. This phase implements the iTerm2Adapter isolation boundary — all iterm2 package calls are wrapped here, making everything above it testable. Uses `run_until_complete()` (simpler); daemon refactor deferred.

**Delivers:** `iTerm2Adapter` with window creation and tab color setting; `ProfileManager` CRUD; `hq open <profile>` command displaying a Rich project list; color-coded window tint per profile.

**Implements:** iTerm2Adapter component; ProfileManager component.

**Avoids:** Pitfall 2 (stale session/tab references — store IDs, re-resolve objects).

**Research flag:** Standard patterns — iTerm2 Python API tab color example is documented and confirmed working.

### Phase 4: Claude Code Session Discovery

**Rationale:** The session resume picker requires parsing `~/.claude/projects/` JSONL. This is filesystem-only (no iTerm2 needed) and has its own complexity (JSONL compaction chain). Building and testing it standalone before wiring it into the launch flow prevents the compaction bug from appearing only in production.

**Delivers:** `ClaudeSessionAdapter` reading JSONL session files; `parentUuid` chain following for post-compaction sessions; session list with timestamps and last-message snippets; `hq sessions <project>` command.

**Uses:** `pathlib`, `asyncio.to_thread()` for non-blocking file reads.

**Avoids:** Pitfall 8 (JSONL compaction breaks naive session resume — this phase is where to get it right).

**Research flag:** Needs research-phase attention — JSONL compaction chain format is documented in community sources only (MEDIUM confidence). Validate the `parentUuid` / `compact_boundary` structure against real Claude Code session files before coding.

### Phase 5: Agent Launch and Process Lifecycle

**Rationale:** Core product functionality — launching an agent in a tab with a new or resumed session. Process cleanup must be designed in this phase; retrofitting it later is the primary debt risk identified in research.

**Delivers:** `AgentLauncher` (`async_send_text` into iTerm2 session); `SessionManager` coordinating iTerm2Adapter + ClaudeSessionAdapter; `ProcessRegistry` in-memory PID/state map; new-vs-resume interactive picker; `hq launch <project> [agent]` command; `atexit` + signal handler cleanup; PID state file for orphan detection on next startup.

**Uses:** `psutil.Popen`, `asyncio.create_subprocess_exec()` (never `subprocess.run()` in async path).

**Avoids:** Pitfall 3 (orphan agents — `shell=False` + psutil process tree termination designed upfront); Pitfall 5 (blocking calls in async path).

**Research flag:** Standard patterns for subprocess management; psutil process tree cleanup is well-documented.

### Phase 6: Hook Integration and Status Tracking

**Rationale:** Status badges ("is it stuck?") are the top-rated differentiator. They require Claude Code hooks firing events to a receiver process. This phase adds `HookReceiver` and the stdout/stderr discipline around hooks. The daemon model is introduced here because the status badge updates require a persistent iTerm2 connection.

**Delivers:** `HookReceiver` HTTP server on localhost receiving Claude Code hook events; `ProcessRegistry` state machine (WORKING / IDLE / WAITING / CRASHED); tab title updates via `iTerm2Adapter.set_tab_title()`; daemon refactor from `run_until_complete()` to `run_forever()` + Unix socket IPC for CLI-to-daemon communication; Claude Code `settings.json` integration.

**Avoids:** Pitfall 6 (hook stdout polluting Claude's context — stderr-only logging enforced); combining hook events with psutil liveness checks for crash detection.

**Research flag:** Needs research-phase attention — Claude Code HTTP hook payload format and exit-code semantics (exit 2 blocks, exit 1 does not) warrant a spike against a real running agent before building HookReceiver. The daemon + Unix socket IPC pattern should be designed explicitly before implementation.

### Phase 7: Status Overview and Config Inspector

**Rationale:** Once multiple concurrent agents are running with status tracking in place, two additive features become high-value: a cross-project status overview and a CLAUDE.md config inspector. Both read existing data sources; neither requires new infrastructure.

**Delivers:** `hq status` command (Rich table: profile / project / agent / state / tab / since, with psutil liveness verification); `hq inspect <project>` command (CLAUDE.md content, hooks config, MCP servers, loaded skills from `.claude/` directory).

**Implements:** The config inspector differentiator — no competitor has this.

**Research flag:** Standard patterns — filesystem reads with Rich table output.

### Phase 8: Polish, Distribution, and hq doctor Expansion

**Rationale:** Once the full feature set is working, focus shifts to distribution (pip-installable via hatchling) and reliability hardening (expanded precondition checks, backup/recovery, UX edge cases from PITFALLS.md).

**Delivers:** `pyproject.toml` entry point for `hq` command; `pip install hq` or Homebrew distribution path; expanded `hq doctor` covering all preconditions; `hq cleanup` command for manual orphan reaping; UX polish from the UX pitfalls list (immediate feedback on launch, confirmation before kill, color verification).

**Research flag:** Standard patterns — hatchling build backend and PyPI distribution are well-documented.

### Phase Ordering Rationale

- Phases 1-2 (Foundation + Config) have no inter-dependencies and are prerequisites for all later phases.
- Phase 3 (Window Management) establishes the iTerm2Adapter isolation pattern that all subsequent phases follow.
- Phase 4 (Session Discovery) is intentionally decoupled from Phase 3 — it needs no iTerm2 at all, can be tested standalone, and its JSONL complexity warrants focused attention before it is wired into the launch flow.
- Phase 5 (Agent Launch) is the first phase that combines all prior components into the primary user workflow.
- Phase 6 (Hooks + Daemon) is deferred until after the core launch flow works — the daemon refactor adds complexity and should not be in the critical path for the MVP.
- Phases 7-8 are purely additive enhancements with no blocking dependencies.

### Research Flags

Phases needing deeper research during planning:

- **Phase 4 (Session Discovery):** The JSONL compaction chain format (`parentUuid`, `compact_boundary`) is documented only in community blog posts (MEDIUM confidence). Read actual session files from `~/.claude/projects/` and trace the compaction chain structure before coding the adapter.
- **Phase 6 (Hook Integration + Daemon):** Claude Code HTTP hook payload format and exit-code semantics need a spike against a real running agent. The daemon + Unix socket IPC pattern should be designed explicitly (architecture diagram) before implementation.

Phases with standard patterns (research-phase optional):

- **Phase 1 (Foundation):** iTerm2 API auth model and asyncio error handling are well-documented in official sources.
- **Phase 2 (Config):** Pydantic v2 + ruamel.yaml + filelock is a standard combination with HIGH-confidence documentation.
- **Phase 3 (Window Management):** iTerm2 tab color API is confirmed working with an official code example.
- **Phase 5 (Agent Launch):** psutil subprocess management patterns are thoroughly documented.
- **Phases 7-8:** Additive features reading existing data; no novel integration patterns.

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | All versions verified against PyPI and official docs. `iterm2` 2.14 confirmed released 2026-02-26. Python 3.10 floor hard-verified from Typer + PyObjC constraints. |
| Features | HIGH | Multiple competitor tools analyzed directly. Claude Code hooks event list verified from official docs. Feature prioritization backed by user pain-point analysis across 4+ sources. |
| Architecture | HIGH (iTerm2 patterns), MEDIUM (component boundaries) | iTerm2 API patterns confirmed from official docs and working examples. Component boundary recommendations are well-reasoned but untested against the actual project complexity. |
| Pitfalls | HIGH (iTerm2 API, subprocess), MEDIUM (JSONL format) | iTerm2 API pitfalls sourced from official troubleshooting docs and real GitHub issues. JSONL compaction structure sourced from community blog (single source — warrants validation). |

**Overall confidence:** HIGH

### Gaps to Address

- **JSONL compaction chain structure:** Only one community source describes the `parentUuid` / `compact_boundary` format. Before building `ClaudeSessionAdapter`, inspect real `~/.claude/projects/` files from a project with at least one compaction event to confirm the linked-list structure.
- **Claude Code HTTP hook payload format:** The exact JSON schema for each hook event type (SessionStart, Stop, PermissionRequest, PostToolUse) should be verified against a live Claude Code instance before building `HookReceiver`. The hooks reference docs describe events but the exact payload field names should be confirmed.
- **Daemon + CLI IPC pattern:** The Unix socket approach for CLI-to-daemon communication is the right call but the exact protocol (synchronous request/response vs fire-and-forget state file) has not been fully designed. This should be decided explicitly before Phase 6 begins.
- **`hq` invocation context requirement:** `hq` must be invoked from within iTerm2 (not from a VS Code integrated terminal or other shell) for the websocket to connect. The UX for detecting and communicating this to users needs design.

## Sources

### Primary (HIGH confidence)

- iTerm2 Python API docs (iterm2.com/python-api/) — Window, Tab, Session, Color classes; async patterns; permission model
- iTerm2 Python API — Set Tab Color example — `LocalWriteOnlyProfile` + `iterm2.Color` pattern confirmed
- iTerm2 Python API — Launch and Run example — `iterm2.Window.async_create`, PyObjC NSWorkspace confirmed
- Claude Code Hooks Reference (code.claude.com/docs/en/hooks) — 27 hook events verified; exit code semantics
- iterm2 on PyPI (2.14) — version confirmed released 2026-02-26
- Typer on PyPI (0.24.1) — Python >=3.10 confirmed released 2026-02-21
- ruamel.yaml on PyPI (0.19.1) — Python >=3.9 confirmed
- psutil on PyPI (7.2.2) — macOS process tree management confirmed released 2026-01-28
- PyObjC on PyPI (12.1) — Python >=3.10 confirmed released 2025-11-14
- Python Packaging User Guide — pyproject.toml + hatchling pattern

### Secondary (MEDIUM confidence)

- Canopy (The-Banana-Standard/canopy) — direct competitor analysis: workspace grouping, session resume patterns
- agent-deck (asheshgoplani/agent-deck) — direct competitor: MCP pooling, real-time status detection
- herdr (lib.rs/crates/herdr) — competitor: pattern-matching agent state, pane-based workspace
- Gastown (gastownhall/gastown) — competitor: orchestration-heavy, git-backed, 20-30 agent scale
- cc-sessions (chronologos/cc-sessions) on GitHub — JSONL session parsing pattern reference
- Nimbalyst blog: Best session managers for Claude Code and Codex — user expectation analysis
- dasroot.net: CLI Tools 2025 — Typer vs Click comparison (corroborated by PyPI stats)

### Tertiary (MEDIUM-LOW confidence, needs validation)

- Claude Code session JSONL compaction format (blog.fsck.com/releases/2026/02/22/claude-code-session-continuation/) — `parentUuid` chain structure; needs validation against real session files
- Claude Code issue #29036 (config corruption race condition) — real-world concurrent write failure; confirms filelock requirement
- Claude Code issue #4809 (PostToolUse exit code 1 behavior) — exit code semantics validation

---
*Research completed: 2026-04-06*
*Ready for roadmap: yes*
