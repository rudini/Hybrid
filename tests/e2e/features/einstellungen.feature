# language: de
@einstellungen @web @desktop
Funktionalität: Einstellungen
  Als Treuhänder
  möchte ich festlegen, welche Online-KI und welches lokale Modell Veilo nutzt und was immer privat bleibt
  damit Veilo zu meiner Kanzlei und meinen Mandanten passt

  Szenario: Die Sprache auf Englisch stellen
    Wenn der Treuhänder in den Einstellungen die Sprache "English" wählt und speichert
    Dann ist die Sprache der Seite "en"
    Und fragt die Startseite "What would you like to know?"

  Szenario: Abbrechen verwirft die Änderungen
    Wenn der Treuhänder in den Einstellungen die Sprache "English" wählt und abbricht
    Dann ist die Sprache der Seite "de"

  Szenario: Esc schliesst die Einstellungen
    Wenn der Treuhänder die Einstellungen öffnet
    Und der Treuhänder Esc drückt
    Dann sind die Einstellungen zu

  Szenario: Eine andere Online-KI wählen
    Wenn der Treuhänder in den Einstellungen die Online-KI "Codex" wählt und speichert
    Und der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann lautet die Antwort "Antwort der Online-KI auf: Wie hoch ist die Mehrwertsteuer?"
    Und hat Veilo die Frage an "codex" gestellt
    Und zeigt die Seitenleiste "Codex (OpenAI)"

  Szenario: Ein bestimmtes Modell der Online-KI wählen
    Wenn der Treuhänder in den Einstellungen die Online-KI "OpenCode" mit dem Modell "e2e/deep-model" wählt und speichert
    Und der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann hat Veilo bei der Online-KI das Modell "e2e/deep-model" verlangt

  Szenario: Eine Online-KI, die auf dem Mac fehlt, lässt sich nicht wählen
    Angenommen "codex" ist auf diesem Mac nicht installiert
    Wenn der Treuhänder in den Einstellungen die Online-KI "Codex" wählt und speichert
    Dann melden die Einstellungen "codex ist auf diesem Mac nicht installiert"

  Szenario: Die Verbindung zum lokalen Modell testen
    Wenn der Treuhänder in den Einstellungen die Verbindung zum lokalen Modell testet
    Dann meldet der Verbindungstest "Verbunden. 2 Modelle verfügbar."

  Szenario: Unter einer falschen Adresse läuft kein lokales Modell
    Wenn der Treuhänder in den Einstellungen die Server-Adresse "http://127.0.0.1:9/v1" einträgt
    Und der Treuhänder in den Einstellungen die Verbindung zum lokalen Modell testet
    Dann meldet der Verbindungstest "Unter dieser Adresse läuft kein Server. Ist LM Studio bzw. Ollama gestartet?"

  Szenario: Ein lokales Modell auf einem anderen Gerät braucht eine ausdrückliche Bestätigung
    Wenn der Treuhänder in den Einstellungen die Server-Adresse "https://gpu.kanzlei.invalid/v1" einträgt und speichert
    Dann melden die Einstellungen "Das Modell läuft dann auf einem anderen Gerät (gpu.kanzlei.invalid) und liest Ihre Dateien ungeschwärzt. Nur speichern, wenn Sie diesem Gerät vertrauen."
    Wenn der Treuhänder bestätigt, dass er dem Gerät vertraut, und speichert
    Dann sind die Einstellungen zu
    Und zeigt die Seitenleiste "Lokales Modell offline – «gpu»"

  Szenario: Unverschlüsseltes HTTP zu einem anderen Gerät wird abgelehnt
    Wenn der Treuhänder in den Einstellungen die Server-Adresse "http://192.168.1.20:1234/v1" einträgt und speichert
    Und der Treuhänder bestätigt, dass er dem Gerät vertraut, und speichert
    Dann melden die Einstellungen "Diese Adresse ist unverschlüsseltes HTTP im Netzwerk: Ihre Dateien gingen ungeschützt dorthin. Nutzen Sie https, eine Tailscale-Adresse oder localhost."

  Szenario: Der API-Key wird gespeichert, aber nie wieder angezeigt
    Wenn der Treuhänder in den Einstellungen den API-Key "sk-geheim-4711" einträgt und speichert
    Und der Treuhänder die Einstellungen öffnet
    Dann ist das Feld API-Key leer und sagt "gespeichert – leer lassen, um ihn zu behalten"
    Und kommt "sk-geheim-4711" nirgends auf der Seite vor

  Szenario: Einen privaten Begriff hinzufügen, den Veilo immer ersetzt
    Wenn der Treuhänder in den Einstellungen den privaten Begriff "Projekt Falke" hinzufügt
    Dann listen die Einstellungen den privaten Begriff "Projekt Falke"
    Wenn der Treuhänder die Einstellungen schliesst
    Und der Treuhänder fragt "Wie steht es um Projekt Falke?"
    Dann hat die Online-KI nirgends "Projekt Falke" erhalten

  Szenario: Ein zu kurzer privater Begriff wird abgelehnt
    Wenn der Treuhänder in den Einstellungen den privaten Begriff "Abc" hinzufügt
    Dann meldet die Liste der privaten Begriffe "Zu kurz, mindestens 4 Buchstaben oder Ziffern: Abc"

  Szenario: Einen privaten Begriff wieder entfernen
    Angenommen "Projekt Falke" ist ein privater Begriff
    Wenn der Treuhänder in den Einstellungen den privaten Begriff "Projekt Falke" entfernt
    Dann listen die Einstellungen keine privaten Begriffe

  Szenario: Eine Freigabe für einen öffentlichen Namen zurücknehmen
    Angenommen der Name "Roger Federer" ist für die Websuche freigegeben
    Wenn der Treuhänder in den Einstellungen die Freigabe für "Roger Federer" zurücknimmt
    Dann listen die Einstellungen keine freigegebenen Namen

  Szenario: Den strikten Modus einschalten
    Wenn der Treuhänder in den Einstellungen den strikten Modus einschaltet und speichert
    Dann zeigt die Seitenleiste "Strikter Modus: keine Websuche nach Dateizugriff"

  Szenario: Den Verlauf einschalten
    Wenn der Treuhänder in den Einstellungen den Verlauf einschaltet und speichert
    Und der Treuhänder fragt "Wie hoch ist die Mehrwertsteuer?"
    Dann enthält der Verlauf das Gespräch "Wie hoch ist die Mehrwertsteuer?"

  Szenario: Während einer Antwort lassen sich die Einstellungen nicht öffnen
    Angenommen die Online-KI braucht für "Jahresabschluss" sehr lange
    Wenn der Treuhänder fragt "Erstelle den Jahresabschluss"
    Dann lassen sich die Einstellungen nicht öffnen

  Szenario: Einen MCP-Server hinzufügen und testen
    Wenn der Treuhänder unter «Erweitert» den Testserver als MCP-Server "kanzlei" hinzufügt
    Und der Treuhänder den MCP-Server "kanzlei" testet
    Dann meldet der MCP-Server "kanzlei" "Verbunden"
    Und meldet der MCP-Server "kanzlei" "echo"

  Szenario: Ein ungültiger MCP-Server wird abgelehnt
    Wenn der Treuhänder unter «Erweitert» den MCP-Server "kaputt" mit "{\"programm\": \"x\"}" hinzufügt
    Dann meldet der Editor "Unbekannte Felder: programm"

  Szenario: Einen MCP-Server löschen, nachdem Veilo nachgefragt hat
    Angenommen der Testserver ist als MCP-Server "kanzlei" eingerichtet
    Wenn der Treuhänder den MCP-Server "kanzlei" löscht und die Rückfrage bestätigt
    Dann listen die Einstellungen keinen MCP-Server "kanzlei"

  Szenario: Einen Skill hinzufügen und wieder löschen
    Wenn der Treuhänder unter «Erweitert» den Skill "mwst-pruefung" mit der Beschreibung "Prüft MWST-Abrechnungen." hinzufügt
    Dann listen die Einstellungen den Skill "mwst-pruefung" mit "Prüft MWST-Abrechnungen."
    Wenn der Treuhänder den Skill "mwst-pruefung" löscht und die Rückfrage bestätigt
    Dann listen die Einstellungen keinen Skill "mwst-pruefung"
