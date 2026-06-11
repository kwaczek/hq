---
phase: quick-260611-dst
plan: 01
type: execute
wave: 1
depends_on: []
files_modified:
  - src/hq/sidebar.py
  - src/hq/sessions.py
  - tests/test_sidebar.py
  - tests/test_sessions.py
autonomous: true
requirements: [BUG-31]
must_haves:
  truths:
    - "A project named '[config]' renders literally and is not swallowed from display"
    - "A session label or prompt preview containing '[/]' renders without raising MarkupError"
    - "The sidebar Live loop survives rendering any externally-sourced string with bracket characters"
    - "Escaped markup is applied at render time, not stored in config/state"
  artifacts:
    - path: "src/hq/sidebar.py"
      provides: "render paths escape all externally-sourced strings before markup interpolation"
      contains: "from rich.markup import escape"
    - path: "src/hq/sessions.py"
      provides: "format_session_entry escapes prompt preview"
      contains: "escape"
    - path: "tests/test_sessions.py"
      provides: "test proving markup in prompt preview renders literally"
    - path: "tests/test_sidebar.py"
      provides: "test proving markup in labels/names renders without MarkupError"
  key_links:
    - from: "src/hq/sidebar.py render functions"
      to: "rich.markup.escape"
      via: "escape() wrapping proj.name, prof.name, session labels, rename_buffer, browser entries, prompt previews"
      pattern: "escape\\("
    - from: "src/hq/sessions.py format_session_entry"
      to: "rich.markup.escape"
      via: "escape(prompt_preview)"
      pattern: "escape\\("
---

<objective>
Fix bug #31: Rich markup injection from session content crashes the sidebar TUI.

Externally-sourced strings — prompt previews from JSONL, rename input buffers, session
labels, project names, and folder-browser entries — are interpolated raw into Rich markup
strings. A prompt containing `[/...]` raises `MarkupError` inside the `Live` loop and kills
the TUI; bracketed text like `[config]` is silently swallowed from display.

Fix: apply `rich.markup.escape()` to every externally-sourced string at render time (NOT
at storage time), mirroring the injection-safe approach inspector.py already uses for
T-04-11.

Purpose: Make the sidebar robust against arbitrary content in project names, session
labels, conversation prompts, and filesystem paths.
Output: Hardened render paths in sidebar.py and sessions.py, plus regression tests.
</objective>

<execution_context>
@$HOME/.claude/get-shit-done/workflows/execute-plan.md
@$HOME/.claude/get-shit-done/templates/summary.md
</execution_context>

<context>
@.planning/STATE.md

@src/hq/sidebar.py
@src/hq/sessions.py
@src/hq/inspector.py

<interfaces>
<!-- The fix imports and uses rich.markup.escape, which returns a string with
     literal-rendering markup metacharacters escaped (e.g. "[" -> "\["). -->

From rich.markup:
```python
def escape(markup: str) -> str: ...  # escapes "[" so Rich renders it literally
```

Render sites consuming externally-sourced strings (audited — fix ALL, not just cited lines):

sidebar.py:
- L288, L474, L555, L597: `profile.name` / `prof.name` in profile header markup
- L296: session `display` label in CONFIRM_DELETE prompt
- L300: `profile.projects[pidx].name` in CONFIRM_DELETE prompt
- L481, L565, L573, L607, L619: `proj.name` in PROJECT_LIST / menu markup
- L496, L669, L745: `display_label` / `pname` in session node text
- L642, L666: `state.rename_buffer` in RENAME_INPUT overlay
- L644, L727, L810, L831: `marquee_text(proj.name, ...)` output (`display_name`)
- L672, L748: `marquee_text(node_text, ...)` where node_text embeds project name + label
- L911, L913: folder-browser `entry` strings
- L924-929: `prompt_preview` from `info.last_prompt` in `_format_resume_entry`

sessions.py:
- L118-128: `prompt_preview` from `info.last_prompt` in `format_session_entry`

Escaping rule: escape the raw value, then truncate/marquee the escaped result is WRONG
(could split a "\[" escape). Correct order: truncate/marquee the RAW string first, THEN
escape the final display substring immediately before markup interpolation.
</interfaces>
</context>

<tasks>

<task type="auto" tdd="true">
  <name>Task 1: Escape prompt previews in sessions.py and sidebar.py resume entries</name>
  <files>src/hq/sessions.py, src/hq/sidebar.py, tests/test_sessions.py</files>
  <behavior>
    - format_session_entry with last_prompt="fix [/] bug" returns a string where the
      "[/]" is escaped (contains "\[/]") and does NOT raise MarkupError when rendered
      via rich.console.Console with a capture.
    - format_session_entry with last_prompt="[config] thing" renders the literal text
      "[config]" (not swallowed) when printed through a Rich Console.
    - _format_resume_entry (sidebar.py) escapes prompt_preview identically.
    - The style/prefix markup tags ([bold]/[dim]) remain functional (not escaped).
  </behavior>
  <action>
    In src/hq/sessions.py: add `from rich.markup import escape` to imports. In
    format_session_entry, after computing `prompt_preview` (the truncated/newline-stripped
    substring at L118-121), wrap it: `prompt_preview = escape(prompt_preview)` before the
    f-string interpolation at L125-128. Do NOT escape the em-dash fallback differently —
    escaping the em dash is harmless, so escape uniformly.

    In src/hq/sidebar.py: add `from rich.markup import escape` to the rich imports block
    (near L19-23). In `_format_resume_entry` (L920-930), escape `prompt_preview` after
    truncation at L924 and before interpolation at L927-929.

    Order matters: truncate the RAW prompt to [:30] first, THEN escape — so the 30-char
    limit applies to source characters, and escaping the final substring can't be cut
    mid-sequence.

    In tests/test_sessions.py: add tests near the existing format_session_entry tests
    (~L244+). Use `rich.console.Console(file=io.StringIO())` and render the returned
    markup via `console.print(result)` / `Text.from_markup(result)` — assert it does not
    raise MarkupError and that the captured output contains the literal bracketed text.
    Add cases for "[/]" (the crashing case) and "[config]" (the swallowed case).
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sessions.py -x -q</automated>
  </verify>
  <done>format_session_entry and _format_resume_entry escape prompt previews; new tests prove "[/]" renders without MarkupError and "[config]" renders literally; all sessions tests pass.</done>
</task>

<task type="auto" tdd="true">
  <name>Task 2: Escape all remaining externally-sourced strings across sidebar render paths</name>
  <files>src/hq/sidebar.py, tests/test_sidebar.py</files>
  <behavior>
    - A project named "[config]" renders literally in PROJECT_LIST / multi-profile tree
      (Text.from_markup of the built label does not swallow it).
    - A session label "[/]" in CONFIRM_DELETE, session node, and rename overlay renders
      without raising MarkupError.
    - A rename_buffer containing "[" renders literally in the RENAME_INPUT overlay.
    - A folder-browser entry named "[dir]" renders literally.
    - A profile name "[x]" renders literally in the profile header.
    - Building the tree via render_sidebar (or the individual _render_* helpers) with such
      values does not raise MarkupError.
  </behavior>
  <action>
    Using the audited site list in the <interfaces> block, wrap every externally-sourced
    value in `escape(...)` immediately before it is embedded into a markup f-string. Apply
    to: `profile.name`/`prof.name` (L288, L474, L555, L597), session `display`/`display_label`
    and `pname` (L296, L496, L669, L745), `proj.name` in delete prompt and list labels
    (L300, L481, L565, L573, L607, L619), `state.rename_buffer` (L642, L666), folder-browser
    `entry` (L911, L913).

    For `marquee_text` outputs (L644, L727, L810, L831 and the node_text marquee at L672,
    L748): keep marquee operating on the RAW string (truncation logic depends on real
    char counts), then escape the marquee RESULT before interpolation. Example:
    `display_name = escape(marquee_text(proj.name, state.marquee_tick))`. For node_text
    that concatenates `proj.name` + `display_label` then marquees, escape the final
    marquee output (escape once, at the end) — do not double-escape.

    Do NOT escape the structural markup tags ([bold], [dim], [bold red], badges, color
    names) — only the interpolated content values. Do NOT store escaped strings back into
    state.session_labels, config, or rename_buffer — escaping is render-time only (the
    _apply_rename / save_session_labels paths at L944-950 must keep storing raw values).

    In tests/test_sidebar.py: add a test class/functions that construct a SidebarState +
    Profile/Project with markup-laden names ("[config]", "[/]", "[x]") and call the
    relevant _render_* helpers (or render_sidebar). Render the resulting Tree through a
    Rich Console capture and assert (a) no MarkupError raised, (b) literal bracket text
    present in output. Cover at minimum: project name in PROJECT_LIST, session label in a
    session node, rename_buffer in RENAME_INPUT, and a browser entry in ADD_PROJECT.
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sidebar.py -x -q</automated>
  </verify>
  <done>All audited sidebar render sites escape externally-sourced values at render time; marquee output is escaped after truncation; stored state remains raw; new tests prove markup-laden project names, session labels, rename buffers, and browser entries render without MarkupError and display literally; all sidebar tests pass.</done>
</task>

<task type="auto">
  <name>Task 3: Full regression run and lint</name>
  <files>src/hq/sidebar.py, src/hq/sessions.py</files>
  <action>
    Run the full test suite to confirm no render path regressed (the structural markup
    tags must still apply styling). Run ruff to confirm the new `escape` imports are used
    and formatting is clean. Fix any unused-import or ordering lint errors.
  </action>
  <verify>
    <automated>cd /Users/miro/Workspace/PERSONAL/hq && python -m pytest tests/test_sidebar.py tests/test_sessions.py -q && ruff check src/hq/sidebar.py src/hq/sessions.py</automated>
  </verify>
  <done>Full sidebar + sessions test suites pass; ruff reports no errors on the two modified modules.</done>
</task>

</tasks>

<verification>
- `python -m pytest tests/test_sidebar.py tests/test_sessions.py -q` passes.
- New tests assert no MarkupError for "[/]" and literal rendering for "[config]".
- `ruff check src/hq/sidebar.py src/hq/sessions.py` clean.
- Manual grep confirms no escaped strings written into state/config (escape only at render f-strings).
</verification>

<success_criteria>
- Every externally-sourced string (project names, profile names, session labels, prompt
  previews, rename buffers, folder-browser entries) is passed through `rich.markup.escape()`
  at render time before markup interpolation.
- marquee_text truncation operates on raw strings; escaping applied to the final display
  substring only.
- Stored values (session_labels, config, rename_buffer) remain unescaped.
- Regression tests prove "[/]" no longer crashes and "[config]" no longer disappears.
</success_criteria>

<output>
After completion, create `.planning/quick/260611-dst-fix-bug-31-escape-rich-markup-in-externa/260611-dst-SUMMARY.md`
</output>
