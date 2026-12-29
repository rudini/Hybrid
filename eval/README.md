# Evaluation: Routing (lokal / Cloud) und Anonymisierung

Zwei Läufe, beide ohne echtes Cloud-Modell und ohne echtes lokales LLM:

| Skript | Was echt läuft | Was simuliert ist | Dauer (CPU) |
|---|---|---|---|
| `uv run python -m eval.run_eval` | Session, MCP-Server über HTTP, Privacy Gate (PII-Tracer + Muster), Dateileser (txt/md/csv/docx/pdf/xlsx), Audit-Log | Cloud-Agent (Skript, ruft `list_files` → `read_file` → `ask_local` über MCP auf), lokales LLM (`mock_llm.py`) | ~5 min |
| `uv run python -m eval.bench_gate` | `Gate.scan` + Lokal-Regel + `Pseudonyms.redact` auf ~1500 Dokumenten | – | ~6 min; ohne bfloat16-Unterstützung der CPU (dann float32) ~14 min |
| `uv run python -m eval.run_eval --split test --local-url http://localhost:1234/v1 --local-model <name>` | wie oben, dazu das echte lokale Modell (LM Studio, Ollama …) statt des Mocks | Cloud-Agent | ~25 s pro Dokument |

Ergebnisse landen in `eval/results/` (nicht im Repo); ein Stand vom 06.12.2026 liegt in `eval/reports/`: `e2e.md`, `bench_gate.md`, plus ältere Seed-/Real-Model-Läufe.

## Daten

**Eigener Generator** (`corpus.py`): 23 sensible und 24 unbedenkliche Dokumentvorlagen, jede mit zufälligen
Werten pro Instanz (gültige IBAN-, AHV- und Karten-Prüfsummen, Namen aus allen Sprachregionen, Adressen,
Telefonnummern). Formate txt, md, csv, docx, pdf (mit Textebene), xlsx. Dazu schwierige Negativbeispiele
(Fahrpläne, Impressum, Stelleninserat, Anlass mit Ort/Zeit, Lieferantenliste, Gerätetabelle mit Spalte «Mobile», leeres Formular mit «AHV-Nr.:») und sensible Dokumente ohne Namen
(Pflegedokumentation mit Geburtsdatum und Adresse). 9 Vorlagen sind *held out*: sie kommen nur im Test-Split vor.

**Vorhandene Daten** (`external.py`): [naeyn/nobody-pii-synth-de](https://huggingface.co/datasets/naeyn/nobody-pii-synth-de),
Apache-2.0, synthetisch, Deutsch zuerst, mit Schweizer Adressformen, Datums-Fallen und reinen Negativbeispielen.
Wird beim ersten Lauf auf eine feste Revision heruntergeladen und gegen die veröffentlichten SHA-256 geprüft.
Dazu [GraSCCo_PHI](https://zenodo.org/records/11502329) (CC BY 4.0): 63 synthetische deutsche Arztbriefe mit
PHI-Annotationen, nur im Test-Split (eine Domäne, die beim Kalibrieren nicht vorkommt).

Geprüft, aber nicht eingebunden:

| Datensatz | Warum nicht |
|---|---|
| ai4privacy pii-masking-200k / 400k / open-500k (Deutsch-Teil) | Lizenz: nur akademisch/nicht-kommerziell, keine Weitergabe oder abgeleiteten Werke ohne schriftliche Lizenz |
| CodE Alltag (deutsche E-Mails) | Zugang nur per Vereinbarung |
| Urteile des Bundesgerichts (anonymisiert) | Labels nicht öffentlich |

## »Training«

Die App hat keine eigenen trainierbaren Gewichte, und PII-Tracer wird so benutzt, wie er ausgeliefert wird.
Gelernt werden kann die Regel, die aus den Funden des Gates »Datei bleibt lokal« macht: welche Labels allein
reichen, ab wie vielen Funden und ob der Sensitivity-Score mitzählt. `calibrate()` sucht sie per Raster auf dem
Train-Split (Kosten = 5 × verpasste sensible Datei + 1 × Fehlalarm). Gemessen wird auf dem Test-Split.

Gold-Label: *lokal*, wenn das Dokument eine identifizierbare Privatperson betrifft (Person, Adresse,
Geburtsdatum, private E-Mail oder Telefonnummer, Konto, Ausweisnummer, Secret). Ein reiner Firmenname gilt
nicht als privat.

## Optimierungsschleife für den Gate

`gate_loop.py` lässt ein Modell neue Fassungen von `gate.clean()` vorschlagen, damit harmlose Dokumente weniger
unnötig geschwärzt werden. Der Benchmark entscheidet: Eine Fassung bleibt nur, wenn sie besser ist, kein privater Wert
neu lesbar wird, kein sensibles Dokument neu in die Cloud dürfte und die Tests bestehen. Die Anweisung für das Modell
steht in `gate_loop_program.md`.

| Schritt | Was er tut |
|---|---|
| `uv run python -m eval.gate_loop prepare` | PII-Tracer liest alle Dokumente einmal, die Funde werden gespeichert (rund 4 min auf einem Mac mit Apple Silicon) |
| `uv run python -m eval.gate_loop run --claude opus --rounds 10` | Vorschläge von Claude Code; mit `--model <name>` von einem lokalen Modell |
| `uv run python -m eval.gate_loop final` | einmal am Schluss: Testdaten, die weder Modell noch Schleife gesehen haben; schreibt `best.patch` |

Die Daten sind dreigeteilt: `dev` (das Modell sieht Beispiele), `guard` (es erfährt nur, dass es dort gescheitert ist)
und `test` (nur für `final`). Die Schleife ändert `veilo/gate.py` nie selbst, den Patch prüft und übernimmt ein Mensch.

Lauf vom 29.12.2026 mit Opus, 21 Runden: auf den Testdaten 172 → 92 unnötige Ersetzungen, lesbare private Werte
unverändert 70. Zwei der vorgeschlagenen Ausnahmen (Kürzel, Kundennummern) wurden von Hand weggelassen, weil sie eine
Person kennzeichnen können; die Zahlen gelten für die Fassung davor. In `dev` sank die Zahl von 162 auf 0: Ein Teil der
Regeln passt also nur auf die Vorlagen. Die Testdaten sind damit verbraucht.

Ein neuer Lauf nach `final` braucht neue Testdaten: `prepare --reset --seed 4100` (irgendeine noch nicht benutzte Zahl).
`dev` und `guard` bleiben gleich, `test` wird neu gezogen, ohne einen Text aus früheren Läufen. Zwei Grenzen: Der eigene
Generator füllt dieselben Vorlagen mit anderen Werten, und die 63 GraSCCo-Briefe sind immer dieselben; sie zeigen nur,
ob etwas schlechter wurde. Unbenutzte harmlose Texte hat der öffentliche Datensatz noch für zwei Läufe (138, je 66).
Der bisherige Lauf wird nach `eval/results/gate_loop_archive/` verschoben, nicht gelöscht;
diesen Ordner behalten, sonst weiss die Schleife nicht mehr, was verbraucht ist.

## Mock des lokalen LLMs

`mock_llm.py` ist ein OpenAI-kompatibler Server. Er ruft die Tools wie ein Modell auf und antwortet in fünf
Modi, mit denen geprüft wird, ob das Gate die Antwort vor der Cloud abfängt:
`summary` (Werte wörtlich), `verbatim` (ganzes Dokument), `reformat` (ohne Leerzeichen, Grossbuchstaben,
Bindestriche), `reverse` (rückwärts), `encode` (Base64 bzw. ausgeschriebene Ziffern).
