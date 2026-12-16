# language: de
@frage
Funktionalität: Frage stellen
  Als Treuhänder
  möchte ich der Online-KI Fragen zu meinen Unterlagen stellen
  damit ich Antworten bekomme, ohne dass private Angaben meiner Mandanten den Mac verlassen

  Grundlage:
    Angenommen die Prüfung erkennt "Urs Tanner" als Person
    Und im Ordner "Mandant Huber" liegt "lohn.txt" mit "Lohnausweis 2025 von Urs Tanner, Bruttolohn CHF 98'000"
    Und im Ordner "Mandant Huber" liegt "notiz.txt" mit "Besprechung zum Jahresabschluss im Büro"
    Und der Ordner "Mandant Huber" ist verbunden

  @web @desktop @tui
  Szenario: Die Online-KI beantwortet eine Frage
    Angenommen die Online-KI antwortet auf "Mehrwertsteuer" mit "Der Normalsatz beträgt 8,1 %."
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann lautet die Antwort "Der Normalsatz beträgt 8,1 %."

  @web @desktop @tui
  Szenario: Ein Name in der Frage geht nur als Platzhalter an die Online-KI
    Angenommen die Online-KI antwortet auf "Brief" mit "Der Brief an [PERSON_1] ist freundlich."
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Dann hat die Online-KI die Frage "Ist der Brief an [PERSON_1] freundlich?" erhalten
    Und hat die Online-KI nirgends "Urs Tanner" erhalten
    Und lautet die Antwort "Der Brief an Urs Tanner ist freundlich."

  @web @desktop
  Szenario: Die Antwort hebt hervor, welche Werte erst auf dem Mac eingesetzt wurden
    Angenommen die Online-KI antwortet auf "Brief" mit "Der Brief an [PERSON_1] ist freundlich."
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Dann hebt die Antwort "Urs Tanner" als auf dem Mac eingesetzt hervor
    Und sagt der Datenschutz-Kasten "1 erkannter privater Wert ging nur als Platzhalter an die Cloud."

  @web @desktop @tui
  Szenario: Eine Kartennummer in der Frage wird nicht gesendet
    Wenn der Treuhänder fragt "Belaste die Karte 4111 1111 1111 1111 mit CHF 20"
    Dann meldet Veilo "Nicht gesendet"
    Und hat die Online-KI nichts erhalten

  @web @desktop @tui
  Szenario: Eine sensible Datei liest nur das lokale Modell
    Angenommen die Online-KI liest bei "Lohn" die Datei "lohn.txt"
    Und die Online-KI lässt bei "Lohn" das lokale Modell "lohn.txt" zusammenfassen und antwortet "Zusammenfassung: {result}"
    Wenn der Treuhänder fragt "Wie hoch ist der Lohn?"
    Dann bleibt die Datei "lohn.txt" auf dem Mac
    Und hat die Online-KI nirgends "Urs Tanner" erhalten
    Und enthält die Antwort "Lohnausweis 2025 von Urs Tanner"

  @web @desktop @tui
  Szenario: Eine Steuererklärung gilt auch ohne Namen als sensibel
    Angenommen im Ordner "Mandant Huber" liegt "steuern.txt" mit "Steuererklärung 2025, Abgabe bis Ende März"
    Und die Online-KI liest bei "Steuern" die Datei "steuern.txt"
    Und die Online-KI lässt bei "Steuern" das lokale Modell "steuern.txt" zusammenfassen und antwortet "Zusammenfassung: {result}"
    Wenn der Treuhänder fragt "Was steht in den Steuern?"
    Dann bleibt die Datei "steuern.txt" auf dem Mac
    Und enthält die Antwort "Steuererklärung 2025"

  @web @desktop @tui
  Szenario: Eine unbedenkliche Datei geht geprüft an die Online-KI
    Angenommen die Online-KI liest bei "Notiz" die Datei "notiz.txt" und antwortet "Gelesen: {result}"
    Wenn der Treuhänder fragt "Was steht in der Notiz?"
    Dann ging die Datei "notiz.txt" geprüft an die Online-KI
    Und lautet die Antwort "Gelesen: Besprechung zum Jahresabschluss im Büro"

  @web @desktop
  Szenario: Die Schritte zeigen, was für die Antwort getan wurde
    Angenommen die Online-KI liest bei "Notiz" die Datei "notiz.txt" und antwortet "Gelesen."
    Wenn der Treuhänder fragt "Was steht in der Notiz?"
    Und der Treuhänder die Schritte der Antwort ansieht
    Dann zeigen die Schritte "notiz.txt"

  @tui
  Szenario: Die TUI zeigt jeden Schritt der Online-KI
    Angenommen die Online-KI liest bei "Notiz" die Datei "notiz.txt" und antwortet "Gelesen."
    Wenn der Treuhänder fragt "Was steht in der Notiz?"
    Dann zeigt die TUI den Schritt "Datei lesen (notiz.txt)"
    Und zeigt die TUI "AN CLOUD notiz.txt"

  @web @desktop @tui
  Szenario: Die Websuche nennt ihre Quellen
    Angenommen die Online-KI sucht bei "Zinssatz" im Web nach "Referenzzinssatz" und findet "https://www.bwo.admin.ch/referenzzinssatz"
    Wenn der Treuhänder fragt "Wie hoch ist der Zinssatz?"
    Dann nennt die Antwort die Quelle "bwo.admin.ch"

  @web @desktop @tui
  Szenario: Nachdem Dateiinhalte an die Online-KI gingen, öffnet sie keine Webseiten mehr
    Angenommen die Online-KI liest bei "Notiz" die Datei "notiz.txt" und antwortet "Gelesen."
    Und die Online-KI ruft bei "Gesetz" die Webseite "https://www.fedlex.admin.ch/mwstg" ab
    Wenn der Treuhänder fragt "Was steht in der Notiz?"
    Und der Treuhänder nach der Antwort fragt "Was sagt das Gesetz?"
    Dann hat Veilo der Online-KI "WebFetch" verweigert
    Und sagt Veilo, dass in diesem Gespräch nur noch die Websuche geht

  @web @desktop @tui
  Szenario: Im strikten Modus sucht die Online-KI nach Dateizugriff auch nicht mehr im Web
    Angenommen der strikte Modus ist eingeschaltet
    Und die Online-KI liest bei "Notiz" die Datei "notiz.txt" und antwortet "Gelesen."
    Und die Online-KI sucht bei "Gesetz" im Web nach "MWSTG" und findet "https://www.fedlex.admin.ch/mwstg"
    Wenn der Treuhänder fragt "Was steht in der Notiz?"
    Und der Treuhänder nach der Antwort fragt "Was sagt das Gesetz?"
    Dann hat Veilo der Online-KI "WebSearch" verweigert

  @web @desktop @tui
  Szenario: Der Treuhänder stoppt eine laufende Antwort
    Angenommen die Online-KI braucht für "Jahresabschluss" sehr lange
    Wenn der Treuhänder fragt "Erstelle den Jahresabschluss"
    Und der Treuhänder die Antwort stoppt
    Dann zeigt Veilo, dass die Antwort abgebrochen wurde
    Und kann der Treuhänder weiter fragen

  @tui
  Szenario: Ctrl+C bricht nur die laufende Antwort ab, nicht die TUI
    Angenommen die Online-KI braucht für "Jahresabschluss" sehr lange
    Wenn der Treuhänder fragt "Erstelle den Jahresabschluss"
    Und der Treuhänder Ctrl+C drückt
    Dann zeigt Veilo, dass die Antwort abgebrochen wurde
    Und kann der Treuhänder weiter fragen

  @web @desktop @tui
  Szenario: Eine Folgefrage setzt das Gespräch mit denselben Platzhaltern fort
    Angenommen die Online-KI antwortet auf "Brief" mit "Ja."
    Und die Online-KI antwortet auf "Adresse" mit "Unbekannt."
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder nach der Antwort fragt "Kennst du die Adresse von Urs Tanner?"
    Dann hat die Online-KI die Frage "Kennst du die Adresse von [PERSON_1]?" erhalten
    Und setzt die Online-KI das Gespräch fort

  @web @desktop
  Szenario: Ein Fehler der Online-KI wird verständlich gemeldet und die Frage lässt sich nochmals stellen
    Angenommen die Online-KI bricht bei "Bilanz" mit dem Fehler "Overloaded" ab
    Wenn der Treuhänder fragt "Prüfe die Bilanz"
    Dann meldet Veilo "Die Online-KI hat die Anfrage mit einem Fehler abgebrochen."
    Wenn der Treuhänder die Frage nochmals stellt
    Dann hat die Online-KI 2 Fragen erhalten

  @web @desktop
  Szenario: Bricht Veilo mitten in der Antwort ab, sagt die Seite, wie es weitergeht
    Angenommen die Online-KI braucht für "Bilanz" sehr lange
    Wenn der Treuhänder fragt "Wie sieht die Bilanz aus?"
    Und Veilo während der Antwort unerwartet endet
    Dann meldet Veilo "Verbindung zum Veilo-Server unterbrochen"
    Und meldet Veilo "Veilo neu starten und diese Seite neu laden"

  @web @desktop
  Szenario: Läuft Veilo nicht mehr, sagt die Seite, wie es weitergeht
    Wenn der Treuhänder Veilo öffnet
    Und Veilo unerwartet endet
    Und der Treuhänder fragt "Wie sieht die Bilanz aus?"
    Dann meldet Veilo "Verbindung zum Veilo-Server unterbrochen"
    Und meldet Veilo "Veilo neu starten"

  @tui
  Szenario: Ein Fehler der Online-KI wird in der TUI gemeldet
    Angenommen die Online-KI bricht bei "Bilanz" mit dem Fehler "Overloaded" ab
    Wenn der Treuhänder fragt "Prüfe die Bilanz"
    Dann meldet Veilo "Overloaded"
    Und kann der Treuhänder weiter fragen

  @web @desktop @tui
  Szenario: Ist das lokale Modell nicht erreichbar, bleibt die Datei auf dem Mac und Veilo sagt es
    Angenommen das lokale Modell ist nicht erreichbar
    Und die Online-KI lässt bei "Lohn" das lokale Modell "lohn.txt" zusammenfassen und antwortet "Zusammenfassung: {result}"
    Wenn der Treuhänder fragt "Wie hoch ist der Lohn?"
    Dann meldet Veilo, dass das lokale Modell nicht erreichbar ist
    Und hat die Online-KI nirgends "Urs Tanner" erhalten

  @web @desktop
  Szenario: Die kopierte Antwort enthält die echten Werte
    Angenommen die Online-KI antwortet auf "Brief" mit "Der Brief an [PERSON_1] ist freundlich."
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder die Antwort kopiert
    Dann hat der Treuhänder "Der Brief an Urs Tanner ist freundlich." kopiert

  @web @desktop
  Szenario: Der Datenschutz-Kasten zeigt Zeichen für Zeichen, was an die Cloud ging
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder die Details des Datenschutz-Kastens öffnet
    Dann zeigt der Datenschutz-Kasten als gesendet "Ist der Brief an [PERSON_1] freundlich?"
    Und zeigt der Datenschutz-Kasten "Urs Tanner" als "Person" aus "Ihre Frage"

  @web
  Szenario: Was an die Cloud ging, lädt der Browser als Textdatei herunter
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder den gesendeten Text "Ihre Frage" als Textdatei speichert
    Dann hat der Browser "an-die-cloud-ihre-frage.txt" heruntergeladen
    Und enthält die gespeicherte Datei "Ist der Brief an [PERSON_1] freundlich?"

  @web @desktop
  Szenario: Ein öffentlicher Name lässt sich für die Websuche freigeben
    Angenommen die Prüfung erkennt "Roger Federer" als Person
    Wenn der Treuhänder fragt "Wie alt ist Roger Federer?"
    Und der Treuhänder "Roger Federer" im Datenschutz-Kasten nicht mehr ersetzen lässt
    Dann hat die Online-KI die Frage "Wie alt ist Roger Federer?" erhalten

  @tui
  Szenario: /privacy und /outbox zeigen, was ersetzt und was gesendet wurde
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder "/privacy" eingibt
    Dann zeigt die TUI "[PERSON_1] Person Urs Tanner"
    Wenn der Treuhänder "/outbox" eingibt
    Dann zeigt die TUI "Ist der Brief an [PERSON_1] freundlich?"

  @tui
  Szenario: /privacy all zeigt die Platzhalter des ganzen Gesprächs
    Angenommen die Prüfung erkennt "Beat Zurbuchen" als Person
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder nach der Antwort fragt "Und der an Beat Zurbuchen?"
    Und der Treuhänder "/privacy all" eingibt
    Dann zeigt die TUI "Urs Tanner"
    Und zeigt die TUI "Beat Zurbuchen"

  @web @desktop
  Szenario: Eine frühere Frage lässt sich mit der Pfeiltaste zurückholen
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder im leeren Fragefeld die Pfeiltaste nach oben drückt
    Dann steht im Fragefeld "Wie hoch ist die Mehrwertsteuer?"

  @web @desktop
  Szenario: Das Werkzeug «Im Web suchen» beginnt eine Frage
    Wenn der Treuhänder das Werkzeug "Im Web suchen" wählt
    Dann steht im Fragefeld "Was gibt es Neues zu "

  @web @desktop
  Szenario: Eine zweite Frage während einer laufenden Antwort wird abgelehnt
    Angenommen die Online-KI braucht für "Jahresabschluss" sehr lange
    Wenn der Treuhänder fragt "Erstelle den Jahresabschluss"
    Und der Treuhänder in einem zweiten Fenster fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann meldet Veilo im zweiten Fenster "Gerade läuft schon eine Frage"

  @tui
  Szenario: Mit Esc+Enter wird die Frage mehrzeilig
    Wenn der Treuhänder "Erste Zeile" tippt, Esc+Enter drückt und "zweite Zeile" sendet
    Dann hat die Online-KI die Frage "Erste Zeile\nzweite Zeile" erhalten
