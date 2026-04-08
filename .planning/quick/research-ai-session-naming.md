# Research: AI-Generated Session Names in HQ Sidebar

**Researched:** 2026-04-08
**Domain:** Claude Code `claude -p` pipe mode, JSONL session parsing, asyncio subprocess, Python concurrency
**Confidence:** HIGH (all core claims verified by direct testing in this session)

---

## Summary

AI-generated 4-word session names via `claude -p` are **feasible but come with a hard constraint: ~8-10 second latency per call**. The feature is worth building if the UX model defers the AI name (show truncated message first, swap when AI responds), debounces aggressively, and limits calls to once-per-session.

Two key discoveries change the design:

1. **The `slug` field in JSONL is NOT useful for this purpose.** Claude Code assigns whimsical animal codenames (`cozy-prancing-porcupine`, `mossy-bubbling-stream`) to sessions, but only after the conversation has grown significantly (appears at line 37+ in the smallest observed session). These are random identifiers, not semantic summaries.

2. **`--no-session-persistence` consistently hangs.** Tested in asyncio and synchronously — it never completes. Use `--no-session-persistence` only if there is a known fix; otherwise accept that each `claude -p` call creates a small (~30KB) session JSONL file in the project's claude directory. This is a minor annoyance (pollutes session list) but not a blocker.

**Primary recommendation:** Use `asyncio.create_subprocess_exec` with a `concurrent.futures.ThreadPoolExecutor`-compatible pattern to spawn `claude -p` calls in the background. Show the existing truncated-message label immediately, replace with AI name when the subprocess completes (~8-10s). Debounce: only generate once per session (cache in `session_labels`, skip if already has a non-truncated AI label).

---

## Finding 1: `claude -p` Mechanics [VERIFIED: direct testing]

**Command:** `claude -p "prompt text"` — non-interactive, prints response and exits.

**Key flags:**
- `-p` / `--print` — non-interactive mode, required
- `--model haiku` or `--model sonnet` — model alias override
- `--no-session-persistence` — **broken in tested environment, hangs indefinitely**. Do not use.
- `--output-format text|json|stream-json` — defaults to `text`, which is what we want
- `--tools ""` — disables all tools (tested, works, but does not reduce latency meaningfully)

**Latency (measured in this environment):**
| Scenario | Latency |
|----------|---------|
| First call (cold) | ~26s |
| Warm calls (subsequent) | ~8-9s |
| Two concurrent warm calls | ~10s wall time (parallel) |
| With `--model haiku` | ~9-11s (no improvement observed) |
| With `--no-session-persistence` | Hangs indefinitely (timeout > 90s) |

**Session file creation:** Each `claude -p` call **creates a new `.jsonl` session file** in the project directory it runs in (based on `cwd`). To avoid polluting the target project's session list, run with `cwd='/tmp'` or a dedicated temp directory. This was verified: running with `cwd='/tmp'` produced no JSONL in `/tmp`'s claude dir (no claude project dir was created there).

**Model used by default:** Whatever the user's current Claude Code default is (Sonnet in this session). Specifying `--model haiku` did not measurably reduce latency in tests.

**New session vs reuse:** Each `claude -p` call is a fresh session. It does not reuse the calling Claude Code session's context.

---

## Finding 2: Transcript Access and Size [VERIFIED: direct inspection]

**JSONL structure (fields that matter):**
- `type: "user"` with non-list `content` — real user messages
- `type: "last-prompt"` with `lastPrompt` field — the most recent user prompt (already used by `get_session_topic`)
- `type: "system"` with `slug` field — whimsical animal codename, NOT a semantic title

**File sizes observed:**
- Small sessions (fresh): 9-30 lines, 14-30KB
- Medium sessions: 54-170 lines, 100-670KB
- Large sessions: 300-440 lines, 1.1-2.6MB

**Context extraction for naming:** We do NOT need to send the full JSONL. The optimal context for a 4-word name is:
```python
def extract_naming_context(jsonl_path: Path, max_messages: int = 3) -> str:
    """Extract first N real user messages for AI naming prompt."""
    messages = []
    for line in jsonl_path.read_text().splitlines():
        try:
            e = json.loads(line)
            if e.get("type") != "user" or e.get("isMeta", False):
                continue
            msg = e.get("message", {})
            content = msg.get("content") if isinstance(msg, dict) else e.get("content")
            if not isinstance(content, str):
                continue
            if "<command-name>" in content or "<task-notification>" in content:
                continue
            cleaned = content.strip().replace("\n", " ")
            if cleaned:
                messages.append(cleaned[:200])
                if len(messages) >= max_messages:
                    break
        except (json.JSONDecodeError, KeyError):
            continue
    return " | ".join(messages)
```

This extracts at most 3 messages × 200 chars = ~600 chars of context. The naming prompt total is under 1KB.

**The `slug` field verdict:** The animal codenames (`cozy-prancing-porcupine`, `mossy-bubbling-stream`) appear after many tool-use exchanges, not at session start. They are random identifiers used by Claude Code internally — not semantic titles. Do not use them.

---

## Finding 3: Background Execution Pattern [VERIFIED: direct testing]

The sidebar's poll loop uses `time.sleep`-based blocking via `time.monotonic()` checks — it is **not an async event loop**. Looking at the run_sidebar structure, the loop is synchronous with blocking I/O. This means we cannot use `asyncio.create_subprocess_exec` directly.

**Recommended pattern: ThreadPoolExecutor fire-and-forget**

```python
import concurrent.futures
import subprocess
from pathlib import Path

# Module-level thread pool (1-2 workers is plenty)
_naming_executor = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="ai-namer")

# Per-window pending futures
_pending_names: dict[str, concurrent.futures.Future] = {}

def _run_claude_naming(context: str) -> str | None:
    """Blocking function, runs in thread pool."""
    prompt = (
        "Reply with exactly 4 words (no punctuation) that describe what this "
        "coding session is working on.\n\n"
        f"Session context: {context}"
    )
    try:
        result = subprocess.run(
            ["claude", "-p", prompt],
            capture_output=True,
            text=True,
            timeout=20,
            cwd="/tmp",  # avoid polluting project JSONL directory
        )
        if result.returncode == 0:
            return result.stdout.strip()[:50]
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass
    return None


def _request_ai_label(window_name: str, jsonl_path: Path) -> None:
    """Submit AI naming request if not already pending."""
    if window_name in _pending_names:
        if not _pending_names[window_name].done():
            return  # already in flight
    context = extract_naming_context(jsonl_path)
    if not context:
        return
    _pending_names[window_name] = _naming_executor.submit(_run_claude_naming, context)


def _collect_ai_labels(state: SidebarState) -> None:
    """Collect completed AI label futures and update session_labels."""
    done = [wn for wn, f in _pending_names.items() if f.done()]
    for wn in done:
        future = _pending_names.pop(wn)
        try:
            label = future.result()
            if label and wn not in state.manual_labels:
                state.session_labels[wn] = label
        except Exception:
            pass
```

**Integration point in `_resolve_session_labels`:**

```python
def _resolve_session_labels(state, profile, poller=None):
    # ... existing JSONL extraction (keep for instant fallback) ...
    
    # After assigning truncated label, also request AI name if:
    # 1. This window doesn't have a manual label
    # 2. The current label looks like a truncated message (< 35 chars, not already AI-named)
    # 3. The session has more than 1 real user message (worth naming)
    _AI_LABEL_CACHE: set[str]  # module-level set of windows that already got AI names
    
    for window_name, project_name in state.active_windows.items():
        if window_name in state.manual_labels:
            continue
        if window_name in _AI_LABEL_CACHE:
            continue  # already named, don't re-request
        # ... resolve jsonl_path ...
        _request_ai_label(window_name, jsonl_path)
    
    _collect_ai_labels(state)  # collect any completed futures
```

**UX during the ~8-10s wait:** The existing truncated-message label shows immediately (the current behavior). When `_collect_ai_labels` fires in a subsequent poll cycle (2s poll interval, so ~4-5 cycles after request), the label swaps to the AI-generated name.

---

## Finding 4: Rate Limiting and Debouncing [VERIFIED: latency tests]

**Cost concern:** `claude -p` uses whatever auth the user has configured (OAuth/API key). At default model (Sonnet), a 600-char prompt + 4-word response is roughly 150-200 input tokens + 5 output tokens. At Sonnet pricing that is negligible per call (fractions of a cent). Haiku would be ~10x cheaper but latency is not improved.

**Concurrency:** Two concurrent `claude -p` calls run in true parallel (~10s wall time vs ~8-9s each). The `ThreadPoolExecutor(max_workers=2)` handles this.

**Recommended debounce strategy:**

1. **Once per session:** Generate AI name exactly once per window_name. Cache in `_AI_LABEL_CACHE: set[str]`. Never regenerate unless the session is closed and reopened.
2. **Min messages threshold:** Only trigger AI naming if `user_msg_count >= 2` (session has at least one real exchange). For brand-new sessions with 0-1 messages the first user message as label is fine.
3. **No periodic re-summarization:** The current "last user message" label updates every 2s. The AI name should be stable once set — the session identity doesn't change as the conversation continues.
4. **Timeout:** 20s subprocess timeout. If claude -p doesn't respond in 20s, fall back to the truncated-message label permanently (add to `_AI_LABEL_CACHE` with no AI name).

---

## Finding 5: Alternative Approaches

### Option A: `claude -p` (Recommended) [VERIFIED]
- No new dependency
- Uses existing auth
- ~8-10s latency, fire-and-forget is fine
- Creates session files in `/tmp` area (innocuous)
- **Use this**

### Option B: Direct Anthropic API (httpx or `anthropic` SDK)
- **Not viable without adding a dependency.** `anthropic` SDK is not in pyproject.toml. Adding it adds ~15MB and requires the user to have `ANTHROPIC_API_KEY` set, which may not be true for OAuth users.
- Potential latency: 1-2s for Haiku via direct API — would be strictly better if the dependency were acceptable
- **Verdict:** Skip for now. If `anthropic` is added in future, this is the upgrade path.

### Option C: Local/rule-based (first 4 meaningful words)
- Zero latency, zero cost
- Quality: poor for short/vague messages ("go", "y", "fix it") and messages starting with XML tags
- Example output: "can you do a" for "can you do a brainstorm..."
- **Verdict:** Use as the ultimate fallback if `claude -p` is not found/fails, but don't prefer it over the current 30-char truncation.

### Option D: Use the `slug` field from JSONL
- The slug (`cozy-prancing-porcupine`) is a random animal codename assigned by Claude Code internally
- It appears only after several tool-use exchanges (not immediately)
- Whimsical but not semantic — "fluffy-mapping-quail" tells you nothing about what the session does
- Fresh sessions have no slug at all
- **Verdict:** Not useful for session naming.

---

## Integration Point: Exact Code Location

In `sidebar.py`, the change touches three areas:

**1. Module level (new):** `_naming_executor`, `_pending_names`, `_AI_LABEL_CACHE`

**2. `_resolve_session_labels` (extend):**
```
# After existing label = get_session_topic(...) block, add:
if label is not None and window_name not in _AI_LABEL_CACHE:
    _request_ai_label(window_name, target_jsonl_path)
_collect_ai_labels(state)
```

The `target_jsonl_path` is already computed inside `_resolve_session_labels` (the `target` variable in `get_session_topic`), but currently not returned. Either refactor `get_session_topic` to also return the resolved path, or re-resolve it in `_resolve_session_labels` after calling `get_session_topic`.

**3. Window cleanup (extend `_rebuild_active_windows`):**
```python
# When a window is removed from active_windows:
_AI_LABEL_CACHE.discard(wname)
_pending_names.pop(wname, None)
```

---

## Common Pitfalls

### Pitfall 1: Session file pollution
`claude -p` creates a session JSONL in the cwd's claude project directory. Running it from the project directory adds entries to the project's session list.
**Fix:** Always run `claude -p` with `cwd="/tmp"`.

### Pitfall 2: `--no-session-persistence` hangs
This flag consistently hangs when `claude -p` is called from inside a running Claude Code session. Unknown cause (possibly IPC conflict with the parent session).
**Fix:** Do not use `--no-session-persistence`. Accept session file creation in `/tmp`.

### Pitfall 3: Cold start latency
First `claude -p` call in a fresh environment takes ~26s. Subsequent calls take ~8-10s.
**Fix:** The fire-and-forget pattern with deferred label swap handles this gracefully. Consider triggering the first call early (on sidebar start) to warm things up.

### Pitfall 4: Re-naming on every poll cycle
If `_AI_LABEL_CACHE` is not persistent across the run, every sidebar restart will re-fire AI naming for all sessions.
**Fix:** `_AI_LABEL_CACHE` is module-level (lives for the sidebar process lifetime). On restart, labels are regenerated — acceptable since the process restarts infrequently.

### Pitfall 5: ThreadPoolExecutor in Rich Live context
Rich's `Live` context captures stdout. Subprocesses in threads write to stdout/stderr — confirm they use `capture_output=True` and never print directly. The `subprocess.run(..., capture_output=True)` pattern is correct.

---

## Open Questions

1. **Should AI names update when the session continues after naming?**
   - Proposal: No. Lock the name after first generation. The user can manually rename if they want.

2. **What if `claude` binary is not in PATH?**
   - Detect with `shutil.which("claude")` at sidebar start. If None, disable AI naming silently and use the existing truncated-message approach.

3. **Does `--model haiku` have different rate limits?**
   - Not investigated. If rate limiting becomes an issue, `haiku` is the natural first mitigation. [ASSUMED]

---

## Sources

- [VERIFIED: direct testing in this session] — `claude --help` output, latency measurements via `asyncio.create_subprocess_exec` and Python timing
- [VERIFIED: direct inspection] — JSONL files in `~/.claude/projects/-Users-miro-Workspace-PERSONAL-hq/`, slug field analysis across 25 session files
- [VERIFIED: codebase grep] — `_resolve_session_labels`, `get_session_topic`, `SidebarState`, poll cycle in `run_sidebar` — all read directly from source

**Confidence breakdown:**
- `claude -p` mechanics: HIGH — direct testing with timing
- JSONL content/sizes: HIGH — inspected 25 real session files
- Asyncio/threading integration: HIGH — pattern is standard Python stdlib
- `haiku` cost/rate limits: LOW — not verified, ASSUMED to be cheaper
