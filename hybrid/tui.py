"""Interactive Claude-Code-style terminal UI for hybrid (`hybrid --tui`).

Runs in the normal terminal scrollback using Rich + prompt_toolkit, sharing SessionRunner with hybrid/ui.py.
"""
from __future__ import annotations

import html
import importlib.metadata
import json
import os
import queue
import re
import select
import shlex
import shutil
import subprocess
import sys
import termios
import threading
import uuid
from pathlib import Path
from urllib.parse import urlparse

from rich import box
from rich.console import Console, ConsoleOptions, RenderResult
from rich.live import Live
from rich.markdown import Markdown
from rich.markup import escape as markup_escape
from rich.panel import Panel
from rich.segment import Segment
from rich.style import Style
from rich.table import Table
from rich.text import Text

from . import app, core, ui
from .runner import MARK_END, MARK_START, SessionRunner, parse_marked

MARK_STYLE = Style(color="#FFF3A1", bgcolor="#3A3410", bold=True)
TOKEN_STYLE = Style(color="#FFF3A1", bgcolor="#3A3410", bold=True)

_TOKEN_KIND = {
    "PERSON": "Person", "EMAIL": "E-Mail", "PHONE": "Telefon", "ADDRESS": "Adresse",
    "URL": "Link/Pfad", "DATE": "Datum", "ACCOUNT": "Konto/IBAN", "SECRET": "Secret",
    "PII": "Kennung/AHV", "CARD": "Karte", "ORG": "Firma", "FILE": "Dateiname",
}
_MD_LINK_URL_RE = re.compile(r"(\]\()((?:[^\s)\ue000]|\ue000[^\ue001]*\ue001)+)(\))")
_BARE_URL_RE = re.compile(r"https?://(?:[^\s)\ue000]|\ue000[^\ue001]*\ue001)+")
_TOKEN_RE = re.compile(r"\[[A-Z]+_\d+\]")

COMMANDS = {
    "/local": "Privat-Modus einschalten (nur lokales Modell, keine Cloud)",
    "/hybrid": "Hybrid-Modus einschalten (Cloud + Privacy Gate + lokales Modell)",
    "/privacy": "Geschwärzte Werte anzeigen (`/privacy all` für die ganze Sitzung)",
    "/outbox": "Exakte Texte anzeigen, die den Mac verliessen (`/outbox full` ungekürzt)",
    "/audit": "Audit-Log anzeigen (`/audit turn`, `/audit 50`, `/audit clear`)",
    "/folders": "Verbundene & verfügbare Ordner anzeigen",
    "/add": "Ordner verbinden (`/add ~/Documents` oder `/add` für macOS-Ordnerdialog)",
    "/remove": "Ordner trennen: `/remove Documents`",
    "/cloud": "Cloud-Agent anzeigen oder wechseln: `/cloud claude|codex|opencode|antigravity`",
    "/login": "Bei der aktiven (oder genannten) Online-KI anmelden: `/login [codex|claude|…]`",
    "/strict": "Strikten Privacy-Modus umschalten (sperrt nach Dateizugriff auch WebSearch)",
    "/status": "Verbindung zum lokalen Modell, Login-Status & aktive Regeln prüfen",
    "/new": "Neues Gespräch beginnen (setzt Session & Pseudonyme zurück)",
    "/help": "Alle Befehle und Tastenkürzel anzeigen",
    "/exit": "TUI beenden (wie /quit)",
    "/quit": "TUI beenden",
}

CLOUD_MODEL_HINTS: dict[str, list[tuple[str, str]]] = {
    "claude": [
        ("sonnet", "Claude Sonnet (Alias)"),
        ("opus", "Claude Opus (Alias)"),
        ("haiku", "Claude Haiku (Alias)"),
        ("claude-sonnet-5-5", "Claude Sonnet 5.5"),
        ("claude-opus-5-5", "Claude Opus 5.5"),
        ("claude-sonnet-4-6", "Claude Sonnet 4.6"),
        ("claude-opus-4-6", "Claude Opus 4.6"),
        ("claude-haiku-4-5", "Claude Haiku 4.5"),
    ],
    "codex": [
        ("gpt-5.3-codex", "Codex Standard"),
        ("gpt-5.2-codex", "Codex 5.2"),
        ("gpt-5", "GPT-5"),
        ("o3", "Reasoning (o3)"),
        ("o4-mini", "Schnelles Reasoning"),
    ],
    "antigravity": [
        ("gemini-4-neon-high", "Gemini 4 Neon (High)"),
        ("gemini-4-neon-medium", "Gemini 4 Neon (Medium)"),
        ("gemini-4-carbon-high", "Gemini 4 Carbon (High)"),
        ("claude-sonnet-5-5-high", "Claude Sonnet 5.5 (High)"),
        ("claude-opus-5-5-high", "Claude Opus 5.5 (High)"),
    ],
    "opencode": [
        ("anthropic/claude-sonnet-4-5", "Anthropic Claude Sonnet"),
        ("openai/gpt-5", "OpenAI GPT-5"),
    ],
}


def _parse_cli_models(cloud: str, stdout: str) -> list[tuple[str, str]]:
    """Parse `agy models` (tab-separated id + label) or `opencode models` (provider/model per line)."""
    out: list[tuple[str, str]] = []
    for raw in stdout.splitlines():
        line = raw.strip()
        if not line or line.lower().startswith("fetching"):
            continue
        if cloud == "antigravity" and "\t" in line:
            mid, _, label = line.partition("\t")
            mid, label = mid.strip(), label.strip()
            if mid:
                out.append((mid, label or "Antigravity"))
        elif cloud == "opencode" and "/" in line and " " not in line:
            out.append((line, "OpenCode"))
    return out


class _EscWatcher:
    """Non-blocking Esc key watcher during streaming turns (keeps ISIG active so Ctrl+C still works)."""

    def __init__(self) -> None:
        self._fd: int | None = None
        self._old = None

    def __enter__(self) -> _EscWatcher:
        try:
            if sys.stdin.isatty():
                fd = sys.stdin.fileno()
                old = termios.tcgetattr(fd)
                new = termios.tcgetattr(fd)
                # Disable ICANON & ECHO so Esc arrives immediately without printing ^[, keep ISIG for Ctrl+C!
                new[3] = (new[3] & ~(termios.ICANON | termios.ECHO)) | termios.ISIG
                new[6][termios.VMIN] = 0
                new[6][termios.VTIME] = 0
                termios.tcsetattr(fd, termios.TCSADRAIN, new)
                self._fd, self._old = fd, old
        except (OSError, termios.error, AttributeError):
            self._fd, self._old = None, None
        return self

    def pressed_esc(self) -> bool:
        if self._fd is None:
            return False
        try:
            r, _, _ = select.select([self._fd], [], [], 0)
            if not r:
                return False
            ch = os.read(self._fd, 1)
            if ch != b"\x1b":
                return False
            # Distinguish bare Esc from arrow/escape sequences (CSI bytes follow immediately within ~20ms).
            r2, _, _ = select.select([self._fd], [], [], 0.025)
            if r2:
                os.read(self._fd, 32)  # consume rest of escape sequence, not a bare Esc press
                return False
            return True
        except OSError:
            return False

    def __exit__(self, *_exc) -> None:
        if self._fd is not None and self._old is not None:
            try:
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old)
            except (OSError, termios.error):
                pass
        self._fd, self._old = None, None


def _version() -> str:
    try:
        return importlib.metadata.version("hybrid")
    except importlib.metadata.PackageNotFoundError:
        return "0.1.0"


def _safe(text: object) -> str:
    """Strip ANSI/CSI/OSC/C1 escape sequences so untrusted data cannot manipulate the terminal."""
    return core.sanitize_terminal(str(text))


def _esc(text: object) -> str:
    """Escape Rich markup AND strip terminal escape sequences."""
    return markup_escape(_safe(text))


def _token_category(tok: str) -> str:
    prefix = tok.strip("[]").rsplit("_", 1)[0]
    return _TOKEN_KIND.get(prefix, "Privatwert")


def _highlight_tokens(text: str) -> Text:
    """Build a Rich Text with [TOKEN_n] placeholders highlighted cleanly."""
    clean = _safe(text)
    out = Text()
    pos = 0
    for m in _TOKEN_RE.finditer(clean):
        if m.start() > pos:
            out.append(clean[pos:m.start()])
        out.append(m.group(0), style=TOKEN_STYLE)
        pos = m.end()
    if pos < len(clean):
        out.append(clean[pos:])
    return out


def _keep_tokens_in_urls(raw_marked: str) -> str:
    """Inside Markdown link URLs and bare http(s) URLs, replace marked real values back with their [TOKEN]
    so clicking a terminal hyperlink can never exfiltrate private values in URL parameters."""
    def _strip_to_token(s: str) -> str:
        return "".join(tok if is_m else val for is_m, tok, val in parse_marked(s))

    out = _MD_LINK_URL_RE.sub(lambda m: m.group(1) + _strip_to_token(m.group(2)) + m.group(3), raw_marked)
    out = _BARE_URL_RE.sub(lambda m: _strip_to_token(m.group(0)), out)
    return out


class MarkedMarkdown:
    """Rich Markdown renderable that highlights locally-restored private values (\ue000tok\ue002val\ue001),
    strips terminal escape sequences, and keeps placeholders intact inside external URLs."""

    def __init__(self, raw_marked: str) -> None:
        self.raw_marked = raw_marked

    def _encode(self) -> str:
        safe_links = _keep_tokens_in_urls(_safe(self.raw_marked))
        parts: list[str] = []
        for is_marked, _token, val in parse_marked(safe_links):
            if is_marked:
                parts.append(f"{MARK_START}{val}{MARK_END}")
            else:
                parts.append(val)
        return "".join(parts)

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        md = Markdown(self._encode())
        in_mark = False
        for seg in console.render(md, options):
            text, style, control = seg
            if control or (MARK_START not in text and MARK_END not in text):
                if in_mark and not control:
                    yield Segment(text, (style + MARK_STYLE) if style else MARK_STYLE)
                else:
                    yield seg
                continue
            buf: list[str] = []
            for ch in text:
                if ch == MARK_START:
                    if buf:
                        yield Segment("".join(buf), (style + MARK_STYLE) if (in_mark and style) else (MARK_STYLE if in_mark else style))
                        buf.clear()
                    in_mark = True
                elif ch == MARK_END:
                    if buf:
                        yield Segment("".join(buf), (style + MARK_STYLE) if (in_mark and style) else (MARK_STYLE if in_mark else style))
                        buf.clear()
                    in_mark = False
                else:
                    buf.append(ch)
            if buf:
                yield Segment("".join(buf), (style + MARK_STYLE) if (in_mark and style) else (MARK_STYLE if in_mark else style))


def _short_host(url: str) -> str:
    return _safe(urlparse(url).hostname or url)


def _format_tool_header(name: str, raw_args: dict, shown: dict) -> Text:
    t = Text()
    if name == "mcp__hybrid__read_file":
        t.append("● ", style="green")
        t.append("read_file", style="bold")
        t.append(f" ({_safe(shown.get('path') or raw_args.get('path', ''))})", style="dim")
    elif name == "mcp__hybrid__list_files":
        t.append("● ", style="green")
        t.append("list_files", style="bold")
        pat = _safe(shown.get("pattern") or raw_args.get("pattern") or "**/*")
        t.append(f" ({pat})", style="dim")
    elif name == "mcp__hybrid__ask_local":
        t.append("● ", style="green")
        t.append("ask_local", style="bold")
        task = _safe(shown.get("task") or raw_args.get("task") or "").strip()
        if len(task) > 90:
            task = task[:89] + "…"
        t.append(f' ("{task}")', style="dim")
    elif name == "WebSearch":
        t.append("● ", style="dim")
        t.append("WebSearch", style="bold")
        t.append(f' ("{_safe(raw_args.get("query", ""))}")', style="dim")
    elif name == "WebFetch":
        t.append("● ", style="dim")
        t.append("WebFetch", style="bold")
        t.append(f" ({_safe(raw_args.get('url', ''))})", style="dim")
    else:
        t.append("● ", style="dim")
        t.append(_safe(name), style="bold")
    return t


def _format_log_line(msg: str) -> Text | None:
    clean = _safe(msg)
    if clean.endswith(" arbeitet …"):
        return None  # spinner covers this
    t = Text("  ⎿  ", style="dim")
    if clean.startswith("bleibt lokal"):
        rest = clean.removeprefix("bleibt lokal").strip()
        t.append(" 🛡 BLEIBT LOKAL ", style="bold #5FD497 on #14301F")
        t.append(f" {rest}", style="dim")
        return t
    if clean.startswith("an Cloud, ungeprüft"):
        rest = clean.removeprefix("an Cloud, ungeprüft").strip()
        t.append(" ⚠ UNGEPRÜFT AN CLOUD ", style="bold #FF9478 on #3A1A12")
        t.append(f" {rest}", style="dim")
        return t
    if clean.startswith("an Cloud:"):
        rest = clean.removeprefix("an Cloud:").strip()
        t.append(" → AN CLOUD ", style="bold #FFE84D on #3A3410")
        t.append(f" {rest}", style="dim")
        return t
    if clean.startswith("lokales Ergebnis zurückgehalten"):
        t.append(" 🛡 ZURÜCKGEHALTEN ", style="bold #FF9478 on #3A1A12")
        t.append(f" {clean}", style="dim")
        return t
    if m := re.match(r"lokales Ergebnis an Cloud \((\d+) Stellen ersetzt\)", clean):
        n = int(m.group(1))
        label = f" {n} STELLE ERSETZT " if n == 1 else f" {n} STELLEN ERSETZT "
        t.append(label, style="bold #FFE84D on #3A3410")
        t.append(" Ergebnis redigiert an Cloud gesendet", style="dim")
        return t
    if clean.startswith("Webseiten-Abruf für dieses Gespräch gesperrt"):
        t.append("🔒 Webseiten-Abruf gesperrt (Dateidaten im Verlauf; /new setzt zurück)", style="dim")
        return t
    if clean.startswith("Privat-Modus:"):
        t.append(" 🛡 PRIVAT-MODUS ", style="bold #5FD497 on #14301F")
        t.append(" nur das lokale Modell arbeitet, keine Cloud", style="dim")
        return t
    if clean.startswith("lokales Modell "):
        t.append(clean, style="dim")
        return t
    if "local model not reachable" in clean:
        t.append(" ⚠ LOKALES MODELL NICHT ERREICHBAR ", style="bold #FF9478 on #3A1A12")
        t.append(" Ihre Dateien blieben geschützt auf dem Mac. Starten Sie LM Studio / Ollama.", style="dim")
        return t
    if clean.startswith("Tool-Fehler"):
        t.append(clean, style="red")
        return t
    t.append(clean, style="dim")
    return t


class TuiApp:
    """Interactive terminal session driving SessionRunner with Rich output."""

    def __init__(
        self,
        cfg: dict,
        session,
        gate,
        mcp_url: str,
        workdir: str,
        *,
        console: Console | None = None,
        initial_local: bool = False,
    ) -> None:
        self.cfg = cfg
        self.session = session
        self.gate = gate
        self.runner = SessionRunner(cfg, session, gate, mcp_url, workdir)
        self.console = console or Console()
        self.local_mode = initial_local
        self.conv_id = f"tui-{uuid.uuid4().hex[:12]}"
        self.started_with = list(session.roots)
        self.last_privacy: list[list] = []
        self.last_outbox: list[dict] = []
        self.last_audit: list[dict] = []
        self.fetch_locked = False
        self.detected_cloud_model = ""
        self._model_cache: dict[str, list[tuple[str, str]]] = {}
        self._model_fetching: set[str] = set()

    def _cloud_models(self, cloud: str) -> list[tuple[str, str]]:
        """Return model (id, label) suggestions for `cloud`, combining live cached CLI models & curated defaults."""
        items: list[tuple[str, str]] = []
        seen: set[str] = set()
        # Trigger one-shot non-blocking CLI discovery for CLIs that expose a `models` subcommand.
        if cloud in ("antigravity", "opencode") and cloud not in self._model_cache and cloud not in self._model_fetching:
            self._warm_cloud_models(cloud)
        # Put currently configured/detected model first when it belongs to this cloud
        if cloud == self.cfg.get("cloud"):
            active = self._active_cloud_model()
            if active:
                items.append((active, "aktuell aktiv"))
                seen.add(active)
        for mid, label in self._model_cache.get(cloud, ()):
            if mid not in seen:
                items.append((mid, label))
                seen.add(mid)
        for mid, label in CLOUD_MODEL_HINTS.get(cloud, ()):
            if mid not in seen:
                items.append((mid, label))
                seen.add(mid)
        return items

    def _warm_cloud_models(self, cloud: str) -> None:
        cmd_map = {"antigravity": ["agy", "models"], "opencode": ["opencode", "models"]}
        cmd = cmd_map.get(cloud)
        if not cmd or not shutil.which(cmd[0]) or cloud in self._model_fetching:
            return
        self._model_fetching.add(cloud)

        def _fetch() -> None:
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
                if r.returncode == 0:
                    parsed = _parse_cli_models(cloud, r.stdout)
                    if parsed:
                        self._model_cache[cloud] = parsed
            except (OSError, subprocess.TimeoutExpired):
                pass
            finally:
                self._model_fetching.discard(cloud)

        threading.Thread(target=_fetch, daemon=True).start()

    def _active_cloud_model(self) -> str:
        return str(self.cfg.get("cloud_model") or self.detected_cloud_model or "").strip()

    def _remote_local_host(self) -> str | None:
        return core.remote_host(str(self.cfg.get("local_url", "http://localhost:1234/v1")))

    def print_banner(self) -> None:
        files = self.session._files("**/*") if hasattr(self.session, "_files") else []
        folder_names = ", ".join(ui.SHOWN_NAME.get(r.name, r.name) for r in self.session.roots) or "(keiner)"
        count_txt = f"{len(files)}+ Dateien" if len(files) >= 500 else f"{len(files)} Dateien"
        cloud = _esc(self.cfg.get("cloud", "claude"))
        cloud_m = self._active_cloud_model()
        cloud_desc = f"[bold]{cloud}[/] [dim]({_esc(cloud_m)})[/]" if cloud_m else f"[bold]{cloud}[/]"
        local_model = _esc(self.cfg.get("local_model", ""))
        remote = self._remote_local_host()
        if remote:
            local_desc = f"[bold yellow]{local_model}[/] [dim](Remote-Host: {_esc(remote)} — ungeschwärzt im Netz)[/]"
        else:
            local_desc = f"[bold green]{local_model}[/] [dim](auf diesem Mac)[/]"
        mode_tag = "[bold green]Privat-Modus (nur lokal)[/]" if self.local_mode else "[bold]Hybrid-Modus[/]"
        gate_txt = "[green]● aktiv[/]" if not self.local_mode else "[dim]○ inaktiv (Privat-Modus)[/]"

        lines = [
            f"[bold]◈ hybrid[/]  [dim]v{_esc(_version())}[/]   Cloud: {cloud_desc}  ·  Lokal: {local_desc}",
            f"[dim]Ordner:[/] [bold]{_esc(folder_names)}[/] [dim]({count_txt})[/]  ·  [dim]Privacy Gate:[/] {gate_txt}  ·  {mode_tag}",
        ]
        if self.cfg.get("upload_anyway"):
            lines.append(f"[red]⚠ Ausnahmeliste upload_anyway aktiv ({len(self.cfg['upload_anyway'])} Muster)[/]")
        if self.cfg.get("always_local"):
            lines.append(f"[dim]🛡 Sperrliste always_local aktiv ({len(self.cfg['always_local'])} Muster)[/]")
        if self.cfg.get("strict_privacy"):
            lines.append("[green]🔒 Strikter Privacy-Modus aktiv (WebSearch nach Dateizugriff ebenfalls gesperrt)[/]")
        if not self.local_mode:
            auth_ok, _ = app.cloud_auth_status(str(self.cfg.get("cloud", "")))
            if auth_ok is False:
                lines.append(
                    f"[bold yellow]⚠ Nicht bei {cloud} angemeldet — tippe /login zum Anmelden (oder /local)[/]"
                )
        home = Path.home().resolve()
        if any(core._path_is_under(home, r) and core._path_is_under(r, home) for r in self.session.roots):
            lines.append("[yellow]⚠ Ganzer Benutzerordner (~) verbunden — besser gezielt: /remove ~ und /add ~/Documents[/]")
        if self.cfg.get("cloud") == "opencode":
            lines.append(
                "[dim]ℹ Hinweis: opencode hat kein Tool-Streaming (WebFetch ist dauerhaft gesperrt).[/]"
            )

        body = Text.from_markup("\n".join(lines))
        self.console.print(Panel(body, box=box.ROUNDED, border_style="dim", padding=(0, 2), expand=False))
        self.console.print(
            "[dim]Frage eingeben oder [bold]/help[/]. "
            "[bold]Shift+Tab[/]: Hybrid/Privat · [bold]Esc+Enter[/]: Neue Zeile · "
            "[bold]Esc / Ctrl+C[/]: Stopp · [bold]/quit[/]: Beenden.[/]\n"
        )

    def _print_local_panel(self, ev: dict) -> None:
        text = _safe(ev.get("text") or "").strip()
        if not text:
            return
        model = _esc(ev.get("model") or self.cfg.get("local_model", "lokal"))
        files = [_safe(f) for f in (ev.get("files") or [])]
        withheld = bool(ev.get("withheld"))
        tokens = [_safe(t) for t in (ev.get("tokens") or [])]
        replaced = int(ev.get("replaced") or 0)
        remote = self._remote_local_host()

        if remote:
            title = f"[bold yellow]REMOTE-LOKALE KI[/] [dim]· {model} auf {_esc(remote)} (ungeschwärzt über Netzwerk)[/]"
        else:
            title = f"[bold green]LOKALE KI[/] [dim]· {model} (verlässt diesen Mac nicht ungeschwärzt)[/]"

        if withheld:
            subtitle = "[bold red]zurückgehalten — nicht an Cloud gesendet[/]"
            border = "red"
        elif tokens:
            shown_toks = ", ".join(tokens[:8]) + (" …" if len(tokens) > 8 else "")
            subtitle = f"[yellow]→ redigiert an Cloud ({replaced} ersetzt: {_esc(shown_toks)})[/]"
            border = "green" if not remote else "yellow"
        else:
            subtitle = f"[dim]→ geprüft an Cloud ({replaced} ersetzt)[/]"
            border = "green" if not remote else "yellow"

        body = Text()
        if files:
            body.append(f"Dateien: {', '.join(files)}\n", style="dim")
        body.append(text)
        self.console.print(
            Panel(body, title=title, title_align="left", subtitle=subtitle, subtitle_align="left",
                  box=box.ROUNDED, border_style=border, padding=(0, 1))
        )

    def run_turn(self, prompt: str) -> None:
        """Execute one turn via SessionRunner and stream tools, local AI, privacy and cloud answer."""
        q = self.runner.start_turn(prompt, self.conv_id, local=self.local_mode)
        if q is None:
            self.console.print("[red]Es läuft bereits eine Anfrage.[/]")
            return

        self.last_privacy = []
        self.last_outbox = []
        self.last_audit = []
        segment_text = ""
        is_local_only = self.local_mode
        header_printed = False
        stopped = False
        had_error = False
        had_unchecked = False
        status_active = False

        cloud_name = _esc(self.cfg.get("cloud", "cloud"))
        status = self.console.status(
            f"[dim]{'lokales Modell' if self.local_mode else cloud_name} arbeitet …[/]",
            spinner="dots",
        )
        live: Live | None = None

        def pause_status() -> None:
            nonlocal status_active
            if status_active:
                status.stop()
                status_active = False

        def resume_status(label: str | None = None) -> None:
            nonlocal status_active
            if live is not None:
                return
            if label:
                status.update(f"[dim]{_esc(label)}[/]")
            if not status_active:
                status.start()
                status_active = True

        def flush_live() -> None:
            """Stop transient Live preview and commit the complete segment cleanly to terminal scrollback."""
            nonlocal live, segment_text
            if live is not None:
                live.stop()
                live = None
            if segment_text:
                self.console.print(MarkedMarkdown(segment_text))
                segment_text = ""

        resume_status()
        try:
            with _EscWatcher() as esc:
                while True:
                    try:
                        if esc.pressed_esc():
                            if not stopped:
                                stopped = True
                                self.runner.stop()
                                pause_status()
                                flush_live()
                                self.console.print(
                                    "  [dim]⎿  Abbruch angefordert (Esc) … (nochmals Esc / Ctrl+C erzwingt sofortigen Abbruch)[/]"
                                )
                                continue
                            self.runner.stop()
                            break
                        ev = q.get(timeout=0.05)
                    except queue.Empty:
                        continue
                    except KeyboardInterrupt:
                        if not stopped:
                            stopped = True
                            self.runner.stop()
                            pause_status()
                            flush_live()
                            self.console.print(
                                "  [dim]⎿  Abbruch angefordert … (nochmals Esc / Ctrl+C erzwingt sofortigen Abbruch)[/]"
                            )
                            continue
                        # Second Ctrl+C force-exits wait loop immediately
                        self.runner.stop()
                        break

                    if ev is None:
                        break

                    kind = ev.get("type")
                    if kind == "text":
                        chunk = ev.get("text") or ""
                        if not chunk:
                            continue
                        pause_status()
                        segment_text += chunk
                        if not header_printed:
                            header_printed = True
                            self.console.print()
                            if is_local_only:
                                remote = self._remote_local_host()
                                where = f" auf {_esc(remote)}" if remote else ""
                                self.console.print(
                                    f"[bold green]◆ Lokale KI[/] [dim]({_esc(self.cfg.get('local_model', ''))}{where})[/]"
                                )
                            else:
                                active_m = self._active_cloud_model()
                                m_tag = f" [dim]({_esc(active_m)})[/]" if active_m else ""
                                self.console.print(f"[bold]◆ {_esc(str(self.cfg.get('cloud', 'cloud')).capitalize())}[/]{m_tag}")
                        if live is None:
                            # transient=True + ellipsis prevents Rich from duplicating overflowing lines into scrollback;
                            # flush_live() prints the complete segment cleanly once this text block finishes.
                            live = Live(
                                MarkedMarkdown(segment_text),
                                console=self.console,
                                refresh_per_second=12,
                                transient=True,
                                vertical_overflow="ellipsis",
                            )
                            live.start()
                        else:
                            live.update(MarkedMarkdown(segment_text))

                    elif kind == "tool":
                        pause_status()
                        flush_live()
                        name = str(ev.get("name") or "")
                        if name == "WebSearchResult":
                            urls = ev.get("input", {}).get("urls") or []
                            if urls:
                                hosts = ", ".join(dict.fromkeys(_short_host(u) for u in urls))
                                self.console.print(Text(f"  ⎿  {len(urls)} Quellen gefunden ({hosts})", style="dim"))
                        else:
                            self.console.print(_format_tool_header(name, ev.get("input") or {}, ev.get("shown") or {}))
                        if name == "mcp__hybrid__ask_local":
                            resume_status(f"lokales Modell ({self.cfg.get('local_model', '')}) arbeitet …")
                        else:
                            resume_status(f"{self.cfg.get('cloud', 'cloud')} arbeitet …")

                    elif kind == "local_output":
                        pause_status()
                        flush_live()
                        self._print_local_panel(ev)
                        if ev.get("withheld"):
                            resume_status(f"{self.cfg.get('cloud', 'cloud')} informiert (lokales Ergebnis zurückgehalten) …")
                        else:
                            resume_status(f"{self.cfg.get('cloud', 'cloud')} verarbeitet redigiertes Ergebnis …")

                    elif kind == "log":
                        raw_msg = str(ev.get("msg") or "")
                        if raw_msg.startswith("an Cloud, ungeprüft"):
                            had_unchecked = True
                        line = _format_log_line(raw_msg)
                        if line is not None:
                            pause_status()
                            flush_live()
                            self.console.print(line)
                            resume_status()

                    elif kind == "localonly":
                        is_local_only = True

                    elif kind == "model":
                        m = str(ev.get("model") or "").strip()
                        if m:
                            self.detected_cloud_model = m

                    elif kind == "fetchlock":
                        self.fetch_locked = bool(ev.get("on"))

                    elif kind == "stopped":
                        stopped = True
                        pause_status()
                        flush_live()
                        self.console.print("  [dim]⎿  Abgebrochen.[/]")

                    elif kind == "error":
                        had_error = True
                        pause_status()
                        flush_live()
                        msg = _safe(ev.get("msg") or "Fehler")
                        if ev.get("auth_required"):
                            cloud_err = _esc(ev.get("cloud") or self.cfg.get("cloud", "cloud"))
                            login_cmd = _safe(ev.get("login_cmd") or "")
                            body = Text()
                            body.append(f"Du bist derzeit nicht bei {cloud_err} angemeldet (oder die Sitzung ist abgelaufen).\n")
                            body.append("Tippe ", style="dim")
                            body.append("/login", style="bold")
                            body.append(f" um `{login_cmd}` direkt hier zu starten, oder wechsle mit ", style="dim")
                            body.append("/local", style="bold")
                            body.append(" in den Privat-Modus.", style="dim")
                            self.console.print(
                                Panel(body, title=f"[bold yellow]Anmeldung erforderlich ({cloud_err})[/]",
                                      border_style="yellow", box=box.ROUNDED, expand=False)
                            )
                        else:
                            if "local model not reachable" in msg:
                                msg = (
                                    "Das lokale Modell ist nicht erreichbar. Ihre privaten Dateien blieben geschützt.\n"
                                    f"Details: {msg}"
                                )
                            self.console.print(
                                Panel(Text(msg), title="[bold red]Fehler[/]", border_style="red", box=box.ROUNDED, expand=False)
                            )

                    elif kind == "privacy":
                        self.last_privacy = ev.get("items") or []

                    elif kind == "outbox":
                        self.last_outbox = ev.get("items") or []

                    elif kind == "audit":
                        self.last_audit = ev.get("entries") or []
        finally:
            pause_status()
            flush_live()

        self._print_turn_footer(is_local_only, had_error=had_error, was_stopped=stopped, had_unchecked=had_unchecked)

    def _print_turn_footer(
        self,
        is_local_only: bool,
        *,
        had_error: bool = False,
        was_stopped: bool = False,
        had_unchecked: bool = False,
    ) -> None:
        self.console.print()
        remote = self._remote_local_host()
        if is_local_only:
            if remote:
                self.console.print(
                    f"[dim]🛡 Datenschutz:[/] [yellow]Privat-Modus — keine Cloud, aber ungeschwärzt an {_esc(remote)}[/]\n"
                )
            else:
                self.console.print("[dim]🛡 Datenschutz:[/] [green]Privat-Modus — 0 Bytes verliessen diesen Mac[/]\n")
            return
        if had_error and not self.last_outbox:
            self.console.print("[dim]🛡 Datenschutz: Nicht ausgeführt — nichts gesendet.[/]\n")
            return

        sent_items = [item for item in self.last_privacy if len(item) >= 4 and item[3]]
        local_only_items = [item for item in self.last_privacy if len(item) >= 4 and not item[3]]
        n_sent = len(sent_items)
        n_local = len(local_only_items)
        n_out = len(self.last_outbox)

        parts = ["[dim]🛡 Datenschutz:[/]"]
        if had_unchecked:
            parts.append("[bold red]⚠ Datei(en) ungeprüft an Cloud (upload_anyway)[/]")
        elif n_sent:
            parts.append(
                f"[yellow]{n_sent} {'Wert' if n_sent == 1 else 'Werte'} geschwärzt[/] [dim](gelb = lokal eingesetzt)[/]"
            )
        else:
            parts.append("[dim]0 Werte vom Gate ersetzt[/]")
        if n_local:
            parts.append(f"[dim]· {n_local} nur lokal erkannt[/]")
        if n_out:
            parts.append(f"[dim]· {n_out} {'Übertragung' if n_out == 1 else 'Übertragungen'}[/]")
        if remote:
            parts.append(f"[yellow]· Remote-Lokal: {_esc(remote)}[/]")
        if self.fetch_locked:
            parts.append("[dim]· Webseiten-Abruf gesperrt[/]")
        if was_stopped:
            parts.append("[dim]· abgebrochen[/]")
        parts.append("[dim]· [bold]/privacy[/] · [bold]/outbox[/][/]")
        self.console.print(" ".join(parts) + "\n")

    def handle_command(self, line: str) -> bool:
        """Handle a /slash command. Returns False when the TUI should exit."""
        parts = line.strip().split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in ("/quit", "/exit", "/q"):
            return False

        if cmd == "/help":
            tbl = Table(box=box.SIMPLE, show_header=False, pad_edge=False)
            tbl.add_column("cmd", style="bold", no_wrap=True)
            tbl.add_column("desc", style="dim")
            for k, v in COMMANDS.items():
                tbl.add_row(Text(k), Text(v))
            tbl.add_row(Text("Shift+Tab"), Text("Zwischen Hybrid-Modus und Privat-Modus (nur lokal) wechseln"))
            tbl.add_row(Text("Esc+Enter / Ctrl+J"), Text("Neue Zeile in der Eingabe"))
            tbl.add_row(Text("Ctrl+C"), Text("Laufende Antwort abbrechen (2× erzwingt sofortigen Abbruch)"))
            tbl.add_row(Text("Ctrl+D"), Text("TUI beenden"))
            self.console.print(Panel(tbl, title="[bold]Befehle[/]", border_style="dim", box=box.ROUNDED, expand=False))
            return True

        if cmd == "/local":
            self.local_mode = True
            remote = self._remote_local_host()
            if remote:
                self.console.print(
                    f"[yellow]● Privat-Modus aktiv:[/] Keine Cloud; lokales Modell läuft auf [bold]{_esc(remote)}[/].\n"
                )
            else:
                self.console.print("[green]● Privat-Modus aktiv:[/] Nur das lokale Modell arbeitet, nichts verlässt diesen Mac.\n")
            return True

        if cmd == "/hybrid":
            self.local_mode = False
            self.console.print(f"[bold]● Hybrid-Modus aktiv:[/] Cloud ({_esc(self.cfg['cloud'])}) + Privacy Gate + lokales Modell.\n")
            return True

        if cmd == "/strict":
            on = not bool(self.cfg.get("strict_privacy"))
            if arg.lower() in ("on", "an", "true", "1"):
                on = True
            elif arg.lower() in ("off", "aus", "false", "0"):
                on = False
            self.cfg["strict_privacy"] = on
            if on:
                self.console.print(
                    "[green]🔒 Strikter Privacy-Modus EIN:[/] Nach dem ersten Dateizugriff wird neben WebFetch auch WebSearch gesperrt.\n"
                )
            else:
                self.console.print(
                    "[dim]Strikter Privacy-Modus AUS: WebSearch bleibt nach Dateizugriff erlaubt (WebFetch bleibt gesperrt).[/]\n"
                )
            return True

        if cmd == "/login":
            target = (arg.split()[0].lower() if arg else str(self.cfg.get("cloud", "claude"))).strip()
            if target not in app.CLOUD_LOGIN_CMD:
                self.console.print(
                    Text(f"Unbekannte Online-KI: {_safe(target)} (erlaubt: {', '.join(app.CLOUD_BINARY)})\n", style="red")
                )
                return True
            login_cmd = app.CLOUD_LOGIN_CMD[target]
            if not shutil.which(login_cmd[0]):
                self.console.print(Text(f"{login_cmd[0]} ist auf diesem Mac nicht installiert.\n", style="red"))
                return True
            self.console.print(f"[bold]Starte Anmeldung für {_esc(target)}:[/] [dim]{_esc(' '.join(login_cmd))}[/]\n")
            try:
                r = subprocess.run(login_cmd)
                if r.returncode == 0:
                    self.console.print(f"\n[green]● Anmeldung für {_esc(target)} abgeschlossen.[/]\n")
                else:
                    self.console.print(f"\n[yellow]Anmeldung beendet mit Code {r.returncode}.[/]\n")
            except KeyboardInterrupt:
                self.console.print("\n[dim]Anmeldung abgebrochen.[/]\n")
            except OSError as exc:
                self.console.print(Text(f"Konnte {' '.join(login_cmd)} nicht starten: {_safe(exc)}\n", style="red"))
            return True

        if cmd == "/status":
            res = ui.test_local(self.cfg, {})
            cloud_name = str(self.cfg.get("cloud", ""))
            auth_ok, _ = app.cloud_auth_status(cloud_name)
            tbl = Table(box=box.SIMPLE, show_header=False, pad_edge=False)
            tbl.add_column("key", style="bold", no_wrap=True)
            tbl.add_column("val")
            tbl.add_row(Text("Modus"), Text("Privat-Modus (nur lokal)" if self.local_mode else "Hybrid-Modus"))
            tbl.add_row(
                Text("Strikter Modus"),
                Text("🔒 aktiv (WebSearch nach Dateizugriff gesperrt)" if self.cfg.get("strict_privacy") else "aus",
                     style="green" if self.cfg.get("strict_privacy") else "dim"),
            )
            cfg_model = str(self.cfg.get("cloud_model") or "").strip()
            if cfg_model:
                model_part = f" ({cfg_model})"
            elif self.detected_cloud_model:
                model_part = f" ({self.detected_cloud_model}, Standard)"
            else:
                model_part = " (Standardmodell)"
            if auth_ok is True:
                cloud_txt = Text(_safe(f"{cloud_name}{model_part} — ● angemeldet"), style="green")
            elif auth_ok is False:
                cloud_txt = Text(_safe(f"{cloud_name}{model_part} — ⚠ nicht angemeldet (Tippe /login)"), style="yellow")
            else:
                cloud_txt = Text(_safe(f"{cloud_name}{model_part}"))
            tbl.add_row(Text("Online-KI"), cloud_txt)
            remote = self._remote_local_host()
            loc_where = f"Remote: {remote}" if remote else "dieser Mac"
            if res.get("ok"):
                models = res.get("models") or []
                avail = f"● erreichbar ({len(models)} Modelle geladen)" if models else "● erreichbar"
                tbl.add_row(Text("Lokales Modell"), Text(_safe(f"{self.cfg.get('local_model', '')} ({loc_where}) — {avail}"), style="green"))
            else:
                tbl.add_row(Text("Lokales Modell"), Text(_safe(f"{self.cfg.get('local_model', '')} ({loc_where}) — ⚠ nicht erreichbar ({res.get('error', '')})"), style="red"))
            tbl.add_row(Text("Ordner"), Text(_safe(", ".join(str(r) for r in self.session.roots) or "(keiner)")))
            tbl.add_row(Text("Sperrliste"), Text(_safe(", ".join(self.cfg.get("always_local") or []) or "—"), style="dim"))
            tbl.add_row(Text("Ausnahmeliste"), Text(_safe(", ".join(self.cfg.get("upload_anyway") or []) or "—"), style="red" if self.cfg.get("upload_anyway") else "dim"))
            self.console.print(Panel(tbl, title="[bold]Status[/]", border_style="dim", box=box.ROUNDED, expand=False))
            return True

        if cmd == "/new":
            self.runner.reset_session()
            self.conv_id = f"tui-{uuid.uuid4().hex[:12]}"
            self.fetch_locked = False
            self.detected_cloud_model = ""
            self.last_privacy = []
            self.last_outbox = []
            self.last_audit = []
            self.console.print("[dim]Neues Gespräch gestartet (Session, Pseudonyme & Sperren zurückgesetzt).[/]\n")
            return True

        if cmd == "/privacy":
            if arg.lower() == "all":
                found = getattr(self.session, "found_in", {})
                sent = getattr(self.session, "sent", set())
                items = [[t, v, found.get(t, ""), t in sent] for t, v in self.session.pseudo.value_of.items()]
                title = "Datenschutz · ganze Sitzung"
            else:
                items = self.last_privacy
                title = "Datenschutz · letzter Turn"
            if not items:
                self.console.print("[dim]Keine geschwärzten Werte in diesem Bereich.[/]\n")
                return True
            tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False)
            tbl.add_column("Platzhalter", style="bold")
            tbl.add_column("Typ", style="dim")
            tbl.add_column("Echter Wert (nur lokal)")
            tbl.add_column("Quelle", style="dim")
            tbl.add_column("Status", style="green")
            for tok, val, src, was_sent in items:
                tbl.add_row(
                    Text(_safe(tok)),
                    Text(_token_category(str(tok))),
                    Text(_safe(val), style=MARK_STYLE),
                    Text(_safe(src or "—")),
                    Text("als Platzhalter an Cloud" if was_sent else "nur lokal erkannt"),
                )
            self.console.print(
                Panel(
                    tbl,
                    title=f"[bold]{_esc(title)}[/]",
                    subtitle="[dim]Hinweis: Automatische Erkennung kann Einzelfälle übersehen — im Zweifel /local nutzen.[/]",
                    subtitle_align="left",
                    border_style="dim",
                    box=box.ROUNDED,
                )
            )
            return True

        if cmd == "/outbox":
            show_full = arg.lower() == "full"
            if not self.last_outbox:
                remote = self._remote_local_host()
                if self.local_mode and remote:
                    self.console.print(
                        f"[yellow]Keine Cloud-Übertragung — im Privat-Modus wurden Daten ungeschwärzt an {_esc(remote)} gesendet.[/]\n"
                    )
                else:
                    self.console.print("[dim]Beim letzten Turn hat nichts diesen Mac Richtung Cloud verlassen.[/]\n")
                return True
            for i, item in enumerate(self.last_outbox, 1):
                label = _esc(item.get("label", "Übertragung"))
                replaced = int(item.get("replaced") or 0)
                raw_text = str(item.get("text") or "")
                total_len = len(raw_text)
                truncated = not show_full and total_len > 2000
                shown_text = raw_text[:2000] + f"\n… ({total_len - 2000} weitere Zeichen — `/outbox full` zeigt alles)" if truncated else raw_text
                sub = (
                    f"[yellow]{replaced} Stellen ersetzt[/] [dim]· {total_len} Zeichen[/]"
                    if replaced else f"[dim]0 Stellen ersetzt · {total_len} Zeichen[/]"
                )
                self.console.print(
                    Panel(
                        _highlight_tokens(shown_text),
                        title=f"[bold]{i}. {label}[/]",
                        title_align="left",
                        subtitle=sub,
                        subtitle_align="left",
                        border_style="dim",
                        box=box.ROUNDED,
                    )
                )
            return True

        if cmd == "/audit":
            if arg.lower() == "clear":
                app.AUDIT_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                fd = os.open(str(app.AUDIT_PATH), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                os.close(fd)
                app.AUDIT_PATH.with_name(app.AUDIT_PATH.name + ".1").unlink(missing_ok=True)
                self.last_audit = []
                self.console.print("[dim]Audit-Log geleert (0o600).[/]\n")
                return True
            if arg.lower() == "turn":
                entries = list(reversed(self.last_audit))
                bad_lines = 0
                title = "Audit-Log · letzter Turn"
            else:
                if not app.AUDIT_PATH.exists():
                    self.console.print("[dim]Noch kein Audit-Log vorhanden.[/]\n")
                    return True
                limit = int(arg) if arg.isdigit() and int(arg) > 0 else 15
                entries, bad_lines = [], 0
                for raw in reversed(app.AUDIT_PATH.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]):
                    if not raw.strip():
                        continue
                    try:
                        entries.append(json.loads(raw))
                    except ValueError:
                        bad_lines += 1
                title = f"Audit-Log ({app.AUDIT_PATH})"
            if not entries and not bad_lines:
                self.console.print("[dim]Keine Audit-Einträge vorhanden.[/]\n")
                return True
            tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False)
            tbl.add_column("Zeit", style="dim", no_wrap=True)
            tbl.add_column("Tool", style="bold")
            tbl.add_column("Ziel / Pfad")
            tbl.add_column("Host", style="yellow")
            tbl.add_column("Zeichen", justify="right", style="dim")
            tbl.add_column("Ersetzt", justify="right", style="yellow")
            for e in entries:
                paths = _safe(", ".join(str(p) for p in (e.get("paths") or [])))[:70]
                host = _safe(e.get("host") or "Cloud")
                tbl.add_row(
                    Text(_safe(e.get("ts", ""))),
                    Text(_safe(e.get("tool", ""))),
                    Text(paths),
                    Text(host),
                    Text(str(e.get("chars_out", 0))),
                    Text(str(e.get("redacted", 0))),
                )
            sub = f"[red]⚠ {bad_lines} beschädigte Zeile(n) übersprungen[/]" if bad_lines else None
            self.console.print(Panel(tbl, title=f"[bold]{_esc(title)}[/]", subtitle=sub, border_style="dim", box=box.ROUNDED))
            return True

        if cmd == "/folders":
            tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False)
            tbl.add_column("Status", no_wrap=True)
            tbl.add_column("Name", style="bold")
            tbl.add_column("Pfad", style="dim")
            for r in self.session.roots:
                shown = ui.SHOWN_NAME.get(r.name, r.name) if r.parent == Path.home().resolve() else r.name
                tbl.add_row(Text("● verbunden", style="green"), Text(_safe(shown)), Text(_safe(r)))
            for p in ui.suggested_folders(self.cfg):
                if p not in self.session.roots:
                    shown = ui.SHOWN_NAME.get(p.name, p.name) if p.parent == Path.home().resolve() else p.name
                    tbl.add_row(Text("○ verfügbar", style="dim"), Text(_safe(shown)), Text(_safe(p)))
            self.console.print(
                Panel(tbl, title="[bold]Ordner[/] [dim](/add <pfad> · /remove <name>)[/]", border_style="dim", box=box.ROUNDED)
            )
            return True

        if cmd == "/add":
            raw_path = arg
            if not raw_path:
                if sys.platform == "darwin":
                    try:
                        r = subprocess.run(
                            ["osascript", "-e", 'POSIX path of (choose folder with prompt "Ordner für hybrid verbinden")'],
                            capture_output=True, text=True, timeout=600,
                        )
                        if r.returncode != 0 or not r.stdout.strip():
                            self.console.print("[dim]Ordnerauswahl abgebrochen.[/]\n")
                            return True
                        raw_path = r.stdout.strip()
                    except (OSError, subprocess.TimeoutExpired):
                        self.console.print("[dim]Verwendung: /add ~/Documents[/]\n")
                        return True
                else:
                    self.console.print("[dim]Verwendung: /add ~/Documents[/]\n")
                    return True
            else:
                try:
                    parsed = shlex.split(raw_path)
                    if parsed:
                        raw_path = parsed[0]
                except ValueError:
                    pass
            try:
                p = Path(raw_path).expanduser().resolve()
                if p not in self.started_with:
                    p = ui.folder_ok(p)
                if p not in self.session.roots:
                    self.session.roots.append(p)
                self.console.print(Text(f"● Ordner verbunden: {_safe(p)}\n", style="green"))
            except ValueError as exc:
                self.console.print(Text(f"{_safe(exc)}\n", style="red"))
            return True

        if cmd == "/remove":
            if not arg:
                self.console.print("[dim]Verwendung: /remove <Ordnername oder Pfad>[/]\n")
                return True
            try:
                parsed = shlex.split(arg)
                needle = parsed[0] if parsed else arg
            except ValueError:
                needle = arg
            resolved_needle = str(Path(needle).expanduser().resolve())
            target = next(
                (
                    r for r in self.session.roots
                    if r.name == needle
                    or ui.SHOWN_NAME.get(r.name, r.name) == needle
                    or str(r) == resolved_needle
                ),
                None,
            )
            if target is None:
                self.console.print(Text(f"Ordner nicht verbunden: {_safe(needle)}\n", style="red"))
            else:
                self.session.roots.remove(target)
                self.console.print(Text(f"Ordner getrennt: {_safe(target)}\n", style="dim"))
                if not self.session.roots:
                    self.console.print("[yellow]Hinweis: Derzeit ist kein Ordner verbunden. Nutzen Sie `/add <pfad>`.[/]\n")
            return True

        if cmd == "/cloud":
            if not arg:
                model_txt = f" ({_esc(self.cfg['cloud_model'])})" if self.cfg.get("cloud_model") else ""
                self.console.print(
                    f"[dim]Aktive Online-KI:[/] [bold]{_esc(self.cfg['cloud'])}{model_txt}[/] "
                    f"[dim](Verfügbar: {', '.join(app.CLOUD_BINARY)})[/]\n"
                )
                return True
            tokens = arg.split(maxsplit=1)
            new_cloud = tokens[0].lower()
            new_model = tokens[1].strip() if len(tokens) > 1 else ""
            if new_cloud not in app.CLOUD_BINARY:
                self.console.print(
                    Text(f"Unbekannte Online-KI: {_safe(new_cloud)} (erlaubt: {', '.join(app.CLOUD_BINARY)})\n", style="red")
                )
                return True
            if not shutil.which(app.CLOUD_BINARY[new_cloud]):
                self.console.print(
                    Text(f"{app.CLOUD_BINARY[new_cloud]} ist auf diesem Mac nicht installiert.\n", style="red")
                )
                return True
            self.cfg["cloud"] = new_cloud
            self.cfg["cloud_model"] = new_model
            self.detected_cloud_model = ""
            self.runner.reset_session()
            self.conv_id = f"tui-{uuid.uuid4().hex[:12]}"
            self.fetch_locked = False
            self.last_privacy = []
            self.last_outbox = []
            m_info = f" ({_esc(new_model)})" if new_model else ""
            self.console.print(
                f"[bold]● Online-KI gewechselt zu {_esc(new_cloud)}{m_info}[/] "
                "[dim](für diese Sitzung; neues Gespräch & Pseudonyme zurückgesetzt)[/]\n"
            )
            auth_ok, _ = app.cloud_auth_status(new_cloud)
            if auth_ok is False:
                login_hint = " ".join(app.CLOUD_LOGIN_CMD.get(new_cloud, [new_cloud]))
                self.console.print(
                    Panel(
                        Text.from_markup(
                            f"Du bist derzeit nicht bei [bold]{_esc(new_cloud)}[/] angemeldet.\n"
                            f"[dim]Tippe [bold]/login[/] (startet `{_esc(login_hint)}`) oder nutze [bold]/local[/].[/]"
                        ),
                        title=f"[bold yellow]Anmeldung erforderlich ({_esc(new_cloud)})[/]",
                        border_style="yellow",
                        box=box.ROUNDED,
                        expand=False,
                    )
                )
            if new_cloud == "opencode":
                self.console.print(
                    "[dim]ℹ Hinweis: opencode hat kein Tool-Streaming (WebFetch ist dauerhaft gesperrt).[/]\n"
                )
            return True

        self.console.print(Text(f"Unbekannter Befehl: {_safe(cmd)} (Tippen Sie /help)\n", style="red"))
        return True

    def _build_completer(self):
        from prompt_toolkit.completion import Completer, Completion

        tui_ref = self

        class _HybridCompleter(Completer):
            def get_completions(self, document, complete_event):
                text = document.text_before_cursor
                if not text.startswith("/"):
                    return
                if " " not in text:
                    for cmd_name, desc in COMMANDS.items():
                        if cmd_name.startswith(text.lower()):
                            yield Completion(cmd_name, start_position=-len(text), display_meta=desc)
                    return
                cmd_name, _, rest = text.partition(" ")
                cmd_l = cmd_name.lower()
                word = rest.lstrip()
                start = -len(word)
                if cmd_l == "/cloud":
                    parts = rest.lstrip().split(maxsplit=1)
                    # First arg: cloud agent (claude | codex | opencode | antigravity)
                    if not parts or (len(parts) == 1 and not rest.endswith(" ")):
                        w = parts[0] if parts else ""
                        for c in app.CLOUD_BINARY:
                            if c.startswith(w.lower()):
                                yield Completion(c, start_position=-len(w), display_meta="Online-KI")
                        return
                    # Second arg: model ID suggestions for the chosen cloud agent
                    chosen_cloud = parts[0].lower()
                    if chosen_cloud in app.CLOUD_BINARY:
                        m_prefix = parts[1].lstrip() if len(parts) > 1 else ""
                        m_low = m_prefix.lower()
                        models = tui_ref._cloud_models(chosen_cloud)
                        # Prefix matches first, then substring matches (e.g. "son" -> "sonnet", "claude-sonnet-5-5")
                        ordered = [m for m in models if m[0].lower().startswith(m_low)] + [
                            m for m in models if m_low and m_low in m[0].lower() and not m[0].lower().startswith(m_low)
                        ]
                        for mid, label in ordered:
                            yield Completion(mid, start_position=-len(m_prefix), display_meta=label)
                elif cmd_l == "/login":
                    for c in app.CLOUD_BINARY:
                        if c.startswith(word.lower()):
                            yield Completion(c, start_position=start, display_meta="Online-KI")
                elif cmd_l == "/privacy":
                    if "all".startswith(word.lower()):
                        yield Completion("all", start_position=start, display_meta="Ganze Sitzung")
                elif cmd_l == "/outbox":
                    if "full".startswith(word.lower()):
                        yield Completion("full", start_position=start, display_meta="Ungekürzt anzeigen")
                elif cmd_l == "/audit":
                    for opt, meta in (
                        ("turn", "Nur letzter Turn"),
                        ("15", "Letzte 15"),
                        ("50", "Letzte 50"),
                        ("clear", "Audit-Log leeren"),
                    ):
                        if opt.startswith(word.lower()):
                            yield Completion(opt, start_position=start, display_meta=meta)
                elif cmd_l == "/strict":
                    for opt, meta in (("on", "Aktivieren"), ("off", "Deaktivieren")):
                        if opt.startswith(word.lower()):
                            yield Completion(opt, start_position=start, display_meta=meta)
                elif cmd_l == "/remove":
                    for r in tui_ref.session.roots:
                        label = ui.SHOWN_NAME.get(r.name, r.name) if r.parent == Path.home().resolve() else r.name
                        if label.lower().startswith(word.lower()) or r.name.lower().startswith(word.lower()):
                            yield Completion(r.name, start_position=start, display_meta=str(r))
                elif cmd_l == "/add":
                    for p in ui.suggested_folders(tui_ref.cfg):
                        if p not in tui_ref.session.roots:
                            s = str(p)
                            if s.lower().startswith(word.lower()) or p.name.lower().startswith(word.lower()):
                                yield Completion(s, start_position=start, display_meta=ui.SHOWN_NAME.get(p.name, p.name))

        return _HybridCompleter()

    def _build_prompt_session(self):
        from prompt_toolkit import PromptSession
        from prompt_toolkit.formatted_text import HTML
        from prompt_toolkit.history import InMemoryHistory
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.styles import Style as PtStyle

        # Keep prompt history in RAM only (matching browser UI) so blocked secrets and /local PII never hit disk.
        history = InMemoryHistory()
        completer = self._build_completer()

        kb = KeyBindings()

        @kb.add("s-tab")
        def _toggle_mode(event) -> None:
            self.local_mode = not self.local_mode
            event.app.invalidate()

        @kb.add("escape", "enter")
        @kb.add("c-j")
        def _newline(event) -> None:
            event.current_buffer.insert_text("\n")

        def toolbar():
            if self.local_mode:
                mode = '<style bg="#14301F" fg="#5FD497"><b> Privat-Modus </b></style>'
                gate_dot = "<style fg='#8B8D98'>Gate: ○</style>"
            else:
                mode = '<style bg="#23232A" fg="#E5E7EB"><b> Hybrid-Modus </b></style>'
                gate_dot = "<style fg='#8B8D98'>Gate: </style><style fg='#5FD497'>●</style>"
            cloud = html.escape(_safe(self.cfg.get("cloud", "claude")))
            cloud_m = self._active_cloud_model()
            cloud_tag = f"{cloud} ({html.escape(_safe(cloud_m))})" if cloud_m else cloud
            local_m = html.escape(_safe(self.cfg.get("local_model", "")))
            remote = self._remote_local_host()
            local_tag = f"{local_m}@{html.escape(_safe(remote))}" if remote else local_m
            n_roots = len(self.session.roots)
            strict_tag = " · <style fg='#5FD497'>🔒 Strikt</style>" if self.cfg.get("strict_privacy") else ""
            return HTML(
                f" {mode}  <style fg='#8B8D98'>{cloud_tag} · {local_tag} · {n_roots} Ordner · </style>"
                f"{gate_dot}{strict_tag}"
                f"<style fg='#8B8D98'>   |   Shift+Tab: Modus · /help · Esc/Ctrl+C: Stopp</style>"
            )

        style = PtStyle.from_dict({
            "prompt": "bold",
            "prompt-local": "bold ansigreen",
            "bottom-toolbar": "bg:#18181C #D1D5DB",
        })
        return PromptSession(
            history=history,
            completer=completer,
            complete_while_typing=True,
            key_bindings=kb,
            bottom_toolbar=toolbar,
            style=style,
        )

    def _is_slash_command(self, line: str) -> bool:
        """Treat `/cmd ...` as a command, but allow prompts starting with file paths like `/Users/...`."""
        if not line.startswith("/"):
            return False
        first = line.split(maxsplit=1)[0]
        return "/" not in first[1:]

    def run(self, initial_prompt: str = "") -> None:
        prev_quiet = app.say_quiet
        app.say_quiet = True
        try:
            with self.runner:
                self.print_banner()
                if initial_prompt.strip():
                    self.console.print(Text(f"❯ {_safe(initial_prompt.strip())}", style="bold"))
                    self.run_turn(initial_prompt.strip())

                if not sys.stdin.isatty():
                    return

                # Warm live model lists in the background so `/cloud antigravity <model>` is instant.
                self._warm_cloud_models("antigravity")
                self._warm_cloud_models("opencode")
                ps = self._build_prompt_session()
                while True:
                    try:
                        line = ps.prompt(
                            lambda: [("class:prompt-local" if self.local_mode else "class:prompt", "❯ ")]
                        ).strip()
                    except KeyboardInterrupt:
                        continue
                    except EOFError:
                        break
                    if not line:
                        continue
                    if self._is_slash_command(line):
                        if not self.handle_command(line):
                            break
                        continue
                    self.run_turn(line)
        finally:
            app.say_quiet = prev_quiet


def run_tui(
    cfg: dict,
    session,
    gate,
    mcp_url: str,
    workdir: str,
    *,
    initial_prompt: str = "",
    initial_local: bool = False,
) -> None:
    TuiApp(cfg, session, gate, mcp_url, workdir, initial_local=initial_local).run(initial_prompt=initial_prompt)
