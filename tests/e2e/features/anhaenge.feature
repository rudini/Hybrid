# language: de
@anhaenge @web @desktop
Funktionalität: Anhänge
  Als Treuhänder
  möchte ich einzelne Dateien nur für ein Gespräch anhängen
  damit ich eine Rechnung prüfen lassen kann, ohne ihren ganzen Ordner zu verbinden

  Szenario: Eine Datei anhängen
    Angenommen der Treuhänder hat die Datei "rechnung.txt" mit "Rechnung Nr. 4711 über CHF 1'200"
    Wenn der Treuhänder die Datei "rechnung.txt" anhängt
    Dann ist "rechnung.txt" angehängt

  Szenario: Eine Datei in die Seite ziehen
    Wenn der Treuhänder die Datei "beleg.txt" mit "Beleg Nr. 12" in die Seite zieht
    Dann ist "beleg.txt" angehängt

  Szenario: Einen Anhang wieder entfernen
    Angenommen der Treuhänder hat die Datei "rechnung.txt" mit "Rechnung Nr. 4711 über CHF 1'200"
    Wenn der Treuhänder die Datei "rechnung.txt" anhängt
    Und der Treuhänder den Anhang "rechnung.txt" entfernt
    Dann ist nichts angehängt

  Szenariogrundriss: <Datei> wird nicht angenommen
    Wenn der Treuhänder die Datei "<Name>" mit "<Inhalt>" in die Seite zieht
    Dann meldet der Anhang "<Name>: <Grund>"

    Beispiele:
      | Datei                | Name     | Inhalt        | Grund                                                                 |
      | Eine leere Datei     | leer.txt |               | Die Datei ist leer.                                                   |
      | Eine versteckte Datei| .env     | TOKEN=geheim  | Versteckte Dateien (Name beginnt mit einem Punkt) werden nicht angenommen. |

  Szenario: Mit einem Anhang sieht die Online-KI nur diesen, nicht die verbundenen Ordner
    Angenommen im Ordner "Mandant Huber" liegt "notiz.txt" mit "Besprechung zum Jahresabschluss im Büro"
    Und der Ordner "Mandant Huber" ist verbunden
    Und der Treuhänder hat die Datei "rechnung.txt" mit "Rechnung Nr. 4711 über CHF 1'200"
    Und die Online-KI listet bei "Rechnung" alle Dateien auf und antwortet "Gefunden: {result}"
    Wenn der Treuhänder die Datei "rechnung.txt" anhängt
    Und der Treuhänder fragt "Was steht auf der Rechnung?"
    Dann enthält die Antwort "rechnung.txt"
    Und hat die Online-KI nirgends "notiz.txt" erhalten

  Szenario: Zusammenfassen bezieht sich auf den Anhang
    Angenommen der Treuhänder hat die Datei "rechnung.txt" mit "Rechnung Nr. 4711 über CHF 1'200"
    Wenn der Treuhänder die Datei "rechnung.txt" anhängt
    Und der Treuhänder das Werkzeug "Zusammenfassen" wählt
    Dann steht im Fragefeld "Fassen Sie die hochgeladene Datei zusammen."

  Szenario: Ein neues Gespräch beginnt ohne Anhänge
    Angenommen der Treuhänder hat die Datei "rechnung.txt" mit "Rechnung Nr. 4711 über CHF 1'200"
    Wenn der Treuhänder die Datei "rechnung.txt" anhängt
    Und der Treuhänder ein neues Gespräch beginnt
    Dann ist nichts angehängt
