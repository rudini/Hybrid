"""Run: uv run python tests/test_core.py"""
import tempfile
from pathlib import Path

import os

from hybrid.core import ENV_KEY, Pseudonyms, company_imprint, counts, encoded_spans, public_contact, split_long, check_local_url, load_config, matches, read_env, regex_spans, resolve, write_env
from hybrid.gate import clean, keep_local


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

# Special-category personal data (revDSG Art. 5 lit. c / DSGVO Art. 9) kept local even without person name
assert keep_local("Lohnausweis 2025: Bruttolohn CHF 95'000", [], [])
assert keep_local("Befund: Diagnose F32.1, Medikation angepasst", [], [])
assert keep_local("Strafbefehl wegen Verletzung von Verkehrsregeln", [], [])
assert not keep_local("Projektplan Q4: Meilensteine und Architektur-Notizen für die Web-App.", [], [])

# Privacy by Default: save_history is opt-in (False)
from hybrid.core import DEFAULTS
assert DEFAULTS["save_history"] is False

# API key: environment > .env beside config.toml > config.toml; write_env keeps other lines and mode 600
with tempfile.TemporaryDirectory() as d:
    cfgp, env = Path(d) / "config.toml", Path(d) / ".env"
    cfgp.write_text('local_api_key = "toml"\n')
    assert load_config(cfgp)["local_api_key"] == "toml"
    env.write_text('# c\nexport HYBRID_LOCAL_API_KEY="dot"\nOTHER=1\n')
    assert load_config(cfgp)["local_api_key"] == "dot"
    os.environ[ENV_KEY] = "shell"
    assert load_config(cfgp)["local_api_key"] == "shell"
    del os.environ[ENV_KEY]
    write_env(env, ENV_KEY, "")
    assert read_env(env) == {"OTHER": "1"} and oct(env.stat().st_mode)[-3:] == "600"
assert raises(PermissionError, resolve, "~/.config/hybrid/.env", [Path.home()])

print("ok")
