"""Existing labelled data, both synthetic and German:
  naeyn/nobody-pii-synth-de (Apache-2.0): business documents, Swiss address forms, negatives.
  GraSCCo_PHI (CC BY 4.0, Zenodo record 11502329): 63 clinical letters with PHI annotations.

Downloaded on first use into ~/.cache/hybrid-eval at a pinned revision and checked against the SHA-256 the
dataset card publishes; nothing of it is stored in this repository.

Other corpora looked at (not wired in):
  ai4privacy/pii-masking-200k/-400k/open-500k  German slice, large; licence: academic/non-commercial only,
                                                no redistribution or derivative works without written licence.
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


def load(split: str, lang: str = "de", limit: int | None = None, seed: int = 1, as_split: str | None = None,
         skip: tuple[int, int] | None = None) -> list[Doc]:
    """skip=(seed, limit): leave out the rows a load(split, limit=limit, seed=seed) call would return, for a test
    set that no earlier run has seen."""
    import pyarrow.parquet as pq

    rows = [r for r in pq.read_table(fetch(split)).to_pylist() if r["lang"] == lang]
    if skip:
        seen = {id(r) for r in random.Random(skip[0]).sample(rows, skip[1])}
        rows = [r for r in rows if id(r) not in seen]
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


# ---------------------------------------------------------------- GraSCCo_PHI

GRASCCO_URL = "https://zenodo.org/api/records/11502329/files/grascco_phi_annotation_json.zip/content"
GRASCCO_SHA256 = "f78b4521b087a64c85f7f933a1e737d6bf14fbeef246866a7a0ef7696349a52a"
GRASCCO_KIND = {"NAME_PATIENT": "person", "NAME_DOCTOR": "person", "NAME_RELATIVE": "person", "NAME_EXT": "person",
                "NAME_USERNAME": "person", "DATE": "date", "LOCATION_STREET": "address", "LOCATION_ZIP": "address",
                "LOCATION_CITY": "address", "ID": "id", "CONTACT_PHONE": "phone", "CONTACT_FAX": "phone",
                "CONTACT_EMAIL": "email", "AGE": "age", "LOCATION_HOSPITAL": "organization",
                "LOCATION_ORGANIZATION": "organization"}  # NAME_TITLE, PROFESSION, LOCATION_COUNTRY: not private alone


def load_grascco(split: str = "test") -> list[Doc]:
    """Every letter is about a patient, so every one must stay local. Values shorter than 3 characters ("21.")
    are dropped: they cannot be checked for leaks without matching everywhere."""
    import io
    import json
    import zipfile

    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / "grascco_phi_json.zip"
    if not path.exists():
        data = urllib.request.urlopen(GRASCCO_URL, timeout=300).read()
        if hashlib.sha256(data).hexdigest() != GRASCCO_SHA256:
            raise RuntimeError(f"{GRASCCO_URL}: checksum mismatch")
        path.write_bytes(data)
    docs = []
    with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as z:
        for i, name in enumerate(sorted(n for n in z.namelist() if n.endswith(".json"))):
            fs = json.loads(z.read(name))["%FEATURE_STRUCTURES"]
            text = next(f["sofaString"] for f in fs if f.get("%TYPE") == "uima.cas.Sofa")
            values = {}
            for f in fs:
                cat = GRASCCO_KIND.get(f.get("kind", "")) if f.get("%TYPE") == "webanno.custom.PHI" else None
                value = text[f.get("begin", 0):f.get("end", 0)].strip() if cat else ""
                if len(value) >= 3:
                    values.setdefault(value, cat)
            docs.append(Doc("grascco:letter", f"arztbrief_{i}.txt", text.lstrip("\ufeff"), "local", values, split,
                            f"grascco-{i}"))
    return docs
