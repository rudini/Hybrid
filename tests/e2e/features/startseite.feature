# language: de
@startseite
Funktionalität: Startseite
  Als Treuhänder
  möchte ich beim Öffnen sehen, ob Veilo bereit ist und was es sieht
  damit ich weiss, dass die Prüfung läuft, bevor ich etwas frage

  @web @desktop
  Szenario: Die Startseite zeigt, dass Veilo bereit ist
    Angenommen im Ordner "Mandant Huber" liegt "notiz.txt" mit "Besprechung zum Jahresabschluss im Büro"
    Und der Ordner "Mandant Huber" ist verbunden
    Wenn der Treuhänder Veilo öffnet
    Dann fragt die Startseite "Was möchten Sie wissen?"
    Und zeigt Veilo "Prüfung aktiv"
    Und zeigt die Seitenleiste "Lokales Modell bereit"
    Und zeigt die Seitenleiste "Mandant Huber – 1 Datei"
    Und zeigt die Seitenleiste "Claude (Anthropic)"

  @web @desktop
  Szenario: Ohne verbundenen Ordner zeigt die Startseite, wie man einen verbindet
    Wenn der Treuhänder Veilo öffnet
    Dann zeigt die Startseite den Hinweis "Noch kein Ordner verbunden"

  @web @desktop
  Szenario: Ist das lokale Modell nicht erreichbar, zeigt die Seitenleiste das
    Angenommen das lokale Modell ist nicht erreichbar
    Wenn der Treuhänder Veilo öffnet
    Dann zeigt die Seitenleiste "Lokales Modell offline"

  @web @desktop
  Szenario: Im schmalen Fenster wird die Seitenleiste zum Menü
    Angenommen das Fenster ist 600 Pixel breit
    Wenn der Treuhänder das Menü öffnet
    Dann ist das Menü offen
    Wenn der Treuhänder Esc drückt
    Dann ist das Menü zu
    Und scrollt die Seite nicht seitwärts

  @web @desktop
  Szenario: Die Taste / setzt den Cursor ins Fragefeld
    Wenn der Treuhänder Veilo öffnet
    Und der Treuhänder ausserhalb des Fragefelds "/" drückt
    Dann steht der Cursor im Fragefeld
