"""review_outgoing: the user sees each text before it goes to the cloud and sends it, replaces more in it, or keeps it back."""
import json
import tempfile
import threading
from pathlib import Path

from veilo import app, history, runner

app.missing_cloud_cli = lambda cfg: ""  # the cloud is a stand-in here: no real CLI needed

history.HISTORY_DIR = Path(tempfile.mkdtemp()) / "conversations"  # never the user's real history
app.AUDIT_PATH = Path(tempfile.mkdtemp()) / "audit.jsonl"


class FakeGate:
    """Finds "Roger Rudin" only; "Projekt Adler" is what the user has to catch themselves."""
    def scan(self, text):
        i = text.find("Roger Rudin")
        return ([(i, i + 11, "private_person")] if i >= 0 else []), False


def audit_tools() -> list[str]:
    if not app.AUDIT_PATH.exists():
        return []
    return [json.loads(line)["tool"] for line in app.AUDIT_PATH.read_text().splitlines() if line.strip()]


root = Path(tempfile.mkdtemp()).resolve()
(root / "notiz.txt").write_text("Roger Rudin leitet Projekt Adler.\nBudget: offen.")
cfg = {"cloud": "claude", "cloud_model": "", "local_url": "http://localhost:1234/v1", "local_model": "m",
       "always_local": [], "upload_anyway": [], "review_outgoing": True}

# --- Session: the hook decides, and the audit log only lists what really left ---------------------------------------
session = app.Session(cfg, [root], FakeGate())
session.fetch_lock = Path(tempfile.mkdtemp()) / "nofetch"
seen = []
session.review_hook = lambda item: seen.append(item) or {"action": "send", "extra": ["projekt   adler"]}
out = session.read_file("notiz.txt")
assert seen and seen[0]["label"] == "Text aus notiz.txt" and "[PERSON_1]" in seen[0]["text"], seen
assert seen[0]["values"] == {"[PERSON_1]": "Roger Rudin"}, "the UI shows the real value behind each placeholder"
assert "Projekt Adler" not in out and "Roger Rudin" not in out and "[PII_" in out, out
assert session.outbox[-1]["text"] == out and session.outbox[-1]["replaced"] == 2, session.outbox
assert audit_tools() == ["read_file"] and session.fetch_lock.exists()
# marked once, replaced for the rest of the conversation, also where nobody marks it again
again = session.redact_prompt("Was macht projekt adler?")
assert "adler" not in again.casefold() and "[PII_" in again, again

# placeholders already in the text are never replaced again, whole or in part; other hits of the term still are
tok = app.Session(cfg, [root], FakeGate())
tok.fetch_lock = Path(tempfile.mkdtemp()) / "nofetch"
tok.review_hook = lambda item: {"action": "send", "extra": ["[PERSON_1]", "PERSON", "PERSON_1] leitet", "Rudin"]}
out = tok.read_file("notiz.txt")
assert out.startswith("[PERSON_1] leitet Projekt Adler."), out
assert tok.outbox[-1]["replaced"] == 1, tok.outbox
mixed = app.Session(cfg, [root], FakeGate())
mixed.pseudo.redact("Adler", [(0, 5, "other_pii")])  # some placeholder exists, then the term occurs in plain text too
text, k = mixed._mark_extra("[PII_1] und person", ["person"])
assert k == 1 and text.startswith("[PII_1] und [PII_"), text

# keep it back: the cloud gets a refusal, nothing is logged as sent, web pages stay open
withheld = app.Session(cfg, [root], FakeGate())
withheld.fetch_lock = Path(tempfile.mkdtemp()) / "nofetch"
withheld.review_hook = lambda item: {"action": "withhold"}
before = len(audit_tools())
assert withheld.read_file("notiz.txt") == app.WITHHELD_BY_USER
assert withheld.list_files() == app.WITHHELD_BY_USER
assert audit_tools()[before:] == ["withheld_by_user", "withheld_by_user"], audit_tools()
assert withheld.outbox == [] and not withheld.fetch_lock.exists()
try:
    withheld.redact_prompt("Frage zu Roger Rudin")
    raise AssertionError("a question kept back must not go out")
except app.NotReleased:
    pass
assert withheld.redact_recap(["User: Roger Rudin?"]) == "", "without approval the earlier turns stay here"

# no answer at all (hook returns nothing) also keeps it back
silent = app.Session(cfg, [root], FakeGate())
silent.review_hook = lambda item: None
assert silent.read_file("notiz.txt") == app.WITHHELD_BY_USER

# switched off, or no UI that can ask: texts go out as before, the hook is never called
off = app.Session(cfg | {"review_outgoing": False}, [root], FakeGate())
off.review_hook = lambda item: (_ for _ in ()).throw(AssertionError("asked although review_outgoing is off"))
assert "[PERSON_1]" in off.read_file("notiz.txt")
assert "[PERSON_1]" in app.Session(cfg, [root], FakeGate()).read_file("notiz.txt")

# tool lists and skills are no user data: never asked about
quiet = app.Session(cfg, [root], FakeGate())
quiet.review_hook = lambda item: (_ for _ in ()).throw(AssertionError("asked about a tool list"))
assert quiet.release_external('{"notes": []}', "MCP-Toolliste", False) == '{"notes": []}'


# --- Runner: "review" events on the queue, answers from the UI ------------------------------------------------------
def run_turn(sr, prompt, on_review):
    """Run one turn and answer each review with on_review(event) -> answer dict or a callable; returns all events."""
    q = sr.start_turn(prompt, "conv-" + prompt[:8])
    assert q is not None
    events = []
    while (ev := q.get(timeout=30)) is not None:
        events.append(ev)
        if ev["type"] == "review":
            answer = on_review(ev)
            if callable(answer):
                answer()
            else:
                assert sr.answer_review(ev["id"], answer)
                assert not sr.answer_review(ev["id"], answer), "an answered review is closed"
    return events


orig_cloud_cmd = app.cloud_command
try:
    with tempfile.TemporaryDirectory() as wd:
        session = app.Session(cfg, [root], FakeGate())
        sr = runner.SessionRunner(cfg, session, FakeGate(), "http://127.0.0.1:9/mcp", wd)
        sr.review_ui = True
        got = {}

        def cloud_reads_file(c, prompt, url, workdir, sid, first, lock=None):
            got["prompt"], got["file"] = prompt, session.read_file("notiz.txt")
            return ["sh", "-c", "printf 'fertig'"]

        app.cloud_command = cloud_reads_file
        with sr:
            assert session.review_hook == sr._review
            # 1) send the question, replace "Adler" in the file, then the answer comes
            answers = iter([{"action": "send"}, {"action": "send", "extra": ["Adler"]}])
            events = run_turn(sr, "Wer leitet Adler-Projekt?", lambda ev: next(answers))
            reviews = [e for e in events if e["type"] == "review"]
            assert [e["label"] for e in reviews] == ["Ihre Frage", "Text aus notiz.txt"], reviews
            assert "Adler" not in got["file"] and "[PII_" in got["file"], got
            assert any(e["type"] == "text" and e["text"] == "fertig" for e in events)
            outbox = next(e for e in events if e["type"] == "outbox")["items"]
            assert [o["label"] for o in outbox] == ["Ihre Frage", "Text aus notiz.txt"] and "Adler" not in outbox[1]["text"]

            # 2) keep the question back: the cloud never starts
            got.clear()
            events = run_turn(sr, "Noch eine Frage", lambda ev: {"action": "withhold"})
            assert any(e["type"] == "withheld" for e in events) and not got, events
            assert next(e for e in events if e["type"] == "outbox")["items"] == []

            # 3) stop while a text waits: kept back, the page is told
            events = run_turn(sr, "Stopp-Frage", lambda ev: {"action": "send"} if ev["label"] == "Ihre Frage" else sr.stop)
            assert got["file"] == app.WITHHELD_BY_USER, got
            assert any(e["type"] == "review_done" for e in events), events

            # 4) "don't ask again in this conversation": the next texts of it go out without a question
            asked = []
            q = sr.start_turn("Frage A", "conv-same")
            while (ev := q.get(timeout=30)) is not None:
                if ev["type"] == "review":
                    asked.append(ev["label"])
                    sr.answer_review(ev["id"], {"action": "send", "stop_asking": True})
            q = sr.start_turn("Frage B", "conv-same")
            while (ev := q.get(timeout=30)) is not None:
                assert ev["type"] != "review", "asked again although the user said not to"
            assert asked == ["Ihre Frage"], asked
            assert "[PERSON_1]" in got["file"]
        assert session.review_hook is None, "uninstall_hooks takes the hook away"

        # 5) a frontend that cannot ask: no hook, texts go out as before, and the user is told
        tsession = app.Session(cfg, [root], FakeGate())
        tsr = runner.SessionRunner(cfg, tsession, FakeGate(), "http://127.0.0.1:9/mcp", wd)
        session = tsession
        with tsr:
            assert tsession.review_hook is None
            events = run_turn(tsr, "Andere Frage", lambda ev: (_ for _ in ()).throw(AssertionError("asked without a UI")))
            assert any(e["type"] == "log" and "kann nicht nachfragen" in e["msg"] for e in events), events
finally:
    app.cloud_command = orig_cloud_cmd

# --- Terminal: the same question as a panel; the user types s / e / n / a / v --------------------------------------
from io import StringIO

from rich.console import Console

from veilo import core, tui, ui

orig_cloud_cmd, orig_cfg_path = app.cloud_command, core.CONFIG_PATH
core.CONFIG_PATH = Path(tempfile.mkdtemp()) / "config.toml"  # "always replace" writes the config: never the user's
try:
    with tempfile.TemporaryDirectory() as wd:
        tcfg = {**core.DEFAULTS, **cfg}
        tsession = app.Session(tcfg, [root], FakeGate())
        out_buf = StringIO()
        t = tui.TuiApp(tcfg, tsession, FakeGate(), "http://127.0.0.1:9/mcp", wd,
                       console=Console(file=out_buf, width=110, force_terminal=False, color_system=None))
        assert t.runner.review_ui is True
        got = {}

        def tui_cloud(c, prompt, url, workdir, sid, first, lock=None):
            got["prompt"], got["file"] = prompt, tsession.read_file("notiz.txt")
            return ["sh", "-c", "printf 'fertig'"]

        app.cloud_command = tui_cloud
        script = []
        t._ask = lambda prompt: script.pop(0)
        with t.runner:
            assert tsession.review_hook == t.runner._review
            # the question: a typo first, then send; the file: show all, a passage that is not there, a placeholder,
            # part of a placeholder, then "Projekt Adler" (always replace), then send
            script[:] = ["x", "s", "v", "e", "Gibt es nicht", "e", "[PERSON_1]", "e", "PERSON_1] leitet", "e", "projekt  adler", "j", "s"]
            t.run_turn("Wer leitet das Projekt?")
            shown = out_buf.getvalue()
            assert not script, script
            assert "Freigeben, was an die Online-KI geht?" in shown and "Ihre Frage" in shown, shown
            assert "[PERSON_1] = Roger Rudin" in shown and "steht nicht im Text" in shown and shown.count("Platzhalter lassen sich nicht nochmals ersetzen") == 2
            assert "Gesendet, 1 zusätzlich ersetzt: Text aus notiz.txt" in shown, shown
            assert "Adler" not in got["file"] and "[PII_" in got["file"], got
            assert "projekt adler" in [x.casefold() for x in tcfg["private_terms"]], tcfg["private_terms"]
            assert "projekt adler" in core.CONFIG_PATH.read_text().casefold(), "saved for later conversations"

            # keep the question back: the cloud never starts
            got.clear()
            out_buf.truncate(0); out_buf.seek(0)
            script[:] = ["n"]
            t.run_turn("Zweite Frage")
            assert not got and "Sie haben Ihre Frage zurückgehalten" in out_buf.getvalue(), out_buf.getvalue()

            # Ctrl+C at the question counts as "no": nothing goes out
            def interrupt(_prompt):
                raise KeyboardInterrupt
            t._ask = interrupt
            t.run_turn("Dritte Frage")
            assert not got

            # "a": send, and don't ask again in this conversation
            script[:] = ["a"]
            t._ask = lambda prompt: script.pop(0)
            t.run_turn("Vierte Frage")
            assert got and "[PERSON_1]" in got["file"] and not script, (got, script)

            # /review switches it off and on (and --save writes it)
            assert t.handle_command("/review off") is True and tcfg["review_outgoing"] is False
            assert t.handle_command("/review on --save") is True and tcfg["review_outgoing"] is True
            assert "review_outgoing = true" in core.CONFIG_PATH.read_text()
            out_buf.truncate(0); out_buf.seek(0)
            t.handle_command("/status")
            assert "Freigabe vor dem Senden" in out_buf.getvalue()
        assert tsession.review_hook is None

    # French and Italian: the same panel, prompt and answers in the user's language; the keys stay s / e / n / a / v
    for code, words in (("fr", ("Valider ce qui part vers l’IA en ligne ?", "Votre question", "Veuillez saisir s, e, n, a ou v.",
                                "Envoyé : Votre question", "Envoyé, 1 remplacé(s) en plus : Texte de notiz.txt",
                                "ne figure pas dans le texte", "Marqueurs")),
                        ("it", ("Approvare ciò che va all’IA online?", "La sua domanda", "Digiti s, e, n, a o v.",
                                "Inviato: La sua domanda", "Inviato, 1 sostituiti in aggiunta: Testo da notiz.txt",
                                "non è nel testo", "Segnaposto"))):
        with tempfile.TemporaryDirectory() as wd:
            lcfg = {**core.DEFAULTS, **cfg, "language": code, "private_terms": []}
            lsession = app.Session(lcfg, [root], FakeGate())
            lbuf = StringIO()
            lt = tui.TuiApp(lcfg, lsession, FakeGate(), "http://127.0.0.1:9/mcp", wd,
                            console=Console(file=lbuf, width=140, force_terminal=False, color_system=None))
            lgot = {}

            def lang_cloud(c, prompt, url, workdir, sid, first, lock=None, _s=lsession, _g=lgot):
                _g["file"] = _s.read_file("notiz.txt")
                return ["sh", "-c", "printf 'fertig'"]

            app.cloud_command = lang_cloud
            # question: a typo, then send; file: a missing passage, then "Projekt Adler" with "always" = the language's yes
            yes = {"fr": "oui", "it": "sì"}[code]
            lscript = ["?", "s", "e", "Gibt es nicht", "e", "projekt adler", yes, "s"]
            prompts: list[str] = []
            lt._ask = lambda prompt, _q=lscript: prompts.append(prompt) or _q.pop(0)
            with lt.runner:
                lt.run_turn("Wer leitet das Projekt?")
            shown = lbuf.getvalue()
            assert not lscript, (code, lscript)
            for w in words:
                assert w in shown, (code, w, shown)
            assert "Adler" not in lgot["file"], lgot
            assert prompts[0] == tui.i18n.tr(code, "review_prompt"), prompts
            assert {"fr": "[bold]s[/] envoyer", "it": "[bold]s[/] invia"}[code] in prompts[0], prompts
            assert {"fr": "[o/N]", "it": "[s/N]"}[code] in prompts[-2], prompts  # "always replace?" in the language
            assert "projekt adler" in [x.casefold() for x in lcfg["private_terms"]], (code, lcfg["private_terms"])
finally:
    app.cloud_command, core.CONFIG_PATH = orig_cloud_cmd, orig_cfg_path

# a review nobody answers ends after the timeout and counts as kept back
with tempfile.TemporaryDirectory() as wd:
    s2 = app.Session(cfg, [root], FakeGate())
    sr2 = runner.SessionRunner(cfg, s2, FakeGate(), "http://127.0.0.1:9/mcp", wd)
    sr2.review_ui = True
    old_timeout, runner.REVIEW_TIMEOUT_S = runner.REVIEW_TIMEOUT_S, 0.2
    try:
        import queue
        sr2._sink["q"] = qq = queue.Queue()
        assert sr2._review({"label": "x", "text": "t"}) == {"action": "withhold"}
        assert [e["type"] for e in list(qq.queue)] == ["review", "review_done"]
    finally:
        runner.REVIEW_TIMEOUT_S = old_timeout

# the cloud program is not installed: nobody is asked to approve, and nothing counts or is logged as sent
import queue

orig_missing, orig_cfg_path = app.missing_cloud_cli, core.CONFIG_PATH
core.CONFIG_PATH = Path(tempfile.mkdtemp()) / "config.toml"
app.missing_cloud_cli = lambda cfg: "claude"
try:
    with tempfile.TemporaryDirectory() as wd:
        s3 = app.Session(cfg, [root], FakeGate())
        sr3 = runner.SessionRunner(cfg, s3, FakeGate(), "http://127.0.0.1:9/mcp", wd)
        sr3.review_ui = True
        before = audit_tools()
        with sr3:
            events = run_turn(sr3, "Frage zu Roger Rudin", lambda ev: (_ for _ in ()).throw(AssertionError("asked")))
        assert any(e["type"] == "error" and "claude ist auf diesem Mac nicht installiert" in e["msg"] for e in events), events
        assert [e["items"] for e in events if e["type"] == "outbox"] == [[]] and audit_tools() == before, events
        assert not any(e["type"] == "privacy" for e in events), events

        # the terminal says so in the user's language, with no German server text left
        ecfg = {**core.DEFAULTS, **cfg, "language": "en"}
        ebuf = StringIO()
        et = tui.TuiApp(ecfg, app.Session(ecfg, [root], FakeGate()), FakeGate(), "http://127.0.0.1:9/mcp", wd,
                        console=Console(file=ebuf, width=140, force_terminal=False, color_system=None))
        with et.runner:
            et.run_turn("Question about Roger Rudin")
        shown = ebuf.getvalue()
        assert "claude is not installed on this Mac" in shown and "nothing sent" in shown and "transfer" not in shown, shown
        et.last_outbox = [{"label": "Ihre Frage", "text": "Hi", "replaced": 0}]
        et.last_privacy = [["[PERSON_1]", "Roger Rudin", "Ihre Frage", True]]
        ebuf.truncate(0); ebuf.seek(0)
        for command in ("/outbox", "/privacy", "/add /gibt/es/nicht"):
            et.handle_command(command)
        shown = ebuf.getvalue()
        assert shown.count("Your question") == 2 and "This folder does not exist." in shown and "Ihre Frage" not in shown, shown
finally:
    app.missing_cloud_cli, core.CONFIG_PATH = orig_missing, orig_cfg_path

# the line the runner really sends at the start of a private turn gets its badge, and names a remote host
line = "Nur lokal: nur das lokale Modell arbeitet, nichts geht in die Cloud"
assert line in Path(runner.__file__).read_text(encoding="utf-8")
assert "PRIVATE MODE" in tui._format_log_line(line, "en").plain and "lokale" not in tui._format_log_line(line, "en").plain
assert "gpu.example" in tui._format_log_line(line, "de", "gpu.example").plain
assert "(sensitive: pattern: iban): a.txt" in tui._format_log_line("bleibt lokal (sensibel: Muster: iban): a.txt", "en").plain
assert "claude exited with code 1: x" in tui._format_log_line("claude beendet mit Code 1: x", "en").plain

# The local model runs on another device: panel and footer agree on whether something went there
import socket
import threading

drop_srv = socket.create_server(("127.0.0.1", 0))


def drop() -> None:
    while True:
        conn, _ = drop_srv.accept()
        conn.recv(65536)
        conn.close()


threading.Thread(target=drop, daemon=True).start()
for url, went in (("http://127.0.0.1:1/v1", False), (f"http://127.0.0.1:{drop_srv.getsockname()[1]}/v1", True)):
    with tempfile.TemporaryDirectory() as wd:
        dcfg = {**core.DEFAULTS, **cfg, "language": "en", "local_url": url, "local_model": "m"}
        dbuf = StringIO()
        dt = tui.TuiApp(dcfg, app.Session(dcfg, [root], FakeGate()), FakeGate(), "http://127.0.0.1:9/mcp", wd,
                        console=Console(file=dbuf, width=140, force_terminal=False, color_system=None))
        dt._remote_local_host = lambda: "gpu.example.net"
        dt.local_mode = True
        with dt.runner:
            dt.run_turn("What is in the note?")
        shown = dbuf.getvalue()
        assert ("may already have gone to gpu.example.net" in shown) == ("sent unredacted to gpu.example.net" in shown) == went, shown
        assert ("files stayed protected" in shown) == ("nothing sent" in shown) == (not went), shown

print("ok")
