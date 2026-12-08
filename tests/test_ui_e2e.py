"""Deterministic Browser End-to-End tests for `hybrid --ui` (`hybrid/ui.py` + `hybrid/ui.html`).

Starts the real local HTTP UI server (`ui.run_ui`) with a mock local LLM server, a regex+name mock Gate,
and a fake `claude` CLI script, then drives the actual page in headless Chrome/Chromium via Playwright.
No external network, no real cloud API calls, no 1.2 GB model download.

Run: uv run python tests/test_ui_e2e.py
"""
from __future__ import annotations

import json
import os
import re
import socket
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from hybrid import app, core, history, ui


class MockGate:
    """Deterministic gate: regex patterns + hardcoded test person name."""

    def scan(self, text: str):
        spans = list(core.regex_spans(text))
        for m in re.finditer(r"Urs Tanner", text):
            spans.append((m.start(), m.end(), "private_person"))
        return spans, "Fund: private_person" if spans else ""


def _start_mock_local_llm() -> tuple[HTTPServer, str]:
    """Minimal OpenAI-compatible local server (/v1/models and /v1/chat/completions)."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path.rstrip("/") == "/v1/models":
                body = json.dumps({"data": [{"id": "mock-local-7b"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            if self.path.rstrip("/") == "/v1/chat/completions":
                user_msg = ""
                for m in reversed(payload.get("messages") or []):
                    if m.get("role") == "user" and isinstance(m.get("content"), str):
                        user_msg = m["content"]
                        break
                reply = f"Lokale Antwort zu: {user_msg}"
                if payload.get("stream"):
                    chunk = json.dumps({"choices": [{"delta": {"content": reply}}]})
                    body = f"data: {chunk}\n\ndata: [DONE]\n\n".encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    body = json.dumps({"choices": [{"message": {"role": "assistant", "content": reply}}]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{port}/v1"


def _launch_browser(p):
    """Prefer bundled Chromium; fall back to system Google Chrome if bundled browser is not installed."""
    for kwargs in ({}, {"channel": "chrome"}):
        try:
            return p.chromium.launch(headless=True, **kwargs)
        except Exception:
            continue
    raise RuntimeError("No Chromium or Chrome browser available for Playwright E2E tests.")


def run_e2e() -> None:
    llm_srv, local_url = _start_mock_local_llm()
    ui_srv_box: dict = {}

    orig_config_path = core.CONFIG_PATH
    orig_audit_path = app.AUDIT_PATH
    orig_history_dir = history.HISTORY_DIR
    orig_cloud_cmd = app.cloud_command
    orig_open = ui.open_window
    orig_which = ui.shutil.which

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp).resolve()
        docs_dir = tmp_path / "docs"
        docs_dir.mkdir()
        (docs_dir / "notiz.txt").write_text("Allgemeine Projektnotiz ohne sensible Daten.", encoding="utf-8")
        sample_upload = tmp_path / "anhang.txt"
        sample_upload.write_text("Inhalt der hochgeladenen Datei.", encoding="utf-8")

        workdir = tmp_path / "work"
        workdir.mkdir()
        cfg_dir = tmp_path / "cfg"
        cfg_dir.mkdir()

        core.CONFIG_PATH = cfg_dir / "config.toml"
        app.AUDIT_PATH = tmp_path / "audit.jsonl"
        history.HISTORY_DIR = tmp_path / "conversations"

        cfg = {
            **core.DEFAULTS,
            "cloud": "claude",
            "cloud_model": "",
            "local_url": local_url,
            "local_model": "mock-local-7b",
            "language": "de",
            "save_history": True,
            "save_private_history": True,
        }

        # Fake cloud CLI: emits realistic Markdown including placeholders, a URL with `*` characters,
        # and a separator-only table line (regression test for endTable() & inline() fixes).
        fake_cloud_script = tmp_path / "fake_cloud.py"
        fake_cloud_script.write_text(
            "import sys\n"
            "prompt = sys.argv[1]\n"
            "out = (\n"
            "    'Antwort für [PERSON_1] ([EMAIL_1]).\\n\\n'\n"
            "    'Quelle: [Doku](https://example.com/a*b*c)\\n\\n'\n"
            "    '| --- | --- |\\n\\n'\n"
            "    '| Spalte | Betrag |\\n'\n"
            "    '| --- | --- |\\n'\n"
            "    '| Posten | CHF 42.00 |\\n'\n"
            ")\n"
            "sys.stdout.write(out)\n"
            "sys.stdout.flush()\n",
            encoding="utf-8",
        )
        app.cloud_command = lambda _cfg, prompt, *a, **kw: [os.sys.executable, str(fake_cloud_script), prompt]
        ui.shutil.which = lambda name: "/usr/bin/true" if name in app.CLOUD_BINARY.values() else orig_which(name)

        ready = threading.Event()

        def _capture_url(url: str, _private_dir: Path) -> None:
            ui_srv_box["url"] = url
            ready.set()

        ui.open_window = _capture_url

        session = app.Session(cfg, [docs_dir], MockGate())
        gate = MockGate()

        def _serve_ui() -> None:
            ui.run_ui(cfg, session, gate, "http://127.0.0.1:9/mcp", str(workdir), open_browser=True)

        ui_thread = threading.Thread(target=_serve_ui, daemon=True)
        ui_thread.start()
        assert ready.wait(timeout=10), "UI server did not start in time"
        base_url = ui_srv_box["url"]

        page_errors: list[str] = []
        console_errors: list[str] = []

        try:
            with sync_playwright() as p:
                browser = _launch_browser(p)
                context = browser.new_context(viewport={"width": 1280, "height": 860})
                page = context.new_page()
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

                # 1. Load page & verify initial render + local model readiness
                page.goto(base_url, wait_until="domcontentloaded")
                page.wait_for_selector("#hero h1")
                assert "Was möchten Sie wissen?" in page.locator("#hero h1").inner_text()
                page.locator("#localtxt").wait_for(state="visible", timeout=5000)
                page.wait_for_function(
                    "() => document.getElementById('localtxt')?.textContent?.includes('bereit')",
                    timeout=5000,
                )

                # 2. Hybrid turn: PII redaction/restoration, URL with `*`, separator-only table line
                page.fill("#q", "Bitte prüfe den Brief von Urs Tanner (urs@example.ch).")
                page.click("#send")
                page.wait_for_selector("#thread .turn .answer table", timeout=10000)
                # Ensure running state cleanly returned to idle (send button no longer stop mode)
                page.wait_for_function(
                    "() => !document.getElementById('send')?.classList.contains('stop')",
                    timeout=5000,
                )
                ans = page.locator("#thread .turn .answer").first
                ans_text = ans.inner_text()
                assert "Urs Tanner" in ans_text and "urs@example.ch" in ans_text, ans_text
                assert "CHF 42.00" in ans_text, ans_text
                # Restored PII values are highlighted with <mark>
                marks = ans.locator("mark").all_inner_texts()
                assert any("Urs Tanner" in m for m in marks) and any("urs@example.ch" in m for m in marks), marks
                # Link URL containing `*` must remain intact (no <em> injected into href)
                href = ans.locator("a.cite").first.get_attribute("href")
                assert href == "https://example.com/a*b*c", href

                # History sidebar should now contain the saved conversation
                page.wait_for_selector("#history .hrow", timeout=5000)
                assert page.locator("#history .hrow").count() >= 1

                # 3. Private mode toggle + local LLM response
                page.click("#privmode")
                assert page.locator("#privmode").get_attribute("aria-checked") == "true"
                page.fill("#q", "Geheime Frage nur lokal")
                page.click("#send")
                page.wait_for_function(
                    "() => document.querySelectorAll('#thread .turn').length === 2 "
                    "&& !document.getElementById('send')?.classList.contains('stop')",
                    timeout=10000,
                )
                second_ans = page.locator("#thread .turn .answer").nth(1).inner_text()
                assert "Lokale Antwort zu: Geheime Frage nur lokal" in second_ans, second_ans

                # Turn private mode back off
                page.click("#privmode")
                assert page.locator("#privmode").get_attribute("aria-checked") == "false"

                # 4. File upload chip & New Chat reset
                page.set_input_files("#file", str(sample_upload))
                page.wait_for_selector("#attached .filechip", timeout=5000)
                assert "anhang.txt" in page.locator("#attached").inner_text()
                page.click("#new")
                page.wait_for_function(
                    "() => document.querySelectorAll('#thread .turn').length === 0 "
                    "&& document.querySelectorAll('#attached .filechip').length === 0",
                    timeout=5000,
                )

                # 5. Audit log dialog: view entries and clear log
                page.click("#openaudit")
                page.wait_for_selector("#auditdlg[open]", timeout=5000)
                assert page.locator("#auditlist").inner_text().strip() != ""
                page.once("dialog", lambda d: d.accept())
                page.click("#clearaudit")
                page.wait_for_function(
                    "() => document.getElementById('auditlist')?.textContent?.includes('leer')",
                    timeout=5000,
                )
                page.click("#closeaudit")

                # 6. Settings dialog: test local connection & switch language to English
                page.locator("aside .gear[data-settings]").click()
                page.wait_for_selector("#settings[open]", timeout=5000)
                page.click("#test")
                page.wait_for_function(
                    "() => document.getElementById('testmsg')?.classList.contains('ok')",
                    timeout=5000,
                )
                page.select_option("select[name='language']", "en")
                page.click("#save")
                page.wait_for_function(
                    "() => !document.getElementById('settings')?.open",
                    timeout=5000,
                )
                assert "What would you like to know?" in page.locator("#hero h1").inner_text()

                # 7. Reload saved conversation from history sidebar
                page.locator("#history .hrow .hopen").first.click()
                page.wait_for_selector("#thread .turn", timeout=5000)
                assert "Urs Tanner" in page.locator("#thread").inner_text()

                assert not page_errors, f"Uncaught page errors: {page_errors}"
                assert not console_errors, f"Console errors: {console_errors}"
                browser.close()
        finally:
            core.CONFIG_PATH = orig_config_path
            app.AUDIT_PATH = orig_audit_path
            history.HISTORY_DIR = orig_history_dir
            app.cloud_command = orig_cloud_cmd
            ui.open_window = orig_open
            ui.shutil.which = orig_which
            llm_srv.shutdown()

    print("test_ui_e2e: ok")


if __name__ == "__main__":
    run_e2e()
