# language: de
@anmeldung
Funktionalität: Anmeldung bei der Online-KI
  Als Treuhänder
  möchte ich merken, wenn meine Anmeldung bei der Online-KI abgelaufen ist, und mich direkt neu anmelden
  damit eine Frage nicht einfach scheitert

  @web @desktop
  Szenario: Die Seitenleiste zeigt, dass die Online-KI nicht angemeldet ist
    Angenommen der Treuhänder ist bei der Online-KI nicht angemeldet
    Wenn der Treuhänder Veilo öffnet
    Dann zeigt die Seitenleiste "Nicht angemeldet – Anmeldung öffnen"

  @web @desktop
  Szenario: Nach der Anmeldung stellt Veilo die Frage von selbst nochmals
    Angenommen der Treuhänder ist bei der Online-KI nicht angemeldet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann meldet Veilo "Anmeldung bei Claude (Anthropic) abgelaufen"
    Wenn der Treuhänder sich bei der Online-KI anmeldet
    Dann lautet die Antwort "Antwort der Online-KI auf: Wie hoch ist die Mehrwertsteuer?"
    Und hat die Online-KI 2 Fragen erhalten

  @web @desktop
  Szenario: Schlägt die Anmeldung fehl, sagt Veilo warum
    Angenommen der Treuhänder ist bei der Online-KI nicht angemeldet
    Und die Anmeldung bei der Online-KI schlägt fehl
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder sich bei der Online-KI anmeldet
    Dann meldet Veilo "Anmeldung fehlgeschlagen"

  @web @desktop
  Szenario: In den Einstellungen neu anmelden
    Wenn der Treuhänder sich in den Einstellungen neu anmeldet
    Dann melden die Einstellungen zur Anmeldung "Bei Claude (Anthropic) angemeldet."

  @web @desktop
  Szenario: Während der Anmeldung im Browser zeigt Veilo den Link und lässt abbrechen
    Angenommen die Anmeldung bei der Online-KI wartet auf den Browser
    Wenn der Treuhänder sich in den Einstellungen neu anmeldet
    Dann führt der Link zur Anmeldung nach "https://claude.ai/oauth/authorize?code=e2e-login"
    Wenn der Treuhänder die Anmeldung abbricht
    Dann melden die Einstellungen zur Anmeldung "Anmeldung abgebrochen."

  @web @desktop
  Szenario: Eine fehlgeschlagene Anmeldung in den Einstellungen
    Angenommen die Anmeldung bei der Online-KI schlägt fehl
    Wenn der Treuhänder sich in den Einstellungen neu anmeldet
    Dann melden die Einstellungen zur Anmeldung "Anmeldung fehlgeschlagen"

  @tui
  Szenario: Die TUI verweist bei abgelaufener Anmeldung auf /login
    Angenommen der Treuhänder ist bei der Online-KI nicht angemeldet
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann meldet Veilo "/login"

  @tui
  Szenario: /login meldet bei der Online-KI an
    Angenommen der Treuhänder ist bei der Online-KI nicht angemeldet
    Wenn der Treuhänder "/login" eingibt
    Dann zeigt die TUI "Anmeldung für claude abgeschlossen."
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann lautet die Antwort "Antwort der Online-KI auf: Wie hoch ist die Mehrwertsteuer?"

  @tui
  Szenario: Schlägt /login fehl, sagt die TUI es
    Angenommen die Anmeldung bei der Online-KI schlägt fehl
    Wenn der Treuhänder "/login" eingibt
    Dann zeigt die TUI "Anmeldung beendet mit Code 1."

  @web @desktop @tui
  Szenario: Fehlt die Online-KI auf dem Mac, sagt Veilo es
    Angenommen "claude" ist auf diesem Mac nicht installiert
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann meldet Veilo "claude ist auf diesem Mac nicht installiert"
