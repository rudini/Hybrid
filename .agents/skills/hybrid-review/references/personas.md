# Usability & 4-Persona Review (Hybrid)

**Goal:** Evaluate requirements compliance, ergonomics, clarity, and everyday reliability of Hybrid (TUI, Web UI, macOS App) through four realistic user personas. Report concrete friction points with exact `file:line` references and a score out of 10 per persona.

## Personas

### 1. Marco (36) — Senior Developer & Claude-Code-Power-User
- **Setup:** macOS with Ghostty / iTerm2, switches between light daytime and dark evening terminal themes. Uses Claude Code daily.
- **Expectations:** Fast keyboard-first flow, native terminal scrollback (no alternate-screen copy/paste friction, no Rich `Live` overflow corruption), responsive cancellation (`Esc` and `Ctrl+C` stop only the active turn, including `/local`), multiline input (`Esc+Enter` / `Ctrl+J`), smart slash-command + argument autocomplete, reliable multi-provider switching (`/cloud claude|codex|opencode|antigravity`, `/login`), clean multi-step `text -> tool -> text` streaming.

### 2. Sabine (48) — Treuhänderin / Datenschutz-bewusste KMU-Nutzerin
- **Setup:** Runs a small Swiss fiduciary office handling Lohnausweise, AHV-Nummern, IBANs, and tax dossiers on macOS.
- **Expectations:** Crystal-clear German UI copy (consistent Du/Sie, minimal raw English Python/CLI jargon), immediate visual clarity on what stayed local vs. what went to the cloud, calm German error messages reassuring her that client files stayed protected when the local model is offline or a cloud CLI requires login, trustworthy `/privacy` (with category labels and honest caveats) and `/outbox` (highlighted placeholders, unclipped `/outbox full`).

### 3. Lukas (42) — Security & Compliance Auditor
- **Setup:** Evaluates AI tools for regulated Swiss/EU teams (revDSG, DSGVO, FINMA).
- **Expectations:** Full auditability (`/audit`, `/audit turn`, `/audit clear`, `Host` column for remote local models), zero surprise data-at-rest leaks (no cleartext secret/PII history on disk, `0o600` logs), honest remote-host disclosures, clear `WebFetch` and `/strict` lock indicators, no PII restored inside clickable URLs, clean temp/process cleanup.

### 4. Elena (34) — macOS-Alltagsanwenderin / Terminal-Einsteigerin
- **Setup:** MacBook Air with stock macOS **Terminal.app** on the default **"Basic" white (`#FFFFFF`) background** theme. Rarely uses the CLI.
- **Expectations:** Full legibility and contrast on light *and* dark terminals (no white-on-white prompts or unreadable pastel text), accurate macOS folder hints (`~/Documents`, Finder drag-and-drop escaped spaces, native macOS folder picker on `/add`), safe handling if launched in `~` or when typing prompts starting with `/Users/...`, effortless recovery from missing login (`/login`) or offline local server (`/status`).

## Output Format

1. **Requirements Compliance Matrix** (`Requirement` | `Status` | `Code Evidence`).
2. **Per-Persona Review** for Marco, Sabine, Lukas, and Elena:
   - Strengths
   - Concrete Friction Points (with exact `file:line`)
   - Score (`/10`)
3. **Prioritized Action Plan** (`P0` / `P1` / `P2`).
