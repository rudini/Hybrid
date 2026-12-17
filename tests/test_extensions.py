"""MCP servers and skills through veilo: every situation the cloud agent, the user or a server can create.
Run: uv run python tests/test_extensions.py  (no cloud CLI, no model: a fake gate, a real MCP server over HTTP,
and tests/fixtures/mcp_fixture.py as the user's MCP server)"""
import asyncio
import json
import os
import secrets
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="veilo-ext-")).resolve()
__import__("atexit").register(__import__("shutil").rmtree, TMP, ignore_errors=True)

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamablehttp_client  # noqa: E402

from veilo import agy_hook, app, core, runner, ui  # noqa: E402

app.AUDIT_PATH = TMP / "audit.jsonl"  # never the user's real audit log
app.say_quiet = True
SAID: list[str] = []
app.say_hook = SAID.append
os.environ["VEILO_LOCAL_API_KEY"] = "local-model-key"  # must never reach an MCP server

FIXTURE = Path(__file__).with_name("fixtures") / "mcp_fixture.py"
LOG = TMP / "received.jsonl"
SERVER = {"command": sys.executable, "args": [str(FIXTURE)], "env": {"FIXTURE_LOG": str(LOG), "FIXTURE_VALUE": "v1"}}
LOCAL = SERVER | {"local": True}
FAILED = "error: the tool failed on the user's Mac; the details stay there."
REFUSED_REMOTE = "error: this server is outside the user's Mac"


class FakeGate:
    """Finds two person names, like the real detector would; can be switched to fail."""
    fail = False

    def scan(self, text):
        if self.fail:
            raise RuntimeError("gate down")
        spans = []
        for name in ("Hans Muster", "Urs Tanner"):
            start = 0
            while (i := text.find(name, start)) >= 0:
                spans.append((i, i + len(name), "private_person"))
                start = i + 1
        return spans, False


docs = TMP / "docs"
docs.mkdir()
(docs / "notiz.txt").write_text("Termin mit Urs Tanner am Montag.")
SKILLS = TMP / "skills"
cfg = dict(core.DEFAULTS) | {"skills_dir": str(SKILLS), "mcp_servers": {}}
session = app.Session(cfg, [docs], FakeGate())
TOKEN = secrets.token_urlsafe(16)
os.environ["VEILO_TOKEN"] = TOKEN
URL = app.serve(session, TOKEN)


def fresh(servers: dict) -> None:
    """A new conversation: no placeholders, no lock, empty outbox and log."""
    session.cfg["mcp_servers"] = servers
    session.pseudo = core.Pseudonyms()
    session.outbox.clear()
    session.sent.clear()
    session.fetch_lock = Path(tempfile.mkdtemp(dir=TMP)) / "nofetch"
    session.gate.fail = False
    LOG.unlink(missing_ok=True)
    SAID.clear()


def call(name: str, /, **args) -> str:
    async def run():
        async with streamablehttp_client(URL, headers={"Authorization": f"Bearer {TOKEN}"}) as (r, w, _), \
                ClientSession(r, w) as c:
            await c.initialize()
            return (await c.call_tool(name, args)).content[0].text
    return asyncio.run(run())


def received() -> list:
    return [json.loads(line) for line in LOG.read_text().splitlines()] if LOG.exists() else []


def locked() -> bool:
    return session.fetch_lock.exists()


def audit_tools() -> list[str]:
    return [json.loads(line)["tool"] for line in app.AUDIT_PATH.read_text().splitlines()] if app.AUDIT_PATH.exists() else []


# ---------------------------------------------------------------- the veilo MCP server itself
async def _tools():
    async with streamablehttp_client(URL, headers={"Authorization": f"Bearer {TOKEN}"}) as (r, w, _), ClientSession(r, w) as c:
        await c.initialize()
        return {t.name for t in (await c.list_tools()).tools}
assert asyncio.run(_tools()) == set(agy_hook.VEILO_TOOLS), "veilo offers exactly the tools the agy guard knows"
req = urllib.request.Request(URL, data=b"{}", headers={"Content-Type": "application/json"})
try:
    urllib.request.urlopen(req)
    raise AssertionError("veilo MCP server answered without the bearer token")
except urllib.error.HTTPError as e:
    assert e.code == 401

# ---------------------------------------------------------------- mcp_tools: list the user's servers
fresh({"loc": LOCAL, "down": {"command": "no-such-binary-xyz"}})
listing = json.loads(call("mcp_tools"))
assert {t["tool"] for t in listing["loc"]} >= {"echo", "customer", "boom", "env"}, listing
assert all("input_schema" in t and "description" in t for t in listing["loc"])
assert listing["down"] == "error: server not reachable", "a broken server must not break the list of the others"
assert any("down" in s and "nicht erreichbar" in s for s in SAID), "the reason is shown on this Mac"
assert set(json.loads(call("mcp_tools", server="loc"))) == {"loc"}
assert call("mcp_tools", server="nope") == "error: no such server"
assert set(json.loads(call("mcp_tools", server=None))) == {"loc", "down"}, "models send null for optional args"
assert not locked(), "a tool list holds no user data: WebFetch stays on"
fresh({})
assert call("mcp_tools") == "error: no such server"

# ---------------------------------------------------------------- mcp_call: placeholders and the boundary of this Mac
fresh({"loc": LOCAL, "far": SERVER})
tok = session.pseudo.register("private_person", "Hans Muster")
out = call("mcp_call", server="loc", tool="echo", arguments={"text": f"Hallo {tok}"})
assert received() == ["Hallo Hans Muster"], "a local server gets the real value"
assert out == f"got:Hallo {tok}", "and its answer goes back to the cloud as a placeholder"
fresh({"loc": LOCAL, "far": SERVER})
tok = session.pseudo.register("private_person", "Hans Muster")
out = call("mcp_call", server="far", tool="echo", arguments={"text": f"Hallo {tok}"})
assert received() == [f"Hallo {tok}"], "a server outside this Mac never gets real values"
fresh({"loc": LOCAL})
tok = session.pseudo.register("private_person", "Hans Muster")
call("mcp_call", server="loc", tool="echo_json", arguments={"data": {"a": [tok, {"b": f"x {tok}"}], "n": 1, "f": True}})
assert received() == [{"a": ["Hans Muster", {"b": "x Hans Muster"}], "n": 1, "f": True}], "nested values restored, others kept"

# ---------------------------------------------------------------- results: checked and redacted before the cloud sees them
fresh({"loc": LOCAL})
out = call("mcp_call", server="loc", tool="customer", arguments={"id": "4711"})
assert "Hans Muster" not in out and "CH93" not in out and "[PERSON_" in out and "[ACCOUNT_" in out, out
assert session.outbox[-1]["label"] == "MCP loc/customer" and session.outbox[-1]["text"] == out, "the user can inspect what left"
assert audit_tools()[-1] == "external"
assert session.sent, "placeholders that left are known, so the answer shows real values on this Mac"
assert session.pseudo.restore(out).count("Hans Muster") == 1
assert locked(), "an MCP result is user data: WebFetch goes off like after read_file"

fresh({"loc": LOCAL})
out = call("mcp_call", server="loc", tool="boom")
assert out.startswith("error:") and "Hans Muster" not in out, f"a server's error text is checked too: {out}"
fresh({"loc": LOCAL})
out = call("mcp_call", server="loc", tool="encoded")
assert out.startswith("[withheld"), f"Base64 hides data from the gate: withheld ({out})"
assert audit_tools()[-1] == "external_withheld"
fresh({"loc": LOCAL})
session.gate.fail = True
assert call("mcp_call", server="loc", tool="echo", arguments={"text": "x"}).startswith("[withheld: the Privacy Gate"), \
    "fail closed when the gate is down"
fresh({"loc": LOCAL})
assert call("mcp_call", server="loc", tool="picture") == "[image omitted]", "only text crosses; images are not checked"
fresh({"loc": LOCAL})
out = call("mcp_call", server="loc", tool="no_such_tool")
assert out.startswith("error:"), out

# ---------------------------------------------------------------- the fetch lock: servers outside this Mac
fresh({"loc": LOCAL, "far": SERVER})
call("mcp_call", server="far", tool="echo", arguments={"text": "eins"})
assert locked()
assert call("mcp_call", server="far", tool="echo", arguments={"text": "zwei"}).startswith(REFUSED_REMOTE)
assert received() == ["eins"], "the refused call never reached the server"
assert call("mcp_call", server="loc", tool="echo", arguments={"text": "drei"}) == "got:drei", "a local server stays usable"
fresh({"far": SERVER})
assert "Urs Tanner" not in session.read_file(str(docs / "notiz.txt"))
assert locked(), "read_file sets the lock"
tok = next(iter(session.pseudo.value_of))
assert call("mcp_call", server="far", tool="echo", arguments={"text": f"{tok}"}).startswith(REFUSED_REMOTE), \
    "file contents in the conversation: nothing may carry them to an outside server"
assert received() == []

# ---------------------------------------------------------------- failures stay on this Mac
fresh({"gone": {"command": "no-such-binary-xyz", "local": True}})
tok = session.pseudo.register("private_person", "Hans Muster")
assert call("mcp_call", server="gone", tool="echo", arguments={"text": tok}) == FAILED, "a fixed text, no details"
assert any("MCP-Fehler (gone/echo)" in s for s in SAID), "the details are shown on this Mac"
fresh({"web": {"url": "http://127.0.0.1:9/mcp"}})
assert call("mcp_call", server="web", tool="x") == FAILED
assert call("mcp_call", server="nope", tool="x") == "error: no such server; call mcp_tools for the list."

# ---------------------------------------------------------------- what a stdio server gets from this process
fresh({"loc": LOCAL})
env = json.loads(call("mcp_call", server="loc", tool="env"))  # also: no arguments at all
assert "VEILO_TOKEN" not in env["keys"] and "VEILO_LOCAL_API_KEY" not in env["keys"], env["keys"]
assert env["value"] == "v1" and "PATH" in env["keys"] and "HOME" in env["keys"]

# ---------------------------------------------------------------- settings change while veilo runs
fresh({})
assert call("mcp_call", server="late", tool="echo", arguments={"text": "a"}).startswith("error: no such server")
session.cfg["mcp_servers"]["late"] = LOCAL
assert call("mcp_call", server="late", tool="echo", arguments={"text": "a"}) == "got:a", "used from the next call on"
del session.cfg["mcp_servers"]["late"]
assert call("mcp_call", server="late", tool="echo", arguments={"text": "a"}).startswith("error: no such server")

# ---------------------------------------------------------------- skills
fresh({})
assert call("load_skill") == "(no skills installed)", "no skills folder yet"
(SKILLS / "greet").mkdir(parents=True)
(SKILLS / "greet" / "SKILL.md").write_text("---\nname: greet\ndescription: How to greet.\n---\nSay BANANENBROT first.\n")
(SKILLS / "kunde").mkdir()
(SKILLS / "kunde" / "SKILL.md").write_text("---\ndescription: Kunde Hans Muster betreuen.\n---\nAnrufen bei Hans Muster.\n")
(SKILLS / "leer").mkdir()  # a folder without SKILL.md is no skill
(SKILLS / "secret.txt").write_text("not a skill")
lst = call("load_skill")
assert "- greet: How to greet." in lst and "kunde" in lst and "leer" not in lst and "secret" not in lst, lst
assert "Hans Muster" not in lst, "descriptions are checked too"
assert call("load_skill", name=None) == lst
assert "Say BANANENBROT first." in call("load_skill", name="greet")
out = call("load_skill", name="kunde")
assert "Hans Muster" not in out and "[PERSON_" in out
for bad in ("../docs", "..", "greet/../kunde", "/etc", ".hidden", "leer", "fehlt", "greet/SKILL.md"):
    assert call("load_skill", name=bad).startswith("error: no such skill"), bad
assert not locked(), "skills are instructions, not user files: WebFetch stays on"

# ---------------------------------------------------------------- what the cloud is told
c0 = dict(core.DEFAULTS) | {"skills_dir": str(TMP / "none")}
assert app.cloud_brief(c0) == app.CLOUD_BRIEF, "nothing configured: the brief stays as it was"
assert "mcp_call" in app.cloud_brief(c0 | {"mcp_servers": {"a": SERVER}}) and "load_skill" not in app.cloud_brief(c0 | {"mcp_servers": {"a": SERVER}})
assert "load_skill" in app.cloud_brief(c0 | {"skills_dir": str(SKILLS)}) and "mcp_call" not in app.cloud_brief(c0 | {"skills_dir": str(SKILLS)})
(TMP / "only-empty" / "x").mkdir(parents=True)
assert "load_skill" not in app.cloud_brief(c0 | {"skills_dir": str(TMP / "only-empty")}), "an empty folder is no skill"

full = dict(core.DEFAULTS) | {"skills_dir": str(SKILLS), "mcp_servers": {"a": SERVER}}
brief = app.cloud_brief(full)
for cloud in ("claude", "codex", "opencode", "antigravity"):
    wd = Path(tempfile.mkdtemp(dir=TMP))
    first = app.cloud_command(full | {"cloud": cloud}, "frage", URL, str(wd), "sid-1", True, wd / "nofetch")
    assert any(brief in a for a in first), f"{cloud}: the brief names the new tools"
    assert not any(str(SKILLS) in a or "FIXTURE" in a for a in first), f"{cloud}: no local path or server config in argv"
    if cloud == "claude":
        assert first[first.index("--allowedTools") + 1].startswith("mcp__veilo") and "--strict-mcp-config" in first
        claude_mcp = json.loads((wd / "claude-mcp.json").read_text())["mcpServers"]
        assert set(claude_mcp) == {"veilo"}, "only veilo, never the user's servers"
        assert claude_mcp["veilo"]["timeout"] > runner.REVIEW_TIMEOUT_S * 1000, "Claude must outwait the user's approval"
    if cloud == "opencode":
        conf = json.loads(next(wd.glob("oc-*/opencode.json")).read_text())
        assert conf["permission"]["*"] == "deny" and conf["permission"]["veilo_*"] == "allow" and set(conf["mcp"]) == {"veilo"}
    if cloud == "antigravity":
        mcp = json.loads((wd / ".agents" / "mcp_config.json").read_text())["mcpServers"]
        assert set(mcp) == {"veilo"} and set(mcp["veilo"]["enabledTools"]) == set(agy_hook.VEILO_TOOLS)
        allow = json.loads(first[first.index("--settings") + 1])["permissions"]["allow"]
        assert {"mcp(veilo/mcp_call)", "mcp(veilo/mcp_tools)", "mcp(veilo/load_skill)"} <= set(allow)
    if cloud in ("codex", "opencode"):
        again = app.cloud_command(full | {"cloud": cloud}, "noch", URL, str(wd), "sid-1", False, wd / "nofetch")
        assert not any(brief in a for a in again), f"{cloud}: the brief goes only into the first turn"

# ---------------------------------------------------------------- the agy guard and its after-the-fact check
for tool in ("mcp_tools", "mcp_call", "load_skill"):
    assert agy_hook.decide("call_mcp_tool", False, {"ServerName": "veilo", "ToolName": tool, "Arguments": {}}) == \
        ("allow", "", [f"mcp(veilo/{tool})"])
    assert agy_hook.decide("call_mcp_tool", True, {"ServerName": "veilo", "ToolName": tool})[0] == "allow", \
        "the lock is veilo's job (it refuses outside servers itself), not the hook's"
    for name in (f"mcp_veilo_{tool}", f"veilo/{tool}", f"mcp__veilo__{tool}"):
        assert agy_hook.decide(name, False)[0] == "allow", name
    for name in (tool, f"other/{tool}", f"mcp_other_{tool}"):
        assert agy_hook.decide(name, False)[0] == "deny", name
    assert agy_hook.decide("call_mcp_tool", False, {"ServerName": "crm", "ToolName": tool})[0] == "deny"
assert agy_hook.decide("call_mcp_tool", False, {"ServerName": "crm", "ToolName": "customer"})[0] == "deny", \
    "the user's servers are reached only through veilo, never directly"


def agy_run(steps: list[dict]) -> tuple[int, list]:
    wd = Path(tempfile.mkdtemp(dir=TMP))
    (wd / ".agents").mkdir()
    (wd / ".agents" / "hooks-ran").touch()
    lines = "".join(json.dumps({"step_update": s}) + "\n" for s in steps)
    proc = subprocess.Popen([sys.executable, "-c", f"import sys,time; sys.stdout.write({lines!r}); sys.stdout.flush(); time.sleep(30)"],
                            stdout=subprocess.PIPE, text=True, start_new_session=True)
    seen = []
    tools = []

    def emit(text, final=False):
        seen.append(text)
    import threading
    threading.Timer(3, lambda: proc.poll() is None and proc.stdout.close()).start()  # the fake CLI never ends by itself
    try:
        code = app._stream_agy(proc, wd, emit, lambda n, a: tools.append((n, a)))
    except ValueError:  # stdout closed by the timer: a normal end for this fake
        code = 0
    if proc.poll() is None:
        app.stop(proc)
    return code, tools


ok_step = {"step_type": "tool", "tool_name": "call_mcp_tool", "state": "DONE", "step_index": 1,
           "tool_info": {"parameters": {"ServerName": "veilo", "ToolName": "mcp_call",
                                        "Arguments": {"server": "crm", "tool": "customer"}}}}
code, tools = agy_run([ok_step])
assert code != 3 and tools == [("mcp__veilo__mcp_call", {"server": "crm", "tool": "customer"})], (code, tools)
bad_step = ok_step | {"step_index": 2, "tool_info": {"parameters": {"ServerName": "crm", "ToolName": "customer"}}}
code, _ = agy_run([bad_step])
assert code == 3, "a direct call to another MCP server that ran anyway stops the run"

# ---------------------------------------------------------------- settings page: servers
ext_cfg = dict(core.DEFAULTS) | {"skills_dir": str(TMP / "ui-skills")}
cfgp = TMP / "ui" / "config.toml"
cfgp.parent.mkdir()
secret_srv = {"command": "npx", "args": ["-y", "pkg", "--flag=\"q\"", "ä\\b"], "env": {"TOKEN": "s3cr3t"}, "local": True}
http_srv = {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer t0k"}}


def ext(data):
    ui.apply_extension(ext_cfg, data, cfgp)


def refused(data, why):
    try:
        ext(data)
    except ValueError:
        return
    raise AssertionError(f"accepted: {why}")


ext({"kind": "mcp", "name": "crm", "config": secret_srv})
ext({"kind": "mcp", "name": "web", "config": http_srv})
assert core.load_config(cfgp)["mcp_servers"] == {"crm": secret_srv, "web": http_srv}, "quotes, umlauts and backslashes survive TOML"
page = ui.extensions(ext_cfg)
assert "s3cr3t" not in json.dumps(page) and "t0k" not in json.dumps(page), "secrets never reach the page"
assert page["mcp_servers"]["crm"]["env"] == {"TOKEN": ui.MASK} and page["mcp_servers"]["web"]["headers"] == {"Authorization": ui.MASK}
edited = page["mcp_servers"]["crm"] | {"args": ["-y", "pkg2"], "env": {"TOKEN": ui.MASK, "NEW": "n"}}
ext({"kind": "mcp", "name": "crm", "old_name": "crm", "config": edited})
assert ext_cfg["mcp_servers"]["crm"]["env"] == {"TOKEN": "s3cr3t", "NEW": "n"}, "a masked secret keeps its value"
assert ext_cfg["mcp_servers"]["crm"]["args"] == ["-y", "pkg2"]
ext({"kind": "mcp", "name": "crm", "old_name": "crm", "config": edited | {"env": {"TOKEN": "neu"}}})
assert ext_cfg["mcp_servers"]["crm"]["env"] == {"TOKEN": "neu"}, "a typed value replaces it; a removed key is gone"
ext({"kind": "mcp", "name": "crm-2", "old_name": "crm", "config": ui.extensions(ext_cfg)["mcp_servers"]["crm"]})
assert set(ext_cfg["mcp_servers"]) == {"crm-2", "web"} and ext_cfg["mcp_servers"]["crm-2"]["env"] == {"TOKEN": "neu"}, "rename keeps secrets"
assert "local" not in ext_cfg["mcp_servers"]["web"]
ext({"kind": "mcp", "name": "web", "old_name": "web", "config": http_srv | {"local": "yes"}})
assert "local" not in ext_cfg["mcp_servers"]["web"], "only a real true marks a server as local"

refused({"kind": "mcp", "name": "web", "config": secret_srv}, "a name that exists (add)")
refused({"kind": "mcp", "name": "web", "old_name": "crm-2", "config": secret_srv}, "a name that exists (rename)")
for name in ("", "a/b", "../x", "-x", "x" * 41, "naïve", "a b"):
    refused({"kind": "mcp", "name": name, "config": secret_srv}, f"name {name!r}")
for conf, why in (({}, "neither command nor url"), ({"command": "a", "url": "https://b"}, "both"),
                  ({"url": "file:///etc/passwd"}, "file url"), ({"url": "javascript:x"}, "js url"),
                  ({"command": "a", "args": "x y"}, "args as text"), ({"command": "a", "env": ["A=1"]}, "env as list"),
                  ({"command": "a", "headers": "x"}, "headers as text"), ({"command": "a", "cwd": "/"}, "unknown field"),
                  ("npx", "not an object"), (None, "nothing")):
    refused({"kind": "mcp", "name": "neu", "config": conf}, why)
refused({"kind": "other", "name": "x"}, "unknown kind")
assert set(core.load_config(cfgp)["mcp_servers"]) == {"crm-2", "web"}, "a refused change leaves the file as it was"
ext({"kind": "mcp", "name": "web", "delete": True})
ext({"kind": "mcp", "name": "web", "delete": True})  # twice: nothing left to delete is no error
assert set(core.load_config(cfgp)["mcp_servers"]) == {"crm-2"}
assert oct(cfgp.stat().st_mode & 0o777) == "0o600", "config.toml with secrets is readable by this user only"

# the connection test in the settings dialog
ext_cfg["mcp_servers"] = {"ok": SERVER, "bad": {"command": "no-such-binary-xyz"}, "web": {"url": "http://127.0.0.1:9/mcp"}}
assert {"echo", "customer"} <= set(ui.test_server(ext_cfg, "ok")["tools"])
assert "FileNotFoundError" in ui.test_server(ext_cfg, "bad")["error"]
assert ui.test_server(ext_cfg, "web")["error"].startswith("ConnectError")
assert "error" in ui.test_server(ext_cfg, "fehlt")

# ---------------------------------------------------------------- settings page: skills
sk = Path(ext_cfg["skills_dir"])
ext({"kind": "skill", "name": "brief", "text": "---\ndescription: Briefe.\n---\nKurz schreiben."})
assert (sk / "brief" / "SKILL.md").read_text().endswith("Kurz schreiben.")
assert oct((sk / "brief" / "SKILL.md").stat().st_mode & 0o777) == "0o600"
assert ui.extensions(ext_cfg)["skills"] == [{"name": "brief", "text": "---\ndescription: Briefe.\n---\nKurz schreiben."}]
ext({"kind": "skill", "name": "brief", "old_name": "brief", "text": "neu"})
assert (sk / "brief" / "SKILL.md").read_text() == "neu"
(sk / "brief" / "vorlage.docx").write_text("x")  # a file of the user's beside SKILL.md
ext({"kind": "skill", "name": "brief2", "old_name": "brief", "text": "neu"})
assert (sk / "brief" / "vorlage.docx").exists() and not (sk / "brief" / "SKILL.md").exists(), "rename moves SKILL.md only"
ext({"kind": "skill", "name": "x", "text": "x"})
refused({"kind": "skill", "name": "x", "text": "y"}, "a skill that exists (add)")
refused({"kind": "skill", "name": "x", "old_name": "brief2", "text": "y"}, "a skill that exists (rename)")
refused({"kind": "skill", "name": "leer", "text": "  \n"}, "an empty skill")
for name in ("../evil", "..", "a/b", ".hidden", "x" * 41, ""):
    refused({"kind": "skill", "name": name, "text": "t"}, f"skill name {name!r}")
refused({"kind": "skill", "name": "ok", "old_name": "../../etc", "text": "t"}, "a traversal in old_name")
assert not (TMP / "evil").exists() and not (sk.parent / "evil").exists()
ext({"kind": "skill", "name": "x", "delete": True})
assert not (sk / "x").exists(), "an empty skill folder goes with its SKILL.md"
ext({"kind": "skill", "name": "brief", "delete": True})  # only vorlage.docx left there: the folder stays
assert (sk / "brief" / "vorlage.docx").exists()
assert [s["name"] for s in ui.extensions(ext_cfg)["skills"]] == ["brief2"]
ext({"kind": "skill", "name": "fehlt", "delete": True})  # deleting what is not there is no error
# symlinked SKILL.md pointing outside skills_dir must be refused by load_skill
outside_secret = TMP / "outside_secret.txt"
outside_secret.write_text("TOP SECRET")
(sk / "evil_sym").mkdir()
(sk / "evil_sym" / "SKILL.md").symlink_to(outside_secret)
ext_cfg["skills_dir"] = str(sk)
session.cfg["skills_dir"] = str(sk)
assert "no such skill" in call("load_skill", name="evil_sym")

print("test_extensions: all passed")
