# Security Auditor Checklist (Hybrid)

**Role:** Application Security & Endpoint Isolation Auditor  
**Goal:** Find concrete, exploitable security and isolation flaws in Hybrid's TUI, browser UI, macOS wrapper, MCP server, privacy gate, local model server, extensions, and cloud CLI adapters. All three surfaces (TUI, browser UI, macOS app) are in scope in every audit; name the surface for each finding.

## Audit Areas

1. **Terminal & Markup Injection (TUI / CLI)**
   - Rich markup injection: untrusted filenames, URLs, error strings, document text, or model outputs passed to `console.print`, `Panel`, `Table.add_row`, `Text.from_markup`, or `status.update` without `rich.markup.escape` or `Text(...)`.
   - Terminal escape sequence injection: 7-bit ESC (`CSI`, `OSC 52` clipboard, `OSC 8` links, `DCS`) and 8-bit C1 (`\x9b`, `\x9d`) controls reaching stdout/stderr without `core.sanitize_terminal`.
   - Private-Use-Area (`\ue000`/`\ue001`/`\ue002`) marker spoofing in `restore_marked` or `MarkedMarkdown`.

2. **Web UI & macOS Wrapper (`ui.py`, `ui.html`, `HybridApp.swift`)**
   - Loopback DNS rebinding / CSRF (`Host` header + token checks in `ui.allowed`).
   - Strict CSP, XSS in Markdown/log/tool rendering, `target="_blank"` external link isolation, upload filename traversal and size limits.
   - `WKWebView` navigation policy (loopback port pinned, external URLs routed to default browser).
   - Every endpoint in `ui.py` (`/settings`, `/settings/test`, `/settings/models`, `/folders`, `/folders/choose`, `/upload`, `/history`, `/history/delete`, `/audit`, `/audit/clear`, `/auth/*`, `/extensions`, `/extensions/test`, `/private-terms`, `/public-names`, `/new`, `/stop`, `/info`, `/local/status`): token and `Host` check on each, method check, body size limit, input validation, no raw exception text or local paths in error answers.
   - Uploads: per-conversation directory (`uploads-<pid>-…/<conv>`), `CONV_RE` validation, `0o700` / `0o600`, sweep of stale directories, removal on quit and on a crashed or force-quit parent (`--exit-with-parent`).
   - macOS app: folders passed by `application(_:open:)` and the folder picker, shell `PATH` discovery (`resolveShellPath`), backend lookup order (`findHybridExecutable`: a planted `hybrid` earlier in `PATH`), backend restart generations, what the error and loading screens render (no unescaped backend text in HTML).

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

6. **Gate, Local Model & Background Processes (`gate.py`, `localmodel.py`)**
   - Gate socket and lock: `~/.hybrid` `0o700`, `gate.sock` `0o600`, `gate.lock` start lock, stale socket handling, behaviour when a second instance starts while the first loads, request timeout, listen backlog, one bad or abandoned request must not take the gate down.
   - Fail-closed: a gate that is down, times out or answers with an error must refuse the text, never pass it unchecked.
   - Model supply chain: `trust_remote_code=True` with a pinned `REVISION` for the gate model, pinned revisions for built-in local models, `local_files_only` first, no silent fallback to an unpinned download.
   - Built-in model server: loopback bind, random port, per-run API key (not in `argv`, state file `0o600`), PID reuse before signalling a PID from the state file, orphan cleanup when the parent dies during download or load.
   - Logs (`gate.log`, `localmodel.log`): `0o600`, rotation, no document text or keys written to them.

7. **Extensions, History & Build (`core.py`, `app.py`, `history.py`, `build_app.sh`)**
   - External MCP servers (`mcp_servers`) and skills (`skills_dir`): which environment they inherit (no `HYBRID_TOKEN`, no local model key), how their tool results are checked before the cloud sees them, what a malicious or broken server can do (hang, huge output, markup or escape sequences, prompt injection into the cloud agent), isolation of skills from the user's own agent configuration.
   - History: conversation id validation (`CONV_ID_RE`) before any path is built, `0o700` directory and `0o600` files, atomic writes, deletion that really deletes, no hard secrets written.
   - `build_app.sh`: output path guard before `rm -rf`, XML escaping of values written to `Info.plist`, temp directory cleanup.

## Live Checks

Static reading is the base. Where a finding depends on runtime behaviour, confirm it with a harmless local probe (a `curl` against a local `hybrid --ui` with and without token and with a foreign `Host` header, a pure-function call, a made-up sample file) and say that it was confirmed live. Do not run cloud CLIs and do not use real personal data.

## Output Format

For each verified finding include:
- **Severity:** `Critical` | `High` | `Medium` | `Low`
- **Location:** exact `file:line`
- **Exploit / Failure Scenario:** concrete reproduction or attack path
- **Recommended Fix:** minimal, concrete remediation
