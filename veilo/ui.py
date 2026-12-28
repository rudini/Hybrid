"""Browser UI for veilo: one local page; each answer streams back as NDJSON on the POST that asked for it."""
from __future__ import annotations

import hmac
import html
import json
import os
import queue
import re
import secrets
import select
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import app, core, history, i18n, version
from .messages import SERVER_MESSAGES
from .runner import SessionRunner

PAGE = Path(__file__).with_name("ui.html").read_text("utf-8").replace(
    "__SRV__", json.dumps(SERVER_MESSAGES, ensure_ascii=False).replace("<", "\\u003c"))
MAX_UPLOAD = 50 * 1024 * 1024
CONV_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")
AUDIT_SHOWN = 300


def sweep_uploads(home: Path) -> None:
    """Remove upload folders a killed veilo left behind: they hold raw copies of the user's files."""
    for d in home.glob("uploads-*"):
        m = re.match(r"uploads-(\d+)-", d.name)
        try:
            if m:
                os.kill(int(m[1]), 0)  # the process that made it still runs: not ours to remove
                continue
            if time.time() - d.stat().st_mtime < 86400:  # older naming without a pid: may belong to a running veilo
                continue
        except ProcessLookupError:
            pass
        except OSError:
            continue
        shutil.rmtree(d, ignore_errors=True)


def allowed(host: str, port: int, given: str, token: str) -> bool:
    """Every web page in the browser can reach loopback: require our own Host (DNS rebinding) and the token."""
    return host in (f"127.0.0.1:{port}", f"localhost:{port}") and hmac.compare_digest(given, token)


CLOUDS = tuple(app.CLOUD_BINARY)


def public_settings(cfg: dict) -> dict:
    """What the page may see: everything editable except the API key itself."""
    net = cfg | cfg.get("_network", {})  # the saved network model, also while the built-in one is active
    return {"cloud": cfg["cloud"], "cloud_model": cfg["cloud_model"], "local_url": net["local_url"],
            "local_model": net["local_model"], "local_api_key_set": bool(net["local_api_key"]),
            "local_mode": "builtin" if cfg.get("local_mode") == "builtin" else "network",
            "local_builtin": cfg.get("local_builtin") or "",
            "save_history": bool(cfg.get("save_history", False)), "history_days": cfg.get("history_days") or 0,
            "save_private_history": bool(cfg.get("save_private_history")),
            "local_host": core.remote_host(cfg["local_url"]), "local_api_key_env": bool(os.environ.get(core.ENV_KEY)),
            "public_names": list(cfg.get("public_names") or []),
            "private_terms": list(cfg.get("private_terms") or []),
            "strict_privacy": bool(cfg.get("strict_privacy")),
            "review_outgoing": bool(cfg.get("review_outgoing")),
            "rules": {"strict": bool(cfg.get("strict_privacy")), "upload_anyway": len(cfg.get("upload_anyway") or []),
                      "always_local": len(cfg.get("always_local") or []), "insecure_http": bool(cfg.get("allow_insecure_http"))},
            "language": i18n.normalize_lang(cfg.get("language")),
            "config_path": str(core.CONFIG_PATH), "env_path": str(core.CONFIG_PATH.parent / ".env")}


def _toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(json.dumps(str(x), ensure_ascii=False) for x in v) + "]"
    if isinstance(v, dict):  # inline table (mcp_servers)
        return "{" + ", ".join(f"{json.dumps(str(k), ensure_ascii=False)} = {_toml(x)}" for k, x in v.items()) + "}"
    return json.dumps(str(v), ensure_ascii=False)  # JSON string escapes are valid TOML basic-string escapes


SHOWN_NAME = {"Desktop": "Schreibtisch", "Documents": "Dokumente", "Downloads": "Downloads"}


def suggested_folders(cfg: dict) -> list[Path]:
    """Tiles offered in the folder panel: Desktop, Documents, Downloads and allowed_folders from config.toml."""
    out = []
    for f in ["~/Desktop", "~/Documents", "~/Downloads", *(cfg.get("allowed_folders") or [])]:
        try:
            p = Path(f).expanduser().resolve()
            if p.is_dir() and p not in out:
                out.append(p)
        except OSError:
            continue
    return out


def folder_ok(path: Path) -> Path:
    """Any single folder the user picks: inside the home folder or on an external drive (/Volumes), never home
    itself, a drive's top level or a credential directory (core.resolve blocks those for every file anyway)."""
    p = path.expanduser().resolve()
    home = Path.home().resolve()
    if not p.is_dir():
        raise ValueError("Diesen Ordner gibt es nicht.")
    volumes = Path("/Volumes")
    on_drive = core._path_is_under(p, volumes) and len(p.parts) >= len(volumes.parts) + 2
    in_home = core._path_is_under(p, home)
    same_as_home = (p.parts == home.parts) or (
        sys.platform == "darwin" and tuple(x.casefold() for x in p.parts) == tuple(x.casefold() for x in home.parts)
    )
    if same_as_home or not (in_home or on_drive):
        raise ValueError("Wählen Sie einen einzelnen Ordner, nicht den ganzen Benutzerordner oder ein ganzes Laufwerk.")
    rel = p.parts[len(home.parts):] if in_home else p.parts[len(volumes.parts):]
    # hidden folders (.ssh, .kube, .config …) and ~/Library (mail, messages, browser profiles) hold app data
    if any(part.startswith(".") for part in rel) or (in_home and rel and rel[0].casefold() == "library") \
            or any(core._path_is_under(p, home / d, ignore_case=True) for d in core.DENIED_HOME_DIRS):
        raise ValueError("Versteckte Ordner, die Library und Ordner mit Zugangsdaten bleiben immer gesperrt.")
    return p


# the title of the macOS folder picker, in the UI language
PICK_PROMPT = {"de": "Ordner für Veilo verbinden", "en": "Connect folder to Veilo",
               "fr": "Connecter un dossier à Veilo", "it": "Collega una cartella a Veilo"}


def folder_card(p: Path, connected: bool, lang: str = "de") -> dict:
    try:
        n = sum(1 for e in p.iterdir() if not e.name.startswith("."))
    except OSError:  # macOS may ask the user first (privacy settings); until then the count is unknown
        n = None
    names = i18n.FOLDER_NAMES.get(i18n.normalize_lang(lang), SHOWN_NAME)
    return {"path": str(p), "name": names.get(p.name, p.name) if p.parent == Path.home().resolve() else p.name,
            "items": n, "connected": connected}


def apply_settings(cfg: dict, data: dict, path: Path | None = None) -> bool:
    """Validate, save to the config file and apply in memory; returns True when the cloud agent changed.
    While the built-in model is active, cfg points at it in memory only: saving works on the network settings
    (address, model, key) the user stored, and the built-in model is switched on or off afterwards."""
    from . import localmodel

    path = path or core.CONFIG_PATH  # looked up now, not at import: whoever redirects CONFIG_PATH must be obeyed
    if "_network" in cfg:
        cfg.update(cfg.pop("_network"))
    cfg.pop("local_label", None)
    was_builtin = cfg.get("local_mode") == "builtin"
    prev_cfg = dict(cfg)
    prev_toml = path.read_text(encoding="utf-8") if path.exists() else None
    env_file = path.parent / ".env"
    prev_key = core.read_env(env_file).get(core.ENV_KEY, "")
    try:
        changed = _apply_settings(cfg, data, path)
    except Exception:
        if was_builtin and cfg.get("local_mode") == "builtin":
            try:
                localmodel.apply(cfg)
            except RuntimeError:
                pass
        raise
    try:
        if cfg.get("local_mode") == "builtin":
            localmodel.apply(cfg)
        elif was_builtin:
            localmodel.stop()
    except RuntimeError as exc:
        cfg.clear()
        cfg.update(prev_cfg)
        cfg["local_mode"] = "network"
        core.write_env(env_file, core.ENV_KEY, prev_key)
        if prev_toml is not None and not was_builtin:
            core._write_private_file(path, prev_toml)
        else:
            stored = dict(core.DEFAULTS) | (tomllib.loads(prev_toml) if prev_toml is not None else {}) | {"local_mode": "network"}
            core._write_private_file(path, "".join(f"{k} = {_toml(stored[k])}\n" for k in core.DEFAULTS if k != "local_api_key"))
        raise ValueError(str(exc)) from None
    return changed


MASK = "••••••"  # stands for a saved secret in env/headers: the page never gets the value, and sends this back to keep it
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")


def _masked(servers: dict) -> dict:
    return {n: {k: ({x: MASK for x in v} if k in ("env", "headers") else v) for k, v in c.items()} for n, c in servers.items()}


def check_server(conf, old: dict | None = None) -> dict:
    """One MCP server from the settings page: stdio (command, args, env) or HTTP (url, headers), plus local."""
    if not isinstance(conf, dict):
        raise ValueError("Ein Server ist ein JSON-Objekt, z. B. {\"command\": \"npx\", \"args\": [\"…\"]}.")
    unknown = set(conf) - {"command", "args", "env", "url", "headers", "local"}
    if unknown:
        raise ValueError(f"Unbekannte Felder: {', '.join(sorted(unknown))}")
    if bool(conf.get("command")) == bool(conf.get("url")):
        raise ValueError("Genau eines von «command» (Programm auf diesem Mac) oder «url» (HTTP-Server) angeben.")
    out: dict = {}
    if conf.get("command"):
        out["command"] = str(conf["command"])
        args = conf.get("args", [])
        if not isinstance(args, list):
            raise ValueError("«args» ist eine Liste von Texten.")
        out["args"] = [str(a) for a in args]
    else:
        url = str(conf["url"])
        if urlparse(url).scheme not in ("http", "https"):
            raise ValueError("«url» beginnt mit https:// oder http://.")
        core.check_local_url(url)
        out["url"] = url
    # Never carry saved secrets across a different host or across a stdio <-> HTTP mode switch.
    keep_secrets = bool(old) and (
        bool(old.get("url")) == bool(out.get("url"))
        and (not out.get("url") or urlparse(str(old.get("url") or "")).netloc == urlparse(out["url"]).netloc)
    )
    for k in ("env", "headers"):
        if k in conf:
            if not isinstance(conf[k], dict):
                raise ValueError(f"«{k}» ist ein Objekt aus Namen und Texten.")
            kept = (old or {}).get(k, {}) if keep_secrets else {}
            out[k] = {str(n): kept.get(n, "") if v == MASK else str(v) for n, v in conf[k].items()}
    if conf.get("local") is True:
        if out.get("url") and core.remote_host(out["url"]):
            raise ValueError("«local: true» ist nur für lokale Programme oder localhost-URLs erlaubt.")
        out["local"] = True
    return out


def _skill_path(cfg: dict, name: str) -> Path:
    if not NAME_RE.fullmatch(name):
        raise ValueError("Name: Buchstaben, Ziffern, - und _, höchstens 40 Zeichen.")
    return app.skills_dir(cfg) / name / "SKILL.md"


def extensions(cfg: dict) -> dict:
    root = app.skills_dir(cfg)
    skills = [{"name": md.parent.name, "text": md.read_text(errors="replace")}
              for md in sorted(root.glob("*/SKILL.md"))] if root.is_dir() else []
    return {"mcp_servers": _masked(cfg.get("mcp_servers") or {}), "skills": skills, "skills_dir": str(root)}


def test_server(cfg: dict, name: str) -> dict:
    """Connect to a saved MCP server and list its tools; shown on this Mac only, nothing goes to the cloud."""
    import anyio

    conf = (cfg.get("mcp_servers") or {}).get(name)
    if conf is None:
        return {"error": f"Keinen Server «{name}» gefunden."}

    async def probe() -> list[str]:
        with anyio.fail_after(30):
            async with app._mcp_client(conf) as client:
                return [t.name for t in (await client.list_tools()).tools]
    try:
        return {"tools": anyio.run(probe)}
    except Exception as exc:  # a failed start (wrong command, no network) arrives wrapped in an ExceptionGroup
        while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
            exc = exc.exceptions[0]
        return {"error": f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__}


def apply_extension(cfg: dict, data: dict, path: Path | None = None) -> None:
    """Add, change or delete one MCP server or one skill. Servers go to config.toml, skills to skills_dir."""
    path = path or core.CONFIG_PATH
    kind, name, old_name = data.get("kind"), str(data.get("name") or ""), str(data.get("old_name") or "")
    if kind == "mcp":
        servers = dict(cfg.get("mcp_servers") or {})
        if not data.get("delete") and name != old_name and name in servers:
            raise ValueError(f"Einen Server «{name}» gibt es schon.")
        old = servers.pop(old_name or name, None)
        if not data.get("delete"):
            if not NAME_RE.fullmatch(name):
                raise ValueError("Name: Buchstaben, Ziffern, - und _, höchstens 40 Zeichen.")
            servers[name] = check_server(data.get("config"), old)
        apply_settings(cfg, {"mcp_servers": servers}, path)
    elif kind == "skill":
        if data.get("delete"):
            gone = _skill_path(cfg, old_name or name)
            gone.unlink(missing_ok=True)  # only SKILL.md: other files the user put there stay
            if gone.parent.is_dir() and not any(gone.parent.iterdir()):
                gone.parent.rmdir()
            return
        md = _skill_path(cfg, name)
        gone = _skill_path(cfg, old_name) if (old_name and old_name != name) else None
        if name != old_name and md.exists():
            raise ValueError(f"Einen Skill «{name}» gibt es schon.")
        text = str(data.get("text") or "")
        if not text.strip():
            raise ValueError("Der Skill ist leer.")
        md.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        core._write_private_file(md, text)
        if gone is not None:
            gone.unlink(missing_ok=True)
            if gone.parent.is_dir() and not any(gone.parent.iterdir()):
                gone.parent.rmdir()
    else:
        raise ValueError("unknown kind")


def _apply_settings(cfg: dict, data: dict, path: Path) -> bool:
    new = {k: str(data[k]).strip() for k in ("cloud", "cloud_model", "local_url", "local_model") if k in data}
    if "mcp_servers" in data:
        raw_servers = data["mcp_servers"]
        if not isinstance(raw_servers, dict):
            raise ValueError("«mcp_servers» ist ein Objekt aus Server-Namen und Konfigurationen.")
        old_servers = cfg.get("mcp_servers") if isinstance(cfg.get("mcp_servers"), dict) else {}
        checked_servers = {}
        for sname, sconf in raw_servers.items():
            if not isinstance(sname, str) or not NAME_RE.fullmatch(sname):
                raise ValueError("Name: Buchstaben, Ziffern, - und _, höchstens 40 Zeichen.")
            checked_servers[sname] = check_server(sconf, old_servers.get(sname))
        new["mcp_servers"] = checked_servers
    if "local_mode" in data:
        new["local_mode"] = "builtin" if data["local_mode"] == "builtin" else "network"
    if "local_builtin" in data:  # "" = recommended; anything else must be one of the pinned models
        from . import localmodel

        want = str(data["local_builtin"])
        new["local_builtin"] = want if any(t["repo"] == want for t in localmodel.TIERS) else ""
    if "public_names" in data:  # released by the user, one click each; kept short and plain
        names = [" ".join(str(x).split())[:80] for x in data["public_names"]] if isinstance(data["public_names"], list) else []
        new["public_names"] = list(dict.fromkeys(n for n in names if n))[:200]
    if "private_terms" in data:  # always replaced; the loose matcher needs 4 letters or digits
        terms = [" ".join(str(x).split())[:80] for x in data["private_terms"]] if isinstance(data["private_terms"], list) else []
        if short := [t for t in terms if t and len(re.sub(r"[\W_]", "", t)) < 4]:
            raise ValueError(f"Zu kurz, mindestens 4 Buchstaben oder Ziffern: {short[0]}")
        new["private_terms"] = list(dict.fromkeys(t for t in terms if t))[:200]
    for k in ("save_history", "save_private_history", "strict_privacy", "review_outgoing"):
        if k in data:
            new[k] = data[k] is True
    if "language" in data:
        lang = str(data["language"]).strip().lower()
        if lang not in i18n.LANGS:
            raise ValueError("Sprache / Language: " + ", ".join(i18n.LANGS[:-1]) + " oder " + i18n.LANGS[-1])
        new["language"] = lang
    moved = "local_url" in new and urlparse(new["local_url"]).netloc != urlparse(cfg["local_url"]).netloc  # another server
    if data.get("clear_api_key"):
        new["local_api_key"] = ""
    elif data.get("local_api_key"):
        new["local_api_key"] = str(data["local_api_key"]).strip()
    elif moved:
        new["local_api_key"] = ""  # the saved key was for the other server: it does not follow the address
    merged = cfg | new
    if merged["cloud"] not in CLOUDS:
        raise ValueError("Online-KI: claude, codex, opencode oder antigravity")
    if merged["cloud"] != cfg["cloud"] and not shutil.which(app.CLOUD_BINARY[merged["cloud"]]):
        raise ValueError(f"{app.CLOUD_BINARY[merged['cloud']]} ist auf diesem Mac nicht installiert")
    if merged.get("local_mode") != "builtin" and (not merged["local_url"] or not merged["local_model"]):
        raise ValueError("URL und Name des lokalen Modells sind nötig")
    # Any other device counts, also one in the same network or tailnet: "private address" says nothing about whose it is.
    device = core.remote_host(new.get("local_url", ""))
    if device and moved and not data.get("confirm_remote"):
        raise ValueError(f"REMOTE: Das Modell läuft dann auf einem anderen Gerät ({device}) und liest Ihre Dateien "
                         "ungeschwärzt. Nur speichern, wenn Sie diesem Gerät vertrauen.")
    if merged.get("local_mode") != "builtin" or merged["local_url"]:
        try:
            core.check_local_url(merged["local_url"], cfg["allow_insecure_http"])
        except ValueError:
            raise ValueError("Diese Adresse ist unverschlüsseltes HTTP im Netzwerk: Ihre Dateien gingen ungeschützt dorthin. "
                             "Nutzen Sie https, eine Tailscale-Adresse oder localhost.") from None
    # The key goes to .env (an older key from config.toml moves there too); config.toml is rewritten from the
    # known keys without it, so comments in it are lost. CLI overrides of this run are not saved.
    stored = dict(core.DEFAULTS) | (tomllib.loads(path.read_text()) if path.exists() else {}) | new
    env_file = path.parent / ".env"
    # a key that only comes from the environment variable is not copied to disk by a save
    key = new["local_api_key"] if "local_api_key" in new else \
        core.read_env(env_file).get(core.ENV_KEY, "") if os.environ.get(core.ENV_KEY) else cfg["local_api_key"]
    prev_env_key = core.read_env(env_file).get(core.ENV_KEY, "")
    core.write_env(env_file, core.ENV_KEY, key)
    try:
        core._write_private_file(path, "".join(f"{k} = {_toml(stored[k])}\n" for k in core.DEFAULTS if k != "local_api_key"))
    except Exception:
        try:
            core.write_env(env_file, core.ENV_KEY, prev_env_key)
        except Exception:
            pass
        raise
    changed = merged["cloud"] != cfg["cloud"] or merged["cloud_model"] != cfg["cloud_model"]
    cfg.update(new)
    return changed


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"unexpected HTTP redirect ({code}) from local_url")


_MODEL_CMD = {"antigravity": ["agy", "models"], "opencode": ["opencode", "models"]}
_cloud_models: dict[str, list[dict]] = {}  # per run: asking a CLI takes seconds


def cloud_models(cloud: str) -> list[dict]:
    """Models to offer for a cloud agent: what its own CLI lists (agy, opencode), then the names the TUI suggests."""
    from .tui import CLOUD_MODEL_HINTS, _parse_cli_models  # one list for both front ends

    if cloud in _cloud_models:
        return _cloud_models[cloud]
    live, cmd = [], _MODEL_CMD.get(cloud)
    if cmd and shutil.which(cmd[0]):
        try:
            # only a model list is wanted: not our folder as its working directory, not our token or key in its environment
            env = {k: v for k, v in os.environ.items() if not k.startswith("VEILO_")}
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=8, stdin=subprocess.DEVNULL,
                               cwd=tempfile.gettempdir(), env=env)
            live = _parse_cli_models(cloud, r.stdout) if r.returncode == 0 else []
        except (OSError, subprocess.TimeoutExpired):
            pass
    names: dict[str, str] = {}
    for mid, label in [*live, *CLOUD_MODEL_HINTS.get(cloud, ())]:
        names.setdefault(mid, label)
    models = [{"id": mid, "label": label} for mid, label in names.items()]
    if live or not cmd:  # a CLI that did not answer is asked again next time
        _cloud_models[cloud] = models
    return models


def test_local(cfg: dict, data: dict) -> dict:
    """Ask the local server for its models, with the URL and key from the form (or the saved key)."""
    net = cfg | cfg.get("_network", {}) if data.get("local_url") else cfg
    url = str(data.get("local_url") or net["local_url"]).strip()
    # the saved key only goes to the saved address, never to one just typed in
    key = str(data.get("local_api_key") or (net["local_api_key"] if url == net["local_url"] else ""))
    try:
        core.check_local_url(url, cfg["allow_insecure_http"])
    except ValueError:  # not the raw text: it echoes the typed address and names a hidden setting
        return {"ok": False, "error": "INSECURE"}
    try:
        req = urllib.request.Request(url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {key}"} if key else {})
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(req, timeout=5) as r:
            payload = json.load(r)
        if not isinstance(payload, dict):
            return {"ok": False, "error": "Unerwartete Antwort vom lokalen Server (kein JSON-Objekt)."}
        raw_models = payload.get("data")
        models = [m.get("id", "") for m in raw_models if isinstance(m, dict)] if isinstance(raw_models, list) else []
        return {"ok": True, "models": [m for m in models if m]}
    except ValueError as exc:
        return {"ok": False, "error": f"Ungültige Antwort oder URL: {exc}"}
    except OSError as exc:
        return {"ok": False, "error": str(getattr(exc, "reason", exc))}


def open_window(url: str, private_dir: Path) -> None:
    """A Chrome app window (no tabs, no address bar) feels like a Mac app; otherwise the default browser.
    The browser gets a private local page that forwards to the UI: the URL carries the token, and a command
    line is visible to every user of this Mac (ps)."""
    page = private_dir / "open.html"
    core._write_private_file(page, f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={html.escape(url)}">')
    chrome = Path("/Applications/Google Chrome.app")
    if sys.platform == "darwin" and chrome.exists():
        subprocess.Popen(["open", "-na", str(chrome), "--args", f"--app={page.as_uri()}", "--window-size=1280,860"])
    else:
        webbrowser.open(page.as_uri())


def _client_gone(conn: socket.socket) -> bool:
    """True when the page closed its connection (tab closed, page reloaded)."""
    try:
        return bool(select.select([conn], [], [], 0)[0]) and conn.recv(1, socket.MSG_PEEK) == b""
    except (OSError, ValueError):
        return True


class _LoopbackServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer.server_bind looks up socket.getfqdn(host): a reverse DNS query that takes seconds on
        # macOS (mDNS) and is pointless for a server on 127.0.0.1.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


def run_ui(cfg: dict, session, gate, mcp_url: str, workdir: str, open_browser: bool = True, ready=None) -> None:
    token = secrets.token_urlsafe(24)
    runner = SessionRunner(cfg, session, gate, mcp_url, workdir)
    runner.review_ui = True  # this page answers "review" events (review_outgoing)
    login_mgr = app.CloudLoginManager()
    # Uploads go from the browser to this Mac only; the tools then treat them like any other file behind the gate.
    started_with = list(session.roots)  # chosen at launch (folder + --dir): may always be connected again
    # Not in the system temp dir: sandboxed shell commands of cloud CLIs (Antigravity auto mode) may read that.
    app.gate_mod.HOME.mkdir(mode=0o700, exist_ok=True)
    sweep_uploads(app.gate_mod.HOME)
    # One subfolder per conversation, never a standing root: an attachment is visible to its own conversation only.
    uploads = Path(tempfile.mkdtemp(prefix=f"uploads-{os.getpid()}-", dir=app.gate_mod.HOME)).resolve()

    class Handler(BaseHTTPRequestHandler):
        timeout = 60  # an idle or slow connection (no request, or a body that never ends) gives its thread back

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
            is_hist_item = path.startswith("/history/") and len(path) > len("/history/")
            if path not in ("/", "/settings", "/settings/models", "/extensions", "/local/status", "/auth/status", "/info", "/audit", "/folders", "/history") and not is_hist_item:
                return self.send_error(404)
            if not self._authorized():
                return
            if path == "/auth/status":
                qs = parse_qs(urlparse(self.path).query)
                cloud = (qs.get("cloud") or [str(cfg.get("cloud") or "")])[0]
                if cloud not in CLOUDS:
                    return self.send_error(400)
                check = (qs.get("check") or [""])[0] == "1"
                return self._json(login_mgr.status(cloud, check=check))
            if path == "/history":
                return self._json({
                    "conversations": history.list_conversations(max_age_days=cfg.get("history_days") or None),
                    "dir": str(history.history_dir()),
                    "save_history": bool(cfg.get("save_history", False)),
                })
            if is_hist_item:
                conv_id = path.removeprefix("/history/")
                data = history.load_conversation(conv_id)
                if data is None:
                    return self.send_error(404)
                return self._json(data | {"fetch_locked": history.fetch_locked(data, cfg)})
            if path == "/local/status":  # the built-in model: which one fits this Mac, and how far download and load are
                from . import localmodel

                asked = parse_qs(urlparse(self.path).query).get("model")  # the dialog previews a model before saving
                return self._json(localmodel.status(asked[0] if asked else cfg.get("local_builtin") or "") | {"active": "_network" in cfg})
            if path == "/settings/models":  # for the model list in the settings dialog
                cloud = (parse_qs(urlparse(self.path).query).get("cloud") or [""])[0]
                if cloud not in CLOUDS:
                    return self.send_error(400)
                return self._json({"models": cloud_models(cloud)})
            if path == "/settings":
                return self._json(public_settings(cfg))
            if path == "/extensions":  # MCP servers (secrets masked) and skills, for the settings dialog
                return self._json(extensions(cfg))
            if path == "/folders":  # connected folders first, then the usual places not yet connected
                roots = [r for r in runner.state.get("roots", session.roots) if r != uploads]
                offered = started_with + [a for a in suggested_folders(cfg) if a not in started_with]
                extra = [a for a in offered if a not in roots]
                lang = i18n.normalize_lang(cfg.get("language"))
                return self._json({"folders": [folder_card(r, True, lang) for r in roots] + [folder_card(p, False, lang) for p in extra],
                                   "config_path": str(core.CONFIG_PATH)})
            if path == "/audit":  # the full record of what left this Mac, newest first; shown locally only
                app.prune_audit(cfg.get("history_days") or None)
                entries, lines = [], []
                with app._AUDIT_LOCK:
                    if app.AUDIT_PATH.exists():
                        lines = app.AUDIT_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
                for line in lines[-AUDIT_SHOWN:]:
                    try:
                        entries.append(json.loads(line))
                    except ValueError:
                        continue
                return self._json({"path": str(app.AUDIT_PATH), "entries": entries[::-1], "total": len(lines)})
            if path == "/info":  # which folders the tools can see; shown on this Mac only
                found = [x for x in (session._files("**/*") if hasattr(session, "_files") else []) if not x[0].is_relative_to(uploads)]
                lang = i18n.normalize_lang(cfg.get("language"))
                cards = [(r, folder_card(r, True, lang)) for r in runner.state.get("roots", session.roots) if r != uploads]
                return self._json({"folders": [{"name": r.name, "path": str(r), "shown": c["name"], "items": c["items"]}
                                               for r, c in cards],  # items None: macOS denied access
                                   "files": len(found), "capped": len(found) >= 500,
                                   "local_host": core.remote_host(cfg["local_url"]),
                                   "public_names": list(cfg.get("public_names") or []),
                                   # standing rules the user must see before a file goes out, not after
                                   "strict": bool(cfg.get("strict_privacy")),
                                   "web_when_locked": app.web_when_locked(cfg),
                                   "web_never": app.web_never(cfg),
                                   "upload_anyway": len(cfg.get("upload_anyway") or []),
                                   "save_history": bool(cfg.get("save_history", False))})
            nonce = secrets.token_urlsafe(16)
            lang = i18n.normalize_lang(cfg.get("language"))
            body = (PAGE.replace("__TOKEN__", token).replace("__NONCE__", nonce)
                    .replace("__CLOUD__", html.escape(cfg["cloud"]))
                    .replace("__LANG__", lang).replace("__VERSION__", html.escape(version()))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", f"default-src 'none'; script-src 'nonce-{nonce}'; "
                             "style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; "
                             "frame-ancestors 'none'")
            self.send_header("Referrer-Policy", "no-referrer")  # the token is in the URL; links must not carry it out
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _upload(self) -> None:
            query = parse_qs(urlparse(self.path).query)
            raw_name = (query.get("name") or [""])[0]
            if "\x00" in raw_name:
                return self.send_error(400, "invalid file name")
            name = Path(raw_name).name
            conv = (query.get("conv") or [""])[0]
            try:
                size = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self.send_error(400, "invalid content length")
            why = ("Die Datei ist leer." if size == 0 else "Die Datei ist grösser als 50 MB." if size > MAX_UPLOAD
                   else "Versteckte Dateien (Name beginnt mit einem Punkt) werden nicht angenommen." if name.startswith(".")
                   else "Ungültiger Dateiname." if not name or len(name) > 255 or size < 0 or not CONV_RE.fullmatch(conv) else "")
            if why:
                return self._json({"error": why}, 400)
            try:
                (uploads / conv).mkdir(mode=0o700, exist_ok=True)
                fd = os.open(uploads / conv / name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # a raw copy: this user only
                with os.fdopen(fd, "wb") as f:
                    f.write(self.rfile.read(size))
            except (ValueError, OSError):
                return self.send_error(400, "invalid file name or upload failed")
            app.say(f"hochgeladen: {name}")
            body = json.dumps({"name": name}).encode()  # no path: the page must not put /Users/<name>/… into a prompt
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            path = urlparse(self.path).path
            if path not in ("/ask", "/review", "/upload", "/upload/delete", "/stop", "/settings", "/settings/test", "/auth/login", "/auth/cancel", "/folders", "/folders/choose", "/history/delete", "/audit/clear", "/new", "/public-names", "/private-terms", "/extensions", "/extensions/test"):
                return self.send_error(404)
            if not self._authorized():
                return
            if path == "/auth/login":
                if runner.busy.locked():
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    data = self._body()
                except ValueError:
                    return self.send_error(400)
                cloud = str(data.get("cloud") or cfg.get("cloud") or "")
                if cloud not in CLOUDS:
                    return self._json({"error": f"Unbekannte Online-KI: {cloud}"}, 400)
                try:
                    return self._json(login_mgr.start(cloud, str(cfg.get("cloud_model") or "") if cloud == cfg.get("cloud") else "",
                                                      lang=i18n.normalize_lang(cfg.get("language"))))
                except (ValueError, OSError) as exc:
                    return self._json({"error": str(exc)}, 400)
            if path == "/auth/cancel":
                return self._json(login_mgr.cancel())
            if path == "/review":  # the user's decision on a text about to go to the cloud (review_outgoing)
                try:
                    data = self._body()
                    rid = str(data["id"])
                except (ValueError, KeyError, TypeError):
                    return self.send_error(400)
                action = "send" if data.get("action") == "send" else "withhold"
                raw = data.get("extra") if isinstance(data.get("extra"), list) else []
                extra = list(dict.fromkeys(t for t in (" ".join(str(x).split())[:200] for x in raw) if t))[:50]
                # the private terms list needs 4 letters or digits (loose matching); shorter ones count for this conversation
                always = [t for t in extra if t in (data.get("always") or []) and len(re.sub(r"[\W_]", "", t)) >= 4]
                note = ""
                if action == "send" and always:  # also replaced in all later conversations: the private terms list
                    try:
                        apply_settings(cfg, {"private_terms": [*(cfg.get("private_terms") or []), *always]})
                    except ValueError as exc:
                        note = str(exc)
                if not runner.answer_review(rid, {"action": action, "extra": extra if action == "send" else [],
                                                  "stop_asking": data.get("stop_asking") is True}):
                    return self._json({"error": "Diese Freigabe ist nicht mehr offen."}, 409)
                return self._json({"ok": True, "private_terms": cfg.get("private_terms") or [], "note": note})
            if path == "/audit/clear":
                if not runner.busy.acquire(blocking=False):
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    app.clear_audit()
                    return self._json({"ok": True})
                finally:
                    runner.busy.release()
            if path == "/history/delete":
                try:
                    data = self._body()
                except ValueError:
                    return self.send_error(400)
                if not runner.busy.acquire(blocking=False):  # atomic guard: the running turn would save again
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    if data.get("all") is True:
                        n = history.clear_history()
                        for d in uploads.iterdir():  # raw copies of attached files: gone with their conversations
                            shutil.rmtree(d, ignore_errors=True)
                        return self._json({"ok": True, "deleted": n})
                    cid = str(data.get("id") or "")
                    if not cid:
                        return self.send_error(400)
                    removed = history.delete_conversation(cid)
                    runner.convs.pop(cid, None)
                    if CONV_RE.fullmatch(cid):
                        shutil.rmtree(uploads / cid, ignore_errors=True)
                    return self._json({"ok": removed})
                finally:
                    runner.busy.release()
            if path == "/upload":
                return self._upload()
            if path == "/upload/delete":  # an attachment the user took back: its raw copy goes at once
                try:
                    data = self._body()
                except ValueError:
                    return self.send_error(400)
                conv, name = str(data.get("conv") or ""), Path(str(data.get("name") or "")).name
                if not CONV_RE.fullmatch(conv) or not name or name.startswith("."):
                    return self.send_error(400)
                (uploads / conv / name).unlink(missing_ok=True)
                return self._json({"ok": True})
            if path == "/extensions/test":
                try:
                    return self._json(test_server(cfg, str(self._body().get("name") or "")))
                except ValueError:
                    return self.send_error(400)
            if path == "/extensions":  # add, change or delete one MCP server or skill; used from the next tool call on
                if not runner.busy.acquire(blocking=False):
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    apply_extension(cfg, self._body())
                    return self._json(extensions(cfg))
                except (ValueError, OSError) as exc:
                    return self._json({"error": str(exc)}, 400)
                finally:
                    runner.busy.release()
            if path == "/public-names":  # release a name for the user's own questions, or take the release back
                if not runner.busy.acquire(blocking=False):
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    data = self._body()
                    names = [n for n in cfg.get("public_names") or [] if n != str(data.get("remove") or "")]
                    apply_settings(cfg, {"public_names": [*names, str(data.get("add") or "")]})
                    return self._json({"public_names": cfg["public_names"]})
                except ValueError as exc:
                    return self._json({"error": str(exc)}, 400)
                finally:
                    runner.busy.release()
            if path == "/private-terms":  # a term always replaced (client, code name), or taken off the list
                if not runner.busy.acquire(blocking=False):
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    data = self._body()
                    terms = [t for t in cfg.get("private_terms") or [] if t != str(data.get("remove") or "")]
                    apply_settings(cfg, {"private_terms": [*terms, str(data.get("add") or "")]})
                    return self._json({"private_terms": cfg["private_terms"]})
                except ValueError as exc:
                    return self._json({"error": str(exc)}, 400)
                finally:
                    runner.busy.release()
            if path == "/new":  # a new conversation starts clean: no pseudonyms, sessions or attachments of the last one
                try:
                    old = str(self._body().get("conv") or "")
                except ValueError:
                    return self.send_error(400)
                if not runner.busy.acquire(blocking=False):
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    runner.reset_session()
                    if CONV_RE.fullmatch(old):
                        shutil.rmtree(uploads / old, ignore_errors=True)
                    return self._json({"ok": True})
                finally:
                    runner.busy.release()
            if path in ("/folders", "/folders/choose"):
                data: dict = {}

                def refuse(msg: str, status: int) -> None:
                    # the page translates by itself; Veilo.app shows the reason as it comes and names its language
                    self._json({"error": i18n.server_message(msg, str(data.get("lang") or "de"))}, status)

                try:
                    if path == "/folders/choose":  # run native picker before taking runner.busy lock
                        if runner.busy.locked():
                            return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                        lang = i18n.normalize_lang(cfg.get("language"))
                        pick_prompt = PICK_PROMPT.get(lang, PICK_PROMPT["de"])
                        r = subprocess.run(["osascript", "-e", f'POSIX path of (choose folder with prompt "{pick_prompt}")'],
                                           capture_output=True, text=True, timeout=600)
                        if r.returncode:
                            return self._json({"cancelled": True})
                        data, connect = {"path": r.stdout.strip()}, True
                    else:
                        data = self._body()
                        connect = data.get("connect") is True
                    p = Path(str(data["path"])).expanduser().resolve()
                    if connect and p not in started_with:  # a launch folder was chosen at start; others are checked
                        p = folder_ok(p)
                except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as exc:
                    return refuse(str(exc) or "Ungültiger Ordner.", 400)
                if not runner.busy.acquire(blocking=False):
                    return refuse("Bitte warten, bis die laufende Frage fertig ist.", 409)
                try:
                    if not connect:
                        if p not in session.roots:
                            return refuse("Dieser Ordner ist nicht verbunden.", 400)
                        session.roots.remove(p)
                        app.say(f"Ordner getrennt: {p.name}")
                    elif p not in session.roots:
                        session.roots.append(p)
                        app.say(f"Ordner verbunden: {p.name}")
                    return self._json({"ok": True, "name": p.name})
                finally:
                    runner.busy.release()
            if path in ("/settings", "/settings/test"):
                try:
                    data = self._body()
                except ValueError:
                    return self.send_error(400)
                if path == "/settings/test":
                    return self._json(test_local(cfg, data))
                if not runner.busy.acquire(blocking=False):
                    return self._json({"error": "Bitte warten, bis die laufende Frage fertig ist."}, 409)
                try:
                    reset = apply_settings(cfg, data)
                    if reset:
                        runner.reset_session()  # another agent cannot resume these sessions, and gets fresh placeholders
                except ValueError as exc:
                    return self._json({"error": str(exc)}, 400)
                finally:
                    runner.busy.release()
                app.say(f"Einstellungen gespeichert ({cfg['cloud']}, lokales Modell {cfg.get('local_label') or cfg['local_model']})")
                return self._json(public_settings(cfg) | {"reset": reset})  # reset: the page must start a new conversation too
            if path == "/stop":
                runner.stop()
                self.send_response(204)
                self.end_headers()
                return
            try:
                data = self._body()
                prompt, conv, local = str(data["prompt"]).strip(), str(data["conv"]), data.get("local") is True
                only_uploads = data.get("only_uploads") is True
            except (ValueError, KeyError, TypeError):
                return self.send_error(400)
            if not prompt or not CONV_RE.fullmatch(conv):
                return self.send_error(400)
            mine = uploads / conv  # this conversation's attachments; other conversations never see them
            if only_uploads:
                mine.mkdir(mode=0o700, exist_ok=True)
            q = runner.start_turn(
                prompt, conv, local=local,
                # state["roots"]: while another turn still runs, session.roots is that turn's list (its attachments included)
                override_roots=[mine] if only_uploads else [*runner.state.get("roots", session.roots), mine] if mine.is_dir() else None,
                override_msg="Nur die angehängten Dateien sind für diese Frage sichtbar" if only_uploads else None,
                attached=sorted(f.name for f in mine.iterdir() if f.is_file()) if only_uploads else None,
            )
            if q is None:
                return self.send_error(409, "a question is still running")
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            alive = True
            while True:
                try:
                    ev = q.get(timeout=1)
                except queue.Empty:  # quiet, e.g. a text waits for approval: a closed page only shows on the socket
                    if alive and _client_gone(self.connection):
                        alive = False
                        runner.withhold_reviews()
                    continue
                if ev is None:
                    break
                if not alive and ev["type"] == "review":  # nobody sees the card any more: keep the text back
                    runner.answer_review(ev["id"], {"action": "withhold"})
                if alive:
                    try:
                        self.wfile.write((json.dumps(ev, ensure_ascii=False) + "\n").encode())
                        self.wfile.flush()
                    except OSError:  # tab closed: let the cloud run finish so the session stays consistent
                        alive = False
                        runner.withhold_reviews()
            if alive:  # the turn is over: a stream that ends without this line was cut off (Veilo stopped or crashed)
                try:
                    self.wfile.write(b'{"type": "end"}\n')
                    self.wfile.flush()
                except OSError:
                    pass

    server = _LoopbackServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/?t={token}"
    runner.install_hooks()
    print(f"veilo UI: {url}\n  Ctrl-C beendet.", file=sys.stderr, flush=True)
    if open_browser:
        open_window(url, uploads)
    if ready:
        ready(url, server)
    try:
        server.serve_forever()
    finally:
        login_mgr.cancel()
        runner.stop()
        runner.uninstall_hooks()
        server.server_close()
        shutil.rmtree(uploads, ignore_errors=True)
