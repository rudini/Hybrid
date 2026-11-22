"""Privacy Gate: PII-Tracer (MIT, perplexity-ai) on this Mac plus fixed patterns.

The model lives in a resident process (`python -m hybrid.gate`) so it is loaded once, not per `hybrid` call.
The first `hybrid` call starts it; it exits after IDLE_SECONDS without a request.
"""
from __future__ import annotations

import json
import os
import socket
import socketserver
import subprocess
import sys
import time
from pathlib import Path

from .core import SOFT_LABELS, Span, counts, public_contact, regex_spans, split_long

# account_number is not here: PII-Tracer gives it to product and error codes (E-42, AL1352, K-90385), which kept
# harmless files local (eval/bench_gate.py). IBANs are caught by their checksum in core.regex_spans instead.
STRONG_LABELS = {"private_person", "secret", "other_pii"}

REPO = "perplexity-ai/PII-Tracer"
# Pinned: the repo ships Python that runs on load (trust_remote_code), so a later push must not reach this Mac.
REVISION = "d25c16f2e57e321f6d2527715c01df9112f956f5"
WINDOW_TOKENS = 4000  # model truncates at 4096
OVERLAP_TOKENS = 200
HOME = Path.home() / ".hybrid"  # mode 700: socket and audit log are for this user only
SOCK = HOME / "gate.sock"
IDLE_SECONDS = 3600


def _request(payload: dict) -> dict:
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(SOCK))
        f = s.makefile("rwb")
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


def stop() -> bool:
    if not _alive():
        return False
    _request({"stop": True})
    return True


class Gate:
    """Client. Fixed patterns run here; the model runs in the resident process."""

    def __init__(self, on_start=lambda: None) -> None:
        if _alive():
            return
        on_start()
        HOME.mkdir(mode=0o700, exist_ok=True)
        with (HOME / "gate.log").open("ab") as log:
            proc = subprocess.Popen([sys.executable, "-m", "hybrid.gate"], stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=log, start_new_session=True)
        deadline = time.time() + 900  # first start downloads 1.2 GB
        while not _alive():
            if proc.poll() is not None or time.time() > deadline:
                raise RuntimeError(f"Privacy Gate did not start, see {HOME / 'gate.log'}")
            time.sleep(0.3)

    def scan(self, text: str) -> tuple[list[Span], bool]:
        """Return (spans, flagged). flagged means: the text as a whole must not leave the Mac."""
        resp = _request({"text": text})
        if "error" in resp:
            raise RuntimeError(resp["error"])
        return prepare(text, regex_spans(text), [tuple(s) for s in resp["spans"]])


def prepare(text: str, hard: list[Span], found: list[Span]) -> tuple[list[Span], bool]:
    """From raw pattern and model spans to (spans to replace, keep local). Long enumerations are split;
    eval/bench_gate.py runs the same functions on the same raw spans."""
    hard, found = clean(text, hard, found)
    return hard + found, keep_local(text, hard, found)


def clean(text: str, hard: list[Span], found: list[Span]) -> tuple[list[Span], list[Span]]:
    return hard, split_long(text, found)


def keep_local(text: str, hard: list[Span], found: list[Span]) -> bool:
    # The model's sensitivity score is not used: on German texts it rated clean prose above patient
    # records (tests/eval_german.py). Rule instead: a key, card, IBAN or AHV pattern, any person, secret or
    # other-PII span, or two spans that count (core.counts: not a bare place name or a time; not a hotline or a
    # role mailbox, which are still replaced: support@mueller.ch can name the owner of a small firm) keep it local.
    # A lone address, date, phone number or e-mail (a city in a news text) is only replaced.
    return (
        any(label not in SOFT_LABELS for _, _, label in hard)
        or any(label in STRONG_LABELS for _, _, label in found)
        or sum(counts(text[s:e], label) and not public_contact(text[s:e], label) for s, e, label in found) >= 2
    )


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
        try:
            req = json.loads(self.rfile.readline())
            if req.get("stop"):
                self.server.done = True
                resp = {}
            else:
                spans, sensitivity = self.server.model.scan(req["text"])
                resp = {"spans": spans, "sensitivity": sensitivity}
        except Exception as exc:  # one bad request must not take the gate down
            resp = {"error": f"{type(exc).__name__}: {exc}"}
        self.wfile.write(json.dumps(resp).encode() + b"\n")


def main() -> None:
    HOME.mkdir(mode=0o700, exist_ok=True)
    os.chmod(HOME, 0o700)
    if _alive():
        return
    SOCK.unlink(missing_ok=True)
    model = _Model()
    with socketserver.UnixStreamServer(str(SOCK), _Handler) as server:
        os.chmod(SOCK, 0o600)
        server.model, server.done, server.timeout = model, False, IDLE_SECONDS
        server.handle_timeout = lambda: setattr(server, "done", True)
        while not server.done:
            server.handle_request()
    SOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
