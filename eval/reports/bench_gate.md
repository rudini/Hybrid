# Privacy Gate – Benchmark auf eigenen und vorhandenen Trainingsdaten

1460 Dokumente, 294 s. Quellen: eigener Generator (eval/corpus.py) und [naeyn/nobody-pii-synth-de](https://huggingface.co/datasets/naeyn/nobody-pii-synth-de) (Apache-2.0), nur Deutsch.

## Routing mit der aktuellen Regel

| Quelle | Split | sensibel bleibt lokal | unbedenklich darf in die Cloud |
|---|---|---|---|
| eigen | train | 57/57 (100 %) | 41/57 (72 %) |
| eigen | test | 81/81 (100 %) | 49/69 (71 %) |
| nobody | train | 528/529 (100 %) | 53/71 (75 %) |
| nobody | test | 527/530 (99 %) | 55/66 (83 %) |

Verpasste sensible Dokumente (gingen geschwärzt in die Cloud), Beispiele:

- `nobody-train-150` (nobody:plain): Gate-Labels ['private_address'], Lecks nach Schwärzung: keine
- `nobody-validation-190` (nobody:plain): Gate-Labels ['private_phone'], Lecks nach Schwärzung: keine
- `nobody-validation-241` (nobody:plain): Gate-Labels ['private_address'], Lecks nach Schwärzung: keine
- `nobody-test-15` (nobody:plain): Gate-Labels ['private_phone'], Lecks nach Schwärzung: keine

Fehlalarme nach Dokumentart: nobody:negative ×17, nobody:plain ×12, c_company_footer ×6, c_job_ad ×6, c_event ×6, c_travel ×6, c_support ×6, c_timetable ×5, c_news ×1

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
| aktuell | train | 1 / 586 | 34 / 128 |
| aktuell | test | 3 / 611 | 31 / 135 |
| kalibriert | train | 0 / 586 | 19 / 128 |
| kalibriert | test | 0 / 611 | 26 / 135 |

Kalibrierte Regel: starke Labels ['private_address', 'private_person', 'private_phone', 'secret'], ab 4 Funden, Score-Schwelle None.
