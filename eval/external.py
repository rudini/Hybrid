"""Existing labelled data: naeyn/nobody-pii-synth-de (Apache-2.0, synthetic, German first, Swiss address forms).

Downloaded on first use into ~/.cache/hybrid-eval at a pinned revision and checked against the SHA-256 the
dataset card publishes; nothing of it is stored in this repository.

Other corpora looked at (not wired in):
  ai4privacy/pii-masking-200k/-400k/open-500k  German slice, large; licence: academic/non-commercial only,
                                                no redistribution or derivative works without written licence.
  GraSCCo_PHI / GraSCCo_PII_V2 (Zenodo)         German synthetic clinical letters with PHI labels; zenodo.org
                                                is not reachable from this environment.
  CodE Alltag                                   German e-mails, pseudonymised; access by agreement only.
  Swiss Federal Supreme Court rulings           already anonymised by paralegals; labels not public.
"""
from __future__ import annotations

import hashlib
import random
import urllib.request
from pathlib import Path

from .corpus import Doc

REPO = "naeyn/nobody-pii-synth-de"
REVISION = "23eba3fadef50ef4c01738bea0b0ee1c392426e6"
SHA256 = {
    "train": "19ac658494c9e7d1e835afe257d4424e6aea775f32322c1b68d9852dc59fe0d8",
    "validation": "447da873078dae51b6685c23c6d8a2a1d8375ffc923267108efed216eaaa6b1a",
    "test": "578ce3d52b621dec093be0e685d85183ffa7f238756f3d59b4aa18a865ab0919",
}
CACHE = Path.home() / ".cache/hybrid-eval"
CATEGORY = {"person": "person", "address": "address", "date of birth": "date", "email": "email",
            "phone number": "phone", "iban": "account", "organization": "organization"}
# A document stays local when it is about an identifiable private person. A firm name alone is not that.
PRIVATE = {"person", "address", "date of birth", "email", "phone number", "iban"}


def fetch(split: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"nobody-{REVISION[:8]}-{split}.parquet"
    if not path.exists():
        url = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/data/{split}.parquet"
        data = urllib.request.urlopen(url, timeout=300).read()
        if hashlib.sha256(data).hexdigest() != SHA256[split]:
            raise RuntimeError(f"{url}: checksum mismatch")
        path.write_bytes(data)
    return path


def _char_spans(text: str, tokens: list[str]) -> list[tuple[int, int]]:
    out, pos = [], 0
    for tok in tokens:
        i = text.find(tok, pos)
        if i < 0:  # tokenizer normalised something; fall back to "no offset"
            out.append((pos, pos))
            continue
        out.append((i, i + len(tok)))
        pos = i + len(tok)
    return out


def load(split: str, lang: str = "de", limit: int | None = None, seed: int = 1, as_split: str | None = None) -> list[Doc]:
    import pyarrow.parquet as pq

    rows = [r for r in pq.read_table(fetch(split)).to_pylist() if r["lang"] == lang]
    if limit and len(rows) > limit:
        rows = random.Random(seed).sample(rows, limit)
    docs = []
    for i, r in enumerate(rows):
        offs = _char_spans(r["text"], r["tokenized_text"])
        values = {}
        for n in r["ner"]:
            start, end = offs[n["start"]][0], offs[n["end"]][1]
            value = r["text"][start:end].strip()
            if value and end > start:
                values.setdefault(value, CATEGORY[n["label"]])
        route = "local" if any(n["label"] in PRIVATE for n in r["ner"]) else "cloud"
        docs.append(Doc(f"nobody:{r['doctype']}", f"{r['doctype']}_{i}.txt", r["text"], route, values,
                        as_split or split, f"nobody-{split}-{i}"))
    return docs
