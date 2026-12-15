# Abnahmetests (Playwright + playwright-bdd, Screenplay)

Die Szenarien beschreiben, was **der Treuhänder** mit Veilo erreichen will: Fragen stellen, ohne dass Mandantendaten in die Cloud gelangen. Die Features sind auf Deutsch (`# language: de`), eines pro Seite oder Bereich, und laufen auf den Oberflächen `@web`, `@desktop` (die Mac-App) und `@tui`.

## Ausführen

```bash
npm ci && python3 -m venv .venv-e2e && .venv-e2e/bin/pip install "mcp>=1.12,<2" "pypdf>=5" "python-docx>=1.1" "rich>=13" "prompt-toolkit>=3.0" "huggingface_hub>=0.20"   # einmalig, wie in CI
npm run test:e2e                                   # alle Oberflächen
npm run test:e2e:web | :desktop | :tui             # eine Oberfläche
npx bddgen && npx playwright test -g "Szenarioname"
npm run test:e2e:wip                               # nur @wip
npm run lint:e2e && npm run typecheck:e2e          # Schichtregeln und Typen
```

- `VEILO_PYTHON` zeigt auf den Python-Interpreter (Standard: ein venv im Checkout, sonst `python3`; in CI `python`).
- Für `@desktop` wird WebKit verwendet, weil die Mac-App ein WKWebView ist. Wo nur Chromium installiert ist: `VEILO_DESKTOP_BROWSER=chromium`.
- Für `@tui` wird `/add` ohne Pfad nicht getestet. Dieser Befehl öffnet den Ordnerdialog nur unter macOS (osascript).

## Eine Veilo-Instanz pro Szenario

`stack/veilo_e2e.py` startet für jedes Szenario einen echten Veilo-Prozess. Er bekommt ein eigenes `HOME` mit eigener `config.toml`, eigenem Verlauf und eigenem Protokoll. Die Tests erreichen keinen echten Dienst. An deren Stelle treten Stand-ins:

| Stand-in | ersetzt | gesteuert über `veilo.*` (fixtures/veilo.ts) |
|---|---|---|
| `stand_in_gate.py` | das PII-Modell (Filter für Personen und Adressen) | `gateFinds`, `gateFails` |
| `local_model.py` | das lokale Modell (OpenAI-kompatibel) | `localModel` |
| `fake_cloud.py` | `claude`, `codex`, `opencode`, `agy`, `osascript` | `cloudAnswers`, `cloudLoggedIn`, `cloudLogin`, `cloudNotInstalled`, `picker` |

- Was die Cloud gesehen hat, steht in `.e2e/cloud-seen.jsonl` (`veilo.seen()`). Das ist die Grundlage aller Datenschutz-Prüfungen.
- **Der PATH ist versiegelt.** Jedes Verzeichnis, das eine echte Cloud-CLI enthält, wird entfernt. Lockere diese Regel nie: Sonst findet Veilo z. B. ein installiertes `claude` und schickt Testfragen an den echten Dienst.
- PDF-, Word-, Excel-, Bild- und ZIP-Dateien erzeugt `stack/make_document.py` im echten Format aus dem Text des Schritts (`im Ordner … liegt "bilanz.pdf" mit "…"`; ein leerer Text in einer `.pdf` ergibt einen Scan ohne Textebene).
- Pfade in Fragen bildest du mit `veilo.pathOf(datei)`. Für den ersten verbundenen Ordner ist das ein relativer Pfad, für weitere Ordner `@<ordner>/datei`.

## Schichten

`eslint.config.js` erzwingt die Schichtregeln ohne Ausnahmen. Ein Akteur (`treuhaender`, `fremdeWebseite`) führt Aktivitäten aus (`attemptsTo`) und beantwortet Fragen (`sees`).

| Schicht | enthält |
|---|---|
| `features/` | was, nicht wie: kein «klickt», «Button» oder «Feld» |
| `steps/` | rufen Tasks und Fixtures auf und fragen über den Akteur (`sees(q).toBe(…)`). Kein Playwright, kein `expect()`, keine Targets oder Interactions. Prüfe zuerst, ob es den Schritt schon gibt: `grep -rn "Given(\|When(\|Then(" steps`. |
| `tasks/` | Fachliche Aktivitäten. Mit `throughSurface({ web, tui, desktop? })` wählen sie die Umsetzung je nach Fähigkeit des Akteurs. |
| `questions/` | Was der Akteur herausfindet, als Werte. **Fragen warten nie**: Das Warten übernimmt `sees` mit `expect.poll`. |
| `targets/web`, `targets/tui` | benannte Locators bzw. Bildschirmmuster |
| `screenplay/` | `Actor`; die Fähigkeiten `BrowseTheWeb`, `UseTheTerminal`, `UseTheMacApp`, `SendRequests`, `ObserveTheStandIns`; Interactions und Questions. Nur hier wird Playwright oder das PTY gesteuert. |
| `fixtures/` | `veilo` (die Instanz samt Stand-ins), `treuhaender` (die passende Fähigkeit je Projekt) |

Regeln:

- **Negative Prüfungen brauchen einen positiven Anker.** Prüfe zuerst, dass die Antwort da ist, und erst dann, dass etwas *nicht* angezeigt oder *nicht* an die Cloud gesendet wurde.
- Die TUI wird über `pty_bridge.py` und `@xterm/headless` gelesen. `Terminal.idle` wartet auf die Eingabezeile (`❯`), `Terminal.submit` sendet mehrzeilige Eingaben mit Esc+Enter.
- Die Mac-App wird emuliert (`screenplay/mac-app.ts`): `window.webkit.messageHandlers` und das Abfangen externer Links werden vor dem ersten Seitenaufbau installiert. Gespeicherte Dateien und extern geöffnete Links sammelt `UseTheMacApp`.
