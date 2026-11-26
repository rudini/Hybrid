# Security Auditor Checklist (Hybrid)

**Role:** Application Security & Endpoint Isolation Auditor  
**Goal:** Find concrete, exploitable security and isolation flaws in Hybrid's TUI, browser UI, macOS wrapper, MCP server, privacy gate, and cloud CLI adapters.

## Audit Areas

1. **Terminal & Markup Injection (TUI / CLI)**
   - Rich markup injection: untrusted filenames, URLs, error strings, document text, or model outputs passed to `console.print`, `Panel`, `Table.add_row`, `Text.from_markup`, or `status.update` without `rich.markup.escape` or `Text(...)`.
   - Terminal escape sequence injection: 7-bit ESC (`CSI`, `OSC 52` clipboard, `OSC 8` links, `DCS`) and 8-bit C1 (`\x9b`, `\x9d`) controls reaching stdout/stderr without `core.sanitize_terminal`.
   - Private-Use-Area (`\ue000`/`\ue001`/`\ue002`) marker spoofing in `restore_marked` or `MarkedMarkdown`.

2. **Web UI & macOS Wrapper (`ui.py`, `ui.html`, `HybridApp.swift`)**
   - Loopback DNS rebinding / CSRF (`Host` header + token checks in `ui.allowed`).
   - Strict CSP, XSS in Markdown/log/tool rendering, `target="_blank"` external link isolation, upload filename traversal and size limits.
   - `WKWebView` navigation policy (loopback port pinned, external URLs routed to default browser).

3. **Path, Symlink & macOS APFS Bypasses (`core.py`, `ui.py`, `app.py`)**
   - Case-insensitive APFS bypasses on macOS (`~/library`, uppercase `always_local` filenames, `DENIED_HOME_DIRS`).
   - Symlink escape & symlinked glob prefixes (`/tmp` vs `/private/tmp`) in `resolve()` and `matches()`.
   - Parent traversal (`..`) in `list_files` globs before filtering.
   - Hidden files (`.env`, `.git`, `.ssh`, `.agents`) blocked everywhere.

4. **Cloud Adapter & Hook Isolation (`agy_hook.py`, `app.py`)**
   - `agy_hook.py` fail-closed behavior, conflicting argument aliases (`ServerName`/`server_name`, `Path`/`path`), strict scoping of `call_mcp_tool` and built-in `read_file` schema allowlist.
   - `fetch_lock` enforcement across `claude`, `antigravity`, `codex`, `opencode` (and `strict_privacy` WebSearch lock).
   - Secret hygiene: `HYBRID_TOKEN` never exposed in process `argv` (`ps aux`); `0o600` atomic writes for config/env/audit/MCP files (no `0o644` TOCTOU window); no cleartext secrets persisted to disk (`tui_history`, temp files).

5. **Concurrency & Process Lifecycle (`runner.py`, `app.py`, `tui.py`)**
   - Thread safety of `Pseudonyms` and `Session` during parallel MCP tool calls.
   - `busy` lock ordering, `stop()` races, `SIGTERM` → `SIGKILL` escalation, zombie reaping, orphaned child processes on abnormal exit, immediate `local_chat` socket cancellation.

## Output Format

For each verified finding include:
- **Severity:** `Critical` | `High` | `Medium` | `Low`
- **Location:** exact `file:line`
- **Exploit / Failure Scenario:** concrete reproduction or attack path
- **Recommended Fix:** minimal, concrete remediation
