"""Privacy Gate: PII-Tracer (MIT, perplexity-ai) on this Mac plus fixed patterns.

The model lives in a resident process (`python -m veilo.gate`) so it is loaded once, not per `veilo` call.
The first `veilo` call starts it; it exits after IDLE_SECONDS without a request.
"""
from __future__ import annotations

import fcntl
import json
import os
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path

from .core import SOFT_LABELS, Span, column_spans, company_imprint, counts, has_org_legal, public_contact, regex_spans, sensitive_category, split_long

# account_number is not here: PII-Tracer gives it to product and error codes (E-42, AL1352, K-90385), which kept
# harmless files local (eval/bench_gate.py). IBANs are caught by their checksum in core.regex_spans instead.
# other_pii is not here: PII-Tracer gives it to bare demographics ("weiblich", "34 Jahre"); AHV numbers are in hard.
# Effective spans (filtered by core.counts and not core.public_contact) exclude bare cities, timetables, hotlines
# and role mailboxes, so a real street address, private phone or personal email keeps the file local on its own.
STRONG_LABELS = {"private_person", "secret", "private_address", "private_phone", "private_email"}

REPO = "perplexity-ai/PII-Tracer"
# Pinned: the repo ships Python that runs on load (trust_remote_code), so a later push must not reach this Mac.
REVISION = "d25c16f2e57e321f6d2527715c01df9112f956f5"
WINDOW_TOKENS = 4000  # model truncates at 4096
OVERLAP_TOKENS = 200
HOME = Path.home() / ".veilo"  # mode 700: socket and audit log are for this user only
SOCK = HOME / "gate.sock"
IDLE_SECONDS = 3600
# What transformers fetches at REVISION (config, code, tokenizer, model.safetensors): the measure of the first download
DOWNLOAD_BYTES = 1_203_735_744


def download_progress() -> tuple[int, bool]:
    """(bytes of the model in the Hugging Face cache, whether the download is complete)."""
    try:
        from huggingface_hub.constants import HF_HUB_CACHE
    except ImportError:
        return 0, False
    base = Path(HF_HUB_CACHE) / ("models--" + REPO.replace("/", "--"))
    done, pending = 0, False
    try:
        for f in (base / "blobs").iterdir():
            try:
                done += f.stat().st_size
            except OSError:
                continue
            pending = pending or f.name.endswith(".incomplete")
    except OSError:
        return 0, False
    complete = not pending and (base / "snapshots" / REVISION / "model.safetensors").exists()
    return done, complete


def _request(payload: dict) -> dict:
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(900)  # one request carries a whole file and waits behind the others
        s.connect(str(SOCK))
        with s.makefile("rwb") as f:
            f.write(json.dumps(payload).encode() + b"\n")
            f.flush()
            return json.loads(f.readline())


def _alive() -> bool:
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(SOCK))
        return True
    except OSError:
        return False


def _starting() -> bool:
    """True while another gate process holds the start lock (it is loading the model and not listening yet)."""
    try:
        fd = os.open(str(HOME / "gate.lock"), os.O_WRONLY | os.O_CREAT, 0o600)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


def stop() -> bool:
    if not _alive():
        return False
    _request({"stop": True})
    return True


class Gate:
    """Client. Fixed patterns run here; the model runs in the resident process."""

    def __init__(self, on_start=lambda: None, on_progress=None) -> None:
        """on_progress(phase, done, total) while the model process starts: phase "download" (bytes so far of
        `total`) on the first start, then "load" while the model is read into memory."""
        self._lock = threading.Lock()
        self._on_start = on_start
        self._on_progress = on_progress
        self._ensure_started(notify=True)

    def _ensure_started(self, *, notify: bool = False) -> None:
        with self._lock:
            if _alive():
                return
            if notify:
                self._on_start()
            HOME.mkdir(mode=0o700, exist_ok=True)
            log_path = HOME / "gate.log"
            try:
                if log_path.exists() and log_path.stat().st_size > 2_000_000:
                    log_path.replace(HOME / "gate.log.1")
            except OSError:
                pass
            fd = os.open(str(log_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            os.chmod(fd, 0o600)
            with os.fdopen(fd, "ab") as log:
                env = {k: v for k, v in os.environ.items() if not k.startswith("VEILO_")}
                proc = subprocess.Popen([sys.executable, "-m", "veilo.gate"], stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=log, start_new_session=True, env=env)
            deadline = time.time() + 900  # first start downloads 1.2 GB
            report = self._on_progress if notify else None
            last_done = -1
            while not _alive():
                exited = proc.poll() is not None
                if time.time() > deadline or (exited and not (proc.returncode == 0 and _starting())):
                    raise RuntimeError(f"Privacy Gate did not start, see {HOME / 'gate.log'}")
                if report is not None:
                    done, complete = download_progress()
                    if done != last_done:
                        deadline = max(deadline, time.time() + 300)  # a slow line that still moves is no hang
                    last_done = done
                    try:
                        report("load" if complete else "download", min(done, DOWNLOAD_BYTES), DOWNLOAD_BYTES)
                    except Exception:  # showing progress must never stop the gate from starting
                        report = None
                time.sleep(0.3)

    def scan(self, text: str) -> tuple[list[Span], bool]:
        """Return (spans, flagged). flagged is "" or why the text as a whole must not leave the Mac."""
        try:
            resp = _request({"text": text})
        except TimeoutError:  # the gate is alive and still on it: a retry would only queue the same work again
            raise
        except (OSError, json.JSONDecodeError):
            self._ensure_started(notify=False)
            resp = _request({"text": text})
        if not isinstance(resp, dict):
            raise RuntimeError("Privacy Gate: ungültige Antwort")
        if "error" in resp:
            raise RuntimeError(resp["error"])
        raw_spans = resp.get("spans")
        if not isinstance(raw_spans, list):
            raise RuntimeError("Privacy Gate: ungültige Antwort (spans fehlen)")
        return prepare(text, regex_spans(text), [tuple(s) for s in raw_spans])


def prepare(text: str, hard: list[Span], found: list[Span]) -> tuple[list[Span], str]:
    """From raw pattern and model spans to (spans to replace, why it stays local or ""). Long enumerations are split;
    eval/bench_gate.py runs the same functions on the same raw spans."""
    hard, found = clean(text, hard, found)
    return hard + found, local_reason(text, hard, found)


def clean(text: str, hard: list[Span], found: list[Span]) -> tuple[list[Span], list[Span]]:
    # Merge adjacent subword pieces split inside one word ("Gen" + "f" -> "Genf"), drop strictly-interior
    # subword glitches ("ühr" inside "Geschäftsführer"), and expand a 1-letter-clipped person start ("erd" -> "Gerd").
    merged: list[Span] = []
    for s, e, label in split_long(text, found):
        s, e = max(s, 0), min(e, len(text))  # clamp, not drop: a hit that overshoots is still a hit
        if s >= e:
            continue
        if merged and merged[-1][2] == label and merged[-1][1] == s and s > 0 and text[s - 1].isalpha() and text[s].isalpha():
            merged[-1] = (merged[-1][0], e, label)
        else:
            merged.append((s, e, label))
    out: list[Span] = []
    for s, e, label in merged:
        left_mid = s > 0 and text[s - 1].isalpha() and text[s].isalpha()
        right_mid = e < len(text) and text[e - 1].isalpha() and text[e].isalpha()
        if left_mid and right_mid:
            continue
        if label == "private_person" and left_mid and not right_mid and (s == 1 or not text[s - 2].isalpha()):
            s -= 1
        out.append((s, e, label))
    # Cells under a personal-data column header count like detector hits; account_number columns (Kontonummer/IBAN)
    # go to hard so they keep the file local even when the value is not a checksummed IBAN.
    col = column_spans(text)
    col_hard = [s for s in col if s[2] == "account_number"]
    col_found = [s for s in col if s[2] != "account_number"]
    return hard + col_hard, out + col_found


def effective(text: str, hard: list[Span], found: list[Span]) -> list[Span]:
    """Spans that count toward keeping a text local: filtered by core.counts and not core.public_contact,
    including non-public phone/email regex hits, with business address/phone exempted in bare company imprints."""
    eff = [(s, e, l) for s, e, l in found if counts(text[s:e], l) and not public_contact(text[s:e], l)]
    for s, e, l in hard:
        if l in ("private_phone", "private_email") and not public_contact(text[s:e], l):
            if not any(l == fl and not (e <= fs or s >= fe) for fs, fe, fl in eff):
                eff.append((s, e, l))
    if company_imprint(text, hard, eff):
        eff = [(s, e, l) for s, e, l in eff if l not in ("private_address", "private_phone")]
    return [x for x in eff if not business_line(text, x, hard, eff)]


def business_line(text: str, span: Span, hard: list[Span], eff: list[Span]) -> bool:
    """An address or phone on a line that names a firm (legal form) and no person or personal email: a supplier
    list or a letterhead row, not a private record."""
    s, e, label = span
    if label not in ("private_address", "private_phone"):
        return False
    a, b = text.rfind("\n", 0, s) + 1, text.find("\n", e)
    b = len(text) if b < 0 else b
    on_line = lambda spans: [l for ss, ee, l in spans if a <= ss and ee <= b]
    return (("organization" in on_line(hard) or has_org_legal(text[a:b]))
            and not {"private_person", "private_email", "private_date", "other_pii"} & set(on_line(eff)))


def keep_local(text: str, hard: list[Span], found: list[Span]) -> bool:
    return bool(local_reason(text, hard, found))


def local_reason(text: str, hard: list[Span], found: list[Span]) -> str:
    """Why the text stays local ("" = it may leave), naming the finding, like Presidio's analysis explanation."""
    # The model's sensitivity score is not used: on German texts it rated clean prose above patient
    # records (tests/eval_german.py). Rule instead: a key, card, IBAN or AHV pattern, any effective strong span
    # (real person, secret, street/PLZ address, private phone or personal email), or two distinct effective kinds
    # keep it local. Bare places, times, hotlines, role mailboxes and bare company imprints stay cloud-eligible.
    if hard_hit := next((label for _, _, label in hard if label not in SOFT_LABELS), None):
        return f"Muster: {hard_hit}"
    eff = effective(text, hard, found)
    if strong := next((label for _, _, label in eff if label in STRONG_LABELS), None):
        return f"Fund: {strong}"
    if len(kinds := {label for _, _, label in eff}) >= 2:
        return "Funde: " + ", ".join(sorted(kinds))
    return "besondere Kategorie (Gesundheit, Lohn, Strafrecht)" if sensitive_category(text) else ""


def native_bf16(cpuinfo: Path = Path("/proc/cpuinfo")) -> bool:
    """False only when the CPU lists its features and bfloat16 is not among them. The weights are bfloat16; without
    hardware support float32 is about three times as fast, for twice the memory. Unknown: leave them as they are."""
    try:
        text = cpuinfo.read_text()
    except OSError:  # no Linux
        return True
    line = next((l for l in text.splitlines() if l.lower().startswith(("flags", "features"))), None)
    return line is None or not {"avx512_bf16", "amx_bf16", "bf16"}.isdisjoint(line.split())


class _Model:
    def __init__(self) -> None:
        import torch
        from transformers import AutoModel

        try:  # once downloaded, start without contacting Hugging Face
            self.model = AutoModel.from_pretrained(
                REPO, revision=REVISION, trust_remote_code=True, local_files_only=True)
        except OSError:
            self.model = AutoModel.from_pretrained(REPO, revision=REVISION, trust_remote_code=True)
        self.model.eval()
        if torch.backends.mps.is_available():
            self.model.to("mps")
        elif not native_bf16():
            self.model.float()

    def scan(self, text: str) -> tuple[list[Span], float]:
        spans, sensitivity = [], 0.0
        offsets = self.model.tokenizer(text, return_offsets_mapping=True, add_special_tokens=False)["offset_mapping"]
        i = 0
        while i < len(offsets):
            j = min(i + WINDOW_TOKENS, len(offsets))
            base = offsets[i][0]
            found, score = self.model.predict(text[base:offsets[j - 1][1]])
            spans += [(s.start + base, s.end + base, s.label) for s in found]
            sensitivity = max(sensitivity, score)
            if j == len(offsets):
                break
            i = j - OVERLAP_TOKENS
        return spans, sensitivity


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        self.connection.settimeout(30)
        try:
            line = self.rfile.readline()
        except TimeoutError:
            return
        if not line.strip():  # the _alive() probe: it connects and hangs up, nobody waits for an answer
            return
        try:
            req = json.loads(line)
            if req.get("stop"):
                self.server.done = True
                resp = {}
            else:
                spans, sensitivity = self.server.model.scan(req["text"])
                resp = {"spans": spans, "sensitivity": sensitivity}
        except Exception as exc:  # one bad request must not take the gate down
            resp = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            self.wfile.write(json.dumps(resp).encode() + b"\n")
        except OSError:  # the client gave up (timeout, quit): nothing to tell it, nothing worth a traceback
            pass


class _Server(socketserver.UnixStreamServer):
    request_queue_size = 128  # default 5: a burst of probes or parallel scans behind one long scan was refused


def main() -> None:
    HOME.mkdir(mode=0o700, exist_ok=True)
    os.chmod(HOME, 0o700)
    lock_fd = os.open(str(HOME / "gate.lock"), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if _alive():
            return
        SOCK.unlink(missing_ok=True)
        model = _Model()
        with _Server(str(SOCK), _Handler) as server:
            os.chmod(SOCK, 0o600)
            server.model, server.done, server.timeout = model, False, IDLE_SECONDS
            server.handle_timeout = lambda: setattr(server, "done", True)
            while not server.done:
                server.handle_request()
        SOCK.unlink(missing_ok=True)
    finally:
        os.close(lock_fd)


if __name__ == "__main__":
    main()
