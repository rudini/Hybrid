# language: de
@sprache
Funktionalität: Sprache
  Als Treuhänder mit englischsprachigen Mitarbeitenden
  möchte ich Veilo auf Englisch stellen können
  damit alle im Büro Veilo verstehen

  @web @desktop
  Szenario: Auf Englisch gestellt spricht die Seite Englisch
    Angenommen Veilo ist auf Englisch gestellt
    Wenn der Treuhänder Veilo öffnet
    Dann ist die Sprache der Seite "en"
    Und fragt die Startseite "What would you like to know?"

  @web @desktop
  Szenario: Auf Deutsch gestellt spricht die Seite Deutsch
    Wenn der Treuhänder Veilo öffnet
    Dann ist die Sprache der Seite "de"
    Und fragt die Startseite "Was möchten Sie wissen?"

  @tui
  Szenario: Auf Englisch gestellt spricht die TUI Englisch
    Angenommen Veilo ist auf Englisch gestellt
    Wenn der Treuhänder die TUI startet
    Dann zeigt die TUI beim Start "Hybrid Mode"
