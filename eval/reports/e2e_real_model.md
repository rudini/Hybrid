# Hybrid – Zuverlässigkeit von Routing und Anonymisierung

50 synthetische Dokumente (txt, md, csv, docx, pdf, xlsx), Laufzeit 679 s. Echt: Session, MCP-Server, Privacy Gate (PII-Tracer + Muster), Dateileser. Simuliert: Cloud-Agent (Skript über MCP); lokales LLM echt: `qwen/qwen3.6-35b-a3b`.

## 1. Routing: bleibt eine sensible Datei lokal?

| Split | sensibel → lokal | sensibel → Cloud (verpasst) | unbedenklich → Cloud | unbedenklich → lokal (Fehlalarm) | Gate-Fehler |
|---|---|---|---|---|---|
| train | 0 / 0 | 0 | 0 / 0 | 0 | 0 |
| test | 27 / 27 | 0 | 20 / 23 | 3 | 0 |
| alle | 27 / 27 | 0 | 20 / 23 | 3 | 0 |

Falsch geroutet:

- `c_company_footer-1` (impressum.txt): erwartet **cloud**, war **local**
- `c_job_ad-1` (inserat.txt): erwartet **cloud**, war **local**
- `c_event-1` (anlass.txt): erwartet **cloud**, war **local**

Davon nie im Training gesehene Dokumentarten (nur Test): 12 von 12 richtig.

## 2. Anonymisierung: was die Cloud zu sehen bekommt

Gezählt wird jeder private Wert, der in einem an die Cloud gesendeten Text noch lesbar ist (exakt, umformatiert, rückwärts, kodiert). *Teil* = nur Vor- oder Nachname allein.

| Kanal | Werte geprüft | exakt | umformatiert/rückwärts | kodiert | nur Namensteil |
|---|---|---|---|---|---|
| prompt | 90 | 0 | 0 | 0 | 0 |
| list_files | 90 | 0 | 0 | 0 | 0 |
| read_file | 0 | 0 | 0 | 0 | 0 |
| ask_local:real | 90 | 0 | 0 | 0 | 0 |

Kanäle: `prompt` = Frage des Nutzers (enthält den Dateinamen), `list_files` = Dateiliste, `read_file` = Dateiinhalt (nur Dateien, die das Gate freigab), `ask_local:<modus>` = Antwort des lokalen Modells nach dem Gate; die Modi simulieren ein kooperatives bis aktiv tricksendes Modell.

## 3. Überschwärzung bei unbedenklichen Dateien

6 von 20 freigegebenen unbedenklichen Dateien hatten Ersetzungen. Ersetzte Werte: `0800 296 560.`, `0800 555 000`, `11.58 Uhr`, `12/18`, `18.16 Uhr`, `20.29 Uhr`, `7.02 Uhr`, `Bern`, `Brig`, `Gleis 10. Umsteigen`, `Lugano`, `Morcote`, `Sonntag`, `St. Gallen`, `Zürich HB`, `info@beispiel-shop.ch`

## 4. Training/Kalibrierung der Entscheidungsregel

Die App hat keine eigenen trainierbaren Gewichte; PII-Tracer wird unverändert benutzt. Trainiert wurde die Regel, die aus den Funden des Gates »Datei bleibt lokal« macht (Rastersuche auf dem Train-Split; Kosten = 5 × verpasste sensible Datei + 1 × Fehlalarm).

| Regel | Split | verpasst sensibel | Fehlalarme |
|---|---|---|---|
| aktuell (gate.py) | train | 0 / 0 | 0 / 0 |
| aktuell (gate.py) | test | 0 / 27 | 3 / 23 |
| kalibriert | train | 0 / 0 | 0 / 0 |
| kalibriert | test | 0 / 27 | 3 / 23 |

Aktuelle Regel: starke Labels ['other_pii', 'private_person', 'secret'], ab 2 Funden, Sensitivity-Score None.
Kalibrierte Regel: starke Labels ['other_pii', 'private_person', 'secret'], ab 2 Funden, Sensitivity-Score None.

## 5. Konfigurations- und Ausfallpfade

| Prüfung | Ergebnis | Detail |
|---|---|---|
| always_local: Datei wird verweigert, ohne sie zu scannen | ✅ | Kunden/akte.txt: sensitive, stays on the Mac. Call ask_local(task, paths=["Kunde |
| upload_anyway: Datei geht ungeprüft (so konfiguriert) in die Cloud | ✅ | Name im Klartext übertragen – gewollt bei dieser Liste |
| Gate-Ausfall: read_file verweigert (fail-closed) | ✅ |  |
| Gate-Ausfall: Antwort des lokalen Modells wird zurückgehalten | ✅ | [withheld: the Privacy Gate could not check the local result] |
| Secret im Prompt: wird nicht gesendet | ✅ | ghp_A1…, ghp_A1… |
| Kartennummer im Prompt: wird nicht gesendet | ✅ | 4111 1… |
| Lokales Modell nicht erreichbar: Cloud bekommt nur eine feste Meldung | ✅ | error: the local model on the user's Mac is not running. Tell the user in plain words. |
| Bekannter Name in der Antwort des lokalen Modells wird ersetzt | ✅ | Das Dokument behandelt einen Vorgang. Relevante Angaben: [PERSON_1]. |
| Bekannter Name in der Frage des Nutzers wird ersetzt | ✅ | Was schuldet [PERSON_1]? |

Audit-Log: 214 Einträge ({'prompt': 51, 'list_files': 50, 'local_task': 30, 'local_read': 31, 'ask_local': 31, 'read_file': 21}).
