# language: de
@desktop
Funktionalität: Veilo als Mac-App
  Als Treuhänder, der Veilo als App im Dock hat,
  möchte ich, dass sich die App wie ein Mac-Programm verhält
  damit ich Ordner hineinziehe, Texte sichere und Veilo ohne Reste beende

  Szenario: Die Seite weiss, dass sie in der App läuft
    Wenn der Treuhänder Veilo öffnet
    Dann läuft die Seite als Mac-App

  Szenario: Das Menü «Einstellungen …» öffnet die Einstellungen
    Wenn der Treuhänder im Menü «Einstellungen …» wählt
    Dann sind die Einstellungen offen

  Szenario: Während einer Antwort piept das Menü «Einstellungen …» nur
    Angenommen die Online-KI braucht für "Jahresabschluss" sehr lange
    Wenn der Treuhänder fragt "Erstelle den Jahresabschluss"
    Und der Treuhänder während der Antwort im Menü «Einstellungen …» wählt
    Dann piept die App
    Und sind die Einstellungen zu

  Szenario: Ordner auf das Dock-Symbol ziehen verbindet sie
    Angenommen im Ordner "Mandant Huber" liegt "notiz.txt" mit "Besprechung zum Jahresabschluss im Büro"
    Wenn der Treuhänder den Ordner "Documents/Mandant Huber" auf das Dock-Symbol zieht
    Dann zeigt die Seitenleiste "Mandant Huber – 1 Datei"
    Und meldet die App keinen Fehler

  Szenario: Einen ungeeigneten Ordner auf das Dock-Symbol ziehen meldet die App
    Wenn der Treuhänder den Ordner "" auf das Dock-Symbol zieht
    Dann meldet die App "Wählen Sie einen einzelnen Ordner, nicht den ganzen Benutzerordner oder ein ganzes Laufwerk."

  Szenario: Was an die Cloud ging, speichert die App als Textdatei
    Angenommen die Prüfung erkennt "Urs Tanner" als Person
    Wenn der Treuhänder fragt "Ist der Brief an Urs Tanner freundlich?"
    Und der Treuhänder den gesendeten Text "Ihre Frage" als Textdatei speichert
    Dann hat die App "an-die-cloud-ihre-frage.txt" gespeichert
    Und enthält die gespeicherte Datei "Ist der Brief an [PERSON_1] freundlich?"

  Szenario: Links zu Quellen öffnet die App im Standardbrowser
    Angenommen die Online-KI sucht bei "Zinssatz" im Web nach "Referenzzinssatz" und findet "https://www.bwo.admin.ch/referenzzinssatz"
    Wenn der Treuhänder fragt "Wie hoch ist der Zinssatz?"
    Und der Treuhänder den Link in der Antwort öffnet
    Dann öffnet die App "https://www.bwo.admin.ch/referenzzinssatz" im Standardbrowser

  Szenario: «Neu laden» beginnt mit einer leeren Seite
    Wenn der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Und der Treuhänder nach der Antwort im Menü «Neu laden» wählt
    Dann zeigt Veilo keine Antworten mehr
    Und fragt die Startseite "Was möchten Sie wissen?"

  Szenario: Beim Beenden bleiben keine Kopien von Anhängen zurück
    Angenommen der Treuhänder hat die Datei "rechnung.txt" mit "Rechnung Nr. 4711 über CHF 1'200"
    Wenn der Treuhänder die Datei "rechnung.txt" anhängt
    Und der Treuhänder die App beendet
    Dann läuft Veilo nicht mehr
    Und liegen keine Kopien von Anhängen mehr auf dem Mac

  Szenario: Stürzt die App ab, beendet sich auch Veilo im Hintergrund
    Wenn der Treuhänder Veilo öffnet
    Und die App abstürzt
    Dann läuft Veilo nicht mehr
