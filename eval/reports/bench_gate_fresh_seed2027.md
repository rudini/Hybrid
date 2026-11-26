# Privacy Gate – Benchmark auf eigenen und vorhandenen Trainingsdaten

864 Dokumente, 188 s. Quellen: eigener Generator (eval/corpus.py) und [naeyn/nobody-pii-synth-de](https://huggingface.co/datasets/naeyn/nobody-pii-synth-de) (Apache-2.0) und [GraSCCo_PHI](https://zenodo.org/records/11502329) (CC BY 4.0, Arztbriefe, nur Test), nur Deutsch.

## Routing mit der aktuellen Regel

| Quelle | Split | sensibel bleibt lokal | unbedenklich darf in die Cloud |
|---|---|---|---|
| eigen | test | 138/138 (100 %) | 125/126 (99 %) |
| nobody | test | 554/554 (100 %) | 46/46 (100 %) |

Fehlalarme nach Dokumentart: c_event ×1

## Schwärzung: wie viele private Werte nach dem Gate noch lesbar sind

Unabhängig davon, ob das Dokument lokal bleibt: so sähe der Text aus, wenn er die Mac verlässt (freigegebene Datei, oder Zitat in einer Antwort des lokalen Modells).

| Kategorie | Werte | exakt/umformatiert lesbar | nur Namensteil | Recall |
|---|---|---|---|---|
| account | 131 | 0 | 0 | 100.0 % |
| address | 588 | 0 | 0 | 100.0 % |
| card | 6 | 0 | 0 | 100.0 % |
| date | 204 | 0 | 0 | 100.0 % |
| email | 531 | 0 | 0 | 100.0 % |
| id | 44 | 0 | 0 | 100.0 % |
| person | 1364 | 0 | 0 | 100.0 % |
| phone | 373 | 0 | 0 | 100.0 % |
| secret | 18 | 0 | 0 | 100.0 % |
| **alle** | 3259 | 0 | 0 | **100.0 %** |

## Kalibrierung der Lokal-Regel (Train → Test)

| Regel | Split | verpasst sensibel | Fehlalarme |
|---|---|---|---|
| aktuell | train | 0 / 0 | 0 / 0 |
| aktuell | test | 0 / 692 | 1 / 172 |
| kalibriert | train | 0 / 0 | 0 / 0 |
| kalibriert | test | 0 / 692 | 1 / 172 |

Kalibrierte Regel: starke Labels ['private_address', 'private_email', 'private_person', 'private_phone', 'secret'], ab 2 Funden, Score-Schwelle None.
