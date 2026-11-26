---
name: hybrid-review
description: >-
  Run structured Security, Privacy (revDSG/DSGVO), and 4-Persona Usability reviews for the Hybrid
  project (TUI, browser UI, macOS app, privacy gate, and cloud adapters). Use when the user asks
  for a security audit, privacy review, usability review, persona review, or full quality review of
  Hybrid changes or features.
---

# Hybrid Multi-Perspective Review

Orchestrates up to three independent parallel reviews — **Security Audit**, **Privacy & Data Protection Review (revDSG/DSGVO)**, and **4-Persona Usability Review** — and synthesizes verified findings into a prioritized report.

## Reference Checklists

- Security Auditor: [security-audit.md](./references/security-audit.md)
- Privacy & Data Protection Expert (Dr. Miriam Keller): [privacy-review.md](./references/privacy-review.md)
- Usability & 4 Personas (Marco, Sabine, Lukas, Elena): [personas.md](./references/personas.md)

## Procedure

1. **Determine scope:**
   - Default scope: full review across all three perspectives (`Security`, `Privacy`, `Usability/Personas`).
   - If the user asks for a subset (e.g., *"nur Privacy-Experte"* or *"nur Personas"*), launch only the requested reviewer(s).
   - Identify the target files (typically `hybrid/tui.py`, `hybrid/runner.py`, `hybrid/app.py`, `hybrid/core.py`, `hybrid/gate.py`, `hybrid/ui.py`, `hybrid/ui.html`, `hybrid/agy_hook.py`, `macos/HybridApp.swift`, or the user's specified diff/feature).

2. **Launch parallel read-only `research` subagents:**
   - Invoke one `research` subagent per selected perspective in the same turn so they inspect the codebase independently without anchoring on each other.
   - Instruct each subagent to:
     - Read its reference checklist from `.agents/skills/hybrid-review/references/`.
     - Inspect the actual target files in `/Users/rogerrudin/projects/Hybrid`.
     - Report **only verified findings** backed by exact file paths, line numbers, concrete failure/exploit scenarios, severity (`Critical` / `High` / `Medium` / `Low`) or score (`/10`), and actionable fixes.

3. **Synthesize the report:**
   - Merge findings into a structured Markdown report (as a user-facing artifact when running a multi-perspective review):
     1. Requirements Compliance Matrix (if requirements are under test)
     2. Security Audit Summary (sorted by severity)
     3. Privacy & Data Protection Review (score `/10`, revDSG/DSGVO findings, data-at-rest & boundary checks)
     4. 4-Persona Usability Review (per-persona strengths, friction points, score `/10`)
     5. Deduplicated, prioritized action plan (`P0` / `P1` / `P2`)

4. **Verify after fixes (when the user asks to remediate):**
   - Add targeted regression tests in `tests/test_runner_tui.py`, `tests/test_tui_e2e.py`, `tests/test_agy.py`, `tests/test_core.py`, or `tests/test_ui.py`.
   - Run all test suites and confirm zero regressions before updating the report.
