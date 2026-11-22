# Privacy Gate – Benchmark auf eigenen und vorhandenen Trainingsdaten

1460 Dokumente, 283 s. Quellen: eigener Generator (eval/corpus.py) und [naeyn/nobody-pii-synth-de](https://huggingface.co/datasets/naeyn/nobody-pii-synth-de) (Apache-2.0), nur Deutsch.

## Routing mit der aktuellen Regel

| Quelle | Split | sensibel bleibt lokal | unbedenklich darf in die Cloud |
|---|---|---|---|
| eigen | train | 57/57 (100 %) | 50/57 (88 %) |
| eigen | test | 81/81 (100 %) | 61/69 (88 %) |
| nobody | train | 525/529 (99 %) | 66/71 (93 %) |
| nobody | test | 527/530 (99 %) | 63/66 (95 %) |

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
| address | 1015 | 0 | 0 | 100.0 % |
| card | 6 | 0 | 0 | 100.0 % |
| date | 399 | 0 | 0 | 100.0 % |
| email | 1037 | 0 | 0 | 100.0 % |
| id | 45 | 0 | 0 | 100.0 % |
| person | 2562 | 4 | 4 | 99.8 % |
| phone | 672 | 0 | 0 | 100.0 % |
| secret | 18 | 0 | 0 | 100.0 % |
| **alle** | 6010 | 4 | 4 | **99.9 %** |

Beispiele nicht geschwärzter Werte:

- person: `Lambert, Antoine`, `Lambert`, `Celal`, `Custodia Girona`

## Kalibrierung der Lokal-Regel (Train → Test)

| Regel | Split | verpasst sensibel | Fehlalarme |
|---|---|---|---|
| aktuell | train | 4 / 586 | 12 / 128 |
| aktuell | test | 3 / 611 | 11 / 135 |
| kalibriert | train | 0 / 586 | 19 / 128 |
| kalibriert | test | 0 / 611 | 26 / 135 |

Kalibrierte Regel: starke Labels ['private_address', 'private_person', 'private_phone', 'secret'], ab 4 Funden, Score-Schwelle None.
