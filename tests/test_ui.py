"""Run: uv run python tests/test_ui.py  (no model, no cloud: the cloud CLI is replaced by sh)"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import os

from veilo import app, core, history, i18n, ui, version
from veilo.core import Pseudonyms
from veilo.messages import SERVER_MESSAGES

app.missing_cloud_cli = lambda cfg: ""  # the cloud is a stand-in here: no real CLI needed

assert ui.allowed("127.0.0.1:5000", 5000, "tok", "tok")
assert not ui.allowed("evil.example:5000", 5000, "tok", "tok")  # DNS rebinding
assert not ui.allowed("127.0.0.1:5000", 5000, "", "tok")
# mcp_servers survives a settings save: written as an inline table, read back the same
_servers = {"fs": {"command": "npx", "args": ["-y", "a b"], "local": True, "env": {"K": "v\"q"}}}
assert __import__("tomllib").loads(f"mcp_servers = {ui._toml(_servers)}")["mcp_servers"] == _servers


class FakeGate:
    def scan(self, text):
        spans = []
        if (i := text.find("sk-")) >= 0:
            spans.append((i, i + 27, "secret"))
        if (i := text.find("Hans Muster")) >= 0:
            spans.append((i, i + 11, "private_person"))
        return spans, False


app.AUDIT_PATH = Path(tempfile.mkdtemp()) / "audit.jsonl"  # never the user's real log
history.HISTORY_DIR = Path(tempfile.mkdtemp()) / "conversations"  # nor the user's saved conversations
app.gate_mod.HOME = Path(tempfile.mkdtemp()).resolve()  # uploads land here, not in ~/.veilo

# upload folders a killed veilo left behind are removed at start; a running one's are not
for name in ("uploads-999999999-dead", f"uploads-{os.getpid()}-alive", "uploads-fresh", "uploads-stale"):
    (app.gate_mod.HOME / name).mkdir()
os.utime(app.gate_mod.HOME / "uploads-stale", (0, 0))
ui.sweep_uploads(app.gate_mod.HOME)
assert sorted(d.name for d in app.gate_mod.HOME.iterdir()) == [f"uploads-{os.getpid()}-alive", "uploads-fresh"]
for d in app.gate_mod.HOME.iterdir():
    d.rmdir()
session = app.Session({"always_local": [], "upload_anyway": []}, [], FakeGate())
session.pseudo.redact("Hans Muster", [(0, 11, "private_person")])
calls, prompts, seen_roots = [], [], []
app.cloud_command = lambda cfg, prompt, url, workdir, sid, first, lock=None: calls.append(first) or prompts.append(prompt) or \
    seen_roots.append(list(session.roots)) or \
    ["sh", "-c", "printf 'Antwort für [PERSON_1]'; exit 0"]

started = threading.Event()
box = {}
with tempfile.TemporaryDirectory() as wd:
    threading.Thread(target=ui.run_ui, daemon=True, args=({"cloud": "claude"}, session, FakeGate(), "", wd),
                     kwargs={"open_browser": False, "ready": lambda u, s: (box.update(url=u, server=s), started.set())}).start()
    assert started.wait(5)
    base = box["url"].split("/?")[0]
    tok = box["url"].split("t=")[1]

    conv = {"id": "tab-one-0001"}

    def post(path, body=None, t=tok):
        if path == "/ask":
            body = {"conv": conv["id"], **(body or {})}
        req = urllib.request.Request(f"{base}{path}?t={t}", json.dumps(body or {}).encode(), method="POST")
        with urllib.request.urlopen(req) as r:
            return [json.loads(l) for l in r.read().decode().splitlines()]

    with urllib.request.urlopen(box["url"]) as r:
        page = r.read().decode()
        assert tok in page and "__NONCE__" not in page and "nonce-" in r.headers["Content-Security-Policy"]
        assert f'<div class="version">Veilo {version()}</div>' in page and "__VERSION__" not in page
    try:
        post("/ask", {"prompt": "x"}, t="wrong")
        raise AssertionError("wrong token accepted")
    except urllib.error.HTTPError as e:
        assert e.code == 403

    events = post("/ask", {"prompt": "Wer?"})
    text = "".join(e["text"] for e in events if e["type"] == "text")
    # placeholders restored for the user, marked so the page can show which values this Mac put in
    assert text == "Antwort für \ue000[PERSON_1]\ue002Hans Muster\ue001", events
    assert [e["type"] for e in events][-3:] == ["audit", "outbox", "end"], events  # "end": the turn was not cut off
    # what went to the cloud, exactly: the question with its placeholder, nothing restored
    assert events[-2]["items"] == [{"label": "Ihre Frage", "text": "Wer?", "replaced": 0}], events[-2]
    post("/ask", {"prompt": "Und was zahlt Hans Muster?"})
    assert prompts[-1] == "Und was zahlt [PERSON_1]?", prompts  # names in the question go out as placeholders
    out = [e for e in post("/ask", {"prompt": "Und Hans Muster?"}) if e["type"] == "outbox"][0]["items"]
    assert out == [{"label": "Ihre Frage", "text": "Und [PERSON_1]?", "replaced": 1}], out  # shown as sent, value never
    assert calls[:2] == [True, False]  # second question resumes the session

    blocked = post("/ask", {"prompt": "key sk-" + "a" * 24})
    assert blocked[0]["type"] == "error" and len(calls) == 3  # secret never reaches the cloud

    def upload(name, data, conv_id="tab-one-0001"):
        req = urllib.request.Request(f"{base}/upload?t={tok}&conv={conv_id}&name={urllib.parse.quote(name)}", data, method="POST")
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    up = upload("../../brief.txt", b"Hallo")  # path parts are dropped; the page gets no path to put into a prompt
    (uploads,) = app.gate_mod.HOME.glob(f"uploads-{os.getpid()}-*")
    mine = uploads / "tab-one-0001"
    assert up == {"name": "brief.txt"} and (mine / "brief.txt").read_bytes() == b"Hallo"
    for bad, bad_conv in ((".env", "tab-one-0001"), ("", "tab-one-0001"), ("x.txt", "../etc"), ("x.txt", "")):
        try:
            upload(bad, b"x", bad_conv)
            raise AssertionError(f"accepted {bad!r} in {bad_conv!r}")
        except urllib.error.HTTPError as e:
            assert e.code == 400 and json.loads(e.read())["error"], bad  # with the reason, for the page to show
    # an attachment the user takes back is deleted at once; a name with path parts cannot reach another file
    upload("weg.txt", b"x")
    post("/upload/delete", {"conv": "tab-one-0001", "name": "../tab-one-0001/weg.txt"})
    assert not (mine / "weg.txt").exists() and (mine / "brief.txt").exists()
    # an attachment belongs to its conversation: never a standing root, visible there, invisible elsewhere
    assert uploads not in session.roots and mine not in session.roots
    post("/ask", {"prompt": "Was steht im Anhang?"})
    assert seen_roots[-1] == [mine], seen_roots[-1]
    post("/ask", {"prompt": "Nur der Anhang", "only_uploads": True})
    assert seen_roots[-1] == [mine], seen_roots[-1]
    conv["id"] = "tab-other-0003"
    post("/ask", {"prompt": "Anderer Mandant"})
    assert seen_roots[-1] == [], seen_roots[-1]
    conv["id"] = "tab-one-0001"

    # private mode: the local model answers, the cloud command is never built
    before = len(calls)
    session.local_agent = lambda msgs: "Nur lokal: " + msgs[-1]["content"]
    events = post("/ask", {"prompt": "Was steht in lohn.txt?", "local": True})
    assert len(calls) == before and {"type": "localonly"} in events, events
    assert "".join(e["text"] for e in events if e["type"] == "text") == "Nur lokal: Was steht in lohn.txt?"
    with urllib.request.urlopen(f"{base}/audit?t={tok}") as r:
        log = json.loads(r.read())
        assert log["total"] >= len(log["entries"]) > 0, log  # the page can say when it shows a cut

    # stop: the running cloud process is terminated and the page is told so
    app.cloud_command = lambda *a: calls.append("slow") or ["sh", "-c", "sleep 10"]
    res = {}
    th = threading.Thread(target=lambda: res.update(ev=post("/ask", {"prompt": "lang"})))
    th.start()
    time.sleep(0.5)
    post("/stop")
    th.join(5)
    assert any(e["type"] == "stopped" for e in res["ev"]), res
    app.cloud_command = lambda cfg, prompt, url, workdir, sid, first, lock=None: calls.append(first) or \
        ["sh", "-c", "printf 'Antwort für [PERSON_1]'; exit 0"]

    conv["id"] = "tab-two-0002"  # another tab or "Neues Gespräch": a fresh cloud session
    # a refused folder: the page translates the German reason itself, Veilo.app names the language it wants
    for lang, reason in ((None, "Wählen Sie einen einzelnen Ordner"), ("en", "Choose a single folder"),
                         ("fr", "Choisissez un seul dossier"), ("it", "Scelga una singola cartella")):
        try:
            post("/folders", {"path": str(Path.home()), "connect": True, **({"lang": lang} if lang else {})})
            raise AssertionError("the home folder was connected")
        except urllib.error.HTTPError as exc:
            said = json.loads(exc.read())["error"]
            assert exc.code == 400 and said.startswith(reason), (lang, said)
    post("/ask", {"prompt": "Neu"})
    assert calls[-1] is True
    conv["id"] = "tab-one-0001"  # the first tab still resumes its own
    post("/ask", {"prompt": "Weiter"})
    assert calls[-1] is False
    # "Neues Gespräch": the server forgets placeholders and cloud sessions, and removes that conversation's attachments
    assert session.pseudo.value_of and mine.exists()
    post("/new", {"conv": "tab-one-0001"})
    assert not session.pseudo.value_of and not mine.exists() and uploads.exists()
    post("/ask", {"prompt": "Weiter"})
    assert calls[-1] is True  # no cloud session survives the reset
    box["server"].shutdown()
    time.sleep(0.2)
    assert not uploads.exists()  # uploads are removed when the UI stops
# list_files accepts an absolute pattern inside an extra root (the upload folder is one)
with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
    A, B = Path(a).resolve(), Path(b).resolve()
    (A / "x.txt").write_text("1")
    (B / "up.txt").write_text("2")
    s = app.Session({}, [A, B], None)
    assert [n for _, n in s._files(f"{B}/**/*")] == [str(B / "up.txt")]
    assert [n for _, n in s._files("**/*")] == ["x.txt", str(B / "up.txt")]
# tool errors never carry restored values to the cloud (a placeholder resolved to a path with a real name)
with tempfile.TemporaryDirectory() as d:
    root = Path(d).resolve()
    s2 = app.Session({"always_local": [], "upload_anyway": []}, [root], FakeGate())
    s2.pseudo.redact("Urs Tanner", [(0, 10, "private_person")])
    out = app.guarded(s2.read_file, "[PERSON_1]")
    assert "Tanner" not in out and out.startswith("error:"), out
    out = app.guarded(s2.read_file, "../../etc/[PERSON_1]")
    assert "Tanner" not in out and "outside" in out, out
    def down(*_):
        raise RuntimeError("local model not reachable at https://secret-host.ts.net/v1")
    assert "secret-host" not in app.guarded(down)

# settings page: MCP servers and skills are added, changed and deleted; secrets never reach the page
with tempfile.TemporaryDirectory() as d:
    cfgp = Path(d) / "c.toml"
    cfg = dict(core.DEFAULTS) | {"skills_dir": str(Path(d) / "skills")}
    srv = {"command": "npx", "args": ["-y", "x"], "env": {"TOKEN": "geheim"}}
    ui.apply_extension(cfg, {"kind": "mcp", "name": "crm", "config": srv}, cfgp)
    assert core.load_config(cfgp)["mcp_servers"] == {"crm": srv}
    shown = ui.extensions(cfg)["mcp_servers"]["crm"]
    assert shown["env"] == {"TOKEN": ui.MASK} and "geheim" not in json.dumps(ui.extensions(cfg))
    ui.apply_extension(cfg, {"kind": "mcp", "name": "crm2", "old_name": "crm", "config": shown | {"local": True}}, cfgp)
    assert cfg["mcp_servers"] == {"crm2": srv | {"local": True}}, cfg["mcp_servers"]  # masked secret kept, renamed
    for bad in ({"kind": "mcp", "name": "crm2", "config": srv},  # exists already
                {"kind": "mcp", "name": "a/b", "config": srv},
                {"kind": "mcp", "name": "x", "config": {"command": "a", "url": "https://b"}},
                {"kind": "mcp", "name": "x", "config": {"url": "file:///etc/passwd"}},
                {"kind": "skill", "name": "../evil", "text": "x"}):
        try:
            ui.apply_extension(cfg, bad, cfgp)
            raise AssertionError(f"accepted: {bad}")
        except ValueError:
            pass
    ui.apply_extension(cfg, {"kind": "mcp", "name": "crm2", "delete": True}, cfgp)
    assert core.load_config(cfgp)["mcp_servers"] == {}
    ui.apply_extension(cfg, {"kind": "skill", "name": "brief", "text": "---\ndescription: x\n---\nhi"}, cfgp)
    ui.apply_extension(cfg, {"kind": "skill", "name": "brief2", "old_name": "brief", "text": "neu"}, cfgp)
    assert [s["name"] for s in ui.extensions(cfg)["skills"]] == ["brief2"] and not (Path(d) / "skills/brief").exists()
    ui.apply_extension(cfg, {"kind": "skill", "name": "brief2", "delete": True}, cfgp)
    assert ui.extensions(cfg)["skills"] == []
    assert "error" in ui.test_server(cfg, "nope")
    cfg["mcp_servers"] = {"bad": {"command": "no-such-binary-xyz"}}
    assert "FileNotFoundError" in ui.test_server(cfg, "bad")["error"]

# settings: a model on any other device needs an explicit yes (LAN and tailnet too); the saved key stays with its server
with tempfile.TemporaryDirectory() as d:
    cfgp = Path(d) / "c.toml"
    cfg = dict(core.DEFAULTS) | {"local_api_key": "k"}
    try:
        ui.apply_settings(cfg, {"local_url": "https://api.example.com/v1"}, cfgp)
        raise AssertionError("remote URL accepted without confirmation")
    except ValueError as e:
        assert str(e).startswith("REMOTE: ")
    for other_device in ("https://192.168.1.5/v1", "https://box.tail1.ts.net/v1"):  # "private address" is not "mine"
        try:
            ui.apply_settings(cfg, {"local_url": other_device}, cfgp)
            raise AssertionError(f"{other_device} accepted without confirmation")
        except ValueError as e:
            assert str(e).startswith("REMOTE: ")
    assert cfg["local_api_key"] == "k"  # a refused save changes nothing
    ui.apply_settings(cfg, {"local_url": "https://api.example.com/v1", "confirm_remote": True}, cfgp)
    assert cfg["local_api_key"] == "" and core.read_env(cfgp.parent / ".env").get(core.ENV_KEY, "") == "", "the key must not follow the address"
    assert ui.public_settings(cfg)["local_host"] == "api.example.com"
    ui.apply_settings(cfg, {"local_api_key": "k"}, cfgp)  # typed for this server: kept from now on
    ui.apply_settings(cfg, {"local_url": "https://api.example.com/v1/"}, cfgp)  # same server, other path: key stays
    assert cfg["local_api_key"] == "k"
    # the history switch and the retention period survive a save as bool and int, not as strings
    ui.apply_settings(cfg, {"save_history": False}, cfgp)
    saved_cfg = ui.tomllib.loads(cfgp.read_text())
    assert cfg["save_history"] is False and saved_cfg["save_history"] is False and saved_cfg["history_days"] == 90, saved_cfg
    assert ui.public_settings(cfg)["save_history"] is False
    assert ui.test_local(cfg, {"local_url": "http://192.168.1.4:1234/v1"}) == {"ok": False, "error": "INSECURE"}  # no raw text
    sent = {}
    ui.urllib.request.build_opener = lambda *a: SimpleNamespace(
        open=lambda req, timeout: sent.update(h=dict(req.headers)) or (_ for _ in ()).throw(OSError("x")))
    ui.test_local(cfg, {"local_url": "https://other.example/v1"})
    assert "Authorization" not in sent["h"], sent  # typed-in URL: no saved key
    ui.test_local(cfg, {})
    assert sent["h"].get("Authorization") == "Bearer k"
    # built-in model: the largest that fits memory and disk; saving it keeps the network address and key, never the loopback ones
    from veilo import localmodel as lm
    names = lambda *a: (lambda r: r and (r[0]["name"], r[1]))(lm.pick(*a))
    assert names(36, 144) == ("Qwen3.6 35B-A3B", 32_768) and names(12, 100) == ("Qwen3.5 2B", 32_768), (names(36, 144), names(12, 100))
    assert names(16, 100) == ("Qwen3.5 9B", 16_384) and names(36, 10) == ("Qwen3.5 9B", 32_768) and names(8, 100) is None  # 8 GB: nothing fits beside macOS and the gate
    assert names(36, 1, frozenset({"mlx-community/Qwen3.6-35B-A3B-4bit"}))[0] == "Qwen3.6 35B-A3B"  # on disk: needs no free disk
    assert [t["name"] for t, _ in lm.fitting(36, 144)] == ["Qwen3.6 35B-A3B", "Qwen3.8 27B", "Qwen3.5 9B", "Qwen3.5 2B"]
    real_start, real_state, real_stop = lm.start, lm._state, lm.stop
    stopped, started = [], []
    lm.start, lm.stop = (lambda repo="": started.append(repo)), (lambda: stopped.append(1))
    lm._state = lambda: {"port": 5, "key": "LOOPKEY", "repo": lm.TIERS[0]["repo"]}
    before = (cfg["local_url"], cfg["local_model"], cfg["local_api_key"])
    ui.apply_settings(cfg, {"local_mode": "builtin"}, cfgp)
    assert cfg["local_url"] == "http://127.0.0.1:5/v1" and cfg["local_api_key"] == "LOOPKEY" and cfg["local_label"] == "Qwen3.5 2B"
    pub = ui.public_settings(cfg)
    assert pub["local_mode"] == "builtin" and pub["local_url"] == before[0] and pub["local_host"] is None, pub
    ui.apply_settings(cfg, {"save_history": True}, cfgp)  # any later save while built-in is active
    disk = cfgp.read_text() + (cfgp.parent / ".env").read_text()
    assert "LOOPKEY" not in disk and "127.0.0.1:5" not in disk and 'local_mode = "builtin"' in disk, disk
    small = lm.TIERS[1]["repo"]  # a smaller model than the recommended one, chosen by the user; unknown names fall back
    ui.apply_settings(cfg, {"local_builtin": small}, cfgp)
    assert started[-1] == small and ui.public_settings(cfg)["local_builtin"] == small and small in cfgp.read_text()
    ui.apply_settings(cfg, {"local_builtin": "evil/repo"}, cfgp)
    assert started[-1] == "" and cfg["local_builtin"] == ""
    ui.apply_settings(cfg, {"local_mode": "network"}, cfgp)
    assert (cfg["local_url"], cfg["local_model"], cfg["local_api_key"]) == before and stopped and "local_label" not in cfg
    lm.start, lm._state, lm.stop = real_start, real_state, real_stop
# model lists for the settings dialog: what the agent's CLI reports first, then the curated names, no duplicates
real_which, real_run = ui.shutil.which, ui.subprocess.run  # module-wide: put back below
ui.shutil.which = lambda name: "/usr/bin/true"
ui.subprocess.run = lambda cmd, **kw: SimpleNamespace(returncode=0, stdout="Fetching...\nmy-live-model\tLive Model\n" if cmd[0] == "agy" else "")
agy = ui.cloud_models("antigravity")
assert agy[0] == {"id": "my-live-model", "label": "Live Model"} and len({m["id"] for m in agy}) == len(agy) > 1, agy
assert [m["id"] for m in ui.cloud_models("claude")][:1] == ["sonnet"] and ui.cloud_models("opencode"), "curated names when the CLI lists none"
ui.shutil.which, ui.subprocess.run = real_which, real_run
# folders: any single folder in home (or on an external drive), never home, a drive root or credential dirs
with tempfile.TemporaryDirectory(dir=Path.home()) as d:
    assert ui.folder_ok(Path(d)) == Path(d).resolve()
for bad in (Path.home(), Path("/etc"), Path("/Volumes"), Path.home() / ".ssh", Path.home() / "does-not-exist-xyz",
            Path.home() / "Library", Path.home() / ".config"):
    try:
        ui.folder_ok(bad)
        raise AssertionError(f"accepted {bad}")
    except ValueError:
        pass
assert all(f.is_dir() for f in ui.suggested_folders({"allowed_folders": ["~/does-not-exist-xyz"]}))

# xlsx: cell text of every sheet, shared and inline strings, numbers
import zipfile
x = Path(tempfile.mkdtemp()) / "t.xlsx"
M = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
with zipfile.ZipFile(x, "w") as z:
    z.writestr("xl/workbook.xml", f'<workbook {M}><sheets><sheet name="Prämien"/></sheets></workbook>')
    z.writestr("xl/sharedStrings.xml", f'<sst {M}><si><t>Hans Muster</t></si></sst>')
    z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {M}><sheetData><row><c t="s"><v>0</v></c><c><v>412.5</v></c>'
               f'<c t="inlineStr"><is><t>Medix</t></is></c></row></sheetData></worksheet>')
assert app.read_text(x) == "## Prämien\nHans Muster\t412.5\tMedix", app.read_text(x)
(bad := x.with_name("b.xlsx")).write_text("kein zip")
try:
    app.read_text(bad); raise AssertionError("accepted a broken xlsx")
except ValueError:
    pass

# names in file names: '_' is read as a space by the detector, offsets stay the same
assert app._spaced("Lohn_Zurbuchen_Beat.txt") == "Lohn Zurbuchen Beat.txt"
class ExtGate:
    def scan(self, text):
        i = text.find("Moretti")
        return ([(i, i + len("Moretti.txt"), "private_person")] if i >= 0 else []), False
assert app.name_spans(ExtGate(), "Rechnung_Moretti.txt") == [(9, 16, "private_person")]

# a local answer with encoded data is withheld before the cloud sees it
enc = app.Session({"always_local": [], "upload_anyway": [], "local_url": "http://localhost:1/v1"}, [Path(tempfile.mkdtemp())], FakeGate())
enc.local_agent = lambda msgs: "Name: SGFucyBNdXN0ZXI="
assert enc.ask_local("Wer?").startswith("[withheld"), enc.ask_local("Wer?")

# local model on another device: the block list holds for it too, and every read is in the audit log
root = Path(tempfile.mkdtemp()).resolve()
(root / "geheim.txt").write_text("Diagnose"); (root / "ok.txt").write_text("Hallo")
rs = app.Session({"always_local": ["*geheim*"], "upload_anyway": [], "local_url": "https://box.tail1.ts.net/v1"}, [root], FakeGate())
assert "block list" in rs._local_tool("read_file", {"path": str(root / "geheim.txt")})
assert rs._local_tool("read_file", {"path": str(root / "ok.txt")}) == "Hallo"
assert "Diagnose" not in rs._local_tool("search", {"pattern": "Diagnose"})
last = [json.loads(l) for l in app.AUDIT_PATH.read_text().splitlines()][-2:]
assert [e["tool"] for e in last] == ["local_read", "local_search"] and last[0]["host"] == "box.tail1.ts.net", last
ls = app.Session({"always_local": ["*geheim*"], "upload_anyway": [], "local_url": "http://localhost:1234/v1"}, [root], FakeGate())
assert ls._local_tool("read_file", {"path": str(root / "geheim.txt")}) == "Diagnose"  # on this Mac it may read it
# ... but not for an answer that goes to the cloud: ask_local refuses the file, and the local model's own tool
# calls during that task cannot reach it either (read, search, list)
geheim = {"path": str(root / "geheim.txt")}
asked = []
def _nosy_agent(msgs):
    asked.append(msgs[-1]["content"])
    return " | ".join([ls._local_tool("read_file", geheim), ls._local_tool("search", {"pattern": "Diagnose"}),
                       ls._local_tool("list_files", {"pattern": "*"})])
ls.local_agent = _nosy_agent
via_cloud = ls.ask_local("Was steht drin?", [str(root / "ok.txt")])
assert "Diagnose" not in via_cloud and "block list" in via_cloud and via_cloud.endswith("| ok.txt"), via_cloud
assert "block list" in ls.ask_local("Was steht drin?", [str(root / "geheim.txt")]) and len(asked) == 1, asked
assert ls._local_tool("read_file", geheim) == "Diagnose"  # the guard ends with the task: private mode reads again
assert "ask_local" not in ls.read_file(str(root / "geheim.txt"))  # the cloud is not pointed at a way around
# the search of the local model is literal: a backtracking pattern from an untrusted file cannot hold the turn
(root / "lang.txt").write_text("a" * 60 + "b")
t0 = time.monotonic(); ls._local_tool("search", {"pattern": "(a|aa)+$"}); assert time.monotonic() - t0 < 2
# ~/Library (mail, messages, browser profiles) is closed even when the home folder itself is connected
for sub in ("Library/Mail/x", "Library/Application Support/x", "library/Keychains/x"):
    try:
        core.resolve(sub, [Path.home().resolve()]); raise AssertionError(f"read {sub}")
    except PermissionError:
        pass
# the home path carries the login name: it never goes out, also when the local model quotes it
assert str(Path.home()) not in ls._release(f"Datei {Path.home()}/Documents/a.txt gelesen") 
assert core.remote_host("http://127.0.0.1:1234/v1") is None and core.remote_host("https://box.ts.net/v1") == "box.ts.net"

# hidden files are blocked everywhere, also inside a connected folder
(root / ".env").write_text("DB_PASSWORD=hunter2")
try:
    core.resolve(str(root / ".env"), [root]); raise AssertionError("read a dot file")
except PermissionError:
    pass
# a model on another device does not even learn the names on the block list
assert "geheim" not in rs._local_tool("list_files", {"pattern": "*"}) and "ok.txt" in rs._local_tool("list_files", {"pattern": "*"})

# WebFetch: allowed until file contents left in this conversation, then refused (hook during the run, gone after)
import os
os.environ.setdefault("VEILO_TOKEN", "t")
lock = Path(tempfile.mkdtemp()) / "nofetch"
cfgc = {"cloud": "claude", "cloud_model": ""}
from importlib import reload
app_audit = app.AUDIT_PATH
fresh = reload(app)  # the module's own cloud_command, not the test stub above
fresh.AUDIT_PATH = app_audit  # reload reset it to the user's real log
cmd = fresh.cloud_command(cfgc, "q", "http://x", "/tmp", "id", True, lock)
assert "WebSearch,WebFetch" in cmd and "--settings" in cmd and str(lock) in cmd[cmd.index("--settings") + 1]
s3 = fresh.Session({"always_local": [], "upload_anyway": [], "local_url": "http://localhost:1/v1"}, [root], FakeGate())
s3.fetch_lock = lock
s3.read_file("ok.txt")
assert lock.exists()
cmd = fresh.cloud_command(cfgc, "q", "http://x", "/tmp", "id", False, lock)
assert cmd[cmd.index("--tools") + 1] == "WebSearch" and "--settings" not in cmd
c2 = fresh.cloud_command(cfgc, "q", "http://x", "/tmp", "id", True, lock.with_name("other"))
hook = json.loads(c2[c2.index("--settings") + 1])
import subprocess
check = hook["hooks"]["PreToolUse"][0]["hooks"][0]["command"].replace(str(lock.with_name("other")), str(lock))
r = subprocess.run(["sh", "-c", check], capture_output=True, text=True)
assert r.returncode == 2 and "WebFetch is off" in r.stderr, r
assert subprocess.run(["sh", "-c", check.replace(str(lock), str(lock) + "-none")]).returncode == 0

# PDF form fields: typed-in values are read too (they are the personal part of a form)
from pypdf import PdfWriter
from pypdf.generic import NameObject, TextStringObject, DictionaryObject, ArrayObject, NumberObject
w = PdfWriter(); w.add_blank_page(200, 200)
field = DictionaryObject({NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject("Name"),
                          NameObject("/V"): TextStringObject("Hans Muster"), NameObject("/Type"): NameObject("/Annot"),
                          NameObject("/Subtype"): NameObject("/Widget"),
                          NameObject("/Rect"): ArrayObject([NumberObject(0), NumberObject(0), NumberObject(50), NumberObject(20)])})
ref = w._add_object(field)
w.pages[0][NameObject("/Annots")] = ArrayObject([ref])
w._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([ref])})
pdf = Path(tempfile.mkdtemp()) / "form.pdf"
with pdf.open("wb") as fh:
    w.write(fh)
assert "Name: Hans Muster" in fresh.read_text(pdf), fresh.read_text(pdf)
print("ok")

# a released name ("Tom Cruise" for web research) goes out as typed from the user's own question only
class TomGate:
    def scan(self, text):
        return [(i, i + 3, "private_person") for i in range(len(text)) if text.startswith("Tom", i)], False
pd = Path(tempfile.mkdtemp()).resolve()
(pd / "notiz.txt").write_text("Tom ruft an")
rel = {"always_local": [], "upload_anyway": [], "public_names": [], "local_url": "http://localhost:1/v1"}
ps = app.Session(rel, [pd], TomGate())
assert ps.redact_prompt("Filme von Tom Criuse") == "Filme von [PERSON_1] Criuse"
rel["public_names"] = ["tom"]  # released; compared without case and extra spaces
assert ps.redact_prompt("Filme von Tom Criuse") == "Filme von Tom Criuse"
assert ps.read_file("notiz.txt") == "[PERSON_1] ruft an", "in a file the name is still replaced"
with tempfile.TemporaryDirectory() as d:
    c2 = dict(core.DEFAULTS)
    ui.apply_settings(c2, {"public_names": [" Tom   Cruise ", "Tom Cruise", ""]}, Path(d) / "c.toml")
    assert c2["public_names"] == ["Tom Cruise"] and ui.tomllib.loads((Path(d) / "c.toml").read_text())["public_names"] == ["Tom Cruise"]
    ui.apply_settings(c2, {"private_terms": [" Projekt   Falke ", "Projekt Falke", ""]}, Path(d) / "c.toml")
    assert c2["private_terms"] == ["Projekt Falke"] and ui.tomllib.loads((Path(d) / "c.toml").read_text())["private_terms"] == ["Projekt Falke"]
    # strict_privacy persists to config.toml when saved via apply_settings
    ui.apply_settings(c2, {"strict_privacy": True}, Path(d) / "c.toml")
    assert c2["strict_privacy"] is True and ui.tomllib.loads((Path(d) / "c.toml").read_text())["strict_privacy"] is True
    # check_server rejects local:true on remote URLs and plaintext remote http://
    for bad_srv in ({"url": "https://example.com/mcp", "local": True}, {"url": "http://192.168.1.5:8080/mcp"}):
        try:
            ui.check_server(bad_srv)
            raise AssertionError(f"must reject {bad_srv}")
        except ValueError:
            pass
    try:
        ui.apply_settings(c2, {"private_terms": ["X-1"]}, Path(d) / "c.toml")
        raise AssertionError("a term the matcher cannot find must be refused")
    except ValueError:
        assert c2["private_terms"] == ["Projekt Falke"]
print("ok")

# names of sensitive files go out as [FILE_n] in the listing and in the question; harmless ones stay readable
class NameGate:
    def scan(self, text):
        return [], "Diagnose" in text
nd = Path(tempfile.mkdtemp()).resolve()
(nd / "Lohn_Zwahlen_Rahel.txt").write_text("Diagnose")
(nd / "Rezept_Zopf.txt").write_text("Mehl, Butter")
(nd / "notiz.txt").write_text("Diagnose")
ns = app.Session({"always_local": [], "upload_anyway": []}, [nd], NameGate())
q = ns.redact_prompt("Fasse Lohn_Zwahlen_Rahel.txt zusammen")
assert q == "Fasse [FILE_1].txt zusammen", q
listing = ns.list_files()
assert "Zwahlen" not in listing and "[FILE_1].txt" in listing and "Rezept_Zopf.txt" in listing and "notiz.txt" in listing, listing
assert ns.pseudo.restore("[FILE_1].txt") == "Lohn_Zwahlen_Rahel.txt"
print("ok")

# In-app /auth/login, /auth/status, /auth/cancel endpoints in Veilo UI
orig_login = dict(app.CLOUD_LOGIN_CMD)
orig_status = app.cloud_auth_status
try:
    app.CLOUD_LOGIN_CMD["claude"] = ["sh", "-c", "echo 'Sign in at https://claude.ai/oauth/authorize?x=1'; sleep 0.05; exit 0"]
    app.cloud_auth_status = lambda cloud: (False, "not logged in") if cloud == "claude" else (True, "ok")
    box_auth: dict = {}
    ready_auth = threading.Event()
    s_auth_ui = app.Session({"always_local": [], "upload_anyway": []}, [nd], NameGate())
    cfg_auth_ui = dict(core.DEFAULTS, cloud="claude")
    with tempfile.TemporaryDirectory() as wd_ui_auth:
        th_auth = threading.Thread(
            target=ui.run_ui,
            args=(cfg_auth_ui, s_auth_ui, NameGate(), "http://127.0.0.1:1/mcp", wd_ui_auth),
            kwargs={"open_browser": False, "ready": lambda u, srv: (box_auth.update(url=u, srv=srv), ready_auth.set())},
            daemon=True,
        )
        th_auth.start()
        assert ready_auth.wait(5)
        base_auth, tok_auth = box_auth["url"].split("?t=")
        base_auth = base_auth.rstrip("/")
        # Initial status with check=1 reports logged_in=False
        with urllib.request.urlopen(f"{base_auth}/auth/status?t={tok_auth}&check=1") as r:
            st_init = json.loads(r.read())
        assert st_init["cloud"] == "claude" and st_init["logged_in"] is False, st_init
        # Start login via POST /auth/login
        req_l = urllib.request.Request(
            f"{base_auth}/auth/login?t={tok_auth}",
            data=json.dumps({"cloud": "claude"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_l) as r:
            st_run = json.loads(r.read())
        assert st_run["state"] in ("running", "ok") and st_run["cloud"] == "claude", st_run
        # Poll until ok
        st_done = st_run
        for _ in range(40):
            with urllib.request.urlopen(f"{base_auth}/auth/status?t={tok_auth}&cloud=claude") as r:
                st_done = json.loads(r.read())
            if st_done["state"] != "running":
                break
            time.sleep(0.05)
        assert st_done["state"] == "ok", st_done
        assert st_done["url"] == "https://claude.ai/oauth/authorize?x=1", st_done
        # Reject unknown cloud
        try:
            urllib.request.urlopen(f"{base_auth}/auth/status?t={tok_auth}&cloud=bogus")
            raise AssertionError("must reject unknown cloud")
        except urllib.error.HTTPError as e:
            assert e.code == 400
        # Finding 2: POST /settings must validate mcp_servers (reject non-dict and invalid server configs)
        for bad_mcp in ("not-a-dict", {"bad": {"url": "file:///etc/passwd"}}, {"bad": {"url": "https://example.com/mcp", "local": True}}):
            req_bad = urllib.request.Request(
                f"{base_auth}/settings?t={tok_auth}",
                data=json.dumps({"mcp_servers": bad_mcp}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                urllib.request.urlopen(req_bad)
                raise AssertionError(f"must reject bad mcp_servers: {bad_mcp!r}")
            except urllib.error.HTTPError as e:
                assert e.code == 400, (bad_mcp, e.code)
        # Finding 8: _upload with NUL byte in filename returns 400 cleanly instead of crashing handler thread
        req_nul = urllib.request.Request(
            f"{base_auth}/upload?t={tok_auth}&conv=abc12345&name=bad%00name.txt",
            data=b"hello",
            headers={"Content-Length": "5"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req_nul)
            raise AssertionError("must reject NUL byte in upload filename")
        except urllib.error.HTTPError as e:
            assert e.code == 400, e.code
        box_auth["srv"].shutdown()
finally:
    app.CLOUD_LOGIN_CMD.clear()
    app.CLOUD_LOGIN_CMD.update(orig_login)
    app.cloud_auth_status = orig_status

# Finding 11: .env is rolled back if writing config.toml fails in _apply_settings
with tempfile.TemporaryDirectory() as td_rb:
    p_rb = Path(td_rb) / "config.toml"
    env_rb = Path(td_rb) / ".env"
    core.write_env(env_rb, core.ENV_KEY, "old-secret")
    cfg_rb = dict(core.DEFAULTS, local_api_key="old-secret")
    orig_wpf = core._write_private_file
    def _fail_write(path, content):
        raise OSError("disk full")
    core._write_private_file = _fail_write
    try:
        try:
            ui._apply_settings(cfg_rb, {"local_api_key": "new-secret"}, p_rb)
            raise AssertionError("expected OSError")
        except OSError:
            pass
        assert core.read_env(env_rb).get(core.ENV_KEY) == "old-secret", core.read_env(env_rb)
    finally:
        core._write_private_file = orig_wpf

# Codex and OpenCode have no same-turn hook: once file contents went out, the next run of the conversation searches no more
wd_lock = tempfile.mkdtemp()
lk = Path(wd_lock) / "nofetch"
for cl, off in (("codex", 'web_search="disabled"'), ("opencode", '"websearch": "deny"')):
    cfg_l = {**core.DEFAULTS, "cloud": cl}
    def _cmd_text(first):
        cmd = app.cloud_command(cfg_l, "q", "http://127.0.0.1:9/mcp", wd_lock, "sess1", first, lk)
        return " ".join(cmd) + "".join(f.read_text() for f in Path(wd_lock).rglob("opencode.json"))
    lk.unlink(missing_ok=True)
    assert off not in _cmd_text(True), cl
    lk.touch()
    assert off in _cmd_text(False), cl
    assert app.web_when_locked(cfg_l) == "off", cl  # what the UIs say about the lock is what the command does
    lk.unlink()  # strict mode: off before any file access, and the UIs say so from the start
    assert not app.web_never(cfg_l), cl
    cfg_l["strict_privacy"] = True
    assert off in _cmd_text(True) and app.web_never(cfg_l), cl
    lk.touch()
assert not app.web_never({**core.DEFAULTS, "cloud": "claude", "strict_privacy": True})
assert not app.web_never({**core.DEFAULTS, "cloud": "antigravity", "strict_privacy": True})
for strict_l, web_l, says_l in ((False, "WebSearch", "search"), (True, "", "off")):
    cfg_l = {**core.DEFAULTS, "cloud": "claude", "strict_privacy": strict_l}
    cmd_l = app.cloud_command(cfg_l, "q", "http://127.0.0.1:9/mcp", wd_lock, "sess1", False, lk)
    assert cmd_l[cmd_l.index("--tools") + 1] == web_l and app.web_when_locked(cfg_l) == says_l, cmd_l

# a cloud CLI that is not installed blocks only a switch to it, not every other setting
with tempfile.TemporaryDirectory() as td_nb:
    cfg_nb = {**core.DEFAULTS, "local_url": "http://localhost:1234/v1", "local_model": "m"}
    orig_which = ui.shutil.which
    ui.shutil.which = lambda *_a, **_k: None
    try:
        ui._apply_settings(cfg_nb, {"language": "en", "cloud": cfg_nb["cloud"]}, Path(td_nb) / "config.toml")
        assert cfg_nb["language"] == "en"
        other = next(c for c in app.CLOUD_BINARY if c != cfg_nb["cloud"])
        try:
            ui._apply_settings(cfg_nb, {"cloud": other}, Path(td_nb) / "config.toml"); raise AssertionError("switched to a missing CLI")
        except ValueError as exc:
            assert "nicht installiert" in str(exc)
    finally:
        ui.shutil.which = orig_which

# the UI speaks de, en, fr and it: settings take exactly those
with tempfile.TemporaryDirectory() as td_lang:
    cfg_lang = {**core.DEFAULTS, "local_url": "http://localhost:1234/v1", "local_model": "m"}
    for lang in ("fr", "it", "de", "en"):
        ui._apply_settings(cfg_lang, {"language": lang}, Path(td_lang) / "config.toml")
        assert cfg_lang["language"] == lang and ui.public_settings(cfg_lang)["language"] == lang
    for bad in ("es", "", "francais-xx"):
        try:
            ui._apply_settings(cfg_lang, {"language": bad}, Path(td_lang) / "config.toml"); raise AssertionError(bad)
        except ValueError as exc:
            assert "fr" in str(exc) and "it" in str(exc), exc
    assert cfg_lang["language"] == "en"
    assert set(ui.PICK_PROMPT) == set(i18n.LANGS)

# every L(de, en, fr, it) call in the page carries all four languages, and the static strings exist in each language
def _l_calls(js: str) -> list[tuple[int, int]]:
    """(offset, number of arguments) of every call L(...) in `js`: a small tokenizer that skips strings, template
    literals (with nested ${...}), comments and regex literals, so commas and parentheses inside them do not count."""
    calls, stack = [], []  # stack: open brackets; for "(" of an L call, [offset, top-level commas, saw an argument]
    i, n, prev = 0, len(js), ""  # prev: the last significant character, to tell a regex from a division
    tmpl = []  # depth of { per open template literal's ${
    while i < n:
        c = js[i]
        if c in " \t\r\n ":
            i += 1; continue
        if js.startswith("//", i):
            i = js.find("\n", i); i = n if i < 0 else i; continue
        if js.startswith("/*", i):
            i = js.index("*/", i) + 2; continue
        if c in "\"'":
            j = i + 1
            while js[j] != c:
                j += 2 if js[j] == "\\" else 1
            i, prev = j + 1, "a"; _l_arg(stack); continue
        if c == "`" or (c == "}" and tmpl and tmpl[-1] == 0):
            if c == "}":
                tmpl.pop()
            else:
                _l_arg(stack)
            j = i + 1
            while True:
                if js[j] == "\\":
                    j += 2
                elif js[j] == "`":
                    i, prev = j + 1, "a"; break
                elif js.startswith("${", j):
                    tmpl.append(0); i, prev = j + 2, "("; break
                else:
                    j += 1
            continue
        if c == "/" and (prev == "" or prev in "(,=:[!&|?{};+-*%<>~^" or re.search(r"\b(return|typeof)\s*$", js[max(0, i - 8):i])):
            j, cls = i + 1, False
            while cls or js[j] != "/":
                if js[j] == "\\":
                    j += 1
                elif js[j] == "[":
                    cls = True
                elif js[j] == "]":
                    cls = False
                j += 1
            j += 1
            while j < n and js[j].isalpha():
                j += 1
            i, prev = j, "a"; _l_arg(stack); continue
        m = re.compile(r"[A-Za-z_$][\w$]*").match(js, i)
        if m:
            word = m.group()
            k = m.end()
            while k < n and js[k] in " \t": k += 1
            before = js[:i].rstrip()[-1:] 
            if word == "L" and k < n and js[k] == "(" and before != ".":
                _l_arg(stack); stack.append([i, 0, False]); i, prev = k + 1, "("; continue
            i, prev = m.end(), "a"; _l_arg(stack); continue
        if c in "([{":
            _l_arg(stack); stack.append(c)
            if c == "{" and tmpl: tmpl[-1] += 1
        elif c in ")]}":
            if c == "}" and tmpl: tmpl[-1] -= 1
            top = stack.pop()
            if isinstance(top, list):
                calls.append((top[0], top[1] + 1 if top[2] else 0))
        elif c == "," and stack and isinstance(stack[-1], list):
            stack[-1][1] += 1
        else:
            _l_arg(stack)
        i, prev = i + 1, c
    assert not stack, "unbalanced brackets"
    return calls


def _l_arg(stack):
    if stack and isinstance(stack[-1], list):
        stack[-1][2] = True


PAGE_HTML = Path(ui.__file__).with_name("ui.html").read_text("utf-8")
_js = PAGE_HTML[PAGE_HTML.index('<script nonce="__NONCE__">') + 26:PAGE_HTML.rindex("</script>")]
_calls = _l_calls(_js)
assert len(_calls) > 300, len(_calls)
_short = [_js[o:o + 80] for o, k in _calls if k != 4]
assert not _short, _short
_i18n = _js[_js.index("const I18N = {"):]
_i18n = _i18n[:_i18n.index("\n};\n")]
_i18n = re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', _i18n)  # strings out: only keys keep a colon
_blocks = dict(re.findall(r"\n  (de|en|fr|it): \{(.*?)\n  \},", _i18n, re.S))
assert set(_blocks) == set(i18n.LANGS), set(_blocks)
_keys = {lang: re.findall(r"(\w+):", b) for lang, b in _blocks.items()}
for lang in ("de", "fr", "it"):
    assert sorted(_keys[lang]) == sorted(_keys["en"]), (lang, set(_keys["en"]) ^ set(_keys[lang]))
for lang in i18n.LANGS:  # the language select offers each language
    assert f'<option value="{lang}"' in PAGE_HTML, lang
# server messages are translated per language: every SRV entry has en, fr and it
assert "__SRV__" in _js and "__SRV__" not in ui.PAGE and "TYPE_FR" in _js and "TOOL_IT" in _js
assert len(SERVER_MESSAGES) > 100
for _rx, *_texts in SERVER_MESSAGES:
    _groups = re.compile(_rx).groups
    assert _rx.startswith("^") and _rx.endswith("$") and len(_texts) == 3 and all(_texts), _rx
    for _t in _texts:  # each language names the same groups, and only ones the pattern has
        _used = set(re.findall(r"\$~?(\d)", _t))
        assert all(int(k) <= _groups for k in _used) and _used == set(re.findall(r"\$~?(\d)", _texts[0])), (_rx, _t)
# the page and the terminal translate alike (same table, once run by JavaScript, once by Python)
if shutil.which("node"):
    _msgs = ["Hinweis: a.pdf: Bilddatei zu gross (60 MB)", "claude beendet mit Code -9: $1", "Ihre Frage", "ganz neu",
             "RuntimeError: Das eingebaute Modell läuft nicht mehr: bitte Veilo neu starten.",
             "2 weitere Stellen von Ihnen ersetzt: Text aus b.txt"]
    _pjs = ui.PAGE[ui.PAGE.index("const SRV = "):]
    _pjs = _pjs[:_pjs.index("\n};\n") + 4]
    for _lang in i18n.LANGS:
        _out = subprocess.run(["node", "-e", f"const LANG = {json.dumps(_lang)};\n{_pjs}\n"
                               f"console.log(JSON.stringify({json.dumps(_msgs)}.map(srv)))"],
                              capture_output=True, text=True, check=True).stdout
        assert json.loads(_out) == [i18n.server_message(m, _lang) for m in _msgs], (_lang, _out)

# clearing the audit log leaves one entry saying so
app.clear_audit()
assert [json.loads(l)["tool"] for l in app.AUDIT_PATH.read_text().splitlines()] == ["audit_cleared"]

# --- security fixes: documents that unfold into huge text are refused (#9, #24, #27, #28, #29) ---
import re as _re
import zipfile as _zf
from docx import Document as _Doc
with tempfile.TemporaryDirectory() as bomb_dir:
    bd = Path(bomb_dir)
    d = _Doc()
    d.add_paragraph("Hallo")
    tb = d.add_table(rows=1, cols=3)
    tb.cell(0, 1).merge(tb.cell(0, 2))
    tb.cell(0, 0).text, tb.cell(0, 1).text = "A", "B"
    d.sections[0].header.paragraphs[0].text = "Kopf"
    d.save(bd / "ok.docx")
    assert app.read_text(bd / "ok.docx") == "Hallo\nA\tB\nKopf", app.read_text(bd / "ok.docx")
    with _zf.ZipFile(bd / "ok.docx") as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["word/document.xml"] = _re.sub(rb'<w:gridSpan w:val="\d+"/>', b'<w:gridSpan w:val="200000000"/>',
                                         parts["word/document.xml"])
    with _zf.ZipFile(bd / "span.docx", "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    t0 = time.monotonic()
    assert app.read_text(bd / "span.docx") == "Hallo\nA\tB\nKopf" and time.monotonic() - t0 < 5
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
             + "".join(f'<row r="{i}"><c r="XFD{i}"><v>1</v></c></row>' for i in range(1, 5000)) + "</sheetData></worksheet>")
    with _zf.ZipFile(bd / "pad.xlsx", "w", _zf.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                                      '<sheets><sheet name="S"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    try:
        app.read_text(bd / "pad.xlsx")
        raise AssertionError("padded workbook accepted")
    except app.TextTooLarge:
        pass
# a name keeps its extension outside the span, a number keeps its dotted tail inside (#38)
class _G:
    def __init__(self, spans):
        self.spans = spans
    def scan(self, text):
        return self.spans, ""
assert app.name_spans(_G([(0, 11, "private_person")]), "Moretti.txt") == [(0, 7, "private_person")]
assert app.name_spans(_G([(0, 16, "other_pii")]), "756.9217.0769.85") == [(0, 16, "other_pii")]
# Veilo.app hands folders dropped on its icon to /folders, which checks them: --dir is trusted unchecked, so a home
# folder dropped while the app was closed would be connected (source check only, no Mac needed)
_swift = (Path(ui.__file__).parents[1] / "macos/VeiloApp.swift").read_text(encoding="utf-8")
assert '"--dir"' not in _swift and '"--no-cwd"' in _swift
assert _swift.count("pendingDirs.append(contentsOf: folders)") == 1 and "connectFoldersAtRuntime(dirs, backendURL: url)" in _swift
# its alert and its start screen are in the system language, so it says which one it wants
assert '"connect": true, "lang": L("de", "en", "fr", "it")' in _swift
assert 'env["VEILO_LOG_LANG"] = L("de", "en", "fr", "it")' in _swift
for _env, _want in (("en", "Invalid configuration"), ("fr", "Configuration invalide"), ("", "Ungültige Konfiguration")):
    with tempfile.TemporaryDirectory() as _h:
        _conf = Path(_h) / ".config/veilo/config.toml"
        _conf.parent.mkdir(parents=True)
        _conf.write_text("cloud = [", encoding="utf-8")
        _r = subprocess.run([sys.executable, "-m", "veilo.app", "--ui", "--no-open"], capture_output=True, text=True, timeout=30,
                            env={**os.environ, "HOME": _h, "VEILO_LOG_LANG": _env})
        assert _r.returncode and _want in _r.stderr, (_env, _r.stderr[-400:])

print("ok")
