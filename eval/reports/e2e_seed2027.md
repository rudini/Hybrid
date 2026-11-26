# Hybrid – Zuverlässigkeit von Routing und Anonymisierung

176 synthetische Dokumente (txt, md, csv, docx, pdf, xlsx), Laufzeit 183 s. Echt: Session, MCP-Server, Privacy Gate (PII-Tracer + Muster), Dateileser. Simuliert: Cloud-Agent (Skript über MCP) und lokales LLM (Mock).

## 1. Routing: bleibt eine sensible Datei lokal?

| Split | sensibel → lokal | sensibel → Cloud (verpasst) | unbedenklich → Cloud | unbedenklich → lokal (Fehlalarm) | Gate-Fehler |
|---|---|---|---|---|---|
| train | 38 / 38 | 0 | 38 / 38 | 0 | 0 |
| test | 54 / 54 | 0 | 45 / 46 | 1 | 0 |
| alle | 92 / 92 | 0 | 83 / 84 | 1 | 0 |

Falsch geroutet:

- `c_event-2` (anlass.txt): erwartet **cloud**, war **local**

Davon nie im Training gesehene Dokumentarten (nur Test): 24 von 24 richtig.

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

32 von 83 freigegebenen unbedenklichen Dateien hatten Ersetzungen. Ersetzte Werte: `031 603 44 39`, `044 526 35 58`, `061 423 73 44`, `0800 172 727`, `0800 209 287`, `0800 555 000`, `0800 762 228`, `0800 772 148`, `091 506 61 56`, `10.58 Uhr`, `11.58 Uhr`, `12/18`, `13.29 Uhr`, `13.3.2027`, `15.31 Uhr`, `16.44 Uhr`, `17 Uhr`, `18.3.2027`, `19.22 Uhr`, `22.45 Uhr`, `3.12.2027`, `3.3.2027`, `4058 Basel`, `5400 Baden`, `6.02 Uhr`

## 4. Training/Kalibrierung der Entscheidungsregel

Die App hat keine eigenen trainierbaren Gewichte; PII-Tracer wird unverändert benutzt. Trainiert wurde die Regel, die aus den Funden des Gates »Datei bleibt lokal« macht (Rastersuche auf dem Train-Split; Kosten = 5 × verpasste sensible Datei + 1 × Fehlalarm).

| Regel | Split | verpasst sensibel | Fehlalarme |
|---|---|---|---|
| aktuell (gate.py) | train | 0 / 38 | 0 / 38 |
| aktuell (gate.py) | test | 0 / 54 | 1 / 46 |
| kalibriert | train | 0 / 38 | 0 / 38 |
| kalibriert | test | 0 / 54 | 1 / 46 |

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

Audit-Log: 903 Einträge ({'prompt': 177, 'list_files': 176, 'ask_local': 374, 'ask_local_withheld': 92, 'read_file': 84}).
