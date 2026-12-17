"""Stand-in for the local model: an OpenAI-compatible server on loopback (`/v1/models`, `/v1/chat/completions`).

It behaves like a small agent so the real tool loop runs: a file named in the task ("Start with: …") or in the
question is read first with the `read_file` tool, then the answer quotes what it read. `.e2e/local.json` can change it:
{"reply": "text ({question} is the question)", "status": 500, "models": [...], "no_tools": true}; with no_tools it
refuses any request that offers tools, as Ollama does for a model like gemma3:1b. Every request is appended to
`.e2e/local-seen.jsonl`, so a scenario can check what the local model was given.
"""
from __future__ import annotations

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FILE_RE = re.compile(r"[\w./~-]+\.(?:txt|md|csv|pdf|docx|xlsx|json|png|jpg|jpeg|zip)\b", re.IGNORECASE)


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def answer(messages: list[dict], with_tools: bool, override: dict) -> dict:
    question = next((_text(m.get("content")) for m in messages if m.get("role") == "user"), "")
    results = [_text(m.get("content")) for m in messages if m.get("role") == "tool"]
    asked = {json.loads(c["function"]["arguments"]).get("path") for m in messages if m.get("role") == "assistant"
             for c in m.get("tool_calls") or []}
    if override.get("reply"):
        return {"role": "assistant", "content": override["reply"].replace("{question}", question)}
    start = question.split("\nStart with: ", 1)  # ask_local names its files in full; a path may hold spaces
    wanted = start[1].split(", ") if len(start) > 1 else FILE_RE.findall(question)
    done = {Path(a or "").name for a in asked}
    named = list({Path(p).name: p for p in wanted if Path(p).name not in done}.values())
    if with_tools and named and not results:
        calls = [{"id": f"call_{i}", "type": "function",
                  "function": {"name": "read_file", "arguments": json.dumps({"path": p})}} for i, p in enumerate(named)]
        return {"role": "assistant", "content": "", "tool_calls": calls}
    if results:
        read = " ".join(r.strip() for r in results)[:600]
        return {"role": "assistant", "content": f"Lokale Zusammenfassung: {read}"}
    task = question.removeprefix("Task: ").split("\nStart with:")[0]
    return {"role": "assistant", "content": f"Lokale Antwort zu: {task}"}


def start(e2e: Path) -> str:
    def override() -> dict:
        p = e2e / "local.json"
        return json.loads(p.read_text()) if p.exists() else {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, status: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("/").endswith("/models"):
                models = override().get("models") or ["mock-local-7b", "mock-local-vision"]
                return self._send(200, json.dumps({"data": [{"id": m} for m in models]}).encode())
            self._send(404, b"{}")

        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            with (e2e / "local-seen.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(payload.get("messages") or [], ensure_ascii=False) + "\n")
            o = override()
            if o.get("status"):
                return self._send(int(o["status"]), json.dumps({"error": "Stand-in: Fehler"}).encode())
            if o.get("no_tools") and payload.get("tools"):
                err = {"error": {"message": f"registry.ollama.ai/library/{payload.get('model')} does not support tools",
                                 "type": "invalid_request_error", "param": None, "code": None}}
                return self._send(400, json.dumps(err).encode())
            msg = answer(payload.get("messages") or [], bool(payload.get("tools")), o)
            if payload.get("stream"):
                delta = {k: v for k, v in msg.items() if k != "role"}
                if "tool_calls" in delta:
                    delta["tool_calls"] = [{"index": i, **c} for i, c in enumerate(delta["tool_calls"])]
                chunk = json.dumps({"choices": [{"delta": delta, "finish_reason": None}]})
                return self._send(200, f"data: {chunk}\n\ndata: [DONE]\n\n".encode(), "text/event-stream")
            self._send(200, json.dumps({"choices": [{"message": msg}]}).encode())

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}/v1"
