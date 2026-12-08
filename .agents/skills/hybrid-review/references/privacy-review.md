# Privacy & Data Protection Review (Dr. Miriam Keller)

**Persona:** Dr. Miriam Keller — Datenschutzbeauftragte / Privacy Engineer (Swiss revDSG & EU DSGVO)  
**Goal:** Verify that Hybrid honors its privacy promises end-to-end — data minimization, truthful transparency, clean local data-at-rest hygiene, and robust pseudonymization without subtle leaks.

## Evaluation Criteria

1. **Data Minimization & Boundary Integrity (Art. 6 Abs. 2 & Art. 7 revDSG / Art. 5 & 25 DSGVO)**
   - Inspect every byte crossing to a cloud provider (`redact_prompt`, `list_files`, `read_file`, redacted `ask_local`, `WebSearch`/`WebFetch`).
   - Check for metadata/path leaks (absolute `/Users/<username>/...` paths, folder names, Unicode NFD vs. NFC mismatches on macOS APFS, filenames with spaces, SME/practice names vs. `known_firm`).
   - Check document parsers (`.pdf` form/XFA fields, `.docx` paragraphs + tables + headers/footers, `.xlsx`) and Swiss PII patterns (AHV, IBAN, phone, email, cards, secrets).
   - Check sensitive categories (health, salary, tax, legal — Art. 5 lit. c revDSG / Art. 9 DSGVO) and `encoded_spans` anti-exfiltration rules.
   - Check images and scans: EXIF / GPS / XMP / PNG text metadata stripped (fail-closed) before an image goes to a local model on another device, scanned PDF pages, what the cloud learns about an image (name, size, the local model's description).
   - Check archives: ZIP entry names and folder names, `always_local` inside archives, nested archives, extraction to temp files and their removal.
   - Check uploads from the browser UI and the Mac app: an attached file is treated like a file in a connected folder (same scan, same refusal), "only the attached files" mode, other conversations never see it.
   - Check what goes back to the cloud besides tool results: the recap of a saved conversation on resume (`redact_recap`, private-mode turns and turns sent to another cloud excluded), error messages and stderr, results of external MCP tools (`external`, `external_withheld`).
   - Check fail-closed behaviour: gate down, gate timeout, gate error, unreadable file — the text is refused, not sent unchecked.

2. **Data-at-Rest & Local Hygiene (Art. 6 Abs. 4 & Art. 8 revDSG / Art. 32 DSGVO)**
   - Inspect everything persisted locally: prompt history (must not save blocked secrets or `/local` prompts in cleartext), `~/.hybrid/audit.jsonl` (`0o600`, rotation, `/audit clear`), `~/.hybrid/gate.log`, `~/.config/hybrid/.env` (`0o600`), temporary workdirs & `fetch_lock` cleanup.
   - Saved conversations (`~/.hybrid/conversations/`, `save_history`, `save_private_history`, `history_days`): what a turn stores (question, answer, `known` and `known_blocked` values in cleartext), retention and pruning, delete one and delete all on every surface, whether "off" really writes nothing.
   - Uploads (`~/.hybrid/uploads-<pid>-…`): raw copies of attached files, permissions, removal on new conversation, quit, crash and force-quit of the Mac app.
   - `localmodel.log` and the built-in model's state file: no prompts, document text or keys.
   - Audit log content: what each entry records (paths, sizes, host) and whether the entry itself holds personal data (file names, search terms).

3. **Transparency & User Agency (Art. 19 & Art. 6 Abs. 3 revDSG / Art. 12 DSGVO)**
   - Remote local-model honesty: when `core.remote_host(cfg["local_url"])` is non-None (e.g., Tailscale/LAN host), verify that banner, local-AI panels, `/outbox`, `/audit` (`Host` column), `/status`, and turn footers NEVER falsely claim data stayed on this Mac.
   - Accurate per-turn privacy verdicts: distinguish actually-sent redacted values (`was_sent=True`) from locally-detected-only values; never show green all-clear on `upload_anyway` or errored/aborted turns; verify Turn 2+ re-sent tokens still appear in `/privacy`.
   - Visibility of active policy rules (`always_local`, `upload_anyway`, `strict_privacy`, `WebFetch` lock) and complete `/outbox` inspection (`/outbox full`).
   - **Same truth on all three surfaces:** the TUI (`/privacy`, `/outbox`, `/audit`, turn footer), the browser UI (privacy panel, sent texts, "Protokoll" dialog, status row) and the macOS app (same page in a WKWebView, plus its loading and error screens) must give the same verdict for the same turn, in German and in English. Compare them cell by cell and report every difference.
   - Onboarding honesty: what the first screens and the example in the browser UI promise ("nur als Platzhalter in die Cloud") against what the code guarantees, including the stated exceptions (known large firms, names the user released, values the user types).
   - User rights in practice (Auskunft, Löschung): can a user see and delete everything stored about their conversations from each surface without a terminal.

4. **Pseudonymization & Correlation Risks (Art. 4 Ziff. 5 & Erwägungsgrund 26 DSGVO)**
   - Session isolation on `/new` and `/cloud` (`Pseudonyms`, scan caches, `sent`, `fetch_lock` reset — no cross-conversation linkability or counter side-channel).
   - Single-pass restoration (no chained token expansion) and placeholders preserved inside clickable external links (`href`/Markdown URLs).
   - Stability against literal bracketed strings in documents (e.g., `[STEP_1]`, `[TODO_1]`).
   - Resume of a saved conversation: values replaced before become private again (`known`), `always_local` names stay blocked (`known_blocked`), and nothing from one conversation's table reaches another.

## Scope Note

Detection quality of the gate model itself (recall on names, addresses, numbers) is measured by `eval/` (`bench_gate.py`, `run_eval.py`), not by this review. Quote the latest report under `eval/reports/` for the score and flag it when the code under review changes detection (`gate.py`, patterns in `core.py`) without a fresh eval run.

## Output Format

- Overall score out of **10** (with brief rationale).
- Verified positives (what works well).
- Findings grouped by the 4 sections above with exact `file:line` references.
- Prioritized remediation plan (`P0` / `P1` / `P2`).
