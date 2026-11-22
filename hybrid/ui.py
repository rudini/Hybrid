"""Browser UI for hybrid: one local page; each answer streams back as NDJSON on the POST that asked for it."""
from __future__ import annotations

import hmac
import ipaddress
import html
import json
import os
import queue
import re
import secrets
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import tomllib
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import app, core

PAGE = Path(__file__).with_name("ui.html").read_text("utf-8")
MAX_UPLOAD = 50 * 1024 * 1024


def allowed(host: str, port: int, given: str, token: str) -> bool:
    """Every web page in the browser can reach loopback: require our own Host (DNS rebinding) and the token."""
    return host in (f"127.0.0.1:{port}", f"localhost:{port}") and hmac.compare_digest(given, token)


CLOUDS = tuple(app.CLOUD_BINARY)


def public_settings(cfg: dict) -> dict:
    """What the page may see: everything editable except the API key itself."""
    return {"cloud": cfg["cloud"], "cloud_model": cfg["cloud_model"], "local_url": cfg["local_url"],
            "local_model": cfg["local_model"], "local_api_key_set": bool(cfg["local_api_key"]),
            "config_path": str(core.CONFIG_PATH), "env_path": str(core.CONFIG_PATH.parent / ".env")}


def _toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return "[" + ", ".join(json.dumps(str(x), ensure_ascii=False) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)  # JSON string escapes are valid TOML basic-string escapes


SHOWN_NAME = {"Desktop": "Schreibtisch", "Documents": "Dokumente", "Downloads": "Downloads"}


def suggested_folders(cfg: dict) -> list[Path]:
    """Tiles offered in the folder panel: Desktop, Documents, Downloads and allowed_folders from config.toml."""
    out = []
    for f in ["~/Desktop", "~/Documents", "~/Downloads", *(cfg.get("allowed_folders") or [])]:
        p = Path(f).expanduser().resolve()
        if p.is_dir() and p not in out:
            out.append(p)
    return out


def folder_ok(path: Path) -> Path:
    """Any single folder the user picks: inside the home folder or on an external drive (/Volumes), never home
    itself, a drive's top level or a credential directory (core.resolve blocks those for every file anyway)."""
    p = path.expanduser().resolve()
    home = Path.home().resolve()
    if not p.is_dir():
        raise ValueError("Diesen Ordner gibt es nicht.")
    on_drive = p.is_relative_to("/Volumes") and len(p.relative_to("/Volumes").parts) >= 2
    if p == home or not (p.is_relative_to(home) or on_drive):
        raise ValueError("Wählen Sie einen einzelnen Ordner, nicht den ganzen Benutzerordner oder ein ganzes Laufwerk.")
    rel = p.relative_to(home if p.is_relative_to(home) else "/Volumes").parts
    # hidden folders (.ssh, .kube, .config …) and ~/Library (mail, messages, browser profiles) hold app data
    if any(part.startswith(".") for part in rel) or (p.is_relative_to(home) and rel[0] == "Library") \
            or any(p.is_relative_to(home / d) for d in core.DENIED_HOME_DIRS):
        raise ValueError("Versteckte Ordner, die Library und Ordner mit Zugangsdaten bleiben immer gesperrt.")
    return p


def folder_card(p: Path, connected: bool) -> dict:
    try:
        n = sum(1 for e in p.iterdir() if not e.name.startswith("."))
    except OSError:  # macOS may ask the user first (privacy settings); until then the count is unknown
        n = None
    return {"path": str(p), "name": SHOWN_NAME.get(p.name, p.name) if p.parent == Path.home().resolve() else p.name,
            "items": n, "connected": connected}


def on_this_side(url: str) -> bool:
    """This Mac, the user's tailnet (*.ts.net, 100.64/10) or a private LAN address."""
    host = urlparse(url).hostname or ""
    if host == "localhost" or host.endswith(".ts.net"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")


def apply_settings(cfg: dict, data: dict, path: Path = core.CONFIG_PATH) -> bool:
    """Validate, save to the config file and apply in memory; returns True when the cloud agent changed."""
    new = {k: str(data[k]).strip() for k in ("cloud", "cloud_model", "local_url", "local_model") if k in data}
    if data.get("clear_api_key"):
        new["local_api_key"] = ""
    elif data.get("local_api_key"):
        new["local_api_key"] = str(data["local_api_key"]).strip()
    merged = cfg | new
    if merged["cloud"] not in CLOUDS:
        raise ValueError("Online-KI: claude, codex, opencode oder antigravity")
    if "cloud" in new and not shutil.which(app.CLOUD_BINARY[merged["cloud"]]):
        raise ValueError(f"{app.CLOUD_BINARY[merged['cloud']]} ist auf diesem Mac nicht installiert")
    if not merged["local_url"] or not merged["local_model"]:
        raise ValueError("URL und Name des lokalen Modells sind nötig")
    if "local_url" in new and new["local_url"] != cfg["local_url"] and not on_this_side(new["local_url"]) \
            and not data.get("confirm_remote"):
        raise ValueError("REMOTE: Diese Adresse liegt weder auf diesem Mac noch in Ihrem Tailscale- oder Heimnetz. "
                         "Das Modell dort liest Ihre Dateien ungeschwärzt. Nur speichern, wenn Sie diesem Server vertrauen.")
    try:
        core.check_local_url(merged["local_url"], cfg["allow_insecure_http"])
    except ValueError:
        raise ValueError("Diese Adresse ist unverschlüsseltes HTTP im Netzwerk: Ihre Dateien gingen ungeschützt dorthin. "
                         "Nutzen Sie https, eine Tailscale-Adresse oder localhost.") from None
    # The key goes to .env (an older key from config.toml moves there too); config.toml is rewritten from the
    # known keys without it, so comments in it are lost. CLI overrides of this run are not saved.
    stored = dict(core.DEFAULTS) | (tomllib.loads(path.read_text()) if path.exists() else {}) | new
    key = new["local_api_key"] if "local_api_key" in new else cfg["local_api_key"]
    core.write_env(path.parent / ".env", core.ENV_KEY, key)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(f"{k} = {_toml(stored[k])}\n" for k in core.DEFAULTS if k != "local_api_key"))
    os.chmod(tmp, 0o600)  # holds the local API key
    tmp.replace(path)
    changed = merged["cloud"] != cfg["cloud"] or merged["cloud_model"] != cfg["cloud_model"]
    cfg.update(new)
    return changed


def test_local(cfg: dict, data: dict) -> dict:
    """Ask the local server for its models, with the URL and key from the form (or the saved key)."""
    url = str(data.get("local_url") or cfg["local_url"]).strip()
    # the saved key only goes to the saved address, never to one just typed in
    key = str(data.get("local_api_key") or (cfg["local_api_key"] if url == cfg["local_url"] else ""))
    try:
        core.check_local_url(url, cfg["allow_insecure_http"])
        req = urllib.request.Request(url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"} if key else {})
        with urllib.request.urlopen(req, timeout=5) as r:
            models = [m.get("id", "") for m in json.load(r).get("data", [])]
        return {"ok": True, "models": [m for m in models if m]}
    except (ValueError, OSError) as exc:
        return {"ok": False, "error": str(getattr(exc, "reason", exc))}


def open_window(url: str) -> None:
    """A Chrome app window (no tabs, no address bar) feels like a Mac app; otherwise the default browser."""
    chrome = Path("/Applications/Google Chrome.app")
    if sys.platform == "darwin" and chrome.exists():
        subprocess.Popen(["open", "-na", str(chrome), "--args", f"--app={url}", "--window-size=1280,860"])
    else:
        webbrowser.open(url)


class _LoopbackServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer.server_bind looks up socket.getfqdn(host): a reverse DNS query that takes seconds on
        # macOS (mDNS) and is pointless for a server on 127.0.0.1.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


def run_ui(cfg: dict, session, gate, mcp_url: str, workdir: str, open_browser: bool = True, ready=None) -> None:
    token = secrets.token_urlsafe(24)
    state = {"proc": None, "stopped": False}
    # One cloud session per browser conversation (each tab, reload and "Neues Gespräch" makes a new id).
    convs: dict[str, dict] = {}

    def conversation(conv: str) -> dict:
        if conv not in convs:
            if len(convs) >= 200:  # shortcut: forget the oldest; their cloud sessions just can't be resumed here
                convs.pop(next(iter(convs)))
            convs[conv] = {"id": str(uuid.uuid4()), "first": True}
        return convs[conv]
    busy = threading.Lock()  # one cloud run at a time: the agent session is a single thread
    sink: dict = {"q": None}  # event queue of the running request
    # Uploads go from the browser to this Mac only; the tools then treat them like any other file behind the gate.
    started_with = list(session.roots)  # chosen at launch (folder + --dir): may always be connected again
    # Not in the system temp dir: sandboxed shell commands of cloud CLIs (Antigravity auto mode) may read that.
    app.gate_mod.HOME.mkdir(mode=0o700, exist_ok=True)
    uploads = Path(tempfile.mkdtemp(prefix="uploads-", dir=app.gate_mod.HOME)).resolve()
    session.roots.append(uploads)

    def hook(msg: str) -> None:
        q = sink["q"]
        if q:
            q.put({"type": "log", "msg": msg})

    def tool(name: str, args: dict) -> None:
        # "input" is what the cloud actually sent (placeholders stay, also in URLs and search terms);
        # "shown" restores only local file arguments, for display on this Mac.
        shown = {k: (session.pseudo.restore(v) if isinstance(v, str) else [session.pseudo.restore(x) for x in v])
                 for k, v in args.items() if k in ("path", "paths", "pattern", "task")}
        if name in ("WebSearch", "WebFetch"):  # left the Mac for a search engine or web site
            target = str(args.get("query") or args.get("url") or "")
            session.audit(name, [target], len(target), 0)
            session.outbox.append({"label": "Suchbegriff an die Suchmaschine" if name == "WebSearch" else "Webseite abgerufen",
                                   "text": target, "replaced": 0})
        sink["q"].put({"type": "tool", "name": name, "input": args, "shown": shown})

    def restore_marked(text: str) -> str:
        # \ue000token\ue002value\ue001: the page shows the value, marks it as put in by this Mac, and keeps the
        # token inside links so a click never carries a real value to a web site.
        for token, value in session.pseudo.value_of.items():
            text = text.replace(token, f"\ue000{token}\ue002{value}\ue001")
        return text

    def started(proc) -> None:
        state["proc"] = proc
        if state["stopped"]:
            app.stop(proc)

    def ask(prompt: str, q: queue.Queue, c: dict, local: bool = False, only_uploads: bool = False) -> None:
        known, sent_before = len(session.pseudo.value_of), set(getattr(session, "sent", ()))
        # A question about attached files: for this run the tools see the uploads and nothing else.
        # (The list is replaced, not changed in place: a folder (dis)connected meanwhile is kept below.)
        roots = session.roots
        if only_uploads:
            state["roots"] = roots  # what the page shows as connected meanwhile
            session.roots = [uploads]
            app.say("Nur die angehängten Dateien sind für diese Frage sichtbar")
        session.outbox.clear()  # one run at a time (busy): what this run sends, nothing older
        audit_at = app.AUDIT_PATH.stat().st_size if app.AUDIT_PATH.exists() else 0
        try:
            if local:  # private mode: the local model answers; nothing goes to a cloud, so nothing needs redacting
                app.say("Privat-Modus: nur das lokale Modell arbeitet, nichts geht in die Cloud")
                q.put({"type": "localonly"})
                msgs = c.setdefault("local_msgs", [{"role": "system", "content": app.LOCAL_BRIEF}])
                msgs.append({"role": "user", "content": prompt})
                q.put({"type": "text", "text": session.local_agent(msgs)})
                return
            shown = app.hard_secrets(gate, prompt)
            if shown:
                q.put({"type": "error", "msg": f"Nicht gesendet: der Prompt enthält ein Secret oder eine Kartennummer ({shown})."})
                return
            app.say(f"{cfg['cloud']} arbeitet …")
            session.fetch_lock = c.setdefault("lock", Path(tempfile.mkdtemp(prefix="hybrid-")) / "nofetch")
            if c.get("locked"):  # the temp file may have been cleaned up; the memory decides
                session.fetch_lock.parent.mkdir(parents=True, exist_ok=True)
                session.fetch_lock.touch()
            cmd = app.cloud_command(cfg, session.redact_prompt(prompt), mcp_url, workdir, c["id"], c["first"],
                                    session.fetch_lock)
            code = app.run_cloud(cmd, workdir, restore_marked, out=lambda t: q.put({"type": "text", "text": t}),
                                 on_tool=tool, on_start=started)
            c["locked"] = c.get("locked") or session.fetch_lock.exists()
            q.put({"type": "fetchlock", "on": c["locked"]})
            if state["stopped"]:
                q.put({"type": "stopped"})
                if c["first"]:  # a killed first run may leave a half-made session behind
                    c["id"] = str(uuid.uuid4())
            elif code:
                q.put({"type": "error", "msg": f"{cfg['cloud']} beendet mit Code {code}"})
            else:
                c["first"] = False
        except Exception as exc:  # shown in the page; the server keeps running
            q.put({"type": "error", "msg": f"{type(exc).__name__}: {exc}"})
        finally:
            if only_uploads:
                session.roots = roots
                state.pop("roots", None)
            # Values the gate learned this turn: the cloud only ever saw their placeholders. Shown to the local user only.
            state["proc"] = None
            # values found this turn, plus older ones whose placeholder went out this turn
            sent = getattr(session, "sent", set())
            tokens = list(session.pseudo.value_of)[known:] + sorted(sent - sent_before - set(list(session.pseudo.value_of)[known:]))
            if tokens:
                found = getattr(session, "found_in", {})
                q.put({"type": "privacy", "items": [[t, session.pseudo.value_of[t], found.get(t, ""), t in sent] for t in tokens]})
            try:  # what this turn wrote to the audit log: the record of everything that left the Mac
                with app.AUDIT_PATH.open() as f:
                    f.seek(audit_at)
                    entries = [json.loads(line) for line in f if line.strip()]
                q.put({"type": "audit", "path": str(app.AUDIT_PATH), "entries": entries})
            except (OSError, ValueError):
                pass
            q.put({"type": "outbox", "items": list(session.outbox)})
            q.put(None)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _authorized(self) -> bool:
            given = (parse_qs(urlparse(self.path).query).get("t") or [""])[0]
            if allowed(self.headers.get("Host", ""), port, given, token):
                return True
            self.send_error(403)
            return False

        def _json(self, obj, status: int = 200) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            return data

        def do_GET(self):
            path = urlparse(self.path).path
            if path not in ("/", "/settings", "/info", "/audit", "/folders"):
                return self.send_error(404)
            if not self._authorized():
                return
            if path == "/settings":
                return self._json(public_settings(cfg))
            if path == "/folders":  # connected folders first, then the usual places not yet connected
                roots = [r for r in state.get("roots", session.roots) if r != uploads]
                offered = started_with + [a for a in suggested_folders(cfg) if a not in started_with]
                extra = [a for a in offered if a not in roots]
                return self._json({"folders": [folder_card(r, True) for r in roots] + [folder_card(p, False) for p in extra],
                                   "config_path": str(core.CONFIG_PATH)})
            if path == "/audit":  # the full record of what left this Mac, newest first; shown locally only
                entries = []
                if app.AUDIT_PATH.exists():
                    for line in app.AUDIT_PATH.read_text().splitlines()[-300:]:
                        try:
                            entries.append(json.loads(line))
                        except ValueError:
                            continue
                return self._json({"path": str(app.AUDIT_PATH), "entries": entries[::-1]})
            if path == "/info":  # which folders the tools can see; shown on this Mac only
                found = session._files("**/*") if hasattr(session, "_files") else []
                return self._json({"folders": [{"name": r.name, "path": str(r)} for r in state.get("roots", session.roots) if r != uploads],
                                   "files": len(found), "capped": len(found) >= 500,
                                   "local_host": core.remote_host(cfg["local_url"])})
            nonce = secrets.token_urlsafe(16)
            body = (PAGE.replace("__TOKEN__", token).replace("__NONCE__", nonce)
                    .replace("__CLOUD__", html.escape(cfg["cloud"]))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", f"default-src 'none'; script-src 'nonce-{nonce}'; "
                             "style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'")
            self.send_header("Referrer-Policy", "no-referrer")  # the token is in the URL; links must not carry it out
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _upload(self) -> None:
            name = Path((parse_qs(urlparse(self.path).query).get("name") or [""])[0]).name
            size = int(self.headers.get("Content-Length") or 0)
            if not name or name.startswith(".") or not 0 < size <= MAX_UPLOAD:
                return self.send_error(400, "need a file name and 1 byte to 50 MB")
            (uploads / name).write_bytes(self.rfile.read(size))
            app.say(f"hochgeladen: {name}")
            body = json.dumps({"dir": str(uploads), "name": name}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            path = urlparse(self.path).path
            if path not in ("/ask", "/upload", "/stop", "/settings", "/settings/test", "/folders", "/folders/choose"):
                return self.send_error(404)
            if not self._authorized():
                return
            if path == "/upload":
                return self._upload()
            if path in ("/folders", "/folders/choose"):
                if busy.locked():
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    if path == "/folders/choose":  # the native macOS picker, shown on this Mac by the user's own click
                        r = subprocess.run(["osascript", "-e", 'POSIX path of (choose folder with prompt "Ordner für hybrid verbinden")'],
                                           capture_output=True, text=True, timeout=600)
                        if r.returncode:
                            return self._json({"cancelled": True})
                        data, connect = {"path": r.stdout.strip()}, True
                    else:
                        data = self._body()
                        connect = data.get("connect") is True
                    if not connect:  # disconnecting needs no release, only that it is connected
                        p = Path(str(data["path"])).expanduser().resolve()
                        if p not in session.roots:
                            raise ValueError("Dieser Ordner ist nicht verbunden.")
                    else:
                        p = Path(str(data["path"])).expanduser().resolve()
                        if p not in started_with:  # a launch folder was chosen at start; others are checked
                            p = folder_ok(p)
                except (ValueError, KeyError, subprocess.TimeoutExpired) as exc:
                    return self._json({"error": str(exc) or "Ungültiger Ordner."}, 400)
                if connect and p not in session.roots:
                    session.roots.append(p)
                    app.say(f"Ordner verbunden: {p.name}")
                elif not connect and p in session.roots:
                    session.roots.remove(p)
                    app.say(f"Ordner getrennt: {p.name}")
                return self._json({"ok": True, "name": p.name})
            if path in ("/settings", "/settings/test"):
                try:
                    data = self._body()
                except ValueError:
                    return self.send_error(400)
                if path == "/settings/test":
                    return self._json(test_local(cfg, data))
                if busy.locked():
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    if apply_settings(cfg, data):
                        convs.clear()  # another agent cannot resume these sessions
                except ValueError as exc:
                    return self._json({"error": str(exc)}, 400)
                app.say(f"Einstellungen gespeichert ({cfg['cloud']}, lokales Modell {cfg['local_model']})")
                return self._json(public_settings(cfg))
            if path == "/stop":
                if busy.locked():
                    state["stopped"] = True  # on_start terminates a process that starts after this
                    proc = state["proc"]
                    if proc and proc.poll() is None:
                        app.stop(proc)
                self.send_response(204)
                self.end_headers()
                return
            try:
                data = self._body()
                prompt, conv, local = str(data["prompt"]).strip(), str(data["conv"]), data.get("local") is True
                only_uploads = data.get("only_uploads") is True
            except (ValueError, KeyError, TypeError):
                return self.send_error(400)
            if not prompt or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", conv):
                return self.send_error(400)
            if not busy.acquire(blocking=False):
                return self.send_error(409, "a question is still running")
            state["stopped"] = False  # reset here, not in the worker: a /stop right after this must count
            q: queue.Queue = queue.Queue()
            sink["q"] = q
            try:
                threading.Thread(target=ask, args=(prompt, q, conversation(conv), local, only_uploads), daemon=True).start()
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                alive = True
                while (ev := q.get()) is not None:
                    if alive:
                        try:
                            self.wfile.write((json.dumps(ev, ensure_ascii=False) + "\n").encode())
                        except OSError:  # tab closed: let the cloud run finish so the session stays consistent
                            alive = False
            finally:
                sink["q"] = None
                busy.release()

    server = _LoopbackServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/?t={token}"
    app.say_hook = hook
    print(f"hybrid UI: {url}\n  Ctrl-C beendet.", file=sys.stderr, flush=True)
    if open_browser:
        open_window(url)
    if ready:
        ready(url, server)
    try:
        server.serve_forever()
    finally:
        app.say_hook = None
        server.server_close()
        shutil.rmtree(uploads, ignore_errors=True)
