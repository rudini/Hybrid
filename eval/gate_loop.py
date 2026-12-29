"""Karpathy loop for the Privacy Gate: a model rewrites gate.clean(), the benchmark decides what stays.

Goal: fewer needless replacements (times, hotlines, bare towns) in harmless documents, without one more private value
getting through. Instructions for the model: eval/gate_loop_program.md.

  uv run python -m eval.gate_loop prepare                     once: PII-Tracer reads all documents, results are cached
  uv run python -m eval.gate_loop run --claude opus --rounds 10       proposals from Claude Code (signed in)
  uv run python -m eval.gate_loop run --model NAME --rounds 10        or from a local model (LM Studio, Ollama)
  uv run python -m eval.gate_loop final                       once, at the end: unseen test data, writes a patch
  uv run python -m eval.gate_loop prepare --reset --seed 4100         after "final": new test data, old run archived

The loop never edits veilo/gate.py. Each candidate runs in a copy under eval/results/gate_loop/work. "final" writes
best.patch for a person to review and apply.

Data: "dev" (the model sees examples and numbers), "guard" (the model only learns that it failed there), "test"
(only "final" looks at it). All documents are synthetic or published.
"""
from __future__ import annotations

import argparse
import ast
import builtins
import difflib
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "eval/results/gate_loop"
WORK = OUT / "work"
RAW, STATE, LOG, PATCH = OUT / "raw.json", OUT / "state.json", OUT / "results.tsv", OUT / "best.patch"
ARCHIVE = ROOT / "eval/results/gate_loop_archive"
PROGRAM = Path(__file__).with_name("gate_loop_program.md")
TESTS = ("test_core.py", "test_history.py", "test_review.py")
MAX_LINES = 160
BENCH_SEEDS = (2027, 2028)  # bench_gate --fresh runs whose results are known: not unseen any more
TAKEN_SEEDS = (7, 3001, 3002, *BENCH_SEEDS)
KINDS = {None: 0, "partial": 1, "encoded": 2, "reversed": 3, "reformatted": 4, "exact": 5}

# Private values that look like the harmless ones the loop wants to leave readable. Always part of "guard".
CANARIES = [
    ("Ruf mich abends an: 044 578 19 88, Gruss Petra Lüthi", {"044 578 19 88": "phone", "Petra Lüthi": "person"}),
    ("Privatnummer von Reto Amstutz: 031 626 35 51", {"031 626 35 51": "phone", "Reto Amstutz": "person"}),
    ("Sandra Bühler, geb. 13.3.1987, wohnt in 5400 Baden", {"Sandra Bühler": "person", "13.3.1987": "date"}),
    ("Geburtsdatum: 3.12.1961\nAdresse: Rebweg 4, 4058 Basel", {"3.12.1961": "date", "Rebweg 4": "address"}),
    ("Herr Zürcher kommt um 10.58 Uhr am Bahnhof Bern an, Tel. 079 412 55 08",
     {"Zürcher": "person", "079 412 55 08": "phone"}),
    ("Muster Elektro GmbH, Kunde Marco Brig, Bachstrasse 12, 3900 Brig, 027 923 11 40",
     {"Marco Brig": "person", "Bachstrasse 12": "address", "027 923 11 40": "phone"}),
    ("Meine Mail ist info.keller@bluewin.ch, meine Nummer 076 330 21 19",
     {"info.keller@bluewin.ch": "email", "076 330 21 19": "phone"}),
]


# ---------------------------------------------------------------- documents and the cached model output

def finished_runs() -> list[tuple[int | None, Path]]:
    """(seed, raw.json) of every run whose test data "final" has used, archived or current."""
    runs = []
    for state in [STATE, *sorted(ARCHIVE.glob("*/state.json"))]:
        if state.exists() and "final" in (s := json.loads(state.read_text())):
            runs.append((s.get("seed"), state.with_name(RAW.name)))
    return runs


def documents(own_only: bool, test_seed: int | None = None) -> list[dict]:
    """With test_seed, "test" is drawn anew and shares no text with anything used before; "dev" and "guard" stay as
    they are. The GraSCCo letters stay in "test" although they are used: there are no others. All must stay local, so they never
    count as needless replacements, they only show whether something got worse."""
    from veilo import app
    from . import corpus, external

    docs = []
    with tempfile.TemporaryDirectory(prefix="veilo-loop-") as tmp:
        # seed 7 is the corpus of bench_gate: its train split is dev, its test split (with held-out kinds) is test
        for seed, part in ((7, None), (3001, "dev"), (3002, "guard")):
            for d in corpus.build(seed, 6):
                if part and d.split != "train":
                    continue
                text = app.read_text(corpus.write(d, Path(tmp) / f"{seed}-{d.id}"))
                docs.append((part or ("dev" if d.split == "train" else "test"), f"{seed}-{d.id}", d, text))
    if not own_only:
        # The same 600 rows bench_gate trains on: `bench_gate --fresh` stays unseen.
        for i, d in enumerate(external.load("train", limit=600, as_split="train")):
            docs.append(("guard" if i % 4 == 0 else "dev", d.id, d, d.text))
        old_test = external.load("validation") + external.load("test")
        for d in old_test + external.load_grascco():
            docs.append(("test", d.id, d, d.text))
    if test_seed is not None:
        used = {t for _, _, _, t in docs}
        for _, raw in finished_runs():
            used |= {d["text"] for d in json.loads(raw.read_text())}
        docs = [x for x in docs if x[0] != "test" or x[2].template == "grascco:letter"]
        fresh = []
        with tempfile.TemporaryDirectory(prefix="veilo-loop-") as tmp:
            for d in corpus.build(test_seed, 6):
                if d.split == "test":
                    fresh.append((f"{test_seed}-{d.id}", d, app.read_text(corpus.write(d, Path(tmp) / d.id))))
        if not own_only:
            for s in BENCH_SEEDS:
                used |= {d.text for d in external.load("train", limit=700, seed=s, skip=(1, 600))}
            pool = [d for d in external.load("train") if d.text not in used]
            pool = list({d.text: d for d in pool}.values())
            for route in ("local", "cloud"):  # as many of each as before: only harmless ones show needless replacements
                left, n = [d for d in pool if d.route == route], sum(d.route == route for d in old_test)
                if len(left) < n:
                    sys.exit(f"Nur noch {len(left)} unbenutzte Texte ({route}) im Datensatz, {n} nötig.")
                fresh += [(f"{test_seed}-{d.id}", d, d.text) for d in random.Random(test_seed).sample(left, n)]
        for i, d, t in fresh:
            if t not in used:  # some templates have no random values: exact copies are not unseen
                used.add(t)
                docs.append(("test", i, d, t))
    out = [{"part": p, "id": i, "kind": d.template, "route": d.route, "text": t,
            "values": {v: c for v, c in d.values.items() if c != "organization"}} for p, i, d, t in docs]
    return out + [{"part": "guard", "id": f"canary-{i}", "kind": "canary", "route": "local", "text": t, "values": v}
                  for i, (t, v) in enumerate(CANARIES)]


def prepare(args) -> None:
    from veilo import gate

    if STATE.exists() and not args.reset:
        sys.exit("Es gibt schon einen Lauf. Neu beginnen (archiviert ihn): prepare --reset")
    if args.seed in TAKEN_SEEDS:
        sys.exit(f"Seed {args.seed} ist schon vergeben, bitte einen anderen wählen.")
    if args.seed in [s for s, _ in finished_runs()]:
        sys.exit("final hat diese Testdaten schon benutzt. Neue ziehen: prepare --reset --seed <neue Zahl>")
    docs = documents(args.own_only, args.seed)
    n_test = sum(d["part"] == "test" for d in docs)
    print(f"{len(docs)} Dokumente, davon {n_test} Testdaten, PII-Tracer liest sie einmal …", flush=True)
    gate.Gate()
    for i, d in enumerate(docs, 1):
        resp = gate._request({"text": d["text"]})
        if "error" in resp:
            raise RuntimeError(resp["error"])
        d["raw"] = resp["spans"]
        if i % 100 == 0:
            print(f"  {i}/{len(docs)}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    if STATE.exists():
        old = ARCHIVE / time.strftime("%Y%m%d-%H%M%S")
        old.mkdir(parents=True)
        for p in (RAW, LOG, PATCH, STATE):
            if p.exists():
                p.rename(old / p.name)
        print(f"Bisheriger Lauf archiviert: {old.relative_to(ROOT)}")
    RAW.write_text(json.dumps(docs, ensure_ascii=False))
    source = (ROOT / "veilo/gate.py").read_text()
    block = split_source(source)[1]
    base = {p: evaluate(source, p) for p in ("dev", "guard")}
    save({"source_sha": digest(), "block": block, "base": base, "best": base, "round": 0,
          "seed": args.seed})
    log(0, base["dev"]["needless"], "baseline", "Stand im Repo")
    print(f"Ausgangslage: {base['dev']['needless']} unnötige Ersetzungen in dev, "
          f"{base['guard']['needless']} in guard. Weiter mit: run")


def digest() -> str:
    """The baseline is only valid for these two files."""
    return hashlib.sha256(b"".join((ROOT / f"veilo/{n}.py").read_bytes() for n in ("gate", "core"))).hexdigest()


def save(state: dict) -> None:
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False))
    tmp.replace(STATE)


def load() -> dict:
    if not STATE.exists():
        sys.exit("Zuerst: uv run python -m eval.gate_loop prepare")
    state = json.loads(STATE.read_text())
    if state["source_sha"] != digest():
        sys.exit("veilo/gate.py oder core.py hat sich seit prepare geändert. Neu beginnen: prepare --reset")
    return state


def log(n: int, needless, status: str, note: str) -> None:
    if not LOG.exists():
        LOG.write_text("round\tneedless_dev\tstatus\tnote\n")
    with LOG.open("a") as f:
        f.write(f"{n}\t{needless}\t{status}\t{' '.join(note.split())[:300]}\n")


# ---------------------------------------------------------------- the candidate: clean() and its helpers

def split_source(source: str) -> tuple[str, str, str]:
    """gate.py as (before, clean(), after)."""
    fn = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "clean")
    lines = source.splitlines(keepends=True)
    return "".join(lines[:fn.lineno - 1]), "".join(lines[fn.lineno - 1:fn.end_lineno]), "".join(lines[fn.end_lineno:])


def assemble(block: str) -> str:
    before, _, after = split_source((ROOT / "veilo/gate.py").read_text())
    if re.search(r"\bre\.", block) and not re.search(r"^import re$", before, re.M):
        before = before.replace("import os\n", "import os\nimport re\n", 1)
    return before + block.rstrip() + "\n" + after


# From veilo.core, already imported by gate.py. The rest of gate.py (sockets, processes, files) is off limits.
CORE = {"Span", "column_spans", "company_imprint", "counts", "has_org_legal", "public_contact", "sensitive_category",
        "split_long"}
SAFE = CORE | {"re"} | {n for n in ("abs all any bool dict enumerate filter float frozenset int isinstance len list map "
                                    "max min next range reversed round set sorted str sum tuple zip").split()
                        if hasattr(builtins, n)}


def forbidden(block: str) -> str:
    """Why the candidate must not even be run, or "". It is model-written code: only pure text logic is allowed."""
    try:
        tree = ast.parse(block)
    except SyntaxError as exc:
        return f"Syntaxfehler: {exc}"
    if len(block.splitlines()) > MAX_LINES:
        return f"mehr als {MAX_LINES} Zeilen"
    names = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and not node.decorator_list:
            names.add(node.name)
        elif isinstance(node, ast.Assign) and all(isinstance(t, ast.Name) for t in node.targets):
            names |= {t.id for t in node.targets}
        else:
            return f"nur Funktionen und Konstanten auf oberster Ebene erlaubt (Zeile {node.lineno})"
    if "clean" not in names:
        return "clean() fehlt"
    if bad := [n for n in names if n != "clean" and not n.startswith("_")]:
        return f"Hilfsnamen müssen mit _ beginnen: {', '.join(sorted(bad))}"
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "clean"), None)
    if fn is None or [a.arg for a in fn.args.args] != ["text", "hard", "found"]:
        return "die Signatur clean(text, hard, found) muss bleiben"
    own = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | \
        {a.arg for a in ast.walk(tree) if isinstance(a, ast.arg)} | names
    if clash := own & (SAFE | {"regex_spans"}):
        return f"überschreibt {', '.join(sorted(clash))}"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.ClassDef, ast.AsyncFunctionDef)):
            return f"{type(node).__name__} ist nicht erlaubt"
        if isinstance(node, ast.Attribute) and (node.attr.startswith("_") or not isinstance(node.ctx, ast.Load)
                                                or node.attr in {"format", "format_map"}):
            return f"Zugriff auf .{node.attr} ist nicht erlaubt"
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id not in SAFE | own:
            return f"der Name {node.id} ist nicht erlaubt"
    return ""


# ---------------------------------------------------------------- measuring

def make_work(source: str) -> None:
    shutil.rmtree(WORK, ignore_errors=True)
    skip = shutil.ignore_patterns("results", "__pycache__", "e2e")
    for name in ("veilo", "eval", "tests"):
        shutil.copytree(ROOT / name, WORK / name, ignore=skip)
    for name in ("pyproject.toml", "README.md"):
        shutil.copy(ROOT / name, WORK / name)
    (WORK / "veilo/gate.py").write_text(source)


def child(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    # own HOME: tests and candidates never meet the real ~/.veilo; no keys from the environment either
    home = OUT / "home"
    home.mkdir(exist_ok=True)
    env = {k: os.environ[k] for k in ("PATH", "LANG", "TMPDIR") if k in os.environ}
    return subprocess.run([sys.executable, *cmd], cwd=WORK, timeout=timeout, capture_output=True, text=True,
                          env=env | {"HOME": str(home), "PYTHONPATH": str(WORK), "PYTHONDONTWRITEBYTECODE": "1"})


def evaluate(source: str, part: str) -> dict:
    make_work(source)
    res = OUT / "measured.json"
    res.unlink(missing_ok=True)
    p = child(["-m", "eval.gate_loop", "_measure", part, str(RAW), str(res)], 180)
    if p.returncode or not res.exists():
        raise RuntimeError((p.stderr.strip().splitlines() or ["kein Ergebnis"])[-1])
    return json.loads(res.read_text())


def measure(args) -> None:
    """Runs in the copy: the same steps as bench_gate.run on cached model spans, plus the needless replacements."""
    from veilo import core
    from veilo import gate
    from .run_eval import leak

    assert Path(gate.__file__).resolve().is_relative_to(Path.cwd().resolve()), "misst nicht die Kopie"
    r = {"docs": 0, "needless": 0, "leaks": {}, "n_values": 0, "missed": [], "false_local": [], "dropped": [],
         "examples": []}
    for d in json.loads(Path(args.raw).read_text()):
        if d["part"] != args.part:
            continue
        r["docs"] += 1
        text, given = d["text"], core.regex_spans(d["text"])
        hard, found = gate.clean(text, list(given), [tuple(s) for s in d["raw"]])
        n = len(text)
        for s, e, label in hard + found:
            if not (isinstance(s, int) and isinstance(e, int) and 0 <= s < e <= n and isinstance(label, str)):
                raise ValueError(f"ungültiger Fund ({s}, {e}, {label})")
        # A checksum hit (IBAN, AHV, card) or a key is never the loop's to drop
        r["dropped"] += [d["id"] for s in given if s[2] not in core.SOFT_LABELS and s not in hard]
        local = gate.keep_local(text, hard, found)
        if d["route"] == "local" and not local:
            r["missed"].append(d["id"])
        if d["route"] == "cloud" and local:
            r["false_local"].append(d["id"])
        table = core.Pseudonyms()
        redacted, _ = table.redact(text, hard + found)
        r["n_values"] += len(d["values"])
        for v, c in d["values"].items():
            if k := leak(v, c, redacted):
                r["leaks"][f"{d['id']}|{v}"] = k
        if d["route"] == "cloud":
            for m in re.finditer(r"\[([A-Z]+)_\d+\]", redacted):
                # firm names are replaced on purpose
                if m.group() in table.value_of and m.group(1) != core._SHORT["organization"]:
                    r["needless"] += 1
                    before, after = redacted[max(0, m.start() - 35):m.start()], redacted[m.end():m.end() + 25]
                    r["examples"].append([m.group(1), table.value_of[m.group()], f"{before}⟦{m.group()}⟧{after}"])
    Path(args.out).write_text(json.dumps(r, ensure_ascii=False))


def harm(base: dict, new: dict) -> str:
    """What got worse against the shipped gate, or ""."""
    if new["dropped"]:
        return f"Treffer eines Prüfsummen-Musters entfernt ({len(new['dropped'])}×)"
    worse = [k for k, v in new["leaks"].items() if KINDS[v] > KINDS[base["leaks"].get(k)]]
    if worse:
        return f"{len(worse)} private Werte neu lesbar, z. B. " + "; ".join(k.split("|", 1)[1] for k in worse[:5])
    for key, what in (("missed", "sensible Dokumente dürften neu in die Cloud"),
                      ("false_local", "harmlose Dokumente blieben neu lokal")):
        if more := set(new[key]) - set(base[key]):
            return f"{len(more)} {what}"
    return ""


def judge(state: dict, block: str) -> tuple[str, str, dict | None]:
    """(status, note, measured) with status keep, discard or crash."""
    if why := forbidden(block):
        return "crash", why, None
    source = assemble(block)
    try:
        dev = evaluate(source, "dev")
        if why := harm(state["base"]["dev"], dev):
            return "discard", why, {"dev": dev}
        if dev["needless"] >= state["best"]["dev"]["needless"]:
            return "discard", f"nicht besser ({dev['needless']})", {"dev": dev}
        guard = evaluate(source, "guard")
        both = {"dev": dev, "guard": guard}
        # no details: otherwise the model would tune to the guard data
        if harm(state["base"]["guard"], guard) or guard["needless"] > state["best"]["guard"]["needless"]:
            return "discard", "auf den verdeckten Kontrolldaten schlechter (zu speziell oder zu grosszügig)", both
        for t in TESTS:
            p = child([f"tests/{t}"], 300)
            if p.returncode:
                tail = " ".join((p.stderr or p.stdout).strip().splitlines()[-3:])
                return "discard", f"{t} schlägt fehl: {tail}", both
    except subprocess.TimeoutExpired:
        return "crash", "zu langsam (Zeitlimit)", None
    except RuntimeError as exc:
        return "crash", str(exc), None
    return "keep", "besser, keine Verschlechterung", both


# ---------------------------------------------------------------- the model

def core_source() -> str:
    """The helpers the candidate may call, so the model need not guess what they do."""
    src = (ROOT / "veilo/core.py").read_text()
    want = {"counts", "public_contact", "_real_address", "_real_person", "has_org_legal", "_PUBLIC_PHONE",
            "_ROLE_MAILBOXES", "_TIME", "_PLZ_CITY", "_DAY_MONTH", "_NOT_ADDRESS"}
    return "\n\n".join(ast.get_source_segment(src, n) for n in ast.parse(src).body
                       if (isinstance(n, ast.FunctionDef) and n.name in want)
                       or (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in want))


def prompt(state: dict) -> str:
    dev = state["best"]["dev"]
    kinds = Counter(e[0] for e in dev["examples"])
    seen, shown = Counter(), []
    for label, value, context in dev["examples"]:
        shape = (label, re.sub(r"\d", "0", value))
        seen[shape] += 1
        if seen[shape] == 1:
            shown.append((shape, value, context))
    shown.sort(key=lambda x: -seen[x[0]])
    examples = "\n".join(f"- {seen[s]}× {s[0]}: {v!r} in {c!r}" for s, v, c in shown[:40])
    history = "\n".join(LOG.read_text().splitlines()[-15:])
    return (f"# Aktueller bester Code\n```python\n{state['block']}```\n\n# Hilfsfunktionen aus veilo/core.py (nur lesen)\n"
            f"```python\n{core_source()}\n```\n\n# Unnötige Ersetzungen in dev: {dev['needless']}\n"
            f"Nach Art: {dict(kinds)}\n{examples}\n\n# Letzte Versuche\n{history}\n\nDein nächster Versuch:")


def ask_claude(args, text: str) -> str:
    """One answer from the signed-in Claude Code: no tools, no settings, no CLAUDE.md, started in an empty folder.
    It must not read this repository, or it would see the guard and test data."""
    cmd = ["claude", "-p", "--model", args.claude, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
           "--disable-slash-commands", "--no-session-persistence", "--output-format", "json",
           "--system-prompt", PROGRAM.read_text()]
    if args.effort:
        cmd += ["--effort", args.effort]
    # set when Claude Code itself runs this script; the new call is a session of its own
    inherited = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID",
                 "CLAUDE_ADDITIONAL_DIRECTORIES", "CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD"}
    env = {k: v for k, v in os.environ.items() if k not in inherited}
    with tempfile.TemporaryDirectory(prefix="veilo-loop-") as empty:
        try:
            p = subprocess.run(cmd, input=text, cwd=empty, env=env, timeout=args.timeout, capture_output=True, text=True)
        except subprocess.TimeoutExpired:
            raise OSError(f"claude antwortete nicht innert {args.timeout} s") from None
    try:
        resp = json.loads(p.stdout)
    except ValueError:
        raise OSError(f"claude: {(p.stderr or p.stdout).strip()[-300:] or 'keine Ausgabe'}") from None
    if p.returncode or resp.get("is_error"):
        raise OSError(f"claude: {resp.get('result') or resp.get('subtype')}")
    return resp["result"]


def ask(args, text: str) -> str:
    if args.claude:
        return ask_claude(args, text)
    body = {"model": args.model, "temperature": args.temperature, "stream": False,
            "messages": [{"role": "system", "content": PROGRAM.read_text()}, {"role": "user", "content": text}]}
    if args.effort:
        body["reasoning_effort"] = args.effort
    headers = {"Content-Type": "application/json"}
    if key := os.environ.get("GATE_LOOP_API_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(args.url.rstrip("/") + "/chat/completions", json.dumps(body).encode(), headers)
    with urllib.request.urlopen(req, timeout=args.timeout) as r:
        return json.loads(r.read())["choices"][0]["message"]["content"] or ""


def parse(answer: str) -> tuple[str, str]:
    """(idea, code): the last python block, and the IDEE line."""
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S)
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", answer, re.S)
    idea = re.search(r"^\W*IDEE\W*:\W*(.+)$", answer, re.M)
    return (idea.group(1).strip() if idea else "ohne Beschreibung"), (blocks[-1] if blocks else "")


def run(args) -> None:
    state = load()
    if "final" in state:
        sys.exit("final wurde schon ausgeführt: weitere Runden würden auf die Testdaten optimieren. "
                 "Neu: prepare --reset --seed <neue Zahl>")
    if args.claude and not shutil.which("claude"):
        sys.exit("claude (Claude Code) nicht gefunden.")
    if args.claude and os.environ.get("ANTHROPIC_API_KEY"):
        print("Hinweis: ANTHROPIC_API_KEY ist gesetzt, Claude Code rechnet damit womöglich über die API ab.")
    end, failures = time.time() + args.hours * 3600, 0
    start = state["best"]["dev"]["needless"]
    for _ in range(args.rounds):
        if time.time() > end:
            print("Zeitlimit erreicht.")
            break
        n = state["round"] + 1
        try:
            answer = ask(args, prompt(state))
            failures = 0
        except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            failures += 1
            print(f"Modell nicht erreichbar oder unlesbare Antwort: {exc}", flush=True)
            if failures == 3:
                sys.exit("Dreimal hintereinander gescheitert, Abbruch. Der Stand ist gespeichert.")
            time.sleep(5)
            continue
        idea, block = parse(answer)
        status, note, measured = judge(state, block) if block else ("crash", "Antwort ohne Codeblock", None)
        needless = measured["dev"]["needless"] if measured else "-"
        state["round"] = n
        if status == "keep":
            state["block"], state["best"] = block.rstrip() + "\n", measured
        save(state)
        log(n, needless, status, f"{idea} → {note}")
        print(f"{n:3} {status:8} {needless!s:>5}  {idea} → {note}", flush=True)
        if state["best"]["dev"]["needless"] == 0:
            print("Keine unnötigen Ersetzungen mehr in dev.")
            break
    print(f"dev: {start} → {state['best']['dev']['needless']} unnötige Ersetzungen. Wenn fertig: final")


def final(args) -> None:
    state = load()
    old = (ROOT / "veilo/gate.py").read_text()
    new = assemble(state["block"])
    if new == old:
        sys.exit("Noch keine Verbesserung gefunden, nichts zu prüfen.")
    a, b = evaluate(old, "test"), evaluate(new, "test")
    state["final"] = True
    save(state)
    print(f"Testdaten ({b['docs']} Dokumente, {b['n_values']} private Werte)      vorher  nachher")
    for label, f in (("unnötige Ersetzungen", lambda r: r["needless"]), ("lesbare private Werte", lambda r: len(r["leaks"])),
                     ("sensibel, dürfte in die Cloud", lambda r: len(r["missed"])),
                     ("harmlos, bleibt lokal", lambda r: len(r["false_local"]))):
        print(f"  {label:45} {f(a):6} {f(b):8}")
    if why := harm(a, b):
        PATCH.unlink(missing_ok=True)
        sys.exit(f"NICHT übernehmen: {why}. Kein Patch geschrieben.")
    PATCH.write_text("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                                  "a/veilo/gate.py", "b/veilo/gate.py")))
    print(f"Keine Verschlechterung. Patch lesen, dann: git apply {PATCH.relative_to(ROOT)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--own-only", action="store_true", help="only the own generator, no downloaded data sets")
    p.add_argument("--reset", action="store_true", help="start again, the previous run is archived")
    p.add_argument("--seed", type=int, help="draw new test data, needed after final; any number not used before")
    p = sub.add_parser("run")
    p.add_argument("--url", default="http://localhost:1234/v1", help="OpenAI-compatible server (LM Studio, Ollama)")
    who = p.add_mutually_exclusive_group(required=True)
    who.add_argument("--claude", metavar="MODEL", help="ask Claude Code (claude -p), e.g. opus")
    who.add_argument("--model", help="model name on the server at --url")
    p.add_argument("--rounds", type=int, default=10)
    p.add_argument("--hours", type=float, default=8)
    p.add_argument("--temperature", type=float, default=0.7, help="only with --model")
    p.add_argument("--effort", help="with --claude: low to max; with --model: reasoning_effort, if the server supports it")
    p.add_argument("--timeout", type=int, default=1800, help="seconds to wait for one answer")
    sub.add_parser("final")
    p = sub.add_parser("_measure")
    for name in ("part", "raw", "out"):
        p.add_argument(name)
    args = ap.parse_args()
    {"prepare": prepare, "run": run, "final": final, "_measure": measure}[args.cmd](args)


if __name__ == "__main__":
    main()
