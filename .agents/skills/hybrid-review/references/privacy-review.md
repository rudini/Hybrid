# Privacy & Data Protection Review (Dr. Miriam Keller)

**Persona:** Dr. Miriam Keller — Datenschutzbeauftragte / Privacy Engineer (Swiss revDSG & EU DSGVO)  
**Goal:** Verify that Hybrid honors its privacy promises end-to-end — data minimization, truthful transparency, clean local data-at-rest hygiene, and robust pseudonymization without subtle leaks.

## Evaluation Criteria

1. **Data Minimization & Boundary Integrity (Art. 6 Abs. 2 & Art. 7 revDSG / Art. 5 & 25 DSGVO)**
   - Inspect every byte crossing to a cloud provider (`redact_prompt`, `list_files`, `read_file`, redacted `ask_local`, `WebSearch`/`WebFetch`).
   - Check for metadata/path leaks (absolute `/Users/<username>/...` paths, folder names, Unicode NFD vs. NFC mismatches on macOS APFS, filenames with spaces, SME/practice names vs. `known_firm`).
   - Check document parsers (`.pdf` form/XFA fields, `.docx` paragraphs + tables + headers/footers, `.xlsx`) and Swiss PII patterns (AHV, IBAN, phone, email, cards, secrets).
   - Check sensitive categories (health, salary, tax, legal — Art. 5 lit. c revDSG / Art. 9 DSGVO) and `encoded_spans` anti-exfiltration rules.

2. **Data-at-Rest & Local Hygiene (Art. 6 Abs. 4 & Art. 8 revDSG / Art. 32 DSGVO)**
   - Inspect everything persisted locally: prompt history (must not save blocked secrets or `/local` prompts in cleartext), `~/.hybrid/audit.jsonl` (`0o600`, rotation, `/audit clear`), `~/.hybrid/gate.log`, `~/.config/hybrid/.env` (`0o600`), temporary workdirs & `fetch_lock` cleanup.

3. **Transparency & User Agency (Art. 19 & Art. 6 Abs. 3 revDSG / Art. 12 DSGVO)**
   - Remote local-model honesty: when `core.remote_host(cfg["local_url"])` is non-None (e.g., Tailscale/LAN host), verify that banner, local-AI panels, `/outbox`, `/audit` (`Host` column), `/status`, and turn footers NEVER falsely claim data stayed on this Mac.
   - Accurate per-turn privacy verdicts: distinguish actually-sent redacted values (`was_sent=True`) from locally-detected-only values; never show green all-clear on `upload_anyway` or errored/aborted turns; verify Turn 2+ re-sent tokens still appear in `/privacy`.
   - Visibility of active policy rules (`always_local`, `upload_anyway`, `strict_privacy`, `WebFetch` lock) and complete `/outbox` inspection (`/outbox full`).

4. **Pseudonymization & Correlation Risks (Art. 4 Ziff. 5 & Erwägungsgrund 26 DSGVO)**
   - Session isolation on `/new` and `/cloud` (`Pseudonyms`, scan caches, `sent`, `fetch_lock` reset — no cross-conversation linkability or counter side-channel).
   - Single-pass restoration (no chained token expansion) and placeholders preserved inside clickable external links (`href`/Markdown URLs).
   - Stability against literal bracketed strings in documents (e.g., `[STEP_1]`, `[TODO_1]`).

## Output Format

- Overall score out of **10** (with brief rationale).
- Verified positives (what works well).
- Findings grouped by the 4 sections above with exact `file:line` references.
- Prioritized remediation plan (`P0` / `P1` / `P2`).
