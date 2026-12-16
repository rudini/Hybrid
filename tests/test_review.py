"""review_outgoing: the user sees each text before it goes to the cloud and sends it, replaces more in it, or keeps it back."""
import json
import tempfile
import threading
from pathlib import Path

from veilo import app, history, runner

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

        # 5) the terminal cannot ask: no hook, texts go out as before, and the user is told
        tsession = app.Session(cfg, [root], FakeGate())
        tsr = runner.SessionRunner(cfg, tsession, FakeGate(), "http://127.0.0.1:9/mcp", wd)
        session = tsession
        with tsr:
            assert tsession.review_hook is None
            events = run_turn(tsr, "Terminal-Frage", lambda ev: (_ for _ in ()).throw(AssertionError("review in the TUI")))
            assert any(e["type"] == "log" and "nur in der App und im Browser" in e["msg"] for e in events), events
finally:
    app.cloud_command = orig_cloud_cmd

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

print("ok")
