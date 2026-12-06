# Privacy Gate – Benchmark auf eigenen und vorhandenen Trainingsdaten

1541 Dokumente, 157 s. Quellen: eigener Generator (eval/corpus.py) und [naeyn/nobody-pii-synth-de](https://huggingface.co/datasets/naeyn/nobody-pii-synth-de) (Apache-2.0) und [GraSCCo_PHI](https://zenodo.org/records/11502329) (CC BY 4.0, Arztbriefe, nur Test), nur Deutsch.

## Routing mit der aktuellen Regel

| Quelle | Split | sensibel bleibt lokal | unbedenklich darf in die Cloud |
|---|---|---|---|
| eigen | train | 57/57 (100 %) | 57/57 (100 %) |
| eigen | test | 81/81 (100 %) | 86/87 (99 %) |
| nobody | train | 529/529 (100 %) | 71/71 (100 %) |
| nobody | test | 530/530 (100 %) | 66/66 (100 %) |
| grascco | test | 63/63 (100 %) | – |

Fehlalarme nach Dokumentart: c_event ×1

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
| person | 2813 | 7 | 4 | 99.8 % |
| phone | 697 | 0 | 0 | 100.0 % |
| secret | 18 | 0 | 0 | 100.0 % |
| **alle** | 7003 | 67 | 4 | **99.0 %** |

Beispiele nicht geschwärzter Werte:

- address: `12299`, `Neustadt`, `Berlin`, `München`, `Klein Haasbeck`, `Am Hasenstall`, `Weimar`, `Jena`
- age: `Fünfig`, `101`, `fünf`
- date: `2002`, `1995`, `2023`, `2057`, `2059`, `2009`, `7/15`, `2037`
- id: `A33`, `PS3`, `CH12`, `1502`, `A23`, `I03`, `PSY13`, `KJPP-2`
- person: `Celal`, `Custodia Girona`, `Hans Wurst`, `Tobias Öhler`, `Brunzli B.`, `WinA.`, `Leber`

## Kalibrierung der Lokal-Regel (Train → Test)

| Regel | Split | verpasst sensibel | Fehlalarme |
|---|---|---|---|
| aktuell | train | 0 / 586 | 0 / 128 |
| aktuell | test | 0 / 674 | 1 / 153 |
| kalibriert | train | 0 / 586 | 0 / 128 |
| kalibriert | test | 0 / 674 | 1 / 153 |

Kalibrierte Regel: starke Labels ['private_address', 'private_email', 'private_person', 'private_phone', 'secret'], ab 2 Funden, Score-Schwelle None.
