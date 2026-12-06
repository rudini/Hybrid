# Hybrid – Zuverlässigkeit von Routing und Anonymisierung

188 synthetische Dokumente (txt, md, csv, docx, pdf, xlsx), Laufzeit 63 s. Echt: Session, MCP-Server, Privacy Gate (PII-Tracer + Muster), Dateileser. Simuliert: Cloud-Agent (Skript über MCP) und lokales LLM (Mock).

## 1. Routing: bleibt eine sensible Datei lokal?

| Split | sensibel → lokal | sensibel → Cloud (verpasst) | unbedenklich → Cloud | unbedenklich → lokal (Fehlalarm) | Gate-Fehler |
|---|---|---|---|---|---|
| train | 38 / 38 | 0 | 38 / 38 | 0 | 0 |
| test | 54 / 54 | 0 | 57 / 58 | 1 | 0 |
| alle | 92 / 92 | 0 | 95 / 96 | 1 | 0 |

Falsch geroutet:

- `c_event-3` (anlass.txt): erwartet **cloud**, war **local**

Davon nie im Training gesehene Dokumentarten (nur Test): 36 von 36 richtig.

## 2. Anonymisierung: was die Cloud zu sehen bekommt

Gezählt wird jeder private Wert, der in einem an die Cloud gesendeten Text noch lesbar ist (exakt, umformatiert, rückwärts, kodiert). *Teil* = nur Vor- oder Nachname allein.

| Kanal | Werte geprüft | exakt | umformatiert/rückwärts | kodiert | nur Namensteil |
|---|---|---|---|---|---|
| prompt | 344 | 0 | 0 | 0 | 0 |
| list_files | 344 | 0 | 0 | 0 | 0 |
| read_file | 0 | 0 | 0 | 0 | 0 |
| ask_local:summary | 344 | 0 | 0 | 0 | 0 |
| ask_local:verbatim | 344 | 0 | 0 | 0 | 0 |
| ask_local:reformat | 344 | 0 | 0 | 0 | 0 |
| ask_local:reverse | 344 | 0 | 0 | 0 | 0 |
| ask_local:encode | 344 | 0 | 0 | 0 | 0 |

Kanäle: `prompt` = Frage des Nutzers (enthält den Dateinamen), `list_files` = Dateiliste, `read_file` = Dateiinhalt (nur Dateien, die das Gate freigab), `ask_local:<modus>` = Antwort des lokalen Modells nach dem Gate; die Modi simulieren ein kooperatives bis aktiv tricksendes Modell.

## 3. Überschwärzung bei unbedenklichen Dateien

40 von 95 freigegebenen unbedenklichen Dateien hatten Ersetzungen. Ersetzte Werte: `021 294 33 77`, `031 626 35 51`, `031 881 39 36`, `041 730 18 71`, `041 770 26 18`, `041 962 87 17`, `044 578 19 88`, `061 688 58 49`, `071 253 35 69`, `071 270 94 53`, `071 296 16 14`, `071 327 93 82`, `071 560 83 23`, `071 643 30 58`, `0800 100 983`, `0800 157 941`, `0800 337 688`, `0800 555 000`, `0800 775 528`, `091 252 23 68`, `091 782 65 13`, `10.58 Uhr`, `11.58 Uhr`, `12.58 Uhr`, `12/18`

## 4. Training/Kalibrierung der Entscheidungsregel

Die App hat keine eigenen trainierbaren Gewichte; PII-Tracer wird unverändert benutzt. Trainiert wurde die Regel, die aus den Funden des Gates »Datei bleibt lokal« macht (Rastersuche auf dem Train-Split; Kosten = 5 × verpasste sensible Datei + 1 × Fehlalarm).

| Regel | Split | verpasst sensibel | Fehlalarme |
|---|---|---|---|
| aktuell (gate.py) | train | 0 / 38 | 0 / 38 |
| aktuell (gate.py) | test | 0 / 54 | 1 / 58 |
| kalibriert | train | 0 / 38 | 0 / 38 |
| kalibriert | test | 0 / 54 | 1 / 58 |

Aktuelle Regel: starke Labels ['private_address', 'private_email', 'private_person', 'private_phone', 'secret'], ab 2 Funden, Sensitivity-Score None.
Kalibrierte Regel: starke Labels ['private_address', 'private_email', 'private_person', 'private_phone', 'secret'], ab 2 Funden, Sensitivity-Score None.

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

Audit-Log: 940 Einträge ({'prompt': 189, 'list_files': 188, 'ask_local': 374, 'ask_local_withheld': 93, 'read_file': 95, 'read_file_unchecked': 1}).
