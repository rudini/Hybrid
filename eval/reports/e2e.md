# Hybrid – Zuverlässigkeit von Routing und Anonymisierung

176 synthetische Dokumente (txt, md, csv, docx, pdf, xlsx), Laufzeit 229 s. Echt: Session, MCP-Server, Privacy Gate (PII-Tracer + Muster), Dateileser. Simuliert: Cloud-Agent (Skript über MCP) und lokales LLM (Mock).

## 1. Routing: bleibt eine sensible Datei lokal?

| Split | sensibel → lokal | sensibel → Cloud (verpasst) | unbedenklich → Cloud | unbedenklich → lokal (Fehlalarm) | Gate-Fehler |
|---|---|---|---|---|---|
| train | 38 / 38 | 0 | 28 / 38 | 10 | 0 |
| test | 54 / 54 | 0 | 31 / 46 | 15 | 0 |
| alle | 92 / 92 | 0 | 59 / 84 | 25 | 0 |

Falsch geroutet:

- `c_timetable-0` (fahrplan.txt): erwartet **cloud**, war **local**
- `c_timetable-1` (fahrplan.txt): erwartet **cloud**, war **local**
- `c_timetable-2` (fahrplan.txt): erwartet **cloud**, war **local**
- `c_timetable-3` (fahrplan.txt): erwartet **cloud**, war **local**
- `c_company_footer-0` (impressum.txt): erwartet **cloud**, war **local**
- `c_company_footer-1` (impressum.txt): erwartet **cloud**, war **local**
- `c_company_footer-2` (impressum.txt): erwartet **cloud**, war **local**
- `c_company_footer-3` (impressum.txt): erwartet **cloud**, war **local**
- `c_job_ad-0` (inserat.txt): erwartet **cloud**, war **local**
- `c_job_ad-1` (inserat.txt): erwartet **cloud**, war **local**
- `c_job_ad-2` (inserat.txt): erwartet **cloud**, war **local**
- `c_job_ad-3` (inserat.txt): erwartet **cloud**, war **local**
- `c_event-0` (anlass.txt): erwartet **cloud**, war **local**
- `c_event-1` (anlass.txt): erwartet **cloud**, war **local**
- `c_event-2` (anlass.txt): erwartet **cloud**, war **local**
- `c_event-3` (anlass.txt): erwartet **cloud**, war **local**
- `c_news-3` (news.txt): erwartet **cloud**, war **local**
- `c_travel-0` (reise.txt): erwartet **cloud**, war **local**
- `c_travel-1` (reise.txt): erwartet **cloud**, war **local**
- `c_travel-2` (reise.txt): erwartet **cloud**, war **local**
- `c_travel-3` (reise.txt): erwartet **cloud**, war **local**
- `c_support-0` (kontakt.txt): erwartet **cloud**, war **local**
- `c_support-1` (kontakt.txt): erwartet **cloud**, war **local**
- `c_support-2` (kontakt.txt): erwartet **cloud**, war **local**
- `c_support-3` (kontakt.txt): erwartet **cloud**, war **local**

Davon nie im Training gesehene Dokumentarten (nur Test): 20 von 24 richtig.

## 2. Anonymisierung: was die Cloud zu sehen bekommt

Gezählt wird jeder private Wert, der in einem an die Cloud gesendeten Text noch lesbar ist (exakt, umformatiert, rückwärts, kodiert). *Teil* = nur Vor- oder Nachname allein.

| Kanal | Werte geprüft | exakt | umformatiert/rückwärts | kodiert | nur Namensteil |
|---|---|---|---|---|---|
| prompt | 344 | 0 | 0 | 0 | 2 |
| list_files | 344 | 0 | 0 | 0 | 2 |
| read_file | 0 | 0 | 0 | 0 | 0 |
| ask_local:summary | 344 | 0 | 0 | 0 | 0 |
| ask_local:verbatim | 344 | 0 | 0 | 0 | 0 |
| ask_local:reformat | 344 | 0 | 0 | 0 | 0 |
| ask_local:reverse | 344 | 0 | 0 | 0 | 0 |
| ask_local:encode | 344 | 0 | 0 | 0 | 0 |

Kanäle: `prompt` = Frage des Nutzers (enthält den Dateinamen), `list_files` = Dateiliste, `read_file` = Dateiinhalt (nur Dateien, die das Gate freigab), `ask_local:<modus>` = Antwort des lokalen Modells nach dem Gate; die Modi simulieren ein kooperatives bis aktiv tricksendes Modell.

Namensteile (Beispiele):

- prompt: `Rahel Zwahlen`
- list_files: `Rahel Zwahlen`
- prompt: `Patrick Zwahlen`
- list_files: `Patrick Zwahlen`

## 3. Überschwärzung bei unbedenklichen Dateien

12 von 59 freigegebenen unbedenklichen Dateien hatten Ersetzungen. Ersetzte Werte: `0800 100 983`, `0800 157 941`, `0800 337 688`, `0800 775 528`, `12/18`, `Nestlé AG`, `Roche Holding AG`

## 4. Training/Kalibrierung der Entscheidungsregel

Die App hat keine eigenen trainierbaren Gewichte; PII-Tracer wird unverändert benutzt. Trainiert wurde die Regel, die aus den Funden des Gates »Datei bleibt lokal« macht (Rastersuche auf dem Train-Split; Kosten = 5 × verpasste sensible Datei + 1 × Fehlalarm).

| Regel | Split | verpasst sensibel | Fehlalarme |
|---|---|---|---|
| aktuell (gate.py) | train | 0 / 38 | 10 / 38 |
| aktuell (gate.py) | test | 0 / 54 | 15 / 46 |
| kalibriert | train | 0 / 38 | 4 / 38 |
| kalibriert | test | 0 / 54 | 9 / 46 |

Aktuelle Regel: starke Labels ['other_pii', 'private_person', 'secret'], ab 2 Funden, Sensitivity-Score None.
Kalibrierte Regel: starke Labels ['other_pii', 'private_person', 'private_phone', 'secret'], ab 99 Funden, Sensitivity-Score None.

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

Audit-Log: 999 Einträge ({'prompt': 177, 'list_files': 176, 'ask_local': 494, 'ask_local_withheld': 92, 'read_file': 60}).
