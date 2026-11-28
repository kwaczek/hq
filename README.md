# HQ — Agent Session Headquarters

A Python CLI that turns iTerm2 into a unified command center for AI coding agent sessions (Claude Code, Codex). One window splits into a live sidebar on the left and a tmux-managed agent panel on the right — you pick a session in the sidebar, the right pane switches instantly.

```
┌────────────────────────────┬─────────────────────────────────────┐
│ HQ - PERSONAL              │                                     │
│                            │                                     │
│ ● hq                       │                                     │
│   ▸ working  · sidebar fix │       claude / codex runs here      │
│   ▸ idle     · tests       │       (tmux session per profile)    │
│ ● dotfiles                 │                                     │
│   ▸ waiting  · zsh tweaks  │                                     │
│ ● observability            │                                     │
└────────────────────────────┴─────────────────────────────────────┘
```

**Why:** one command gets you from terminal to working with an agent in any project — and you never lose track of what's running where.

---

## Requirements

- macOS (iTerm2 is macOS-only)
- [iTerm2](https://iterm2.com/) with **Python API enabled** (Settings → General → Magic → Enable Python API)
- [tmux](https://github.com/tmux/tmux) (`brew install tmux`)
- Python ≥ 3.10
- [uv](https://docs.astral.sh/uv/) for installation

## Install

```bash
git clone https://github.com/kwaczek/hq.git
cd hq
uv sync
```

This installs the `hq` command into the project's virtualenv. Either activate it (`source .venv/bin/activate`) or invoke via `uv run hq …`.

Verify your environment:

```bash
hq doctor
```

Expected output: green checks for iTerm2 running, iTerm2 Python API reachable, tmux installed, and Python dependencies present. Fix anything red before launching.

## Quick start

```bash
# 1. Create a profile (a named workspace pointing at a folder, with a color)
hq profile add personal --root ~/Workspace/PERSONAL --color cyan

# 2. Register projects under that profile (paths are relative to the profile root)
hq project add personal hq
hq project add personal dotfiles

# 3. Launch — opens an iTerm2 window with the sidebar + tmux pane
hq personal
```

Bare `hq` (no profile name) shows an interactive picker. With 2+ profiles, picker option `0` opens **all profiles in one window**.

## CLI reference

```
hq                          Interactive profile picker
hq <PROFILE>                Launch (or focus existing window for) a profile
hq <PROFILE> <PROJECT>      Open a separate window limited to one project
hq doctor                   Verify iTerm2, tmux, API, and dependencies
hq stop <PROFILE>           Terminate all agents in a profile and kill its tmux session
hq inspect <project>        Show effective Claude config for a project: CLAUDE.md
                            chain, loaded skills, hooks, MCP servers
hq --version                Print version
```

### Profiles

```
hq profile add  <NAME> --root <path> --color <color>
hq profile list
hq profile edit <NAME> [--root <path>] [--color <color>]
hq profile rm   <NAME>
```

Profile names are stored uppercase. Colors must come from the preset palette: `blue`, `green`, `cyan`, `magenta`, `yellow`, `red`, `orange`, `white`. The color is applied to the iTerm2 window/tab tint.

### Projects

```
hq project add  <PROFILE> <project-name>     # name is relative to profile root
hq project list <PROFILE>
hq project rm   <PROFILE> <project-name>     # config only — folder is not deleted
```

Projects must live under the profile's root. The path you pass is resolved relative to the root, and symlinks are checked so you can't escape the tree.

## The sidebar (left pane)

The sidebar is a Rich TUI that shows projects and their live agent sessions for the active profile (or for all profiles in multi-mode). Status badges reflect what each agent is doing (working / idle / waiting / errored). Dead sessions are auto-pruned after a 30-second grace period.

### Keybindings

| Key       | Action                                                    |
|-----------|-----------------------------------------------------------|
| `j` / `↓` | Move down                                                 |
| `k` / `↑` | Move up                                                   |
| `l` / `→` | Drill into project / session menu                         |
| `h` / `←` | Back out one level                                        |
| `Enter`   | Switch right pane to selected session / start new session |
| `J` / `K` | Reorder selected project                                  |
| `r`       | Rename selected session or project                        |
| `n`       | Auto-name session via background Claude                   |
| `f`       | Fast-jump: shows letter hints, press one to jump          |
| `d`       | Delete selected session or project                        |
| `Ctrl+P`  | Search open sessions across projects (single-profile mode) |
| `]`       | Quick-switch back to previously active session            |
| `q`       | Quit sidebar (does **not** kill agents)                   |

In single-profile mode, press **Ctrl+P** from the agent pane or sidebar to
search open sessions by project and session name. Matching ignores case and
accents; multiple words can match different parts of the name. With an empty
query, sessions appear in most-recently-used order, with the current session
last. History is collected during the current HQ run. Use ↑/↓ and Enter to
switch and return focus to the agent, or Esc to cancel. Ctrl+F fast-jump and
Ctrl+] previous-session switching are unchanged.

Ctrl+P replaces the terminal's previous-history action inside HQ. To choose
another shortcut, add `session_switch_key: C-g` at the top level of config.yaml
before the next sidebar launch (default: `C-p`). This does not change existing
running sidebars. Reserved terminal keys and Ctrl+F cannot be assigned.

To stop the agents and tear down the tmux session, run `hq stop <PROFILE>` from any terminal.

## The right pane (agent sessions)

Each profile gets a dedicated tmux session named `hq-<PROFILE>`. New agent sessions become windows inside that tmux session, so:

- Closing the iTerm2 window keeps agents running — relaunch with `hq <PROFILE>` to reattach.
- `hq stop <PROFILE>` walks the process tree, terminates every agent (and its children), and kills the tmux session.
- One full-profile window and one window per project can coexist; repeating the same command focuses its existing window.

For a wide monitor, run `hq PERSONAL hq` and `hq PERSONAL dotfiles` and place
the windows side by side. Use a registered project name or its relative path;
quote names containing spaces. Each window's sidebar and Ctrl+P search show only
that project's sessions. The tmux sessions share agent windows with the full
profile, but select the visible session independently. Closing a window keeps
agents running; repeat its command to reattach. `hq stop PERSONAL` stops the full
profile and all its project views. Manual session labels are saved separately
for each view. Project registration is managed in the full-profile window or
with `hq project` commands.

Out of the box the configured agents are `claude` and `codex` — whichever CLIs are on your `PATH`. Resume support reads `~/.claude/projects/*.jsonl` and passes `--resume <session_id>` to Claude.

## Remote: another Mac's sessions in your local window

```bash
hq --host titan              # pick a profile of the host
hq --host titan WORK         # same layout as locally, backed by titan over SSH
hq --host titan WORK api     # project view
```

The window opens in the local iTerm2; the sidebar and the tmux pane both run on
the host over SSH. Each client Mac gets its own tmux session grouped with the
profile session (`hq-WORK--REMOTE--<CLIENT>`): it shares the agent windows but
has its own selection, so switching and starting sessions in the remote sidebar
never moves the view that is open on the host itself.

- Closing the window or losing the connection only removes that view; agents
  keep running. Leftover views are also cleaned up on the next connect.
- Terminal sizes may differ. A window takes the size of the client that used
  it last; if both Macs show the same window, the other one sees it padded or
  cropped until it types there.
- `hq --host` covers one profile (or project) per window; "launch all
  profiles" is local only.

On the client Mac you need iTerm2 with the Python API enabled, `hq` in the same
version as on the host, and key-based SSH to the host (Remote Login enabled
there). tmux and a config with profiles are not needed on the client. Opening a
view makes three SSH connections, so connection sharing helps:

```
# ~/.ssh/config on the client
Host titan
  HostName titan.local
  User miro
  ControlMaster auto
  ControlPath ~/.ssh/cm-%C
  ControlPersist 10m
```

Commands on the host do not depend on its shell rc files: `/opt/homebrew/bin`,
`/usr/local/bin` and `~/.local/bin` are put on `PATH` explicitly. Override per
host in the client's config.yaml if hq or tmux live elsewhere:

```yaml
hosts:
  titan:
    ssh: miro@titan.local        # default: the name given to --host
    hq: ~/.local/bin/hq          # default: hq (found through path)
    path: [/opt/homebrew/bin, ~/.local/bin]
```

The host needs tmux 3.4 or newer. Start hq on the host itself at least once
after login so the tmux server runs in the login session; a tmux server first
started over SSH may not reach the macOS login keychain that agents use.

## Configuration

Config lives at `~/.config/hq/config.yaml` (XDG-compliant) and is created on first run. Comments are preserved across edits (ruamel.yaml round-trip), so you can hand-edit freely.

```yaml
schema_version: 1
profiles:
  - name: PERSONAL
    root: /Users/you/Workspace/PERSONAL
    color: cyan
    projects:
      - { name: hq, path: hq }
      - { name: dotfiles, path: dotfiles }
agents:
  - { name: claude, command: claude }
  - { name: codex,  command: codex }
```

`agents[*].command` supports `{project_path}` and `{session_id}` placeholders if you need a custom invocation.

## How it works

- **iTerm2 Python API** drives window/pane creation and tab coloring (`iterm2` package, async).
- **tmux** keeps agent processes alive across iTerm2 restarts (`libtmux`).
- **psutil** walks the process tree on `hq stop` so no agents are orphaned.
- **Claude Code hooks** write status to `~/.claude/projects/`; HQ polls those JSONL files to drive the live status badges.
- Status polling (every 2 s) is cheap by design: shell → agent PID mappings are cached and only re-verified with `pid_exists`, shells without an agent are rescanned at most every 30 s, any process-tree scans in one cycle share a single `pid → ppid` snapshot, and the other profile's windows are read with one `tmux list-panes -a` call. Without this, each sidebar burned 35-70 % of a core on macOS.
- Single-instance is enforced via a PID file plus an iTerm2 window variable (`user.hq_profile`); a stale PID falls through to a clean relaunch.

## Development

```bash
uv sync                  # install dev deps too
uv run pytest            # run the test suite
uv run ruff check .      # lint
uv run ruff format .     # format
```

Project layout:

```
src/hq/
  cli.py            # Typer entry point + top-level commands
  profile_cli.py    # `hq profile …`
  project_cli.py    # `hq project …`
  launcher.py       # iTerm2 window creation, tmux wiring, single-instance logic
  sidebar.py        # Rich TUI sidebar + state machine + key handling
  sessions.py       # Reads ~/.claude/projects JSONL files for resume + status
  status.py         # AgentStatus poller (working/idle/waiting/errored)
  agents.py         # Agent command construction with placeholder substitution
  inspector.py      # `hq inspect` — effective Claude config discovery
  doctor.py         # `hq doctor` checks
  config.py         # YAML load/save (comment-preserving)
  models.py         # Pydantic schemas
  state.py          # PID-file single-instance gate
  naming.py         # Background-Claude session auto-naming
```

## License

No license has been added yet — treat as all-rights-reserved until one is. Open an issue if you'd like to use or contribute.
