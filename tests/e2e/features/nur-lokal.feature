# language: de
@nurlokal
Funktionalität: Nur lokal
  Als Treuhänder
  möchte ich heikle Fragen nur meinem lokalen Modell stellen
  damit Lohn-, Steuer- und Gesundheitsdaten meiner Mandanten gar nicht erst in die Cloud gehen

  Grundlage:
    Angenommen die Prüfung erkennt "Urs Tanner" als Person
    Und im Ordner "Mandant Huber" liegt "lohn.txt" mit "Lohnausweis 2025 von Urs Tanner, Bruttolohn CHF 98'000"
    Und der Ordner "Mandant Huber" ist verbunden

  @web @desktop @tui
  Szenario: Mit «Nur lokal» antwortet nur das lokale Modell
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Und der Treuhänder fragt "Wie viele Ferientage hat Urs Tanner?"
    Dann enthält die Antwort "Lokale Antwort zu: Wie viele Ferientage hat Urs Tanner?"
    Und sagt Veilo, dass nichts in die Cloud ging
    Und hat die Online-KI nichts erhalten

  @web @desktop @tui
  Szenario: Mit «Nur lokal» darf das lokale Modell auch sensible Dateien lesen
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Und der Treuhänder fragt "Fasse lohn.txt zusammen"
    Dann enthält die Antwort "Bruttolohn CHF 98'000"
    Und hat die Online-KI nichts erhalten

  @web @desktop @tui
  Szenario: Kann das lokale Modell keine Werkzeuge aufrufen, antwortet es trotzdem
    Angenommen das lokale Modell kann keine Werkzeuge aufrufen
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Und der Treuhänder fragt "Wie viele Ferientage hat Urs Tanner?"
    Dann enthält die Antwort "Lokale Antwort zu: Wie viele Ferientage hat Urs Tanner?"
    Und hat die Online-KI nichts erhalten

  @web @desktop @tui
  Szenario: Zurück im Hybrid-Modus fragt Veilo wieder die Online-KI
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Und der Treuhänder wieder auf «Cloud mit Schutz» umschaltet
    Und der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann lautet die Antwort "Antwort der Online-KI auf: Wie hoch ist die Mehrwertsteuer?"

  @tui
  Szenario: Shift+Tab wechselt zwischen Hybrid-Modus und «Nur lokal»
    Wenn der Treuhänder Shift+Tab drückt
    Dann zeigt die Fusszeile der TUI "Privat-Modus"
    Wenn der Treuhänder Shift+Tab drückt
    Dann zeigt die Fusszeile der TUI "Hybrid-Modus"

  @web @desktop
  Szenario: Mit «Nur lokal» gibt es keine Websuche
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Dann lässt sich das Werkzeug «Im Web suchen» nicht wählen
    Und zeigt die Seitenleiste "Online-KI aus (Nur lokal)"

  @web @desktop
  Szenario: Zusammenfassen schlägt eine Frage zum verbundenen Ordner vor und rät zu «Nur lokal»
    Wenn der Treuhänder das Werkzeug "Zusammenfassen" wählt
    Dann enthält das Fragefeld "«Mandant Huber»"
    Und rät Veilo, für eine Zusammenfassung auf «Nur lokal» umzuschalten
    Wenn der Treuhänder dem Rat folgt
    Dann ist «Nur lokal» eingeschaltet
