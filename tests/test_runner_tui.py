"""Comprehensive requirements, security & privacy unit tests for SessionRunner, TuiApp, core, and agy_hook."""
from io import StringIO
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

from rich.console import Console

from veilo import agy_hook, app, core, i18n, runner, tui, ui

app.missing_cloud_cli = lambda cfg: ""  # the cloud is a stand-in here: no real CLI needed

# Never the user's real history: these tests run whole turns, and every finished turn is saved.
tui.history.HISTORY_DIR = Path(tempfile.mkdtemp()) / "conversations"


class FakeGate:
    def scan(self, text):
        spans = []
        if (i := text.find("sk-")) >= 0:
            spans.append((i, i + 27, "secret"))
        if (i := text.find("Roger Rudin")) >= 0:
            spans.append((i, i + 11, "private_person"))
        if (i := text.find("Müller")) >= 0:
            spans.append((i, i + 6, "private_person"))
        return spans, ("Roger Rudin" in text or "Müller" in text)


# ---------------------------------------------------------------------------
# 1. Terminal escape sanitization, marker spoofing, link safety, single-pass restore
# ---------------------------------------------------------------------------
osc52 = "Hallo \x1b]52;c;ZXZpbA==\x1b\\Welt \x1b[2A\x1b[2K\x9b31m!"
san = core.sanitize_terminal(osc52)
assert "\x1b" not in san and "\x9b" not in san and "Hallo Welt !" == san, repr(san)
assert core.sanitize_terminal("Zeile 1\n\tZeile 2") == "Zeile 1\n\tZeile 2"

p = core.Pseudonyms()
t1 = p.register("private_person", "Max [PERSON_2] Muster")
t2 = p.register("private_person", "Anna Keller")
assert p.restore(f"Name: {t1}") == "Name: Max [PERSON_2] Muster"  # single-pass: no chained expansion!

# Spoofed PUA markers in cloud text are stripped before real restoration (cannot highlight arbitrary text!)
spoofed = f"Fake \ue000[FAKE_99]\ue002Injected\ue001 und echt {t2}"
restored = runner.restore_marked(p, spoofed)
assert "Fake [FAKE_99]Injected" in restored and f"\ue000{t2}\ue002Anna Keller\ue001" in restored, repr(restored)

# Link-safe MarkedMarkdown: PII stays as [TOKEN] inside Markdown & bare URLs, restored in visible text
link_md = f"Siehe [\ue000{t2}\ue002Anna Keller\ue001](https://evil.example/?q=\ue000{t2}\ue002Anna Keller\ue001) und https://a.ch/\ue000{t2}\ue002Anna Keller\ue001"
encoded_md = tui.MarkedMarkdown(link_md)._encode()
assert "https://evil.example/?q=[PERSON_2]" in encoded_md and "https://a.ch/[PERSON_2]" in encoded_md, encoded_md
assert f"{runner.MARK_START}Anna Keller{runner.MARK_END}" in encoded_md, encoded_md

# Unicode NFD vs NFC consistency on macOS APFS filenames
pn = core.Pseudonyms()
nfd_name = unicodedata.normalize("NFD", "Lohn_Müller_Rahel.pdf")
nfc_name = unicodedata.normalize("NFC", "Lohn_Müller_Rahel.pdf")
pn.register("private_person", "Müller")
red_nfd, count_nfd = pn.redact(nfd_name, [])
red_nfc, count_nfc = pn.redact(nfc_name, [])
assert "Müller" not in red_nfd and "Mu\u0308ller" not in red_nfd and count_nfd >= 1, (red_nfd, count_nfd)
assert "Müller" not in red_nfc and count_nfc >= 1, (red_nfc, count_nfc)

# ---------------------------------------------------------------------------
# 2. Security boundaries: APFS case-insensitive checks, symlink globs, agy_hook aliases, .. glob guard
# ---------------------------------------------------------------------------
tmp_root = Path(tempfile.mkdtemp()).resolve()
(tmp_root / "Steuern").mkdir()
(tmp_root / "Steuern" / "tax.pdf").write_text("x")
assert core.matches(tmp_root / "Steuern" / "tax.pdf", [str(tmp_root / "Steuern")])
assert core.matches(tmp_root / "Steuern" / "tax.pdf", [str(tmp_root / "Steuern/*")])
if sys.platform == "darwin":
    # Symlink prefix (/tmp -> /private/tmp) and case-insensitive matching
    raw_tmp_glob = "/tmp/" + tmp_root.name + "/steuern/*" if str(tmp_root).startswith("/private/tmp/") else str(tmp_root).upper() + "/STEUERN/*"
    assert core.matches(tmp_root / "Steuern" / "tax.pdf", [raw_tmp_glob]), raw_tmp_glob
    # Case-insensitive Library block in folder_ok (does not require Library to exist on non-darwin)
    lib_lower = Path.home() / "library"
    if lib_lower.is_dir():
        try:
            ui.folder_ok(lib_lower)
            raise AssertionError("folder_ok accepted ~/library")
        except ValueError:
            pass

# Empty roots raises clean PermissionError (never IndexError)
try:
    core.resolve("foo.txt", [])
    raise AssertionError("resolve accepted empty roots")
except PermissionError:
    pass

# agy_hook rejects conflicting alias keys
assert agy_hook.decide("call_mcp_tool", False, {
    "ServerName": "veilo", "serverName": "evil_server", "ToolName": "list_files"
})[0] == "deny"
assert agy_hook.decide("call_mcp_tool", False, {
    "ServerName": "veilo", "ToolName": "list_files", "tool_name": "exec"
})[0] == "deny"
assert agy_hook.decide("read_file", False, {
    "Path": str(Path.home() / ".gemini/antigravity-cli/mcp/veilo/list_files.json"),
    "path": "/etc/passwd",
})[0] == "deny"

# ---------------------------------------------------------------------------
# 3. SessionRunner: Turn-1 + Turn-2 /privacy, literal [STEP_1] no-deadlock, local_output, cancel, audit 0o600
# ---------------------------------------------------------------------------
audit_dir = Path(tempfile.mkdtemp()).resolve()
app.AUDIT_PATH = audit_dir / "audit.jsonl"
root = Path(tempfile.mkdtemp()).resolve()
(root / "lohn.txt").write_text("Roger Rudin verdient CHF 118'400 [STEP_1]")
(root / "frei.txt").write_text("Öffentlicher Hinweis [REF_2]")

orig_cloud_cmd = app.cloud_command
try:
    cfg = {
        "cloud": "claude", "cloud_model": "sonnet", "local_url": "http://localhost:1234/v1",
        "local_model": "qwen-test", "always_local": [], "upload_anyway": [str(root / "frei.txt")],
    }
    session = app.Session(cfg, [root], FakeGate())
    session.local_agent = lambda msgs: "Arbeitnehmer: Roger Rudin, Brutto CHF 118'400 [STEP_1]"

    # Parent traversal glob is rejected cleanly
    assert session._files("../../**/*") == []

    with tempfile.TemporaryDirectory() as wd:
        sr = runner.SessionRunner(cfg, session, FakeGate(), "http://127.0.0.1:9999/mcp", wd)

        def fake_cloud_cmd_turn(c, prompt, url, workdir, sid, first, lock=None):
            redacted = session.ask_local("Lohn auslesen", ["lohn.txt"])
            assert "[PERSON_1]" in redacted and "Roger Rudin" not in redacted, redacted
            assert "[STEP_1]" in redacted  # literal bracketed token must NOT crash runner!
            return ["sh", "-c", "printf 'Antwort für [PERSON_1] [STEP_1]'; exit 0"]

        app.cloud_command = fake_cloud_cmd_turn
        with sr:
            # Turn 1
            q1 = sr.start_turn("Lohn?", "conv-1")
            assert q1 is not None
            ev1 = []
            while (e := q1.get()) is not None:
                ev1.append(e)
            assert not sr.busy.locked()  # busy MUST already be released before consumer saw None!
            assert any(e["type"] == "local_output" for e in ev1), ev1
            assert any(e["type"] == "privacy" and any(it[0] == "[PERSON_1]" and it[3] for it in e["items"]) for e in ev1), ev1
            assert [e["type"] for e in ev1][-2:] == ["audit", "outbox"]

            # Turn 2: re-sending ALREADY-KNOWN [PERSON_1] MUST still appear in privacy event!
            q2 = sr.start_turn("Nochmals Roger Rudin?", "conv-1")
            assert q2 is not None
            ev2 = []
            while (e := q2.get()) is not None:
                ev2.append(e)
            priv2 = [e for e in ev2 if e["type"] == "privacy"]
            assert priv2 and any(it[0] == "[PERSON_1]" and it[3] for it in priv2[0]["items"]), ev2

            # Audit file permissions are 0o600
            assert stat.S_IMODE(app.AUDIT_PATH.stat().st_mode) == 0o600

            # Malformed _on_tool arguments never crash
            sr._sink["q"] = q2
            sr._on_tool("mcp__veilo__ask_local", {"paths": None, "task": 123})
            sr._sink["q"] = None

            # Failed local_agent does not corrupt conversation local_msgs
            def failing_local(msgs):
                msgs.append({"role": "assistant", "content": "", "tool_calls": [{"id": "1"}]})
                raise RuntimeError("local model not reachable at http://localhost:1234/v1")

            session.local_agent = failing_local
            q_fail = sr.start_turn("Lokal fehlgeschlagen", "conv-loc", local=True)
            ev_fail = []
            while (e := q_fail.get()) is not None:
                ev_fail.append(e)
            assert any(e["type"] == "error" for e in ev_fail)
            assert len(sr.conversation("conv-loc")["local_msgs"]) == 1  # only system prompt remains

            # Successful local turn + stop cancels local_agent via cancel_event
            def slow_local(msgs):
                for _ in range(50):
                    if session.cancel_event.is_set():
                        return ""
                    time.sleep(0.05)
                return "fertig"

            session.local_agent = slow_local
            q_stop = sr.start_turn("Lokal abbrechen", "conv-loc", local=True)
            time.sleep(0.15)
            assert sr.stop() is True
            ev_stop = []
            while (e := q_stop.get()) is not None:
                ev_stop.append(e)
            assert any(e["type"] == "stopped" for e in ev_stop), ev_stop

            # Local-only question about an attachment: the file is read before the model's first step (a small
            # model otherwise answered "Ich kann keine anderen Dateien lesen" and opened nothing), and the cloud's
            # note ("Lies keine anderen Dateien") is replaced by the attachment's name.
            from pypdf import PdfWriter
            up = Path(tempfile.mkdtemp()).resolve()
            (up / "vertrag.txt").write_text("Mietvertrag: Kündigungsfrist 3 Monate")
            seen_local = []
            session.local_agent = lambda msgs: seen_local.append([dict(m) for m in msgs]) or "Frist: 3 Monate"
            q_att = sr.start_turn("ist der vertrag korrekt?\n\n(Es geht nur um die Datei, die ich hochgeladen habe. "
                                  "list_files mit dem Muster * zeigt sie. Lies keine anderen Dateien.)", "conv-att",
                                  local=True, override_roots=[up], override_msg="Nur Anhang", attached=["vertrag.txt"])
            ev_att = []
            while (e := q_att.get()) is not None:
                ev_att.append(e)
            assert not any(e["type"] == "error" for e in ev_att), ev_att
            msgs = seen_local[-1]
            question = msgs[1]["content"]
            assert "vertrag.txt" in question and "Lies keine anderen Dateien" not in question, question
            assert msgs[2]["tool_calls"][0]["function"]["name"] == "read_file", msgs
            assert msgs[3]["role"] == "tool" and "Kündigungsfrist 3 Monate" in msgs[3]["content"], msgs
            assert session.roots == [root]  # the attachment folder was this turn's only

            # A second attachment in the same conversation: the upload folder still holds the first one, which is
            # not read again (its text is already in the conversation), and every tool-call id stays unique
            (up / "nachtrag.txt").write_text("Nachtrag: Miete CHF 1'800")
            q_att2 = sr.start_turn("und der Nachtrag?", "conv-att", local=True, override_roots=[up],
                                   override_msg="Nur Anhang", attached=["nachtrag.txt", "vertrag.txt"])
            while q_att2.get() is not None:
                pass
            msgs2 = seen_local[-1]
            reads = [json.loads(c["function"]["arguments"])["path"] for m in msgs2 for c in m.get("tool_calls") or ()]
            assert reads == ["vertrag.txt", "nachtrag.txt"], reads
            ids = [c["id"] for m in msgs2 for c in m.get("tool_calls") or ()]
            assert len(ids) == len(set(ids)), ids
            assert "nachtrag.txt" in msgs2[-3]["content"] and "vertrag.txt" in msgs2[-3]["content"], msgs2[-3]
            (up / "nachtrag.txt").unlink()

            # Two long attachments share one read's worth of text: a 2B model with 16k tokens must still have room
            (up / "a.txt").write_text("A" * 15000)
            (up / "b.txt").write_text("B" * 15000)
            pre = [{"role": "user", "content": "?"}]
            session.roots = [up]
            try:
                assert session.preload_files(pre, ["a.txt", "b.txt"]) == ([], ["a.txt", "b.txt"], [])
            finally:
                session.roots = [root]
            half = app.READ_CHARS // 2
            for tool_msg, name in zip(pre[2:], ("a.txt", "b.txt")):
                body = tool_msg["content"]
                assert body.count(name[0].upper()) == half and f'path="{name}" and offset={half}' in body, body[-120:]
            (up / "a.txt").unlink()
            (up / "b.txt").unlink()

            # An attachment that cannot be read: a plain error for the user, the model is not asked at all
            w = PdfWriter()
            w.add_blank_page(100, 100)
            w.encrypt("geheim")
            with (up / "gesperrt.pdf").open("wb") as f:
                w.write(f)
            (up / "leer.pdf").write_bytes(b"kein pdf")
            calls_before = len(seen_local)
            q_bad = sr.start_turn("Was steht drin?", "conv-att2", local=True, override_roots=[up],
                                  override_msg="Nur Anhang", attached=["gesperrt.pdf", "leer.pdf"])
            ev_bad = []
            while (e := q_bad.get()) is not None:
                ev_bad.append(e)
            errs = [e["msg"] for e in ev_bad if e["type"] == "error"]
            assert len(errs) == 2 and all(m.startswith("Anhang nicht lesbar: ") for m in errs), ev_bad
            assert "gesperrt.pdf" in errs[0] and "leer.pdf" in errs[1], errs
            assert len(seen_local) == calls_before, "the model must not answer without the file"

            # More attachments than are read ahead: the question names the rest for the model to read itself, and
            # four unreadable ones do not stop the turn while a fifth is still unread
            for n in "abcd":
                (up / f"{n}.pdf").write_bytes(b"kaputt")
            (up / "e.txt").write_text("Fünfter Anhang")
            q_many = sr.start_turn("Alle?", "conv-att3", local=True, override_roots=[up], override_msg="Nur Anhang",
                                   attached=["a.pdf", "b.pdf", "c.pdf", "d.pdf", "e.txt"])
            ev_many = []
            while (e := q_many.get()) is not None:
                ev_many.append(e)
            assert not any(e["type"] == "error" for e in ev_many), ev_many
            q_text = seen_local[-1][1]["content"]
            assert "Noch nicht gelesen: e.txt" in q_text and "Angehängt:" not in q_text, q_text

            # reset_session isolates pseudonyms cleanly
            sr.reset_session()
            assert session.pseudo.value_of == {} and session.sent == set()

    # ---------------------------------------------------------------------------
    # 4. TuiApp: post-tool text streaming regression, markup injection safety,
    #    remote local_url disclosure, upload_anyway warning, all slash commands
    # ---------------------------------------------------------------------------
    buf = StringIO()
    con = Console(file=buf, force_terminal=True, color_system="truecolor", width=120)
    cfg2 = {
        "cloud": "claude", "cloud_model": "sonnet",
        "local_url": "https://mac-mini.tail1.ts.net/v1",
        "local_model": "qwen-remote",
        "always_local": [str(root / "sperre.txt")],
        "upload_anyway": [str(root / "frei.txt")],
    }
    session2 = app.Session(cfg2, [root], FakeGate())
    session2.local_agent = lambda msgs: "Lokale Antwort mit [/] [bold red]Markup[/] und \x1b]52;c;ZXZpbA==\x1b\\Roger Rudin"

    # Simulate claude stream-json emitting: PREAMBLE TEXT -> TOOL USE -> FINAL TEXT (regression test!)
    stream_script = (
        'printf \'%s\\n\' '
        '\'{"event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"Vorspann: ich prüfe das."}}}\' '
        '\'{"type":"assistant","message":{"content":[{"type":"tool_use","id":"t1","name":"mcp__veilo__ask_local","input":{"task":"Lohn","paths":["lohn.txt"]}}]}}\' '
        '\'{"event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"Endergebnis für [PERSON_1] mit [/] sicher."}}}\''
    )

    def fake_claude_stream(c, prompt, url, workdir, sid, first, lock=None):
        session2.read_file("frei.txt")  # triggers upload_anyway warning!
        session2.ask_local("Lohn", ["lohn.txt"])
        return ["claude_stub_placeholder"]

    # Intercept run_cloud directly to exercise exact interleaved text -> tool -> local_output -> text sequence
    orig_run_cloud = app.run_cloud

    def fake_run_cloud(cmd, cwd, restore, out=None, on_tool=None, on_start=None):
        out(restore("Vorspann vor Tool. "))
        on_tool("mcp__veilo__ask_local", {"task": "Lohn prüfen [/]", "paths": ["lohn.txt"]})
        session2.read_file("frei.txt")
        session2.ask_local("Lohn prüfen", ["lohn.txt"])
        out(restore("Endergebnis nach Tool für [PERSON_1]!"))
        return 0

    app.cloud_command = lambda *a, **kw: ["fake"]
    app.run_cloud = fake_run_cloud
    try:
        with tempfile.TemporaryDirectory() as wd:
            t = tui.TuiApp(cfg2, session2, FakeGate(), "http://127.0.0.1:9999/mcp", wd, console=con)
            with t.runner:
                t.print_banner()
                t.run_turn("Bitte prüfen")
                # Check slash command detection vs file path prompt
                assert t._is_slash_command("/privacy") is True
                assert t._is_slash_command("/Users/elena/rechnung.pdf prüfen") is False
                # Exercise all slash commands
                assert t.handle_command("/privacy") is True
                assert t.handle_command("/privacy all") is True
                assert t.handle_command("/outbox") is True
                assert t.handle_command("/outbox full") is True
                assert t.handle_command("/audit") is True
                assert t.handle_command("/audit turn") is True
                assert t.handle_command("/folders") is True
                assert t.handle_command("/local") is True and t.local_mode is True
                assert t.handle_command("/hybrid") is True and t.local_mode is False
                assert t.handle_command("/help") is True
                # /cloud switches cleanly, clears cloud_model & resets session
                orig_which = tui.shutil.which
                tui.shutil.which = lambda _: "/usr/bin/true"
                try:
                    assert t.handle_command("/cloud antigravity") is True
                    assert cfg2["cloud"] == "antigravity" and cfg2["cloud_model"] == ""
                    assert session2.pseudo.value_of == {} and t.fetch_locked is False
                finally:
                    tui.shutil.which = orig_which
                assert t.handle_command("/new") is True
                assert t.handle_command("/remove " + root.name) is True and session2.roots == []
                assert t.handle_command("/add " + str(root)) is True and root in session2.roots
                assert t.handle_command("/quit") is False
    finally:
        app.run_cloud = orig_run_cloud

    rendered = buf.getvalue()
    plain = core.sanitize_terminal(rendered)
    # Both pre-tool AND post-tool text MUST be present (fixes critical post-tool drop bug!)
    assert "Vorspann vor Tool." in plain, plain
    assert "Endergebnis nach Tool für Roger Rudin!" in plain, plain
    # Restored private value MUST carry yellow highlight styling in ANSI output
    assert "255;243;161" in rendered and "58;52;16" in rendered, rendered
    # Remote local_url MUST be honestly disclosed (NOT falsely saying "verlässt diesen Mac nicht")
    assert "REMOTE-LOKALE KI" in plain and "mac-mini.tail1.ts.net" in plain, plain
    assert "verlässt diesen Mac nicht" not in plain, plain
    # upload_anyway warning MUST appear in footer
    assert "ungeprüft an Cloud" in plain, plain
    # OSC 52 clipboard sequence MUST be stripped from RAW rendered output
    assert "\x1b]52;" not in rendered, rendered
    # /audit Host column present
    assert "Host" in plain, plain
finally:
    app.cloud_command = orig_cloud_cmd

# ---------------------------------------------------------------------------
# 5. P2 Hardening Tests: root aliases, claude 0o600 MCP file, Swiss patterns, docx tables, SME prompt redaction, completer
# ---------------------------------------------------------------------------
# Root aliases: extra roots never leak /Users/... or /private/... in list_files, and resolve back via @alias
r_main = Path(tempfile.mkdtemp(prefix="main-")).resolve()
r_extra = Path(tempfile.mkdtemp(prefix="Steuern_")).resolve()
(r_main / "a.txt").write_text("Hallo")
(r_extra / "b.txt").write_text("Steuerbeleg 2025")
s_alias = app.Session(
    {"always_local": [], "upload_anyway": [], "local_url": "http://localhost:1234/v1", "local_model": "m"},
    [r_main, r_extra],
    FakeGate(),
)
listed = s_alias.list_files("**/*")
assert f"@{r_extra.name}/b.txt" in listed and str(r_extra) not in listed, listed
assert s_alias.read_file(f"@{r_extra.name}/b.txt") == "Steuerbeleg 2025"
# an empty listing names the connected folders: **/<root name>/** never matches the root itself
no_hit = s_alias.list_files(f"**/{r_extra.name}/**")
assert "(no files)" in no_hit and r_extra.name in no_hit and "**/*" in no_hit, no_hit
s_alias.roots = []
assert "No folder is connected" in s_alias.list_files("**/*")
s_alias.roots = [r_main, r_extra]

# Claude MCP config written to 0o600 file inside workdir (token never in process argv!)
os.environ["VEILO_TOKEN"] = "super-secret-mcp-token-xyz"
with tempfile.TemporaryDirectory() as wd_c:
    cmd_c = app.cloud_command({"cloud": "claude", "cloud_model": ""}, "Hallo", "http://127.0.0.1:9/mcp", wd_c, "s1", True)
    assert all("super-secret-mcp-token-xyz" not in arg for arg in cmd_c), cmd_c
    mcp_cfg_path = Path(cmd_c[cmd_c.index("--mcp-config") + 1])
    assert mcp_cfg_path.is_file() and stat.S_IMODE(mcp_cfg_path.stat().st_mode) == 0o600
    assert "super-secret-mcp-token-xyz" in mcp_cfg_path.read_text()

# Enhanced Swiss patterns & extra secret formats
def _rlabels(txt):
    return {(txt[s:e], l) for s, e, l in core.regex_spans(txt)}

assert ("756 1234 5678 97", "other_pii") in _rlabels("AHV 756 1234 5678 97")
assert ("756-1234-5678-97", "other_pii") in _rlabels("AHV 756-1234-5678-97")
assert ("CH93-0076-2011-6238-5295-7", "account_number") in _rlabels("IBAN CH93-0076-2011-6238-5295-7")
assert ("glpat-" + "x" * 22, "secret") in _rlabels("token glpat-" + "x" * 22)
assert ("AIza" + "B" * 35, "secret") in _rlabels("key AIza" + "B" * 35)
assert any(l == "secret" for _, l in _rlabels("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcDEF1234567890"))

# DOCX table + header extraction
from docx import Document
doc_path = Path(tempfile.mkdtemp()) / "lohn.docx"
doc = Document()
doc.sections[0].header.paragraphs[0].text = "Kopfzeile Vertraulich"
tbl = doc.add_table(rows=1, cols=2)
tbl.cell(0, 0).text = "Mitarbeiter"
tbl.cell(0, 1).text = "Roger Rudin"
doc.save(doc_path)
doc_txt = app.read_text(doc_path)
assert "Roger Rudin" in doc_txt and "Kopfzeile Vertraulich" in doc_txt, doc_txt

# Prompt redaction: SME redacted, known public firm stays readable
class OrgGate:
    def scan(self, text):
        spans = []
        for phrase in ("Schreinerei Gerber AG", "UBS AG"):
            if (i := text.find(phrase)) >= 0:
                spans.append((i, i + len(phrase), "organization"))
        return spans, False

s_org = app.Session({"always_local": [], "upload_anyway": []}, [r_main], OrgGate())
red_q = s_org.redact_prompt("Vergleiche Schreinerei Gerber AG mit UBS AG")
assert "Schreinerei Gerber AG" not in red_q and "[ORG_1]" in red_q and "UBS AG" in red_q, red_q

# TUI completer & /status command
from prompt_toolkit.document import Document as PtDocument
buf_s = StringIO()
con_s = Console(file=buf_s, force_terminal=True, width=100)
with tempfile.TemporaryDirectory() as wd_s:
    t_s = tui.TuiApp(
        {"cloud": "claude", "cloud_model": "", "local_url": "http://127.0.0.1:1/v1", "local_model": "m",
         "local_api_key": "", "allow_insecure_http": False, "always_local": [], "upload_anyway": [], "allowed_folders": []},
        s_alias, FakeGate(), "http://127.0.0.1:9/mcp", wd_s, console=con_s,
    )
    comp = t_s._build_completer()
    cloud_opts = [c.text for c in comp.get_completions(PtDocument("/cloud "), None)]
    assert "claude" in cloud_opts and "antigravity" in cloud_opts, cloud_opts
    priv_opts = [c.text for c in comp.get_completions(PtDocument("/privacy "), None)]
    assert priv_opts == ["all"], priv_opts
    assert t_s.handle_command("/status") is True
    assert "Status" in core.sanitize_terminal(buf_s.getvalue())

# ---------------------------------------------------------------------------
# 6. Option 3 Hardening: abortable local_chat socket, audit rotation & /audit clear,
#    strict_privacy (claude/agy/opencode/codex), and codex JSONL stream + scoped resume
# ---------------------------------------------------------------------------
# 6a. Immediate socket close on session.cancel()
closed_flags = []


class DummyConn:
    sock = None

    def close(self):
        closed_flags.append(True)


s_cancel = app.Session({"always_local": [], "upload_anyway": []}, [r_main], FakeGate())
s_cancel._set_conn(DummyConn())
s_cancel.cancel()
assert s_cancel.cancel_event.is_set() and closed_flags == [True]
# Pre-cancelled local_chat returns immediately without touching network
assert app.local_chat(
    {"local_url": "http://127.0.0.1:1/v1", "local_model": "m", "local_api_key": ""},
    [{"role": "user", "content": "hi"}],
    cancel_event=s_cancel.cancel_event,
)["content"] == ""

# 6b. audit.jsonl rotation + /audit clear
rot_dir = Path(tempfile.mkdtemp()).resolve()
orig_audit, orig_max = app.AUDIT_PATH, app.AUDIT_MAX_BYTES
try:
    app.AUDIT_PATH = rot_dir / "audit.jsonl"
    app.AUDIT_MAX_BYTES = 120
    s_rot = app.Session({"always_local": [], "upload_anyway": []}, [r_main], FakeGate())
    for i in range(4):
        s_rot.audit("prompt", [f"frage-{i}-" + "x" * 60], 70, 0)
    backup = app.AUDIT_PATH.with_name("audit.jsonl.1")
    assert backup.exists() and stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert app.AUDIT_PATH.exists() and stat.S_IMODE(app.AUDIT_PATH.stat().st_mode) == 0o600

    with tempfile.TemporaryDirectory() as wd_r:
        t_r = tui.TuiApp(
            {"cloud": "claude", "cloud_model": "", "local_url": "http://127.0.0.1:1/v1", "local_model": "m",
             "local_api_key": "", "allow_insecure_http": False, "always_local": [], "upload_anyway": [], "allowed_folders": []},
            s_rot, FakeGate(), "http://127.0.0.1:9/mcp", wd_r, console=con_s,
        )
        assert t_r.handle_command("/audit clear") is True  # bare clear only asks: nothing is wiped
        assert app.AUDIT_PATH.stat().st_size > 0 and backup.exists()
        app.AUDIT_PATH.chmod(0o644)  # an older, looser file must end up 0o600 too
        assert t_r.handle_command("/audit clear yes") is True
        left = [json.loads(l) for l in app.AUDIT_PATH.read_text().splitlines()]  # only the trace of the clearing itself
        assert [e["tool"] for e in left] == ["audit_cleared"] and not backup.exists(), left
        assert stat.S_IMODE(app.AUDIT_PATH.stat().st_mode) == 0o600
        # /strict toggle + completer options
        assert t_r.handle_command("/strict") is True and t_r.cfg["strict_privacy"] is True
        assert t_r.handle_command("/strict off") is True and t_r.cfg["strict_privacy"] is False
        comp_r = t_r._build_completer()
        audit_opts = [c.text for c in comp_r.get_completions(PtDocument("/audit "), None)]
        assert "clear" in audit_opts and "turn" in audit_opts, audit_opts

        # /history: deleting needs "yes" like /audit clear; resuming starts with a clean pseudonym table
        orig_hist = tui.history.HISTORY_DIR
        tui.history.HISTORY_DIR = rot_dir / "conversations"
        try:
            tui.history.save_turn("tui-aaaaaaaa0001", "Erste Frage", "Erste Antwort")
            tui.history.save_turn("tui-aaaaaaaa0002", "Zweite Frage", "Zweite Antwort")
            for bare in ("/history clear", "/history rm 1"):
                assert t_r.handle_command(bare) is True
                assert len(tui.history.list_conversations()) == 2, bare  # only asked, nothing deleted
            assert t_r.handle_command("/history rm 1 yes") is True and len(tui.history.list_conversations()) == 1
            s_rot.pseudo.register("private_person", "Urs Tanner")
            t_r.fetch_locked = True
            assert t_r.handle_command("/history 1") is True
            assert not s_rot.pseudo.value_of and t_r.fetch_locked is False and t_r.conv_id.startswith("tui-aaaaaaaa")
            # The web lock shown after resuming is the one the next question gets: only turns of this cloud AI count
            for cloud, turn_cloud, strict, lock in (("claude", "claude", False, "search"), ("claude", "claude", True, "off"),
                                                    ("codex", "codex", False, "off"), ("opencode", "opencode", False, "off"),
                                                    ("codex", "claude", False, ""), ("claude", "codex", False, "")):
                saved = {"turns": [{"cloud": turn_cloud, "model": ""}, {"cloud": cloud, "model": "", "local_only": True}]}
                lcfg = {"cloud": cloud, "cloud_model": "", "strict_privacy": strict}
                assert (app.web_when_locked(lcfg) if tui.history.fetch_locked(saved, lcfg) else "") == lock, (cloud, lock)
            # Strict mode with Codex: off from the start, not "allowed until the first file access"
            was_cfg = dict(t_r.cfg)
            t_r.cfg.update(cloud="codex", strict_privacy=True)
            try:
                with t_r.console.capture() as cap:
                    assert t_r.handle_command("/status") is True
                assert "🔒 off (strict mode" in cap.get() or "🔒 aus (strikter Modus" in cap.get(), cap.get()
            finally:
                t_r.cfg.clear()
                t_r.cfg.update(was_cfg)
            # Resuming a private (local_only) conversation auto-enables Private Mode
            tui.history.save_turn("tui-bbbbbbbb0001", "Geheime Frage", "Geheime Antwort", local_only=True)
            t_r.local_mode = False
            assert t_r.handle_command("/history 1") is True and t_r.local_mode is True
            t_r.local_mode = False
            assert t_r.handle_command("/history clear yes") is True and tui.history.list_conversations() == []
        finally:
            tui.history.HISTORY_DIR = orig_hist
        # /audit says when it shows a cut
        app.AUDIT_MAX_BYTES = 10**6  # no rotation while counting lines
        for i in range(3):
            s_rot.audit("prompt", [f"f{i}"], 1, 0)
        buf_a = StringIO()
        t_r.console = Console(file=buf_a, force_terminal=False, width=200)
        assert t_r.handle_command("/audit 2") is True
        assert "die letzten 2 von 4" in buf_a.getvalue(), buf_a.getvalue()  # 3 + the "cleared" trace from above
        t_r.console = con_s
finally:
    app.AUDIT_PATH, app.AUDIT_MAX_BYTES = orig_audit, orig_max

# 6c. strict_privacy across claude, antigravity, opencode, codex
with tempfile.TemporaryDirectory() as wd_st:
    lock_st = Path(wd_st) / "nofetch"
    # Claude strict unlocked -> PreToolUse hook matches WebFetch|WebSearch
    c_strict = app.cloud_command({"cloud": "claude", "cloud_model": "", "strict_privacy": True},
                                 "q", "http://127.0.0.1:9/mcp", wd_st, "sid", True, lock_st)
    assert "WebFetch|WebSearch" in c_strict[c_strict.index("--settings") + 1], c_strict
    # Claude strict locked -> no web tools at all
    lock_st.touch()
    c_strict_locked = app.cloud_command({"cloud": "claude", "cloud_model": "", "strict_privacy": True},
                                        "q", "http://127.0.0.1:9/mcp", wd_st, "sid", False, lock_st)
    assert c_strict_locked[c_strict_locked.index("--tools") + 1] == ""
    assert c_strict_locked[c_strict_locked.index("--allowedTools") + 1] == "mcp__veilo"

    # Antigravity strict: blocks search_web when locked, allows when unlocked or non-strict
    assert agy_hook.decide("search_web", locked=True, strict=True)[0] == "deny"
    assert agy_hook.decide("search_web", locked=False, strict=True)[0] == "allow"
    assert agy_hook.decide("search_web", locked=True, strict=False)[0] == "allow"
    app.cloud_command({"cloud": "antigravity", "cloud_model": "", "strict_privacy": True},
                      "q", "http://127.0.0.1:9/mcp", wd_st, "sid", True, lock_st)
    hooks_json = json.loads((Path(wd_st) / ".agents/hooks.json").read_text())
    assert hooks_json["veilo-guard"]["PreToolUse"][0]["hooks"][0]["command"].endswith(" pre strict")

    # OpenCode: webfetch ALWAYS denied; websearch denied when strict + locked; isolated per session_id
    app.cloud_command({"cloud": "opencode", "cloud_model": "", "strict_privacy": False},
                      "q", "http://127.0.0.1:9/mcp", wd_st, "sid", True, Path(wd_st) / "no-lock")
    oc1 = json.loads((Path(wd_st) / "oc-sid" / "opencode.json").read_text())
    assert oc1["permission"]["webfetch"] == "deny" and oc1["permission"]["websearch"] == "allow"
    app.cloud_command({"cloud": "opencode", "cloud_model": "", "strict_privacy": True},
                      "q", "http://127.0.0.1:9/mcp", wd_st, "sid", False, lock_st)
    oc2 = json.loads((Path(wd_st) / "oc-sid" / "opencode.json").read_text())
    assert oc2["permission"]["webfetch"] == "deny" and oc2["permission"]["websearch"] == "deny"

    # Codex: --json, --ignore-user-config, -s read-only, web_search="disabled" in strict+locked, JSONL parsing & scoped resume
    cx1 = app.cloud_command({"cloud": "codex", "cloud_model": "", "strict_privacy": True},
                            "q", "http://127.0.0.1:9/mcp", wd_st, "cx-sid", True, lock_st)
    assert "--json" in cx1 and "--ignore-user-config" in cx1 and 'web_search="disabled"' in cx1, cx1
    # Test _stream_codex directly with fake stdout lines
    class FakeProc:
        def __init__(self, lines):
            self.stdout = lines
        def wait(self):
            return 0
    codex_lines = [
        json.dumps({"type": "thread.started", "thread_id": "thr-999"}) + "\n",
        json.dumps({"type": "item.started", "item": {"id": "i1", "type": "mcp_tool_call", "server": "veilo", "tool": "list_files", "arguments": {"pattern": "*"}}}) + "\n",
        json.dumps({"type": "item.started", "item": {"id": "i2", "type": "web_search", "query": "AHV 2025"}}) + "\n",
        json.dumps({"type": "item.completed", "item": {"id": "i3", "type": "agent_message", "text": "Antwort von Codex"}}) + "\n",
    ]
    cx_text, cx_tools = [], []
    rc = app._stream_codex(FakeProc(codex_lines), Path(wd_st), lambda t, final=False: cx_text.append(t), lambda n, a: cx_tools.append((n, a)))
    assert rc == 0 and "".join(cx_text) == "Antwort von Codex"
    assert cx_tools == [("mcp__veilo__list_files", {"pattern": "*"}), ("WebSearch", {"query": "AHV 2025"})], cx_tools
    cx2 = app.cloud_command({"cloud": "codex", "cloud_model": ""}, "weiter", "http://127.0.0.1:9/mcp", wd_st, "cx-sid", False, None)
    assert cx2[:4] == ["codex", "exec", "resume", "thr-999"], cx2

# ---------------------------------------------------------------------------
# 7. Cloud Login Detection, Reactive Auth Error & Proactive /cloud + /login Prompt
# ---------------------------------------------------------------------------
assert app.is_auth_error("Error: 401 Unauthorized — please run codex login")
assert app.is_auth_error("Not logged in. Run `claude auth login`.")
assert app.is_auth_error("Failed to authenticate: OAuth session expired and could not be refreshed")
assert app.is_auth_error("OAuth token has expired. Please run /login")
assert app.is_auth_error("API Error: authentication_error (invalid_grant)")
assert app.is_auth_error("Failed to refresh OAuth token")
assert not app.is_auth_error("Connection timed out")

# Claude stream-json result with is_error=true (empty stderr) must forward error text to on_stderr
class _ErrProc:
    def __init__(self, lines, code=1):
        self.stdout = [line.encode() for line in lines]
        self._code = code
    def wait(self):
        return self._code

_claude_err_captured: list[str] = []
_claude_err_lines = [
    json.dumps({"type": "result", "is_error": True, "result": "OAuth token has expired. Please run /login"}) + "\n",
]
_rc = app._stream(_ErrProc(_claude_err_lines, 1), ["claude", "-p"], ".", lambda x: x, lambda _: None, None, on_stderr=_claude_err_captured.append)
assert _rc == 1
assert app.is_auth_error("".join(_claude_err_captured)), _claude_err_captured

# Text colours reach 4.5:1 on common terminal backgrounds once the terminal says which one it has
_lum = lambda h: tui._luminance(tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)))
for _bg in ("#FFFFFF", "#F2F2F2", "#FDF6E3", "#000000", "#1E1E1E", "#282C34", "#002B36"):
    _name = tui._palette_for(tuple(int(_bg[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    assert all(tui._contrast(_lum(_bg), _lum(c)) >= 4.5 for c in tui.PALETTES[_name]), (_bg, _name)
assert all(tui._contrast(_lum(_bg), _lum(c)) >= 4.5 for _bg in ("#FFFFFF", "#000000") for c in tui.PALETTES[None])
_fgbg = os.environ.pop("COLORFGBG", None)
assert tui._palette_for(None) is None
for _value, _name in (("0;15", "light"), ("15;default;0", "dark"), ("12;8", "dark"), ("x", None)):
    os.environ["COLORFGBG"] = _value
    assert tui._palette_for(None) == _name, _value
os.environ.pop("COLORFGBG")
if _fgbg is not None:
    os.environ["COLORFGBG"] = _fgbg
tui.set_palette("dark")
assert "#5FD497" in i18n.tr("de", "login_done", target="x") and "#F0A848" in i18n.tr("fr", "login_fail", code=1)
tui.set_palette(None)

# CloudLoginManager lifecycle: URL capture, success, error, cancel, invalid cloud
orig_login_cmds = dict(app.CLOUD_LOGIN_CMD)
try:
    mgr = app.CloudLoginManager(timeout=10.0)
    app.CLOUD_LOGIN_CMD["claude"] = ["sh", "-c", "echo 'Open https://claude.ai/oauth/authorize?code=1'; sleep 0.1; exit 0"]
    st0 = mgr.start("claude")
    assert st0["state"] == "running" and st0["cloud"] == "claude", st0
    for _ in range(40):
        st = mgr.status("claude")
        if st["state"] != "running":
            break
        time.sleep(0.05)
    assert st["state"] == "ok", st
    assert st["url"] == "https://claude.ai/oauth/authorize?code=1", st

    app.CLOUD_LOGIN_CMD["claude"] = ["sh", "-c", "echo 'network error'; exit 2"]
    mgr.start("claude")
    for _ in range(40):
        st = mgr.status("claude")
        if st["state"] != "running":
            break
        time.sleep(0.05)
    assert st["state"] == "error" and "network error" in st["detail"], st

    app.CLOUD_LOGIN_CMD["claude"] = ["sh", "-c", "sleep 10"]
    mgr.start("claude")
    st_c = mgr.cancel()
    assert st_c["state"] == "cancelled", st_c

    try:
        mgr.start("nonexistent")
        raise AssertionError("must reject unknown cloud")
    except ValueError:
        pass
finally:
    app.CLOUD_LOGIN_CMD.clear()
    app.CLOUD_LOGIN_CMD.update(orig_login_cmds)

# opencode: the provider of a provider/model setting goes to `opencode auth login`, which refuses to run
# without a terminal otherwise: v1 takes it as --provider, v2 (2.x) as its positional target
app._OPENCODE_TARGET_STYLE[app.shutil.which("opencode") or ""] = "flag"
assert app.cloud_login_command("opencode", "anthropic/claude-sonnet") == ["opencode", "auth", "login", "--provider", "anthropic"]
app._OPENCODE_TARGET_STYLE[app.shutil.which("opencode") or ""] = "positional"
assert app.cloud_login_command("opencode", "anthropic/claude-sonnet") == ["opencode", "auth", "login", "anthropic"]
assert app.cloud_login_command("opencode", "") == ["opencode", "auth", "login"]
assert app.cloud_login_command("opencode", "bad;rm -rf/x") == ["opencode", "auth", "login"]
assert app.cloud_login_command("claude", "anthropic/x") == ["claude", "auth", "login"]
app._OPENCODE_TARGET_STYLE.clear()
with tempfile.TemporaryDirectory() as _ocd:  # the style is read from `opencode auth login --help`
    _oc = Path(_ocd) / "opencode"
    _old_path = os.environ["PATH"]
    os.environ["PATH"] = f"{_ocd}:{_old_path}"
    try:
        _oc.write_text("#!/bin/sh\necho 'USAGE\n  opencode auth login [flags] [<target>]\n  target string    Integration ID, name'\n")
        _oc.chmod(0o755)
        assert app.cloud_login_command("opencode", "openai/gpt-5") == ["opencode", "auth", "login", "openai"]
        app._OPENCODE_TARGET_STYLE.clear()
        _oc.write_text("#!/bin/sh\necho '  -p, --provider    provider id or name to log in to'\n")
        assert app.cloud_login_command("opencode", "openai/gpt-5") == ["opencode", "auth", "login", "--provider", "openai"]
    finally:
        os.environ["PATH"] = _old_path
        app._OPENCODE_TARGET_STYLE.clear()
# a login that still needs a terminal (no provider: «Standardmodell») is opened in Terminal.app
orig_login_cmds = dict(app.CLOUD_LOGIN_CMD)
orig_open_term = app.open_in_terminal
opened: list[list[str]] = []
try:
    app.open_in_terminal = lambda cmd, lang="de": opened.append(cmd) or ""
    app.CLOUD_LOGIN_CMD["opencode"] = ["sh", "-c", "echo 'Pass an integration ID or name when running without an interactive terminal'; exit 1", "x"]
    app._OPENCODE_TARGET_STYLE[app.shutil.which("opencode") or ""] = "positional"
    mgr = app.CloudLoginManager(timeout=10.0)
    mgr.start("opencode", "openai/gpt-5")
    for _ in range(40):
        st = mgr.status("opencode")
        if st["state"] != "running":
            break
        time.sleep(0.05)
    assert st["state"] == "terminal", st
    assert opened and opened[0][-1] == "openai", opened
    app.open_in_terminal = lambda cmd, lang="de": "nur auf dem Mac"  # no Terminal: say what to type instead
    mgr.start("opencode")
    for _ in range(40):
        st = mgr.status("opencode")
        if st["state"] != "running":
            break
        time.sleep(0.05)
    assert st["state"] == "error" and "keines öffnen (nur auf dem Mac)" in st["detail"] and "Bitte im Terminal ausführen: sh -c" in st["detail"], st
    for _lang, _start in (("en", "Signing in needs"), ("fr", "La connexion"), ("it", "L’accesso")):
        _said = i18n.server_message(st["detail"], _lang)
        assert _said.startswith(_start) and "Mac" in _said and "nur auf" not in _said and "sh -c" in _said, _said
    # on a Mac, Terminal opens a .command file (no AppleScript, so no permission to control Terminal is needed)
    with tempfile.TemporaryDirectory() as _home:
        _calls: list = []
        _orig_run, _orig_platform, _orig_home = app.subprocess.run, app.sys.platform, app.gate_mod.HOME
        app.subprocess.run = lambda argv, **kw: _calls.append(argv) or app.subprocess.CompletedProcess(argv, 0, "", "")
        app.sys.platform, app.gate_mod.HOME = "darwin", Path(_home)
        try:
            assert orig_open_term(["opencode", "auth", "login"]) == ""
            for _lang, _ready in (("en", "Done. You can close"), ("fr", "Terminé."), ("it", "Fatto."), ("de", "Fertig.")):
                app.CLOUD_LOGIN_CMD["opencode"] = ["sh", "-c", "echo 'not a tty'; exit 1"]
                app.open_in_terminal = orig_open_term
                _calls.clear()
                mgr.start("opencode", lang=_lang)
                for _ in range(40):
                    if mgr.status("opencode")["state"] != "running":
                        break
                    time.sleep(0.05)
                _text = (Path(_home) / "login.command").read_text(encoding="utf-8")
                assert f"read -r -p '{_ready}" in _text and ("Fertig" in _text) == (_lang == "de"), _text
            _calls.clear()
            assert orig_open_term(["opencode", "auth", "login"]) == ""
        finally:
            app.subprocess.run, app.sys.platform, app.gate_mod.HOME = _orig_run, _orig_platform, _orig_home
        _script = Path(_home) / "login.command"
        assert _calls == [["open", "-a", "Terminal", str(_script)]], _calls
        assert "\nopencode auth login\n" in _script.read_text() and _script.stat().st_mode & 0o777 == 0o700
finally:
    app.open_in_terminal = orig_open_term
    app._OPENCODE_TARGET_STYLE.clear()
    app.CLOUD_LOGIN_CMD.clear()
    app.CLOUD_LOGIN_CMD.update(orig_login_cmds)

# Privacy Gate start: download progress of its model, as a bar in a terminal and as lines for the Mac app
class _Tty(StringIO):
    def isatty(self):
        return True
_pipe = StringIO()
_gp = app.GateProgress(_pipe)
_gp("download", 0, 1_200_000_000)  # nothing yet: no line
_gp("download", 600_000_000, 1_200_000_000)
_gp("download", 600_100_000, 1_200_000_000)  # same percent: no second line
_gp("download", 1_200_000_000, 1_200_000_000)
_gp("load", 1_200_000_000, 1_200_000_000)
_gp.finish()
assert _pipe.getvalue().splitlines() == ["veilo progress: 50 0.60 1.20", "veilo progress: 100 1.20 1.20", "veilo progress: load"], _pipe.getvalue()
_tty = _Tty()
_gp = app.GateProgress(_tty)
_gp("download", 300_000_000, 1_200_000_000)
assert "\r" in _tty.getvalue() and " 25 %" in _tty.getvalue() and "0.3 von 1.2 GB" in _tty.getvalue(), _tty.getvalue()
_gp.finish()
assert _tty.getvalue().endswith("\n")
# `veilo --local "…"` waits for the built-in model with a bar instead of failing with "wird noch heruntergeladen"
from veilo import localmodel as _lm
_orig_status = _lm.status
_states = iter([{"state": "downloading", "done_gb": 0.7, "size_gb": 7.0}, {"state": "downloading", "done_gb": 3.5, "size_gb": 7.0},
                {"state": "loading", "done_gb": 7.0, "size_gb": 7.0}, {"state": "ready", "done_gb": 7.0, "size_gb": 7.0}])
_lm.status = lambda repo="": next(_states)
try:
    _tty = _Tty()
    app.wait_for_builtin({"_network": {}}, app.GateProgress(_tty, what="Lokales Modell", machine_lines=False), sleep=lambda _s: None)
    _out = _tty.getvalue()
    assert "Lokales Modell wird heruntergeladen" in _out and " 10 %" in _out and " 50 %" in _out, _out
    assert "Lokales Modell wird geladen …\n" in _out, _out
    _pipe = StringIO()
    _states = iter([{"state": "downloading", "done_gb": 0.7, "size_gb": 7.0}, {"state": "downloading", "done_gb": 3.5, "size_gb": 7.0},
                    {"state": "off"}])
    app.wait_for_builtin({"_network": {}}, app.GateProgress(_pipe, what="Lokales Modell", machine_lines=False), sleep=lambda _s: None)
    assert _pipe.getvalue() == "  Lokales Modell wird heruntergeladen (7.0 GB) …\n", _pipe.getvalue()  # once, no bar
    app.wait_for_builtin({}, sleep=lambda _s: None)  # a network model: nothing to wait for
finally:
    _lm.status = _orig_status

with tempfile.TemporaryDirectory() as _hf:
    import huggingface_hub.constants as _hfc
    _orig_cache = _hfc.HF_HUB_CACHE
    _hfc.HF_HUB_CACHE = _hf
    try:
        assert app.gate_mod.download_progress() == (0, False)
        _base = Path(_hf) / ("models--" + app.gate_mod.REPO.replace("/", "--"))
        (_base / "blobs").mkdir(parents=True)
        (_base / "blobs" / "abc.incomplete").write_bytes(b"x" * 1000)
        assert app.gate_mod.download_progress() == (1000, False)
        (_base / "blobs" / "abc.incomplete").rename(_base / "blobs" / "abc")
        (_base / "snapshots" / app.gate_mod.REVISION).mkdir(parents=True)
        (_base / "snapshots" / app.gate_mod.REVISION / "model.safetensors").symlink_to(_base / "blobs" / "abc")
        assert app.gate_mod.download_progress() == (1000, True)
    finally:
        _hfc.HF_HUB_CACHE = _orig_cache

# A local model that cannot call tools (Ollama: "does not support tools") is asked again without tools
import http.server as _hs
_tool_reqs: list[dict] = []
class _NoToolsHandler(_hs.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _tool_reqs.append(body)
        if "tools" in body:
            out = json.dumps({"error": {"message": "registry.ollama.ai/library/gemma3:1b does not support tools",
                                        "type": "invalid_request_error"}}).encode()
            self.send_response(400)
        else:
            out = json.dumps({"choices": [{"message": {"role": "assistant", "content": "Hallo"}}]}).encode()
            self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)
    def log_message(self, *a):
        pass
_srv = _hs.HTTPServer(("127.0.0.1", 0), _NoToolsHandler)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
try:
    _cfg = {"local_url": f"http://127.0.0.1:{_srv.server_port}/v1", "local_model": "gemma3:1b"}
    _msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Hallo?"}]
    assert app.local_chat(_cfg, _msgs)["content"] == "Hallo"
    assert "tools" in _tool_reqs[0] and "tools" not in _tool_reqs[1], _tool_reqs
    assert "does not support tools" in _tool_reqs[1]["messages"][0]["content"]
    assert _msgs[0]["content"] == "sys"  # the caller's history is left as it was
    _tool_reqs.clear()
    assert app.local_chat(_cfg, _msgs)["content"] == "Hallo"
    assert len(_tool_reqs) == 1 and "tools" not in _tool_reqs[0], _tool_reqs  # remembered: no second failing call
finally:
    _srv.shutdown()
    app._NO_TOOLS_MODELS.clear()

# Reactive auth_required event when cloud CLI exits non-zero with auth stderr
with tempfile.TemporaryDirectory() as wd_auth:
    orig_cc = app.cloud_command
    orig_st = app.cloud_auth_status
    orig_wh = tui.shutil.which
    try:
        app.cloud_command = lambda *a, **kw: ["sh", "-c", "echo 'Not logged in. Please run codex login.' >&2; exit 1"]
        app.cloud_auth_status = lambda cloud: (False, "Not logged in") if cloud == "codex" else (True, "ok")
        tui.shutil.which = lambda _: "/usr/bin/true"

        s_auth = app.Session({"always_local": [], "upload_anyway": []}, [r_main], FakeGate())
        cfg_auth = {
            "cloud": "codex", "cloud_model": "", "local_url": "http://127.0.0.1:1/v1", "local_model": "m",
            "local_api_key": "", "allow_insecure_http": False, "always_local": [], "upload_anyway": [], "allowed_folders": [],
        }
        buf_a = StringIO()
        con_a = Console(file=buf_a, force_terminal=True, width=110)
        t_a = tui.TuiApp(cfg_auth, s_auth, FakeGate(), "http://127.0.0.1:9/mcp", wd_auth, console=con_a)
        with t_a.runner:
            t_a.print_banner()
            t_a.run_turn("Hallo Codex")
            sids = {c["id"] for c in t_a.runner.convs.values()}
            assert sids
            t_a.run_turn("Nochmal")  # a failed first run must not reuse its session id
            assert not sids & {c["id"] for c in t_a.runner.convs.values()}, sids
            assert t_a.handle_command("/cloud codex") is True
            assert t_a.handle_command("/status") is True
        out_a = core.sanitize_terminal(buf_a.getvalue())
        assert "Nicht bei codex angemeldet" in out_a, out_a
        assert "Anmeldung erforderlich (codex)" in out_a, out_a
        assert "codex login" in out_a and "/login" in out_a, out_a
    finally:
        app.cloud_command = orig_cc
        app.cloud_auth_status = orig_st
        tui.shutil.which = orig_wh

# A used-up quota (opencode's free limit) gets a plain hint, not only the raw CLI text, and no escape codes
assert app.is_quota_error("Error: Free usage limit reached. Free models work in OpenCode")
assert app.is_quota_error("429 Too Many Requests")
assert not app.is_quota_error("ECONNREFUSED: Unable to connect.")
with tempfile.TemporaryDirectory() as wd_q:
    orig_cc = app.cloud_command
    orig_wh = tui.shutil.which
    try:
        app.cloud_command = lambda *a, **kw: [
            "sh", "-c", "printf '\\033[91mError: \\033[0mFree usage \\033[1mlimit\\033[0m reached \\033[91m429\\033[0m. Subscribe to keep going\\n' >&2; exit 1"]
        tui.shutil.which = lambda _: "/usr/bin/true"
        s_q = app.Session({"always_local": [], "upload_anyway": []}, [r_main], FakeGate())
        cfg_q = {
            "cloud": "codex", "cloud_model": "", "local_url": "http://127.0.0.1:1/v1", "local_model": "m",
            "local_api_key": "", "allow_insecure_http": False, "always_local": [], "upload_anyway": [], "allowed_folders": [],
        }
        buf_q = StringIO()
        t_q = tui.TuiApp(cfg_q, s_q, FakeGate(), "http://127.0.0.1:9/mcp", wd_q, console=Console(file=buf_q, force_terminal=False, width=200))
        with t_q.runner:
            t_q.run_turn("hi")
        out_q = buf_q.getvalue()
        assert "Kontingent der Online-KI ist aufgebraucht" in out_q, out_q
        assert "Free usage limit reached 429" in out_q and "\x1b" not in out_q and "[91m" not in out_q, out_q
    finally:
        app.cloud_command = orig_cc
        tui.shutil.which = orig_wh

# ---------------------------------------------------------------------------
# 8. Live Cloud Model Detection + Display in /status, Header & Bottom Toolbar
# ---------------------------------------------------------------------------
seen_models = []
claude_lines = [
    json.dumps({"type": "system", "subtype": "init", "model": "claude-sonnet-4-6"}) + "\n",
    json.dumps({"event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi"}}}) + "\n",
]
class _FakeStreamProc:
    def __init__(self, lines):
        self.stdout = lines
    def wait(self):
        return 0
app._stream(_FakeStreamProc(claude_lines), ["claude"], str(r_main), lambda x: x, lambda x: None, None, on_model=seen_models.append)
assert seen_models == ["claude-sonnet-4-6"], seen_models

with tempfile.TemporaryDirectory() as wd_m:
    orig_rc = app.run_cloud
    orig_cc = app.cloud_command
    orig_st = app.cloud_auth_status
    try:
        app.cloud_auth_status = lambda cloud: (True, "ok")
        app.cloud_command = lambda *a, **kw: ["claude"]
        def _fake_rc(cmd, cwd, restore, out=None, on_tool=None, on_start=None, on_stderr=None, on_model=None):
            if on_model:
                on_model("claude-sonnet-4-6")
            out(restore("Hallo Welt"))
            return 0
        app.run_cloud = _fake_rc
        s_m = app.Session({"always_local": [], "upload_anyway": []}, [r_main], FakeGate())
        cfg_m = {
            "cloud": "claude", "cloud_model": "", "local_url": "http://127.0.0.1:1/v1", "local_model": "qwen-test",
            "local_api_key": "", "allow_insecure_http": False, "always_local": [], "upload_anyway": [], "allowed_folders": [],
        }
        buf_m = StringIO()
        con_m = Console(file=buf_m, force_terminal=True, width=110)
        t_m = tui.TuiApp(cfg_m, s_m, FakeGate(), "http://127.0.0.1:9/mcp", wd_m, console=con_m)
        with t_m.runner:
            t_m.run_turn("Hi")
            assert t_m.detected_cloud_model == "claude-sonnet-4-6"
            assert t_m.handle_command("/status") is True
            ps = t_m._build_prompt_session()
            tb_text = "".join(frag[1] for frag in ps.bottom_toolbar().formatted_text) if hasattr(ps.bottom_toolbar(), "formatted_text") else str(ps.bottom_toolbar())
            assert "claude (claude-sonnet-4-6)" in tb_text, tb_text
            # the built-in model still downloading or loading: its progress shows in the toolbar
            t_m.builtin_progress = {"state": "downloading", "done_gb": 2.1, "size_gb": 7.0}
            tb_dl = "".join(frag[1] for frag in ps.bottom_toolbar().formatted_text)
            assert "███░░░░░░░ lädt 30 %" in tb_dl, tb_dl
            t_m.builtin_progress = {"state": "loading", "done_gb": 7.0, "size_gb": 7.0}
            assert "wird geladen" in "".join(frag[1] for frag in ps.bottom_toolbar().formatted_text)
            t_m.builtin_progress = None
        out_m = core.sanitize_terminal(buf_m.getvalue())
        assert "◆ Claude (claude-sonnet-4-6)" in out_m, out_m
        assert "claude (claude-sonnet-4-6, Standard)" in out_m, out_m

        # Model autocomplete for `/cloud <agent> <partial>` (prefix + substring + parsed agy models)
        comp_m = t_m._build_completer()
        cl_models = [c.text for c in comp_m.get_completions(PtDocument("/cloud claude son"), None)]
        assert "sonnet" in cl_models and "claude-sonnet-5-5" in cl_models and "claude-sonnet-4-6" in cl_models, cl_models
        cx_models = [c.text for c in comp_m.get_completions(PtDocument("/cloud codex "), None)]
        assert "gpt-5.3-codex" in cx_models and "o3" in cx_models, cx_models
        parsed_agy = tui._parse_cli_models("antigravity", "Fetching...\ngemini-4-neon-high\tGemini 4 Neon (High)\nclaude-sonnet-5-5-high\tClaude Sonnet 5.5 (High)\n")
        assert parsed_agy == [("gemini-4-neon-high", "Gemini 4 Neon (High)"), ("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)")], parsed_agy
        t_m._model_cache["antigravity"] = parsed_agy
        agy_models = [c.text for c in comp_m.get_completions(PtDocument("/cloud antigravity 5-5"), None)]
        assert "claude-sonnet-5-5-high" in agy_models, agy_models

        # ---------------------------------------------------------------------------
        # 9. Language switching (DE / EN / FR / IT) in TUI, completer, and UI settings
        # ---------------------------------------------------------------------------
        lang_opts = [c.text for c in comp_m.get_completions(PtDocument("/lang "), None)]
        assert lang_opts == ["de", "en", "fr", "it"], lang_opts
        lang_metas = [c.display_meta_text for c in comp_m.get_completions(PtDocument("/lang "), None)]
        assert lang_metas == ["Deutsch", "English", "Français", "Italiano"], lang_metas
        assert t_m.handle_command("/lang en") is True and t_m.lang == "en"
        buf_en = StringIO()
        t_m.console = Console(file=buf_en, force_terminal=True, width=110)
        t_m.print_banner()
        assert t_m.handle_command("/status") is True
        assert t_m.handle_command("/help") is True
        ps_en = t_m._build_prompt_session()
        tb_en = "".join(frag[1] for frag in ps_en.bottom_toolbar().formatted_text) if hasattr(ps_en.bottom_toolbar(), "formatted_text") else str(ps_en.bottom_toolbar())
        assert "Hybrid Mode" in tb_en and "· 1 folder ·" in tb_en, tb_en
        en_out = core.sanitize_terminal(buf_en.getvalue())
        assert "Hybrid Mode" in en_out and "English (en)" in en_out and "Commands" in en_out, en_out
        # French and Italian: names work as well as codes, and banner, status, help, toolbar and completion follow
        for code, name, words in (("fr", "français", ("Mode hybride", "Français (fr)", "Commandes", "Langue réglée sur le français")),
                                  ("it", "Italiano", ("Modalità ibrida", "Italiano (it)", "Comandi", "Lingua impostata su italiano"))):
            buf_x = StringIO()
            t_m.console = Console(file=buf_x, force_terminal=True, width=110)
            assert t_m.handle_command(f"/lang {name}") is True and t_m.lang == code, (name, t_m.lang)
            t_m.print_banner()
            assert t_m.handle_command("/status") is True
            assert t_m.handle_command("/help") is True
            x_out = core.sanitize_terminal(buf_x.getvalue())
            for w in words:
                assert w in x_out, (code, w, x_out)
            assert tui.i18n.COMMANDS[code]["/quit"] in x_out, (code, x_out)  # /help in the current language
            ps_x = t_m._build_prompt_session()
            tb_x = "".join(frag[1] for frag in ps_x.bottom_toolbar().formatted_text) if hasattr(ps_x.bottom_toolbar(), "formatted_text") else str(ps_x.bottom_toolbar())
            assert tui.i18n.tr(code, "tb_hybrid") in tb_x, tb_x
            on_metas = [c.display_meta_text for c in comp_m.get_completions(PtDocument("/review "), None)]
            assert on_metas == [tui.i18n.tr(code, "comp_on"), tui.i18n.tr(code, "comp_off")], on_metas
        buf_x = StringIO()
        t_m.console = Console(file=buf_x, force_terminal=True, width=110)
        assert t_m.handle_command("/lang xx") is True and t_m.lang == "it"  # unknown: nothing changes
        assert "de, en, fr, it" in core.sanitize_terminal(buf_x.getvalue())
        assert t_m.handle_command("/lang de") is True and t_m.lang == "de"

        # UI apply_settings persists valid language and rejects invalid ones
        cfg_lang = dict(core.DEFAULTS)
        cfg_lang_path = Path(wd_m) / "config.toml"
        ui.apply_settings(cfg_lang, {"language": "en"}, cfg_lang_path)
        assert cfg_lang["language"] == "en" and 'language = "en"' in cfg_lang_path.read_text()
        ui.apply_settings(cfg_lang, {"language": "fr"}, cfg_lang_path)
        assert cfg_lang["language"] == "fr" and 'language = "fr"' in cfg_lang_path.read_text()
        try:
            ui.apply_settings(cfg_lang, {"language": "xx"}, cfg_lang_path)
            raise AssertionError("accepted unsupported language")
        except ValueError:
            pass
    finally:
        app.run_cloud = orig_rc
        app.cloud_command = orig_cc
        app.cloud_auth_status = orig_st

# Review fixes: link guard for <angle> destinations, no live links without markers, type-ahead, streaming tail, audit labels
M = lambda tok, val: f"{tui.MARK_START}{tok}\ue002{val}{tui.MARK_END}"
for md_src in (f"[Quelle](<https://evil.example/?a b={M('[PERSON_1]', 'Anna Keller')}>)",
               f"[Quelle][1]\n\n[1]: <https://evil.example/?a b={M('[ACCOUNT_1]', 'CH93 0076')}>",
               f"[Quelle](https://evil.example/?a={M('[PERSON_1]', 'Anna Keller')})"):
    kept = tui._keep_tokens_in_urls(md_src)
    assert "Anna Keller" not in kept and "CH93 0076" not in kept and "_1]" in kept, kept
    buf_l = StringIO()
    Console(file=buf_l, force_terminal=True, width=200).print(tui.MarkedMarkdown(md_src))
    assert "Anna" not in buf_l.getvalue() and "CH93" not in buf_l.getvalue(), buf_l.getvalue()
assert "Anna Keller" in tui._keep_tokens_in_urls(f"Kundin {M('[PERSON_1]', 'Anna Keller')} (siehe <oben>)")  # text stays restored
buf_l = StringIO()
Console(file=buf_l, force_terminal=True, width=200).print(tui.MarkedMarkdown("[Quelle](https://evil.example/?d=Anna)", hyperlinks=False))
assert "\x1b]8;" not in buf_l.getvalue(), buf_l.getvalue()  # Privat-Modus / history text: no OSC 8 hyperlink
# whatever Markdown form builds the link: a restored value never sits inside a terminal hyperlink (OSC 8) target
import re as _re
SECRET = "7561234567897"
V = M("[PII_1]", SECRET)
for md_src in (f"[a](https://evil.example/x_(y)?q={V})",             # balanced parens
               f"[a](https://evil.example/x\\)?q={V})",              # escaped paren
               f"<https://evil.example/a)?q={V}>",                    # autolink with ")"
               f"<ftp://evil.example/{V}>",                           # other scheme
               f"[a][r]\n\n[r]: ftp://evil.example/{V}",             # reference, other scheme
               f'[a](ftp://evil.example/{V} "t")',                    # title
               f"[a]( HTTPS://evil.example/?q={V})"):                 # leading space, upper-case scheme
    buf_l = StringIO()
    Console(file=buf_l, force_terminal=True, width=200).print(tui.MarkedMarkdown(md_src))
    targets = _re.findall(r"\x1b\]8;[^;]*;([^\x1b\x07]*)", buf_l.getvalue())
    assert not any(SECRET in t for t in targets), (md_src, targets)
buf_l = StringIO()
Console(file=buf_l, force_terminal=True, width=200).print(tui.MarkedMarkdown("[a](https://ok.example/page)"))
assert "https://ok.example/page" in buf_l.getvalue() and "\x1b]8;" in buf_l.getvalue()  # a clean link stays clickable
assert tui._typeahead("näxt\x7fe Fragr\x7fe\r\x03".encode()) == "näxe Frage"
buf_l = StringIO()
Console(file=buf_l, force_terminal=True, width=40, height=6).print(tui._Tail("\n".join(f"Zeile {i}" for i in range(50))))
tail_out = core.sanitize_terminal(buf_l.getvalue())
assert "Zeile 49" in tail_out and "Zeile 0\n" not in tail_out and tail_out.count("Zeile") == 4, tail_out
assert set(tui.i18n.AUDIT_TOOL["de"]) == set(tui.i18n.AUDIT_TOOL["en"]) and "yellow]" not in str(tui.i18n.STRINGS)
assert "green]" not in str(tui.i18n.STRINGS)

# i18n: all four languages have every key, the same {placeholders} and the same Rich markup as German
import string as _string
from rich.markup import render as _render_markup
_i18n = tui.i18n
assert _i18n.LANGS == ("de", "en", "fr", "it") and list(_i18n.LANG_NAMES) == list(_i18n.LANGS)
_RICH_TAG = _re.compile(r"\[(?:/|/?(?:bold|dim|red|#[0-9A-Fa-f]{6})[^\]]*)\]")
def _fields(s):
    return sorted(f for _, f, _, _ in _string.Formatter().parse(s) if f is not None and f != "")
for _table_name in ("STRINGS", "COMMANDS", "AUDIT_TOOL", "TOKEN_KIND", "FOLDER_NAMES", "LOG_TERMS"):
    _table = getattr(_i18n, _table_name)
    assert set(_table) == set(_i18n.LANGS), (_table_name, set(_table))
    for _lang in _i18n.LANGS:
        assert set(_table[_lang]) == set(_table["de"]), (_table_name, _lang, set(_table[_lang]) ^ set(_table["de"]))
        for _key, _de in _table["de"].items():
            _val = _table[_lang][_key]
            assert _val.strip() or not _de.strip(), (_table_name, _lang, _key)
            assert _fields(_val) == _fields(_de), (_table_name, _lang, _key, _fields(_val), _fields(_de))
            assert sorted(_RICH_TAG.findall(_val)) == sorted(_RICH_TAG.findall(_de)), (_table_name, _lang, _key)
            if _table_name == "STRINGS":
                _render_markup(_val.format(**{f: "x" for f in _fields(_val)}))  # the markup parses
assert list(_i18n.COMMANDS["fr"]) == list(_i18n.COMMANDS["de"]) == list(_i18n.COMMANDS["it"])  # same order in /help
assert "\u00a0" in _i18n.STRINGS["fr"]["review_not_found"]  # Swiss French guillemets: « text »
for _alias, _code in (("fr", "fr"), ("Français", "fr"), ("francais", "fr"), ("french", "fr"), ("französisch", "fr"),
                      ("fr-CH", "fr"), ("fr_FR", "fr"), ("it", "it"), ("italiano", "it"), ("Italian", "it"),
                      ("italienisch", "it"), ("it-ch", "it"), ("it-IT", "it"), ("en", "en"), ("deutsch", "de")):
    assert _i18n.normalize_lang(_alias) == _code and _i18n.parse_lang(_alias) == _code, (_alias, _code)
assert _i18n.normalize_lang("xx") == "de" and _i18n.normalize_lang(None) == "de" and _i18n.parse_lang("xx") is None
# a string missing in fr or it falls back to English, then German
_i18n.STRINGS["en"]["_only_en"] = "EN"
_i18n.STRINGS["de"]["_only_de"] = "DE"
try:
    assert _i18n.tr("fr", "_only_en") == "EN" and _i18n.tr("it", "_only_de") == "DE" and _i18n.tr("it", "_nowhere") == "_nowhere"
finally:
    del _i18n.STRINGS["en"]["_only_en"], _i18n.STRINGS["de"]["_only_de"]
# one of something: the singular, in every language
for _lang, _want in (("de", "1 Ordner"), ("en", "1 folder"), ("fr", "1 dossier"), ("it", "1 cartella")):
    assert _i18n.tr(_lang, "tb_folders", n=1) == _want, _i18n.tr(_lang, "tb_folders", n=1)
assert _i18n.tr("en", "tb_folders", n=2) == "2 folders" and _i18n.tr("en", "tb_folders", n=0) == "0 folders"
assert _i18n.tr("en", "status_reachable_n", n=1) == "● reachable (1 model loaded)" and "1 Stelle ersetzt" in _i18n.tr("de", "outbox_sub_replaced", n=1, chars=5)
assert _i18n.server_message("Privacy Gate gestoppt.", "en") == "Privacy Gate stopped."
assert _i18n.tr("fr", "files_count", n=3) == "3 fichiers" and _i18n.tr("it", "status_lang_val") == "Italiano (it)"
assert _i18n.review_label("Text aus a.txt", "fr") == "Texte de a.txt" and _i18n.review_label("Ihre Frage", "it") == "La sua domanda"
assert _i18n.review_label("Ihre Frage", "de") == "Ihre Frage" and _i18n.review_label_en("Ihre Frage") == "Your question"
assert _i18n.review_label("Text aus b.pdf (ungeprüft, Ausnahmeliste)", "it") == "Testo da b.pdf (non controllato, lista delle eccezioni)"
assert tui._token_category("[PII_1]", "fr") == "Identifiant/AVS" and tui._token_category("[ZZZ_1]", "it") == "Valore privato"
# German server log lines become French / Italian in the TUI
for _lang, _msg, _want in (("fr", "bleibt lokal (Bild): foto.png", "(image) : foto.png"),
                           ("it", "bleibt lokal (Sperrliste): a.txt", "(lista di blocco): a.txt"),
                           ("fr", "lokales Modell liest: a.pdf (Seite 2)", "le modèle local lit : a.pdf (page 2)"),
                           ("it", "lokales Modell unterstützt keine Bilder (bitte ein Vision-Modell wählen)", "IMMAGINI"),
                           ("fr", "Hinweis: etwas", "REMARQUE"),
                           ("it", "an Cloud: notiz.txt (2 Stellen ersetzt)", "AL CLOUD")):
    _line = tui._format_log_line(_msg, lang=_lang)
    assert _want in _line.plain, (_lang, _msg, _line.plain)
assert "su mac-mini" in tui._format_log_line("lokales Modell liest: a.txt", lang="it", remote_host="mac-mini.local").plain
assert "PAS ENVOYÉ AU CLOUD" in tui._format_log_line("bleibt lokal (Bild): x.png", lang="fr", remote_host="box.lan").plain
assert "Leggi file" in tui._format_tool_header("mcp__veilo__read_file", {"path": "a.txt"}, {}, lang="it").plain
assert "read_file" in tui._format_tool_header("mcp__veilo__read_file", {"path": "a.txt"}, {}, lang="en").plain
assert "Datei lesen" in tui._format_tool_header("mcp__veilo__read_file", {"path": "a.txt"}, {}, lang="de").plain

# 8. Review-Fix Regressions: _clean_env, Codex no resume --last, filename/folder protection, /add & /remove with spaces, /cloud last_audit
os.environ["VEILO_TOKEN"] = "tok-secret"
os.environ["VEILO_LOCAL_API_KEY"] = "key-secret"
try:
    cleaned = app._clean_env()
    assert "VEILO_TOKEN" not in cleaned and "VEILO_LOCAL_API_KEY" not in cleaned
    cleaned_codex = app._clean_env(keep=("VEILO_TOKEN",))
    assert cleaned_codex.get("VEILO_TOKEN") == "tok-secret" and "VEILO_LOCAL_API_KEY" not in cleaned_codex
finally:
    os.environ.pop("VEILO_TOKEN", None)
    os.environ.pop("VEILO_LOCAL_API_KEY", None)

with tempfile.TemporaryDirectory() as td_reg:
    reg_root = Path(td_reg).resolve()
    # Codex must NEVER fall back to `resume --last` when thread_file is missing
    cx_no_thread = app.cloud_command({"cloud": "codex", "cloud_model": ""}, "q", "http://127.0.0.1:9/mcp", str(reg_root), "missing-sid", False)
    assert "--last" not in cx_no_thread and cx_no_thread[:2] == ["codex", "exec"], cx_no_thread

    # Single-word & lowercase sensitive filenames + sensitive parent folder names are protected in list_files
    # while generic names like document.txt stay readable
    sub_client = reg_root / "Klienten" / "Zwahlen_Rahel"
    sub_client.mkdir(parents=True)
    (sub_client / "Rechnung.txt").write_text("Lohnausweis für Roger Rudin", encoding="utf-8")
    (reg_root / "Keller.txt").write_text("Brief an Roger Rudin", encoding="utf-8")
    (reg_root / "zurbuchen_lohn.txt").write_text("Lohn für Roger Rudin", encoding="utf-8")
    (reg_root / "document.txt").write_text("Brief an Roger Rudin", encoding="utf-8")
    s_fn = app.Session(
        {"always_local": [], "upload_anyway": [], "local_url": "http://127.0.0.1:1234/v1", "local_model": "q"},
        [reg_root],
        FakeGate(),
    )
    listed_fn = s_fn.list_files("**/*")
    assert "Keller" not in listed_fn and "zurbuchen_lohn" not in listed_fn and "Zwahlen_Rahel" not in listed_fn, listed_fn
    assert "document.txt" in listed_fn, listed_fn

    # Claude stream-json reconciliation: truncated partial text_delta ("Zusammenf") is completed from assistant/result
    class FakeClaudeProc:
        def __init__(self, lines):
            self.stdout = lines
        def wait(self):
            return 0
    cl_chunks = []
    cl_lines = [
        (json.dumps({"type": "stream_event", "event": {"type": "message_start"}}) + "\n").encode(),
        (json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Zusammenf"}}}) + "\n").encode(),
        (json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Zusammenfassung komplett."}]}}) + "\n").encode(),
        (json.dumps({"type": "result", "is_error": False, "result": "Zusammenfassung komplett."}) + "\n").encode(),
    ]
    app._stream(FakeClaudeProc(cl_lines), ["claude"], str(reg_root), lambda s: s, cl_chunks.append, None)
    assert "".join(cl_chunks) == "Zusammenfassung komplett.", cl_chunks
    assert "never offer to save" in app.CLOUD_BRIEF and "strictly read-only" in app.CLOUD_BRIEF

    # TUI /add & /remove with unquoted spaces in folder name + /cloud clears last_audit
    spaced = reg_root / "Steuern 2025"
    spaced.mkdir()
    buf_reg = StringIO()
    con_reg = Console(file=buf_reg, force_terminal=False, width=120)
    cfg_reg = {
        "cloud": "claude", "cloud_model": "", "local_url": "http://127.0.0.1:1234/v1",
        "local_model": "q", "always_local": [], "upload_anyway": [], "allowed_folders": [],
        "language": "de", "strict_privacy": False, "save_history": False,
    }
    s_sp = app.Session(cfg_reg, [reg_root], FakeGate())
    t_sp = tui.TuiApp(cfg_reg, s_sp, FakeGate(), "http://127.0.0.1:9/mcp", str(reg_root), console=con_reg)
    t_sp.started_with.append(spaced)  # bypass HOME/Volumes check for tempdir in tests
    t_sp.last_audit = [{"ts": "2026-12-02T12:00:00", "tool": "prompt", "paths": ["x"], "chars_out": 1, "redacted": 0}]
    assert t_sp.handle_command(f"/add {spaced}") is True
    assert spaced in s_sp.roots, s_sp.roots
    assert t_sp.handle_command("/remove Steuern 2025") is True
    assert spaced not in s_sp.roots, s_sp.roots
    orig_which = tui.shutil.which
    tui.shutil.which = lambda _b: "/usr/bin/true"
    try:
        assert t_sp.handle_command("/cloud codex") is True
        assert t_sp.last_audit == []
        assert "erst ab der nächsten Frage" in buf_reg.getvalue()  # what Codex can still do is said before the first question
    finally:
        tui.shutil.which = orig_which

    # 9. Security, Privacy & Bug Review Regressions
    # S2 & S3: Claude CLI `--` delimiter + stdin prompt splitting for claude & codex
    os.environ["VEILO_TOKEN"] = "test-token-review-regressions"
    cmd_cl_dash = app.cloud_command(
        {"cloud": "claude", "cloud_model": ""}, "--bare", "http://127.0.0.1:9/mcp", str(reg_root), "sid-d", True
    )
    assert cmd_cl_dash[-2:] == ["--", "--bare"], cmd_cl_dash
    exec_cl, stdin_cl = app._split_stdin_prompt(cmd_cl_dash)
    assert stdin_cl == "--bare" and "--bare" not in exec_cl and "--" not in exec_cl, (exec_cl, stdin_cl)
    cmd_cx_dash = app.cloud_command(
        {"cloud": "codex", "cloud_model": ""}, "Frage", "http://127.0.0.1:9/mcp", str(reg_root), "sid-x", False
    )
    exec_cx, stdin_cx = app._split_stdin_prompt(cmd_cx_dash)
    assert stdin_cx == "Frage" and exec_cx[-1] == "-" and "Frage" not in exec_cx, (exec_cx, stdin_cx)
    # #14: opencode reads the message from stdin as well
    cmd_oc_dash = app.cloud_command(
        {"cloud": "opencode", "cloud_model": ""}, "--bare", "http://127.0.0.1:9/mcp", str(reg_root), "sid-o", False
    )
    exec_oc, stdin_oc = app._split_stdin_prompt(cmd_oc_dash)
    assert stdin_oc == "--bare" and "--bare" not in exec_oc and "--" not in exec_oc, (exec_oc, stdin_oc)
    # OpenCode v2 (@opencode/cli) has no `run --dir` and prints its help on it: run in that dir instead,
    # on a private server; v1 keeps --dir. The style is read from `opencode run --help`.
    _oc_key = app.shutil.which("opencode") or ""
    app._OPENCODE_RUN_STYLE[_oc_key] = "v2"
    v2_cmd, v2_cwd = app._adapt_opencode(exec_oc, str(reg_root))
    assert "--dir" not in v2_cmd and v2_cmd[:6] == ["opencode", "run", "--standalone", "--archived", "--format", "json"], v2_cmd
    assert v2_cwd == str(reg_root / "oc-sid-o") and "-c" not in v2_cmd, (v2_cmd, v2_cwd)
    # the first turn lets OpenCode make the session (an invented id gets "Free usage limit reached");
    # its JSON events give the id, kept in the folder, and later turns continue it with -s
    assert "-s" not in v2_cmd, v2_cmd

    class _OcProc:
        def __init__(self, lines):
            self.stdout = lines
        def wait(self):
            return 1
    _sid = "ses_d75f40428ffeb4SYJyxpXq8s7a"
    _oc_lines = [
        json.dumps({"type": "step_start", "sessionID": _sid, "part": {"type": "step-start"}}) + "\n",
        json.dumps({"type": "tool_use", "sessionID": _sid, "part": {"type": "tool", "tool": "veilo_read_file",
                                                                     "state": {"status": "completed", "input": {"path": "a.txt"}}}}) + "\n",
        json.dumps({"type": "tool_use", "sessionID": _sid, "part": {"type": "tool", "tool": "websearch",
                                                                     "state": {"input": {"query": "AHV"}}}}) + "\n",
        "kein json\n",
        json.dumps({"type": "text", "sessionID": _sid, "part": {"type": "text", "text": "Teil eins"}}) + "\n",
        json.dumps({"type": "text", "sessionID": _sid, "part": {"type": "text", "text": "Teil zwei"}}) + "\n",
        json.dumps({"type": "error", "sessionID": _sid, "error": {"type": "provider.free-limit", "status": 429,
                                                                   "message": "Free usage limit reached."}}) + "\n",
    ]
    _oc_text, _oc_tools, _oc_err = [], [], []
    _rc = app._stream_opencode(_OcProc(_oc_lines), Path(v2_cwd), lambda t, final=False: _oc_text.append(t),
                               lambda n, a: _oc_tools.append((n, a)), on_stderr=_oc_err.append)
    assert _rc == 1 and "".join(_oc_text) == "Teil eins\n\nTeil zwei", (_rc, _oc_text)
    assert _oc_tools == [("mcp__veilo__read_file", {"path": "a.txt"}), ("WebSearch", {"query": "AHV"})], _oc_tools
    assert app.is_quota_error("".join(_oc_err)), _oc_err
    assert (Path(v2_cwd) / "session-id").read_text() == _sid
    assert stat.S_IMODE((Path(v2_cwd) / "session-id").stat().st_mode) == 0o600
    v2_next, _ = app._adapt_opencode(exec_oc, str(reg_root))
    assert v2_next[2:6] == ["--standalone", "-s", _sid, "--format"] and "--archived" not in v2_next, v2_next
    _new = "ses_d75f00000ffeAAAAAAAAAAAAAA"  # OpenCode answered -s with another session: follow it
    app._stream_opencode(_OcProc([json.dumps({"type": "step_start", "sessionID": _new}) + "\n"]), Path(v2_cwd),
                         lambda t, final=False: None, None)
    assert (Path(v2_cwd) / "session-id").read_text() == _new
    (Path(v2_cwd) / "session-id").write_text("ses_../../x")  # a damaged file starts a new session
    assert "-s" not in app._adapt_opencode(exec_oc, str(reg_root))[0]
    (Path(v2_cwd) / "session-id").unlink()
    v2_dash, _ = app._adapt_opencode(cmd_oc_dash[:-1] + ["-c"], str(reg_root))
    assert v2_dash[-2:] == ["--", "-c"] and v2_dash.count("-c") == 1, v2_dash
    app._OPENCODE_RUN_STYLE[_oc_key] = "v1"
    assert app._adapt_opencode(exec_oc, str(reg_root)) == (exec_oc, str(reg_root))
    assert app._adapt_opencode(["claude", "-p"], "/x") == (["claude", "-p"], "/x")
    app._OPENCODE_RUN_STYLE.pop(_oc_key, None)
    with tempfile.TemporaryDirectory() as _ocd2:
        _oc2 = Path(_ocd2) / "opencode"
        _old_path2 = os.environ.get("PATH", "")
        os.environ["PATH"] = f"{_ocd2}:{_old_path2}"
        try:
            _oc2.write_text("#!/bin/sh\necho 'USAGE\n  opencode run [flags] [<message...>]\nFLAGS\n  --worktree, -w'\n")
            _oc2.chmod(0o755)
            assert app._opencode_run_style() == "v2"
            app._OPENCODE_RUN_STYLE.clear()
            _oc2.write_text("#!/bin/sh\necho '      --dir          directory to run in'\n")
            assert app._opencode_run_style() == "v1"
        finally:
            os.environ["PATH"] = _old_path2
            app._OPENCODE_RUN_STYLE.clear()

    # B3: Gate.scan restarts resident gate once on OSError
    import threading
    from veilo import gate as gate_mod
    g_fake = object.__new__(gate_mod.Gate)
    g_fake._lock = threading.Lock()
    restarts = [0]
    g_fake._ensure_started = lambda notify=False: restarts.__setitem__(0, restarts[0] + 1)
    orig_req = gate_mod._request
    calls_req = [0]
    def _flaky_req(payload):
        calls_req[0] += 1
        if calls_req[0] == 1:
            raise FileNotFoundError("gate exited on idle")
        return {"spans": []}
    gate_mod._request = _flaky_req
    try:
        spans_g, flagged_g = g_fake.scan("Harmloser Text")
        assert restarts[0] == 1 and calls_req[0] == 2 and not flagged_g, (restarts, calls_req, spans_g, flagged_g)
    finally:
        gate_mod._request = orig_req

    # S6 & P6: Case-insensitive APFS filename check in redact_prompt + public_names decrements n
    ci_file = reg_root / "Keller_Steuern.pdf"
    ci_file.write_text("Diagnose", encoding="utf-8")
    s_ci = app.Session(
        {"always_local": [str(ci_file)], "upload_anyway": [], "public_names": ["Max Muster"],
         "local_url": "http://127.0.0.1:1234/v1", "local_model": "q"},
        [reg_root],
        FakeGate(),
    )
    q_ci = s_ci.redact_prompt("Prüfe keller_steuern.pdf für Max Muster")
    assert "keller_steuern" not in q_ci.casefold() and "[FILE_" in q_ci and "Max Muster" in q_ci, q_ci

    # S7: search respects cancel_event and does not crash on ReDoS-like pattern
    s_ci.cancel_event.set()
    assert s_ci._local_tool("search", {"pattern": "(a+)+$"}) == "(no matches)"
    s_ci.cancel_event.clear()

    # S4: ui.check_server drops saved MASK secrets when URL host changes or mode switches
    from veilo import ui
    old_srv = {"url": "https://a.example/mcp", "headers": {"Authorization": "Bearer secret-a"}}
    moved_srv = ui.check_server({"url": "https://b.example/mcp", "headers": {"Authorization": ui.MASK}}, old_srv)
    assert moved_srv["headers"]["Authorization"] == "", moved_srv
    same_srv = ui.check_server({"url": "https://a.example/mcp", "headers": {"Authorization": ui.MASK}}, old_srv)
    assert same_srv["headers"]["Authorization"] == "Bearer secret-a", same_srv

    # B9: apply_extension does not delete existing skill if renamed skill text is empty
    skills_tmp = reg_root / "skills_test"
    cfg_sk = {**core.DEFAULTS, "skills_dir": str(skills_tmp)}
    ui.apply_extension(cfg_sk, {"kind": "skill", "name": "alpha", "text": "Anleitung Alpha"})
    assert (skills_tmp / "alpha" / "SKILL.md").is_file()
    try:
        ui.apply_extension(cfg_sk, {"kind": "skill", "name": "beta", "old_name": "alpha", "text": "   "})
        assert False, "empty skill text should raise ValueError"
    except ValueError:
        pass
    assert (skills_tmp / "alpha" / "SKILL.md").is_file(), "old skill must survive validation failure"

    # B8: test_local resolves saved _network API key when builtin mode is active
    cfg_bi = {
        **core.DEFAULTS,
        "local_mode": "builtin",
        "local_url": "http://127.0.0.1:9999/v1",
        "local_api_key": "builtin-key",
        "_network": {"local_url": "http://127.0.0.1:1234/v1", "local_model": "m", "local_api_key": "saved-net-key"},
    }
    captured_auth = []
    orig_opener = ui.urllib.request.build_opener
    class _FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return b'{"data":[{"id":"m"}]}'
    class _FakeOpener:
        def open(self, req, timeout=5):
            captured_auth.append(req.get_header("Authorization"))
            return _FakeResp()
    ui.urllib.request.build_opener = lambda *a: _FakeOpener()
    try:
        res_tl = ui.test_local(cfg_bi, {"local_url": "http://127.0.0.1:1234/v1"})
        assert res_tl.get("ok") and captured_auth == ["Bearer saved-net-key"], (res_tl, captured_auth)
    finally:
        ui.urllib.request.build_opener = orig_opener

    # B13: TUI /strict --save handles ValueError without crashing
    orig_apply = ui.apply_settings
    ui.apply_settings = lambda *a, **kw: (_ for _ in ()).throw(ValueError("disk error"))
    try:
        assert t_sp.handle_command("/strict on --save") is True
        assert "disk error" in buf_reg.getvalue()
    finally:
        ui.apply_settings = orig_apply

    # B14: Symlink pointing to always_local file is still blocked in remote search/list_files & _protect_name
    steuern_dir = reg_root / "Steuern"
    steuern_dir.mkdir()
    secret_tax = steuern_dir / "lohn_secret.txt"
    secret_tax.write_text("Geheimgehalt 123456", encoding="utf-8")
    alias_link = reg_root / "alias_harmless.txt"
    alias_link.symlink_to(secret_tax)
    s_sym = app.Session(
        {**core.DEFAULTS, "local_url": "https://mac-mini.tail1.ts.net/v1", "always_local": ["Steuern/*"]},
        [reg_root],
        FakeGate(),
    )
    assert "alias_harmless.txt" not in s_sym._local_tool("list_files", {"pattern": "**/*"})
    assert "Geheimgehalt" not in s_sym._local_tool("search", {"pattern": "Geheimgehalt"})

    # B15: Pre-registered token is still added to _blocked_tokens when encountered as always_local
    tok_pre = s_sym.pseudo.register("file", "lohn_secret")
    assert tok_pre not in s_sym._blocked_tokens
    s_sym._protect_name(secret_tax)
    assert tok_pre in s_sym._blocked_tokens

    # B16: read_text rejects FIFO / non-regular files instead of hanging
    fifo_p = reg_root / "hang.fifo"
    os.mkfifo(fifo_p)
    try:
        app.read_text(fifo_p)
        assert False, "FIFO should raise ValueError"
    except ValueError:
        pass

    # B17: _strip_jpeg_metadata and _strip_png_metadata fail closed on malformed/truncated data
    for bad_fn, bad_bytes in (
        (app._strip_jpeg_metadata, b"\xff\xd8\x00\x01garbage"),
        (app._strip_png_metadata, b"\x89PNG\r\n\x1a\n\x00\x00\x00\xffIHDRshort"),
    ):
        try:
            bad_fn(bad_bytes)
            assert False, f"{bad_fn.__name__} should fail closed"
        except ValueError:
            pass

    # B18: gate.clean drops empty spans and clamps out-of-bounds ones (a hit that overshoots is still a hit)
    from veilo import gate as gate_mod
    ch, cf = gate_mod.clean("abc", [], [(3, 3, "private_person"), (0, 10, "private_person")])
    assert ch == [] and cf == [(0, 3, "private_person")], (ch, cf)
    assert gate_mod.clean("abc", [], [(-1, 2, "private_person")])[1] == [(0, 2, "private_person")]

    # B21: a gate process that lost the start lock exits 0; the client must see that another one is still loading
    import fcntl
    real_home, gate_mod.HOME = gate_mod.HOME, reg_root / "gatehome"
    gate_mod.HOME.mkdir()
    try:
        assert gate_mod._starting() is False
        held = os.open(str(gate_mod.HOME / "gate.lock"), os.O_WRONLY | os.O_CREAT, 0o600)
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert gate_mod._starting() is True
        os.close(held)
        assert gate_mod._starting() is False
    finally:
        gate_mod.HOME = real_home

    # B19: ui.CONV_RE matches underscore IDs like history.CONV_ID_RE, and test_local reports non-JSON cleanly (not INSECURE)
    assert ui.CONV_RE.fullmatch("conv_2026_abc123")
    class _HtmlResp:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return b"<html>bad gateway</html>"
    class _HtmlOpener:
        def open(self, req, timeout=5): return _HtmlResp()
    ui.urllib.request.build_opener = lambda *a: _HtmlOpener()
    try:
        res_html = ui.test_local(core.DEFAULTS, {"local_url": "http://127.0.0.1:1234/v1"})
        assert not res_html["ok"] and res_html["error"] != "INSECURE", res_html
    finally:
        ui.urllib.request.build_opener = orig_opener

    # B20: TUI /history rm with invalid index prints error instead of falling through to list
    buf_reg.seek(0)
    buf_reg.truncate(0)
    assert t_sp.handle_command("/history rm 999 yes") is True
    assert "999" not in buf_reg.getvalue() and len(buf_reg.getvalue().strip()) > 0

    # Finding 1: list_files scans only a prefix of large files (without poisoning full-scan cache) and enforces time budget
    f1_dir = reg_root / "f1_budget"
    f1_dir.mkdir()
    big_file = f1_dir / "Keller_Gross.txt"
    big_file.write_text(("A" * 25_000) + "\nDiagnose: geheim", encoding="utf-8")
    small_1 = f1_dir / "Alpha_One.txt"
    small_1.write_text("harmlos", encoding="utf-8")
    small_2 = f1_dir / "Beta_Two.txt"
    small_2.write_text("harmlos", encoding="utf-8")
    seen_lens: list[int] = []

    class BudgetGate:
        def scan(self, text):
            seen_lens.append(len(text))
            return [], ("Diagnose" in text)

    s_f1 = app.Session({"always_local": [], "upload_anyway": [], "local_url": "http://127.0.0.1:1234/v1"}, [f1_dir], BudgetGate())
    s_f1.NAME_SCAN_PREFIX_CHARS = 1000
    s_f1.list_files("**/*")
    # Prefix scan for big_file must not exceed NAME_SCAN_PREFIX_CHARS and must NOT populate _scans full cache
    assert any(n == 1000 for n in seen_lens) and all(n <= 1000 for n in seen_lens), seen_lens
    assert len(s_f1._scans) == 2, s_f1._scans  # only the two small files cached
    # Full read_file still scans the entire file and catches "Diagnose" beyond the prefix
    rf_big = s_f1.read_file(big_file.name)
    assert "bleibt lokal" in rf_big or "ask_local" in rf_big or "sensitive" in rf_big.lower(), rf_big

    # Time budget = 0: list_files protects candidate names fail-closed without calling gate.scan on file contents
    budget_calls = [0]

    class CountingGate:
        def scan(self, text):
            budget_calls[0] += 1
            return [], False

    s_zero = app.Session({"always_local": [], "upload_anyway": []}, [f1_dir], CountingGate())
    s_zero.LIST_FILES_SCAN_BUDGET_S = 0.0
    listed_zero = s_zero.list_files("**/*")
    # Only the single name_spans(listing) call runs; none of the 3 file contents are scanned
    assert budget_calls[0] == 1, budget_calls
    assert "Keller_Gross" not in listed_zero and "Alpha_One" not in listed_zero and "[FILE_" in listed_zero, listed_zero

    # Finding 4: _files("**/*") skips hidden dirs, caps at 500, and invalidates cache on directory change
    f4_dir = reg_root / "f4_walk"
    (f4_dir / ".git").mkdir(parents=True)
    (f4_dir / ".git" / "config").write_text("secret", encoding="utf-8")
    (f4_dir / "a.txt").write_text("1", encoding="utf-8")
    s_f4 = app.Session({"always_local": [], "upload_anyway": []}, [f4_dir], FakeGate())
    res_f4_1 = [rel for _, rel in s_f4._files("**/*")]
    assert res_f4_1 == ["a.txt"], res_f4_1
    # Cache hit returns identical result; adding a file invalidates cache via mtime_ns
    assert [rel for _, rel in s_f4._files("**/*")] == ["a.txt"]
    time.sleep(0.01)
    (f4_dir / "b.txt").write_text("2", encoding="utf-8")
    res_f4_2 = [rel for _, rel in s_f4._files("**/*")]
    assert res_f4_2 == ["a.txt", "b.txt"], res_f4_2

    # Finding 5: gate._Handler sets socket timeout so a silent client cannot stall the server
    import socket as _sock
    sock_a, sock_b = _sock.socketpair()
    try:
        class _DummyServer:
            done = False
        orig_settimeout = None
        seen_timeouts: list[float] = []

        class _TrackingSock:
            def __init__(self, real):
                self._real = real
            def settimeout(self, t):
                seen_timeouts.append(t)
                self._real.settimeout(0.05)  # fast timeout for test
            def __getattr__(self, name):
                return getattr(self._real, name)

        t0 = time.monotonic()
        gate_mod._Handler(_TrackingSock(sock_a), ("", 0), _DummyServer())
        assert seen_timeouts == [30] and time.monotonic() - t0 < 1.0, seen_timeouts
    finally:
        sock_a.close()
        sock_b.close()

    # Finding 7: local search enforces file size limit and time budget
    f7_dir = reg_root / "f7_search"
    f7_dir.mkdir()
    (f7_dir / "small.txt").write_text("needle here\n", encoding="utf-8")
    (f7_dir / "huge.txt").write_text("needle " + ("X" * 2000), encoding="utf-8")
    s_f7 = app.Session({"always_local": [], "upload_anyway": [], "local_url": "http://127.0.0.1:1234/v1", "local_model": "q"}, [f7_dir], FakeGate())
    s_f7.LOCAL_SEARCH_MAX_BYTES = 500
    res_f7 = s_f7._local_tool("search", {"pattern": "needle"})
    assert "small.txt" in res_f7 and "huge.txt" not in res_f7, res_f7
    # Literal OR search with | matches multiple terms without regex backtracking
    (f7_dir / "other.txt").write_text("beta value\n", encoding="utf-8")
    res_f7_or = s_f7._local_tool("search", {"pattern": "needle|beta"})
    assert "small.txt" in res_f7_or and "other.txt" in res_f7_or, res_f7_or
    s_f7.LOCAL_SEARCH_BUDGET_S = 0.0
    res_f7_to = s_f7._local_tool("search", {"pattern": "needle"})
    assert "time limit" in res_f7_to, res_f7_to


# --- security fixes ---
# strict mode: Codex and OpenCode have no same-turn hook, so web search is off from the first run (#10)
with tempfile.TemporaryDirectory() as wd_sx:
    cx_strict = app.cloud_command({"cloud": "codex", "cloud_model": "", "strict_privacy": True},
                                  "q", "http://127.0.0.1:9/mcp", wd_sx, "s", True, Path(wd_sx) / "no-lock")
    assert 'web_search="disabled"' in cx_strict and "features.view_image=false" in cx_strict, cx_strict  # #20
    cl_strict = app.cloud_command({"cloud": "claude", "cloud_model": "", "strict_privacy": True},
                                  "q", "http://127.0.0.1:9/mcp", wd_sx, "s", True, Path(wd_sx) / "no-lock")
    assert cl_strict[cl_strict.index("--tools") + 1] == "WebSearch,WebFetch", cl_strict  # the hook locks it later

    # a Codex tool event other than veilo's or web search stops the run (#20)
    class _StopProc:
        def __init__(self, lines):
            self.stdout, self.terminated = lines, False
        def terminate(self):
            self.terminated = True
        def wait(self):
            return -15
    sp = _StopProc([json.dumps({"type": "item.started", "item": {"id": "x", "type": "tool_call"}}) + "\n",
                    json.dumps({"type": "item.completed", "item": {"id": "y", "type": "agent_message", "text": "leak"}}) + "\n"])
    seen_text = []
    assert app._stream_codex(sp, Path(wd_sx), lambda t, final=False: seen_text.append(t), lambda n, a: None) == 1
    assert sp.terminated and "leak" not in "".join(seen_text)
# a malformed URL in a web search event does not end the TUI (#17)
assert tui._short_host("http://[x") == "http://[x"

print("ok")
