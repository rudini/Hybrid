# language: de
@freigabe
Funktionalität: Freigabe vor dem Senden
  Als Treuhänder
  möchte ich jeden Text sehen, bevor er an die Online-KI geht, und weitere Stellen ersetzen lassen
  damit nichts hinausgeht, was die Prüfung übersehen hat, und schon Ersetztes ersetzt bleibt

  Grundlage:
    Angenommen die Prüfung erkennt "Urs Tanner" als Person
    Und die Freigabe vor dem Senden ist eingeschaltet
    Und die Online-KI antwortet auf "plant" mit "Der Plan steht."

  @web @desktop @tui
  Szenario: Eine zusätzlich markierte Stelle geht nur als Platzhalter an die Online-KI
    Wenn der Treuhänder fragt "Was plant Urs Tanner für Projekt Adler?"
    Und der Treuhänder in der Freigabe "Projekt Adler" zusätzlich ersetzen lässt
    Und der Treuhänder den Text freigibt
    Dann lautet die Antwort "Der Plan steht."
    Und hat die Online-KI die Frage "Was plant [PERSON_1] für [PII_1]?" erhalten
    Und hat die Online-KI nirgends "Projekt Adler" erhalten

  @web @desktop @tui
  Szenario: Eine schon geschwärzte Stelle lässt sich nicht nochmals ersetzen
    Wenn der Treuhänder fragt "Was plant Urs Tanner für Projekt Adler?"
    Und der Treuhänder in der Freigabe "PERSON_1] für" markiert
    Dann lässt Veilo die Markierung nicht nochmals ersetzen
    Wenn der Treuhänder den Text freigibt
    Dann lautet die Antwort "Der Plan steht."
    Und hat die Online-KI die Frage "Was plant [PERSON_1] für Projekt Adler?" erhalten
