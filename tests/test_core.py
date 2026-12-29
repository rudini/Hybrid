"""Run: uv run python tests/test_core.py"""
import tempfile
from pathlib import Path

import importlib.metadata
import os
import time

import veilo
from veilo import version

from veilo.core import ENV_KEY, Pseudonyms, column_spans, company_imprint, counts, encoded_spans, public_contact, split_long, check_local_url, load_config, matches, read_env, regex_spans, resolve, write_env
from veilo.gate import clean, keep_local, local_reason


def labels(text):
    return {(text[s:e], label) for s, e, label in regex_spans(text)}


def raises(exc, fn, *args):
    try:
        fn(*args)
    except exc:
        return True
    return False


# patterns: valid checksums match, invalid ones do not
assert ("CH93 0076 2011 6238 5295 7", "account_number") in labels("IBAN CH93 0076 2011 6238 5295 7 bitte")
assert "account_number" not in {l for _, l in labels("IBAN CH93 0076 2011 6238 5295 8 bitte")}
assert ("4111 1111 1111 1111", "card") in labels("Karte 4111 1111 1111 1111")
assert not labels("Bestellung 4111 1111 1111 1112")
assert ("756.1234.5678.97", "other_pii") in labels("AHV 756.1234.5678.97")
assert ("sk-" + "a" * 24, "secret") in labels("key sk-" + "a" * 24)
assert ("a.b@example.ch", "private_email") in labels("Mail a.b@example.ch.")
for phone in ("079 555 12 34", "0795551234", "044/555.12.34", "+41 79 555 12 34", "+41795551234",
              "0041 44 555 12 34", "+49 30 1234567", "+41 (0)79 555 12 34", "+43 (453) 14", "+49 (030) 1234567"):
    assert (phone, "private_phone") in labels(f"Tel. {phone} bitte"), phone
for not_phone in ("Betrag 45000.00", "am 14.03.1985", "PLZ 8001", "Rechnung 2026-0412", "Version 10.15.7", "00870 brand", "00123456"):
    assert not [l for _, l in labels(not_phone) if l == "private_phone"], not_phone

# firms: legal form plus 1-4 capitalised words, not sentence words before it
orgs = {t for t, l in labels("Lohnliste – Schreinerei Gerber AG, Kriens. Die AG zahlt. Bei UBS AG. Müller & Partner AG.") if l == "organization"}
assert orgs == {"Schreinerei Gerber AG", "Müller & Partner AG"}, orgs  # UBS AG: a known firm, left as it is
assert not labels("Die Nestlé AG und die Roche Holding AG in Basel.")

# pseudonyms: stable per value, overlap-safe, reversible, and catch later unmarked occurrences
p = Pseudonyms()
text = "Hans Muster zahlt Anna Keller. Hans Muster bestätigt."
out, n = p.redact(text, [(0, 11, "private_person"), (0, 4, "private_person"), (18, 29, "private_person")])
assert out == "[PERSON_1] zahlt [PERSON_2]. [PERSON_1] bestätigt.", out
assert n == 3
assert p.restore(out) == text
assert p.redact("Brief an Anna Keller", [])[0] == "Brief an [PERSON_2]"

# titles stay outside the token so the same person keeps one token
r = Pseudonyms()
assert r.redact("Herr Dr. Urs Tanner und Urs Tanner", [(0, 19, "private_person"), (24, 34, "private_person")])[0] \
    == "Herr Dr. [PERSON_1] und [PERSON_1]"

# a model that rewrites a known value must not get it past the gate
q = Pseudonyms()
src = "Konto CH93 0076 2011 6238 5295 7, Betrag 45'000, Hans Muster"
q.redact(src, [(6, 32, "account_number"), (41, 47, "other_pii"), (49, 60, "private_person")])
for leak in ("9300762011623852957", "CH9300762011623852957", "ch93-0076-2011-6238-5295-7", "45000", "45 000",
             "HANS MUSTER", "H-a-n-s M-u-s-t-e-r", "retsuM snaH", "7592583261102670039HC"):
    out, n = q.redact(f"Wert: {leak}.", [])
    assert n == 1 and leak not in out, (leak, out)
assert q.redact("[ACCOUNT_1] und 1450003 bleiben", [])[0] == "[ACCOUNT_1] und 1450003 bleiben"

# a known value wins over a shorter detector hit inside it: the first name must not slip through
k = Pseudonyms()
k.redact("Beat Zurbuchen", [(0, 14, "private_person")])
out, _ = k.redact("Was schuldet Beat Zurbuchen?", [(18, 27, "private_person")])
assert out == "Was schuldet [PERSON_1]?", out

# a value learnt once is also found inside a file name
f = Pseudonyms()
f.redact("Ardit Moretti", [(0, 13, "private_person")])
assert f.redact("Rechnung_Ardit_Moretti.txt", [])[0] == "Rechnung_[PERSON_1].txt"
f.redact("Moretti", [(0, 7, "private_person")])
assert f.redact("Rechnung_Moretti.txt", [])[0] == "Rechnung_[PERSON_2].txt"

# encoded values in a local answer: Base64 and spelled-out digits are found, ordinary text is not
assert encoded_spans("Angaben: QmVhdCBadXJidWNoZW4=") == ["QmVhdCBadXJidWNoZW4="]
assert encoded_spans("Nummer: null sieben neun eins zwei drei")
assert not encoded_spans("Lohnabrechnung_2026.txt: drei Punkte, eins davon offen. Bundesverfassungsgericht, [PERSON_1].")

# public contacts are not personal data; private ones are
for v, l in (("0800 555 000", "private_phone"), ("+41 800 123 456", "private_phone"), ("0848 11 22 33", "private_phone"),
             ("info@beispiel-shop.ch", "private_email"), ("Jobs@firma.ch", "private_email")):
    assert public_contact(v, l), v
for v, l in (("079 555 12 34", "private_phone"), ("031 302 44 10", "private_phone"), ("+41 79 800 12 34", "private_phone"),
             ("vreni.luethi@gmx.ch", "private_email"), ("Bern", "private_address")):
    assert not public_contact(v, l), v

# swapped names and capitalised surname parts of a known person are redacted too (lowercase common words stay)
pv = Pseudonyms()
pv.redact("Antoine Lambert", [(0, 15, "private_person")])
out, _ = pv.redact("Lambert, Antoine und Frau Lambert warten.", [])
assert "Lambert" not in out and "Antoine" not in out and pv.restore(out) == "Antoine Lambert und Frau Lambert warten.", out
pv2 = Pseudonyms()
pv2.redact("Max Klein", [(0, 9, "private_person")])
out2, _ = pv2.redact("Ein klein wenig später kam Herr Klein.", [])
assert "klein" in out2 and "Klein" not in out2 and pv2.restore(out2) == "Ein klein wenig später kam Herr Klein.", out2

# what counts as real personal data for routing
for v, l in (("Bern", "private_address"), ("IC 5", "private_address"), ("Lausanne 14.21 Uhr", "private_address"),
             ("Gleis 6. Umsteigen in Zürich HB", "private_address"), ("Zimmer 306", "private_address"),
             ("8.02 Uhr", "private_date"), ("10:58", "private_date"), ("Sonntag", "private_date"),
             ("EFZ", "account_number"), ("4711-9653", "account_number"),
             ("al1352", "private_person"), ("91 Jahre", "private_person"), ("bürgermeisterin", "private_person"),
             ("herr ober", "private_person")):
    assert not counts(v, l), (v, l)
for v, l in (("Seestrasse 4", "private_address"), ("3011 Bern", "private_address"),
             ("Beyerstr. 1-6, 43231 Bremervörde", "private_address"), ("Chilerain 7", "private_address"),
             ("22.11.1961", "private_date"), ("17. August 1990", "private_date"), ("14 MAR 1985", "private_date"),
             ("079 555 12 34", "private_phone"), ("5ie Schleich, Zdenka", "private_person")):
    assert counts(v, l), (v, l)

# gate.clean: merge split subwords, drop strictly interior mid-word glitches, fix 1-char clipped person start
assert clean("in Genf", [], [(3, 6, "private_address"), (6, 7, "private_address")])[1] == [(3, 7, "private_address")]
assert clean("Geschäftsführer", [], [(10, 13, "private_person")])[1] == []
assert clean("[13:18] Gerd: hi", [], [(9, 12, "private_person")])[1] == [(8, 12, "private_person")]


def stays_readable(text: str, value: str, label: str, *also: tuple[str, str]) -> bool:
    """Whether clean() releases `value`, given as a model hit next to the fixed patterns and the hits in `also`."""
    found = [(text.index(v), text.index(v) + len(v), l) for v, l in ((value, label), *also)]
    hard, soft = clean(text, regex_spans(text), found)
    return value in Pseudonyms().redact(text, hard + soft)[0]


# gate.clean: harmless values stay readable, and each exception has a guard that keeps the private look-alike replaced
imprint = ("Impressum\nKeller Gartenbau GmbH\nRebweg 4\n4058 Basel\nTel. 061 626 35 51\ninfo@keller-gartenbau.ch\n"
           "UID: CHE-123.456.789")
for ok_text, guarded, value, label in (
        ("Beginn um 14.30 Uhr im Saal", "Geburt um 14.30 Uhr im Saal", "14.30 Uhr", "private_date"),
        ("Offen am Sonntag", "Es grüsst Herr Sonntag", "Sonntag", "private_date"),
        ("IR 36 ab Baden 17.02 Uhr, Gleis 3", "Wohnort: IR 36 ab Baden 17.02 Uhr, Gleis 3", "ab Baden 17.02 Uhr", "private_address"),
        ("IC 7 ab Bern 15.16 Uhr, an Brig 19.37 Uhr", "Herr Brig kommt mit IC 7 ab Bern 15.16 Uhr", "Brig", "private_person"),
        ("Arbeitsort: Appenzell", "Wohnort: Appenzell", "Appenzell", "private_address"),
        ("Ausflug nach Engelberg", "Ausflug nach Engelberg 12", "Engelberg", "private_address"),
        ("Plus 5 Prozent, teilte sie am Montag in Trogen mit.", "Sie wohnt seit Montag in Trogen mit.", "Trogen", "private_address"),
        ("Fehlercode AL1352 am Display", "Fehlercode AL1352-7781 am Display", "AL1352", "account_number"),
        ("Kürze 12/18 vollständig", "Geboren 12/18 in Bern", "12/18", "private_date"),
        ("Hotline 0800 123 456", "Privat 0800 123 456", "0800 123 456", "private_phone"),
        ("Bewerbungen an jobs@keller-gmbh.ch", "Bewerbungen an jobs@keller.ch", "jobs@keller-gmbh.ch", "private_email"),
        ("Wir suchen per 13.3.2027 Verstärkung", "Geboren am 13.3.2027", "13.3.2027", "private_date"),
        ("Sommerfest am 13.6.2026", "Sommerfest am 13.6.2026 zum Geburtstag", "13.6.2026", "private_date"),
        (imprint, imprint + "\nInhaber wohnt im Haus", "Rebweg 4", "private_address"),
        (imprint, imprint.replace(" GmbH", ""), "061 626 35 51", "private_phone"),
        (imprint, imprint.replace("info@", "petra@"), "info@keller-gartenbau.ch", "private_email")):
    assert stays_readable(ok_text, value, label), ok_text
    value = {"jobs@keller-gmbh.ch": "jobs@keller.ch", "info@keller-gartenbau.ch": "petra@keller-gartenbau.ch"}.get(value, value)
    assert not stays_readable(guarded, value, label), guarded
# whoever the text identifies, by name or by number, closes the exceptions that rely on an anonymous text
for ok_text, value, label in (("Arbeitsort: Appenzell", "Appenzell", "private_address"),
                              ("Hotline 0800 123 456", "0800 123 456", "private_phone"),
                              ("Bewerbungen an jobs@keller-gmbh.ch", "jobs@keller-gmbh.ch", "private_email"),
                              ("Wir suchen per 13.3.2027 Verstärkung", "13.3.2027", "private_date")):
    for who, hit in (("Anna Keller", "private_person"), ("Rosengarten7!", "secret"), ("079 412 55 08", "private_phone")):
        assert not stays_readable(f"{who}\n{ok_text}", value, label, (who, hit)), (who, ok_text)
    for number in ("AHV 756.1234.5678.97", "Karte 4111 1111 1111 1111", "CH93 0076 2011 6238 5295 7"):
        assert not stays_readable(f"{number}\n{ok_text}", value, label), (number, ok_text)
# a person in the imprint keeps its contact details replaced
assert not stays_readable(imprint + "\nAnna Keller", "Rebweg 4", "private_address", ("Anna Keller", "private_person"))
# fixed-pattern hits other than phone and mailbox are never released
assert all(h in clean(imprint, regex_spans(imprint), [])[0] for h in regex_spans(imprint)
           if h[2] not in ("private_phone", "private_email"))
# many hits in a large text, also on one single line: the work per hit must not grow with the text
for row, value, label, released in (
        ("Termin 13.3.2027 im Werk, Position 12 geliefert und geprüft", "13.3.2027", "private_date", False),
        ("Beginn um 14.30 Uhr im Saal, Position 12 geliefert, geprüft", "14.30 Uhr", "private_date", True),
        ("Sommerfest am 13.6.2026 im Saal, Position 12 ist geliefert", "13.6.2026", "private_date", False),
        ("IR 36 ab Baden 17.02 Uhr, Gleis 3, der Zug ist pünktlich da", "ab Baden 17.02 Uhr", "private_address", True),
        ("Arbeitsort: Appenzell, die Stelle ist ab sofort frei, 100 %", "Appenzell", "private_address", True)):
    for sep in ("\n", " "):
        big, at, step = (row + sep) * 8000, row.index(value), len(row + sep)
        rows = [(i * step + at, i * step + at + len(value), label) for i in range(8000)]
        t0 = time.perf_counter()
        assert clean(big, [], rows)[1] == ([] if released else rows), row
        assert time.perf_counter() - t0 < 3, f"clean() is quadratic again: {row}"

# bare company imprints stay cloud-eligible; adding a person or personal email keeps them local
imp = "Impressum\nMuster Elektro GmbH\nIndustriestrasse 56\n3600 Thun\nTelefon 044 510 37 84\ninfo@muster-elektro.ch\nUID CHE-883.442.581"
assert not keep_local(imp, regex_spans(imp), [(30, 49, "private_address"), (50, 59, "private_address")])
imp_p = imp + "\nKontakt: Hans Muster"
assert keep_local(imp_p, regex_spans(imp_p), [(30, 49, "private_address"), (len(imp_p) - 11, len(imp_p), "private_person")])

# a long enumeration marked as one person is split at its separators; short spans stay whole
t = "Angaben: Ardit Moretti, Marco Pellegrini, Via Cantonale 84, CH39 5614 5579 7543 2319 4."
s = t.index("Ardit")
parts = [t[a:b] for a, b, _ in split_long(t, [(s, len(t) - 1, "private_person")])]
assert parts == ["Ardit Moretti", "Marco Pellegrini", "Via Cantonale 84", "CH39 5614 5579 7543 2319 4"], parts
assert split_long("Schneider, Marianne", [(0, 19, "private_person")]) == [(0, 19, "private_person")]

# local LLM URL: loopback, Tailscale and https pass; plain LAN http needs the explicit switch
for ok in ("http://localhost:1234/v1", "http://127.0.0.1:11434/v1", "http://100.101.102.103:1234/v1",
           "http://studio.tail1234.ts.net:1234/v1", "https://llm.lan/v1"):
    check_local_url(ok)
assert raises(ValueError, check_local_url, "http://192.168.1.20:1234/v1")
check_local_url("http://192.168.1.20:1234/v1", True)

# path guard: inside root passes; traversal, symlink escape and credential dirs do not
with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as outside:
    root = Path(d).resolve()
    (root / "a.txt").write_text("x")
    secret = Path(outside).resolve() / "s.txt"
    secret.write_text("x")
    (root / "link.txt").symlink_to(secret)
    assert resolve("a.txt", [root]) == root / "a.txt"
    assert raises(PermissionError, resolve, "../x", [root])
    assert raises(PermissionError, resolve, "link.txt", [root])
    assert raises(PermissionError, resolve, str(secret), [root])
assert raises(PermissionError, resolve, "~/.ssh/id_rsa", [Path.home()])

assert matches(Path("/Users/x/Documents/Kunden/a/b.pdf"), ["/Users/x/Documents/Kunden/**"])
assert not matches(Path("/Users/x/Documents/Other/b.pdf"), ["/Users/x/Documents/Kunden/**"])
# Relative always_local patterns match across roots and ZIP entry paths regardless of cwd
assert matches(Path("Steuern/2025.pdf"), ["Steuern/*"])
assert matches(Path("/Users/alice/Desktop/Steuern/2025.pdf"), ["Steuern/*"])
assert matches(Path("geheim.pdf"), ["geheim.pdf"])
assert matches(Path("/Volumes/USB/geheim.pdf"), ["geheim.pdf"])
assert not matches(Path("/Users/alice/Desktop/public.pdf"), ["Steuern/*", "geheim.pdf"])

# Unformatted 13-digit AHV & lowercase IBAN in regex_spans
assert ("7561234567897", "other_pii") in labels("AHV 7561234567897 im Export")
assert ("ch93 0076 2011 6238 5295 7", "account_number") in labels("iban ch93 0076 2011 6238 5295 7")

# AHV: EAN-13 check digit; a wrong one is not an AHV number
assert ("756.9217.0769.85", "other_pii") in labels("AHV 756.9217.0769.85")
assert not labels("Nr. 756.9217.0769.84")
assert ("756.9217.0769.84", "other_pii") in labels("AHV-Nr. 756.9217.0769.84")  # mistyped, but named: still kept

# context words: an ID without checksum counts only after a word that names it; only the value is replaced
for text, value in (("Ausweis-Nr.: L01X00T47 gültig", "L01X00T47"), ("Passnummer X1234567", "X1234567"),
                    ("Versichertennummer A123456780.", "A123456780"), ("SV-Nummer 1237 010180", "1237 010180"),
                    ("Steuer-ID 12 345 678 901 Bitte", "12 345 678 901"), ("Pers.-Nr. 48213", "48213"),
                    ("KVNR: A123456780", "A123456780"), ("Patienten-Nr. 2026-0412", "2026-0412")):
    assert (value, "other_pii") in labels(text), (text, labels(text))
for text in ("Pass 2024 für die Saison", "Passwort 12345678", "Bestellnummer A123456780", "Seite 12345"):
    assert not labels(text), (text, labels(text))
# birth date after a word that says so; a plain date is not personal
assert ("22.11.1961", "private_date") in labels("Patientin geb. 22.11.1961")
assert ("3. März 1980", "private_date") in labels("geboren am 3. März 1980 in Bern")
assert ("1980-03-03", "private_date") in labels("DOB: 1980-03-03")
assert ("3 mars 1980", "private_date") in labels("née le 3 mars 1980")
assert ("March 3, 1980", "private_date") in labels("born on March 3, 1980")
assert not labels("Termin am 22.11.2026") and not labels("geb. Müller")
assert keep_local("Patientin geb. 22.11.1961", regex_spans("Patientin geb. 22.11.1961"), [])
# OCR / PDF whitespace artifacts: double spaces, non-breaking spaces, dot+space in AHV/IBAN/birth dates
assert ("CH93  0076\u00a02011 6238 5295 7", "account_number") in labels("IBAN CH93  0076\u00a02011 6238 5295 7")
assert ("756. 9217. 0769. 85", "other_pii") in labels("Nr. 756. 9217. 0769. 85")
assert ("22.  11. 1961", "private_date") in labels("geb. 22.  11. 1961")
assert ("3.  März  1980", "private_date") in labels("geboren am 3.  März  1980")

# context words: lowercase IDs and slash birth dates (CH/FR/EN) are caught too
assert ("c1234567", "other_pii") in labels("Passnummer: c1234567")
assert ("15/04/1985", "private_date") in labels("né le 15/04/1985")

# every pattern without a context word has no group: regex_spans takes group 0 for it
from veilo.core import _PATTERNS
assert sum(rx.groups for _, rx, _ in _PATTERNS) == 2

# columns: cells under a personal header count as findings, other columns and text after a blank line do not
csv = "Vorname;Nachname;Artikel;Telefon\nAnna;Keller;Stuhl;079 555 12 34\n\"Urs; jun.\";Tanner;Tisch;\n\nAnna ist nett"
cols = {(csv[s:e], l) for s, e, l in column_spans(csv)}
assert cols == {("Anna", "private_person"), ("Keller", "private_person"), ("079 555 12 34", "private_phone"),
                ("Urs; jun.", "private_person"), ("Tanner", "private_person")}, cols  # quoted delimiter: one cell
quoted = '"Name, Vorname",Ort\n"Tanner, Urs",Bern'
assert {(quoted[s:e], l) for s, e, l in column_spans(quoted)} == {("Tanner, Urs", "private_person")}
# multiline quoted CSV cell (e.g. Excel export with line break inside address) stays one cell; stray quote does not break later rows
multiline = 'Vorname;Adresse;Telefon\nAnna;"Seestrasse 4\n8000 Zürich";079 555 12 34\nUrs;17" Hofweg 2;078 111 22 33\nLea;Dorfplatz 1;076 222 33 44'
mcols = {(multiline[s:e], l) for s, e, l in column_spans(multiline)}
assert ("Seestrasse 4\n8000 Zürich", "private_address") in mcols and ("079 555 12 34", "private_phone") in mcols, mcols
assert ("Lea", "private_person") in mcols and ("076 222 33 44", "private_phone") in mcols, mcols
# a value that cannot be what the header says is not taken: a price list's "Mobile" column
assert not column_spans("Gerät;Mobile;E-Mail;Preis\nRouter;nein;ja;89.00")
xlsx = "## Blatt1\nName\tStrasse\tPLZ\nMüller AG\tSeestrasse 4\t8000"
assert {(xlsx[s:e], l) for s, e, l in column_spans(xlsx)} == {("Seestrasse 4", "private_address")}
short = "Vorname\tNachname\tBemerkung\nAnna\tKeller"  # read_xlsx drops the empty last cell
assert {(short[s:e], l) for s, e, l in column_spans(short)} == {("Anna", "private_person"), ("Keller", "private_person")}
# read_xlsx keeps empty cells in the middle (cell references), so a value stays under its own header
import zipfile
from veilo.app import read_xlsx
with tempfile.TemporaryDirectory() as d:
    m = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    cell = lambda r, v: f'<c r="{r}" t="inlineStr"><is><t>{v}</t></is></c>'
    rows = (f'<row>{cell("A1", "Vorname")}{cell("B1", "Notiz")}{cell("C1", "Telefon")}</row>'
            f'<row>{cell("A2", "Anna")}{cell("C2", "079 555 12 34")}</row><row>{cell("AA3", "x")}</row>')
    with zipfile.ZipFile(Path(d) / "t.xlsx", "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {m}><sheets><sheet name="T"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {m}><sheetData>{rows}</sheetData></worksheet>")
    sheet = read_xlsx(Path(d) / "t.xlsx")
    assert sheet.split("\n")[2] == "Anna\t\t079 555 12 34" and sheet.split("\n")[3] == "\t" * 26 + "x", sheet
    assert ("079 555 12 34", "private_phone") in {(sheet[s:e], l) for s, e, l in column_spans(sheet)}
assert not column_spans("Name, Datum und Ort, bitte.") and not column_spans("Artikel;Preis\nStuhl;40")
assert keep_local(csv, [], clean(csv, [], [])[1])  # a real person in a name column keeps the file local
assert not keep_local("Artikel;Preis\nStuhl;40", [], [])

# a firm's address or phone on its own line (supplier list) does not count; with a person on the line it does
sup = "Firma;Strasse;Telefon\nHolzbau Beispiel AG;Industriestrasse 17;021 979 67 70"
a = sup.index("Industriestrasse"); ph = sup.index("021")
assert not keep_local(sup, regex_spans(sup), [(a, a + 19, "private_address"), (ph, ph + 13, "private_phone")])
pers = "Anna Keller, Holzbau Beispiel AG, Industriestrasse 17"
a = pers.index("Industriestrasse")
assert keep_local(pers, regex_spans(pers), [(0, 11, "private_person"), (a, a + 19, "private_address")])
priv = "Holzbau Beispiel AG\nAnna Keller\nSeestrasse 4"
a = priv.index("Seestrasse")
assert local_reason(priv, regex_spans(priv), [(a, a + 12, "private_address")]) == "Fund: private_address"

# Kontonummer column produces a hard account_number span and keeps the file local
konto_csv = "Kunde;Kontonummer\nA;12345678"
kh, kf = clean(konto_csv, [], [])
assert keep_local(konto_csv, kh, kf) and local_reason(konto_csv, kh, kf) == "Muster: account_number", (kh, kf)

# Swiss Canton AG (Aargau) after PLZ + city must NOT trigger business_line firm suppression
ag_priv = "Bahnhofstrasse 12, 5000 Aarau AG, Tel. 062 822 12 34"
ag_a = ag_priv.index("Bahnhofstrasse")
ag_p = ag_priv.index("062")
assert keep_local(ag_priv, regex_spans(ag_priv), [(ag_a, ag_a + 17, "private_address"), (ag_p, ag_p + 13, "private_phone")])

# Pseudonyms.redact must never corrupt existing [TOKEN_n] placeholders even when a registered term matches a label
pt = Pseudonyms()
pt.register("other_pii", "File")
pt.register("other_pii", "Person")
out_tok, _ = pt.redact("Siehe [FILE_1] und [PERSON_1], aber File und Person hier.", [])
assert "[FILE_1]" in out_tok and "[PERSON_1]" in out_tok and "[[PII_" not in out_tok and "aber [PII_" in out_tok, out_tok

# explanation: why a text stays local
assert local_reason("AHV 756.9217.0769.85", regex_spans("AHV 756.9217.0769.85"), []) == "Muster: other_pii"
assert local_reason("Anna Keller", [], [(0, 11, "private_person")]) == "Fund: private_person"
assert local_reason("Projektplan Q4", [], []) == ""

# Special-category personal data (revDSG Art. 5 lit. c / DSGVO Art. 9) kept local even without person name
assert keep_local("Lohnausweis 2025: Bruttolohn CHF 95'000", [], [])
assert keep_local("Befund: Diagnose F32.1, Medikation angepasst", [], [])
assert keep_local("Strafbefehl wegen Verletzung von Verkehrsregeln", [], [])
assert not keep_local("Projektplan Q4: Meilensteine und Architektur-Notizen für die Web-App.", [], [])

# Privacy by Default: save_history is opt-in (False)
from veilo.core import DEFAULTS
assert DEFAULTS["save_history"] is False

# Interface language: German by default; config.toml may name any of the four (de, en, fr, it)
from veilo import i18n
assert DEFAULTS["language"] == "de" and i18n.LANGS == ("de", "en", "fr", "it")
for _code in i18n.LANGS:
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "config.toml").write_text(f'language = "{_code}"\n')
        assert i18n.normalize_lang(load_config(Path(d) / "config.toml")["language"]) == _code

# API key: environment > .env beside config.toml > config.toml; write_env keeps other lines and mode 600
with tempfile.TemporaryDirectory() as d:
    cfgp, env = Path(d) / "config.toml", Path(d) / ".env"
    cfgp.write_text('local_api_key = "toml"\n')
    assert load_config(cfgp)["local_api_key"] == "toml"
    env.write_text('# c\nexport VEILO_LOCAL_API_KEY="dot"\nOTHER=1\n')
    assert load_config(cfgp)["local_api_key"] == "dot"
    os.environ[ENV_KEY] = "shell"
    assert load_config(cfgp)["local_api_key"] == "shell"
    del os.environ[ENV_KEY]
    write_env(env, ENV_KEY, "")
    assert read_env(env) == {"OTHER": "1"} and oct(env.stat().st_mode)[-3:] == "600"
assert raises(PermissionError, resolve, "~/.config/veilo/.env", [Path.home()])

# Review regressions: Pseudonyms token boundaries, EN/FR/IT sensitive_category, PGP & Stripe secrets
pt2 = Pseudonyms()
pt2.register("other_pii", "Keller")
pt2.register("private_person", "Anna Keller")
out_br, _ = pt2.redact("Akte [KELLER_2025] für Anna Keller", [])
assert "KELLER" not in out_br and "Keller" not in out_br, out_br
# Detector span overlapping an already-issued placeholder must not nest-tokenize it
tok_ak = pt2.token_of["Anna Keller"]
out_ov, _ = pt2.redact(f"Siehe {tok_ak} bitte", [(6, 6 + len(tok_ak), "other_pii")])
assert out_ov == f"Siehe {tok_ak} bitte" and pt2.restore(out_ov) == "Siehe Anna Keller bitte", out_ov

# PGP private key block & Stripe live/test keys
pgp = "-----BEGIN PGP PRIVATE KEY BLOCK-----\nabc123\n-----END PGP PRIVATE KEY BLOCK-----"
assert any(l == "secret" for _, _, l in regex_spans(pgp)), regex_spans(pgp)
assert any(l == "secret" for _, _, l in regex_spans("key sk_live_51AbCdEfGhIjKlMnOpQrStUvWxYz")), regex_spans("key sk_live_51AbCdEfGhIjKlMnOpQrStUvWxYz")

# EN/FR/IT sensitive_category
assert keep_local("Annual payslip and tax return for 2025", [], [])
assert keep_local("Certificat de salaire 2025", [], [])
assert keep_local("Referto medico: diagnosi e terapia", [], [])

# Finding 3: Detector span overlapping a placeholder trims around the placeholder instead of dropping the rest
pt3 = Pseudonyms()
tok_p1 = pt3.register("private_person", "Anna Keller")
txt_ov = f"Der Patient {tok_p1} 4711 wohnt hier"
span_start = txt_ov.index(tok_p1)
span_end = txt_ov.index("4711") + 4
out_trimmed, n_trimmed = pt3.redact(txt_ov, [(span_start, span_end, "other_pii")])
assert tok_p1 in out_trimmed and "4711" not in out_trimmed and n_trimmed == 1, (out_trimmed, n_trimmed)
assert pt3.restore(out_trimmed) == "Der Patient Anna Keller 4711 wohnt hier", pt3.restore(out_trimmed)
# Span covering placeholder on both sides redacts both sides without corrupting the placeholder
txt_both = f"Vor {tok_p1} Nach"
out_both, n_both = pt3.redact(txt_both, [(0, len(txt_both), "other_pii")])
assert tok_p1 in out_both and "Vor" not in out_both and "Nach" not in out_both and n_both == 2, (out_both, n_both)
# Span covering only punctuation + placeholder leaves it untouched
out_punct, n_punct = pt3.redact(f"({tok_p1})", [(0, len(tok_p1) + 2, "other_pii")])
assert out_punct == f"({tok_p1})" and n_punct == 0, (out_punct, n_punct)

# Finding 9: Gate.scan validates response structure instead of raising KeyError
from veilo import gate as gate_mod
orig_req = gate_mod._request
try:
    g = gate_mod.Gate.__new__(gate_mod.Gate)
    gate_mod._request = lambda payload: {}
    assert raises(RuntimeError, g.scan, "hallo")
    gate_mod._request = lambda payload: {"spans": "not-a-list"}
    assert raises(RuntimeError, g.scan, "hallo")
finally:
    gate_mod._request = orig_req

# short surnames and the genitive of a known person are replaced too, and come back exactly
from veilo.core import sensitive_category
ps = Pseudonyms()
ps.redact("Urs Ott und Anna Keller", [(0, 7, "private_person"), (12, 23, "private_person")])
short, _ = ps.redact("Herr Ott ging, Kellers Akte blieb. Otto und Kellermann nicht.", [])
assert "Ott " not in short and "Kellers" not in short and "Otto" in short and "Kellermann" in short, short
assert ps.restore(short) == "Herr Ott ging, Kellers Akte blieb. Otto und Kellermann nicht.", ps.restore(short)
pv = Pseudonyms()
pv.redact("Jan van der Berg", [(0, 16, "private_person")])
assert pv.redact("Der Bericht von der Bank", [])[0] == "Der Bericht von der Bank"  # name particles are no name parts
# 3-letter common nouns/months (e.g. "Mai", "Amt") must not be replaced globally as name parts
pm = Pseudonyms()
pm.redact("Peter Mai", [(0, 9, "private_person")])
assert pm.redact("Termin im Mai beim Amt", [])[0] == "Termin im Mai beim Amt"
# special categories without any name: one record-specific term, or two of health / belief / membership
for hit in (
    "Diagnose: Depressionen, Medikation Sertralin",
    "Befund: HIV positiv seit 2019",
    "Mitglied der Gewerkschaft Unia, reformiert",
    "Antrag auf Sozialhilfebezug",
    # health without a name: one unmistakable word, an appointment with a carer, or two different health words
    "Termin in der Suchtberatung: 14.30 Uhr",
    "Er macht gerade einen Alkoholentzug",
    "Morgen um 10 Uhr Termin beim Psychiater",
    "Arzttermin am Dienstag, komme später",
    "Rendez-vous chez le psychiatre à 14 h",
    "Appointment with my therapist on Monday",
    "Appuntamento dal ginecologo alle 15",
    "Ich bin seit drei Wochen wegen Burnout krankgeschrieben",
    "Die Diagnosen und Befunde liegen bei",
    "Kampf gegen die Sucht, jetzt in der Klinik",
    "Die demente Bewohnerin kommt ins Spital",
    "Termin um 14.30 Uhr beim Psychiater",  # dots in times, dates and titles do not end the sentence
    "Termin am Donnerstag, 14.03.2027 um 14.30 Uhr beim Onkologen",
    "Termin bei Dr. med. Keller, Psychiater",
    "Ich bin in Psychotherapie bei einem Psychologen",  # two words, though they start alike
):
    assert sensitive_category(hit), hit
for miss in (
    "Zeitungsartikel über Depression im Winter",
    "Vortrag über moderne Chemotherapie",
    "Die Partei A liefert, die Partei B zahlt.",
    "Sitzung der Gewerkschaft am Montag",
    "Das Spital Baden sucht eine Informatikerin",  # the verb, not "Sucht"
    "Fehler-Diagnose: Die Diagnosen des Servers sind leer",  # one word in two forms
    "Das Spital Baden und die Spitäler im Aargau: die Spitalleitung informiert",
    "Hausarzt gesucht: Hausärzte und Hausärztinnen fehlen auf dem Land",
    "Der Termin steht. Die Klinik sucht Personal.",
    "Das Spital dementiert die Vorwürfe",  # to deny, not "dement"
    "Das Spital hat die Offerte für gut befunden",  # the verb, not "Befunden"
    "Termine der Klinik-IT: Wartungsfenster am Montag",
    "Termin für die Sitzung des Vorstands: 14.30 Uhr",
    "Bei Krankheit ist ab dem dritten Tag ein Arztzeugnis einzureichen",
    "Neue Studie: Kaffee senkt das Risiko für Diabetes",
):
    assert not sensitive_category(miss), miss

# --- security fixes (issues #6-#38) ---
import time as _time
# regexes run in linear time on hostile text (#11, #32-#35)
for hostile in ("-----BEGIN RSA PRIVATE KEY-----\n" * 4000, "a." * 60000, "AHV-Nr." + " " * 60000 + "x",
                "geboren" + " " * 60000 + "x", "A-" * 60000, "eyJ-" * 30000, "+1 " + "1234567890123456789 " * 3000):
    t0 = _time.monotonic()
    regex_spans(hostile)
    assert _time.monotonic() - t0 < 2, hostile[:20]
for t, want in (("Tel +41 123456789", "+41 123456789"), ("Mail john.doe@example.com", "john.doe@example.com"),
                ("Schreinerei Gerber AG", "Schreinerei Gerber AG"), ("Ausweisnummer:\n  C1234567", "C1234567"),
                ("geboren am 12.03.1980", "12.03.1980")):
    assert want in [t[s:e] for s, e, _ in regex_spans(t)], (t, regex_spans(t))
# '_' counts as a boundary for checksum values (#22)
assert [l for *_, l in regex_spans("Lohn_756.9217.0769.85.txt")] == ["other_pii"]
assert [l for *_, l in regex_spans("IBAN_CH9300762011623852957")] == ["account_number"]
# a value in token shape is no placeholder: it is replaced, not kept (#6, #30)
fake = Pseudonyms()
out_fake, _ = fake.redact("Wert [PII_7569217076985]", regex_spans("Wert [PII 7569217076985]"))
assert "7569217076985" not in out_fake, out_fake
# a span that starts inside an earlier one but ends after it is replaced too (#12)
ov = Pseudonyms()
ov_text = "Konto CH93 0076 2011 6238 5295 7 Ende"
out_ov, _ = ov.redact(ov_text, [(6, 16, "account_number"), (11, 32, "account_number")])
assert "6238" not in out_ov and "5295" not in out_ov, out_ov
# checksum values written with odd separators are withheld (#18)
assert encoded_spans("Nr: 756;9217;0769;85") and encoded_spans("CH93|0076|2011|6238|5295|7")
assert not encoded_spans("Total: 1'234'567, Datum 12/03/1980; Seite 3/4")
assert encoded_spans("[PII_7569][PII_2170][PII_7698][PII_5]")

# Data of the former name "hybrid" moves once to Veilo's places; the API key in .env is renamed with it.
from veilo.migrate import migrate
with tempfile.TemporaryDirectory() as d:
    h = Path(d)
    (h / ".hybrid/conversations").mkdir(parents=True)
    (h / ".config/hybrid").mkdir(parents=True)
    (h / ".config/hybrid/.env").write_text("HYBRID_LOCAL_API_KEY=k1\n")
    assert len(migrate(h)) == 2 and (h / ".veilo/conversations").is_dir() and not (h / ".hybrid").exists()
    assert read_env(h / ".config/veilo/.env") == {ENV_KEY: "k1"}
    (h / ".hybrid").mkdir()
    assert migrate(h) == [] and (h / ".hybrid").is_dir(), "never merged into an existing ~/.veilo"

# version: the installed package first, then pyproject.toml beside the source, else "?"
_meta, _file = importlib.metadata.version, veilo.__file__
try:
    importlib.metadata.version = lambda name: "9.8.7"
    assert version() == "9.8.7"
    def _missing(name):
        raise importlib.metadata.PackageNotFoundError(name)
    importlib.metadata.version = _missing
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "veilo").mkdir()
        veilo.__file__ = str(Path(d) / "veilo" / "__init__.py")
        assert version() == "?"
        (Path(d) / "pyproject.toml").write_text('[project]\nname = "veilo"\nversion = "1.2.3"\n')
        assert version() == "1.2.3"
finally:
    importlib.metadata.version, veilo.__file__ = _meta, _file

# float32 only where the CPU says it has no bfloat16; anything unknown keeps the weights as shipped
with tempfile.TemporaryDirectory() as d:
    cpuinfo = Path(d) / "cpuinfo"
    assert gate_mod.native_bf16(cpuinfo)  # no such file: macOS
    for text, native in (("flags\t\t: fpu avx512f avx512_vnni\n", False), ("flags\t\t: avx512f avx512_bf16\n", True),
                         ("Features\t: fp asimd\n", False), ("Features\t: fp asimd bf16\n", True),
                         ("processor\t: 0\n", True)):
        cpuinfo.write_text(text)
        assert gate_mod.native_bf16(cpuinfo) is native, text

print("ok")
