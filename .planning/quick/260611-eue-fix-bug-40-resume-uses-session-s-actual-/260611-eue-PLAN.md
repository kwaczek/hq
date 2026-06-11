---
phase: quick-260611-eue
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - src/hq/sidebar.py
  - tests/test_sidebar.py
autonomous: true
requirements: [BUG-40]
must_haves:
  truths:
    - "Resuming a Claude JSONL session runs the configured 'claude' agent command even when agents[0] is codex"
    - "Resuming/relaunching a dead codex session never runs 'claude --resume <claude-id>' — it uses codex resume --last or a fresh codex session"
    - "Both single-mode and multi-mode dead-session Enter paths pass the recorded agent type through to the launch before popping window_agent_types"
    - "Windows created by _launch_resume_session / _launch_new_session record their agent type in state.window_agent_types"
    - "Single-claude-agent configs continue to resume correctly (backward compatible)"
  artifacts:
    - path: "src/hq/sidebar.py"
      provides: "_launch_resume_session selecting agent by recorded type / Claude source instead of agents[0]"
      contains: "_launch_resume_session"
    - path: "tests/test_sidebar.py"
      provides: "Unit tests for agent-type-aware resume"
      contains: "def test_"
  key_links:
    - from: "dead-session Enter handlers (sidebar.py ~1444, ~1883)"
      to: "_launch_resume_session / _launch_new_session"
      via: "agent_name captured from window_agent_types before pop"
      pattern: "window_agent_types"
    - from: "_launch_resume_session"
      to: "_get_agent_command(profile, agent_name)"
      via: "resolved agent command by name"
      pattern: "_get_agent_command"
---

<objective>
Fix bug #40: `_launch_resume_session` always builds the resume command from `agents[0]`,
ignoring the session's actual agent. With agents `[codex, claude]`, resuming a Claude
session wrongly runs `codex resume --last`, and a dead codex session wrongly gets
`claude --resume <claude-id>` with a meaningless ID. The dead-session Enter paths also
pop `state.window_agent_types[wkey]` immediately before the launch that needs it.

Fix: make `_launch_resume_session` select the agent by an explicit `agent_name`
(the window's recorded agent type, or "claude" for sessions discovered from Claude
JSONL since `SessionInfo` always originates from Claude Code session files). Capture the
popped agent type in the dead-session paths and pass it through. Record the agent type
on every launch so future resumes know the agent.

Purpose: Resume must reconnect to the actual session's agent, not an unrelated one.
Output: Corrected `_launch_resume_session` + call sites in `src/hq/sidebar.py`, with unit tests.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md
@src/hq/sidebar.py
@src/hq/models.py
@src/hq/sessions.py
@src/hq/agents.py
@tests/test_sidebar.py

<interfaces>
<!-- Key contracts the executor needs. Use these directly — no exploration required. -->

From src/hq/sessions.py — SessionInfo is parsed ONLY from Claude JSONL files. There is
NO agent/source field; a SessionInfo therefore ALWAYS represents a Claude session:
```python
@dataclass
class SessionInfo:
    session_id: str
    first_ts: datetime
    last_ts: datetime
    user_msg_count: int
    last_prompt: str
```

From src/hq/sidebar.py — current signatures:
```python
def _get_agent_command(profile: Profile, agent_name: str | None = None) -> str:
    # agent_name set -> match config.agents by name (else treat as raw command)
    # agent_name None -> config.agents[0].command (the bug source for resume)
    # fallback -> "claude"

def _launch_new_session(state, proj, abs_path, tmux_session, profile,
                        agent_command: str | None = None) -> None:
    # records state.window_agent_types[window_name] = agent_cmd.strip().split()[0]

def _launch_resume_session(state, proj, abs_path, info: SessionInfo,
                           tmux_session, profile) -> None:
    # CURRENT BUG: agent_cmd = _get_agent_command(profile)  # == agents[0]
    # if "codex" in agent_cmd: resume_cmd = "codex resume --last"
    # else: resume_cmd = "<agent_cmd> --resume <session_id>"
```

From src/hq/agents.py:
```python
def build_agent_command(command_template, project_path, session_id=None) -> str: ...
```

Call sites of _launch_resume_session:
- sidebar.py ~1450 (single-mode dead-session Enter, after `state.window_agent_types.pop(wname, None)` at ~1444)
- sidebar.py ~1715 (single-mode RESUME_LIST Enter — resuming a Claude JSONL session)
- sidebar.py ~1890 (multi-mode dead-session Enter, after `state.window_agent_types.pop(wkey, None)` at ~1883, followed by `_rekey_new_window`)
- sidebar.py ~2050 (multi-mode RESUME_LIST Enter — resuming a Claude JSONL session)
</interfaces>
</context>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: Make _launch_resume_session agent-type-aware and thread agent_name through call sites</name>
  <files>src/hq/sidebar.py</files>
  <behavior>
    - Resuming a Claude JSONL SessionInfo uses the "claude" agent command even when agents[0] is codex.
    - Resuming/relaunching a recorded codex window uses `codex resume --last`, never `claude --resume <id>`.
    - Dead-session paths capture window_agent_types[wkey] BEFORE popping it and pass it to the launch.
    - Launched resume windows record their agent type in state.window_agent_types.
    - A config with only a single claude agent still resumes with `claude --resume <id>`.
  </behavior>
  <action>
Add an explicit `agent_name: str | None = None` parameter to `_launch_resume_session`:

```python
def _launch_resume_session(
    state, proj, abs_path, info, tmux_session, profile,
    agent_name: str | None = None,
) -> None:
```

Resolve the command via the existing name-aware lookup:
`agent_cmd = _get_agent_command(profile, agent_name)`.

Decide resume behavior by the resolved agent, not by `agents[0]`:
- If the agent is codex (i.e. `agent_name == "codex"` OR the resolved `agent_cmd`
  first token is "codex"): use `resume_cmd = "codex resume --last"` (codex has no
  JSONL-matched session id — documented behavior, do NOT build `--resume <claude-id>`).
- Otherwise (Claude or any other `<base> --resume {session_id}` agent): build
  `resume_template = f"{agent_cmd} --resume {{session_id}}"` and expand with
  `build_agent_command(..., session_id=info.session_id)`, exactly as today.

Keep recording the agent type on the launched window. Prefer recording the canonical
name when known: set `state.window_agent_types[window_name]` to `agent_name` when it is
not None, else fall back to `agent_cmd.strip().split()[0]` (preserves existing behavior).

Update the docstring to state: "Selects the agent by `agent_name` (the window's recorded
agent type, or 'claude' for sessions discovered from Claude JSONL). Claude uses
`--resume {session_id}`; Codex uses `codex resume --last` (no JSONL session id exists)."

Now update the four call sites:

1. RESUME_LIST single-mode (~1715) and RESUME_LIST multi-mode (~2050): these resume a
   `SessionInfo` parsed from Claude JSONL, so pass `agent_name="claude"`:
   `_launch_resume_session(state, proj, abs_path, info, tmux_session, profile, agent_name="claude")`
   (multi-mode keeps the trailing `_rekey_new_window(state, active_prof)`).

2. Single-mode dead-session Enter (~1434-1452): BEFORE the pop at ~1444, capture the
   recorded type, then pass it through:
   ```python
   resumed_agent = state.window_agent_types.get(wname)
   ...
   state.window_agent_types.pop(wname, None)
   ...
   if session_info:
       _launch_resume_session(state, proj, abs_path, session_info, tmux_session, profile, agent_name=resumed_agent)
   else:
       _launch_new_session(state, proj, abs_path, tmux_session, profile,
                           agent_command=_get_agent_command(profile, resumed_agent) if resumed_agent else None)
   ```
   Rationale: a dead codex window has no matching Claude JSONL (so `session_info` is
   None → `_launch_new_session`). Passing `resumed_agent` ensures it relaunches codex,
   not agents[0]/claude. When `resumed_agent` is None keep the existing default behavior.

3. Multi-mode dead-session Enter (~1874-1896): apply the same capture-before-pop pattern
   using `wkey`, passing `agent_name=resumed_agent` to `_launch_resume_session` and the
   resolved `agent_command` to `_launch_new_session`. Preserve the existing
   `_rekey_new_window(state, prof)` call that follows.

Do NOT introduce a `resume_command` field on the Agent model — the name-aware
`_get_agent_command` lookup plus the codex/claude branch fully resolves the bug and keeps
single-claude-agent configs backward compatible. (Note this decision in the SUMMARY.)
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -c "import hq.sidebar" && ruff check src/hq/sidebar.py</automated>
  </verify>
  <done>
`_launch_resume_session` accepts `agent_name`, resolves the command by name, branches
codex→`codex resume --last` / else→`--resume {session_id}`, and records the agent type.
All four call sites pass the correct agent type; dead-session paths capture it before
popping. Module imports cleanly and ruff passes.
  </done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: Unit tests for agent-type-aware resume</name>
  <files>tests/test_sidebar.py</files>
  <behavior>
    - test: agents=[codex, claude], resuming a Claude SessionInfo → window command is `claude --resume <id>` (NOT codex).
    - test: a recorded codex dead session → no `claude --resume` is ever sent; command is `codex resume --last` (or a fresh `codex` for a new session).
    - test: agent type is recorded in state.window_agent_types for the launched resume window.
    - test (backward compat): single-claude-agent config resumes with `claude --resume <id>`.
  </behavior>
  <action>
Add a focused test block to `tests/test_sidebar.py` exercising `_launch_resume_session`
(and the dead-session relaunch via `_launch_new_session`) directly with a fake tmux
session, following the existing fake/patch patterns in this file (see the `FakeTmux`
classes around lines 1564-1594 and `patch("hq.sidebar.load_config", ...)` usage around
lines 1048-1090).

Build a minimal fake tmux session that captures sent keys:
```python
class _FakeWin:
    def __init__(self): self.sent = []
    @property
    def active_pane(self): return self
    def send_keys(self, cmd, enter=True): self.sent.append(cmd)
    def select(self): pass
class _FakeTmux:
    def __init__(self): self.win = _FakeWin()
    def new_window(self, **kwargs): return self.win
```

Construct an `HQConfig` (or simple stand-in) with `agents=[Agent(name="codex", command="codex"), Agent(name="claude", command="claude")]`
and patch `hq.sidebar.load_config` to return it (matches how `_get_agent_command` loads config).

Import `_launch_resume_session`, `_launch_new_session`, `_get_agent_command`, `SidebarState`
and `Agent`/`HQConfig` from the appropriate modules.

Tests to add:
1. `test_resume_claude_session_uses_claude_when_agents0_is_codex`: with agents [codex, claude],
   call `_launch_resume_session(state, proj, abs_path, info, fake_tmux, profile, agent_name="claude")`
   where `info` is a SessionInfo with a known session_id. Assert the captured command
   contains `claude --resume <id-prefix>` and does NOT start with `codex`.
2. `test_resume_codex_recorded_session_never_uses_claude_resume`: call with
   `agent_name="codex"`; assert the sent command is `codex resume --last` and contains
   neither `claude` nor `--resume <claude-id>`.
3. `test_resume_records_agent_type`: after a resume launch, assert
   `state.window_agent_types[<window_name>] == "claude"` (and `== "codex"` for the codex case).
4. `test_resume_backward_compatible_single_claude_agent`: with agents [claude] only and
   `agent_name=None`, assert the command is `claude --resume <id>`.

Use a SessionInfo built with a datetime, e.g.
`SessionInfo(session_id="abc12345-deadbeef", first_ts=datetime(2026,1,1), last_ts=datetime(2026,1,1), user_msg_count=1, last_prompt="hi")`.
Use a `Project(name="proj", path="proj")` and a `Profile(name="P", root="/tmp", color="blue", projects=[...])`.
Mock `_set_active_tmux_window` / `_focus_right_pane` only if they error under the fake;
prefer patching `hq.sidebar.load_config` and letting the rest run.
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sidebar.py -k "resume" -q</automated>
  </verify>
  <done>
New tests pass and assert: claude session resumes with claude when agents[0] is codex;
codex session never gets `claude --resume`; agent type recorded on launch; single-claude
config still resumes with `claude --resume`. Full `pytest tests/test_sidebar.py` stays green.
  </done>
</task>

</tasks>

<verification>
- `python -m pytest tests/test_sidebar.py -q` passes (no regressions).
- `ruff check src/hq tests` clean.
- Manual reasoning trace: with agents [codex, claude], RESUME_LIST on a Claude session
  sends `claude --resume <id>`; dead codex window Enter sends `codex resume --last` (or a
  fresh `codex`), never `claude --resume`.
</verification>

<success_criteria>
- `_launch_resume_session` selects the agent by recorded type / Claude source, not agents[0].
- Both single- and multi-mode dead-session Enter paths capture window_agent_types before popping and pass it through.
- No path sends `claude --resume <id>` for a codex session.
- Launched resume windows record their agent type in window_agent_types.
- Single-claude-agent configs remain fully backward compatible.
- Unit tests cover all five must-have truths.
</success_criteria>

<output>
After completion, create `.planning/quick/260611-eue-fix-bug-40-resume-uses-session-s-actual-/260611-eue-SUMMARY.md`
</output>
