# language: de
@tastatur @web @desktop
Funktionalität: Bedienung mit der Tastatur
  Als Treuhänder, der lieber tippt als klickt,
  möchte ich Veilo ganz mit der Tastatur bedienen
  damit ich schnell arbeite und Veilo auch mit Screenreader nutzbar ist

  Szenario: Enter sendet die Frage, Shift+Enter beginnt eine neue Zeile
    Wenn der Treuhänder "Erste Zeile" tippt, Shift+Enter drückt, "zweite Zeile" tippt und Enter drückt
    Dann hat die Online-KI die Frage "Erste Zeile\nzweite Zeile" erhalten

  Szenario: Esc stoppt eine laufende Antwort
    Angenommen die Online-KI braucht für "Jahresabschluss" sehr lange
    Wenn der Treuhänder fragt "Erstelle den Jahresabschluss"
    Und der Treuhänder während der Antwort Esc drückt
    Dann zeigt Veilo, dass die Antwort abgebrochen wurde

  Szenario: Die Reiter einer Antwort wechseln mit den Pfeiltasten
    Angenommen im Ordner "Mandant Huber" liegt "notiz.txt" mit "Besprechung zum Jahresabschluss im Büro"
    Und der Ordner "Mandant Huber" ist verbunden
    Und die Online-KI liest bei "Notiz" die Datei "notiz.txt" und antwortet "Gelesen."
    Wenn der Treuhänder fragt "Was steht in der Notiz?"
    Und der Treuhänder im Reiter «Antwort» die Pfeiltaste nach rechts drückt
    Dann ist der Reiter "Quellen" gewählt

  Szenario: ↑ überschreibt keinen angefangenen Text
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder nach der Antwort "Entwurf" tippt und ↑ drückt
    Dann steht im Fragefeld "Entwurf"

  Szenario: ↓ führt von der zurückgeholten Frage wieder zum leeren Feld
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder im leeren Fragefeld die Pfeiltaste nach oben drückt
    Und der Treuhänder die Pfeiltaste nach unten drückt
    Dann steht im Fragefeld ""
