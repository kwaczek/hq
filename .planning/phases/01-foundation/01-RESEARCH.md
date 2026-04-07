# Phase 1: Foundation - Research

**Researched:** 2026-04-07
**Domain:** Python packaging (hatchling + uv), Typer CLI, ruamel.yaml, Pydantic v2, iTerm2 Python API connection detection
**Confidence:** HIGH

---

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

- **D-01:** Use src layout (`src/hq/`) with hatchling build backend
- **D-02:** Modules by concern: `cli.py`, `config.py`, `doctor.py`, `models.py`
- **D-03:** Tests in top-level `tests/` mirroring `src/hq/` structure
- **D-04:** Config includes `schema_version: 1` and `profiles: []` — Pydantic fills missing fields with defaults
- **D-05:** Auto-create `~/.config/hq/config.yaml` on first run if missing
- **D-06:** Reject and halt on invalid config with clear Pydantic error messages
- **D-07:** Always preserve user comments in YAML on write (ruamel.yaml round-trip)
- **D-08:** Rich checklist format with checkmark/X per check, colored output
- **D-09:** Binary exit codes: 0 = all pass, 1 = any failure
- **D-10:** Live iTerm2 Python API connection test in doctor
- **D-11:** Show actionable fix instructions on each failure
- **D-12:** Bare `hq` shows Typer help
- **D-13:** Include `hq --version` flag
- **D-14:** Subcommand name is `hq doctor`
- **D-15:** Phase 1 ships only `hq doctor` + `--version`

### Claude's Discretion

- Whether to include `py.typed` marker and basic type stubs in Phase 1
- Exact tmux version requirement threshold
- Internal module naming and import structure details

### Deferred Ideas (OUT OF SCOPE)

None — discussion stayed within phase scope.
</user_constraints>

---

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| SETUP-01 | `hq doctor` checks iTerm2 running, Python API enabled, tmux installed, all Python dependencies present | iTerm2 API connection via unix socket (no sys.exit trap), psutil process check, `tmux -V` subprocess, importlib.metadata for package checks |
| SETUP-02 | Config file created at `~/.config/hq/config.yaml` with schema validation via Pydantic | ruamel.yaml round-trip preserves comments (verified), Pydantic v2 `model_validate` with defaults (verified), pathlib for config path resolution |
</phase_requirements>

---

## Summary

Phase 1 creates the installable scaffold for `hq`: a `pyproject.toml` with hatchling src layout, four core modules (`cli.py`, `config.py`, `doctor.py`, `models.py`), and two commands (`hq --version`, `hq doctor`). The environment is a greenfield Python project — no existing code, no existing config at `~/.config/hq/`.

The one non-obvious technical challenge is the iTerm2 API connection check. The `iterm2` library's `run_until_complete()` calls `sys.exit(1)` on connection failure — not an exception that `hq doctor` can catch cleanly. The correct approach for doctor is a direct unix socket probe (`asyncio.open_unix_connection`) at `~/Library/Application Support/iTerm2/private/socket` with a short timeout, bypassing the library wrapper entirely. This approach was verified live: the socket exists and accepts connections when iTerm2 is running with API enabled.

All other patterns (ruamel.yaml round-trip, Pydantic v2 model_validate, Typer `no_args_is_help`, `--version` with `is_eager`) are straightforward and verified against live package versions.

**Primary recommendation:** Bootstrap with `uv init --lib --build-backend hatchling`, which auto-generates `src/hq/py.typed`, correct hatchling config without manual `[tool.hatch.build.targets.wheel]` override, and a `uv.lock`. Add dependencies with `uv add` rather than editing `pyproject.toml` manually.

---

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python | >=3.10 | Runtime | Typer 0.24+ hard requirement; asyncio improvements needed for iTerm2 patterns |
| iterm2 | 2.14 | iTerm2 Python API | Only Python interface to iTerm2 native API; async-native |
| Typer | 0.24.1 | CLI framework + entry point | Type-hint-native, auto-help, bundles Rich; greenfield standard in 2025 |
| Rich | 14.3.3 | Terminal output: colors, markup | Doctor checklist output; bundled as Typer dependency |
| ruamel.yaml | 0.19.1 | Config read/write | Preserves comments on round-trip; PyYAML strips them |
| Pydantic v2 | >=2.8 | Config schema validation | model_validate with defaults; clear error messages on invalid input |
| psutil | 7.2.2 | Process monitoring | Detect iTerm2 running by process name; orphan cleanup later phases |
| hatchling | latest | Build backend | Standard for hatch/uv projects; auto-discovers src layout |
| uv | 0.10.4 | Dep management + packaging | Fastest Python package manager 2025; replaces pip+virtualenv |

[VERIFIED: PyPI via live `uv add` confirming typer==0.24.1, rich==14.3.3, iterm2==2.14 installed]

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pathlib | stdlib | Config path resolution | `~/.config/hq/config.yaml` — prefer over os.path throughout |
| asyncio | stdlib | Unix socket probe for iTerm2 API check | `asyncio.open_unix_connection` for doctor API check |
| subprocess | stdlib | tmux version check in doctor | `subprocess.run(["tmux", "-V"], capture_output=True)` |
| importlib.metadata | stdlib | Verify own package is installed | `importlib.metadata.version("hq")` in doctor dep check |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| ruamel.yaml | PyYAML | PyYAML strips comments on write — never for user-editable configs |
| Pydantic v2 | dataclasses + manual | Pydantic v2 has Rust core, fast enough; gives free error messages |
| hatchling | setuptools | hatchling is simpler config; auto src-layout discovery; uv native |

**Installation (project bootstrap):**
```bash
uv init --lib --build-backend hatchling hq
cd hq
uv add typer rich ruamel.yaml "pydantic>=2.8" psutil iterm2 "xdg-base-dirs>=6.0"
uv add --dev pytest pytest-asyncio ruff
```

**Version verification:** Confirmed live via `uv add`:
- typer==0.24.1 [VERIFIED: live uv install]
- rich==14.3.3 [VERIFIED: live uv install]
- iterm2==2.14 [VERIFIED: live import in shell]
- psutil system: 5.9.0 (uv will install 7.2.2 in project venv per CLAUDE.md spec)
- ruamel.yaml: installed in system Python (version resolves to 0.19.1 per CLAUDE.md)

---

## Architecture Patterns

### Recommended Project Structure

```
src/
└── hq/
    ├── __init__.py       # package version: __version__ = "0.1.0"
    ├── py.typed          # PEP 561 marker (empty file, signals type info)
    ├── cli.py            # Typer app + entry point function
    ├── config.py         # load_config() / save_config() / ensure_config()
    ├── doctor.py         # run_doctor() -> list[CheckResult]
    └── models.py         # HQConfig Pydantic model
tests/
├── __init__.py
├── test_config.py
└── test_doctor.py
pyproject.toml
uv.lock
```

### Pattern 1: pyproject.toml with hatchling src layout

`uv init --lib --build-backend hatchling` generates the correct scaffold. The resulting `pyproject.toml` requires no `[tool.hatch.build.targets.wheel]` section — hatchling auto-discovers `src/hq/`.

```toml
# Source: verified via uv init --lib --build-backend hatchling (live test)
[project]
name = "hq"
version = "0.1.0"
description = "Agent Session Headquarters"
readme = "README.md"
requires-python = ">=3.10"
dependencies = [
    "typer>=0.24.1",
    "rich>=14.3.3",
    "ruamel.yaml>=0.19.1",
    "pydantic>=2.8",
    "psutil>=7.2.2",
    "iterm2>=2.14",
    "xdg-base-dirs>=6.0.1",
]

[project.scripts]
hq = "hq.cli:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

No `[tool.hatch.build.targets.wheel]` needed — hatchling auto-discovers `src/hq`.
[VERIFIED: live wheel build confirmed `hq/__init__.py` at root, not `src/hq/__init__.py`]

### Pattern 2: Typer app with subcommand + --version + no_args_is_help

```python
# Source: https://typer.tiangolo.com/tutorial/options/version/
# Source: https://typer.tiangolo.com/tutorial/commands/
from typing import Annotated, Optional
import typer

from hq import __version__

app = typer.Typer(no_args_is_help=True)


def version_callback(value: bool) -> None:
    if value:
        typer.echo(f"hq {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        Optional[bool],
        typer.Option("--version", "-V", callback=version_callback, is_eager=True, help="Show version and exit."),
    ] = None,
) -> None:
    """HQ — Agent Session Headquarters"""


@app.command()
def doctor() -> None:
    """Check all preconditions: iTerm2, Python API, tmux, dependencies."""
    ...


def entry_point() -> None:
    app()
```

`entry_point` is registered in `[project.scripts]` as `hq = "hq.cli:entry_point"`.
`no_args_is_help=True` on the Typer app shows help when bare `hq` is run.
`is_eager=True` on `--version` ensures it fires before any other validation.
[VERIFIED: typer 0.24.1 docs + live install]

### Pattern 3: iTerm2 API check without sys.exit trap

The `iterm2` library's top-level `run_until_complete()` calls `sys.exit(1)` on `ConnectionRefusedError`. For `hq doctor`, use a direct unix socket probe instead:

```python
# Source: verified live against ~/Library/Application Support/iTerm2/private/socket
import asyncio
from pathlib import Path

ITERM2_SOCKET = Path.home() / "Library" / "Application Support" / "iTerm2" / "private" / "socket"


async def _check_iterm2_api() -> bool:
    """Check if iTerm2 Python API is reachable (unix socket probe, 2s timeout)."""
    if not ITERM2_SOCKET.exists():
        return False
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(str(ITERM2_SOCKET)),
            timeout=2.0,
        )
        writer.close()
        await writer.wait_closed()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


def check_iterm2_api() -> bool:
    return asyncio.run(_check_iterm2_api())
```

Socket path: `~/Library/Application Support/iTerm2/private/socket`
TCP fallback (older iTerm2): port 1912. On this machine, socket exists but port 1912 is closed — socket is the correct path.
[VERIFIED: live socket probe returns True with iTerm2 running + API enabled]

### Pattern 4: iTerm2 running check via psutil

```python
# Source: verified live (psutil 5.9.0 on system; 7.2.2 in project venv)
import psutil


def check_iterm2_running() -> bool:
    return any(
        "iTerm2" in (p.info["name"] or "")
        for p in psutil.process_iter(["name"])
    )
```

[VERIFIED: live psutil.process_iter returns iTerm2 process when running]

### Pattern 5: ruamel.yaml round-trip config

```python
# Source: verified live against ruamel.yaml 0.19.1
from pathlib import Path
from ruamel.yaml import YAML


def load_yaml(path: Path) -> dict:
    yaml = YAML()
    with path.open() as f:
        return yaml.load(f) or {}


def save_yaml(path: Path, data: dict) -> None:
    """Round-trip write — preserves inline comments and formatting."""
    yaml = YAML()
    existing = load_yaml(path) if path.exists() else {}
    existing.update(data)
    with path.open("w") as f:
        yaml.dump(existing, f)
```

Comments preserved on round-trip — confirmed live: `# My config file` and `# version for migration` survived load-modify-dump.
[VERIFIED: live ruamel.yaml round-trip test]

### Pattern 6: Pydantic v2 config validation with defaults

```python
# Source: verified live against pydantic 2.12.5
from pydantic import BaseModel, ValidationError
from typing import List


class HQConfig(BaseModel):
    schema_version: int = 1
    profiles: List[dict] = []


def validate_config(raw: dict) -> HQConfig:
    try:
        return HQConfig.model_validate(raw)
    except ValidationError as e:
        # e.errors() gives structured error list with field paths and messages
        raise
```

Empty dict `{}` produces defaults. Invalid type raises `ValidationError` with `e.errors()` list.
[VERIFIED: live Pydantic v2 model_validate test]

### Pattern 7: Rich doctor checklist output

```python
# Source: rich docs (rich 14.3.3 bundled with typer 0.24.1)
from rich.console import Console

console = Console()

CHECK_PASS = "[green]OK[/green]"
CHECK_FAIL = "[red]FAIL[/red]"


def print_check(name: str, ok: bool, hint: str | None = None) -> None:
    status = CHECK_PASS if ok else CHECK_FAIL
    line = f"  {status} {name}"
    console.print(line)
    if hint and not ok:
        console.print(f"    [yellow]-> {hint}[/yellow]")
```

### Anti-Patterns to Avoid

- **Using `iterm2.run_until_complete()` in doctor:** Calls `sys.exit(1)` on failure — cannot catch the error. Use direct unix socket probe (Pattern 3).
- **Using PyYAML for config write:** Strips user comments on round-trip. Always use ruamel.yaml.
- **Hardcoding `~/.config`:** Use `xdg-base-dirs` or check `XDG_CONFIG_HOME` environment variable.
- **Calling `iterm2.run_until_complete(main, True)` in doctor:** The `retry=True` flag means it loops forever until iTerm2 appears — never returns if iTerm2 is down, which is the state we're trying to detect.
- **Testing `pkg_resources.require()`:** Deprecated. Use `importlib.metadata.version()` for package presence checks.

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| CLI argument parsing | Custom argparse wrappers | Typer | Auto-help, type hints, `no_args_is_help`, `is_eager` |
| YAML with comment preservation | Custom serializer | ruamel.yaml | Round-trip is the entire hard part |
| Config schema validation | Manual type checks | Pydantic v2 model_validate | Free error messages, nested validation, coercion |
| Process presence detection | Shell subprocess pgrep calls | psutil.process_iter | Python-native, reliable, no shell injection surface |
| Python packaging | setup.py / setuptools | hatchling + uv | Simpler config, faster installs, lockfiles |

**Key insight:** The iTerm2 API socket probe is the one custom piece needed — the library's connection wrapper is intentionally not reusable for health checks because it calls `sys.exit`.

---

## Common Pitfalls

### Pitfall 1: iterm2 library sys.exit on ConnectionRefusedError

**What goes wrong:** Doctor calls `iterm2.run_until_complete(check_fn)`, iTerm2 API is disabled, library prints error to stderr and calls `sys.exit(1)` — doctor never reaches its own error reporting.

**Why it happens:** `iterm2.run_until_complete()` catches `ConnectionRefusedError` and exits rather than re-raising. This is intentional library behavior for daemon scripts.

**How to avoid:** Use direct unix socket probe at `~/Library/Application Support/iTerm2/private/socket` with `asyncio.open_unix_connection` and a timeout. No iterm2 library call needed for the health check.

**Warning signs:** Doctor exits with code 1 before printing any output.

### Pitfall 2: hatchling src layout auto-discovery vs explicit packages

**What goes wrong:** Developer adds `[tool.hatch.build.targets.wheel] packages = ["src/hq"]` thinking it's required. This is redundant — hatchling auto-discovers src layout. The real pitfall is adding it wrong (e.g., `packages = ["hq"]` without `src/`) which causes a "package named src" installation problem.

**Why it happens:** Old tutorials show the explicit `packages` config; newer hatchling auto-discovers.

**How to avoid:** Use `uv init --lib --build-backend hatchling` which generates correct scaffold without the explicit packages section. Verify wheel content with `python -m zipfile -l dist/*.whl`.

**Warning signs:** `site-packages/src/hq/` instead of `site-packages/hq/` after `pip install`.

### Pitfall 3: ruamel.yaml returns CommentedMap, not plain dict

**What goes wrong:** `ruamel.yaml.load()` returns `CommentedMap` (ordereddict subclass), not `dict`. Pydantic accepts it because it's a dict subclass. But `type(data) == dict` checks fail.

**Why it happens:** CommentedMap inherits from ordereddict to preserve order and comments.

**How to avoid:** Use `isinstance(data, dict)` not `type(data) == dict`. Or convert: `dict(data)` before passing to non-Pydantic consumers.

**Warning signs:** `type(config_data) is dict` evaluates to `False` after loading YAML.

### Pitfall 4: Config path — XDG_CONFIG_HOME override not respected

**What goes wrong:** Config written to `~/.config/hq/config.yaml` even when `XDG_CONFIG_HOME` is set to a different location.

**Why it happens:** Code hardcodes `Path.home() / ".config"` instead of reading `XDG_CONFIG_HOME`.

**How to avoid:** Use `xdg-base-dirs`: `from xdg_base_dirs import xdg_config_home; config_dir = xdg_config_home() / "hq"`.

**Warning signs:** Config not found after user sets `XDG_CONFIG_HOME`.

### Pitfall 5: psutil version mismatch — system Python vs project venv

**What goes wrong:** System Python (anaconda on this machine) has psutil 5.9.0; project venv has 7.2.2. Running `python3 -c "import psutil"` outside venv picks up old version.

**Why it happens:** anaconda Python has older psutil installed.

**How to avoid:** Always run via `uv run` or activate project venv. Phase 1 only uses `psutil.process_iter` which exists in both versions — this becomes critical in Phase 3 (psutil.Popen).

**Warning signs:** `AttributeError` on psutil APIs that exist in 7.2.x only.

---

## Code Examples

### Complete Doctor Module

```python
# src/hq/doctor.py
import asyncio
import importlib.metadata
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import psutil
from rich.console import Console

console = Console()

ITERM2_SOCKET = Path.home() / "Library" / "Application Support" / "iTerm2" / "private" / "socket"
REQUIRED_PACKAGES = ["iterm2", "typer", "rich", "ruamel.yaml", "pydantic", "psutil"]

CHECK_PASS = "[green]OK [/green]"
CHECK_FAIL = "[red]FAIL[/red]"


@dataclass
class CheckResult:
    name: str
    ok: bool
    hint: Optional[str] = None


def check_iterm2_running() -> CheckResult:
    running = any(
        "iTerm2" in (p.info["name"] or "")
        for p in psutil.process_iter(["name"])
    )
    return CheckResult(
        "iTerm2 running",
        running,
        hint="Open iTerm2.app" if not running else None,
    )


async def _probe_iterm2_socket() -> bool:
    if not ITERM2_SOCKET.exists():
        return False
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_unix_connection(str(ITERM2_SOCKET)), timeout=2.0
        )
        writer.close()
        await writer.wait_closed()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


def check_iterm2_api() -> CheckResult:
    ok = asyncio.run(_probe_iterm2_socket())
    return CheckResult(
        "iTerm2 Python API enabled",
        ok,
        hint="Enable in iTerm2 > Settings > General > Magic > Enable Python API" if not ok else None,
    )


def check_tmux() -> CheckResult:
    result = subprocess.run(["tmux", "-V"], capture_output=True, text=True)
    ok = result.returncode == 0
    return CheckResult(
        "tmux installed",
        ok,
        hint="Install with: brew install tmux" if not ok else None,
    )


def check_dependencies() -> CheckResult:
    missing = []
    for pkg in REQUIRED_PACKAGES:
        try:
            importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            missing.append(pkg)
    ok = not missing
    return CheckResult(
        "Python dependencies",
        ok,
        hint=f"Run: uv sync  (missing: {', '.join(missing)})" if missing else None,
    )


def run_doctor() -> list[CheckResult]:
    checks = [
        check_iterm2_running(),
        check_iterm2_api(),
        check_tmux(),
        check_dependencies(),
    ]
    for check in checks:
        status = CHECK_PASS if check.ok else CHECK_FAIL
        console.print(f"  {status} {check.name}")
        if check.hint and not check.ok:
            console.print(f"    [yellow]-> {check.hint}[/yellow]")
    return checks
```

### Config Bootstrap Module

```python
# src/hq/config.py
from pathlib import Path
from typing import Any
from ruamel.yaml import YAML
from pydantic import ValidationError
from xdg_base_dirs import xdg_config_home

from hq.models import HQConfig

_CONFIG_PATH = xdg_config_home() / "hq" / "config.yaml"
_DEFAULT_YAML = """\
# HQ configuration
# https://github.com/miro/hq
schema_version: 1
profiles: []
"""


def get_config_path() -> Path:
    return _CONFIG_PATH


def ensure_config(path: Path = _CONFIG_PATH) -> Path:
    """Create default config if absent. Returns path."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_DEFAULT_YAML)
    return path


def load_config(path: Path = _CONFIG_PATH) -> HQConfig:
    ensure_config(path)
    yaml = YAML()
    raw: Any = yaml.load(path.read_text()) or {}
    try:
        return HQConfig.model_validate(dict(raw))
    except ValidationError as e:
        raise SystemExit(
            f"[hq] Config error in {path}:\n{e}\n\nFix the config or delete it to reset."
        ) from e
```

---

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| setup.py + pip | pyproject.toml + uv | 2023-2024 | Simpler, lockfiles, faster |
| Click directly | Typer (wraps Click) | 2022+ | Less boilerplate, type hints |
| PyYAML | ruamel.yaml for editable configs | 2020+ | Comment preservation |
| pkg_resources | importlib.metadata | Python 3.9+ | Built-in, no setuptools dep |
| setup.cfg | pyproject.toml | 2021+ | Single file for all config |

**Deprecated/outdated:**
- `pkg_resources.require()`: use `importlib.metadata.version()` — pkg_resources is deprecated as of setuptools 67+
- `setup.py` / `setup.cfg`: pyproject.toml is the current standard
- `iterm2.run_until_complete()` for health checks: calls `sys.exit(1)` on failure — use socket probe for doctor

---

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | Minimum tmux version is "any installed version" — Phase 1 checks presence only, not minimum version | Architecture Patterns / doctor | If tmux 2.x has API gaps needed for Phase 3 (libtmux), doctor would pass but Phase 3 fails. Low risk: tmux 3.x is 3+ years old. |
| A2 | `xdg-base-dirs` resolves to `~/.config` on macOS when `XDG_CONFIG_HOME` is not set | Code Examples / config.py | If macOS sets `XDG_CONFIG_HOME` unexpectedly, config path differs. Very unlikely; `Path.home() / ".config"` confirmed correct on this machine. |

---

## Open Questions (RESOLVED)

1. **Minimum tmux version for doctor check**
   - What we know: tmux 3.6a is installed on dev machine; Phase 1 only checks presence
   - What's unclear: Should doctor enforce a minimum version (e.g., 3.0+) for Phase 3 libtmux compatibility?
   - Recommendation: Phase 1 checks presence only (`tmux -V` exit code 0). Claude's discretion — recommend warning if < 3.0, no hard failure.

2. **py.typed marker**
   - What we know: `uv init --lib` auto-generates `src/hq/py.typed` as an empty file
   - What's unclear: User left this to Claude's discretion
   - Recommendation: Include it — zero cost (empty file), enables type checking for downstream consumers, `uv init --lib` generates it by default. No reason to remove it.

---

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Python 3.10+ | Runtime | yes | 3.10.9 (anaconda) | — |
| uv | Project bootstrap + packaging | yes | 0.10.4 | pip + venv (slower) |
| tmux | SETUP-01 doctor check | yes | 3.6a | — (required) |
| iTerm2 | SETUP-01 doctor check + all phases | yes | Running | — (macOS only) |
| iTerm2 Python API | SETUP-01 D-10 | yes | Enabled (socket verified) | — |
| pytest | Test runner | yes | 9.0.2 (system) | uv run pytest (isolated) |
| hatchling | Build backend | no (globally) | — | uv installs via pyproject.toml automatically |
| typer 0.24.1 | CLI framework | no (globally) | — | `uv add typer` verified: installs correctly |
| rich 14.3.3 | Doctor output | no (globally) | — | `uv add rich` verified: installs correctly |
| `~/.config/hq/` | Config dir | no (not created) | — | Created on first run by `ensure_config()` |

**Missing dependencies with no fallback:** None — all missing packages install via `uv add`.

**Missing dependencies with fallback:** typer, rich, ruamel.yaml, pydantic, psutil, iterm2 — all absent from system anaconda Python, all available via `uv add`. uv isolates the project venv from system Python automatically.

---

## Sources

### Primary (HIGH confidence)
- iTerm2 connection.py source (github.com/gnachman/iTerm2) — `ConnectionRefusedError` + `sys.exit(1)` behavior, socket path `~/Library/Application Support/iTerm2/private/socket`, `run_until_complete` retry behavior [CITED: github.com/gnachman/iTerm2/blob/master/api/library/python/iterm2/iterm2/connection.py]
- Live environment probes (this session) — socket probe returns True, psutil detects iTerm2, ruamel.yaml preserves comments, Pydantic model_validate with defaults works, uv init generates correct src layout [VERIFIED: live bash tests]
- `uv init --lib --build-backend hatchling` output — exact pyproject.toml structure, auto-generated `py.typed`, no explicit packages config needed [VERIFIED: live uv init + wheel build]
- Typer docs — `no_args_is_help`, `is_eager`, `version_callback` pattern [CITED: typer.tiangolo.com/tutorial/options/version/]

### Secondary (MEDIUM confidence)
- Python Packaging User Guide — pyproject.toml hatchling + scripts entry points pattern [CITED: packaging.python.org/en/latest/guides/writing-pyproject-toml/]
- hatchling docs — `packages = ["src/pkg"]` equivalence to `only-include` + `sources` rewrite [CITED: hatch.pypa.io/latest/config/build/#artifacts]

### Tertiary (LOW confidence)
- None — all critical claims verified via live environment or official source

---

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — versions confirmed via live `uv add` output
- Architecture: HIGH — pyproject.toml scaffold verified via `uv init --lib` + wheel build; socket probe verified live
- Pitfalls: HIGH — iTerm2 `sys.exit` behavior verified from source code; ruamel.yaml comment preservation verified live

**Research date:** 2026-04-07
**Valid until:** 2026-07-07 (stable libraries; iTerm2 API socket path unlikely to change)
