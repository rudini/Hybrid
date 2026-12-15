"""Run: uv run python tests/test_agy.py  (no agy, no model: a fake agy runs the hooks the way its docs describe)"""
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from hybrid import agy_hook, app

# the guard: hybrid tools (direct or via call_mcp_tool) and web search pass, everything else is blocked
for name in ("list_files", "mcp_hybrid_read_file", "hybrid/ask_local", "mcp__hybrid__list_files", "search_web"):
    assert agy_hook.decide(name, False)[0] == "allow", name
# lazy MCP calls via call_mcp_tool: allowed only for hybrid's 3 tools, with permissionOverrides
dec, _, ov = agy_hook.decide("call_mcp_tool", False, {"ServerName": "hybrid", "ToolName": "list_files", "Arguments": {}})
assert dec == "allow" and ov == ["mcp(hybrid/list_files)"], (dec, ov)
assert agy_hook.decide("call_mcp_tool", False, {"ServerName": "other", "ToolName": "list_files"})[0] == "deny"
assert agy_hook.decide("call_mcp_tool", False, {"ServerName": "hybrid", "ToolName": "evil"})[0] == "deny"
# the proxy tools for the user's MCP servers and skills: only as hybrid's tools, never by a bare name
for tool in ("mcp_tools", "mcp_call", "load_skill"):
    assert agy_hook.decide("call_mcp_tool", False, {"ServerName": "hybrid", "ToolName": tool})[0] == "allow", tool
    assert agy_hook.decide("call_mcp_tool", False, {"ServerName": "other", "ToolName": tool})[0] == "deny", tool
    assert agy_hook.decide(f"mcp_hybrid_{tool}", False)[0] == "allow", tool
    assert agy_hook.decide(tool, False)[0] == "deny", tool
# built-in read_file is blocked for arbitrary files, allowed ONLY for agy's hybrid MCP schema files
assert agy_hook.decide("read_file", False, {"Path": "/etc/passwd"})[0] == "deny"
assert agy_hook.decide("read_file", False, {"Path": str(Path.home() / "Documents/lohn.pdf")})[0] == "deny"
schema_path = str(Path.home() / ".gemini/antigravity-cli/mcp/hybrid/list_files.json")
assert agy_hook.decide("read_file", False, {"Path": schema_path})[0] == "allow"
assert agy_hook.decide("read_file", False, {"Path": str(Path.home() / ".gemini/antigravity-cli/mcp/other/x.json")})[0] == "deny"
for name in ("view_file", "run_command", "list_dir", "grep_search", "write_to_file", "invoke_subagent",
             "mcp_other_read_file_x", "other/read_file", "schedule", "read_file", ""):
    assert agy_hook.decide(name, False)[0] == "deny", name
assert agy_hook.decide("read_url_content", False)[0] == "allow"
assert agy_hook.decide("read_url_content", True)[0] == "deny"


def hook(args, stdin):
    r = subprocess.run([sys.executable, "-I", str(app.AGY_HOOK), *args], input=stdin, capture_output=True, text=True,
                       cwd="/")
    return json.loads(r.stdout)


tmp = Path(tempfile.mkdtemp()).resolve()
lock, marker = tmp / "nofetch", tmp / "ran"
assert hook([str(lock), str(marker), "pre"], json.dumps({"toolCall": {"name": "run_command"}}))["decision"] == "deny"
assert hook([str(lock), str(marker), "pre"], "not json")["decision"] == "deny"
assert hook([str(lock), str(marker), "pre"], json.dumps({"toolCall": {"name": "read_url_content"}}))["decision"] == "allow"
res_mcp = hook([str(lock), str(marker), "pre"], json.dumps({
    "toolCall": {"name": "call_mcp_tool", "args": {"ServerName": "hybrid", "ToolName": "ask_local", "Arguments": {"task": "x"}}}
}))
assert res_mcp["decision"] == "allow" and res_mcp["permissionOverrides"] == ["mcp(hybrid/ask_local)"], res_mcp
lock.touch()
assert hook([str(lock), str(marker), "pre"], json.dumps({"toolCall": {"name": "read_url_content"}}))["decision"] == "deny"
assert hook([str(lock), str(marker), "invocation"], "{}") == {} and marker.exists()

# the command: workspace config in .agents (token readable only by this user), never auto mode, resume by id
os.environ["HYBRID_TOKEN"] = "tok"
work = tmp / "work"
work.mkdir()
cfg = {"cloud": "antigravity", "cloud_model": ""}
cmd = app.cloud_command(cfg, "Frage", "http://127.0.0.1:9/mcp", str(work), "sid-1", True, lock)
assert cmd[0] == "agy" and "-p" not in cmd and cmd[-2] == "--" and app.CLOUD_BRIEF in cmd[-1] and "--mode" in cmd
assert cmd[cmd.index("--input-format") + 1] == "stream-json" and cmd[cmd.index("--output-format") + 1] == "stream-json"
exec_cmd, stdin_msg = app._split_stdin_prompt(cmd)  # #14: the prompt goes to stdin, not argv
assert "--" not in exec_cmd and not any("Frage" in a for a in exec_cmd), exec_cmd
assert json.loads(stdin_msg) == {"event": "user", "message": {"content": cmd[-1]}} and stdin_msg.endswith("\n") and cmd[cmd.index("--mode") + 1] == "accept-edits"
assert "--settings" in cmd and "mcp(hybrid/list_files)" in cmd[cmd.index("--settings") + 1]
mcp = json.loads((work / ".agents/mcp_config.json").read_text())["mcpServers"]["hybrid"]
assert mcp["serverUrl"].endswith("/mcp") and mcp["headers"]["Authorization"] == "Bearer tok"
assert stat.S_IMODE((work / ".agents/mcp_config.json").stat().st_mode) == 0o600
hooks = json.loads((work / ".agents/hooks.json").read_text())["hybrid-guard"]
assert hooks["PreToolUse"][0]["matcher"] == "" and "invocation" in hooks["PreInvocation"][0]["command"]
assert "--conversation" not in cmd

# a fake agy: runs the workspace hooks like the real one, then plays a scripted stream
fake = tmp / "bin" / "agy"
fake.parent.mkdir()
fake.write_text(f"""#!{sys.executable}
import json, os, subprocess, sys
mode = os.environ["FAKE_AGY"]
assert "--input-format" in sys.argv and not any("Frage" in a for a in sys.argv), sys.argv
msgs = [json.loads(l) for l in sys.stdin if l.strip()]  # like agy: stream-json user messages until stdin closes
assert len(msgs) == 1 and msgs[0]["event"] == "user" and "Frage" in msgs[0]["message"]["content"], msgs
hooks = json.load(open(".agents/hooks.json"))["hybrid-guard"]
def run(cmd, data): return subprocess.run(cmd, shell=True, input=json.dumps(data), capture_output=True, text=True).stdout
def out(o): print(json.dumps(o), flush=True)
out({{"event": "init", "conversation_id": "conv-42", "init": {{"tools": ["run_command"]}}}})
if mode != "nohooks":
    run(hooks["PreInvocation"][0]["command"], {{}})
def tool(name, params):
    d = json.loads(run(hooks["PreToolUse"][0]["hooks"][0]["command"], {{"toolCall": {{"name": name, "args": params}}}}) or "{{}}") \\
        if mode != "nohooks" else {{"decision": "allow"}}
    info = {{"name": name, "parameters": params}}
    if d.get("decision") == "deny" and mode != "ignore":
        info["error"] = {{"type": "denied", "message": d.get("reason")}}
    out({{"event": "step_update", "step_update": {{"step_index": 1, "state": "DONE", "step_type": "tool", "tool_name": name, "tool_info": info}}}})
if mode in ("ok", "nohooks"):
    tool("mcp_hybrid_read_file", {{"path": "[PERSON_1].txt"}})
    tool("run_command", {{"CommandLine": "cat /etc/passwd"}})
if mode == "ignore":
    tool("run_command", {{"CommandLine": "cat /etc/passwd"}})
if mode == "truncated":
    out({{"event": "step_update", "step_update": {{"step_index": 2, "state": "ACTIVE", "step_type": "agent_response", "text_delta": "Hier ist eine kurze Zusa"}}}})
    out({{"event": "result", "result": {{"status": "SUCCESS", "conversation_id": "conv-42", "response": "Hier ist eine kurze Zusammenfassung für [PERSON_1]."}}}})
    sys.exit(0)
if mode == "result_only":
    tool("mcp_hybrid_read_file", {{"path": "[PERSON_1].txt"}})
    out({{"event": "result", "result": {{"status": "SUCCESS", "conversation_id": "conv-42", "response": "Vollständige Antwort für [PERSON_1]."}}}})
    sys.exit(0)
out({{"event": "step_update", "step_update": {{"step_index": 2, "state": "ACTIVE", "step_type": "agent_response", "text_delta": "Antwort für [PERS"}}}})
out({{"event": "step_update", "step_update": {{"step_index": 2, "state": "DONE", "step_type": "agent_response", "text_delta": "ON_1]."}}}})
out({{"event": "result", "result": {{"status": "SUCCESS", "conversation_id": "conv-42"}}}})
""")
fake.chmod(0o755)
os.environ["PATH"] = f"{fake.parent}:{os.environ['PATH']}"
logs = []
app.say = logs.append


def run(mode):
    os.environ["FAKE_AGY"] = mode
    cmd = app.cloud_command(cfg, "Frage", "http://127.0.0.1:9/mcp", str(work), "sid-1", True, None)
    text, tools = [], []
    code = app.run_cloud(cmd, str(work), lambda t: t.replace("[PERSON_1]", "Hans"), out=text.append,
                         on_tool=lambda n, a: tools.append(n))
    return code, "".join(text), tools


code, text, tools = run("ok")
assert code == 0 and text == "Antwort für Hans.", (code, text, logs)
code, text, _ = run("truncated")
assert code == 0 and text == "Hier ist eine kurze Zusammenfassung für Hans.", (code, text)
code, text, _ = run("result_only")
assert code == 0 and text == "Vollständige Antwort für Hans.", (code, text)
assert tools == ["mcp__hybrid__read_file"], tools  # the blocked run_command was refused by the hook, not shown
assert (work / ".agents/conversation-sid-1").read_text() == "conv-42"
again = app.cloud_command(cfg, "Weiter", "http://127.0.0.1:9/mcp", str(work), "sid-1", False, None)
assert again[again.index("--conversation") + 1] == "conv-42" and again[-1] == "Weiter"

code, text, _ = run("nohooks")  # agy did not load the workspace hooks: stop before anything else
assert code == 3 and "Antwort" not in text and any("nicht geladen" in l for l in logs), (code, text, logs)

logs.clear()
code, text, _ = run("ignore")  # a blocked tool ran anyway: stop
assert code == 3 and any("run_command" in l for l in logs), (code, logs)

# the schema read is allowed only when no other argument names a file (#19)
schema = str(Path.home() / ".gemini/antigravity-cli/mcp/hybrid/list_files.json")
assert agy_hook._is_hybrid_schema_read("read_file", {"AbsolutePath": schema, "toolAction": "Reading"})
assert not agy_hook._is_hybrid_schema_read("read_file", {"AbsolutePath": schema, "TargetFile": "~/Desktop/Pass.jpg"})
print("ok")
