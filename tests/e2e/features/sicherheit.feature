# language: de
@sicherheit @web
Funktionalität: Schutz vor fremden Webseiten
  Als Treuhänder
  möchte ich, dass nur mein eigenes Veilo-Fenster mit Veilo sprechen kann
  damit eine Webseite, die ich nebenher öffne, weder Fragen stellt noch meine Daten liest

  Grundlage:
    Angenommen Veilo läuft für den Treuhänder

  Szenario: Ohne den Schlüssel des Fensters gibt Veilo nichts heraus
    Wenn eine fremde Webseite "/info" ohne Schlüssel abruft
    Dann lehnt Veilo mit 403 ab

  Szenario: Eine fremde Webseite kann keine Frage stellen
    Wenn eine fremde Webseite ohne Schlüssel eine Frage an "/ask" sendet
    Dann lehnt Veilo mit 403 ab
    Und hat die Online-KI nichts bekommen

  Szenario: Eine Anfrage unter fremdem Hostnamen wird abgelehnt (DNS-Rebinding)
    Wenn eine fremde Webseite "/info" unter dem Host "evil.example:80" abruft
    Dann lehnt Veilo mit 403 ab

  Szenario: Unbekannte Adressen gibt es nicht
    Wenn eine fremde Webseite "/../../etc/passwd" abruft
    Dann lehnt Veilo mit 404 ab

  Szenario: Mit dem Schlüssel des Fensters antwortet Veilo
    Wenn eine fremde Webseite "/info" mit dem Schlüssel des Fensters abruft
    Dann antwortet Veilo mit 200
