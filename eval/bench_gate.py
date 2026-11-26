"""Gate-only benchmark on many documents: routing decision and redaction recall, plus rule calibration.

Run: uv run python -m eval.bench_gate  [--train N] [--test N]

Unlike run_eval this skips MCP and the local model: per document it runs exactly what Session.read_file
decides on (Gate.scan: patterns + PII-Tracer, then the keep-local rule) and what it would send (Pseudonyms.redact).
Sources: the own synthetic corpus (eval/corpus.py) and naeyn/nobody-pii-synth-de (eval/external.py).
Train = own train split + a sample of nobody train; test = own test split + nobody validation and test.
"""
from __future__ import annotations

import argparse
import json
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

from hybrid import app, core
from hybrid import gate as gate_mod

from . import corpus, external
from .run_eval import CURRENT, OUT, calibrate, decide, features, leak, score


def run(doc, text: str) -> dict:
    raw = gate_mod._request({"text": text})
    if "error" in raw:
        raise RuntimeError(raw["error"])
    hard, found = gate_mod.clean(text, core.regex_spans(text), [tuple(s) for s in raw["spans"]])
    spans, flagged = hard + found, gate_mod.keep_local(text, hard, found)
    feat = features(doc, text, hard, found, raw["sensitivity"])
    assert decide(CURRENT, feat) == flagged  # the calibration grid evaluates exactly the app's rule
    redacted, _ = core.Pseudonyms().redact(text, spans)
    leaks = [{"value": v, "category": c, "kind": k} for v, c in doc.values.items()
             if c != "organization" and (k := leak(v, c, redacted))]
    return {"id": doc.id, "source": doc.template.split(":")[0] if ":" in doc.template else "eigen",
            "template": doc.template, "split": doc.split, "gold": doc.route,
            "route": "local" if decide(CURRENT, feat) else "cloud", "feat": feat, "leaks": leaks,
            "n_values": sum(c != "organization" for c in doc.values.values()),
            "cats": Counter(c for c in doc.values.values() if c != "organization"),
            "replaced": [text[s:e] for s, e, _ in spans] if doc.route == "cloud" else []}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=int, default=600, help="documents sampled from nobody train")
    ap.add_argument("--test", type=int, default=0, help="limit for nobody validation+test (0 = all German)")
    ap.add_argument("--fresh", type=int, metavar="SEED",
                    help="only documents no earlier run saw: own corpus with this seed, and nobody train rows outside "
                         "the default training sample; no calibration (the rule is measured as it is)")
    args = ap.parse_args()

    own = corpus.build(args.fresh or 7, 6)
    if args.fresh:
        for d in own:
            d.split = "test"
    with tempfile.TemporaryDirectory(prefix="hybrid-bench-") as tmp_dir:
        tmp = Path(tmp_dir)
        docs = [(d, app.read_text(corpus.write(d, tmp / d.id))) for d in own]
    if args.fresh:
        # The corpus repeats some boilerplate texts across rows and splits: drop exact copies of anything seen.
        seen = {d.text for d in external.load("train", limit=args.train)} | \
            {d.text for s in ("validation", "test") for d in external.load(s)}
        nobody = [d for d in external.load("train", limit=600 + 100, seed=args.fresh, as_split="test",
                                           skip=(1, args.train)) if d.text not in seen][:600]
        for d in nobody:
            d.id = d.id.replace("nobody-train-", "nobody-fresh-")
        grascco = []  # all 63 letters were used before
    else:
        nobody = external.load("train", limit=args.train, as_split="train") + \
            external.load("validation", as_split="test", limit=args.test or None) + \
            external.load("test", as_split="test", limit=args.test or None)
        grascco = external.load_grascco("test")
    docs += [(d, d.text) for d in nobody + grascco]
    print(f"{len(docs)} Dokumente ({len(own)} eigene, {len(nobody)} nobody-pii-synth-de, {len(grascco)} GraSCCo)")

    gate_mod.Gate()
    t0, res = time.time(), []
    for i, (d, text) in enumerate(docs, 1):
        res.append(run(d, text))
        if i % 100 == 0:
            print(f"  {i}/{len(docs)} ({time.time() - t0:.0f} s)")

    train = [r["feat"] for r in res if r["split"] == "train"]
    test = [r["feat"] for r in res if r["split"] == "test"]
    fitted = calibrate(train)[0] if train else CURRENT
    rep = {"seconds": round(time.time() - t0), "n": len(res),
           "rule_fitted": {k: (sorted(v) if isinstance(v, frozenset) else v) for k, v in fitted.items()},
           "score": {f"{name}_{split}": score(rule, feats) for name, rule in (("current", CURRENT), ("fitted", fitted))
                     for split, feats in (("train", train), ("test", test))},
           "by_source": {}}
    for src in ("eigen", "nobody", "grascco"):
        for split in ("train", "test"):
            sub = [r["feat"] for r in res if r["split"] == split and r["source"] == src]
            rep["by_source"][f"{src}_{split}"] = {"current": score(CURRENT, sub), "fitted": score(fitted, sub)}
    OUT.mkdir(exist_ok=True)
    (OUT / f"bench_gate{'_fresh' if args.fresh else ''}.json").write_text(json.dumps({"report": rep, "results": res}, ensure_ascii=False, default=list))
    md = render(rep, res)
    (OUT / f"bench_gate{'_fresh' if args.fresh else ''}.md").write_text(md)
    print(md)


def render(rep, res) -> str:
    L = ["# Privacy Gate – Benchmark auf eigenen und vorhandenen Trainingsdaten", "",
         f"{rep['n']} Dokumente, {rep['seconds']} s. Quellen: eigener Generator (eval/corpus.py) und "
         "[naeyn/nobody-pii-synth-de](https://huggingface.co/datasets/naeyn/nobody-pii-synth-de) (Apache-2.0) und "
         "[GraSCCo_PHI](https://zenodo.org/records/11502329) (CC BY 4.0, Arztbriefe, nur Test), nur Deutsch.", "",
         "## Routing mit der aktuellen Regel", "",
         "| Quelle | Split | sensibel bleibt lokal | unbedenklich darf in die Cloud |", "|---|---|---|---|"]
    for key, s in rep["by_source"].items():
        c = s["current"]
        src, split = key.split("_")
        if c["sensitive"] + c["clean"] == 0:
            continue
        pct = lambda a, b: f"{a}/{b} ({100 * a / b:.0f} %)" if b else "–"
        L.append(f"| {src} | {split} | {pct(c['sensitive'] - c['missed_sensitive'], c['sensitive'])} | "
                 f"{pct(c['clean'] - c['false_local'], c['clean'])} |")
    missed = [r for r in res if r["gold"] == "local" and r["route"] == "cloud"]
    if missed:
        L += ["", "Verpasste sensible Dokumente (gingen geschwärzt in die Cloud), Beispiele:", ""]
        for r in missed[:10]:
            L.append(f"- `{r['id']}` ({r['template']}): Gate-Labels {sorted(set(r['feat']['labels']))}, "
                     f"Lecks nach Schwärzung: {[l['value'] for l in r['leaks']] or 'keine'}")
    fp = Counter(r["template"] for r in res if r["gold"] == "cloud" and r["route"] == "local")
    if fp:
        L += ["", "Fehlalarme nach Dokumentart: " + ", ".join(f"{t} ×{n}" for t, n in fp.most_common()), ""]

    L += ["## Schwärzung: wie viele private Werte nach dem Gate noch lesbar sind", "",
          "Unabhängig davon, ob das Dokument lokal bleibt: so sähe der Text aus, wenn er die Mac verlässt "
          "(freigegebene Datei, oder Zitat in einer Antwort des lokalen Modells).", "",
          "| Kategorie | Werte | exakt/umformatiert lesbar | nur Namensteil | Recall |", "|---|---|---|---|---|"]
    tot, full, part = Counter(), Counter(), Counter()
    for r in res:
        tot.update(r["cats"])
        for l in r["leaks"]:
            (part if l["kind"] == "partial" else full)[l["category"]] += 1
    for c in sorted(tot):
        L.append(f"| {c} | {tot[c]} | {full[c]} | {part[c]} | {100 * (1 - full[c] / tot[c]):.1f} % |")
    T, F = sum(tot.values()), sum(full.values())
    L.append(f"| **alle** | {T} | {F} | {sum(part.values())} | **{100 * (1 - F / T):.1f} %** |")
    ex = defaultdict(list)
    for r in res:
        for l in r["leaks"]:
            if l["kind"] != "partial":
                ex[l["category"]].append(l["value"])
    if ex:
        L += ["", "Beispiele nicht geschwärzter Werte:", ""]
        for c, vs in sorted(ex.items()):
            L.append(f"- {c}: " + ", ".join(f"`{v}`" for v in vs[:8]))

    sc = rep["score"]
    L += ["", "## Kalibrierung der Lokal-Regel (Train → Test)", "",
          "| Regel | Split | verpasst sensibel | Fehlalarme |", "|---|---|---|---|"]
    for name in ("current", "fitted"):
        for split in ("train", "test"):
            s = sc[f"{name}_{split}"]
            L.append(f"| {'aktuell' if name == 'current' else 'kalibriert'} | {split} | "
                     f"{s['missed_sensitive']} / {s['sensitive']} | {s['false_local']} / {s['clean']} |")
    f = rep["rule_fitted"]
    L += ["", f"Kalibrierte Regel: starke Labels {f['strong']}, ab {f['min_spans']} Funden, Score-Schwelle {f['sens']}.", ""]
    return "\n".join(L)


if __name__ == "__main__":
    main()
