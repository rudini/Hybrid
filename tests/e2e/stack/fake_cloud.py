"""Stand-ins for the cloud CLIs (`claude`, `codex`, `opencode`, `agy`) and the macOS folder picker (`osascript`).

`claude` speaks the real stream-json protocol and reaches Veilo's own MCP server with the token from its MCP config,
so list_files, read_file and ask_local run the shipped code (gate, pseudonyms, audit). What it does is set by the
scenario in `.e2e/cloud.json`:

  {"logged_in": true,                       # `claude auth status`; false: every run fails with a login error
   "login": "ok" | "fail" | "wait",          # what `claude auth login` does (wait: until .e2e/login-done exists)
   "plans": [{"when": "Brief", "steps": [...]}, ...]}  # the first plan whose `when` is in the prompt; else echo

Steps: {"say": "text"} ({prompt} is the prompt as the cloud got it, {result} the last tool result),
{"tool": "list_files"|"read_file"|"ask_local", "args": {...}}, {"web_search": "query", "urls": [...]},
{"web_fetch": "url"}, {"sleep": seconds}, {"fail": "message"}.

Everything the cloud receives is appended to `.e2e/cloud-seen.jsonl` (prompt, tool results, blocked tools), so a
scenario can check what left the Mac.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

E2E = Path(os.environ.get("VEILO_E2E") or Path.home().parent / ".e2e")


def config() -> dict:
    p = E2E / "cloud.json"
    return json.loads(p.read_text()) if p.exists() else {}


def seen(kind: str, **data) -> None:
    with (E2E / "cloud-seen.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"kind": kind, **data}, ensure_ascii=False) + "\n")


def emit(ev: dict) -> None:
    sys.stdout.write(json.dumps(ev, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def plan_for(prompt: str) -> list[dict]:
    for plan in config().get("plans") or []:
        if str(plan.get("when") or "").lower() in prompt.lower():
            return plan.get("steps") or []
    return [{"say": "Antwort der Online-KI auf: {prompt}"}]


def arg(argv: list[str], name: str) -> str | None:
    return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None


async def call_mcp(url: str, headers: dict, tool: str, args: dict) -> str:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(url, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, args)
            return "\n".join(getattr(c, "text", "") for c in result.content)


def hook_blocks(argv: list[str], tool: str) -> bool:
    """The PreToolUse hook Veilo passes with --settings: exit code 2 refuses the tool."""
    settings = json.loads(arg(argv, "--settings") or "{}")
    for entry in (settings.get("hooks") or {}).get("PreToolUse") or []:
        if tool in entry.get("matcher", "").split("|"):
            for hook in entry.get("hooks") or []:
                if subprocess.run(["sh", "-c", hook["command"]], capture_output=True).returncode == 2:
                    return True
    return False


def claude(argv: list[str]) -> int:
    cfg = config()
    if argv[:2] == ["auth", "status"]:
        print(json.dumps({"loggedIn": cfg.get("logged_in", True)}))
        return 0
    if argv[:2] == ["auth", "login"]:
        print("Opening browser to sign in …", flush=True)
        print("If the browser didn't open, visit: https://claude.ai/oauth/authorize?code=e2e-login", flush=True)
        outcome = cfg.get("login", "ok")
        if outcome == "wait":
            while not (E2E / "login-done").exists():
                time.sleep(0.1)
        if outcome == "fail":
            print("Login failed: the code was not accepted.", flush=True)
            return 1
        cfg["logged_in"] = True
        (E2E / "cloud.json").write_text(json.dumps(cfg))
        print("Login successful.", flush=True)
        return 0
    prompt = argv[argv.index("--") + 1] if "--" in argv else sys.stdin.read()  # Veilo sends it on stdin (not in ps)
    seen("prompt", cli="claude", text=prompt, model=arg(argv, "--model") or "",
         resume=bool(arg(argv, "--resume")), tools=arg(argv, "--tools") or "")
    emit({"type": "system", "subtype": "init", "model": arg(argv, "--model") or "claude-e2e"})
    if not cfg.get("logged_in", True):
        emit({"type": "result", "is_error": True, "result": "Invalid API key · Please run /login"})
        return 1
    mcp = json.loads(Path(arg(argv, "--mcp-config")).read_text())["mcpServers"]["hybrid"]
    allowed = (arg(argv, "--tools") or "").split(",")
    result, n = "", 0

    def say(text: str) -> None:
        emit({"type": "stream_event", "event": {"type": "message_start"}})
        emit({"type": "stream_event", "event": {"type": "content_block_delta",
                                                "delta": {"type": "text_delta", "text": text}}})
        emit({"type": "stream_event", "event": {"type": "message_stop"}})

    def use(name: str, args: dict) -> str:
        nonlocal n
        n += 1
        emit({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"tu{n}", "name": name, "input": args}]}})
        return f"tu{n}"

    def tool_result(tid: str, content) -> None:
        emit({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": content}]}})

    for step in plan_for(prompt):
        if "say" in step:
            say(step["say"].replace("{prompt}", prompt).replace("{result}", result))
        elif "tool" in step:
            tid = use(f"mcp__hybrid__{step['tool']}", step.get("args") or {})
            result = asyncio.run(call_mcp(mcp["url"], mcp["headers"], step["tool"], step.get("args") or {}))
            seen("tool_result", tool=step["tool"], text=result)
            tool_result(tid, result)
        elif "web_search" in step:
            if "WebSearch" not in allowed or hook_blocks(argv, "WebSearch"):
                seen("blocked", tool="WebSearch", text=step["web_search"])
                result = "WebSearch is off"
                continue
            tid = use("WebSearch", {"query": step["web_search"]})
            seen("web_search", text=step["web_search"])
            tool_result(tid, json.dumps([{"title": u, "url": u} for u in step.get("urls") or []]))
        elif "web_fetch" in step:
            if "WebFetch" not in allowed or hook_blocks(argv, "WebFetch"):
                seen("blocked", tool="WebFetch", text=step["web_fetch"])
                result = "WebFetch is off"
                continue
            use("WebFetch", {"url": step["web_fetch"]})
            seen("web_fetch", text=step["web_fetch"])
        elif "sleep" in step:
            time.sleep(float(step["sleep"]))
        elif "fail" in step:
            emit({"type": "result", "is_error": True, "result": step["fail"]})
            return 1
    emit({"type": "result", "is_error": False, "result": ""})
    return 0


def plain(cli: str, argv: list[str]) -> int:
    """codex (JSON events), opencode (plain text): an answer in their own format, no tools."""
    if cli == "codex" and argv[:2] == ["login", "status"]:
        print("Logged in using ChatGPT" if config().get("logged_in", True) else "Not logged in")
        return 0 if config().get("logged_in", True) else 1
    if cli in ("opencode", "agy") and argv[:1] == ["models"]:
        print("e2e/fast-model\ne2e/deep-model")
        return 0
    prompt = argv[argv.index("--") + 1] if "--" in argv else arg(argv, "-p") or ""
    if prompt in ("", "-"):
        prompt = sys.stdin.read()
    prompt = prompt.rsplit("\n\n", 1)[-1]  # the brief comes first on a new conversation
    seen("prompt", cli=cli, text=prompt, model=arg(argv, "-m") or arg(argv, "--model") or "")
    text = "".join(s.get("say", "") for s in plan_for(prompt)).replace("{prompt}", prompt) or f"Antwort von {cli}"
    if cli == "codex":
        print(json.dumps({"type": "thread.started", "thread_id": "e2e-thread"}))
        print(json.dumps({"type": "item.completed", "item": {"id": "m1", "type": "agent_message", "text": text}}))
        print(json.dumps({"type": "turn.completed"}))
    else:
        print(text)
    return 0


def osascript(_argv: list[str]) -> int:
    """`choose folder`: the folder in .e2e/picker.txt; none means the person cancelled the dialog."""
    picked = E2E / "picker.txt"
    if not picked.exists():
        print("execution error: User canceled. (-128)", file=sys.stderr)
        return 1
    print(picked.read_text().strip())
    return 0


if __name__ == "__main__":
    cli, rest = sys.argv[1], sys.argv[2:]
    sys.exit(claude(rest) if cli == "claude" else osascript(rest) if cli == "osascript" else plain(cli, rest))
