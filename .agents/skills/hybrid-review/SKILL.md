---
name: hybrid-review
description: >-
  Run structured Security, Privacy (revDSG/DSGVO), and 6-Persona Usability reviews for the Hybrid
  project (TUI, browser UI, macOS app, privacy gate, and cloud adapters). Use when the user asks
  for a security audit, privacy review, usability review, persona review, or full quality review of
  Hybrid changes or features.
---

# Hybrid Multi-Perspective Review

Orchestrates up to three independent parallel reviews — **Security Audit**, **Privacy & Data Protection Review (revDSG/DSGVO)**, and **6-Persona Usability Review** — and synthesizes verified findings into a prioritized report.

## Reference Checklists

- Security Auditor: [security-audit.md](./references/security-audit.md)
- Privacy & Data Protection Expert (Dr. Miriam Keller): [privacy-review.md](./references/privacy-review.md)
- Usability & 6 Personas (Marco, Sabine, Lukas, Elena, Nadia, James): [personas.md](./references/personas.md)

## Procedure

1. **Determine scope:**
   - Default scope: full review across all three perspectives (`Security`, `Privacy`, `Usability/Personas`).
   - If the user asks for a subset (e.g., *"nur Privacy-Experte"* or *"nur Personas"*), launch only the requested reviewer(s).
   - Identify the target files (typically `hybrid/tui.py`, `hybrid/i18n.py`, `hybrid/runner.py`, `hybrid/app.py`, `hybrid/core.py`, `hybrid/gate.py`, `hybrid/localmodel.py`, `hybrid/history.py`, `hybrid/ui.py`, `hybrid/ui.html`, `hybrid/agy_hook.py`, `macos/HybridApp.swift`, `macos/build_app.sh`, or the user's specified diff/feature).
   - **All three surfaces are always in scope:** terminal UI (`hybrid --tui`), browser UI (`hybrid --ui`) and the macOS app (`Veilo.app`). A review of a single surface is only valid when the user asked for exactly that; otherwise each perspective covers all three and names the surface for every finding.

2. **Launch parallel read-only `research` subagents:**
   - Invoke one `research` subagent per selected perspective in the same turn so they inspect the codebase independently without anchoring on each other.
   - Instruct each subagent to:
     - Read its reference checklist from `.agents/skills/hybrid-review/references/`.
     - Inspect the actual target files in `/Users/rogerrudin/projects/Hybrid`.
     - Report **only verified findings** backed by exact file paths, line numbers, the surface (TUI / browser UI / macOS app / backend), concrete failure/exploit scenarios, severity (`Critical` / `High` / `Medium` / `Low`) or score (`/10`), and actionable fixes.
     - Fill in the Surface Coverage Matrix from `personas.md` (usability reviewer) and state for every checklist area whether it was checked and found sound, checked with findings, or not checked.

3. **Live checks of the three surfaces (main agent, after the code review):**
   - Subagents review from code. The main agent then confirms the top findings and the coverage matrix on running software, as far as the session's tools allow:
     - **TUI:** `PYTHONPATH=. python tests/test_tui_e2e.py`, plus a pseudo-terminal session for the flows under review.
     - **Browser UI:** start `hybrid --ui --no-open --no-cwd`, open its URL with browser tools; check both languages, keyboard-only use, console errors.
     - **macOS app:** build with `macos/build_app.sh <scratch path>/Veilo.app`, launch it, inspect it with computer use (loading screen, main window, folder picker, settings, quit and relaunch).
   - Use made-up sample values or private mode; never send real personal data to a cloud, and do not stop a gate or app the user is working with without saying so.
   - Anything that could not be checked live is listed as `Not checked` with the reason (for example a missing macOS permission), never reported as passed.

4. **Synthesize the report:**
   - Merge findings into a structured Markdown report (as a user-facing artifact when running a multi-perspective review):
     1. Requirements Compliance Matrix (if requirements are under test)
     2. Security Audit Summary (sorted by severity)
     3. Privacy & Data Protection Review (score `/10`, revDSG/DSGVO findings, data-at-rest & boundary checks)
     4. 6-Persona Usability Review (per-persona strengths, friction points, score `/10`)
     5. Surface Coverage Matrix (TUI / browser UI / macOS app per flow: `OK`, `Friction`, `Not checked`) and cross-surface differences
     6. What was checked live and what was judged from code only
     7. Deduplicated, prioritized action plan (`P0` / `P1` / `P2`)

5. **Verify after fixes (when the user asks to remediate):**
   - Add targeted regression tests in `tests/test_runner_tui.py`, `tests/test_tui_e2e.py`, `tests/test_agy.py`, `tests/test_core.py`, or `tests/test_ui.py`.
   - Run all test suites and confirm zero regressions before updating the report.
