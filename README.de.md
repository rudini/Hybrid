# Veilo

[English](README.md) · **Deutsch** · [Webseite](https://rudini.github.io/Hybrid/) · [Anleitung](https://rudini.github.io/Hybrid/anleitung.html)

Veilo ist eine Mac-App für Fragen an die eigenen Unterlagen. Eine Online-KI plant die Arbeit und sucht im Web,
ein Modell auf dem Mac liest die Dateien, und ein lokaler Privacy Gate entscheidet, was den Mac verlassen darf.
Erkannte Namen, AHV-Nummern, Konten und Adressen gehen nur als Platzhalter wie `[PERSON_1]` hinaus; die echten
Werte setzt Veilo erst in der Antwort wieder ein und markiert sie gelb.

App, Terminal, Webseite und Anleitung gibt es auf Deutsch, Englisch, Französisch und Italienisch.

![Veilo beantwortet eine Frage zu einem Lohnausweis](docs/veilo_sneak_peek.png)

## Drei Oberflächen

| | Start | |
|---|---|---|
| **Mac-App** (Desktop) | aus Dock oder Launchpad, oder `open -a Veilo` | eigenes Fenster; Dateien ins Fenster ziehen |
| **Browser** (Web) | `veilo --ui` | dieselbe Oberfläche in Safari, Chrome oder Firefox, nur auf 127.0.0.1 erreichbar |
| **Terminal** (TUI) | `veilo --tui` | für die Arbeit im Terminal; Shift+Tab wechselt auf «Nur lokal», `/help` zeigt die Befehle |

Alle drei nutzen denselben Privacy Gate, dasselbe Protokoll, dieselben Einstellungen und denselben Schalter
«Nur lokal». Der Homebrew-Cask installiert die App zusammen mit dem Befehl `veilo`. Eine einzelne Frage ohne
Oberfläche: `veilo "…"` (siehe [Benutzung](#benutzung)).

## So läuft eine Frage

1. **Lokal gelesen.** Die Online-KI hat keinen eigenen Dateizugriff. Sie bekommt über einen lokalen MCP-Server
   die Werkzeuge `list_files`, `read_file` und `ask_local`, die nur in verbundenen Ordnern lesen.
   Den Inhalt liest das lokale Modell, auch PDF, Word, Excel, Scans und Fotos.
2. **Geprüft.** Bevor Text den Mac verlässt, sucht der Privacy Gate darin nach privaten Werten:
   [PII-Tracer](https://huggingface.co/perplexity-ai/PII-Tracer) (MIT, auf eine feste Revision gepinnt) und feste
   Muster mit Prüfsummen für IBAN, AHV und Kreditkarten. Dateien mit starken Funden gibt `read_file` gar nicht an
   die Cloud weiter; sie liest nur das lokale Modell.
3. **Nur Platzhalter.** Die Online-KI arbeitet mit `[PERSON_1]`, `[IBAN_1]` usw.
4. **Wieder eingesetzt.** Die Antwort kommt zurück, Veilo ersetzt die Platzhalter durch die echten Werte.

Jeder Text, der an die Online-KI, eine Suchmaschine oder eine Webseite geht, steht mit Zeichenzahl und Anzahl
ersetzter Werte im Protokoll (`~/.veilo/audit.jsonl`, in der App unter «Protokoll»).

Mit **Nur lokal** (`--local`, in der App ein Schalter) antwortet allein das lokale Modell; an die Online-KI geht nichts.

Mit **Freigabe vor dem Senden** (Einstellungen, `review_outgoing = true`) zeigen App und Browser jeden Text, bevor er
an die Online-KI geht, genau so, wie sie ihn bekäme: Platzhalter schwarz, alles andere so, wie es dasteht. Sie können
weitere Stellen markieren, die ersetzt werden sollen (mit «immer ersetzen» auch in allen späteren Gesprächen), den
Text senden oder zurückhalten. Ein Text, den niemand innert 25 Minuten freigibt, bleibt auf dem Mac. Im Terminal:
`/review on` (`--save` speichert es); dort tippen Sie die Stelle ein, die ersetzt werden soll.

## Was Veilo nicht verspricht

- Die Prüfung ist best effort. Was sie nicht als privat erkennt, geht unverändert an die Online-KI.
- Harmlose Angaben wie Uhrzeiten, Fahrpläne, Hotlines oder das Impressum einer Firma bleiben absichtlich lesbar. Im
  Zusammenhang kann auch eine Uhrzeit etwas verraten, zum Beispiel bei einem Arzttermin.
- Namen bekannter Grossunternehmen, die Sie selbst tippen, und Namen, die Sie freigegeben haben (`public_names`),
  bleiben lesbar.
- Läuft das lokale Modell auf einem anderen Gerät, liest dieses Ihre Dateien ungeschwärzt. Das Protokoll führt
  dann auch jede gelesene Datei auf.
- Sobald Dateiinhalte im Gespräch sind, öffnen Claude und Antigravity keine Webseiten mehr. Codex kann das in
  derselben Antwort noch; ab der nächsten Frage ist das Web bei Codex und OpenCode ganz gesperrt. OpenCode öffnet
  nie Webseiten.

Für Lohn-, Gesundheits- und Steuerdaten oder Namen von Mandanten: «Nur lokal» verwenden.

## Voraussetzungen

- macOS 13 oder neuer. Das eingebaute lokale Modell braucht Apple Silicon (MLX); sonst ein eigener
  OpenAI-kompatibler Server wie LM Studio oder Ollama.
- Python 3.12 und [uv](https://docs.astral.sh/uv/).
- Mindestens eine Online-KI als Kommandozeilenprogramm, angemeldet:
  [Claude Code](https://claude.com/claude-code) (`claude`, empfohlen), Codex (`codex`), OpenCode (`opencode`)
  oder Antigravity (`agy`). Codex, OpenCode und Antigravity sind experimentell.
- Rund 5 GB Platz für PyTorch und Transformers (Privacy Gate), dazu das lokale Modell (siehe unten).

## Installation

### Mit Homebrew (Apple Silicon)

```sh
brew tap rudini/hybrid https://github.com/rudini/Hybrid
brew trust rudini/hybrid   # Homebrew 6+: dem Tap vertrauen, die App braucht auch die Backend-Formel
brew install --cask rudini/hybrid/veilo
```

Das legt Veilo.app in den Ordner «Programme» und installiert das Backend gleich mit.
Nur die Kommandozeile (`veilo`): `brew install rudini/hybrid/veilo`.

Die App kommt aus dem Cask [`Casks/veilo.rb`](Casks/veilo.rb), das Backend aus der Formel [`Formula/veilo.rb`](Formula/veilo.rb).
Ab macOS 15 installiert Homebrew das Backend als fertig gebautes Bottle; auf älteren Versionen baut es das Backend aus dem Quellcode.
Ein Release startet man von Hand unter Actions → [`release`](.github/workflows/release.yml) → Run workflow, mit der neuen
Version (leer: die aus `pyproject.toml`). Der Workflow setzt die Version, taggt `v<version>` und legt das Release an;
danach baut [`bottle.yml`](.github/workflows/bottle.yml) Bottle und App und hängt beides an.
Die App ist noch nicht mit einer Apple Developer ID signiert; der Cask entfernt die
Download-Quarantäne, damit macOS sie öffnet.

### Aus dem Quellcode

```sh
git clone https://github.com/rudini/Hybrid.git
cd Hybrid
uv sync
```

Beim ersten Aufruf lädt der Privacy Gate das PII-Tracer-Modell von Hugging Face.

### macOS-App bauen

```sh
macos/build_app.sh            # erzeugt dist/Veilo.app
```

Das Skript kompiliert die Swift-Hülle (Cocoa und WebKit), erzeugt das Icon, wenn `rsvg-convert` vorhanden ist,
und signiert ad hoc. Die App startet `veilo --ui` im Hintergrund und sucht das Programm in dieser Reihenfolge:
im App-Bundle unter `Resources/venv`, in `.venv` des Projektordners, in dem sie gebaut wurde, dann im `PATH`.
Nach `uv sync` funktioniert sie darum ohne weitere Schritte, solange der Projektordner bleibt, wo er ist.

## Benutzung

```sh
uv run veilo --ui                    # Browser-Oberfläche auf 127.0.0.1
uv run veilo --tui                   # interaktive Oberfläche im Terminal
uv run veilo "Fasse Vertrag.pdf zusammen"   # eine einzelne Frage
uv run veilo --local "…"             # nur das lokale Modell, nichts geht an eine Cloud
```

Standardmässig ist der aktuelle Ordner verbunden. Wichtige Optionen:

| Option | Wirkung |
|---|---|
| `--dir PFAD` | weiterer Ordner, den die Werkzeuge lesen dürfen (mehrfach möglich) |
| `--no-cwd` | aktuellen Ordner nicht verbinden, nur `--dir` |
| `--cloud claude\|codex\|opencode\|antigravity` | Online-KI wählen |
| `--model NAME` | Modell der Online-KI (OpenCode: `anbieter/modell`) |
| `--strict` | Websuche sperren, sobald Dateiinhalte im Gespräch sind |
| `--lang de\|en\|fr\|it` | Sprache der Oberfläche |
| `--no-open` | mit `--ui`: nur die Adresse ausgeben, keinen Browser öffnen |
| `--stop-gate` | den Privacy-Gate-Prozess sofort beenden; er läuft sonst nach dem Beenden weiter und endet eine Stunde nach der letzten Prüfung |

Im Terminal (`--tui`) gibt es `/local`, `/hybrid`, `/strict`, `/review`, `/lang de|en|fr|it`, `/login`, `/status`, `/help` und `/quit`.

## Lokales Modell

Zwei Wege, einstellbar in der App unter «Einstellungen» oder in `config.toml` mit `local_mode`:

- **Eingebaut** (`builtin`, Apple Silicon): Veilo lädt ein Qwen-Modell im MLX-Format einmal von Hugging Face und
  startet es auf 127.0.0.1. Empfohlen wird das grösste, das in rund 75 % des Arbeitsspeichers passt:

  | Modell | Download |
  |---|---|
  | Qwen3.5 2B | 1.7 GB |
  | Qwen3.5 9B | 6.0 GB |
  | Qwen3.8 27B | 16.1 GB |
  | Qwen3.6 35B-A3B | 20.4 GB |
  | Qwen3.5 122B-A10B | 69.6 GB |

  Alle Revisionen sind gepinnt. Das Modell endet mit der App.
- **Eigener Server** (`network`, Standard): ein OpenAI-kompatibler Endpunkt, zum Beispiel
  `http://localhost:1234/v1` (LM Studio) oder `http://localhost:11434/v1` (Ollama). Unverschlüsseltes HTTP ist
  nur auf diesem Mac oder über Tailscale erlaubt.

## Konfiguration

Die App schreibt die Einstellungen selbst. Von Hand: `~/.config/veilo/config.toml`. Unbekannte Schlüssel sind
ein Fehler. Ein Auszug:

```toml
cloud = "claude"                     # claude | codex | opencode | antigravity
language = "de"                      # de | en | fr | it
local_mode = "network"               # network | builtin
local_url = "http://localhost:1234/v1"
local_model = "qwen3.6-35b-a3b-splash"
strict_privacy = false
review_outgoing = false              # jeden Text vor dem Senden zeigen (App und Browser)
private_terms = ["Projekt Lindwurm"] # immer ersetzt (Mandanten, Codenamen), ab 4 Zeichen
public_names = []                    # freigegebene Namen, gehen wie getippt an die Cloud
always_local = ["*/Lohn/*"]          # gesperrt: nur im Modus «Nur lokal» lesbar
upload_anyway = []                   # gehen ungeprüft hinaus (private_terms werden trotzdem ersetzt)
save_history = false                 # Verlauf auf diesem Mac speichern (opt-in)
history_days = 90

[mcp_servers]
# notes = { command = "uvx", args = ["some-mcp-server"] }
# local = true nur für einen Server, der Daten auf diesem Mac hält und nicht ins Netz geht.
```

Alle Schlüssel mit Kommentaren stehen in `DEFAULTS` in [`veilo/core.py`](veilo/core.py).

Der API-Key für einen lokalen Server gehört nicht in `config.toml`, sondern in die Umgebungsvariable
`VEILO_LOCAL_API_KEY` oder in `~/.config/veilo/.env`. Beide Dateien sind nur für Ihr Benutzerkonto lesbar.

### Wo Daten liegen

| Pfad | Inhalt |
|---|---|
| `~/.config/veilo/` | Einstellungen, API-Key, Skills |
| `~/.veilo/audit.jsonl` | Protokoll, was den Mac verlassen hat |
| `~/.veilo/conversations/` | Verlauf, nur mit `save_history = true` |
| `~/.veilo/gate.*`, `localmodel.*` | Socket, Logs und Zustand der Hintergrundprozesse |

## Entwicklung

### Aufbau

| Datei | Aufgabe |
|---|---|
| `veilo/app.py` | Kommandozeile, Sitzung, MCP-Server mit den Werkzeugen für die Online-KI, Protokoll |
| `veilo/core.py` | reine Logik: Konfiguration, Pfadschutz, Muster, Platzhalter; ohne Modell und Netz |
| `veilo/gate.py` | Privacy Gate als residenter Prozess (`python -m veilo.gate`), endet nach Leerlauf |
| `veilo/localmodel.py` | eingebautes MLX-Modell: Auswahl nach Arbeitsspeicher, Download, Server auf Loopback |
| `veilo/runner.py` | ein Gesprächszug, gemeinsam für Browser- und Terminal-Oberfläche |
| `veilo/ui.py`, `ui.html` | Browser-Oberfläche; Antworten kommen als NDJSON-Stream |
| `veilo/tui.py` | Terminal-Oberfläche (Rich und prompt_toolkit) |
| `veilo/history.py` | lokaler Verlauf |
| `veilo/agy_hook.py` | Schutz-Hook für Antigravity: nur die veilo-Werkzeuge und Websuche laufen |
| `veilo/i18n.py` | Texte Deutsch, Englisch, Französisch und Italienisch |
| `macos/` | Swift-Hülle der App, Icon, Build-Skript |
| `eval/` | Auswertung von Routing und Anonymisierung |
| `site/` | Marketing-Webseite |

### Tests

Die Tests ersetzen PII-Tracer, Online-KI und lokales Modell durch Platzhalter und brauchen darum weder PyTorch
noch ein Modell. Jede Datei läuft für sich:

```sh
PYTHONPATH=. uv run python tests/test_core.py
PYTHONPATH=. uv run python tests/test_ui.py
PYTHONPATH=. uv run python tests/test_ui_e2e.py   # Browser, mit Playwright
```

Die vollständige Liste steht in [`.github/workflows/tests.yml`](.github/workflows/tests.yml); dort laufen sie
bei jedem Pull Request auf Ubuntu und macOS.

### Auswertung

`uv run python -m eval.bench_gate` misst den Privacy Gate auf rund 1500 Dokumenten,
`uv run python -m eval.run_eval` die ganze Kette mit simulierter Online-KI. Daten, Methode und letzte
Ergebnisse: [`eval/README.md`](eval/README.md) und `eval/reports/`. Der volle Lauf mit PII-Tracer läuft
wöchentlich in [`.github/workflows/eval.yml`](.github/workflows/eval.yml).

## Lizenz

Apache License 2.0, siehe [LICENSE](LICENSE). Copyright 2026 Roger Rudin.
Die Lizenz gilt für den Code; das Recht, den Namen Veilo zu verwenden, gibt sie nicht.
