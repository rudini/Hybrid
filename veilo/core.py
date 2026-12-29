"""Pure logic: config, path guard, URL rule, pattern detection, pseudonyms. No model, no network."""
from __future__ import annotations

import fnmatch
import ipaddress
import os
import re
import sys
import tempfile
import threading
import tomllib
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

_ANSI_ESC_RE = re.compile(
    r"\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|\[[0-?]*[ -/]*[@-~]|[P^_X][^\x1b]*\x1b\\|[@-Z\\-_])"
    r"|\x9b[0-?]*[ -/]*[@-~]"
    r"|\x9d[^\x07\x9c\x1b]*(?:\x07|\x9c|\x1b\\)"
    r"|[\x00-\x08\x0b-\x1f\x7f-\x9f]"
)


def sanitize_terminal(text: str) -> str:
    """Strip ANSI/CSI/OSC/DCS escape sequences and C0/C1 control chars (keeping newline & tab)
    so untrusted document text or filenames cannot spoof terminal status or trigger OSC 52 clipboard writes."""
    return _ANSI_ESC_RE.sub("", text)


def _write_private_file(path: Path, content: str) -> None:
    """Atomically write content via a unique 0o600 temp file (no 0o644 TOCTOU window or .tmp collision)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    tmp = Path(tmp_name)
    try:
        os.chmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    tmp.replace(path)

CONFIG_PATH = Path.home() / ".config/veilo/config.toml"
ENV_KEY = "VEILO_LOCAL_API_KEY"  # in the environment or in .env next to config.toml
DEFAULTS = {
    "cloud": "claude",  # claude | codex | opencode | antigravity
    "cloud_model": "",  # opencode wants provider/model, e.g. for MiniMax
    "local_url": "http://localhost:1234/v1",
    "local_model": "qwen3.6-35b-a3b-splash",
    "local_api_key": "",
    "allow_insecure_http": False,
    "always_local": [],  # globs: never leave the Mac, not even scanned for release
    "upload_anyway": [],  # globs: leave the Mac unchecked
    "allowed_folders": [],  # extra folders the UI suggests as tiles (Desktop, Documents, Downloads always)
    "strict_privacy": False,  # when True, also block WebSearch once file contents entered the conversation
    "review_outgoing": False,  # when True, the app shows each text before it goes to the cloud: send, replace more, or keep back
    "language": "de",  # UI/TUI language: "de" (Deutsch) | "en" (English) | "fr" (Français) | "it" (Italiano)
    "local_builtin": "",  # repo of a smaller built-in model the user chose; "" = the recommended (largest that fits)
    "local_mode": "network",  # "network": the server at local_url | "builtin": an MLX model veilo downloads and runs here
    "private_terms": [],  # terms always replaced (client names, code names) in all checked text; 4+ characters
    "public_names": [],  # names the user released: in the user's own question they go to the cloud as typed (web research)
    "save_private_history": False,  # Private-mode conversations are kept only when the user asks for it
    "save_history": False,  # opt-in (Privacy by Default): keep veilo conversations in ~/.veilo/conversations
    "history_days": 90,  # saved conversations older than this are removed
    # MCP servers the cloud may use through veilo (results pass the gate, not read_file's refusal of sensitive files), e.g.
    # mcp_servers = {notes = {command = "uvx", args = ["some-mcp-server"], env = {KEY = "…"}}}
    # or {url = "https://…/mcp", headers = {Authorization = "Bearer …"}}. Set local = true only for a server that keeps
    # data on this Mac and has no network access (a local DB, not a stdio server for GitHub or mail): it gets real values
    # for placeholders and stays usable after file contents were shared; any other server gets neither.
    "mcp_servers": {},
    "skills_dir": "",  # folders with a SKILL.md each; "" = skills/ next to config.toml
}


def load_config(path: Path | None = None) -> dict:
    path = path or CONFIG_PATH  # looked up now, not at import, so a redirected CONFIG_PATH is obeyed
    cfg = dict(DEFAULTS)
    if path.exists():
        user = tomllib.loads(path.read_text())
        unknown = set(user) - set(DEFAULTS)
        if unknown:
            raise ValueError(f"{path}: unknown keys {sorted(unknown)}")
        cfg.update(user)
    # The key lives in .env beside the config, never in the folder veilo runs in: the tools may read that one.
    cfg["local_api_key"] = os.environ.get(ENV_KEY) or read_env(path.parent / ".env").get(ENV_KEY) or cfg["local_api_key"]
    return cfg


def read_env(path: Path) -> dict[str, str]:
    """KEY=value lines; blank lines, # comments, `export ` and surrounding quotes are allowed."""
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip().removeprefix("export ").strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                out[key.strip()] = value
    return out


def write_env(path: Path, key: str, value: str) -> None:
    """Set or (with an empty value) remove one key, keeping the other lines; the file stays readable only by the user."""
    lines = [l for l in (path.read_text().splitlines() if path.exists() else [])
             if l.strip().removeprefix("export ").strip().split("=", 1)[0].strip() != key]
    if value:
        lines.append(f"{key}={value}")
    _write_private_file(path, "".join(f"{l}\n" for l in lines))


def check_local_url(url: str, allow_insecure: bool = False) -> None:
    """The local LLM receives unredacted file contents, so the link to it must not be plain LAN HTTP."""
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        raise ValueError(f"local_url {url}: only http:// and https:// URLs are allowed.")
    host = u.hostname or ""
    if u.scheme == "https" or host == "localhost" or host.endswith(".ts.net"):
        return
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    # 100.64.0.0/10 is the Tailscale range; WireGuard encrypts it.
    if ip and (ip.is_loopback or ip in ipaddress.ip_network("100.64.0.0/10")):
        return
    if allow_insecure:
        return
    raise ValueError(
        f"local_url {url} is unencrypted HTTP outside localhost/Tailscale. "
        "Use https, a Tailscale address, or set allow_insecure_http = true."
    )


def remote_host(url: str) -> str | None:
    """The host of the local model when it runs on another device; None when it runs on this Mac."""
    host = urlparse(url).hostname or ""
    if host == "localhost":
        return None
    try:
        return None if ipaddress.ip_address(host).is_loopback else host
    except ValueError:
        return host


DENIED_HOME_DIRS = (".ssh", ".aws", ".gnupg", "Library", ".config/veilo")  # Library: keychains, mail, browser profiles


def _path_is_under(p: Path, base: Path, ignore_case: bool = False) -> bool:
    """True when p is equal to or inside base. On macOS the folder at base's depth must be the same folder as base
    (same inode), which is case-insensitive on a case-insensitive volume and exact on a case-sensitive one.
    ignore_case (for the deny list) compares the names case-insensitively everywhere."""
    if p.is_relative_to(base):
        return True
    if sys.platform == "darwin" and not ignore_case:
        if len(p.parts) < len(base.parts):
            return False
        try:
            return os.path.samefile(Path(*p.parts[: len(base.parts)]), base)
        except OSError:
            return False
    if ignore_case:
        pp = tuple(unicodedata.normalize("NFC", part).casefold() for part in p.parts)
        bp = tuple(unicodedata.normalize("NFC", part).casefold() for part in base.parts)
        return len(pp) >= len(bp) and pp[: len(bp)] == bp
    return False


def resolve(path: str, roots: list[Path]) -> Path:
    """Resolve symlinks first, then require the result to sit inside an allowed root."""
    if not roots:
        raise PermissionError(f"{path}: no directories are connected")
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = roots[0] / p
    p = p.resolve()
    root = next((r for r in roots if _path_is_under(p, r)), None)
    if root is None:
        raise PermissionError(f"{path}: outside the allowed directories")
    rel_parts = p.parts[len(root.parts):]
    if any(part.startswith(".") for part in rel_parts):  # .env, .git, .ssh copies on a drive …
        raise PermissionError(f"{path}: hidden files and folders are always blocked")
    home = Path.home().resolve()
    # Blocking ignores case on every system: a case-insensitive volume elsewhere must not reopen ~/library.
    if any(_path_is_under(p, home / d, ignore_case=True) for d in DENIED_HOME_DIRS):
        raise PermissionError(f"{path}: credential and app-data directories are always blocked")
    return p


def _resolve_glob_prefix(pattern: str) -> str:
    """Resolve symlinked non-glob prefix of an absolute path pattern (e.g. /tmp/* -> /private/tmp/* on macOS).
    Relative patterns (e.g. 'Steuern/*', 'geheim.pdf') stay relative so they match across roots and ZIP entries."""
    expanded = os.path.expanduser(pattern)
    if not Path(expanded).is_absolute():
        return expanded
    if not any(ch in expanded for ch in "*?["):
        try:
            return str(Path(expanded).resolve())
        except OSError:
            return expanded
    parts = Path(expanded).parts
    prefix_parts: list[str] = []
    for part in parts:
        if any(ch in part for ch in "*?["):
            break
        prefix_parts.append(part)
    if not prefix_parts:
        return expanded
    try:
        resolved_prefix = Path(*prefix_parts).resolve()
        rest = parts[len(prefix_parts):]
        return str(resolved_prefix.joinpath(*rest))
    except OSError:
        return expanded


def matches(path: Path, globs: list[str]) -> bool:
    s_raw = unicodedata.normalize("NFC", str(path))
    s_cmp = s_raw.casefold() if sys.platform == "darwin" else s_raw
    name_raw = unicodedata.normalize("NFC", path.name)
    name_cmp = name_raw.casefold() if sys.platform == "darwin" else name_raw
    for g in globs:
        pat_raw = unicodedata.normalize("NFC", _resolve_glob_prefix(g))
        pat_cmp = pat_raw.casefold() if sys.platform == "darwin" else pat_raw
        is_rel = not pat_cmp.startswith("/")
        has_glob = any(ch in pat_cmp for ch in "*?[")
        if fnmatch.fnmatchcase(s_cmp, pat_cmp):
            return True
        if is_rel:
            if fnmatch.fnmatchcase(s_cmp, "*/" + pat_cmp):
                return True
            if "/" not in pat_cmp and fnmatch.fnmatchcase(name_cmp, pat_cmp):
                return True
        # Bare directory entry (e.g. "~/Documents/Steuern" or "Steuern") also matches files inside it
        if not has_glob:
            bare = pat_cmp.rstrip("/")
            if s_cmp == bare or s_cmp.startswith(bare + "/"):
                return True
            if is_rel and (s_cmp.endswith("/" + bare) or ("/" + bare + "/") in s_cmp):
                return True
    return False


# Large firms everybody knows: naming them says nothing about a private person, and replacing them makes a
# news text or a market report hard to use. Small firms ("Schreinerei Gerber AG") still name their owner.
KNOWN_FIRMS = {
    "abb", "alcon", "allianz", "amazon", "apple", "axa", "baloise", "barry callebaut", "bmw", "bkw", "coop",
    "credit suisse", "emmi", "galenica", "geberit", "generali", "givaudan", "google", "helvetia", "holcim",
    "julius bär", "julius baer", "kühne + nagel", "kuehne + nagel", "lindt & sprüngli", "logitech", "lonza",
    "meta", "microsoft", "migros", "mobiliar", "nestlé", "nestle", "novartis", "partners group", "postfinance",
    "raiffeisen", "richemont", "roche", "ruag", "sap", "sbb", "schindler", "sgs", "siemens", "sika", "sonova",
    "straumann", "swatch", "swiss life", "swiss re", "swisscom", "ubs", "volkswagen", "vontobel", "zurich",
    "zürich versicherung", "zurich insurance",
}
_FIRM_SUFFIX = re.compile(r"(?:\s+(?:Holding|Group|Gruppe|Schweiz|Suisse|Svizzera|Switzerland|International|"
                          r"AG|GmbH|SA|Sàrl|SARL|KG|Ltd\.?|LLC|Inc\.))+$")


def known_firm(name: str) -> bool:
    return _FIRM_SUFFIX.sub("", name.strip()).casefold() in KNOWN_FIRMS


def _luhn(digits: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def _iban_ok(iban: str) -> bool:
    iban = iban.upper()
    s = iban[4:] + iban[:4]
    return int("".join(str(int(c, 36)) for c in s)) % 97 == 1


def _ahv_ok(ahv: str) -> bool:
    """EAN-13 check digit of a Swiss AHV number (756.xxxx.xxxx.xC)."""
    d = [int(c) for c in re.sub(r"\D", "", ahv)]
    return (10 - sum(x * (3 if i % 2 else 1) for i, x in enumerate(d[:12])) % 10) % 10 == d[12]


def _id_ok(value: str) -> bool:
    return sum(c.isdigit() for c in value) >= 4 and len(value) <= 24


def _phone_ok(phone: str) -> bool:
    digits = sum(c.isdigit() for c in phone)
    return (9 if phone.startswith("00") else 7) <= digits <= 15


_PATTERNS = [
    # The body stops at the next BEGIN, so many BEGIN lines without an END cost linear time, not quadratic.
    ("secret", re.compile(r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----(?:(?!-----BEGIN )[\s\S])*?"
                          r"-----END [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----"), None),
    ("secret", re.compile(
        r"\b(?:sk-[A-Za-z0-9_-]{20,}|sk_(?:live|test)_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}"
        r"|glpat-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{35}"
        r"|(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
        r"|AKIA[0-9A-Z]{16}|hf_[A-Za-z0-9]{30,}|xox[baprs]-[A-Za-z0-9-]{10,})"), None),
    # Checksum values: '_' counts as a boundary, so "Lohn_756.1234.5678.97" or "IBAN_CH93\u2026" is still found.
    ("account_number", re.compile(r"(?<![^\W_])[A-Z]{2}\d{2}(?:[ \u00a0-]{0,2}[A-Z0-9]{4}){2,7}(?:[ \u00a0-]{0,2}[A-Z0-9]{1,3})?(?![^\W_])", re.IGNORECASE),
     lambda m: _iban_ok(re.sub(r"[\s-]", "", m))),
    ("card", re.compile(r"(?<![^\W_])\d(?:[ -]?\d){12,18}(?![^\W_])"), lambda m: _luhn(re.sub(r"\D", "", m))),
    ("other_pii", re.compile(r"(?<![^\W_])756(?:[.\s-]{1,2}\d{4}[.\s-]{1,2}\d{4}[.\s-]{1,2}\d{2}|\d{10})(?![^\W_])"), _ahv_ok),  # Swiss AHV number (formatted or 13 digits)
    # Context words (as in Presidio): IDs without a checksum we know (passport, ID card, insurance, tax, staff and
    # patient numbers of CH/DE/AT) count only right after a word that names them. Group 1 is the value.
    ("other_pii", re.compile(
        r"(?i:\b(?:(?:Personal)?ausweis|Identitätskarte|ID-Karte|(?:Reise)?pass|Versicherten|Versicherungs|"
        r"(?:Sozial|Renten)versicherungs|SV|Personal|Pers\.|Patienten|Mitglied(?:s)?)-?\s?(?:nummer|nr\.?|no\.?)"
        r"|\b(?:Steuer-?ID|Steueridentifikationsnummer|IdNr\.?|KVNR|SVNR|AHV(?:-?Nr\.?|-?Nummer)?))\s*+(?:[:#]\s*+)?"
        r"([A-Za-z0-9]*\d[A-Za-z0-9]*(?:[ ./-](?:[A-Za-z]*\d[A-Za-z0-9]*|[A-Za-z](?= \d)))*)"), _id_ok),
    # Birth date after a word that says so: a date alone is not personal, a birth date is.
    ("private_date", re.compile(
        r"(?i:\b(?:geb\.|geboren(?:\s+am)?|Geburtsdatum|Geb\.-?Datum|DOB|date\s+of\s+birth|born(?:\s+on)?|"
        r"née?\s+le|nat[oa]\s+il)\s*+(?::\s*+)?)"
        r"(\d{1,2}\.[ \t\u00a0]{0,2}\d{1,2}\.[ \t\u00a0]{0,2}\d{2,4}|\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2}"
        r"|\d{1,2}\.?[ \t\u00a0]{0,2}[A-ZÄÖÜa-zäöüéû]{3,}\.?[ \t\u00a0]{1,2}\d{4}"
        r"|[A-Z][a-z]{2,8}\.?[ \t\u00a0]{1,2}\d{1,2},?[ \t\u00a0]{1,2}\d{4})"), None),
    # starts only at the beginning of a run, so a long 'a.a.a.a…' without '@' is scanned once, not from each dot
    ("private_email", re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]++(?:\.[\w-]++)+\b"), None),
    # international (+41 / 0041 / +43 (453) 14 ...) and Swiss national (079 555 12 34) numbers. Digit blocks are
    # possessive and need a separator between them, so a long digit run is never split in every possible way.
    ("private_phone", re.compile(
        r"(?<![\w+])(?:(?:\+|00)[1-9]\d{0,2}(?:[ ./-]?\(0?\d{0,5}\))?[ ./-]?\d{2,15}+(?:[ ./-]\d{2,15}+){0,4}+"
        r"|0[1-9]\d[ ./-]?\d{3}[ ./-]?\d{2}[ ./-]?\d{2})(?!\w)"), _phone_ok),
    # Firms the detector does not know: "Schreinerei Gerber AG" names the owner. 1-4 capitalised words + legal form.
    ("organization", re.compile(
        r"(?<![\w&'-])\b(?:(?!(?:Die|Der|Das|Den|Dem|Des|Ein|Eine|Bei|Von|Vom|Mit|Und|Für|Ist|An|Im|In|Zur|Zum)\b)"
        r"(?:[A-ZÄÖÜ][\w&'-]*+|&)[ \t]++){1,4}(?:AG|GmbH|SA|Sàrl|SARL|KlG|KmG|KG|Genossenschaft|Stiftung|e\.V\.|Ltd\.?|LLC|Inc\.)(?![\w])"),
     lambda m: not known_firm(m)),
]
# Pattern hits with these labels are replaced but do not keep a whole file local on their own.
SOFT_LABELS = {"private_email", "private_phone", "organization"}
# These stop a prompt outright: the cloud model never needs them.
HARD_LABELS = {"secret", "card"}

Span = tuple[int, int, str]  # start, end, label

_NUM_WORDS = (r"null|eins?|zwei|drei|vier|fünf|fuenf|sechs|sieben|acht|neun|zero|one|two|three|four|five|six|seven"
              r"|eight|nine|zéro|un|deux|trois|quatre|cinq|sept|huit|neuf|uno|due|tre|quattro|cinque|sei|sette|otto|nove")
_SPELLED = re.compile(rf"(?<![\w])(?:(?:{_NUM_WORDS})[\s,;/-]+){{5,}}(?:{_NUM_WORDS})(?![\w])", re.IGNORECASE)
_B64 = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{12,}={0,2}(?![A-Za-z0-9+/=])")
_SPACED_CHARS = re.compile(r"(?<![A-Za-z0-9])(?:(?:[A-Za-z0-9][ \t]){7,}[A-Za-z0-9]|(?:\d[.-]){7,}\d)(?![A-Za-z0-9])")
_HEX = re.compile(r"(?<![A-Za-z0-9])(?:0x)?([0-9a-fA-F]{16,})(?![A-Za-z0-9])")
_LOOSE_IBAN = re.compile(
    r"\b(?:CH|DE|AT|LI|FR|IT|NL|BE|LU|ES|PT|GB|IE)\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?\b"
)
_LOOSE_AHV = re.compile(r"\b756\d{10}\b")


def loose_id_spans(text: str) -> list[Span]:
    """Non-checksum fallback spans for local-model outputs (catches 1-digit VLM OCR typos in IBANs
    and unformatted 13-digit Swiss AHV numbers)."""
    out: list[Span] = []
    for m in _LOOSE_IBAN.finditer(text):
        compact = re.sub(r"[ -]", "", m.group())
        if 15 <= len(compact) <= 34 and sum(c.isdigit() for c in compact) >= 8:
            out.append((m.start(), m.end(), "account_number"))
    for m in _LOOSE_AHV.finditer(text):
        out.append((m.start(), m.end(), "other_pii"))
    return out


# Characters joined by separators the checksum patterns do not know ("756;1234;5678;97", "CH93|0076|…").
_OBF_RUN = re.compile(r"[A-Za-z0-9]+(?:\s?[^\sA-Za-z0-9]{1,3}\s?[A-Za-z0-9]+)+")
_OBF_PLAIN_SEP = re.compile(r"[\s.\-\u00a0]*")

_IBAN_LEN = {"CH": 21, "LI": 21, "DE": 22, "AT": 20, "FR": 27, "IT": 27, "NL": 18, "BE": 16, "LU": 20, "ES": 24,
             "PT": 25, "GB": 22, "IE": 22}


def _obfuscated_checksums(text: str) -> list[str]:
    """Runs whose characters, with odd separators removed, hold a valid AHV, card or IBAN number. The regex patterns
    only know spaces, dots and dashes, so these would otherwise pass in a local model's answer or an MCP result."""
    found = []
    for m in _OBF_RUN.finditer(text):
        run = m.group()
        seps = re.findall(r"[^A-Za-z0-9]+", run)
        if all(_OBF_PLAIN_SEP.fullmatch(s) for s in seps):
            continue  # only the usual separators: regex_spans reads these
        # token prefixes go first, so digits split over fake tokens ([PII_7561][PII_2345]…) are read together
        flat = re.sub(r"[^A-Za-z0-9]", "", re.sub(r"[A-Z]+_(?=\d)", "", run)).upper()
        hit = any(_ahv_ok(flat[i:i + 13]) for i in range(len(flat) - 12)
                  if flat.startswith("756", i) and flat[i:i + 13].isdigit())
        hit = hit or any(_luhn(d) for d in re.findall(r"\d{13,19}", flat))
        if not hit:
            for i in range(len(flat) - 14):
                n = _IBAN_LEN.get(flat[i:i + 2])
                if n and flat[i + 2:i + 4].isdigit() and i + n <= len(flat) and _iban_ok(flat[i:i + n]):
                    hit = True
                    break
        if hit:
            found.append(run)
    return found


def encoded_spans(text: str) -> list[str]:
    """Pieces of text that carry a value in a form the gate cannot read: six or more digits written as words,
    spaced-out character sequences, hex-encoded text, or a Base64 block that decodes to readable text."""
    import base64
    import binascii

    found = [m.group() for m in _SPELLED.finditer(text)]
    found += [m.group() for m in _SPACED_CHARS.finditer(text)]
    found += _obfuscated_checksums(text)
    for m in _HEX.finditer(text):
        hx = m.group(1)
        if len(hx) % 2 != 0:
            continue
        try:
            raw = bytes.fromhex(hx).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if raw and sum(c.isprintable() for c in raw) / len(raw) > 0.9 and sum(c.isalnum() or c == " " for c in raw) / len(raw) > 0.7:
            found.append(m.group())
    for m in _B64.finditer(text):
        tok = m.group()
        if tok.isalpha() and (tok.islower() or tok.isupper()):  # a plain long word, not Base64
            continue
        try:
            raw = base64.b64decode(tok + "=" * (-len(tok) % 4), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            continue
        if raw and sum(c.isprintable() for c in raw) / len(raw) > 0.9:
            found.append(tok)
    return found


# Numbers and addresses a business publishes for everyone: free, shared-cost and premium numbers, role mailboxes.
_PUBLIC_PHONE = re.compile(r"(?:\+(?:41|49|43)|00(?:41|49|43))?[\s(]*0?(?:800|84[0248]|90[016]|180\d)(?!\d)")
_ROLE_MAILBOXES = {"info", "support", "kontakt", "contact", "jobs", "job", "hr", "service", "kundendienst", "office",
                   "hello", "hallo", "mail", "noreply", "no-reply", "sales", "verkauf", "bestellung", "bestellungen",
                   "team", "help", "hilfe", "empfang", "sekretariat", "admin", "presse", "media", "medien",
                   "redaktion", "buchhaltung", "rechnung", "rechnungen", "billing", "booking", "reservation"}
_TIME = re.compile(r"\d{1,2}[.:]\d{2}(?:\s*(?:Uhr|h))?", re.IGNORECASE)
_DAY_MONTH = re.compile(r"\d{1,2}\.\s?\d{1,2}\.")
_STREET_WORD = re.compile(
    r"(?:str\.|strasse|straße|stross|weg|gasse|platz|allee|ring|damm|ufer|rain|hof|steig|zeile|chaussee|"
    r"promenade|postfach|rue|avenue|chemin|boulevard|via|piazza|corso|street|road|lane|drive)\b",
    re.IGNORECASE,
)
_PLZ_CITY = re.compile(r"\b\d{4,5}\s+[A-Za-zÄÖÜäöüß]{2,}")
_NOT_ADDRESS = re.compile(
    r"\b(?:IC|IR|RE|EC|ICE|TGV|Gleis|Track|Platform|Zimmer|Raum|Büro|Stock|Etage|Seite|Kapitel|"
    r"Absatz|Version|Artikel|Nr\.?|Uhr)\b",
    re.IGNORECASE,
)
_HOUSE_NO = re.compile(r"[A-Za-zÄÖÜäöüß]{3,}\s+\d{1,4}[a-zA-Z]?(?:[/-]\d{1,4})?$")
_GENERIC_ROLES = {
    "bürgermeister", "bürgermeisterin", "geschäftsführer", "geschäftsführerin", "ober",
    "senator", "senatorin", "kundenservice", "projektleiter", "projektleiterin",
    "präsident", "präsidentin", "kassier", "kassierin", "patient", "patientin",
    "arzt", "ärztin", "hausarzt", "hausärztin", "doktor", "professor", "professorin",
    "mitarbeiter", "mitarbeiterin", "kunde", "kundin", "klient", "klientin",
    "mieter", "mieterin", "vermieter", "vermieterin", "zeuge", "zeugin",
    "kläger", "klägerin", "beklagter", "beklagte", "bewerber", "bewerberin",
    "teilnehmer", "teilnehmerin", "interessent", "interessentin",
    "antragsteller", "antragstellerin", "sachbearbeiter", "sachbearbeiterin",
    "ansprechpartner", "ansprechpartnerin", "direktor", "direktorin",
    "inhaber", "inhaberin", "chef", "chefin", "vorstand", "bewohner", "bewohnerin",
    "grüezi", "hallo", "admin", "root", "deploy",
    "jahr", "jahre", "jahren", "monat", "monate", "monaten", "tag", "tage", "tagen",
    "woche", "wochen", "uhr", "chf", "eur", "usd",
}
_NAME_PARTICLES = frozenset({"van", "von", "vom", "der", "den", "del", "dal", "des", "dos", "ten", "ter", "zur", "zum"})
_NAME_PART_STOP = _GENERIC_ROLES | {
    "herr", "herrn", "frau", "sehr", "geehrte", "geehrter", "guten", "liebe", "lieber",
    "auch", "oder", "aber", "nicht", "eine", "einen", "einem", "einer", "nach", "über", "unter",
    "haus", "land", "stadt", "strasse", "straße", "platz", "zeit", "fall", "wert", "name", "datum",
    "brief", "text", "konto", "rechnung", "firma", "gruppe", "team", "service", "support", "büro",
    "bank", "post", "bahn", "praxis", "klinik", "spital", "schule", "verein", "kirche", "staat",
    "bund", "kanton", "gemeinde", "schweiz", "deutschland", "österreich",
    "januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november", "dezember",
    "montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag",
    # Common 3-letter German words/nouns that also occur as surnames: must not be globally replaced as name parts.
    "amt", "rat", "see", "hof", "weg", "bau", "gut", "alt", "neu", "rot", "art", "ort",
    "zug", "tor", "tal", "bad", "eis", "hut", "mut", "not", "tat", "tod", "typ", "bar",
    "bus", "eck", "rad", "ruf", "tee", "web", "zoo", "und", "die", "das", "mit", "für",
    "auf", "aus", "bei", "vor", "bis", "wie", "wer", "was", "wir", "ihr", "sie", "man",
    "nur", "ein", "mal", "pro", "per",
}
_IMPRINT_MARK = re.compile(
    r"\b(?:Impressum|CHE-\d{3}\.\d{3}\.\d{3}|HRB\s*\d+|HRA\s*\d+|USt-?Id(?:Nr)?\.?|Handelsregister|MWST-?Nr)\b",
    re.IGNORECASE,
)
_ORG_LEGAL = re.compile(r"\b(?:AG|GmbH|SA|Sàrl|SARL|KlG|KmG|KG|Genossenschaft|Stiftung|e\.V\.|Ltd\.?|LLC|Inc\.)(?![\w])")
_CANTON_AG = re.compile(r"\b\d{4}\s+[A-ZÄÖÜ][A-Za-zÀ-ÖØ-öø-ÿ-]{2,}\s+\(?AG\)?(?![\w])")


def has_org_legal(text: str) -> bool:
    """True when text contains a corporate legal form (excluding Swiss canton 'AG' after PLZ + city)."""
    return bool(_ORG_LEGAL.search(_CANTON_AG.sub("", text)))


def public_contact(value: str, label: str) -> bool:
    """A hotline (0800 …) or a role mailbox (info@ …): replaced like any number or address, but it does not count
    toward keeping a text local (a shop's contact block is not a private record)."""
    value = value.strip()
    if label == "private_phone":
        return bool(_PUBLIC_PHONE.match(value))
    if label == "private_email":
        return value.split("@", 1)[0].casefold() in _ROLE_MAILBOXES
    return False


def _real_address(value: str) -> bool:
    """Street + house number or PLZ + city; excludes bare place names and timetable/room strings."""
    if not any(c.isdigit() for c in value):
        return False
    if _PLZ_CITY.search(value):
        return True
    if _STREET_WORD.search(value) and re.search(r"\d", value):
        return True
    if _NOT_ADDRESS.search(value) or _TIME.search(value):
        return False
    return bool(_HOUSE_NO.search(value))


def _real_person(value: str) -> bool:
    """A person name, not a product code (al1352), age (91 Jahre) or generic role (Bürgermeisterin)."""
    value = _TITLES.sub("", value).strip(" .,;:")
    words = re.findall(r"[^\s,;:/()]+", value)
    for w in words:
        clean = w.strip(".'’")
        if len(clean) >= 2 and re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿĀ-ž]+(?:-[A-Za-zÀ-ÖØ-öø-ÿĀ-ž]+)*", clean):
            if clean.casefold() not in _GENERIC_ROLES:
                return True
    return False


def counts(value: str, label: str) -> bool:
    """Whether a span counts as real personal data for routing. Bare places, times, timetables, generic roles
    and noisy model account_number codes (E-42, EFZ, AL1352) are still replaced when found, but do not keep
    harmless files local."""
    value = value.strip()
    if label == "private_address":
        return _real_address(value)
    if label == "private_date":
        return not _TIME.fullmatch(value) and bool(re.search(r"\d{4}", value) or _DAY_MONTH.search(value))
    if label == "private_person":
        return _real_person(value)
    if label == "account_number":
        return False  # real IBANs are caught by checksum in regex_spans
    return True


_SENSITIVE_SINGLE = re.compile(
    r"\b(?:Lohnausweis|Lohnabrechnung|Veranlagungsverfügung|Steuererklärung|Betreibungsregisterauszug|"
    r"Strafregisterauszug|Krankengeschichte|Arztbericht|Spitalaustrittsbericht|Austrittsbericht|"
    r"Strafbefehl|Anklageschrift|ICD-?10(?:-GM)?|"
    r"Schwangerschaftsabbruch|Suchterkrankung|Alkoholabhängig\w*|Religionszugehörigkeit|Konfessionszugehörigkeit|"
    r"Gewerkschaftsmitglied\w*|Parteimitglied\w*|sexuelle\s+Orientierung|Asylgesuch|Sozialhilfebezug|"
    r"sexual\s+orientation|trade\s+union\s+member\w*|"
    r"payslip|pay\s+stub|tax\s+return|tax\s+assessment|criminal\s+record|medical\s+report|discharge\s+summary|"
    r"certificat\s+de\s+salaire|fiche\s+de\s+paie|déclaration\s+d['’]impôt|casier\s+judiciaire|rapport\s+médical|"
    r"certificato\s+di\s+salario|dichiarazione\s+fiscale|casellario\s+giudiziale|referto\s+medico)\b",
    re.IGNORECASE,
)
_SENSITIVE_HEALTH = re.compile(
    r"\b(?:Diagnose|Befund|Anamnese|Medikation|Dosierung|Therapie|Laborwerte|Blutbild|HbA1c|CRP|"
    r"Arbeitsunfähigkeit|Krankschreibung|Überweisung|Patient(?:in)?|Hausarzt|Hausärztin|Spital|"
    r"HIV|AIDS|Depression(?:en)?|depressiv\w*|Schizophren\w*|Suizid\w*|Chemotherapie|Psychotherap\w*|Psychiatr\w*|"
    r"diagnosis|medication|dosage|prescription|anamnesis|sick\s+leave|medical\s+certificate|hospital|"
    r"depression|schizophreni\w*|chemotherapy|psychiatri\w*|"
    r"diagnostic|médicament|posologie|ordonnance|arrêt\s+maladie|hôpital|"
    r"diagnosi|terapia|ricetta\s+medica|ospedale|"
    r"[A-TV-Z]\d{2}\.\d{1,2})\b",
    re.IGNORECASE,
)
# One is enough: treatment for an addiction, and records or events that are always about one person.
_HEALTH_SINGLE = re.compile(
    r"\b(?:Sucht(?:beratung|therapie|klinik|fachstelle|behandlung|krank|problem)\w*|"
    r"(?:Drogen|Alkohol|Medikamenten|Spiel)(?:sucht|süchtig\w*|entzug\w*)|Drogenabhängig\w*|Alkoholiker\w*|"
    r"Entzugsklinik\w*|Methadon\w*|HIV-positiv\w*|Fehlgeburt\w*|Krebsdiagnose\w*|"
    r"Patienten(?:akte|dossier|verfügung)\w*|Operationsbericht\w*|Laborbefund\w*|"
    r"addiction\s+counsel\w*|rehab\s+clinic|miscarriage|consultation\s+addiction\w*|fausse\s+couche|"
    r"aborto\s+spontaneo)\b",
    re.IGNORECASE,
)
_CARER = (r"(?:Psychiat\w*|Psycholog\w*|Psychotherap\w*|Therapeut\w*|Therapie\w*|Onkolog\w*|Gynäkolog\w*|"
          r"Frauen[aä]rzt\w*|Urolog\w*|Neurolog\w*|Kardiolog\w*|Dermatolog\w*|Haus[aä]rzt\w*|[AÄ]rzt\w*|"
          r"Zahn[aä]rzt\w*|Spital|Klinik|Arztpraxis|Schwangerschaftsberatung|"
          r"psychiatrist|therapist|oncologist|gyna?ecologist|psychiatre|psychologue|gynécologue|oncologue|"
          r"psichiatra|psicologo|ginecologo|oncologo)")
# Up to 80 characters of the same sentence: the dots in "14.30 Uhr", "14. März" and "Dr. med." do not end it
_SAME_SENTENCE = r"(?:[^\n.!?]|(?<=\d)\.|(?<=\bDr)\.|(?<=\bProf)\.|(?<=\bmed)\.){0,80}"
_HEALTH_APPOINTMENT = re.compile(
    rf"\b(?:Termin|Sprechstunde|appointment|rendez-vous|appuntamento)\b{_SAME_SENTENCE}\b{_CARER}\b|"
    rf"\b{_CARER}[- ]?termin\b|\bArzttermin\w*",
    re.IGNORECASE,
)
# Counted together with _SENSITIVE_HEALTH: two different ones are needed. "Sucht" and "Befunden" only as nouns, not
# "sucht" (seeks) or "befunden" (found).
_HEALTH_MORE = re.compile(
    r"\b(?:Diagnosen|(?-i:Befunde[ns]?)|Therapien|Patient(?:en|innen)|Spitals|Spitäler[ns]?|"
    r"Spital(?:aufenthalt|eintritt|austritt)\w*|Haus[aä]rzt(?:in|innen|en?|es)?|Krankschreibungen|"
    r"krankgeschrieben\w*|arbeitsunfähig\w*|Arztzeugnis\w*|Medikament\w*|(?-i:Sucht)|süchtig\w*|Krebs|Tumor\w*|"
    r"Onkolog\w*|Metastas\w*|Diabet\w*|Epileps\w*|Demenz|dement(?:e[nrsm]?)?|Alzheimer|Parkinson|Multiple\s+Sklerose|"
    r"Hepatitis|Asthma|Burn-?out|Angststörung\w*|Panikattacke\w*|Essstörung\w*|Magersucht|Bulimie|ADHS|Autis\w*|"
    r"Borderline|bipolar\w*|Belastungsstörung\w*|Psycholog\w*|schwanger\w*|Abtreibung\w*|Gynäkolog\w*|"
    r"Geschlechtskrankheit\w*|Klinik(?:en)?|Rehabilitation|Invalidität|Behinderung\w*|Pflegeheim|Spitex|"
    r"cancer|tumou?r|epilep\w*|dementia|pregnan\w*|patients?|patiente|"
    r"grossesse|enceinte|gravidanza|incinta|tumore|paziente)\b",
    re.IGNORECASE,
)
_SENSITIVE_FINANCE = re.compile(
    r"\b(?:Bruttolohn|Nettolohn|AHV-Beitrag|BVG-Beitrag|ALV-Beitrag|Quellensteuer|"
    r"Steuerbares\s+Einkommen|Steuerbares\s+Vermögen|Sozialhilfe|IV-Rente|Betreibungsregister|"
    r"gross\s+salary|net\s+salary|taxable\s+income|withholding\s+tax|social\s+security|"
    r"salaire\s+brut|salaire\s+net|revenu\s+imposable|impôt\s+à\s+la\s+source|aide\s+sociale|"
    r"salario\s+lordo|salario\s+netto|reddito\s+imponibile)\b",
    re.IGNORECASE,
)
_SENSITIVE_BELIEF = re.compile(  # religion, politics, union, origin: Art. 5 lit. c Ziff. 1 revDSG / Art. 9 DSGVO
    r"\b(?:Konfession|Religion|reformiert|katholisch|muslimisch|jüdisch|konfessionslos|Kirchensteuer|Kirchenaustritt|"
    r"Gewerkschaft|Parteizugehörigkeit|politische\s+Gesinnung|ethnische\s+Herkunft|Staatsangehörigkeit|Aufenthaltsstatus|"
    r"religion|denomination|trade\s+union|political\s+opinion|ethnic\s+origin|"
    r"confession|syndicat|opinion\s+politique|origine\s+ethnique|sindacato)\b",
    re.IGNORECASE,
)
_SENSITIVE_LEGAL = re.compile(
    r"\b(?:Strafverfahren|Beschuldigte[rn]?|Angeklagte[rn]?|Verurteilte[rn]?|Staatsanwaltschaft|"
    r"Freiheitsstrafe|Geldstrafe|Bewährung|"
    r"criminal\s+proceedings|indictment|prosecutor|defendant|conviction|imprisonment|probation|"
    r"procédure\s+pénale|acte\s+d['’]accusation|ministère\s+public|prévenu|peine\s+privative\s+de\s+liberté|"
    r"procedimento\s+penale|imputato)\b",
    re.IGNORECASE,
)


_INFLECTION = re.compile(r"(?<=\w{5})(?:innen|ien|ern|ie|in|en|er|es|e|n|s)$")


def _health_word(word: str) -> str:
    """One key for the forms of a word: Diagnose/Diagnosen, Spital/Spitäler, Hausarzt/Hausärztin."""
    return _INFLECTION.sub("", word.casefold().translate(str.maketrans("äöü", "aou")))


def sensitive_category(text: str) -> bool:
    """Detect special-category personal data (Art. 5 lit. c revDSG / Art. 9 DSGVO: health, salary/tax,
    social security, criminal/legal records) even when no person name or ID was detected."""
    if any(rx.search(text) for rx in (_SENSITIVE_SINGLE, _HEALTH_SINGLE, _HEALTH_APPOINTMENT)):
        return True
    for rx in (_SENSITIVE_HEALTH, _SENSITIVE_FINANCE, _SENSITIVE_LEGAL, _SENSITIVE_BELIEF):
        hits = {m.group().casefold() for m in rx.finditer(text)}
        if len(hits) >= 2:
            return True
    # The same word in singular and plural ("Diagnose", "Diagnosen") is one hint, not two
    return len({_health_word(m.group()) for rx in (_SENSITIVE_HEALTH, _HEALTH_MORE) for m in rx.finditer(text)}) >= 2


def company_imprint(text: str, hard: list[Span], eff: list[Span]) -> bool:
    """A bare public company imprint/footer (legal entity + Impressum/UID/HRB, no person, personal email, date or
    medical/other PII): its business street address and phone do not make it a private individual's record."""
    if not ((any(l == "organization" for _, _, l in hard) or has_org_legal(text)) and _IMPRINT_MARK.search(text)):
        return False
    if any(l in {"private_person", "secret", "private_email", "private_date", "other_pii"} for _, _, l in eff):
        return False
    if any(l == "private_email" and not public_contact(text[s:e], l) for s, e, l in hard):
        return False
    return True


_LIST_SEP = re.compile(r"\s*(?:[,;|·]\s+|\n+)\s*")


def split_long(text: str, spans: list[Span], limit: int = 40) -> list[Span]:
    """The detector sometimes marks a whole enumeration ("Anna Keller, Urs Tanner, Seestrasse 4, CH93 …") as one
    person; replaced as one token the answer is useless to the cloud. Long spans are cut at list separators."""
    out = []
    for start, end, label in spans:
        if end - start <= limit:
            out.append((start, end, label))
            continue
        pos = start
        for m in _LIST_SEP.finditer(text, start, end):
            if m.start() > pos:
                out.append((pos, m.start(), label))
            pos = m.end()
        if pos < end:
            out.append((pos, end, label))
    return out


def regex_spans(text: str) -> list[Span]:
    """Pattern hits; a pattern with a group (a context word before the value) gives only the value."""
    canton_ag = [(m.start(), m.end()) for m in _CANTON_AG.finditer(text)]
    return [
        (m.start(g), m.end(g), label)
        for label, rx, valid in _PATTERNS
        for g in [1 if rx.groups else 0]
        for m in rx.finditer(text)
        if (valid is None or valid(m.group(g)))
        and not (label == "organization" and any(a <= m.start(g) and m.end(g) <= b for a, b in canton_ag))
    ]


# Column headers of a table (CSV, xlsx, pasted lists) whose cells are personal data (as presidio-structured):
# a cell seen alone ("Keller", "Seestr. 4") has no context the detector could use.
_COLUMNS = {
    **dict.fromkeys(("vorname", "nachname", "familienname", "name, vorname", "vor- und nachname", "vollständiger name",
                     "first name", "last name", "surname", "full name", "patient", "patientin"), "private_person"),
    **dict.fromkeys(("geburtsdatum", "geb.-datum", "geb. datum", "geburtstag", "date of birth", "dob"), "private_date"),
    **dict.fromkeys(("adresse", "strasse", "straße", "wohnadresse", "privatadresse", "address", "street"),
                    "private_address"),
    **dict.fromkeys(("e-mail", "email", "e-mail-adresse", "mail"), "private_email"),
    **dict.fromkeys(("telefon", "tel.", "tel", "mobile", "mobil", "handy", "natel", "phone"), "private_phone"),
    **dict.fromkeys(("ahv", "ahv-nr", "ahv-nr.", "ahv-nummer", "sozialversicherungsnummer", "svnr"), "other_pii"),
    **dict.fromkeys(("iban", "kontonummer"), "account_number"),
}


def _cells(row: str, delim: str) -> list[tuple[int, int]]:
    """(start, end) of each cell; a delimiter inside double quotes is part of the cell ("Tanner, Urs")."""
    out, start, quoted = [], 0, False
    for i, ch in enumerate(row):
        if ch == '"':
            quoted = not quoted
        elif ch == delim and not quoted:
            out.append((start, i))
            start = i + 1
    return out + [(start, len(row))]


def _cell_fits(value: str, label: str) -> bool:
    """A cell value that can be what its header says: a "Mobile" column of a price list holds ja/nein, not numbers."""
    digits = sum(c.isdigit() for c in value)
    if label == "private_phone":
        return digits >= 7
    if label == "private_email":
        return "@" in value
    if label == "private_person":
        return digits == 0 and any(c.isalpha() for c in value)
    if label == "private_address":
        return any(c.isalpha() for c in value)
    return digits > 0  # dates, AHV, IBAN


def _logical_rows(text: str) -> list[tuple[int, str]]:
    """Split text into (start_offset, row_without_eol), merging lines inside an unclosed quoted CSV cell."""
    lines = text.splitlines(keepends=True)
    rows: list[tuple[int, str]] = []
    i, pos = 0, 0
    while i < len(lines):
        start, chunk = pos, lines[i]
        pos += len(chunk)
        j = i + 1
        if chunk.count('"') % 2 == 1:
            acc, end_pos = chunk, pos
            while j < len(lines) and j - i < 6 and not lines[j].startswith("## "):
                acc += lines[j]
                end_pos += len(lines[j])
                j += 1
                if acc.count('"') % 2 == 0:
                    chunk, pos, i = acc, end_pos, j - 1
                    break
        rows.append((start, chunk.rstrip("\r\n")))
        i += 1
    return rows


def column_spans(text: str) -> list[Span]:
    """Cells under a personal-data header, until a blank line or a sheet title ("## " from read_xlsx)."""
    out: list[Span] = []
    cols: dict[int, str] = {}
    delim = ""
    for start, row in _logical_rows(text):
        if cols and row.strip() and not row.startswith("## "):
            for i, (a, b) in enumerate(_cells(row, delim)):
                cell = row[a:b]
                if i in cols and (v := cell.strip().strip('"').strip()) and _cell_fits(v, cols[i]):
                    at = start + a + cell.index(v)
                    out.append((at, at + len(v), cols[i]))
            continue
        cols = {}
        for d in ("\t", ";", ","):
            cells = [row[a:b] for a, b in _cells(row, d)]
            found = {i: _COLUMNS[k] for i, c in enumerate(cells)
                     if (k := c.strip().strip('"').strip().rstrip(":").casefold()) in _COLUMNS}
            if len(cells) >= 2 and found:
                cols, delim = found, d
                break
    return out


_SHORT = {
    "private_person": "PERSON", "private_email": "EMAIL", "private_phone": "PHONE",
    "private_address": "ADDRESS", "private_url": "URL", "private_date": "DATE",
    "account_number": "ACCOUNT", "secret": "SECRET", "other_pii": "PII", "card": "CARD", "organization": "ORG",
    "file": "FILE",
}


_SEP = r"[ \t.,'’`_/:&+-]*"  # never brackets or newlines, so a match cannot swallow part of a token


def _loose_patterns(value: str) -> list[re.Pattern]:
    """Patterns that find a value despite reformatting: 45'000 -> 45000, an IBAN -> its bare digits."""
    nfc = unicodedata.normalize("NFC", value)
    norm = re.sub(r"[\W_]", "", nfc)
    digits = re.sub(r"\D", "", nfc)
    forms = {norm, norm[::-1]} | ({digits, digits[::-1]} if len(digits) >= 6 else set())
    return [
        # '_' counts as a boundary: "Rechnung_Moretti.txt" must give up "Moretti" too
        re.compile(r"(?<![^\W_])" + _SEP.join(map(re.escape, form)) + r"(?![^\W_])", re.IGNORECASE)
        for form in forms
        if len(form) >= 4
    ]


_TITLES = re.compile(r"(?:(?:Herrn?|Frau|Hr\.|Fr\.|Dr\.|Prof\.|med\.|iur\.|Mr\.?|Mrs\.?|Ms\.?)\s+)*", re.IGNORECASE)
_SHORT_VALUES = set(_SHORT.values())


def _swapped_name(value: str) -> str | None:
    """'Antoine Lambert' <-> 'Lambert, Antoine' so swapped forms of a known person share one token."""
    if "," in value:
        last, first = (p.strip() for p in value.split(",", 1))
        return f"{first} {last}" if first and last else None
    words = value.split()
    return f"{words[1]} {words[0]}" if len(words) == 2 else None


_TOKEN_RE = re.compile(r"\[[A-Z]+_\d+\]")


def _is_placeholder(tok: str, issued) -> bool:
    """True if this session issued tok, or tok uses one of Veilo's own prefixes with a short counter ([FILE_1] from an
    earlier conversation). A long number in token shape ([PII_7561234567897]) is no counter: it is scanned like any
    other text, so a value cannot ride past the gate inside a fake token."""
    if tok in issued:
        return True
    prefix, _, num = tok[1:-1].partition("_")
    return (prefix in _SHORT_VALUES or prefix == "PII") and len(num) <= 4


def _sub_outside_tokens(text: str, rx: re.Pattern, repl, issued=()) -> tuple[str, int]:
    """Apply rx.subn only to segments outside Veilo [TOKEN_n] placeholders so real tokens are never corrupted."""
    protected = [
        (m.start(), m.end())
        for m in _TOKEN_RE.finditer(text)
        if _is_placeholder(m.group(0), issued)
    ]
    if not protected:
        return rx.subn(repl, text)
    out: list[str] = []
    pos = 0
    total = 0
    for start, end in protected:
        seg = text[pos:start]
        if seg:
            seg, k = rx.subn(repl, seg)
            total += k
        out.append(seg)
        out.append(text[start:end])
        pos = end
    tail = text[pos:]
    if tail:
        tail, k = rx.subn(repl, tail)
        total += k
    out.append(tail)
    return "".join(out), total


MAX_LOOSE_PATTERNS = 2000


class Pseudonyms:
    """Session table value <-> [LABEL_n]. Lives in memory only; the cloud sees tokens, the user sees values."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.token_of: dict[str, str] = {}
        self.value_of: dict[str, str] = {}
        self._counts: dict[str, int] = {}
        self._loose: list[tuple[re.Pattern, str]] = []
        self._person_parts: dict[str, re.Pattern] = {}

    def _new_token(self, label: str, value: str) -> str:
        short = _SHORT.get(label, "PII")
        self._counts[short] = self._counts.get(short, 0) + 1
        token = f"[{short}_{self._counts[short]}]"
        self.token_of[value] = token
        self.value_of[token] = value
        return token

    def _token(self, label: str, value: str) -> str:
        value = unicodedata.normalize("NFC", value)
        if value not in self.token_of:
            token = self._new_token(label, value)
            rxs = _loose_patterns(value)
            if label == "private_person":
                if swapped := _swapped_name(value):
                    rxs += _loose_patterns(swapped)
                words = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿĀ-ž]+(?:-[A-Za-zÀ-ÖØ-öø-ÿĀ-ž]+)*", value)
                if len(words) >= 2:
                    for w in words:
                        if len(w) >= 3 and w[0].isupper() and w not in _SHORT_VALUES \
                                and w.casefold() not in _NAME_PART_STOP and w.casefold() not in _NAME_PARTICLES:
                            # "Kellers Akte": the genitive s stays outside the match, so restore() gives "Kellers" back
                            self._person_parts.setdefault(
                                w, re.compile(r"(?<![^\W_])" + re.escape(w) + r"(?=s?(?![^\W_]))")
                            )
            # Each loose pattern runs over every later text: past a bound, a value is still replaced where the
            # detector finds it, but is no longer searched for in other forms (a file of thousands of values
            # would otherwise stall every redaction of the session).
            if len(self._loose) < MAX_LOOSE_PATTERNS:
                self._loose += [(rx, token) for rx in rxs]
                self._loose.sort(key=lambda p: len(p[0].pattern), reverse=True)
        return self.token_of[value]

    def _part_token(self, value: str) -> str:
        """Mint a token for a capitalised surname/name part without adding case-insensitive loose patterns."""
        return self.token_of[value] if value in self.token_of else self._new_token("private_person", value)

    def redact(self, text: str, spans: list[Span]) -> tuple[str, int]:
        with self._lock:
            # Values already in the table count as spans too, so a shorter detector hit inside one ("Zurbuchen"
            # in "Beat Zurbuchen") cannot split it and let the rest ("Beat") through.
            # Only protect placeholders this session issued, not text that is merely shaped like one.
            tok_ranges = [
                (m.start(), m.end())
                for m in _TOKEN_RE.finditer(text)
                if _is_placeholder(m.group(0), self.value_of)
            ]
            # Trim spans around existing placeholders instead of dropping them, so a detector span covering
            # "[PERSON_1] 4711" still redacts "4711" while leaving "[PERSON_1]" intact.
            safe_spans: list[Span] = []
            for s_start, s_end, label in spans:
                pieces = [(s_start, s_end)]
                for a, b in tok_ranges:
                    next_pieces: list[tuple[int, int]] = []
                    for ps, pe in pieces:
                        if pe <= a or ps >= b:
                            next_pieces.append((ps, pe))
                        else:
                            if ps < a:
                                next_pieces.append((ps, a))
                            if b < pe:
                                next_pieces.append((b, pe))
                    pieces = next_pieces
                    if not pieces:
                        break
                for ps, pe in pieces:
                    seg = text[ps:pe]
                    ltrim = len(seg) - len(seg.lstrip())
                    rtrim = len(seg) - len(seg.rstrip())
                    ps, pe = ps + ltrim, pe - rtrim
                    if ps < pe and any(ch.isalnum() for ch in text[ps:pe]):
                        safe_spans.append((ps, pe, label))
            known = [
                (m.start(), m.end(), token)
                for rx, token in self._loose
                for m in rx.finditer(text)
                if not any(a < m.end() and m.start() < b for a, b in tok_ranges)
            ]
            out, pos, n = [], 0, 0
            for start, end, label in sorted([*safe_spans, *known], key=lambda s: (s[0], -s[1])):
                if label == "private_person":  # "Herr Urs Tanner" and "Urs Tanner" must share one token
                    start += _TITLES.match(text[start:end]).end()
                value = text[start:end].strip()
                if end <= pos or not value:  # inside an earlier, longer span
                    continue
                if start < pos:  # starts inside an earlier span but ends after it: the rest is replaced too
                    start = pos + len(text[pos:end]) - len(text[pos:end].lstrip())
                    value = text[start:end].strip()
                    if not any(ch.isalnum() for ch in value):
                        continue
                out += [text[pos:start], label if label in self.value_of else self._token(label, value)]
                pos, n = end, n + 1
            # Normalize to NFC after span slicing so macOS NFD filenames match NFC loose patterns too.
            result = unicodedata.normalize("NFC", "".join(out) + text[pos:])
            # A value the detector caught once is replaced everywhere, also where it missed it this time
            # and where a model rewrote it (other case, other separators, digits only, reversed).
            for rx, token in self._loose:
                result, k = _sub_outside_tokens(result, rx, token, self.value_of)
                n += k
            # Capitalised parts of a known multi-word person name ("Frau Lambert" after "Antoine Lambert")
            # are replaced case-sensitively with their own token so restore() stays exact.
            for part, rx in list(self._person_parts.items()):
                if part in result:
                    result, k = _sub_outside_tokens(result, rx, lambda _: self._part_token(part), self.value_of)
                    n += k
            return result, n

    def register(self, label: str, value: str) -> str:
        """Make value a known private value (replaced wherever it shows up from now on); returns its token."""
        with self._lock:
            return self._token(label, value)

    def restore(self, text: str) -> str:
        """Single-pass token restoration (prevents chained expansion if a value itself contains a token string)."""
        with self._lock:
            if not self.value_of:
                return text
            mapping = dict(self.value_of)
        return _TOKEN_RE.sub(lambda m: mapping.get(m.group(0), m.group(0)), text)
