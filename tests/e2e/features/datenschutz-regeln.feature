# language: de
@datenschutzregeln
Funktionalität: Datenschutz-Regeln
  Als Treuhänder
  möchte ich festlegen, was immer privat bleibt und was ich bewusst freigebe
  damit Veilo meine Kanzleiregeln einhält, auch wo die automatische Prüfung nichts erkennt

  Grundlage:
    Angenommen die Prüfung erkennt "Urs Tanner" als Person
    Und im Ordner "Mandant Huber" liegt "lohn.txt" mit "Lohnausweis 2025 von Urs Tanner"
    Und im Ordner "Mandant Huber" liegt "geheim.txt" mit "Tresorcode 7741"
    Und der Ordner "Mandant Huber" ist verbunden

  @web @desktop @tui
  Szenario: Ein privater Begriff wird ersetzt, auch wenn die Prüfung ihn nicht erkennt
    Angenommen "Projekt Falke" ist ein privater Begriff
    Wenn der Treuhänder fragt "Wie steht es um Projekt Falke?"
    Dann lautet die Antwort "Antwort der Online-KI auf: Wie steht es um Projekt Falke?"
    Und hat die Online-KI nirgends "Projekt Falke" erhalten

  @web @desktop @tui
  Szenario: Ein freigegebener öffentlicher Name geht unverändert an die Online-KI
    Angenommen die Prüfung erkennt "Roger Federer" als Person
    Und der Name "Roger Federer" ist für die Websuche freigegeben
    Wenn der Treuhänder fragt "Wie alt ist Roger Federer?"
    Dann hat die Online-KI die Frage "Wie alt ist Roger Federer?" erhalten

  @web @desktop @tui
  Szenario: Eine Datei auf der Sperrliste bleibt auf dem Mac, auch für das lokale Modell
    Angenommen "geheim.txt" steht auf der Sperrliste
    Und die Online-KI liest bei "Tresor" die Datei "geheim.txt" und antwortet "Gelesen."
    Wenn der Treuhänder fragt "Wie lautet der Tresorcode?"
    Dann lautet die Antwort "Gelesen."
    Und hat die Online-KI nirgends "7741" erhalten

  @web @desktop @tui
  Szenario: Eine Datei auf der Ausnahmeliste geht ungeprüft an die Online-KI, und Veilo sagt es deutlich
    Angenommen "lohn.txt" steht auf der Ausnahmeliste
    Und die Online-KI liest bei "Lohn" die Datei "lohn.txt" und antwortet "Gelesen."
    Wenn der Treuhänder fragt "Was steht im Lohnausweis?"
    Dann lautet die Antwort "Gelesen."
    Und warnt Veilo, dass eine Datei ungeprüft an die Online-KI ging

  @web @desktop
  Szenario: Die Seitenleiste warnt vor Ausnahmen
    Angenommen "lohn.txt" steht auf der Ausnahmeliste
    Wenn der Treuhänder Veilo öffnet
    Dann zeigt die Seitenleiste "1 Ausnahme: passende Dateien gehen ungeprüft an die Cloud"

  @tui
  Szenario: Die TUI nennt beim Start Ausnahmeliste, Sperrliste und strikten Modus
    Angenommen "lohn.txt" steht auf der Ausnahmeliste
    Und "geheim.txt" steht auf der Sperrliste
    Und der strikte Modus ist eingeschaltet
    Wenn der Treuhänder die TUI startet
    Dann zeigt die TUI beim Start "⚠ Ausnahmeliste upload_anyway aktiv (1 Muster)"
    Und zeigt die TUI beim Start "🛡 Sperrliste always_local aktiv (1 Muster)"
    Und zeigt die TUI beim Start "🔒 Strikter Privacy-Modus aktiv"
