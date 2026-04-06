# Feature Research

**Domain:** Terminal session management / AI coding agent orchestration CLI
**Researched:** 2026-04-06
**Confidence:** HIGH (multiple verified sources, active competitor analysis)

---

## Feature Landscape

### Table Stakes (Users Expect These)

Features users assume exist. Missing these = product feels incomplete.

| Feature | Why Expected | Complexity | Notes |
|---------|--------------|------------|-------|
| Session resume (new vs resume picker) | All agent CLIs offer `--continue` / `--resume`; losing a session mid-task is the primary pain point | LOW | Claude Code stores sessions as JSONL in `~/.claude/projects/`; read and list them |
| Per-project session history with timestamps | Users need to identify which session was which; flat history without dates is unusable | LOW | Parse JSONL metadata: session_id, start time, last message |
| Launch agent in a project with one command | The entire premise of the tool — friction reduction | MEDIUM | Must resolve project path from config, open tab, cd, run agent |
| Named workspaces / profiles | Every comparable tool (Canopy, herdr, Gastown) groups projects by workspace | LOW | YAML config: profile name → root folder |
| Multi-tab concurrent agents | Users running 3–6 agents simultaneously is the stated use case | MEDIUM | iTerm2 Python API: one tab per agent session |
| Visual differentiation between workspaces | Color-coding is table stakes in terminal tools (a4, CMUX, iTerm2 per-host color) | LOW | iTerm2 `LocalWriteOnlyProfile` tab color, no profile mutation needed |
| Agent status visibility (working / waiting / idle / error) | Nimbalyst, herdr, agent-deck all flag this as the #1 value-add; users constantly wonder "is it stuck?" | HIGH | Claude Code hooks: `SessionStart`, `Stop`, `PermissionRequest`, `SubagentStart`, `Notification` feed state machine |
| Process cleanup on exit | Orphan agents waste tokens, hold locks, and confuse state; users expect the manager to own cleanup | MEDIUM | Track PIDs per session, SIGTERM on HQ exit; hooks `SessionEnd` confirm shutdown |
| Simple human-editable config file | Power users hand-edit configs; YAML is the de facto format for this audience | LOW | `~/.config/hq/config.yaml` — one source of truth |

### Differentiators (Competitive Advantage)

Features that set the product apart. Not required, but valued.

| Feature | Value Proposition | Complexity | Notes |
|---------|-------------------|------------|-------|
| Profile-per-window (not profile-per-tab) | Mental model clarity: one iTerm2 window = one workspace context. No other tool does this via iTerm2's native window model | MEDIUM | iTerm2 Python API: `app.async_create_window()` per profile; window tint drives instant recognition |
| Status badges on iTerm2 tab titles | Real-time agent state without switching tabs — see all agents at a glance | HIGH | Requires hook integration: status-hook.sh → writes state file → HQ polls/watches → `session.async_set_name()` |
| Config inspector dashboard | View any project's CLAUDE.md rules, loaded skills, hooks, MCP servers in one place — no tool does this | MEDIUM | Parse `.claude/` directory structure: CLAUDE.md, `commands/`, `settings.json` |
| Cross-profile overview ("mission control") | When running 5 agents across 2 profiles, a single overview screen is the user's "radar" | MEDIUM | Read all state files, render summary table in terminal |
| Explicit new/resume choice per launch | Prevents accidental context bleed between tasks; Nimbalyst and agent-deck use this as a key UX decision | LOW | TUI picker: "New session" vs list of recent sessions for selected project |
| iTerm2-native (no custom GUI) | Zero GUI overhead; all interaction through the terminal the user already has open. Competitors like Canopy and Agent Deck build separate Electron/Tauri GUIs | LOW (by design) | Pure iTerm2 Python API — the constraint IS the differentiator |
| Hooks-first state tracking (not process polling) | herdr uses heuristic terminal output pattern matching (fragile); HQ uses Claude Code's official hooks infrastructure (deterministic) | HIGH | User already has `status-hook.sh`; HQ reads state files written by hooks |

### Anti-Features (Commonly Requested, Often Problematic)

Features that seem good but create problems.

| Feature | Why Requested | Why Problematic | Alternative |
|---------|---------------|-----------------|-------------|
| Auto-discovery of projects (scan root folder) | Reduces setup friction | Discovers non-project folders, test dirs, vendor dirs; produces noise; implicit is confusing for a power-user tool | Explicit `hq register <path>` — user controls the list |
| Onboarding wizard / interactive setup | Feels friendly | Extra code path that runs once and is forgotten; power users skip it; empty state is fine | First run shows empty state with a single hint line: `hq profile add <name> <path>` |
| Cross-platform support (non-iTerm2) | Broader audience | iTerm2's Python API is the architectural foundation; abstracting it away defeats the purpose and adds massive complexity | Ship macOS/iTerm2-only; document it clearly |
| Plugin / extensibility framework | "Just add hooks" | Premature abstraction; no user base to validate plugin needs; maintenance burden grows non-linearly | Ship opinionated defaults; YAML config is the extension point |
| Session persistence across terminal restarts | Users worry about losing state | Adds stateful coordination complexity (Redis or SQLite); agent processes die anyway on restart; not recoverable | Session resume via Claude Code's native `--resume` covers the real need |
| Autopilot / agent routing | AI-routes tasks to agents automatically | Requires understanding of each agent's context, trust in routing logic, and debugging opacity; v2 problem at best | Manual launch per project; user decides which agent gets which task |
| Real-time token cost tracking in HQ | Agent Deck does this; sounds useful | Claude Code has `/status` and `/cost` commands; duplicating this creates drift and wrong numbers | Direct users to `/status` inside the agent session; HQ shows state, not economics |
| Web UI / external dashboard | Visibility from phone etc. | Out-of-scope scope creep; target user is at their Mac; adds server, auth, networking complexity | iTerm2 tab badges + overview command cover the local visibility need |

---

## Feature Dependencies

```
Profile management (YAML config)
    └──requires──> iTerm2 Python API connection
                       └──requires──> iTerm2 running with Python API enabled

Agent launch
    └──requires──> Profile management (know the project path)
    └──requires──> Session resume picker
                       └──requires──> Claude Code JSONL session parsing (~/.claude/projects/)

Status badges on tabs
    └──requires──> Agent launch (session must exist)
    └──requires──> Hook integration (status-hook.sh writes state files)
                       └──requires──> State file schema agreed (session_id → {state, timestamp})

Config inspector dashboard
    └──requires──> Profile management (know which project to inspect)
    └──requires──> .claude/ directory parsing

Cross-profile overview
    └──requires──> Status badges (reads same state files)
    └──requires──> Profile management (all profiles known)

Process cleanup
    └──requires──> Agent launch (PIDs tracked at launch time)
    └──enhances──> Status badges (marks session as "ended")

Color-coded windows
    └──requires──> iTerm2 Python API connection
    └──enhances──> Profile management (color is a profile attribute)
```

### Dependency Notes

- **Status badges require hooks**: Without `status-hook.sh` writing state files, HQ can only show "launched" / "unknown". The user already has this hook — HQ reads it rather than reimplementing it.
- **Session resume requires JSONL parsing**: Claude Code stores sessions per project path. HQ must hash/normalize paths the same way Claude Code does to match projects to sessions correctly.
- **iTerm2 Python API is the root dependency**: Everything requiring window/tab manipulation depends on iTerm2 running with its Python API enabled (`Enable Python API` in iTerm2 Preferences → General → Magic). This must be documented as a prerequisite — it is not on by default.
- **Config inspector is standalone**: It only reads files from disk; no iTerm2 API needed. Can be built and tested without iTerm2 running.

---

## MVP Definition

### Launch With (v1)

Minimum viable product — what's needed to validate the concept.

- [ ] Profile YAML config (name, root path, color) — the foundation everything builds on
- [ ] `hq open <profile>` — opens a color-coded iTerm2 window for the profile
- [ ] Project picker within a profile — lists registered projects
- [ ] New session vs resume picker — lists recent Claude Code sessions for the project with timestamps
- [ ] Launches Claude Code (or Codex) in a new iTerm2 tab named after the project
- [ ] Multiple concurrent agents (multiple tabs, same or different projects)
- [ ] Process cleanup on HQ exit

### Add After Validation (v1.x)

Features to add once core workflow is proven.

- [ ] Status badges on iTerm2 tab titles via hook integration — add when the "is it stuck?" pain is confirmed in dogfood
- [ ] `hq status` overview command — add when running 4+ agents simultaneously becomes the norm
- [ ] Config inspector (`hq inspect <project>`) — add when CLAUDE.md debugging becomes a recurring friction

### Future Consideration (v2+)

Features to defer until product-market fit is established.

- [ ] Cross-profile mission control overview — needs status system proven first
- [ ] Autopilot agent routing — explicitly out of scope per PROJECT.md
- [ ] Session persistence across terminal restarts — only if JSONL resume proves insufficient
- [ ] Codex / other agent support beyond Claude Code — validate Claude Code workflow first

---

## Feature Prioritization Matrix

| Feature | User Value | Implementation Cost | Priority |
|---------|------------|---------------------|----------|
| Profile YAML config | HIGH | LOW | P1 |
| `hq open <profile>` — color-coded window | HIGH | LOW | P1 |
| Project picker | HIGH | LOW | P1 |
| New vs resume session picker | HIGH | LOW | P1 |
| Launch agent in tab | HIGH | MEDIUM | P1 |
| Multiple concurrent agents | HIGH | LOW | P1 |
| Process cleanup on exit | HIGH | MEDIUM | P1 |
| Status badges via hooks | HIGH | HIGH | P2 |
| `hq status` cross-project overview | MEDIUM | MEDIUM | P2 |
| Config inspector dashboard | MEDIUM | LOW | P2 |
| Cross-profile mission control | LOW | MEDIUM | P3 |

**Priority key:**
- P1: Must have for launch
- P2: Should have, add when possible
- P3: Nice to have, future consideration

---

## Competitor Feature Analysis

| Feature | Canopy (Tauri desktop app) | herdr (Rust TUI, any terminal) | agent-deck (TUI) | Gastown (orchestration system) | HQ approach |
|---------|---------------------------|--------------------------------|------------------|---------------------------------|-------------|
| Session resume | Yes, per-project history | No (workspace-level) | Yes, with search | Yes (Seance mechanism) | Yes, uses Claude Code native JSONL |
| Workspace / profile grouping | Yes (workspaces) | Yes (named workspaces) | Group sessions | Yes (Gas Towns) | Yes, YAML profiles |
| Color coding | Dark theme only | Not specified | Not specified | No | Yes, per-profile iTerm2 window tint |
| Agent status tracking | Not specified | Yes — pattern matching on terminal output | Yes — real-time status detection | Yes — 3-tier watchdog system | Yes — hooks-based (deterministic vs herdr's heuristic) |
| Tab-per-agent | Yes (split view + tabs) | Panes within workspace | Single TUI view | N/A (process management) | Yes, native iTerm2 tabs |
| Native terminal integration | No (separate app) | Yes (runs inside terminal) | Partial (TUI overlay) | No (process manager) | Yes (IS the iTerm2 window) |
| Config inspector / CLAUDE.md viewer | No | No | No | No | Yes (differentiator) |
| Multi-agent concurrent | Yes | Yes | Yes | Yes (scales to 20-30) | Yes (multiple tabs) |
| GUI overhead | HIGH (Tauri/separate app) | None | Low (TUI) | None | None (iTerm2 is the GUI) |
| macOS-specific optimization | No (cross-platform) | No (any terminal) | No | No | Yes (iTerm2 Python API, window tint, tab color) |

---

## Sources

- [Claude Code Hooks Reference](https://code.claude.com/docs/en/hooks) — full hook event list, 27 events verified HIGH confidence
- [Claude Code Session Management Guide](https://claudelab.net/en/articles/claude-code/claude-code-session-management-resume-guide) — session resume patterns
- [cc-sessions: Fast CLI to list and resume Claude Code sessions](https://github.com/chronologos/cc-sessions) — JSONL session parsing pattern
- [Canopy: Desktop workspace manager for Claude Code sessions](https://github.com/The-Banana-Standard/canopy) — direct competitor analysis
- [agent-deck: Terminal session manager for AI coding agents](https://github.com/asheshgoplani/agent-deck) — direct competitor, MCP pooling, status detection
- [herdr terminal workspace manager](https://lib.rs/crates/herdr) — competitor: pattern-matching agent state, pane-based
- [Gastown multi-agent workspace manager](https://github.com/gastownhall/gastown) — competitor: orchestration-heavy, git-backed
- [Best session managers for Claude Code and Codex](https://nimbalyst.com/blog/best-session-managers-for-claude-code-and-codex/) — user expectations analysis
- [Claude Code hooks multi-agent observability](https://github.com/disler/claude-code-hooks-multi-agent-observability) — hook event monitoring patterns
- [iTerm2 Python API — Set Tab Color](https://iterm2.com/python-api/examples/settabcolor.html) — tab color API verified
- [Sesh: Smart tmux session manager](https://github.com/joshmedeski/sesh) — session manager patterns (tmux ecosystem reference)
- [Tmuxp: Session manager for tmux](https://github.com/tmux-python/tmuxp) — YAML-based session config pattern

---

*Feature research for: iTerm2 CLI agent session manager (hq)*
*Researched: 2026-04-06*
