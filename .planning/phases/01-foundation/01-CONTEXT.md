# Phase 1: Foundation - Context

**Gathered:** 2026-04-07
**Status:** Ready for planning

<domain>
## Phase Boundary

Project scaffold, config system, and `hq doctor` precondition checks. The project is installable via pip and the environment is verifiable before any feature code runs. No UI, no profiles, no sessions — just the skeleton and health check.

</domain>

<decisions>
## Implementation Decisions

### Package Structure
- **D-01:** Use src layout (`src/hq/`) with hatchling build backend — import isolation catches packaging bugs before distribution
- **D-02:** Organize modules by concern: `cli.py` (Typer app + entry point), `config.py` (load/save/validate YAML), `doctor.py` (precondition checks), `models.py` (Pydantic schemas)
- **D-03:** Tests in top-level `tests/` directory, mirroring `src/hq/` structure — stays out of distributed package

### Config Schema
- **D-04:** Config includes `schema_version: 1` and `profiles: []` — Pydantic fills missing fields with defaults, enabling future migration
- **D-05:** Auto-create `~/.config/hq/config.yaml` on first run of any `hq` command if missing — zero friction, no init step
- **D-06:** Reject and halt on invalid config — show Pydantic validation errors with clear fix guidance, never run with bad config
- **D-07:** Always preserve user comments in YAML on write — ruamel.yaml round-trip is the whole reason we chose it over PyYAML

### Doctor Output
- **D-08:** Rich checklist format with ✓/✗ per check, colored output — scannable like `brew doctor`
- **D-09:** Binary exit codes only: 0 = all pass, 1 = any failure
- **D-10:** Live iTerm2 Python API connection test — actually try `iterm2.Connection` to catch "API not enabled" early
- **D-11:** Show actionable fix instructions on each failure (e.g., "Enable Python API in iTerm2 > Preferences > General > Magic")

### CLI Entry Point
- **D-12:** Bare `hq` (no subcommand) shows Typer help — lists available subcommands. Phase 2 changes this to launch the full UI.
- **D-13:** Include `hq --version` flag from Phase 1 — standard CLI pattern, Typer supports with one line
- **D-14:** Subcommand name is `hq doctor` — matches PROJECT.md, familiar from brew/flutter doctor
- **D-15:** Phase 1 ships only `hq doctor` + `--version` — no other subcommands until Phase 2

### Claude's Discretion
- Whether to include `py.typed` marker and basic type stubs in Phase 1
- Exact tmux version requirement threshold
- Internal module naming and import structure details

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project specifications
- `.planning/PROJECT.md` — Core value, constraints, key decisions, context about existing hooks and session data
- `.planning/REQUIREMENTS.md` — SETUP-01 (doctor checks) and SETUP-02 (config validation) are the Phase 1 requirements
- `.planning/ROADMAP.md` — Phase 1 success criteria defining what "done" means

### Stack decisions
- `CLAUDE.md` §Technology Stack — Locked stack choices: Python >=3.10, Typer 0.24, Rich 14.3, ruamel.yaml 0.19, Pydantic v2, psutil 7.2, iterm2 2.14, uv, hatchling

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- No existing code — greenfield project. BRIEF.md is the only non-planning file.

### Established Patterns
- No patterns yet — Phase 1 establishes the patterns all later phases follow
- Stack patterns defined in CLAUDE.md: `iterm2.run_until_complete(main, True)`, ruamel.yaml round-trip, Pydantic v2 model validation

### Integration Points
- User has existing Claude Code hooks (`status-hook.sh`) and statusline scripts — Phase 4 will integrate with these
- User has `~/.claude/projects/` JSONL session data — Phase 3 will read these for session resume

</code_context>

<specifics>
## Specific Ideas

No specific requirements — open to standard approaches. User consistently chose recommended options, indicating trust in standard Python packaging and CLI conventions.

</specifics>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope.

</deferred>

---

*Phase: 01-foundation*
*Context gathered: 2026-04-07*
