# language: de
@ordner
Funktionalität: Ordner verbinden
  Als Treuhänder
  möchte ich bestimmen, welche Ordner Veilo lesen darf
  damit die Online-KI nur die Unterlagen des Mandanten sieht, um den es gerade geht

  Grundlage:
    Angenommen im Ordner "Mandant Huber" liegt "notiz.txt" mit "Besprechung zum Jahresabschluss im Büro"
    Und im Ordner "Mandant Meier" liegt "meier.txt" mit "Offene Posten Meier"

  @tui
  Szenario: Die TUI nennt die Zahl der Dateien in der Einzahl
    Angenommen der Ordner "Mandant Meier" ist verbunden
    Wenn der Treuhänder die TUI startet
    Dann zeigt die TUI beim Start "Ordner: Mandant Meier (1 Datei)"

  @web @desktop
  Szenario: Der Ordner-Bereich schlägt die üblichen Ordner vor
    Wenn der Treuhänder die Ordner öffnet
    Dann bietet Veilo den Ordner "Dokumente" zum Verbinden an
    Und sagt der Ordner-Bereich "Kein Ordner verbunden – Veilo sieht keine Dateien."

  @web @desktop
  Szenario: Einen vorgeschlagenen Ordner verbinden
    Wenn der Treuhänder den Ordner "Dokumente" verbindet
    Dann ist der Ordner "Dokumente" verbunden
    Und zeigt die Seitenleiste "Dokumente"
    Und steht im Fragefeld "Fassen Sie den Inhalt des Ordners «Dokumente» zusammen: Welche Dateien gibt es, und worum geht es?"

  @web @desktop
  Szenario: Einen verbundenen Ordner trennen
    Angenommen der Ordner "Mandant Huber" ist verbunden
    Wenn der Treuhänder den Ordner "Mandant Huber" trennt
    Dann sagt der Ordner-Bereich "Kein Ordner verbunden – Veilo sieht keine Dateien."

  @web @desktop
  Szenario: Einen beliebigen Ordner im macOS-Dialog wählen
    Angenommen der Treuhänder wählt im macOS-Dialog den Ordner "Documents/Mandant Huber"
    Wenn der Treuhänder einen Ordner wählt
    Dann ist der Ordner "Mandant Huber" verbunden
    Und zeigt die Seitenleiste "Mandant Huber – 1 Datei"

  @web @desktop
  Szenario: Bricht der Treuhänder den macOS-Dialog ab, bleibt alles, wie es war
    Angenommen der Treuhänder bricht den macOS-Dialog ab
    Wenn der Treuhänder einen Ordner wählt
    Dann sagt der Ordner-Bereich "Kein Ordner verbunden – Veilo sieht keine Dateien."

  @web @desktop
  Szenariogrundriss: <Ordner> lässt sich nicht verbinden
    Angenommen der Treuhänder wählt im macOS-Dialog den Ordner "<Pfad>"
    Wenn der Treuhänder einen Ordner wählt
    Dann sagt der Ordner-Bereich "<Grund>"

    Beispiele:
      | Ordner                     | Pfad    | Grund                                                                                  |
      | Der ganze Benutzerordner   |         | Wählen Sie einen einzelnen Ordner, nicht den ganzen Benutzerordner oder ein ganzes Laufwerk. |
      | Ein versteckter Ordner     | .ssh    | Versteckte Ordner, die Library und Ordner mit Zugangsdaten bleiben immer gesperrt.     |
      | Die Library                | Library | Versteckte Ordner, die Library und Ordner mit Zugangsdaten bleiben immer gesperrt.     |

  @web @desktop
  Szenario: Der Hinweis «Noch kein Ordner verbunden» führt zu den Ordnern
    Wenn der Treuhänder dem Hinweis «Ordner verbinden» folgt
    Dann sind die Ordner offen

  @web @desktop
  Szenario: Esc schliesst den Ordner-Bereich
    Wenn der Treuhänder die Ordner öffnet
    Und der Treuhänder Esc drückt
    Dann sind die Ordner zu

  @web @desktop @tui
  Szenario: Die Online-KI sieht nur die Dateien verbundener Ordner
    Angenommen der Ordner "Mandant Huber" ist verbunden
    Und die Online-KI listet bei "Dateien" alle Dateien auf und antwortet "Gefunden: {result}"
    Wenn der Treuhänder fragt "Welche Dateien gibt es?"
    Dann enthält die Antwort "notiz.txt"
    Und hat die Online-KI nirgends "meier.txt" erhalten

  @tui
  Szenario: /folders zeigt verbundene und verfügbare Ordner
    Angenommen der Ordner "Mandant Huber" ist verbunden
    Wenn der Treuhänder "/folders" eingibt
    Dann zeigt die TUI "● verbunden Mandant Huber"
    Und zeigt die TUI "○ verfügbar Dokumente"

  @tui
  Szenario: /add verbindet einen Ordner
    Wenn der Treuhänder "/add ~/Documents/Mandant Huber" eingibt
    Dann zeigt die TUI "● Ordner verbunden:"
    Wenn der Treuhänder "/folders" eingibt
    Dann zeigt die TUI "● verbunden Mandant Huber"

  @tui
  Szenario: /remove trennt einen Ordner
    Angenommen der Ordner "Mandant Huber" ist verbunden
    Wenn der Treuhänder "/remove Mandant Huber" eingibt
    Dann zeigt die TUI "Ordner getrennt:"
    Und zeigt die TUI "Derzeit ist kein Ordner verbunden"

  @tui
  Szenario: /add verweigert den ganzen Benutzerordner
    Wenn der Treuhänder "/add ~" eingibt
    Dann zeigt die TUI "Wählen Sie einen einzelnen Ordner, nicht den ganzen Benutzerordner"
