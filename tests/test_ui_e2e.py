"""Deterministic Browser End-to-End tests for `veilo --ui` (`veilo/ui.py` + `veilo/ui.html`).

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
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from veilo import app, core, history, ui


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


class DropServer:
    """A device that takes the request and then breaks the connection without an answer."""

    def __enter__(self) -> str:
        self.got = b""
        self._srv = socket.create_server(("127.0.0.1", 0))
        threading.Thread(target=self._run, daemon=True).start()
        return f"http://127.0.0.1:{self._srv.getsockname()[1]}/v1"

    def _run(self) -> None:
        while True:
            try:
                conn, _ = self._srv.accept()
            except OSError:
                return
            conn.settimeout(5)
            while not self.got.rstrip().endswith(b"}") and (part := conn.recv(65536)):  # headers and JSON come apart
                self.got += part
            conn.close()

    def __exit__(self, *_exc) -> None:
        self._srv.close()


def requests_busy(base_url: str) -> bool:
    """Whether a turn runs: clearing the audit log is refused then (409)."""
    req = urllib.request.Request(base_url.replace("/?", "/audit/clear?"), data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5):
            return False
    except urllib.error.HTTPError as exc:
        assert exc.code == 409, exc
        return True


def wait_until_free(base_url: str, seconds: float = 8) -> bool:
    """True once no turn runs. One free answer counts: the check itself holds the lock for a moment, so a second
    one right after it could be refused."""
    end = time.time() + seconds
    while time.time() < end:
        if not requests_busy(base_url):
            return True
        time.sleep(0.2)
    return False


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
            "if 'LIMITTEST' in prompt:\n"
            "    sys.stderr.write('\\x1b[91mError: \\x1b[0mFree usage limit reached. Subscribe to keep going\\n')\n"
            "    sys.exit(1)\n"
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
                # the version number is readable in both colour schemes (4.5:1), opacity included
                for scheme in ("dark", "light"):
                    page.emulate_media(color_scheme=scheme)
                    page.wait_for_timeout(300)  # colours fade over
                    ratio = page.evaluate("""() => {
                      const el = document.querySelector(".status .version"), rgb = (c) => c.match(/[\\d.]+/g).map(Number);
                      let bgEl = el, alpha = 1;
                      while (bgEl && (rgb(getComputedStyle(bgEl).backgroundColor)[3] ?? 1) === 0) bgEl = bgEl.parentElement;
                      for (let e = el; e && e !== bgEl; e = e.parentElement) alpha *= +getComputedStyle(e).opacity;
                      const bg = rgb(getComputedStyle(bgEl).backgroundColor), fg = rgb(getComputedStyle(el).color);
                      const lum = (c) => c.slice(0, 3).map((v) => (v /= 255) <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
                        .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
                      const a = lum(fg.map((v, i) => v * alpha + bg[i] * (1 - alpha))), b = lum(bg);
                      return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
                    }""")
                    assert ratio >= 4.5, f"version number, {scheme}: {ratio:.2f}:1"
                page.wait_for_function(
                    "() => document.getElementById('localtxt')?.textContent?.includes('bereit')",
                    timeout=5000,
                )

                # 2. Veilo turn: PII redaction/restoration, URL with `*`, separator-only table line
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

                # 7b. French and Italian: the page follows the language, the shown turn too; then back to English
                for lang, local_only, settings, saved in (("fr", "Local uniquement", "Réglages", "Réponse enregistrée"),
                                                          ("it", "Solo locale", "Impostazioni", "Risposta salvata"),
                                                          ("en", "Local only", "Settings", "Saved answer")):
                    page.locator("aside .gear[data-settings]").click()
                    page.wait_for_selector("#settings[open]", timeout=5000)
                    page.select_option("select[name='language']", lang)
                    page.click("#save")
                    page.wait_for_function("() => !document.getElementById('settings')?.open", timeout=5000)
                    assert cfg["language"] == lang and page.evaluate("document.documentElement.lang") == lang
                    assert page.locator("#privmode").get_attribute("data-l") == local_only
                    assert page.locator("aside .gear[data-settings]").inner_text().strip() == settings
                    assert page.locator("#set-title").text_content() == settings
                    assert saved in page.locator("#thread .verdict").first.text_content(), lang  # the shown turn too
                    page.screenshot(path=str(tmp_path / f"lang-{lang}.png"))

                # 8.Approve before sending: the question waits in a card; the user marks more, sends, or keeps it back
                page.locator("aside .gear[data-settings]").click()
                page.wait_for_selector("#settings[open]", timeout=5000)
                page.check("input[name='review_outgoing']")
                page.click("#save")
                page.wait_for_function("() => !document.getElementById('settings')?.open", timeout=5000)
                assert cfg["review_outgoing"] is True
                page.click("#new")
                page.fill("#q", "What does Urs Tanner plan for Projekt Adler?")
                page.click("#send")
                card = page.locator("#thread .turn .review").first
                card.wait_for(state="visible", timeout=10000)
                assert "Your question" in card.inner_text(), card.inner_text()
                tok = card.locator(".sent .tok").first
                assert tok.inner_text() == "[PERSON_1]" and "Urs Tanner" in (tok.get_attribute("title") or "")
                # a selection that touches the blacked-out placeholder cannot be replaced again
                page.evaluate("""() => {
                  const pre = document.querySelector('#thread .review .sent'), tok = pre.querySelector('.tok');
                  const r = document.createRange(); r.setStart(tok.firstChild, 3); r.setEnd(tok.nextSibling, 5);
                  getSelection().removeAllRanges(); getSelection().addRange(r);
                  pre.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
                }""")
                assert card.locator("[data-mark]").is_disabled() and card.locator("[data-mark]").inner_text() == "Already replaced"
                # select "Projekt Adler" in the text as a user would, then replace it
                page.evaluate("""() => {
                  const pre = document.querySelector('#thread .review .sent');
                  const walker = document.createTreeWalker(pre, NodeFilter.SHOW_TEXT);
                  for (let n; (n = walker.nextNode());) {
                    const i = n.data.indexOf('Projekt Adler');
                    if (i < 0) continue;
                    const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + 13);
                    getSelection().removeAllRanges(); getSelection().addRange(r);
                    pre.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); return;
                  }
                  throw new Error('text not found');
                }""")
                card.locator("[data-mark]").click()
                assert card.locator(".sent mark.add").inner_text() == "Projekt Adler"
                assert "Projekt Adler" in card.locator(".extras").inner_text()
                page.screenshot(path=str(tmp_path / "review.png"))
                card.locator("[data-send]").click()
                page.wait_for_function("() => !document.getElementById('send')?.classList.contains('stop')", timeout=10000)
                assert "Sent, 1 more replaced" in card.inner_text(), card.inner_text()
                sent_q = session.outbox[0]["text"]
                assert "Projekt Adler" not in sent_q and "Urs Tanner" not in sent_q and "[PII_" in sent_q, sent_q
                # keep the next question back: nothing goes to the cloud
                page.fill("#q", "Second question about Urs Tanner")
                page.click("#send")
                card2 = page.locator("#thread .turn").nth(1).locator(".review")
                card2.wait_for(state="visible", timeout=10000)
                card2.locator("[data-withhold]").click()
                page.wait_for_function("() => !document.getElementById('send')?.classList.contains('stop')", timeout=10000)
                turn2 = page.locator("#thread .turn").nth(1).inner_text()
                assert "Not sent" in turn2 and "You kept your question back" in turn2, turn2
                assert session.outbox == []
                # a used-up quota gets a plain explanation; the raw CLI text stays under the details, without escape codes
                page.fill("#q", "LIMITTEST")
                page.click("#send")
                card3 = page.locator("#thread .turn").nth(2).locator(".review")
                card3.wait_for(state="visible", timeout=10000)
                card3.locator("[data-send]").click()
                page.wait_for_function("() => !document.getElementById('send')?.classList.contains('stop')", timeout=10000)
                turn3 = page.locator("#thread .turn").nth(2)
                assert "quota is used up" in turn3.inner_text(), turn3.inner_text()
                raw = turn3.locator(".alert").text_content()
                assert "Free usage limit reached" in raw and "\x1b" not in raw and "[91m" not in raw, raw

                # 9. The card never takes the focus to "Send", and not at all from someone who is typing
                page.click("#new")
                page.wait_for_function("() => !document.querySelector('#thread .turn')", timeout=5000)
                page.fill("#q", "Plan by Urs Tanner")
                page.keyboard.press("Enter")
                card4 = page.locator("#thread .turn .review").first
                card4.wait_for(state="visible", timeout=10000)
                assert page.evaluate("() => document.activeElement.classList.contains('review')")
                page.keyboard.press("Space")
                page.keyboard.press("Enter")
                page.wait_for_timeout(300)
                assert "decided" not in card4.get_attribute("class"), "a key press released the text"
                card4.locator("[data-withhold]").click()
                page.wait_for_function("() => !document.getElementById('send')?.classList.contains('stop')", timeout=10000)
                review_hook = session.review_hook
                session.review_hook = lambda item: time.sleep(1) or review_hook(item)  # the card comes while they type
                page.fill("#q", "Another plan by Urs Tanner")
                page.keyboard.press("Enter")
                page.keyboard.type("and then")
                card5 = page.locator("#thread .turn").nth(1).locator(".review")
                card5.wait_for(state="visible", timeout=10000)
                page.keyboard.type(" what else")
                assert page.input_value("#q") == "and then what else"
                assert "decided" not in card5.get_attribute("class")
                session.review_hook = review_hook

                # 10. Reload with the card open: the text is kept back and Veilo is free again
                assert not session.outbox
                page.reload()
                assert wait_until_free(base_url), "still busy after the page with the card was reloaded"
                assert not session.outbox, session.outbox

                # the reloaded page asked for a clean start while the old question was still ending: refused (409), as intended
                page.wait_for_function("() => document.getElementById('localtxt')?.textContent?.includes('ready')", timeout=5000)
                assert all("409" in e for e in console_errors) and len(console_errors) <= 1, console_errors
                console_errors.clear()

                # 11. A question of another window can be stopped from the busy notice
                page.wait_for_function("() => document.getElementById('q')")
                page.fill("#q", "Plan by Urs Tanner")
                page.click("#send")
                page.locator("#thread .turn .review").first.wait_for(state="visible", timeout=10000)
                other = context.new_page()  # its 409 is expected, so this page's console is not checked
                other.goto(base_url)
                other.fill("#q", "Second window")
                other.click("#send")
                other.locator("[data-stoprunning]").click(timeout=10000)
                other.wait_for_function("() => document.querySelector('#thread .notice').textContent.includes('question stopped')", timeout=5000)
                page.wait_for_function("() => !document.getElementById('send')?.classList.contains('stop')", timeout=10000)
                assert "Not sent" in page.locator("#thread .turn .review").first.inner_text()
                other.locator("#thread .notice .retry").first.click()
                other.locator("#thread .turn").nth(1).locator(".review").wait_for(state="visible", timeout=10000)
                other.close()
                page.reload()
                page.wait_for_function("() => document.getElementById('localtxt')?.textContent?.includes('ready')", timeout=10000)
                assert wait_until_free(base_url), "still busy after the window with the card was closed"

                # 12. A reopened conversation shows the web lock its next question really gets
                for n, turn_cloud in enumerate(("claude", "codex"), 1):
                    history.save_turn(f"weblock-0000000{n}", f"Lock {turn_cloud}", "Answer", cloud=turn_cloud)
                for cloud, strict, opened, lock in (("claude", False, "claude", "search only"), ("claude", False, "codex", ""),
                                                    ("claude", True, "claude", "off"), ("codex", False, "codex", "off"),
                                                    ("codex", False, "claude", "")):
                    cfg.update(cloud=cloud, strict_privacy=strict)
                    page.evaluate(f"async () => {{ await loadInfo(); await openConversation('weblock-0000000{1 if opened == 'claude' else 2}'); }}")
                    shown = page.evaluate("() => { const w = document.getElementById('webtool');"
                                          " return w.classList.contains('fetchoff') ? [w.dataset.off, w.title] : ['', w.title]; }")
                    assert shown[0] == (f"Web: {lock}" if lock else ""), (cloud, strict, opened, shown)
                    assert ("web search and web pages are locked" in shown[1]) == (lock == "off"), shown
                # strict mode with Codex or OpenCode: no web search at all, so the button says so before any file access
                for cloud, strict, never in (("codex", True, True), ("opencode", True, True), ("claude", True, False), ("codex", False, False)):
                    cfg.update(cloud=cloud, strict_privacy=strict)
                    page.evaluate("async () => { await loadInfo(); fetchOff(false); }")
                    shown = page.evaluate("() => { const w = document.getElementById('webtool');"
                                          " return [w.classList.contains('fetchoff'), w.dataset.off, w.title, document.getElementById('stricttxt').textContent]; }")
                    assert shown[0] == never and ("not even before" in shown[2]) == never, (cloud, strict, shown)
                    assert (shown[3] == "Strict mode: no web search") == never and (not never or shown[1] == "Web: off"), shown
                cfg.update(cloud="claude", strict_privacy=False)
                console_errors[:] = [e for e in console_errors if "409" not in e]  # the reload above met a running question

                # 13. The whole approval by keyboard: read the real values, type what else to replace, send; focus is never lost
                page.click("#new")
                page.wait_for_function("() => !document.querySelector('#thread .turn')", timeout=5000)
                page.fill("#q", "What does Urs Tanner plan for Projekt Adler?")
                page.keyboard.press("Enter")
                card6 = page.locator("#thread .turn .review").first
                card6.wait_for(state="visible", timeout=10000)
                focus = lambda: page.evaluate("() => { const a = document.activeElement; return a.id || a.getAttribute('aria-label') || a.className || a.tagName; }")

                def tab_to(selector: str) -> None:
                    for _ in range(12):
                        page.keyboard.press("Tab")
                        if page.evaluate("(s) => document.activeElement.matches(s)", selector):
                            return
                    raise AssertionError(f"{selector} not reached by Tab, focus on {focus()}")

                tab_to(".review .vals summary")
                assert "Urs Tanner" not in card6.inner_text()
                page.keyboard.press("Enter")
                assert "[PERSON_1] = Urs Tanner" in card6.locator(".vals").inner_text()
                tab_to(".review .addrow input")
                for typed, says in (("Nicht da", "not in the text"), ("PERSON_1", "already replaced")):
                    page.keyboard.type(typed)
                    page.keyboard.press("Enter")
                    assert says in card6.locator(".addmsg").inner_text(), card6.inner_text()
                    page.keyboard.press("ControlOrMeta+a")
                page.keyboard.type("projekt  adler")
                page.keyboard.press("Enter")
                assert card6.locator(".sent mark.add").inner_text() == "Projekt Adler" and card6.locator(".addmsg").inner_text() == ""
                assert page.evaluate("() => document.activeElement.matches('.addrow input') && !document.activeElement.value")
                assert "decided" not in card6.get_attribute("class"), "Enter in the field must not send"
                page.set_viewport_size({"width": 375, "height": 700})
                assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth"), "the card is too wide"
                page.screenshot(path=os.environ.get("REVIEW_SHOT") or str(tmp_path / "review-keys.png"))
                page.set_viewport_size({"width": 1280, "height": 800})
                tab_to(".review .xchip .chipx")
                page.keyboard.press("Enter")
                assert card6.locator("mark.add").count() == 0 and page.evaluate("() => document.activeElement.matches('.addrow input')")
                page.keyboard.type("Projekt Adler")
                page.keyboard.press("Enter")
                tab_to(".review [data-send]")
                page.keyboard.press("Enter")
                # on the card, or in the question field once the answer is there; never lost
                page.wait_for_function("() => document.activeElement.matches('.review.decided, #q')", timeout=5000)
                page.wait_for_function("() => !document.getElementById('send')?.classList.contains('stop')", timeout=10000)
                assert "Projekt Adler" not in session.outbox[0]["text"] and "[PII_" in session.outbox[0]["text"], session.outbox

                # 14. Lists that are made anew keep the keyboard focus: folders, saved conversations
                page.focus("#foldersbtn")
                page.keyboard.press("Enter")
                page.wait_for_function("() => document.activeElement.matches('#fgrid button')", timeout=5000)
                tile = page.evaluate("() => { const b = document.querySelector('#fgrid button.on'); b.focus(); return b.title; }")
                for pressed in ("false", "true"):
                    page.evaluate("() => { window.tileBefore = document.activeElement; }")
                    page.keyboard.press("Enter")
                    page.wait_for_function("() => !window.tileBefore.isConnected", timeout=5000)
                    now = page.evaluate("() => [document.activeElement.title, document.activeElement.getAttribute('aria-pressed'), document.activeElement.id]")
                    assert now[:2] == [tile, pressed], (now, tile, pressed)
                page.click("#foldersbtn")
                page.on("dialog", lambda d: d.accept())
                page.wait_for_function("() => document.querySelectorAll('#history .hrow').length > 2", timeout=5000)
                left = page.locator("#history .hrow").count()
                second = page.locator("#history .hrow").nth(1).get_attribute("data-id")
                page.locator("#history .hdel").first.focus()  # not the open conversation: that one moves on to the question field
                if page.locator("#history .hrow").first.get_attribute("class") == "hrow active":
                    page.locator("#history .hdel").nth(1).focus()
                    second = page.locator("#history .hrow").nth(2).get_attribute("data-id")
                page.keyboard.press("Enter")
                page.wait_for_function(f"() => document.querySelectorAll('#history .hrow').length === {left - 1}", timeout=5000)
                assert page.evaluate("() => [document.activeElement.className.split(' ')[0], document.activeElement.closest('.hrow')?.dataset.id]") == ["hopen", second]

                # 15. The local model runs on another device: every text agrees on whether something went there
                remote_host, good_url = core.remote_host, cfg["local_url"]
                core.remote_host = lambda _url: "gpu.example.net"
                drop = DropServer()
                with drop as drop_url:
                    for url, reached in (("http://127.0.0.1:1/v1", False), (drop_url, True)):
                        cfg.update(local_url=url, review_outgoing=False)
                        page.click("#new")
                        page.evaluate("() => loadInfo()")
                        if page.get_attribute("#privmode", "aria-pressed") != "true":
                            page.click("#privmode")
                        page.fill("#q", "What is in the letter?")
                        page.click("#send")
                        page.locator("#thread .turn .alert").first.wait_for(state="visible", timeout=10000)
                        page.wait_for_function("() => !document.getElementById('send')?.classList.contains('stop')", timeout=10000)
                        turn = page.locator("#thread .turn").first
                        verdict, alert, body = (turn.locator(s).first.text_content() for s in (".verdict", ".alert", ".pbody"))
                        went = "may already have gone to the device «gpu»"
                        assert (went in verdict) == (went in alert) == reached, (url, verdict, alert)
                        assert ("nothing was sent" in verdict) == ("did not leave your Mac" in alert) == (not reached), (verdict, alert)
                        assert ("local model on «gpu»" in body) == reached and ("stayed completely on this Mac" in body) == (not reached), body
                assert b"What is in the letter?" in drop.got
                core.remote_host = remote_host
                cfg.update(local_url=good_url)
                console_errors[:] = [e for e in console_errors if "409" not in e]

                # 16. Down to 320 px (also 400 % zoom on a small screen) nothing runs out of the window sideways
                fits = """() => {
                  const w = document.documentElement.clientWidth, bad = [];
                  const root = document.querySelector("dialog[open]") || document.body;
                  if (document.documentElement.scrollWidth > w) bad.push("page " + document.documentElement.scrollWidth);
                  if (root !== document.body && root.scrollWidth > root.clientWidth) bad.push("dialog " + root.scrollWidth);
                  for (const el of root.querySelectorAll("button, a, input, select, textarea, h1, h2, p, .gate")) {
                    const r = el.getBoundingClientRect(), inScroller = el.closest(".scroll, pre, .tablewrap, table");
                    if (!r.width || inScroller || !el.checkVisibility({ visibilityProperty: true, opacityProperty: true })) continue;
                    const name = (el.id || el.className || el.tagName) + ": " + (el.getAttribute("aria-label") || el.textContent).trim().slice(0, 30);
                    if (r.right > w + 1 || r.left < -1) bad.push(`${name} at ${Math.round(r.left)}–${Math.round(r.right)}`);
                    if (el.closest(".topbar") && el.tagName === "BUTTON" && (r.width < 40 || r.height < 40)) bad.push(`${name} only ${Math.round(r.width)}x${Math.round(r.height)}`);
                  }
                  return bad;
                }"""
                misfits = []
                if page.get_attribute("#privmode", "aria-pressed") == "true":
                    page.click("#privmode")
                for lang in ("de", "en", "fr", "it"):
                    cfg.update(language=lang)
                    page.set_viewport_size({"width": 1280, "height": 800})
                    page.reload()
                    page.wait_for_function(f"() => document.documentElement.lang === '{lang}'")
                    page.evaluate("document.getElementById('seg-cloud').textContent = 'Antigravity'")  # the longest name
                    for view in ("start", "answer", "menu", "settings", "audit"):
                        page.set_viewport_size({"width": 1280, "height": 800})
                        if view == "answer":
                            page.fill("#q", "Budget?")
                            page.click("#send")
                            page.locator("#thread .turn.finished").first.wait_for(timeout=10000)
                        elif view == "settings":
                            page.click("aside .gear[data-settings]")
                            page.locator("#settings[open]").wait_for()
                        elif view == "audit":
                            page.click("#openaudit")
                            page.locator("#auditdlg[open]").wait_for()
                        for width in (320, 360, 375, 414):
                            page.set_viewport_size({"width": width, "height": 700})
                            if view == "menu":
                                page.click("#menubtn")
                            misfits += [f"{lang} {view} {width}: {b}" for b in page.evaluate(fits)]
                            if view == "menu":
                                page.keyboard.press("Escape")
                        if view in ("settings", "audit"):
                            page.keyboard.press("Escape")
                assert not misfits, "\n".join(misfits)
                cfg.update(language="en")

                # 16b. A low window (400 % zoom on a laptop): the answer keeps about half of the height, the composer stays whole
                low = []
                for lang in ("de", "fr"):
                    cfg.update(language=lang)
                    page.set_viewport_size({"width": 1280, "height": 800})
                    page.reload()
                    page.wait_for_function(f"() => document.documentElement.lang === '{lang}'")
                    page.fill("#q", "Budget?")
                    page.click("#send")
                    page.locator("#thread .turn.finished").first.wait_for(timeout=10000)
                    for width, height in ((320, 256), (640, 360), (1000, 300), (1280, 400)):
                        page.set_viewport_size({"width": width, "height": height})
                        covered = page.evaluate("""() => {
                          const bar = document.querySelector(".topbar");
                          return document.getElementById("dock").offsetHeight + (getComputedStyle(bar).position === "sticky" ? bar.offsetHeight : 0);
                        }""")
                        if covered > .52 * height:
                            low.append(f"{lang} {width}x{height}: {covered} px covered")
                        low += [f"{lang} {width}x{height}: {b}" for b in page.evaluate(fits)]
                    page.set_viewport_size({"width": 320, "height": 256})
                    page.click("#foldersbtn")
                    page.locator("#folderpanel button").first.wait_for()
                    if (top := page.evaluate("document.getElementById('dock').getBoundingClientRect().top")) < 0:
                        low.append(f"{lang}: the folder panel starts above the window ({top})")
                    page.keyboard.press("Escape")
                assert not low, "\n".join(low)
                cfg.update(language="en")

                # 17. Screen reader: repeated buttons say what they belong to; the model download speaks up now and then
                page.set_viewport_size({"width": 1280, "height": 800})
                page.reload()
                page.locator("#history .hdel").first.wait_for()
                rows = page.eval_on_selector_all("#history .hrow", "rs => rs.map(r => [r.querySelector('.hopen').textContent, r.querySelector('.hdel').getAttribute('aria-label')])")
                assert rows and all(label == f"Delete conversation “{title}”" for title, label in rows), rows
                names = page.evaluate("""() => {
                  const wrap = extRow("notes", "", () => {}, () => {}, true);
                  return [...wrap.querySelectorAll("button")].map((b) => b.getAttribute("aria-label"));
                }""")
                assert names == ["Test: notes", "Edit: notes", "Delete: notes"], names

                model = {"ok": False, "state": "downloading", "done_gb": 0.1}
                page.route("**/settings/test*", lambda r: r.fulfill(json={"ok": model["ok"]}))
                page.route("**/local/status*", lambda r: r.fulfill(json={
                    "active": True, "model": "Gemma", "repo": "g", "size_gb": 10.0, "state": model["state"], "done_gb": model["done_gb"]}))
                page.focus("#q")
                page.evaluate("""() => { window.heard = [];
                  new MutationObserver(() => { const t = document.getElementById("mw-live").textContent; if (t) heard.push(t); })
                    .observe(document.getElementById("mw-live"), { childList: true, characterData: true, subtree: true }); }""")
                focused = lambda: page.evaluate("document.activeElement.id")
                for done in (0.1, 0.3, 0.6, 0.9, 1.1, 1.4, 1.9, 2.0):
                    model["done_gb"] = done
                    page.evaluate("checkLocal(true)")
                assert "2 of 10 GB" in page.text_content("#mw-state") and focused() == "mw-title", focused()
                assert page.evaluate("heard") == ["Downloading: 0.1 of 10 GB (0 %)", "Downloading: 1.1 of 10 GB (10 %)",
                                                  "Downloading: 2 of 10 GB (20 %)"], page.evaluate("heard")
                assert not page.locator("#mw-state[role]").count()
                assert page.get_by_role("progressbar", name="Setting up Gemma").count() == 1
                model["state"] = "loading"
                page.evaluate("checkLocal(true)")
                page.evaluate("checkLocal(true)")
                model["state"] = "off"
                page.evaluate("checkLocal(true)")
                assert page.evaluate("heard.slice(3).map((t) => t.slice(0, 12))") == ["Loading into", "The download"], page.evaluate("heard")
                page.focus("#mw-retry")  # it goes away once the model starts again
                model["state"] = "loading"
                page.evaluate("checkLocal(true)")
                assert focused() == "mw-title", focused()
                model["ok"] = True
                page.evaluate("checkLocal(true)")
                assert focused() == "q" and page.locator("#modelwait").is_hidden(), focused()
                page.wait_for_function("() => document.getElementById('live').textContent === I18N.en.localReady")
                # the settings dialog shows the same figures: heard there in the same steps, under a steady name
                heard = page.evaluate("""() => { const el = document.createElement("div"), out = [];
                  for (const done_gb of [1, 1.5, 1.9, 2.2]) { hear(el, { state: "downloading", repo: "g", done_gb, size_gb: 10 }); out.push(el.textContent); }
                  return new Set(out).size; }""")
                assert heard == 2 and page.get_attribute("#builtin-live", "role") == "status" and not page.locator("#builtin-state[role]").count()
                page.unroute("**/settings/test*")
                page.unroute("**/local/status*")

                # 18. One "Ask again" per answer, whatever went wrong; the settings say that the checking model stays on
                for case, alerts in (("plain", []), ("error with retry", [True]), ("error without", [False]), ("two alerts", [True, True])):
                    shown = page.evaluate("""([alerts]) => {
                      const t = addTurn("Case");
                      for (const retry of alerts) t.alert("Title", "Text", null, retry);
                      t.done("", "Fehler.");
                      return [...document.querySelector("#thread .turn:last-child").querySelectorAll("button")]
                        .filter((b) => b.textContent.trim() === "Ask again" && b.checkVisibility()).length;
                    }""", [alerts])
                    assert shown == 1, (case, shown)
                from veilo import gate as gate_mod
                assert gate_mod.IDLE_SECONDS == 3600  # "one hour" below
                assert "one hour after the last check" in page.text_content("#gatenote")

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
