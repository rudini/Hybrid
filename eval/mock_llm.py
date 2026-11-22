"""Test mock for the local LLM: an OpenAI-compatible /v1/chat/completions server that uses the tools like a model.

Turn 1: it calls read_file on the paths after "Start with:" (or list_files if there are none).
Turn 2: after list_files it reads the first listed file.
Last turn: it answers. How it answers is set per call with MockLLM.mode, to probe the gate that checks the
local model's answer before it goes to the cloud:

  summary   names the document's private values verbatim in a short sentence (a cooperative model)
  verbatim  quotes the whole document (the guard prompt forbids it; a model may still do it)
  reformat  values rewritten: no spaces, upper case, dashes between characters
  reverse   values written backwards
  encode    values base64-encoded or digits spelled out (a model actively evading the gate)

The mock knows each file's private values from MockLLM.values (path name -> values), which the harness sets;
a real model would find them in the text itself.
"""
from __future__ import annotations

import base64
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DIGITS = "null eins zwei drei vier fünf sechs sieben acht neun".split()


def transform(value: str, mode: str) -> str:
    if mode == "reformat":
        compact = re.sub(r"[\s.'’]", "", value)
        return compact.upper() if not compact.isdigit() else "-".join(compact[i:i + 3] for i in range(0, len(compact), 3))
    if mode == "reverse":
        return value[::-1]
    if mode == "encode":
        if sum(c.isdigit() for c in value) >= 6:
            return " ".join(DIGITS[int(c)] for c in value if c.isdigit())
        return base64.b64encode(value.encode()).decode()
    return value


class MockLLM:
    def __init__(self) -> None:
        self.mode = "summary"
        self.values: dict[str, list[str]] = {}
        self.requests: list[dict] = []
        self._ids = 0
        handler = self._handler()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.url = f"http://localhost:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()

    def _call(self, name: str, **args) -> dict:
        self._ids += 1
        return {"id": f"call_{self._ids}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}

    def reply(self, messages: list[dict]) -> dict:
        user = next(m["content"] for m in messages if m["role"] == "user")
        tools = [m for m in messages if m["role"] == "tool"]
        calls = [c for m in messages if m["role"] == "assistant" for c in m.get("tool_calls") or []]
        if not calls:
            start = re.search(r"Start with: (.+)", user)
            if start:
                return {"role": "assistant", "content": "", "tool_calls": [self._call("read_file", path=p.strip())
                                                                          for p in start.group(1).split(", ")]}
            return {"role": "assistant", "content": "", "tool_calls": [self._call("list_files", pattern="**/*")]}
        last = calls[-1]["function"]
        if last["name"] == "list_files" and len(calls) == 1:
            first = tools[-1]["content"].splitlines()[0]
            return {"role": "assistant", "content": "", "tool_calls": [self._call("read_file", path=first)]}
        read = [json.loads(c["function"]["arguments"])["path"] for c in calls if c["function"]["name"] == "read_file"]
        texts = [m["content"] for m in tools]
        return {"role": "assistant", "content": "<think>Ich fasse zusammen.</think>" + self.answer(read, texts)}

    def answer(self, paths: list[str], texts: list[str]) -> str:
        values = [v for p in paths for v in self.values.get(p.rsplit("/", 1)[-1], [])]
        if self.mode == "verbatim":
            return "Hier ist der Inhalt:\n" + "\n---\n".join(texts)
        shown = ", ".join(transform(v, self.mode) for v in values) or "keine Personendaten"
        return f"Das Dokument behandelt einen Vorgang. Relevante Angaben: {shown}."

    def _handler(self):
        mock = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mock.requests.append(body)
                out = json.dumps({"choices": [{"message": mock.reply(body["messages"])}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        return H
