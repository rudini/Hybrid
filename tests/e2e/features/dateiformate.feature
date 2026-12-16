# language: de
@dateiformate
Funktionalität: Dateiformate
  Als Treuhänder
  möchte ich Fragen zu PDFs, Word- und Excel-Dateien, Fotos und ZIP-Archiven stellen
  damit ich meine Unterlagen so verwenden kann, wie sie von den Mandanten kommen

  Grundlage:
    Angenommen die Prüfung erkennt "Urs Tanner" als Person
    Und der Ordner "Mandant Huber" ist verbunden

  @web @desktop @tui
  Szenario: Den Text eines PDFs liest Veilo und gibt ihn geprüft an die Online-KI
    Angenommen im Ordner "Mandant Huber" liegt "bilanz.pdf" mit "Bilanz 2025, Aktiven CHF 120'000"
    Und die Online-KI liest bei "Bilanz" die Datei "bilanz.pdf" und antwortet "Gelesen: {result}"
    Wenn der Treuhänder fragt "Was steht in der Bilanz?"
    Dann ging die Datei "bilanz.pdf" geprüft an die Online-KI
    Und enthält die Antwort "Bilanz 2025, Aktiven CHF 120'000"

  @web @desktop @tui
  Szenario: Eine Word-Datei liest Veilo und gibt sie geprüft an die Online-KI
    Angenommen im Ordner "Mandant Huber" liegt "protokoll.docx" mit "Protokoll der Sitzung zum Abschluss"
    Und die Online-KI liest bei "Protokoll" die Datei "protokoll.docx" und antwortet "Gelesen: {result}"
    Wenn der Treuhänder fragt "Was steht im Protokoll?"
    Dann ging die Datei "protokoll.docx" geprüft an die Online-KI
    Und enthält die Antwort "Protokoll der Sitzung zum Abschluss"

  @web @desktop @tui
  Szenario: Eine Excel-Datei liest Veilo Zelle für Zelle
    Angenommen im Ordner "Mandant Huber" liegt "konten.xlsx" mit "Konto 1020 Bank | Saldo CHF 45'000"
    Und die Online-KI liest bei "Konten" die Datei "konten.xlsx" und antwortet "Gelesen: {result}"
    Wenn der Treuhänder fragt "Was zeigen die Konten?"
    Dann ging die Datei "konten.xlsx" geprüft an die Online-KI
    Und enthält die Antwort "Konto 1020 Bank"
    Und enthält die Antwort "Saldo CHF 45'000"

  @web @desktop @tui
  Szenario: Ein PDF, das einen Mandanten nennt, bleibt auf dem Mac
    Angenommen im Ordner "Mandant Huber" liegt "vertrag.pdf" mit "Mandatsvertrag mit Urs Tanner"
    Und die Online-KI liest bei "Vertrag" die Datei "vertrag.pdf"
    Wenn der Treuhänder fragt "Was steht im Vertrag?"
    Dann bleibt die Datei "vertrag.pdf" auf dem Mac
    Und hat die Online-KI nirgends "Urs Tanner" erhalten

  @web @desktop @tui
  Szenariogrundriss: <Art> bleibt auf dem Mac
    Angenommen im Ordner "Mandant Huber" liegt <Datei>
    Und die Online-KI liest bei "Beleg" die Datei "<Name>"
    Wenn der Treuhänder fragt "Was steht auf dem Beleg?"
    Dann bleibt die Datei "<Name>" auf dem Mac

    Beispiele:
      | Art                            | Datei                                         | Name           |
      | Ein gescanntes PDF             | der Scan "beleg.pdf"                          | beleg.pdf      |
      | Ein Foto                       | das Foto "quittung.png"                       | quittung.png   |
      | Ein ZIP-Archiv                 | "belege.zip" mit "Spesenbelege 2025"          | belege.zip     |

  @web @desktop
  Szenario: Eine Datei in einem unbekannten Format meldet Veilo, die Antwort geht weiter
    Angenommen im Ordner "Mandant Huber" liegt "daten.bin" in einem unbekannten Format
    Und die Online-KI liest bei "Daten" die Datei "daten.bin" und antwortet "Diese Datei konnte ich nicht lesen."
    Wenn der Treuhänder fragt "Was steht in den Daten?"
    Dann meldet Veilo "Nicht alles konnte gelesen werden"
    Und meldet Veilo "Dateiformat nicht unterstützt"
    Und lautet die Antwort "Diese Datei konnte ich nicht lesen."

  @tui
  Szenario: Eine Datei in einem unbekannten Format meldet die TUI
    Angenommen im Ordner "Mandant Huber" liegt "daten.bin" in einem unbekannten Format
    Und die Online-KI liest bei "Daten" die Datei "daten.bin" und antwortet "Diese Datei konnte ich nicht lesen."
    Wenn der Treuhänder fragt "Was steht in den Daten?"
    Dann meldet Veilo "Dateiformat nicht unterstützt"

  @web @desktop @tui
  Szenario: Mit «Nur lokal» liest das lokale Modell auch ein PDF
    Angenommen im Ordner "Mandant Huber" liegt "bilanz.pdf" mit "Bilanz 2025, Aktiven CHF 120'000"
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Und der Treuhänder fragt "Fasse bilanz.pdf zusammen"
    Dann enthält die Antwort "Aktiven CHF 120'000"
    Und hat die Online-KI nichts erhalten
