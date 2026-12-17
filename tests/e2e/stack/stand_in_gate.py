"""The Privacy Gate with a stand-in for its model (PII-Tracer).

The model finds what the scenario lists in `.e2e/gate.json` ({"persons": [...], "addresses": [...]}); the fixed
patterns (IBAN, AHV, cards, keys, e-mail, phone …) and every rule after the model (`gate.prepare`: what is replaced,
what keeps a file local) are the shipped code.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from veilo.core import regex_spans
from veilo.gate import prepare

LABELS = {"persons": "private_person", "addresses": "private_address"}


class StandInGate:
    def __init__(self, on_start=lambda: None, on_progress=None) -> None:
        on_start()  # the real gate announces its start once; the TUI and the UI show that line
        # on_progress: the real gate reports its model download; the stand-in has nothing to download

    def _found(self, text: str) -> list[tuple[int, int, str]]:
        path = Path(os.environ["VEILO_E2E"]) / "gate.json"
        listed = json.loads(path.read_text()) if path.exists() else {}
        if listed.get("fail"):
            raise RuntimeError("Privacy Gate: Stand-in gestört")
        return [(m.start(), m.end(), label)
                for key, label in LABELS.items()
                for value in listed.get(key) or []
                for m in re.finditer(re.escape(value), text)]

    def scan(self, text: str):
        return prepare(text, regex_spans(text), self._found(text))
