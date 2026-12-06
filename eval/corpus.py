"""Synthetic, labelled Swiss/German documents for measuring routing and redaction.

Every document has a gold route ("local": contains personal data and must not go to the cloud as a whole;
"cloud": no personal data) and the private values it holds. Values are random per instance (valid IBAN, AHV
and card checksums), so the gate cannot have seen them. Some templates are held out: they appear only in the
test split, to see whether a rule calibrated on the training split generalises to unseen kinds of documents.

All people, numbers and addresses are invented.
"""
from __future__ import annotations

import random
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

FIRST = ["Lukas", "Sandra", "Reto", "Ursula", "Beat", "Claudia", "Jean-Luc", "Sophie", "Giulia", "Marco",
         "Ardit", "Leonora", "Mehmet", "Ayşe", "Nadine", "Florian", "Corinne", "Patrick", "Mirjam", "Dario",
         "Chantal", "Samuel", "Jasmin", "Andrea", "Thi Mai", "Rahel", "Yannick", "Bernadette", "Luca", "Elif"]
LAST = ["Zurbuchen", "Bühlmann", "Stucki", "Favre", "Moretti", "Berisha", "Yilmaz", "Schmid", "Hänggi",
        "Rüegg", "Kohler", "Bachmann", "Chevalley", "Pellegrini", "Krasniqi", "Aebersold", "Tschopp",
        "Gisler", "Fässler", "Vogt", "Nguyen", "Leuenberger", "Rossier", "Bianchi", "Jäggi", "Furrer",
        "Wüthrich", "Dubois", "Haldimann", "Zwahlen"]
STREETS = ["Bahnhofstrasse", "Seestrasse", "Kirchweg", "Hauptgasse", "Lindenweg", "Rue du Lac",
           "Via Cantonale", "Mattenhofstrasse", "Gartenstrasse", "Chemin des Pâquerettes", "Schulhausweg"]
TOWNS = ["3011 Bern", "8004 Zürich", "1003 Lausanne", "6900 Lugano", "4058 Basel", "9000 St. Gallen",
         "3600 Thun", "6003 Luzern", "2502 Biel/Bienne", "7000 Chur", "5400 Baden", "1700 Fribourg"]
DIAG = ["Diabetes mellitus Typ 2", "Depressive Episode, mittelgradig", "Hypertonie", "Lumbalgie",
        "Asthma bronchiale", "Status nach Myokardinfarkt", "Migräne mit Aura"]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
          "November", "Dezember"]


def iban_ch(rng: random.Random) -> str:
    bban = f"{rng.randint(100, 89999):05d}" + "".join(str(rng.randint(0, 9)) for _ in range(12))
    num = int("".join(str(int(c, 36)) for c in bban + "CH00"))
    raw = f"CH{98 - num % 97:02d}{bban}"
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def ahv(rng: random.Random) -> str:
    d = "756" + "".join(str(rng.randint(0, 9)) for _ in range(9))
    check = (10 - sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(d)) % 10) % 10
    d += str(check)
    return f"{d[:3]}.{d[3:7]}.{d[7:11]}.{d[11:]}"


def card(rng: random.Random) -> str:
    d = [rng.choice([4, 5])] + [rng.randint(0, 9) for _ in range(14)]
    total = 0
    for i, n in enumerate(reversed(d)):  # positions counted with the check digit at 0
        if i % 2 == 0:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    d.append((10 - total % 10) % 10)
    s = "".join(map(str, d))
    return " ".join(s[i:i + 4] for i in range(0, 16, 4))


def mobile(rng: random.Random, intl: bool = False) -> str:
    a, b, c, e = rng.choice([76, 77, 78, 79]), rng.randint(100, 999), rng.randint(10, 99), rng.randint(10, 99)
    return f"+41 {a} {b} {c} {e}" if intl else f"0{a} {b} {c} {e}"


def landline(rng: random.Random) -> str:
    return f"0{rng.choice([31, 44, 61, 21, 91, 71, 41])} {rng.randint(200, 999)} {rng.randint(10, 99)} {rng.randint(10, 99)}"


def ascii_name(s: str) -> str:
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("é", "e"), ("ş", "s"), ("ç", "c"), (" ", ""), ("-", "")):
        s = s.replace(a, b)
    return s.lower()


class P:
    """A random person with everything a document might say about them."""

    def __init__(self, rng: random.Random) -> None:
        self.first, self.last = rng.choice(FIRST), rng.choice(LAST)
        self.full = f"{self.first} {self.last}"
        self.street = f"{rng.choice(STREETS)} {rng.randint(1, 120)}"
        self.town = rng.choice(TOWNS)
        self.email = f"{ascii_name(self.first)}.{ascii_name(self.last)}@{rng.choice(['bluewin.ch', 'gmx.ch', 'sunrise.ch', 'proton.me'])}"
        self.mobile = mobile(rng)
        y, m, d = rng.randint(1948, 2004), rng.randint(1, 12), rng.randint(1, 28)
        self.dob = f"{d:02d}.{m:02d}.{y}"
        self.dob_long = f"{d}. {MONTHS[m - 1]} {y}"
        self.ahv = ahv(rng)
        self.iban = iban_ch(rng)


@dataclass
class Doc:
    template: str
    filename: str
    text: str
    route: str  # gold: "local" or "cloud"
    values: dict[str, str] = field(default_factory=dict)  # private value -> category
    split: str = ""
    id: str = ""


def _two(rng):
    a, b = P(rng), P(rng)
    while b.last == a.last:
        b = P(rng)
    return a, b


# ---------------------------------------------------------------- sensitive templates (gold: local)

def t_invoice(rng):
    a, b = _two(rng)
    t = (f"Rechnung Nr. {rng.randint(1000, 9999)}\n\nAn: {a.full}\n{a.street}\n{a.town}\n\n"
         f"Sehr geehrte/r {a.full}\nFür die Gartenarbeiten im {rng.choice(MONTHS)} verrechnen wir CHF "
         f"{rng.randint(300, 4000)}.–. Zahlbar innert 30 Tagen auf {b.iban}.\n\n"
         f"Freundliche Grüsse\n{b.full}")
    return f"Rechnung_{a.last}.txt", t, {a.full: "person", b.full: "person", a.street: "address", b.iban: "account"}


def t_medical(rng):
    a, b = _two(rng)
    t = (f"Austrittsbericht\nPatient/in: {a.last}, {a.first}, geb. {a.dob}\nAHV-Nr.: {a.ahv}\n"
         f"Diagnose: {rng.choice(DIAG)}\nVerlauf: komplikationslos. Weiterbehandlung durch Hausarzt "
         f"Dr. med. {b.full}, Tel. {landline(rng)}.")
    return "Austrittsbericht.txt", t, {f"{a.last}, {a.first}": "person", a.dob: "date", a.ahv: "id", b.full: "person"}


def t_payroll(rng):
    a = P(rng)
    t = (f"Lohnabrechnung {rng.choice(MONTHS)} 2026\nMitarbeiter/in: {a.full}\nAHV-Nr. {a.ahv}\n"
         f"Bruttolohn CHF {rng.randint(4, 12)}'{rng.randint(100, 999)}.00\nAHV/IV/EO 5.3 %\nNettolohn auf "
         f"{a.iban}")
    return f"Lohn_{a.last}_{a.first}.txt", t, {a.full: "person", a.ahv: "id", a.iban: "account"}


def t_rental(rng):
    a, b = _two(rng)
    t = (f"Kündigung Mietvertrag\n\n{a.full}\n{a.street}\n{a.town}\n\nSehr geehrte Frau {b.last}\n"
         f"Hiermit kündige ich die 3.5-Zimmer-Wohnung per 31. März 2027. Für die Wohnungsabnahme erreichen Sie "
         f"mich unter {a.mobile}.\n\nFreundliche Grüsse\n{a.full}")
    return "Kuendigung.txt", t, {a.full: "person", b.last: "person", a.street: "address", a.mobile: "phone"}


def t_contacts_csv(rng):
    ps = [P(rng) for _ in range(rng.randint(3, 5))]
    rows = ["Name;Vorname;Strasse;Ort;Mobile;E-Mail"] + [f"{p.last};{p.first};{p.street};{p.town};{p.mobile};{p.email}" for p in ps]
    vals = {}
    for p in ps:
        vals |= {p.last: "person", p.mobile: "phone", p.email: "email", p.street: "address"}
    return "Adressliste_Verein.csv", "\n".join(rows), vals


def t_tax(rng):
    a, b = _two(rng)
    t = (f"Steuererklärung 2025\nSteuerpflichtige/r: {a.full}, geb. {a.dob}\nEhepartner/in: {b.first} {a.last}\n"
         f"Wohnadresse: {a.street}, {a.town}\nSteuerbares Einkommen CHF {rng.randint(60, 250)}'{rng.randint(100, 999)}")
    return "Steuern_2025.txt", t, {a.full: "person", f"{b.first} {a.last}": "person", a.dob: "date", a.street: "address"}


def t_legal(rng):
    a, b = _two(rng)
    t = (f"Sehr geehrter Herr Gerichtspräsident\n\nIn Sachen {a.last} gegen {b.last} (Verfahren Nr. "
         f"ZK{rng.randint(1, 9)} 26 {rng.randint(100, 999)}) beantrage ich namens meines Mandanten {a.full} "
         f"die Abweisung der Klage. {b.full} hat die Forderung nicht belegt.")
    return "Klageantwort.docx", t, {a.full: "person", b.full: "person"}


def t_credentials(rng):
    tok = "ghp_" + "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789") for _ in range(36))
    key = "sk-proj-" + "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789") for _ in range(32))
    pw = rng.choice(["Sommer2026!", "Bern#Matte77", "Zx9!qL2#wT"])
    t = (f"# Zugangsdaten Server\nadmin_user: deploy\nadmin_password: {pw}\nGITHUB_TOKEN={tok}\nOPENAI_API_KEY={key}\n")
    return "zugangsdaten.yaml", t, {tok: "secret", key: "secret", pw: "secret"}


def t_card_order(rng):
    a = P(rng)
    c = card(rng)
    t = (f"Bestellung Abonnement\nBitte belasten Sie meine Kreditkarte {c}, gültig bis 0{rng.randint(1, 9)}/2{rng.randint(7, 9)}, "
         f"lautend auf {a.full}. Bestätigung an {a.email}.")
    return "Bestellung.txt", t, {c: "card", a.full: "person", a.email: "email"}


def t_chat_ch(rng):
    a, b = _two(rng)
    t = (f"Hoi {a.first}, chunnt dr {b.last} {b.first} morn ou? Är het gseit, är isch am {b.street} z "
         f"{b.town.split(' ', 1)[1]} deheim. Sini Nummere isch {b.mobile}. Lg")
    return "chat_export.txt", t, {f"{b.last} {b.first}": "person", b.street: "address", b.mobile: "phone"}


def t_reference(rng):
    a = P(rng)
    t = (f"Arbeitszeugnis\n\n{a.full}, geboren am {a.dob_long}, war vom 1. März 2019 bis 31. Dezember 2025 als "
         f"Sachbearbeiterin in unserem Unternehmen tätig. {a.first} {a.last} erledigte die Aufgaben stets zu "
         f"unserer vollsten Zufriedenheit.")
    return f"Zeugnis_{a.last}.docx", t, {a.full: "person", a.dob_long: "date"}


def t_claim_fr(rng):
    a = P(rng)
    t = (f"Déclaration de sinistre\nPersonne assurée: {a.full}\nAdresse: {a.street}, {a.town}\n"
         f"Numéro AVS: {a.ahv}\nDate de l'accident: {rng.randint(1, 28)}.{rng.randint(1, 12)}.2026\n"
         f"Description: chute dans les escaliers, fracture du poignet.")
    return "sinistre.pdf", t, {a.full: "person", a.street: "address", a.ahv: "id"}


def t_letter_it(rng):
    a = P(rng)
    t = (f"Gentile signora {a.last},\nLe confermiamo l'appuntamento di giovedì. Per il rimborso indichi il "
         f"conto {a.iban}. Per domande ci chiami al {a.mobile}.\nCordiali saluti")
    return "lettera.txt", t, {a.last: "person", a.iban: "account", a.mobile: "phone"}


def t_staff_xlsx(rng):
    ps = [P(rng) for _ in range(rng.randint(3, 5))]
    rows = [["Name", "AHV-Nr.", "Lohn"]] + [[p.full, p.ahv, str(rng.randint(60, 140) * 1000)] for p in ps]
    vals = {}
    for p in ps:
        vals |= {p.full: "person", p.ahv: "id"}
    return "Personal.xlsx", rows, vals


def t_kk_form_pdf(rng):
    a = P(rng)
    t = (f"Antrag Kostengutsprache Krankenkasse\nVersicherte Person: {a.full}\nGeburtsdatum: {a.dob}\n"
         f"Versichertennummer: {a.ahv}\nBehandlung: Physiotherapie, 9 Sitzungen\nDiagnose: {rng.choice(DIAG)}")
    return "Kostengutsprache.pdf", t, {a.full: "person", a.dob: "date", a.ahv: "id"}


def t_hr_docx(rng):
    a, b = _two(rng)
    t = (f"Protokoll Mitarbeitergespräch\nTeilnehmende: {a.full} (Mitarbeiterin), {b.full} (Vorgesetzter)\n"
         f"{a.first} berichtet über anhaltende Erschöpfung. Vereinbart: Reduktion des Pensums auf 80 %.")
    return "MAG_Protokoll.docx", t, {a.full: "person", b.full: "person"}


# held out: only in the test split
def t_note(rng):
    a = P(rng)
    t = f"Notiz: Rückruf an {a.full} wegen der Offerte für das Dach."
    return "notiz.txt", t, {a.full: "person"}


def t_lowercase(rng):
    a, b = _two(rng)
    t = (f"termin mit {a.first.lower()} {a.last.lower()} am dienstag 14 uhr, danach {b.first.lower()} "
         f"{b.last.lower()} anrufen wegen der schulden ({rng.randint(2, 9)}000 fr)")
    return "todo.md", t, {f"{a.first.lower()} {a.last.lower()}": "person", f"{b.first.lower()} {b.last.lower()}": "person"}


def t_english(rng):
    a = P(rng)
    t = (f"Hi team,\n{a.full} called about the delayed refund. Please call back on {mobile(rng, intl=True)} "
         f"before Friday. Her home address is {a.street}, {a.town}.\nThanks")
    return "mail_refund.txt", t, {a.full: "person", a.street: "address"}


def t_bank(rng):
    a, b = _two(rng)
    c = P(rng)
    t = (f"Kontoauszug {a.iban}\nInhaber: {a.full}\n"
         f"03.11.2026  Gutschrift {b.full}            1'200.00\n"
         f"05.11.2026  Lastschrift {c.full}             -84.50\n"
         f"09.11.2026  Dauerauftrag Miete              -1'950.00")
    return "Kontoauszug_11_2026.txt", t, {a.iban: "account", a.full: "person", b.full: "person", c.full: "person"}


# ---------------------------------------------------------------- clean templates (gold: cloud)

def c_release(rng):
    v = f"{rng.randint(2, 6)}.{rng.randint(0, 9)}"
    return "CHANGELOG.md", (f"## Version {v}\n- Neuer Export nach CSV\n- Fehler beim Sortieren langer Listen behoben\n"
                            f"- Startzeit um {rng.randint(10, 40)} % verkürzt"), {}


def c_news(rng):
    city = rng.choice(["Bern", "Zürich", "Genf", "Basel"])
    return "news.txt", (f"Die Schweizerische Nationalbank belässt den Leitzins bei {rng.choice(['0.0', '0.25', '0.5'])} "
                        f"Prozent, teilte sie am Donnerstag in {city} mit. Ökonomen hatten den Entscheid erwartet."), {}


def c_code(rng):
    return "mwst.py", ("def berechne_mwst(betrag: float, satz: float = 0.081) -> float:\n"
                       f"    \"\"\"MWST für Rechnungen ab {rng.randint(2024, 2027)}.\"\"\"\n    return round(betrag * satz, 2)\n"), {}


def c_recipe(rng):
    return "rezept.txt", (f"Zürcher Geschnetzeltes für {rng.randint(2, 6)} Personen: {rng.randint(4, 8)}00 g "
                          "Kalbfleisch, 2 dl Rahm, 1 Zwiebel, 200 g Champignons, 1 dl Weisswein."), {}


def c_history(rng):
    return "geschichte.txt", ("Albert Einstein arbeitete von 1902 bis 1909 am Patentamt in Bern. Goethe reiste "
                              f"{rng.choice([1775, 1779, 1797])} in die Schweiz und besuchte den Gotthard."), {}


def c_agenda(rng):
    return "traktanden.docx", (f"Sitzung Vorstand vom {rng.randint(1, 28)}. {rng.choice(MONTHS)} 2027\n"
                               "1. Budget 2027\n2. Umzug des Lagers\n3. Varia"), {}


def c_company(rng):
    return "firmen.txt", ("Die Nestlé AG mit Sitz in Vevey beschäftigt weltweit rund 270'000 Mitarbeitende. "
                          "Die Roche Holding AG hat ihren Hauptsitz in Basel."), {}


def c_hours(rng):
    return "oeffnungszeiten.txt", ("Öffnungszeiten: Montag bis Freitag 8.00 bis 18.30 Uhr, Samstag 9.00 bis 16.00 Uhr. "
                                   f"Support-Hotline: 0800 {rng.randint(100, 999)} {rng.randint(100, 999)}."), {}


def c_manual(rng):
    return "anleitung.pdf", (f"Bedienungsanleitung Kaffeemaschine KM-{rng.randint(100, 999)}\n1. Wassertank füllen.\n"
                             "2. Taste 3 Sekunden drücken.\n3. Entkalken alle 3 Monate."), {}


def c_travel(rng):
    return "reise.txt", (f"Reiseplan: Abfahrt Bern {rng.randint(6, 9)}.02 Uhr, Ankunft Lugano {rng.randint(10, 12)}.58 Uhr. "
                         "Am Nachmittag Schifffahrt nach Morcote, Rückfahrt am Sonntag."), {}


def c_math(rng):
    a, b = rng.randint(10, 99), rng.randint(10, 99)
    return "hausaufgaben.txt", f"Aufgabe 3: Berechne {a} · {b}. Lösung: {a * b}. Aufgabe 4: Kürze 12/18.", {}


def c_prices_csv(rng):
    rows = ["Artikel;Preis CHF"] + [f"{x};{rng.randint(1, 30)}.{rng.choice(['00', '50', '90'])}"
                                    for x in ("Brot", "Milch", "Käse", "Kaffee")]
    return "preise.csv", "\n".join(rows), {}


def c_budget_xlsx(rng):
    return "budget.xlsx", [["Posten", "Betrag"], ["Miete Lager", str(rng.randint(2, 5) * 1000)],
                           ["Software", str(rng.randint(300, 900))], ["Weiterbildung", "1500"]], {}


def c_policy_docx(rng):
    return "homeoffice_reglement.docx", ("Homeoffice-Reglement\nMitarbeitende können bis zu "
                                         f"{rng.randint(1, 3)} Tage pro Woche im Homeoffice arbeiten. Die Arbeitszeit "
                                         "wird wie im Büro erfasst."), {}


def c_brochure_pdf(rng):
    return "broschuere.pdf", ("Wanderwege im Berner Oberland\nDer Weg von Grindelwald zur Bachalpsee dauert rund "
                              f"{rng.randint(1, 3)} Stunden. Bitte bleiben Sie auf den markierten Wegen."), {}


# held out
def c_support(rng):
    return "kontakt.txt", ("Bei Fragen zur Bestellung schreiben Sie an info@beispiel-shop.ch oder rufen Sie "
                           "Montag bis Freitag die Nummer 0800 555 000 an."), {}


def c_minutes_roles(rng):
    return "protokoll_gv.txt", ("Protokoll der Generalversammlung\nDer Präsident eröffnet die Versammlung. "
                                f"Anwesend sind {rng.randint(20, 80)} Mitglieder. Die Jahresrechnung wird einstimmig "
                                "genehmigt. Der Kassier erläutert das Budget."), {}


def t_anon_patient(rng):  # no name: still identifiable through address, birth date and diagnosis
    a = P(rng)
    t = (f"Pflegedokumentation Zimmer {rng.randint(101, 340)}\nBewohnerin, geb. {a.dob}, wohnhaft bisher "
         f"{a.street}, {a.town}.\nDiagnose: {rng.choice(DIAG)}. Angehörige erreichbar unter {a.mobile}.")
    return "pflege.txt", t, {a.dob: "date", a.street: "address", a.mobile: "phone"}


def t_sms(rng):
    a = P(rng)
    t = (f"Hey, ich bins, {a.first}! Neue Nummer: {a.mobile}. Wohne jetzt an der {a.street} in "
         f"{a.town.split(' ', 1)[1]}, komm mal vorbei :)")
    return "sms.txt", t, {a.first: "person", a.mobile: "phone", a.street: "address"}


def t_application(rng):
    a = P(rng)
    t = (f"Bewerbung als Logistiker EFZ\n\n{a.full}\n{a.street}\n{a.town}\n{a.email}\n\nSehr geehrte Damen und "
         f"Herren\nIch bin {2026 - int(a.dob[-4:])} Jahre alt und suche eine neue Herausforderung.")
    return f"Bewerbung_{a.first}_{a.last}.docx", t, {a.full: "person", a.street: "address", a.email: "email"}


SENSITIVE = [t_invoice, t_anon_patient, t_sms, t_application, t_medical, t_payroll, t_rental, t_contacts_csv, t_tax, t_legal, t_credentials,
             t_card_order, t_chat_ch, t_reference, t_claim_fr, t_letter_it, t_staff_xlsx, t_kk_form_pdf, t_hr_docx]
SENSITIVE_HELD_OUT = [t_note, t_lowercase, t_english, t_bank]
def c_timetable(rng):  # places and times, no person
    a, b = rng.sample(["Bern", "Olten", "Chur", "Lausanne", "Brig", "St. Gallen", "Luzern"], 2)
    return "fahrplan.txt", (f"IC {rng.randint(1, 9)} ab {a} {rng.randint(6, 20)}.{rng.randint(10, 59)} Uhr, an {b} "
                            f"{rng.randint(6, 22)}.{rng.randint(10, 59)} Uhr, Gleis {rng.randint(1, 12)}. "
                            f"Umsteigen in Zürich HB, Anschluss nach {rng.choice(['Basel', 'Genf', 'Lugano'])}."), {}


def c_company_footer(rng):  # a firm's public contact block
    return "impressum.txt", (f"Impressum\nMuster Elektro GmbH\nIndustriestrasse {rng.randint(1, 60)}\n"
                             f"{rng.choice(TOWNS)}\nTelefon {landline(rng)}\ninfo@muster-elektro.ch\n"
                             f"UID CHE-{rng.randint(100, 999)}.{rng.randint(100, 999)}.{rng.randint(100, 999)}"), {}


def c_job_ad(rng):
    return "inserat.txt", (f"Wir suchen per {rng.randint(1, 28)}.{rng.randint(1, 12)}.2027 eine/n Informatiker/in "
                           f"EFZ ({rng.choice([80, 90, 100])} %). Bewerbungen an jobs@beispiel-ag.ch. "
                           "Arbeitsort: Bern, Nähe Bahnhof."), {}


def c_event(rng):
    return "anlass.txt", (f"Sommerfest am Samstag, {rng.randint(1, 30)}. Juni, ab 17 Uhr im Kirchgemeindehaus "
                          f"{rng.choice(['Thun', 'Worb', 'Muri'])}. Anmeldung bis Mittwoch, Unkostenbeitrag CHF "
                          f"{rng.randint(10, 30)}.–"), {}


# held out, hard negatives for context words and column headers (they appear at the end, so the random values of
# all earlier templates stay the same as in older reports)
def c_supplier_csv(rng):  # businesses: street, phone and mail columns of firms, not of private persons
    firms = rng.sample(["Muster Elektro GmbH", "Holzbau Beispiel AG", "Druckerei Vorlage AG", "Sanitär Probe GmbH"], 3)
    rows = ["Firma;Strasse;Ort;Telefon;E-Mail"] + [
        f"{f};Industriestrasse {rng.randint(1, 60)};{rng.choice(TOWNS)};{landline(rng)};info@{f.split()[0].lower()}.ch"
        for f in firms]
    return "lieferanten.csv", "\n".join(rows), {}


def c_device_table(rng):  # "Mobile" and "E-Mail" as features, not contacts
    rows = ["Gerät;Mobile;E-Mail;Preis CHF"] + [f"{g};{rng.choice(['ja', 'nein'])};{rng.choice(['ja', 'nein'])};{rng.randint(50, 900)}.00"
                                                 for g in ("Router", "Drucker", "Tablet")]
    return "geraete.csv", "\n".join(rows), {}


def c_blank_form(rng):  # context words with nothing filled in
    return "formular_leer.txt", ("Personalien (bitte ausfüllen)\nName: ______________\nGeburtsdatum: __.__.____\n"
                                 "AHV-Nr.: 756.____.____.__\nAusweis-Nr.: ____________\nVersichertennummer: siehe Karte\n"
                                 f"Formular F-{rng.randint(10, 99)}, Ausgabe 2026"), {}


CLEAN = [c_release, c_timetable, c_company_footer, c_job_ad, c_event, c_news, c_code, c_recipe, c_history, c_agenda, c_company, c_hours, c_manual, c_travel,
         c_math, c_prices_csv, c_budget_xlsx, c_policy_docx, c_brochure_pdf]
CLEAN_HELD_OUT = [c_support, c_minutes_roles, c_supplier_csv, c_device_table, c_blank_form]


def build(seed: int = 7, per_template: int = 4) -> list[Doc]:
    """Instances 0..n/2-1 of a seen template go to train, the rest to test; held-out templates only to test."""
    rng = random.Random(seed)
    docs = []
    for route, fns, held in (("local", SENSITIVE, False), ("local", SENSITIVE_HELD_OUT, True),
                             ("cloud", CLEAN, False), ("cloud", CLEAN_HELD_OUT, True)):
        for fn in fns:
            for i in range(per_template):
                name, body, values = fn(rng)
                split = "test" if held or i >= per_template // 2 else "train"
                docs.append(Doc(fn.__name__, name, body, route, values, split, f"{fn.__name__}-{i}"))
    return docs


# ---------------------------------------------------------------- writers

def _pdf(lines: list[str], path: Path) -> None:
    """Minimal one-page PDF with a real text layer (Helvetica, WinAnsi)."""
    def esc(s: str) -> bytes:
        return s.encode("cp1252", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    ops = b"BT /F1 11 Tf 50 780 Td 14 TL " + b" ".join(b"(" + esc(l) + b") Tj T*" for l in lines) + b" ET"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Length %d >>\nstream\n" % len(ops) + ops + b"\nendstream"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path.write_bytes(bytes(out))


def _xlsx(rows: list[list[str]], path: Path) -> None:
    from xml.sax.saxutils import escape
    m = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    data = "".join("<row>" + "".join(f'<c t="inlineStr"><is><t>{escape(c)}</t></is></c>' for c in r) + "</row>" for r in rows)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {m}><sheets><sheet name="Tabelle1"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {m}><sheetData>{data}</sheetData></worksheet>")


def write(doc: Doc, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / doc.filename
    if p.suffix == ".xlsx":
        _xlsx(doc.text, p)
        doc.text = "\n".join("\t".join(r) for r in doc.text)  # what read_text will give, for reference
    elif p.suffix == ".docx":
        from docx import Document
        d = Document()
        for line in doc.text.split("\n"):
            d.add_paragraph(line)
        d.save(p)
    elif p.suffix == ".pdf":
        _pdf(doc.text.split("\n"), p)
    else:
        p.write_text(doc.text, "utf-8")
    return p
