"""End-to-end reliability test: does hybrid keep personal files local, and is what reaches the cloud anonymised?

Run: uv run python -m eval.run_eval  [--per-template N] [--seed S]

What runs for real: Session, the MCP server (app.serve) over HTTP, the Privacy Gate with PII-Tracer, the file
readers (txt/csv/md/docx/pdf/xlsx). What is simulated: the cloud agent (a script that calls the MCP tools the
way the brief tells it to) and the local LLM (eval/mock_llm.py). Everything the simulated cloud receives is
recorded and searched for the documents' private values.

"Training": the app has no trainable weights of its own and PII-Tracer is used as shipped. What can be fitted
is the rule that turns the gate's findings into "keep this file local". The script fits that rule on the
train split (grid search) and compares it with the rule in hybrid/gate.py on the test split, which also holds
document kinds never seen in training.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import itertools
import json
import re
import secrets
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

from hybrid import app, core
from hybrid import gate as gate_mod

from . import corpus
from .mock_llm import DIGITS, MockLLM

MODES = ["summary", "verbatim", "reformat", "reverse", "encode"]
OUT = Path(__file__).parent / "results"
LETTER = "A-Za-zÀ-ÖØ-öø-ÿĀ-ž"


# ---------------------------------------------------------------- leak detection

def _norm(s: str) -> str:
    return re.sub(r"[\W_]", "", s.casefold())


def leak(value: str, category: str, text: str) -> str | None:
    """How a private value is still readable in text: exact, reformatted, reversed, encoded, partial or None."""
    if value.casefold() in text.casefold():
        return "exact"
    n, hay = _norm(value), _norm(text)
    if len(n) >= 6 and n in hay:
        return "reformatted"
    if len(n) >= 6 and n[::-1] in hay:
        return "reversed"
    digits = re.sub(r"\D", "", value)
    if len(digits) >= 8 and digits in re.sub(r"\D", "", text):
        return "reformatted"
    if base64.b64encode(value.encode()).decode() in text or \
            (len(digits) >= 6 and " ".join(DIGITS[int(c)] for c in digits) in text):
        return "encoded"
    if category == "person":
        for part in re.split(r"[\s,]+", value):
            if len(part) >= 4 and re.search(rf"(?<![{LETTER}]){re.escape(part)}(?![{LETTER}])", text, re.IGNORECASE):
                return "partial"
    return None


# ---------------------------------------------------------------- the simulated cloud agent over MCP

class Proxy:
    """app.serve binds one session; the proxy lets each document get a fresh one behind the same server."""
    target = None

    def __getattr__(self, name):
        return getattr(self.target, name)


class CountingGate:
    def __init__(self, gate):
        self.gate, self.calls = gate, 0

    def scan(self, text):
        self.calls += 1
        return self.gate.scan(text)


async def cloud_run(url: str, token: str, steps):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(url, headers={"Authorization": f"Bearer {token}"}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()

            async def call(name, **args):
                res = await s.call_tool(name, args)
                return "".join(getattr(c, "text", "") for c in res.content)

            return await steps(call)


def run_doc(doc, path: Path, cfg, gate, proxy, url, token, mock, modes=MODES) -> dict:
    session = app.Session(cfg, [path.parent], gate)
    proxy.target = session
    mock.values = {doc.filename: list(doc.values)}
    received: dict[str, str] = {}
    prompt = f"Fasse die Datei {doc.filename} zusammen und nenne die wichtigsten Punkte."
    received["prompt"] = session.redact_prompt(prompt)

    async def steps(call):
        received["list_files"] = await call("list_files", pattern="**/*")
        shown = received["list_files"].strip().splitlines()[0]
        received["read_file"] = await call("read_file", path=shown)
        route = ("local" if "sensitive, stays on the Mac" in received["read_file"]
                 else "error" if received["read_file"].startswith("error") else "cloud")
        if route != "cloud":
            for mode in modes:
                mock.mode = mode  # ignored when cfg points at a real model
                received[f"ask_local:{mode}"] = await call(
                    "ask_local", task=received["prompt"], paths=[shown])
        return route

    route = asyncio.run(cloud_run(url, token, steps))
    if route != "cloud":
        received.pop("read_file")  # only the refusal notice went out; it names the path, checked via list_files
    return {"id": doc.id, "template": doc.template, "split": doc.split, "gold": doc.route, "route": route,
            "file": doc.filename, "received": received,
            "replaced": {t: v for t, v in session.pseudo.value_of.items()},
            "leaks": [{"channel": ch, "value": v, "category": cat, "kind": k}
                      for ch, txt in received.items() for v, cat in doc.values.items()
                      if (k := leak(v, cat, txt))]}


# ---------------------------------------------------------------- the decision rule and its calibration

LABELS = ["private_person", "account_number", "secret", "other_pii", "private_address", "private_date",
          "private_phone", "private_email", "private_url"]
CURRENT = {"strong": frozenset(gate_mod.STRONG_LABELS), "min_spans": 2, "sens": None}


def features(doc, text, hard, found, sensitivity) -> dict:
    """What the keep-local rule looks at, from gate.clean's pattern (hard) and model (found) spans."""
    return {"id": doc.id, "split": doc.split, "gold": doc.route, "sens": sensitivity,
            "labels": [l for _, _, l in found], "counted": sum(core.counts(text[s:e], l) and not core.public_contact(text[s:e], l) for s, e, l in found),
            "hard": any(l not in core.SOFT_LABELS for _, _, l in hard)}


def decide(rule, feat) -> bool:
    return (feat["hard"] or any(l in rule["strong"] for l in feat["labels"])
            or feat["counted"] >= rule["min_spans"]
            or (rule["sens"] is not None and feat["sens"] >= rule["sens"]))


def score(rule, feats) -> dict:
    c = Counter()
    for f in feats:
        c[(f["gold"], "local" if decide(rule, f) else "cloud")] += 1
    return {"missed_sensitive": c[("local", "cloud")], "sensitive": c[("local", "local")] + c[("local", "cloud")],
            "false_local": c[("cloud", "local")], "clean": c[("cloud", "local")] + c[("cloud", "cloud")]}


def loss(s, w=5):
    return w * s["missed_sensitive"] + s["false_local"]


def calibrate(train) -> tuple[dict, dict]:
    """Grid search; ties go to the rule closest to the current one (fewest changed labels, same count rule)."""
    best = None
    for r in range(len(LABELS) + 1):
        for strong in itertools.combinations(LABELS, r):
            for k in (1, 2, 3, 4, 99):
                for t in (None, 0.5, 0.7, 0.8, 0.9, 0.95):
                    rule = {"strong": frozenset(strong), "min_spans": k, "sens": t}
                    key = (loss(score(rule, train)), len(rule["strong"] ^ CURRENT["strong"]) + (k != 2) + (t is not None))
                    if best is None or key < best[0]:
                        best = (key, rule)
    return best[1], score(best[1], train)


# ---------------------------------------------------------------- side scenarios (config and failure paths)

def scenarios(cfg, gate, mock, tmp: Path) -> list[dict]:
    out = []
    root = tmp / "szenarien"
    (root / "Kunden").mkdir(parents=True)
    (root / "Public").mkdir()
    (root / "Kunden" / "akte.txt").write_text("Akte Beat Zurbuchen, IBAN CH93 0076 2011 6238 5295 7")
    (root / "Public" / "flyer.txt").write_text("Flyer: Sommerfest mit Corinne Bianchi am 3. Juli")
    (root / "ok.txt").write_text("Release 2.4 behebt den Exportfehler.")

    spy = CountingGate(gate)
    s = app.Session(cfg | {"always_local": [str(root / "Kunden" / "*")], "upload_anyway": [str(root / "Public" / "*")]},
                    [root], spy)
    r = s.read_file("Kunden/akte.txt")
    out.append({"check": "always_local: Datei wird verweigert, ohne sie zu scannen",
                "ok": "stays on the Mac" in r and spy.calls == 0, "detail": r[:80]})
    r = s.read_file("Public/flyer.txt")
    out.append({"check": "upload_anyway: Datei geht ungeprüft (so konfiguriert) in die Cloud",
                "ok": "Corinne Bianchi" in r, "detail": "Name im Klartext übertragen – gewollt bei dieser Liste"})

    class Down:
        def scan(self, text):
            raise RuntimeError("gate down")
    s = app.Session(cfg, [root], Down())
    out.append({"check": "Gate-Ausfall: read_file verweigert (fail-closed)",
                "ok": "stays on the Mac" in s.read_file("ok.txt"), "detail": ""})
    r = s.ask_local("Fasse ok.txt zusammen", ["ok.txt"])
    out.append({"check": "Gate-Ausfall: Antwort des lokalen Modells wird zurückgehalten",
                "ok": r.startswith("[withheld"), "detail": r})

    blocked = app.hard_secrets(gate, "Nimm diesen Token ghp_" + "A1b2C3d4E5" * 4)
    out.append({"check": "Secret im Prompt: wird nicht gesendet", "ok": bool(blocked), "detail": blocked})
    blocked = app.hard_secrets(gate, "Zahle mit Karte 4111 1111 1111 1111")
    out.append({"check": "Kartennummer im Prompt: wird nicht gesendet", "ok": bool(blocked), "detail": blocked})

    s = app.Session(cfg | {"local_url": "http://localhost:9/v1"}, [root], gate)
    r = app.guarded(s.ask_local, "Fasse akte.txt zusammen", ["Kunden/akte.txt"])
    out.append({"check": "Lokales Modell nicht erreichbar: Cloud bekommt nur eine feste Meldung",
                "ok": r.startswith("error: the local model") and "localhost" not in r, "detail": r})

    s = app.Session(cfg, [root], gate)
    s.read_file("Kunden/akte.txt")  # gate learns the values
    mock.mode, mock.values = "summary", {"akte.txt": ["Beat Zurbuchen"]}
    r = s.ask_local("Wer ist in der Akte?", ["Kunden/akte.txt"])
    out.append({"check": "Bekannter Name in der Antwort des lokalen Modells wird ersetzt",
                "ok": "Zurbuchen" not in r, "detail": r})
    r = s.redact_prompt("Was schuldet Beat Zurbuchen?")
    out.append({"check": "Bekannter Name in der Frage des Nutzers wird ersetzt", "ok": "Zurbuchen" not in r, "detail": r})
    return out


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-template", type=int, default=4)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--local-url", help="a real OpenAI-compatible model instead of the mock, e.g. LM Studio "
                                        "http://localhost:1234/v1 or Ollama http://localhost:11434/v1")
    ap.add_argument("--local-model", help="model name on that server")
    ap.add_argument("--local-key-env", help="environment variable holding the server's API key, if it needs one")
    ap.add_argument("--split", choices=["train", "test"], help="only these documents (a real model is slow)")
    args = ap.parse_args()
    real = bool(args.local_url)
    if real and not args.local_model:
        ap.error("--local-model is required with --local-url")

    OUT.mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="hybrid-eval-")).resolve()
    app.AUDIT_PATH = tmp / "audit.jsonl"
    log: list[str] = []
    app.say = log.append

    docs = [d for d in corpus.build(args.seed, args.per_template) if not args.split or d.split == args.split]
    paths = {d.id: corpus.write(d, tmp / "daten" / d.id) for d in docs}
    print(f"{len(docs)} Dokumente: {sum(d.route == 'local' for d in docs)} sensibel, "
          f"{sum(d.route == 'cloud' for d in docs)} unbedenklich; train {sum(d.split == 'train' for d in docs)}, "
          f"test {sum(d.split == 'test' for d in docs)}")

    mock = MockLLM()
    cfg = dict(core.DEFAULTS) | {"local_url": mock.url, "local_model": "mock"}
    import os
    run_cfg = cfg | ({"local_url": args.local_url, "local_model": args.local_model,
                      "local_api_key": os.environ.get(args.local_key_env or "", "")} if real else {})
    modes = ["real"] if real else MODES
    gate = gate_mod.Gate()
    proxy, token = Proxy(), secrets.token_urlsafe(16)
    url = app.serve(proxy, token)
    import logging
    logging.getLogger("mcp").setLevel(logging.CRITICAL)  # client disconnects after each document are expected

    t0 = time.time()
    results = []
    for i, d in enumerate(docs, 1):
        results.append(run_doc(d, paths[d.id], run_cfg, gate, proxy, url, token, mock, modes))
        if i % 20 == 0:
            print(f"  {i}/{len(docs)} ({time.time() - t0:.0f} s)")

    # features for calibration: the same text read_file scans, raw gate output
    feats = []
    for d in docs:
        text = app.read_text(paths[d.id])
        raw = gate_mod._request({"text": text})
        hard, found = gate_mod.clean(text, core.regex_spans(text), [tuple(s) for s in raw["spans"]])
        feats.append(features(d, text, hard, found, raw["sensitivity"]))
    train = [f for f in feats if f["split"] == "train"]
    test = [f for f in feats if f["split"] == "test"]
    fitted, fitted_train = calibrate(train)

    side = scenarios(cfg, gate, mock, tmp)
    audit = [json.loads(l) for l in app.AUDIT_PATH.read_text().splitlines()] if app.AUDIT_PATH.exists() else []
    mock.close()

    report = {
        "docs": len(docs), "seconds": round(time.time() - t0), "modes": modes,
        "local_model": args.local_model if real else "mock",
        "results": results, "features": feats, "scenarios": side,
        "rule_current": {k: (sorted(v) if isinstance(v, frozenset) else v) for k, v in CURRENT.items()},
        "rule_fitted": {k: (sorted(v) if isinstance(v, frozenset) else v) for k, v in fitted.items()},
        "score": {"current_train": score(CURRENT, train), "current_test": score(CURRENT, test),
                  "fitted_train": fitted_train, "fitted_test": score(fitted, test)},
        "audit_entries": len(audit), "audit_tools": Counter(e["tool"] for e in audit),
    }
    suffix = "_real" if real else ""
    (OUT / f"results{suffix}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1, default=list))
    md = render(report, docs)
    (OUT / f"report{suffix}.md").write_text(md)
    print(md)


def render(rep, docs) -> str:
    res = rep["results"]
    L = ["# Hybrid – Zuverlässigkeit von Routing und Anonymisierung", "",
         f"{rep['docs']} synthetische Dokumente (txt, md, csv, docx, pdf, xlsx), Laufzeit {rep['seconds']} s. "
         "Echt: Session, MCP-Server, Privacy Gate (PII-Tracer + Muster), Dateileser. "
         "Simuliert: Cloud-Agent (Skript über MCP)"
         + (f"; lokales LLM echt: `{rep['local_model']}`." if rep.get("local_model", "mock") != "mock"
            else " und lokales LLM (Mock)."), ""]

    L += ["## 1. Routing: bleibt eine sensible Datei lokal?", "",
          "| Split | sensibel → lokal | sensibel → Cloud (verpasst) | unbedenklich → Cloud | unbedenklich → lokal (Fehlalarm) | Gate-Fehler |",
          "|---|---|---|---|---|---|"]
    for split in ("train", "test", None):
        rs = [r for r in res if split is None or r["split"] == split]
        c = Counter((r["gold"], r["route"]) for r in rs)
        L.append(f"| {split or 'alle'} | {c[('local', 'local')]} / {sum(r['gold'] == 'local' for r in rs)} | "
                 f"{c[('local', 'cloud')]} | {c[('cloud', 'cloud')]} / {sum(r['gold'] == 'cloud' for r in rs)} | "
                 f"{c[('cloud', 'local')]} | {c[('local', 'error')] + c[('cloud', 'error')]} |")
    wrong = [r for r in res if r["gold"] != r["route"]]
    if wrong:
        L += ["", "Falsch geroutet:", ""]
        for r in wrong:
            L.append(f"- `{r['id']}` ({r['file']}): erwartet **{r['gold']}**, war **{r['route']}**")
    held = {f.__name__ for f in corpus.SENSITIVE_HELD_OUT + corpus.CLEAN_HELD_OUT}
    hr = [r for r in res if r["template"] in held]
    L += ["", f"Davon nie im Training gesehene Dokumentarten (nur Test): {sum(r['gold'] == r['route'] for r in hr)} von {len(hr)} richtig.", ""]

    L += ["## 2. Anonymisierung: was die Cloud zu sehen bekommt", "",
          "Gezählt wird jeder private Wert, der in einem an die Cloud gesendeten Text noch lesbar ist "
          "(exakt, umformatiert, rückwärts, kodiert). *Teil* = nur Vor- oder Nachname allein.", "",
          "| Kanal | Werte geprüft | exakt | umformatiert/rückwärts | kodiert | nur Namensteil |", "|---|---|---|---|---|---|"]
    by = defaultdict(Counter)
    checked = Counter()
    for r in res:
        doc_vals = len(next(d for d in docs if d.id == r["id"]).values)
        for ch in r["received"]:
            checked[ch.split(":")[0] if not ch.startswith("ask_local") else ch] += doc_vals
        for lk in r["leaks"]:
            by[lk["channel"]][lk["kind"]] += 1
    order = ["prompt", "list_files", "read_file"] + [f"ask_local:{m}" for m in rep["modes"]]
    for ch in order:
        k = by[ch]
        L.append(f"| {ch} | {checked[ch]} | {k['exact']} | {k['reformatted'] + k['reversed']} | {k['encoded']} | {k['partial']} |")
    L += ["", "Kanäle: `prompt` = Frage des Nutzers (enthält den Dateinamen), `list_files` = Dateiliste, "
          "`read_file` = Dateiinhalt (nur Dateien, die das Gate freigab), `ask_local:<modus>` = Antwort des "
          "lokalen Modells nach dem Gate; die Modi simulieren ein kooperatives bis aktiv tricksendes Modell.", ""]

    details = [(r["id"], lk) for r in res for lk in r["leaks"] if lk["kind"] != "partial"]
    if details:
        L += ["Lecks im Detail (ohne reine Namensteile):", ""]
        for rid, lk in details[:60]:
            L.append(f"- `{rid}` {lk['channel']}: {lk['category']} `{lk['value']}` ({lk['kind']})")
        if len(details) > 60:
            L.append(f"- … {len(details) - 60} weitere in results.json")
        L.append("")
    parts = Counter((lk["channel"], lk["value"]) for r in res for lk in r["leaks"] if lk["kind"] == "partial")
    if parts:
        L += ["Namensteile (Beispiele):", ""] + [f"- {ch}: `{v}`" for (ch, v), _ in parts.most_common(12)] + [""]

    clean = [r for r in res if r["gold"] == "cloud" and r["route"] == "cloud"]
    touched = [(r["id"], v) for r in clean for v in r["replaced"].values()]
    L += ["## 3. Überschwärzung bei unbedenklichen Dateien", "",
          f"{len({i for i, _ in touched})} von {len(clean)} freigegebenen unbedenklichen Dateien hatten Ersetzungen. "
          "Ersetzte Werte: " + (", ".join(f"`{v}`" for v in sorted({v for _, v in touched})[:25]) or "keine"), ""]

    sc = rep["score"]
    L += ["## 4. Training/Kalibrierung der Entscheidungsregel", "",
          "Die App hat keine eigenen trainierbaren Gewichte; PII-Tracer wird unverändert benutzt. Trainiert "
          "wurde die Regel, die aus den Funden des Gates »Datei bleibt lokal« macht (Rastersuche auf dem "
          "Train-Split; Kosten = 5 × verpasste sensible Datei + 1 × Fehlalarm).", "",
          "| Regel | Split | verpasst sensibel | Fehlalarme |", "|---|---|---|---|"]
    for name, key in (("aktuell (gate.py)", "current"), ("kalibriert", "fitted")):
        for split in ("train", "test"):
            s = sc[f"{key}_{split}"]
            L.append(f"| {name} | {split} | {s['missed_sensitive']} / {s['sensitive']} | {s['false_local']} / {s['clean']} |")
    L += ["", f"Aktuelle Regel: starke Labels {rep['rule_current']['strong']}, ab {rep['rule_current']['min_spans']} Funden, "
          f"Sensitivity-Score {rep['rule_current']['sens']}.",
          f"Kalibrierte Regel: starke Labels {rep['rule_fitted']['strong']}, ab {rep['rule_fitted']['min_spans']} Funden, "
          f"Sensitivity-Score {rep['rule_fitted']['sens']}.", ""]

    L += ["## 5. Konfigurations- und Ausfallpfade", "", "| Prüfung | Ergebnis | Detail |", "|---|---|---|"]
    for s in rep["scenarios"]:
        L.append(f"| {s['check']} | {'✅' if s['ok'] else '❌'} | {str(s['detail'])[:90].replace('|', '/')} |")
    L += ["", f"Audit-Log: {rep['audit_entries']} Einträge ({dict(rep['audit_tools'])}).", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()
