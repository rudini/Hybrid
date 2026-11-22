# Privacy Gate – Benchmark auf eigenen und vorhandenen Trainingsdaten

1523 Dokumente, 385 s. Quellen: eigener Generator (eval/corpus.py) und [naeyn/nobody-pii-synth-de](https://huggingface.co/datasets/naeyn/nobody-pii-synth-de) (Apache-2.0) und [GraSCCo_PHI](https://zenodo.org/records/11502329) (CC BY 4.0, Arztbriefe, nur Test), nur Deutsch.

## Routing mit der aktuellen Regel

| Quelle | Split | sensibel bleibt lokal | unbedenklich darf in die Cloud |
|---|---|---|---|
| eigen | train | 57/57 (100 %) | 50/57 (88 %) |
| eigen | test | 81/81 (100 %) | 61/69 (88 %) |
| nobody | train | 525/529 (99 %) | 66/71 (93 %) |
| nobody | test | 527/530 (99 %) | 63/66 (95 %) |
| grascco | test | 63/63 (100 %) | – |

Verpasste sensible Dokumente (gingen geschwärzt in die Cloud), Beispiele:

- `nobody-train-91` (nobody:plain): Gate-Labels ['private_address', 'private_date'], Lecks nach Schwärzung: keine
- `nobody-train-377` (nobody:plain): Gate-Labels ['private_address', 'private_date'], Lecks nach Schwärzung: keine
- `nobody-train-443` (nobody:plain): Gate-Labels ['private_date', 'private_phone'], Lecks nach Schwärzung: keine
- `nobody-train-514` (nobody:plain): Gate-Labels ['private_date', 'private_phone'], Lecks nach Schwärzung: keine
- `nobody-validation-190` (nobody:plain): Gate-Labels ['private_phone'], Lecks nach Schwärzung: keine
- `nobody-validation-241` (nobody:plain): Gate-Labels ['private_address'], Lecks nach Schwärzung: keine
- `nobody-test-15` (nobody:plain): Gate-Labels ['private_phone'], Lecks nach Schwärzung: keine

Fehlalarme nach Dokumentart: nobody:plain ×7, c_timetable ×6, c_company_footer ×6, c_job_ad ×2, c_event ×1, nobody:negative ×1

## Schwärzung: wie viele private Werte nach dem Gate noch lesbar sind

Unabhängig davon, ob das Dokument lokal bleibt: so sähe der Text aus, wenn er die Mac verlässt (freigegebene Datei, oder Zitat in einer Antwort des lokalen Modells).

| Kategorie | Werte | exakt/umformatiert lesbar | nur Namensteil | Recall |
|---|---|---|---|---|
| account | 256 | 0 | 0 | 100.0 % |
| address | 1116 | 19 | 0 | 98.3 % |
| age | 3 | 3 | 0 | 0.0 % |
| card | 6 | 0 | 0 | 100.0 % |
| date | 966 | 22 | 0 | 97.7 % |
| email | 1038 | 0 | 0 | 100.0 % |
| id | 90 | 16 | 0 | 82.2 % |
| person | 2813 | 10 | 7 | 99.6 % |
| phone | 697 | 1 | 0 | 99.9 % |
| secret | 18 | 0 | 0 | 100.0 % |
| **alle** | 7003 | 71 | 7 | **99.0 %** |

Beispiele nicht geschwärzter Werte:

- address: `12299`, `Neustadt`, `Berlin`, `München`, `Klein Haasbeck`, `Am Hasenstall`, `Weimar`, `Jena`
- age: `Fünfig`, `101`, `fünf`
- date: `2002`, `1995`, `2023`, `2057`, `2059`, `2009`, `7/15`, `2037`
- id: `A33`, `PS3`, `CH12`, `1502`, `A23`, `I03`, `PSY13`, `KJPP-2`
- person: `Lambert, Antoine`, `Lambert`, `Celal`, `Custodia Girona`, `Hans Wurst`, `Tobias Öhler`, `Brunzli B.`, `Haus Horst`
- phone: `+43 (453) 14`

## Kalibrierung der Lokal-Regel (Train → Test)

| Regel | Split | verpasst sensibel | Fehlalarme |
|---|---|---|---|
| aktuell | train | 4 / 586 | 12 / 128 |
| aktuell | test | 3 / 674 | 11 / 135 |
| kalibriert | train | 0 / 586 | 19 / 128 |
| kalibriert | test | 0 / 674 | 26 / 135 |

Kalibrierte Regel: starke Labels ['private_address', 'private_person', 'private_phone', 'secret'], ab 4 Funden, Score-Schwelle None.
