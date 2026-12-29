# Threat model: Veilo
<!-- threat-model-format: 1 -->

Draft written from the code on 2026-12-15. Statements marked (assumed) are not in the repository: an owner must confirm
or correct them. This file is a draft until an owner has read it.

## System
Veilo is a single-user Mac app (package and command `veilo`) that answers questions about the user's own files.
A cloud AI command-line tool (Claude Code, Codex, OpenCode or Antigravity) plans and searches the web; it has no file
access of its own and reaches files only through a local MCP server on 127.0.0.1. A local model (built-in MLX model or an
OpenAI-compatible server) reads the files. A Privacy Gate (PII-Tracer plus checksum patterns) replaces private values
with placeholders before any text leaves the Mac, and Veilo restores them in the answer. It ships as a Homebrew formula
with `Veilo.app` (Swift WKWebView wrapper around the browser UI). `tests/`, `eval/`, `site/` and `docs/` do not ship.
Deployment facts: one user per installation; every server binds to 127.0.0.1 only; the Mac may have other local users
and processes (assumed); the local model may run on another device reached over Tailscale, which the user confirms.

## Principals
- P1 Document and web author: whoever wrote a file in a connected folder, an attachment, a ZIP entry, a web page or
  search result. Controls: file contents, file and archive entry names, image and PDF bytes, web text the cloud reads.
  Trusted for: nothing. Their text reaches both models and can carry instructions (prompt injection).
- P2 Cloud AI provider and agent: the cloud CLI and the model behind it. Controls: every argument of the MCP tools
  (`list_files`, `read_file`, `ask_local`, `mcp_tools`, `mcp_call`, `load_skill`), its web searches and fetches.
  Trusted for: planning and web research on placeholder text; not for private values or file access. Can be steered by P1.
- P3 Web pages in the user's browser: any origin can send requests to 127.0.0.1 ports. Controls: request path, body,
  Host only through DNS rebinding. Trusted for: nothing.
- P4 Other local processes and other users of the Mac (assumed). Controls: connections to loopback ports, files in
  shared temporary directories, the process list. Trusted for: nothing.
- P5 External MCP servers the user connected: their tool results. Trusted for: nothing unless marked `local = true`.
- P6 Local model: reads unredacted content. Trusted with the data; its output is untrusted text shaped by P1.
- P7 The user: chooses folders, settings, block lists and MCP servers. Trusted.
- P8 Upstream sources: PyPI packages in `uv.lock`, Hugging Face models at pinned revisions, Homebrew, GitHub Actions.

## Assets
- A1 Private values and contents of the user's files (names, AHV numbers, IBANs, addresses, health and pay data).
- A2 Files outside connected folders: `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/Library`, `~/.config/veilo`, hidden files.
- A3 Secrets: cloud CLI sessions, the local model API key, MCP server credentials, the UI and MCP bearer tokens.
- A4 The audit log as a true record of what left the Mac, and the saved conversation history.

## Wanted
- W1 A private value or file content leaves the Mac without its placeholder: to the cloud AI, a search engine, a fetched
  web page, or a non-local MCP server (missed redaction path, restore in the wrong direction, encoding). Where: S1, S2, S4.
- W2 The cloud AI or file content (P1, P2) reads a file outside the connected folders or on the block list. Where: S1, S5.
- W3 Prompt injection carries shared file content out after the web lock should hold (WebFetch, MCP, search query).
  Where: S1, S4.
- W4 A web page or local process (P3, P4) drives the UI or MCP server without the token, or reads its answers. Where: S1, S3, S7.
- W5 Text leaves the Mac without an audit log entry, or the entry understates what left. Where: S1, S4. (assumed)
- W6 A file from P1 stops or exhausts the app (decompression bombs, huge PDFs, ZIP bombs, regex backtracking). Where: S5. (assumed)

## Not wanted
- N1 A single value that PII-Tracer does not recognise as private. Reason: detection is best effort and stated so.
  Source: README "What Veilo does not promise". A value of a checksum pattern (IBAN, AHV, card) that slips is wanted (W1).
- N2 Names of well-known large companies, or released `public_names`, that the user types and that go out as typed.
  Reason: intended behaviour. Source: README.
- N3 A local model on another device reading files unredacted. Reason: the user confirms trust. Source: README, settings.
- N4 Codex opening web pages in the same answer after file contents were shared (from the next question on, web is off). Reason: known limit of that CLI. Source: README.
- N5 A value that an exception in `veilo/gate.py` `clean` leaves readable on purpose: clock times and weekdays,
  timetable entries, workplaces and destinations, device codes, fractions, hotlines, job mailboxes, dates of job starts,
  festivals and deliveries, contact details in a complete company imprint. Reason: replacing them makes harmless documents
  less useful. Accepted: times, timetable entries, device codes and fractions stay readable even when the text names a person.
  Source: README. Still wanted (W1): a value that gets out although a guard of its exception should have held, such as an
  event date next to a detected person, AHV number, card or secret.

## Validation
- V1 A W1/W3 finding names the input (file, prompt or tool call), the principal that controls it, and the code path to
  the point where the text leaves the Mac (`Session._release`, `release_external`, `run_cloud`, `mcp_call`), and shows
  that the value is not replaced on that path.
- V2 A W2 finding names the path argument and shows that `core.resolve` or `core.matches` accepts it.
- V3 Tests run without models: `PYTHONPATH=. python tests/test_core.py`, `tests/test_ui.py`, `tests/test_vision.py`,
  `tests/test_extensions.py`. The gate's recall is measured by `eval/` (`python -m eval.bench_gate`).

## Surfaces
### S1 Cloud tool server (MCP)
- paths: `veilo/app.py`
- reached by: P2, P1 (through P2), P4 (loopback port)
- input: tool names and arguments, glob patterns, paths, tasks for the local model, MCP server and tool names
- invariants:
  - I1 Every text returned to the cloud passes the gate and redaction. Enforced: `veilo/app.py` `Session._release`, `Session.release_external`.
  - I2 Every HTTP request to the MCP server carries the per-run bearer token. Enforced: `veilo/app.py` `serve` (inner `app`, `hmac.compare_digest`).
  - I3 Files on `always_local` are neither read for the cloud nor given to the local model in an `ask_local` answer. Enforced: `veilo/app.py` `Session.read_file`, `Session.ask_local`.
  - I4 A file the gate cannot check counts as sensitive and stays local. Enforced: `veilo/app.py` `Session.read_file`.
  - I5 A non-local MCP server gets no restored real values and is refused once file contents were shared. Enforced: `veilo/app.py` `serve` `mcp_call`.
- sinks: text returned to the cloud CLI; arguments sent to external MCP servers

### S2 Privacy Gate and pseudonyms
- paths: `veilo/core.py`, `veilo/gate.py`
- reached by: P1 (file text), P2 (prompts and arguments)
- input: any text bound for the cloud
- invariants:
  - I6 Values of the checksum patterns (IBAN, AHV, card) are replaced regardless of the model. Enforced: `veilo/core.py` `regex_spans`, `Pseudonyms.redact`.
  - I7 The gate socket is reachable only by the user. Enforced: `veilo/gate.py` (socket 0600 in `~/.veilo` 0700).
  - I8 The PII-Tracer model loads only at the pinned revision. Enforced: `veilo/gate.py` `REVISION`.
- sinks: the redacted text itself

### S3 Browser UI server
- paths: `veilo/ui.py`, `veilo/ui.html`, `veilo/runner.py`
- reached by: P7 (browser), P3, P4
- input: HTTP requests on a loopback port: questions, uploads, settings, folder choices, MCP server definitions
- invariants:
  - I9 Every route checks the Host header and the per-run token. Enforced: `veilo/ui.py` `allowed`, `Handler._authorized`.
  - I10 The page never receives the stored API key. Enforced: `veilo/ui.py` `public_settings`.
  - I11 A folder the user connects is never the home folder, a drive's top level, a hidden folder or a blocked folder. Enforced: `veilo/ui.py` `folder_ok`.
- sinks: settings file, MCP server commands that later run, folder roots of the session

### S4 Cloud CLI launch and web lock
- paths: `veilo/app.py`, `veilo/agy_hook.py`
- reached by: P2, P1 (through P2)
- input: the cloud's tool calls and streamed output
- invariants:
  - I12 The Claude CLI gets only web tools and the veilo MCP server. Enforced: `veilo/app.py` `cloud_command` (`--tools`, `--strict-mcp-config`).
  - I13 Antigravity runs only allow-listed tools; anything else is denied. Enforced: `veilo/agy_hook.py` `decide`.
  - I14 After file contents were shared, WebFetch is refused for the rest of the conversation. Enforced: `veilo/app.py` `cloud_command` (fetch lock hook).
- sinks: web requests of the cloud CLI; the answer shown to the user with restored values

### S5 File readers and local model
- paths: `veilo/app.py`, `veilo/localmodel.py`, `veilo/core.py`
- reached by: P1, P2 (path choice), P6
- input: file bytes (txt, md, csv, docx, xlsx, pdf, images, ZIP), file names, archive entry names
- invariants:
  - I15 Every path resolves inside a connected folder, outside hidden and blocked folders, after symlinks. Enforced: `veilo/core.py` `resolve`.
  - I16 Images are checked for format and size before they reach a model. Enforced: `veilo/app.py` `read_image`.
  - I17 Built-in models load only at pinned revisions. Enforced: `veilo/localmodel.py` `TIERS`.
- sinks: the local model's context; text handed on to S1

### S6 History, audit log and terminal UI
- paths: `veilo/history.py`, `veilo/tui.py`
- reached by: P7, P4
- input: conversation turns, conversation ids
- invariants:
  - I18 History is opt-in and stored in a 0700 folder with 0600 files under a validated id. Enforced: `veilo/history.py` `_valid_id`, `_ensure_dir`.
- sinks: files under `~/.veilo`

### S7 macOS app
- paths: `macos/**`
- reached by: P7, P3 (links in answers)
- input: navigation requests inside the web view
- invariants:
  - I19 The web view stays on the local UI; every other link opens in the default browser. Enforced: `macos/VeiloApp.swift` `decidePolicyFor`.
- sinks: the WKWebView session, `NSWorkspace.open`

### S8 Build and release
- paths: `Formula/**`, `.github/workflows/**`, `pyproject.toml`, `uv.lock`
- reached by: P8
- input: package archives, workflow events
- invariants:
  - I20 The formula installs exactly the locked versions, checked against their hashes. Enforced: `Formula/veilo.rb` `install` (`--require-hashes`).
- sinks: the installed app on users' Macs

## Global invariants
- G1 Nothing the gate has not checked leaves the Mac, except files on `upload_anyway`. Enforced: `veilo/app.py` `Session._release`.
- G2 Every text that leaves the Mac is written to the audit log (assumed for web searches). Enforced: `veilo/app.py` `Session.audit`.
