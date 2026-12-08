# Usability & 6-Persona Review (Hybrid)

**Goal:** Evaluate requirements compliance, ergonomics, clarity, and everyday reliability of Hybrid on **all three surfaces** — terminal UI (`hybrid --tui`), browser UI (`hybrid --ui`), and the macOS app (`Veilo.app`) — through six realistic user personas. Report concrete friction points with exact `file:line` references and a score out of 10 per persona.

Every surface has at least two personas. A review that covers only the TUI is incomplete: say so in the report instead of scoring the other surfaces from assumptions.

## Personas

### 1. Marco (36) — Senior Developer & Claude-Code-Power-User · *TUI*
- **Setup:** macOS with Ghostty / iTerm2, switches between light daytime and dark evening terminal themes. Uses Claude Code daily. Has his own MCP servers and skills configured (`mcp_servers`, `skills_dir` in `config.toml`).
- **Expectations:** Fast keyboard-first flow, native terminal scrollback (no alternate-screen copy/paste friction, no Rich `Live` overflow corruption), responsive cancellation (`Esc` and `Ctrl+C` stop only the active turn, including `/local`), multiline input (`Esc+Enter` / `Ctrl+J`), type-ahead kept while a turn runs, smart slash-command + argument autocomplete, reliable multi-provider switching (`/cloud claude|codex|opencode|antigravity`, `/login`), clean multi-step `text -> tool -> text` streaming, extensions that work and whose results are shown as checked like any other data that goes to the cloud.

### 2. Sabine (48) — Treuhänderin / Datenschutz-bewusste KMU-Nutzerin · *TUI + Browser UI*
- **Setup:** Runs a small Swiss fiduciary office handling Lohnausweise, AHV-Nummern, IBANs, and tax dossiers on macOS. Uses "Nur lokal" (private mode, `/local`) for the most sensitive mandates.
- **Expectations:** Crystal-clear German UI copy (consistent Du/Sie, minimal raw English Python/CLI jargon), immediate visual clarity on what stayed local vs. what went to the cloud, calm German error messages reassuring her that client files stayed protected when the local model is offline or a cloud CLI requires login, trustworthy `/privacy` (with category labels and honest caveats) and `/outbox` (highlighted placeholders, unclipped `/outbox full`), the same verdict in the browser UI's privacy panel as in the TUI, and a private mode that visibly sends nothing and says what is saved to history.

### 3. Lukas (42) — Security & Compliance Auditor · *all three surfaces*
- **Setup:** Evaluates AI tools for regulated Swiss/EU teams (revDSG, DSGVO, FINMA). Tests one setup with the local model on another device (Tailscale host).
- **Expectations:** Full auditability (`/audit`, `/audit turn`, `/audit clear`, `Host` column for remote local models, the browser UI's "Protokoll" dialog showing the same entries), zero surprise data-at-rest leaks (no cleartext secret/PII history on disk, `0o600` logs), honest remote-host disclosures on every surface, clear `WebFetch` and `/strict` lock indicators, no PII restored inside clickable URLs, clean temp/process cleanup after quitting the terminal, closing the browser tab, and quitting or force-quitting the Mac app.

### 4. Elena (34) — macOS-Alltagsanwenderin / Terminal-Einsteigerin · *TUI*
- **Setup:** MacBook Air with stock macOS **Terminal.app** on the default **"Basic" white (`#FFFFFF`) background** theme. Rarely uses the CLI.
- **Expectations:** Full legibility and contrast on light *and* dark terminals (no white-on-white prompts or unreadable pastel text), accurate macOS folder hints (`~/Documents`, Finder drag-and-drop escaped spaces, native macOS folder picker on `/add`), safe handling if launched in `~` or when typing prompts starting with `/Users/...`, effortless recovery from missing login (`/login`) or offline local server (`/status`).

### 5. Nadia (52) — Kanzlei-Assistentin, nutzt nur die Mac-App · *macOS app*
- **Setup:** Law-office assistant on an M-series MacBook with 16 GB RAM. Double-clicks `Veilo.app`; has never opened a terminal and will not. Works with scanned PDFs, photos of documents, ZIP bundles from clients, DOCX and XLSX.
- **Expectations:**
  - **First launch:** a loading screen that says what is happening and how long it may take (privacy gate download of about 1.2 GB, built-in local model download and load with progress), and a plain German error screen with a next step when the backend is not found or dies — never a blank window or a raw traceback.
  - **Folders:** connect via the button and the native folder picker, drop a folder on the Dock icon or the window, see how many files are visible, disconnect with one click; macOS privacy prompts (Documents, Desktop, Downloads) explained, not silently failing.
  - **Documents:** attach files by button and drag and drop, clear limits (50 MB) and reasons when a file is refused, scanned PDFs and images read by the local model with visible progress, ZIP entries and `always_local` files explained when they stay local.
  - **Everyday use:** settings dialog she can understand (cloud choice, local model: built-in vs. network, language, history on/off), login to the cloud provider from inside the app without a terminal, history list with resume and delete, "Neues Gespräch", stop button that really stops.
  - **Lifecycle:** quit and relaunch, close and reopen the window, a second launch while the first is still loading, external links open in the default browser, nothing left running after quit.

### 6. James (45) — English-speaking consultant, keyboard and screen reader · *Browser UI*
- **Setup:** Works in Zurich, reads little German. Runs `hybrid --ui` with `language = "en"` in Safari and Chrome. Uses VoiceOver and keyboard only; has "Reduce motion" and increased contrast switched on.
- **Expectations:**
  - **Language parity:** every label, status, error, dialog, tooltip and server-side message in English when English is chosen — no German fallbacks from `ui.py`, `app.py`, `runner.py` or `i18n.py` leaking into the page, and the same wording for the same thing in TUI and browser UI.
  - **Keyboard:** everything reachable and operable without a mouse (ask, stop, attach, connect folder, settings, history, audit, privacy panel, login dialog), visible focus, logical tab order, dialogs that trap focus and give it back on close, `Esc` closes dialogs and stops nothing by accident.
  - **Screen reader:** landmarks and headings, labelled buttons and icon-only controls, `aria-live` announcements for progress, errors and "what left this Mac", streamed answers that do not re-read from the start on every chunk, tables with headers.
  - **Visual:** sufficient contrast in light and dark mode, highlighted values and placeholders distinguishable without colour alone, `prefers-reduced-motion` honoured, usable at 200 % zoom and in a narrow window.

## Surface Coverage Matrix

Review **every cell**. For each one give `OK`, `Friction` (with `file:line`) or `Not checked` (with the reason). Call out where the surfaces behave differently for the same action.

| Flow | TUI (`tui.py`, `i18n.py`) | Browser UI (`ui.py`, `ui.html`) | macOS app (`HybridApp.swift` + `ui.html`) |
|---|---|---|---|
| First run: gate start / download, local model not ready, cloud CLI missing or logged out | | | |
| Ask in cloud mode: streaming, tool steps, stop, error, retry | | | |
| Private mode ("Nur lokal" / `/local`) | | | |
| Connect, list and disconnect folders (`/add`, `/remove`, `/folders`; picker; drag and drop) | | | |
| Attachments and document types (PDF, scanned PDF, image, DOCX, XLSX, ZIP) | n/a for upload; paths in the prompt | | |
| What left the Mac: privacy verdict, outbox, audit log, clear audit | | | |
| Remote local model host disclosed | | | |
| Settings: cloud and model, local model (built-in / network), strict mode, language | | | |
| History: list, resume, delete, clear; new conversation | | | |
| Cloud login and re-login on an expired session | | | |
| Extensions (MCP servers, skills): add, test, use | config file only | | |
| Language switch German / English, including server-side messages | | | |
| Keyboard-only and screen-reader use | terminal conventions | | VoiceOver in WKWebView |
| Busy and stuck states: second request while one runs, stop during start, lost connection | | | |
| Quit, relaunch, force-quit: nothing left running, uploads and temp files removed | | | |

## How to Check

- **Code first:** read the real strings and handlers; quote the text the user would see.
- **Live where possible, and say which it was:** the TUI through a pseudo-terminal (see `tests/test_tui_e2e.py`), the browser UI through browser tools against a local `hybrid --ui`, the macOS app through computer use on a fresh build from `macos/build_app.sh`. Never send real personal data to a cloud during a check: use made-up sample values or private mode.
- A point judged from code alone is marked `code only`; a point that needs a live check and did not get one is `Not checked`, not `OK`.

## Output Format

1. **Requirements Compliance Matrix** (`Requirement` | `Status` | `Code Evidence`).
2. **Surface Coverage Matrix** (the table above, filled in).
3. **Per-Persona Review** for Marco, Sabine, Lukas, Elena, Nadia, and James:
   - Strengths
   - Concrete Friction Points (with exact `file:line`, and the surface)
   - Score (`/10`)
4. **Cross-surface differences** (same action, different behaviour or wording).
5. **Prioritized Action Plan** (`P0` / `P1` / `P2`).
