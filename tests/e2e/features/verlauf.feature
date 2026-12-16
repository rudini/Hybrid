# language: de
@verlauf
Funktionalität: Verlauf
  Als Treuhänder
  möchte ich frühere Gespräche wiederfinden, wenn ich das will
  damit ich an einem Mandat weiterarbeiten kann, ohne dass Veilo ungefragt etwas aufbewahrt

  @web @desktop
  Szenario: Ohne Einwilligung speichert Veilo keine Gespräche
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann lautet die Antwort "Antwort der Online-KI auf: Wie hoch ist die Mehrwertsteuer?"
    Und sagt der Verlauf "Verlauf ist aus: Gespräche werden nicht gespeichert."
    Und enthält der Verlauf keine Gespräche

  @web @desktop
  Szenario: Mit eingeschaltetem Verlauf erscheint das Gespräch in der Seitenleiste
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann enthält der Verlauf das Gespräch "Wie hoch ist die Mehrwertsteuer?"

  @web @desktop
  Szenario: Ein gespeichertes Gespräch wieder öffnen
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder nach der Antwort ein neues Gespräch beginnt
    Und der Treuhänder das Gespräch "Wie hoch ist die Mehrwertsteuer?" aus dem Verlauf öffnet
    Dann lautet die Antwort "Antwort der Online-KI auf: Wie hoch ist die Mehrwertsteuer?"
    Und sagt der Datenschutz-Kasten "Gespeicherte Antwort – was damals an die Cloud ging, steht im Protokoll."

  @web @desktop
  Szenario: Ein Gespräch löschen, nachdem Veilo nachgefragt hat
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder das Gespräch "Wie hoch ist die Mehrwertsteuer?" löscht und die Rückfrage bestätigt
    Dann enthält der Verlauf keine Gespräche

  @web @desktop
  Szenario: Wer die Rückfrage verneint, behält das Gespräch
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder das Gespräch "Wie hoch ist die Mehrwertsteuer?" löscht und die Rückfrage verneint
    Dann enthält der Verlauf das Gespräch "Wie hoch ist die Mehrwertsteuer?"

  @web @desktop
  Szenario: Den ganzen Verlauf leeren
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder nach der Antwort fragt "Und der reduzierte Satz?"
    Und der Treuhänder den Verlauf leert und die Rückfrage bestätigt
    Dann enthält der Verlauf keine Gespräche
    Und zeigt Veilo keine Antworten mehr

  @web @desktop
  Szenario: Gespräche mit «Nur lokal» speichert Veilo nur mit eigener Einwilligung
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Und der Treuhänder fragt "Wie viele Ferientage hat Frau Huber?"
    Dann enthält die Antwort "Lokale Antwort zu"
    Und enthält der Verlauf keine Gespräche

  @web @desktop
  Szenario: Mit Einwilligung speichert Veilo auch Gespräche mit «Nur lokal», mit Schloss
    Angenommen der Verlauf ist eingeschaltet
    Und auch Gespräche mit «Nur lokal» werden gespeichert
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Und der Treuhänder fragt "Wie viele Ferientage hat Frau Huber?"
    Dann enthält der Verlauf das Gespräch "Wie viele Ferientage hat Frau Huber?" mit Schloss

  @web @desktop
  Szenario: Wer den Verlauf ausschaltet, kann die gespeicherten Gespräche gleich mitlöschen
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder nach der Antwort den Verlauf in den Einstellungen ausschaltet und das Löschen bestätigt
    Dann enthält der Verlauf keine Gespräche

  @tui
  Szenario: Ohne Einwilligung speichert auch die TUI keine Gespräche
    Wenn der Treuhänder "/history" eingibt
    Dann zeigt die TUI "Gespräche werden nicht gespeichert (save_history = false)."

  @tui
  Szenario: /history listet die Gespräche und setzt eines fort
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder "/history" eingibt
    Dann zeigt die TUI "Wie hoch ist die Mehrwertsteuer?"
    Wenn der Treuhänder "/history 1" eingibt
    Dann zeigt die TUI "Gespräch fortgesetzt:"

  @tui
  Szenario: /history rm löscht ein Gespräch erst mit «yes»
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder "/history rm 1" eingibt
    Dann zeigt die TUI "Zum Bestätigen: /history rm 1 yes"
    Wenn der Treuhänder "/history rm 1 yes" eingibt
    Dann zeigt die TUI "Gespräch #1 gelöscht."
    Wenn der Treuhänder "/history" eingibt
    Dann zeigt die TUI "Noch keine gespeicherten Gespräche."

  @tui
  Szenario: /history clear leert den Verlauf erst mit «yes»
    Angenommen der Verlauf ist eingeschaltet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder "/history clear" eingibt
    Dann zeigt die TUI "Zum Bestätigen: /history clear yes"
    Wenn der Treuhänder "/history clear yes" eingibt
    Dann zeigt die TUI "1 gespeicherte Gespräche gelöscht."

  @web @desktop
  Szenario: Gespräche, die älter sind als die Aufbewahrungsdauer, verschwinden aus dem Verlauf
    Angenommen der Verlauf ist eingeschaltet
    Und Gespräche werden 30 Tage aufbewahrt
    Und Veilo hat vor 40 Tagen das Gespräch "Abschluss 2023" gespeichert
    Und Veilo hat vor 5 Tagen das Gespräch "MWST drittes Quartal" gespeichert
    Wenn der Treuhänder Veilo öffnet
    Dann enthält der Verlauf das Gespräch "MWST drittes Quartal"
    Und enthält der Verlauf das Gespräch "Abschluss 2023" nicht
