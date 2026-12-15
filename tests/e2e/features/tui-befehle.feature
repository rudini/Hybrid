# language: de
@tuibefehle @tui
Funktionalität: Befehle der TUI
  Als Treuhänder, der lieber im Terminal arbeitet,
  möchte ich Veilo mit kurzen Befehlen steuern
  damit ich ohne Maus sehe und einstelle, was Veilo tut

  Grundlage:
    Angenommen im Ordner "Mandant Huber" liegt "notiz.txt" mit "Besprechung zum Jahresabschluss im Büro"
    Und im Ordner "Mandant Huber" liegt "lohn.txt" mit "Lohnausweis 2025"
    Und der Ordner "Mandant Huber" ist verbunden

  Szenario: Beim Start zeigt die TUI Ordner, Prüfung und Modus
    Wenn der Treuhänder die TUI startet
    Dann zeigt die TUI beim Start "Ordner: Mandant Huber (2 Dateien)"
    Und zeigt die TUI beim Start "Privacy Gate: ● aktiv"
    Und zeigt die TUI beim Start "Hybrid-Modus"

  Szenario: /help listet die Befehle
    Wenn der Treuhänder "/help" eingibt
    Dann zeigt die TUI "Befehle"
    Und zeigt die TUI "/privacy"
    Und zeigt die TUI "Shift+Tab"

  Szenario: Ein unbekannter Befehl verweist auf /help
    Wenn der Treuhänder "/steuern" eingibt
    Dann zeigt die TUI "Unbekannter Befehl: /steuern (Tippen Sie /help)"

  Szenario: /status zeigt Modus, Online-KI, lokales Modell und Ordner
    Wenn der Treuhänder "/status" eingibt
    Dann zeigt die TUI "Hybrid-Modus"
    Und zeigt die TUI "● angemeldet"
    Und zeigt die TUI "erreichbar (2 Modelle geladen)"
    Und zeigt die TUI "Ordner"

  Szenario: /strict schaltet den strikten Modus für diese Sitzung ein
    Wenn der Treuhänder "/strict on" eingibt
    Dann zeigt die TUI "Strikter Privacy-Modus EIN"
    Wenn der Treuhänder "/status" eingibt
    Dann zeigt die TUI "aktiv (WebSearch nach Dateizugriff gesperrt)"

  Szenario: /local und /hybrid wechseln den Modus
    Wenn der Treuhänder "/local" eingibt
    Dann zeigt die TUI "Privat-Modus aktiv: Nur das lokale Modell arbeitet, nichts verlässt diesen Mac."
    Wenn der Treuhänder "/hybrid" eingibt
    Dann zeigt die TUI "Hybrid-Modus aktiv"

  Szenario: /new beginnt ein neues Gespräch
    Wenn der Treuhänder "/new" eingibt
    Dann zeigt die TUI "Neues Gespräch gestartet"

  Szenario: /lang en stellt die TUI auf Englisch
    Wenn der Treuhänder "/lang en" eingibt
    Und der Treuhänder "/help" eingibt
    Dann zeigt die TUI "Commands"

  Szenario: /cloud nennt die aktive Online-KI
    Wenn der Treuhänder "/cloud" eingibt
    Dann zeigt die TUI "Aktive Online-KI: claude"

  Szenario: /cloud wechselt die Online-KI für diese Sitzung
    Wenn der Treuhänder "/cloud codex" eingibt
    Dann zeigt die TUI "Online-KI gewechselt zu codex"
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann hat Veilo die Frage an "codex" gestellt
    Und steht in der gespeicherten Konfiguration nicht "codex"

  Szenario: /cloud mit --save speichert die Online-KI dauerhaft
    Wenn der Treuhänder "/cloud codex --save" eingibt
    Dann zeigt die TUI "Online-KI gewechselt zu codex und gespeichert"
    Und steht in der gespeicherten Konfiguration "codex"

  Szenario: /cloud wählt auch ein bestimmtes Modell
    Wenn der Treuhänder "/cloud opencode e2e/deep-model" eingibt
    Und der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann hat Veilo bei der Online-KI das Modell "e2e/deep-model" verlangt

  Szenario: /cloud lehnt eine unbekannte Online-KI ab
    Wenn der Treuhänder "/cloud gemini" eingibt
    Dann zeigt die TUI "Unbekannte Online-KI: gemini"

  Szenario: /cloud lehnt eine Online-KI ab, die auf dem Mac fehlt
    Angenommen "codex" ist auf diesem Mac nicht installiert
    Wenn der Treuhänder "/cloud codex" eingibt
    Dann zeigt die TUI "codex ist auf diesem Mac nicht installiert"

  Szenariogrundriss: <Befehl> beendet die TUI ordentlich
    Wenn der Treuhänder "<Befehl>" eingibt
    Dann endet die TUI mit Code 0

    Beispiele:
      | Befehl |
      | /quit  |
      | /exit  |
      | /q     |

  Szenario: Ctrl+D beendet die TUI
    Wenn der Treuhänder in der leeren Eingabe Ctrl+D drückt
    Dann endet die TUI mit Code 0
