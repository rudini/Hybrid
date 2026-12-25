"""Deterministic End-to-End PTY tests for `veilo --tui`.

Spawns the real `veilo --tui` interactive prompt inside a pseudo-terminal (`pty.openpty()`)
with a local mock HTTP server for the local LLM, a mock Gate, and fake cloud CLIs (`claude` & `agy`).
No network, no real cloud API calls, no 1.2 GB model download — runs in ~3 seconds.
"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import fcntl
import json
import os
import pty
import re
import select
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
from pathlib import Path

ANSI_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[()][A-B0-2]|[@-Z\\-_])")


def strip_ansi(s: str) -> str:
    return ANSI_RE.sub("", s).replace("\r\n", "\n").replace("\r", "\n")


def run_pty_session(script_body: str, interactions: list[tuple[str, str]], extra_env: dict | None = None,
                    background: bytes = b"", typed_early: bytes = b"") -> tuple[int, str, str]:
    """Run a Python driver inside a real PTY, sending scripted keystrokes when triggers appear.
    `background`: the colour this terminal reports when asked, e.g. b"ffff/ffff/ffff"; empty: it does not say."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 36, 120, 0, 0))
    env = os.environ.copy()
    env.update({"TERM": "xterm-256color", "COLORTERM": "truecolor", "PYTHONUNBUFFERED": "1"})
    if extra_env:
        env.update(extra_env)

    def _attach_ctty():
        os.setsid()
        fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

    proc = subprocess.Popen(
        [sys.executable, "-c", script_body],
        stdin=slave, stdout=slave, stderr=slave, env=env, close_fds=True,
        preexec_fn=_attach_ctty,
    )
    os.close(slave)

    raw_buf = ""

    def wait_for(marker: str, since: int, timeout: float = 15.0) -> bool:
        nonlocal raw_buf
        end = time.time() + timeout
        while time.time() < end:
            if proc.poll() is not None:
                while True:
                    r, _, _ = select.select([master], [], [], 0.05)
                    if not r:
                        break
                    try:
                        c = os.read(master, 4096)
                    except OSError:
                        break
                    if not c:
                        break
                    raw_buf += c.decode("utf-8", "replace")
                return marker in strip_ansi(raw_buf)[since:]
            r, _, _ = select.select([master], [], [], 0.05)
            if r:
                try:
                    c = os.read(master, 4096)
                except OSError:
                    break
                if not c:
                    break
                if b"\x1b[6n" in c:
                    os.write(master, b"\x1b[1;1R")
                if b"\x1b]11;?" in c:  # a key typed at that moment must not get lost
                    said = b"\x1b]11;rgb:" + background + b"\x1b\\" if background else b""
                    os.write(master, typed_early + said + b"\x1b[?62;22c")
                raw_buf += c.decode("utf-8", "replace")
                if marker in strip_ansi(raw_buf)[since:]:
                    return True
        return marker in strip_ansi(raw_buf)[since:]

    cursor = 0
    for marker, to_send in interactions:
        ok = wait_for(marker, cursor)
        assert ok, f"Timed out waiting for {marker!r} after pos {cursor}.\nCaptured:\n{strip_ansi(raw_buf)}"
        if not to_send:  # only a check: what follows it (the next prompt) may be in the buffer already
            cursor = strip_ansi(raw_buf).index(marker, cursor) + len(marker)
            continue
        cursor = len(strip_ansi(raw_buf))
        time.sleep(0.08)
        os.write(master, to_send.encode("utf-8"))

    # Keep reading while the TUI exits: on macOS a session leader's exit waits until its terminal output is read,
    # so a plain proc.wait() with nobody reading the master can hang until the timeout.
    end = time.time() + 10
    while proc.poll() is None and time.time() < end:
        r, _, _ = select.select([master], [], [], 0.05)
        if r:
            try:
                c = os.read(master, 4096)
            except OSError:
                c = b""
            raw_buf += c.decode("utf-8", "replace")
    if proc.poll() is None:
        proc.terminate()
    code = proc.wait(timeout=5)
    # Drain remaining bytes
    while True:
        r, _, _ = select.select([master], [], [], 0.05)
        if not r:
            break
        try:
            c = os.read(master, 4096)
        except OSError:
            break
        if not c:
            break
        raw_buf += c.decode("utf-8", "replace")
    os.close(master)
    return code, raw_buf, strip_ansi(raw_buf)


# Build isolated temp workspace exercising the real TuiApp + PromptSession + SessionRunner + MockGate inside a PTY!
tmp = Path(tempfile.mkdtemp(prefix="veilo-e2e-")).resolve()
__import__("atexit").register(__import__("shutil").rmtree, tmp, ignore_errors=True)
data_dir = tmp / "Steuern_2025"
data_dir.mkdir()
(data_dir / "geheim.txt").write_text("Beat Zurbuchen verdient CHF 120'000")
fake_home = tmp / "fake_home"
fake_home.mkdir()
audit_file = fake_home / "audit.jsonl"

DRIVER_TEMPLATE = f"""
import json, os, sys, tempfile, time
from pathlib import Path
from veilo import app, gate as gate_mod, tui

gate_mod.HOME = Path({str(fake_home)!r})
app.AUDIT_PATH = Path({str(audit_file)!r})

class MockGate:
    def scan(self, text):
        spans = []
        if (i := text.find("sk-")) >= 0:
            spans.append((i, i + 27, "secret"))
        if (i := text.find("Beat Zurbuchen")) >= 0:
            spans.append((i, i + 14, "private_person"))
        return spans, "Beat Zurbuchen" in text

cfg = {{
    "cloud": "claude",
    "cloud_model": "",
    "local_url": "http://127.0.0.1:1234/v1",
    "local_model": "mock-qwen",
    "local_api_key": "",
    "allow_insecure_http": False,
    "always_local": [],
    "upload_anyway": [],
    "allowed_folders": [],
}}
root = Path({str(data_dir)!r})
session = app.Session(cfg, [root], MockGate())

def fake_local_chat(c, msgs):
    return {{"role": "assistant", "content": "Lokale Zusammenfassung: Beat Zurbuchen, Lohn CHF 120'000, Datei geheim.txt. \\x1b]52;c;ZXZpbA==\\x1b\\\\ [/]"}}

app.local_chat = fake_local_chat

def fake_run_cloud(cmd, cwd, restore, out=None, on_tool=None, on_start=None):
    import subprocess
    if "SLOW_TURN" in cmd[1]:
        proc = subprocess.Popen(["sh", "-c", "sleep 10"], start_new_session=True)
        if on_start:
            on_start(proc)
        return proc.wait()
    # Realistic interleaved Claude flow: preamble -> read_file refused -> ask_local -> final streamed answer
    out(restore("Ich schaue mir den Ordner an. "))
    on_tool("mcp__veilo__read_file", {{"path": "geheim.txt"}})
    session.read_file("geheim.txt")  # triggers BLEIBT LOKAL!
    on_tool("mcp__veilo__ask_local", {{"task": "Zusammenfassen", "paths": ["geheim.txt"]}})
    session.ask_local("Zusammenfassen", ["geheim.txt"])
    out(restore("Zusammenfassung für [PERSON_1]: CHF 120'000 und [bold red][/] \\x1b]52;c;ZXZpbA==\\x1b\\\\ sicher."))
    return 0

app.missing_cloud_cli = lambda cfg: ""  # the cloud is a stand-in here: no real CLI needed
app.cloud_command = lambda cfg, prompt, url, wd, sid, first, lock=None: ["claude", prompt]
app.run_cloud = fake_run_cloud

with tempfile.TemporaryDirectory() as wd:
    tui.run_tui(cfg, session, MockGate(), "http://127.0.0.1:9999/mcp", wd)
"""

# E2E Scenario:
# 1) Welcome banner + prompt appears
# 2) Veilo turn: preamble + read_file refused + ask_local + LOKALE KI panel + post-tool Claude answer + Datenschutz footer
# 3) /privacy shows Beat Zurbuchen <-> [PERSON_1]
# 4) /outbox shows redacted outgoing text (no raw Beat Zurbuchen)
# 5) Blocked hard secret prompt (never sent, NO tui_history written to disk!)
# 6) Shift+Tab toggles Privat-Modus -> local-only question answered by mock HTTP local LLM
# 7) Shift+Tab toggles back to Hybrid-Modus -> SLOW_TURN cancelled via Ctrl+C -> TUI stays alive!
# 8) /quit exits cleanly with code 0
interactions = [
    ("❯", "Fasse geheim.txt zusammen\r"),
    ("Datenschutz:", "/privacy\r"),
    ("Beat Zurbuchen", "/outbox\r"),
    ("Ergebnis des lokalen Modells", "Hier mein Key sk-" + "a" * 24 + "\r"),
    ("Nicht gesendet", "\x1b[Z"),  # Shift+Tab -> Privat-Modus
    ("Privat-Modus", "Lokale Frage bitte\r"),
    ("0 Bytes verliessen diesen Mac", "\x1b[Z"),  # Shift+Tab -> Hybrid-Modus
    ("Hybrid-Modus", "SLOW_TURN\r"),
    ("arbeitet", "\x1b"),  # bare Esc cancels ONLY the running turn!
    ("Abgebrochen.", "SLOW_TURN\r"),
    ("arbeitet", "\x03"),  # Ctrl+C also cancels ONLY the running turn!
    ("Abgebrochen.", "/quit\r"),
]

code, raw, clean = run_pty_session(DRIVER_TEMPLATE, interactions)

assert code == 0, f"Expected exit 0, got {code}\n{clean}"
# Verify both preamble AND post-tool streamed answer rendered
assert "Ich schaue mir den Ordner an." in clean, clean
assert "Zusammenfassung für Beat Zurbuchen: CHF 120'000" in clean, clean
# Verify Privacy Gate badge & Local AI panel rendered
assert "BLEIBT LOKAL" in clean and "LOKALE KI" in clean, clean
# Verify OSC 52 clipboard injection was completely stripped from raw PTY output!
assert "\x1b]52;" not in raw, repr(raw)
# Verify NO plaintext tui_history file was created on disk (even after hard secret & /local prompts!)
assert not (fake_home / "tui_history").exists(), "tui_history should not persist secrets/PII to disk!"
# Verify Privat-Modus worked and BOTH Esc and Ctrl+C cancelled cleanly without killing the TUI
assert "Lokale Zusammenfassung: Beat Zurbuchen" in clean, clean
assert "Abbruch angefordert (Esc)" in clean and clean.count("Abgebrochen.") >= 2, clean

# Approve before sending: Ctrl+C at the question keeps the text back and stops the turn, in one press; the TUI goes on
rv_driver = DRIVER_TEMPLATE.replace('"allowed_folders": [],', '"allowed_folders": [], "review_outgoing": True,').replace(
    "app.run_cloud = fake_run_cloud", "app.run_cloud = lambda *a, **k: print('CLOUD-RAN')")
code, raw, clean = run_pty_session(rv_driver, [
    ("❯", "Was plant Beat Zurbuchen\r"),
    ("ganzer Text", "\x03"),
    ("zurückgehalten", ""),
    ("❯", "Nochmals fragen\r"),
    ("ganzer Text", "e\r"),
    ("leer = zurück", "\x03"),  # inside "replace a passage" it only goes back
    ("ganzer Text", "n\r"),
    ("zurückgehalten", ""),
    ("❯", "/quit\r"),
])
assert code == 0 and "CLOUD-RAN" not in clean, f"exit {code}\n{clean}"
assert clean.count("Abbruch angefordert") == 1, clean

# The same terminal in French, then switched to Italian with /lang; /local and Shift+Tab follow in Italian
fr_driver = DRIVER_TEMPLATE.replace('"allowed_folders": [],', '"allowed_folders": [], "language": "fr",')
assert fr_driver != DRIVER_TEMPLATE
code, raw, clean = run_pty_session(fr_driver, [
    ("❯", "/status\r"),
    ("Français (fr)", ""),
    ("❯", "/lang italiano\r"),  # wait for the prompt: typing while /status still prints can be lost (macOS)
    ("Lingua impostata su italiano", ""),
    ("❯", "/local\r"),
    ("Modalità privata attiva", ""),
    ("❯", "\x1b[Z"),  # Shift+Tab -> back to modalità ibrida
    ("Modalità ibrida", "/quit\r"),
])
assert code == 0, f"Expected exit 0, got {code}\n{clean}"
assert "Saisissez une question" in clean and "Mode hybride" in clean, clean
assert "lavora solo il modello locale" in clean, clean

# Greens and oranges follow the background the terminal reports; without an answer they suit white and black.
# The local model is on another device here, so the banner shows its name in orange.
remote_driver = DRIVER_TEMPLATE.replace("http://127.0.0.1:1234/v1", "https://gpu.invalid/v1")
assert remote_driver != DRIVER_TEMPLATE
for background, green, orange in ((b"ffff/ffff/ffff", "11;107;67", "154;79;0"), (b"1e1e/1e1e/1e1e", "95;212;151", "240;168;72"),
                                  (b"", "14;135;74", "180;95;6")):
    code, raw, clean = run_pty_session(remote_driver, [("❯", "/quit\r")], {"COLORFGBG": ""}, background)
    assert code == 0 and "gpu.invalid" in clean, clean
    assert f"38;2;{green}m" in raw and f"38;2;{orange}mmock-qwen" in raw, (background, repr(raw[:1500]))
    others = {"11;107;67", "95;212;151", "14;135;74", "154;79;0", "240;168;72", "180;95;6"} - {green, orange}
    assert not any(f"38;2;{o}m" in raw.split("❯")[0] for o in others), (background, repr(raw[:1500]))
    assert "11;rgb" not in clean and "62;22c" not in clean, clean  # the reply is read, not shown or typed
# what was typed while the terminal answered stands at the first prompt
code, raw, clean = run_pty_session(DRIVER_TEMPLATE, [("❯ /st", "atus\r"), ("Deutsch (de)", ""), ("❯", "/quit\r")],
                                   background=b"0000/0000/0000", typed_early=b"/st")
assert code == 0, clean

print("ok")
