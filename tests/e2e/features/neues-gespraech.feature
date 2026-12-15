# language: de
@neuesgespraech
Funktionalität: Neues Gespräch
  Als Treuhänder
  möchte ich für jeden Mandanten ein neues Gespräch beginnen
  damit nichts aus dem vorherigen Fall in den nächsten gelangt

  Grundlage:
    Angenommen die Prüfung erkennt "Urs Tanner" als Person

  @web @desktop @tui
  Szenario: Ein neues Gespräch setzt das alte nicht fort
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder nach der Antwort ein neues Gespräch beginnt
    Und der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann lautet die Antwort "Antwort der Online-KI auf: Wie hoch ist die Mehrwertsteuer?"
    Und setzt die Online-KI das Gespräch nicht fort

  @web @desktop
  Szenario: Das neue Gespräch beginnt auf der leeren Startseite
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder nach der Antwort ein neues Gespräch beginnt
    Dann zeigt Veilo keine Antworten mehr
    Und fragt die Startseite "Was möchten Sie wissen?"

  @web @desktop
  Szenariogrundriss: <Kürzel> beginnt ein neues Gespräch
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder nach der Antwort "<Kürzel>" drückt
    Dann zeigt Veilo keine Antworten mehr

    Beispiele:
      | Kürzel |
      | Ctrl+K |
      | ⌘K     |

  @web @desktop @tui
  Szenario: Im neuen Gespräch darf die Online-KI wieder Webseiten öffnen
    Angenommen im Ordner "Mandant Huber" liegt "notiz.txt" mit "Besprechung zum Jahresabschluss im Büro"
    Und der Ordner "Mandant Huber" ist verbunden
    Und die Online-KI liest bei "Notiz" die Datei "notiz.txt" und antwortet "Gelesen."
    Und die Online-KI ruft bei "Gesetz" die Webseite "https://www.fedlex.admin.ch/mwstg" ab
    Wenn der Treuhänder fragt "Was steht in der Notiz?"
    Und der Treuhänder nach der Antwort ein neues Gespräch beginnt
    Und der Treuhänder fragt "Was sagt das Gesetz?"
    Dann hat die Online-KI die Webseite "https://www.fedlex.admin.ch/mwstg" geöffnet
