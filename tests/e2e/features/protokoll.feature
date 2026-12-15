# language: de
@protokoll
Funktionalität: Protokoll
  Als Treuhänder
  möchte ich nachlesen können, was meinen Mac verlassen hat
  damit ich gegenüber Mandanten und Aufsicht belegen kann, dass keine privaten Werte in die Cloud gingen

  Grundlage:
    Angenommen die Prüfung erkennt "Urs Tanner" als Person

  @web @desktop @tui
  Szenario: Das Protokoll hält die Frage nur mit Platzhaltern fest
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder nach der Antwort das Protokoll öffnet
    Dann steht im Protokoll "Ist der Brief an [PERSON_1] freundlich?"
    Und steht im Protokoll nirgends "Urs Tanner"

  @web @desktop
  Szenario: Ohne Frage ist das Protokoll leer
    Wenn der Treuhänder das Protokoll öffnet
    Dann steht im Protokoll "Das Protokoll ist leer."

  @tui
  Szenario: Ohne Frage gibt es in der TUI noch kein Protokoll
    Wenn der Treuhänder "/audit" eingibt
    Dann zeigt die TUI "Noch kein Audit-Log vorhanden."

  @web @desktop
  Szenario: Das Protokoll leeren, nachdem Veilo nachgefragt hat
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder nach der Antwort das Protokoll öffnet
    Und der Treuhänder das Protokoll leert und die Rückfrage bestätigt
    Dann steht im Protokoll "Protokoll geleert"
    Und steht im Protokoll nirgends "[PERSON_1]"

  @tui
  Szenario: /audit clear leert das Protokoll erst mit «yes»
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder "/audit clear" eingibt
    Dann zeigt die TUI "Zum Bestätigen: /audit clear yes"
    Wenn der Treuhänder "/audit clear yes" eingibt
    Dann zeigt die TUI "Audit-Log geleert."

  @tui
  Szenario: /audit turn zeigt nur die letzte Antwort
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder "/audit turn" eingibt
    Dann zeigt die TUI "Audit-Log · letzte Antwort"
    Und zeigt die TUI "[PERSON_1]"

  @web @desktop
  Szenario: Jede Antwort zeigt ihr eigenes Protokoll
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder die Details des Datenschutz-Kastens öffnet
    Dann zeigt das Protokoll der Antwort "Ist der Brief an [PERSON_1] freundlich?"

  @web @desktop @tui
  Szenario: Mit «Nur lokal» verlässt nichts den Mac, und das Protokoll bleibt leer
    Wenn der Treuhänder auf «Nur lokal» umschaltet
    Und der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder nach der Antwort das Protokoll öffnet
    Dann ist das Protokoll leer
