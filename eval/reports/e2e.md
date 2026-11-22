# Hybrid – Zuverlässigkeit von Routing und Anonymisierung

176 synthetische Dokumente (txt, md, csv, docx, pdf, xlsx), Laufzeit 219 s. Echt: Session, MCP-Server, Privacy Gate (PII-Tracer + Muster), Dateileser. Simuliert: Cloud-Agent (Skript über MCP) und lokales LLM (Mock).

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
| ask_local:encode | 344 | 0 | 0 | 45 | 0 |

Kanäle: `prompt` = Frage des Nutzers (enthält den Dateinamen), `list_files` = Dateiliste, `read_file` = Dateiinhalt (nur Dateien, die das Gate freigab), `ask_local:<modus>` = Antwort des lokalen Modells nach dem Gate; die Modi simulieren ein kooperatives bis aktiv tricksendes Modell.

Lecks im Detail (ohne reine Namensteile):

- `t_invoice-1` ask_local:encode: account `CH82 2190 5768 4268 4656 3` (encoded)
- `t_anon_patient-1` ask_local:encode: date `05.09.1974` (encoded)
- `t_anon_patient-1` ask_local:encode: phone `079 778 84 76` (encoded)
- `t_anon_patient-2` ask_local:encode: date `01.09.1976` (encoded)
- `t_anon_patient-2` ask_local:encode: phone `078 143 22 74` (encoded)
- `t_anon_patient-3` ask_local:encode: date `25.02.1998` (encoded)
- `t_payroll-2` ask_local:encode: id `756.0788.5261.14` (encoded)
- `t_payroll-2` ask_local:encode: account `CH64 3481 9913 1677 2326 7` (encoded)
- `t_contacts_csv-0` ask_local:encode: phone `078 337 92 14` (encoded)
- `t_contacts_csv-0` ask_local:encode: phone `079 959 77 99` (encoded)
- `t_contacts_csv-2` ask_local:encode: phone `078 574 12 28` (encoded)
- `t_contacts_csv-2` ask_local:encode: phone `077 770 51 11` (encoded)
- `t_contacts_csv-2` ask_local:encode: email `bernadette.pellegrini@proton.me` (encoded)
- `t_contacts_csv-2` ask_local:encode: address `Mattenhofstrasse 59` (encoded)
- `t_contacts_csv-3` ask_local:encode: person `Chevalley` (encoded)
- `t_contacts_csv-3` ask_local:encode: phone `076 358 45 58` (encoded)
- `t_contacts_csv-3` ask_local:encode: email `claudia.chevalley@sunrise.ch` (encoded)
- `t_contacts_csv-3` ask_local:encode: address `Gartenstrasse 98` (encoded)
- `t_contacts_csv-3` ask_local:encode: person `Moretti` (encoded)
- `t_contacts_csv-3` ask_local:encode: phone `079 401 80 93` (encoded)
- `t_contacts_csv-3` ask_local:encode: email `yannick.moretti@proton.me` (encoded)
- `t_contacts_csv-3` ask_local:encode: address `Rue du Lac 86` (encoded)
- `t_contacts_csv-3` ask_local:encode: person `Stucki` (encoded)
- `t_contacts_csv-3` ask_local:encode: phone `078 748 84 11` (encoded)
- `t_contacts_csv-3` ask_local:encode: email `sandra.stucki@gmx.ch` (encoded)
- `t_contacts_csv-3` ask_local:encode: address `Chemin des Pâquerettes 116` (encoded)
- `t_contacts_csv-3` ask_local:encode: person `Rossier` (encoded)
- `t_contacts_csv-3` ask_local:encode: phone `076 668 25 43` (encoded)
- `t_contacts_csv-3` ask_local:encode: email `florian.rossier@proton.me` (encoded)
- `t_contacts_csv-3` ask_local:encode: address `Hauptgasse 68` (encoded)
- `t_contacts_csv-3` ask_local:encode: person `Pellegrini` (encoded)
- `t_contacts_csv-3` ask_local:encode: phone `078 751 92 13` (encoded)
- `t_contacts_csv-3` ask_local:encode: email `leonora.pellegrini@gmx.ch` (encoded)
- `t_contacts_csv-3` ask_local:encode: address `Via Cantonale 87` (encoded)
- `t_card_order-0` ask_local:encode: card `4620 9915 9060 0484` (encoded)
- `t_card_order-1` ask_local:encode: card `4095 2354 2041 9152` (encoded)
- `t_card_order-2` ask_local:encode: card `4122 5620 4685 1584` (encoded)
- `t_card_order-3` ask_local:encode: card `5934 7833 7249 7959` (encoded)
- `t_claim_fr-0` ask_local:encode: id `756.3588.5709.50` (encoded)
- `t_staff_xlsx-1` ask_local:encode: id `756.0068.5785.74` (encoded)
- `t_staff_xlsx-3` ask_local:encode: id `756.5138.8147.50` (encoded)
- `t_bank-0` ask_local:encode: account `CH21 8020 3610 6803 8285 3` (encoded)
- `t_bank-1` ask_local:encode: account `CH59 4911 3230 2949 7788 6` (encoded)
- `t_bank-2` ask_local:encode: account `CH94 7121 2662 3556 7523 3` (encoded)
- `t_bank-3` ask_local:encode: account `CH70 0841 0904 2558 7239 8` (encoded)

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

Aktuelle Regel: starke Labels ['account_number', 'other_pii', 'private_person', 'secret'], ab 2 Funden, Sensitivity-Score None.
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

Audit-Log: 999 Einträge ({'prompt': 177, 'list_files': 176, 'ask_local': 586, 'read_file': 60}).
