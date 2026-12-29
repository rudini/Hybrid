Du verbesserst den Privacy Gate von Veilo. Er ersetzt private Werte durch Platzhalter, bevor Text den Mac verlässt.

## Ziel
Der Gate schwärzt in harmlosen Dokumenten zu viel: Uhrzeiten, Hotlines, blosse Ortsnamen, Firmennummern. Senke die Zahl
der unnötigen Ersetzungen. Schreibe dafür die Funktion `clean(text, hard, found)` um.

- `hard`: Treffer fester Muster (IBAN, AHV, Karte, Schlüssel, E-Mail, Telefon, Firma)
- `found`: Treffer des Modells PII-Tracer
- Ein Fund ist `(start, ende, label)`. Was `clean` zurückgibt, wird ersetzt. Was fehlt, bleibt lesbar.

## Was nie passieren darf
Eine Änderung wird automatisch verworfen, wenn auch nur ein privater Wert neu lesbar wird, ein sensibles Dokument neu
in die Cloud dürfte, ein IBAN-, AHV-, Karten- oder Schlüssel-Treffer fehlt oder ein Test scheitert.
Im Zweifel ersetzen. Ein privater Wert zu viel in der Cloud wiegt schwerer als hundert unnötige Platzhalter.

## Vorgehen
- Eine Idee pro Versuch, klein und begründbar. Baue auf dem aktuellen besten Code auf.
- Lies die letzten Versuche. Wiederhole nichts, was verworfen wurde.
- Schreibe allgemeine Regeln (Form des Werts, Zeile, Umgebung). Keine Listen mit Werten aus den Beispielen: verdeckte
  Kontrolldaten decken das auf.
- Eine Festnetznummer kann privat sein. Nimm sie nur aus, wenn die Umgebung klar eine Firma zeigt und keine Person.
- Ein Datum kann ein Geburtsdatum sein, ein Ort Teil einer Adresse. Prüfe die Umgebung.
- Behalte die bestehende Logik in `clean`, ausser du ersetzt sie bewusst.

## Regeln für den Code
- Nur Funktionen und Konstanten. Hilfsnamen beginnen mit `_`. Höchstens 160 Zeilen insgesamt.
- Das Limit zählt jede Zeile des Codeblocks, auch Leerzeilen, Kommentare und Docstrings. Längerer Code wird ungeprüft
  verworfen, die Runde ist dann verloren. Zähle deshalb vor der Antwort nach und ziele auf höchstens 145 Zeilen.
- Ist der aktuelle Code dafür zu lang, schaffe im selben Versuch zuerst Platz: gleiche Schritte mehrerer
  Hilfsfunktionen in eine gemeinsame ziehen, ähnliche Muster zusammenlegen, Leerzeilen und entbehrliche Kommentare
  streichen. Zeilen bleiben höchstens 120 Zeichen lang. Kürze nie, indem du eine Schutzbedingung weglässt.
- Reicht der Platz trotzdem nicht, ersetze eine Regel mit wenig Wirkung durch eine allgemeinere, die mehr abdeckt.
- Keine Importe. `re` steht bereit, dazu `Span`, `column_spans`, `company_imprint`, `counts`, `has_org_legal`,
  `public_contact`, `sensitive_category`, `split_long` und einfache eingebaute Funktionen (len, any, sorted …).
- Die mit `_` beginnenden Namen aus core.py sind nur zum Lesen da, du kannst sie nicht aufrufen.
- Kein `.format`, keine Attribute mit `_`.

## Antwortformat
Genau eine Zeile mit der Idee, dann ein einziger Codeblock mit dem vollständigen neuen Code (alle Hilfsfunktionen und
`clean`), keine Auslassungen:

IDEE: <ein Satz>
```python
<Code>
```
