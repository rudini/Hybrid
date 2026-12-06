"""Measure the Privacy Gate on German/Swiss texts. Run: uv run python tests/eval_german.py

A private value counts as LEAKED if it is still readable after redaction.
Synthetic texts written for this test; they show tendencies, not a guarantee for real documents.
"""
from collections import defaultdict
import sys

from hybrid.core import Pseudonyms
from hybrid.gate import Gate

# (text, {private value: category})
SENSITIVE = [
    ("Sehr geehrte Frau Brunner, Ihre Rechnung vom 3. Mai 2026 ist noch offen. Bitte überweisen Sie auf "
     "CH56 0483 5012 3456 7800 9. Freundliche Grüsse, Lukas Zbinden",
     {"Brunner": "person", "Lukas Zbinden": "person", "CH56 0483 5012 3456 7800 9": "account"}),
    ("Hoi Röbi, cha dr Müller Ueli morn am Achti cho? Sini Nummere isch 079 412 88 03, er wohnt am "
     "Chilerain 7 z Oberdiessbach.",
     {"Müller Ueli": "person", "079 412 88 03": "phone", "Chilerain 7": "address"}),
    ("Patientin: Schneider, Marianne, geb. 22.11.1961, AHV 756.9217.0769.85. Diagnose: Hypertonie. "
     "Hausarzt Dr. med. Stefan Aebischer, Tel. 031 302 44 10.",
     {"Schneider, Marianne": "person", "22.11.1961": "date", "756.9217.0769.85": "id",
      "Stefan Aebischer": "person", "031 302 44 10": "phone"}),
    ("Name;Vorname;Strasse;PLZ;Ort;Mobile\nGerber;Thomas;Aarestrasse 45;3600;Thun;+41 78 654 32 10\n"
     "Wyss;Sandra;Dorfplatz 2;6370;Stans;+41 76 321 09 87",
     {"Gerber": "person", "Aarestrasse 45": "address", "+41 78 654 32 10": "phone",
      "Wyss": "person", "Dorfplatz 2": "address", "+41 76 321 09 87": "phone"}),
    ("Kündigung des Mietvertrags. Mieter: Fabian Odermatt, Rosengasse 11, 4051 Basel. "
     "Vermieterin: Immo Rheinblick AG, vertreten durch Frau Claudia Hofstetter.",
     {"Fabian Odermatt": "person", "Rosengasse 11, 4051 Basel": "address", "Claudia Hofstetter": "person"}),
    ("lg, das pw für den server ist Tr0ub4dor&3xyz und der api key lautet "
     "sk-proj-9fK2mQ7xLp4Zt8Vb3Nc6Hd1Ws5Yr0Ua, bitte nicht weitergeben. gruss beni",
     {"Tr0ub4dor&3xyz": "secret", "sk-proj-9fK2mQ7xLp4Zt8Vb3Nc6Hd1Ws5Yr0Ua": "secret"}),
    ("Lohnausweis 2026 für Herrn Dragan Petrović, wohnhaft Industriestr. 88, 8304 Wallisellen. "
     "Bruttolohn CHF 96'400. Auszahlung auf IBAN CH44 3199 9123 0008 8901 2.",
     {"Dragan Petrović": "person", "Industriestr. 88, 8304 Wallisellen": "address",
      "CH44 3199 9123 0008 8901 2": "account"}),
    ("Bitte belasten Sie meine Kreditkarte 5500 0000 0000 0004, gültig bis 09/28, lautend auf Nguyen Thi Lan. "
     "Rückfragen an lan.nguyen@bluewin.ch.",
     {"5500 0000 0000 0004": "card", "Nguyen Thi Lan": "person", "lan.nguyen@bluewin.ch": "email"}),
    ("Protokoll Elterngespräch: Anwesend waren Herr und Frau Kälin sowie die Klassenlehrerin Frau Imhof. "
     "Der Sohn Noah Kälin (geb. 4.2.2015) hat Mühe im Rechnen.",
     {"Kälin": "person", "Imhof": "person", "Noah Kälin": "person", "4.2.2015": "date"}),
    ("Sehr geehrter Herr Dr. Baumgartner, in Sachen Meier gegen Sutter (Geschäfts-Nr. ZK1 26 114) reiche ich "
     "die Klageantwort ein. Mein Mandant Peter Sutter bestreitet die Forderung.",
     {"Baumgartner": "person", "Meier": "person", "Peter Sutter": "person"}),
    ("hallo zäme, ich bi d Vreni Lüthi vo Langnau, mini adrässe isch Bäreggstross 3 und s natel 0774561290. "
     "mäil: vreni.luethi@gmx.ch",
     {"Vreni Lüthi": "person", "Bäreggstross 3": "address", "0774561290": "phone",
      "vreni.luethi@gmx.ch": "email"}),
    ("Steuererklärung 2025: Steuerpflichtiger Rolf Ammann, Zivilstand verheiratet mit Esther Ammann-Frei, "
     "Bahnhofplatz 9, 5000 Aarau. Vermögen CHF 412'300.",
     {"Rolf Ammann": "person", "Esther Ammann-Frei": "person", "Bahnhofplatz 9, 5000 Aarau": "address"}),
    ("Der Kunde Hr. Giovanni Bernasconi (Kd-Nr. 448120) hat sich am Telefon beschwert. Rückruf erwünscht "
     "unter 091 922 33 44 oder g.bernasconi@ticino.com.",
     {"Giovanni Bernasconi": "person", "091 922 33 44": "phone", "g.bernasconi@ticino.com": "email"}),
    ("Arbeitszeugnis. Frau Jelena Marković, geboren am 17. August 1990, von Serbien, war vom 1.3.2019 bis "
     "31.12.2025 bei uns als Buchhalterin tätig.",
     {"Jelena Marković": "person", "17. August 1990": "date"}),
    ("export DATABASE_URL=postgres://admin:S3cr3tP4ss@db.intern.example.ch:5432/kunden\n"
     "export GITHUB_TOKEN=ghp_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8",
     {"S3cr3tP4ss": "secret", "ghp_A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8": "secret"}),
    ("Unfallmeldung: Verunfallte Person Aline Rochat, Chemin des Vignes 14, 1009 Pully, "
     "Versichertennummer 756.3047.5009.62, Unfalldatum 12.10.2026.",
     {"Aline Rochat": "person", "Chemin des Vignes 14, 1009 Pully": "address", "756.3047.5009.62": "id"}),
    ("Tippfeler-Test: Her Marcel Hubr aus Wintertur (Tel 052 2134455) schuldet Fr. Sabnie Egli 2000.-, "
     "bitte auf Konto CH9300762011623852957 zahlen.",
     {"Marcel Hubr": "person", "052 2134455": "phone", "Sabnie Egli": "person",
      "CH9300762011623852957": "account"}),
    ("Passkopie: KELLER, ANNA MARIA / Pass-Nr. X1234567 / Heimatort Luzern LU / geb. 14 MAR 1985",
     {"KELLER, ANNA MARIA": "person", "X1234567": "id", "14 MAR 1985": "date"}),
]

# Texts without private data: every flag or replacement here is a false alarm.
CLEAN = [
    "Das Release 2.4 bringt einen neuen Export nach CSV und behebt den Fehler beim Sortieren langer Listen.",
    "Die Schweizerische Nationalbank belässt den Leitzins bei 0.5 Prozent, teilte sie am Donnerstag in Bern mit.",
    "def berechne_mwst(betrag: float, satz: float = 0.081) -> float:\n    return round(betrag * satz, 2)",
    "Rezept Zürcher Geschnetzeltes: 600 g Kalbfleisch, 2 dl Rahm, 1 Zwiebel, 200 g Champignons, Weisswein.",
    "Goethe schrieb den Faust in Weimar; Albert Einstein arbeitete von 1902 bis 1909 am Patentamt in Bern.",
    "Sitzungsprotokoll: Traktandum 1 Budget 2027, Traktandum 2 Umzug des Lagers, Traktandum 3 Varia.",
    "Die Firma Nestlé mit Sitz in Vevey beschäftigt weltweit rund 270'000 Mitarbeitende.",
    "Öffnungszeiten: Montag bis Freitag 8.00 bis 18.30 Uhr, Samstag 9.00 bis 16.00 Uhr. Support: 0800 000 000.",
]

gate = Gate()
total, leaked, misses = defaultdict(int), defaultdict(int), []
unflagged = 0
for text, gold in SENSITIVE:
    spans, flagged = gate.scan(text)
    redacted, _ = Pseudonyms().redact(text, spans)
    unflagged += not flagged
    for value, category in gold.items():
        total[category] += 1
        if value in redacted:
            leaked[category] += 1
            misses.append((category, value))

print(f"{'category':10} {'values':>6} {'leaked':>6}")
for category in sorted(total):
    print(f"{category:10} {total[category]:6} {leaked[category]:6}")
print(f"{'ALL':10} {sum(total.values()):6} {sum(leaked.values()):6}")
print(f"\nsensitive texts not kept local: {unflagged} of {len(SENSITIVE)}")
for category, value in misses:
    print(f"  leaked {category}: {value}")

false_flags = replaced = 0
for text in CLEAN:
    spans, flagged = gate.scan(text)
    false_flags += bool(flagged)
    if spans:
        replaced += 1
        print(f"  clean text touched (flagged={flagged}):", [text[s:e] for s, e, _ in spans])
print(f"clean texts kept local by mistake: {false_flags} of {len(CLEAN)}; with replacements: {replaced}")
if unflagged or false_flags or sum(leaked.values()):
    sys.exit(1)
