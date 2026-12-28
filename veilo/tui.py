"""Interactive Claude-Code-style terminal UI for veilo (`veilo --tui`).

Runs in the normal terminal scrollback using Rich + prompt_toolkit, sharing SessionRunner with veilo/ui.py.
Supports German (de), English (en), French (fr) and Italian (it) via `language` in config.toml, `--lang`,
or `/lang de|en|fr|it`; all user-facing text comes from veilo/i18n.py.
"""
from __future__ import annotations

import html
import json
import os
import queue
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import termios
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from rich import box
from rich.console import Console, ConsoleOptions, Group, RenderResult
from rich.live import Live
from rich.markdown import Markdown
from rich.markup import escape as markup_escape
from rich.panel import Panel
from rich.segment import Segment
from rich.style import Style
from rich.table import Table
from rich.text import Text

from . import app, core, history, i18n, ui, version
from .runner import MARK_END, MARK_START, SessionRunner, parse_marked

MARK_STYLE = Style(color="#FFF3A1", bgcolor="#3A3410", bold=True)
TOKEN_STYLE = Style(color="#FFF3A1", bgcolor="#3A3410", bold=True)
# Green and orange per terminal background, each at least 4.5:1 on the usual ones (a single green cannot do that on
# both). None: the terminal did not say; these reach 4.5:1 on pure white and pure black. Set by set_palette().
PALETTES = {"light": ("#0B6B43", "#9A4F00"), "dark": ("#5FD497", "#F0A848"), None: ("#0E874A", "#B45F06")}
SAFE, WARN = PALETTES[None]
EXTRA_STYLE = Style(color=WARN, bold=True, underline=True)  # a passage the user replaces as well (review_outgoing)
REVIEW_SHOWN = 3000  # characters of a text under review shown at first; "v" shows all

_MD_LINK_URL_RE = re.compile(r"(\]\()((?:[^\s)\ue000]|\ue000[^\ue001]*\ue001)+)(\))")
_BARE_URL_RE = re.compile(r"https?://(?:[^\s)\ue000]|\ue000[^\ue001]*\ue001)+")
# CommonMark `](<url with spaces>)` and `[ref]: <url with spaces>`: the two patterns above stop at the space
_ANGLE_URL_RE = re.compile(r"((?:\]\(|^ {0,3}\[[^\]\n]+\]:)\s*<)((?:[^>\n\ue000]|\ue000[^\ue001]*\ue001)*)", re.M)
_TOKEN_RE = re.compile(r"\[[A-Z]+_\d+\]")

# a restore marker in a link target, raw or as the Markdown parser percent-encodes it
_MARK_IN_LINK_RE = re.compile(r"[\ue000-\ue002]|%EE%80%8[0-2]", re.I)


def _unlink(style):
    """Drop the terminal hyperlink (OSC 8) from a style whose target carries a restored private value."""
    return style.update_link(None) if style and style.link and _MARK_IN_LINK_RE.search(style.link) else style


# "always replace this term" answers: ja / yes / oui / sì (the prompt shows [j/N], [y/N], [o/N] or [s/N])
_YES = ("j", "ja", "y", "yes", "o", "oui", "s", "si", "sì")

COMMANDS = i18n.COMMANDS["de"]  # the command names; /help and completion show i18n.COMMANDS[current language]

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
        ("o4-mini", "Fast Reasoning"),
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
        self.typed = bytearray()  # keys other than Esc pressed meanwhile: the next prompt starts with them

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
            while True:
                r, _, _ = select.select([self._fd], [], [], 0)
                if not r:
                    return False
                ch = os.read(self._fd, 1)
                if not ch:
                    return False
                if ch != b"\x1b":
                    self.typed += ch
                    continue
                # Distinguish bare Esc from arrow/escape sequences (CSI bytes follow immediately within ~20ms).
                r2, _, _ = select.select([self._fd], [], [], 0.025)
                if r2:
                    b1 = os.read(self._fd, 1)
                    if b1 == b"[":  # CSI sequence: terminates at final byte 0x40..0x7E
                        for _ in range(16):
                            r3, _, _ = select.select([self._fd], [], [], 0.01)
                            if not r3:
                                break
                            bx = os.read(self._fd, 1)
                            if not bx or 0x40 <= bx[0] <= 0x7E:
                                break
                    elif b1 == b"O":  # SS3 sequence (e.g. F1-F4 / application arrows): 1 more byte
                        r3, _, _ = select.select([self._fd], [], [], 0.01)
                        if r3:
                            os.read(self._fd, 1)
                    continue
                return True
        except OSError:
            return False

    def suspend(self) -> None:
        """Back to normal line input (echo, Enter), e.g. for a question to the user during a turn."""
        self.__exit__()

    def resume(self) -> None:
        self.__enter__()

    def __exit__(self, *_exc) -> None:
        if self._fd is not None and self._old is not None:
            try:
                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old)
            except (OSError, termios.error):
                pass
        self._fd, self._old = None, None


def _typeahead(raw: bytes) -> str:
    """Text typed during a turn, as a prompt default: backspace applied, other control keys (Enter too) dropped."""
    out: list[str] = []
    for ch in raw.decode("utf-8", errors="ignore"):
        if ch in "\x7f\x08":
            del out[-1:]
        elif ch.isprintable():
            out.append(ch)
    return "".join(out)


def _luminance(rgb: tuple[float, float, float]) -> float:
    """WCAG relative luminance of channels from 0 to 1."""
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: float, b: float) -> float:
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


_BG_REPLY_RE = re.compile(rb"\x1b\]11;rgba?:([0-9a-fA-F]{1,4})/([0-9a-fA-F]{1,4})/([0-9a-fA-F]{1,4})[^\x07\x1b]*(?:\x07|\x1b\\)")
_DA_REPLY_RE = re.compile(rb"\x1b\[\?[0-9;]*c")


def _ask_background(timeout: float = 0.5) -> tuple[tuple[float, float, float] | None, bytes]:
    """The terminal's background colour (OSC 11), or None, and whatever the user typed meanwhile.
    Every terminal answers the second question (device attributes), also one that ignores the first: no long wait."""
    try:
        fd, out = sys.stdin.fileno(), sys.stdout.fileno()
        if not (os.isatty(fd) and os.isatty(out)) or os.environ.get("TERM", "dumb") == "dumb":
            return None, b""
        old = termios.tcgetattr(fd)
    except (OSError, ValueError, termios.error, AttributeError):
        return None, b""
    got = b""
    try:
        new = termios.tcgetattr(fd)
        new[3] &= ~(termios.ICANON | termios.ECHO)
        termios.tcsetattr(fd, termios.TCSANOW, new)
        os.write(out, b"\x1b]11;?\x1b\\\x1b[c")
        end = time.monotonic() + timeout
        while not _DA_REPLY_RE.search(got) and (left := end - time.monotonic()) > 0:
            if select.select([fd], [], [], left)[0]:
                part = os.read(fd, 1024)
                if not part:
                    break
                got += part
    except (OSError, termios.error):
        pass
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSANOW, old)
        except (OSError, termios.error):
            pass
    m = _BG_REPLY_RE.search(got)
    rgb = tuple(int(c, 16) / (16 ** len(c) - 1) for c in m.groups()) if m else None
    return rgb, _DA_REPLY_RE.sub(b"", _BG_REPLY_RE.sub(b"", got))


def _palette_for(rgb: tuple[float, float, float] | None) -> str | None:
    """"light" or "dark", whichever reads better on this background; without an answer, what COLORFGBG says."""
    if rgb is None:
        last = os.environ.get("COLORFGBG", "").rsplit(";", 1)[-1]
        return ("light" if int(last) in (7, 15) else "dark") if last.isdigit() and int(last) < 16 else None
    ground = _luminance(rgb)

    def worst(name: str) -> float:
        return min(_contrast(ground, _luminance(tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))) for c in PALETTES[name])

    return max(("light", "dark"), key=worst)


def set_palette(name: str | None) -> None:
    """Use these greens and oranges from now on, also in the markup of the i18n strings."""
    global SAFE, WARN, EXTRA_STYLE
    SAFE, WARN = PALETTES[name]
    EXTRA_STYLE = Style(color=WARN, bold=True, underline=True)
    i18n.PALETTE.update({"#0B6B43": SAFE, "#B45F06": WARN})


set_palette(None)


def _version() -> str:
    return version()


def _safe(text: object) -> str:
    """Strip ANSI/CSI/OSC/C1 escape sequences so untrusted data cannot manipulate the terminal."""
    return core.sanitize_terminal(str(text))


def _esc(text: object) -> str:
    """Escape Rich markup AND strip terminal escape sequences."""
    return markup_escape(_safe(text))


def _token_category(tok: str, lang: str = "de") -> str:
    prefix = tok.strip("[]").rsplit("_", 1)[0]
    table = i18n.TOKEN_KIND.get(i18n.normalize_lang(lang), i18n.TOKEN_KIND["de"])
    return table.get(prefix) or i18n.tr(lang, "token_private_value")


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
    out = _ANGLE_URL_RE.sub(lambda m: m.group(1) + _strip_to_token(m.group(2)), out)
    return out


class MarkedMarkdown:
    """Rich Markdown renderable that highlights locally-restored private values (\ue000tok\ue002val\ue001),
    strips terminal escape sequences, and keeps placeholders intact inside external URLs."""

    def __init__(self, raw_marked: str, hyperlinks: bool = True) -> None:
        self.raw_marked = raw_marked
        self.hyperlinks = hyperlinks  # False for text without markers: its URLs may carry real values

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
        md = Markdown(self._encode(), hyperlinks=self.hyperlinks)
        in_mark = False
        for seg in console.render(md, options):
            text, style, control = seg
            # The regex pass in _encode covers the usual link forms; this is the exact rule for all others
            # (balanced or escaped parens, autolinks, other schemes, titles): such a link is not clickable.
            style = _unlink(style)
            if control or (MARK_START not in text and MARK_END not in text):
                if in_mark and not control:
                    yield Segment(text, (style + MARK_STYLE) if style else MARK_STYLE)
                else:
                    yield Segment(text, style, control)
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


class _Tail:
    """The last screenful of a renderable: a streaming answer longer than the terminal shows its newest lines."""

    def __init__(self, renderable) -> None:
        self.renderable = renderable

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        lines = console.render_lines(self.renderable, options, pad=False)
        for line in lines[-max(1, console.size.height - 2):]:
            yield from line
            yield Segment.line()


def _short_host(url: str) -> str:
    try:
        host = urlparse(url).hostname
    except ValueError:  # "http://[x" from a web search event: show it as text, never end the TUI
        host = None
    return _safe(host or url)


def _format_tool_header(name: str, raw_args: dict, shown: dict, lang: str = "de") -> Text:
    t = Text()
    if name == "mcp__veilo__read_file":
        t.append("● ", style=SAFE)
        t.append(i18n.tr(lang, "tool_read_file"), style="bold")
        t.append(f" ({_safe(shown.get('path') or raw_args.get('path', ''))})", style="dim")
    elif name == "mcp__veilo__list_files":
        t.append("● ", style=SAFE)
        t.append(i18n.tr(lang, "tool_list_files"), style="bold")
        pat = _safe(shown.get("pattern") or raw_args.get("pattern") or "**/*")
        t.append(f" ({pat})", style="dim")
    elif name == "mcp__veilo__ask_local":
        t.append("● ", style=SAFE)
        t.append(i18n.tr(lang, "tool_ask_local"), style="bold")
        task = _safe(shown.get("task") or raw_args.get("task") or "").strip()
        if len(task) > 90:
            task = task[:89] + "…"
        t.append(f' ("{task}")', style="dim")
    elif name == "WebSearch":
        t.append("● ", style="dim")
        t.append(i18n.tr(lang, "tool_websearch"), style="bold")
        t.append(f' ("{_safe(raw_args.get("query", ""))}")', style="dim")
    elif name == "WebFetch":
        t.append("● ", style="dim")
        t.append(i18n.tr(lang, "tool_webfetch"), style="bold")
        t.append(f" ({_safe(raw_args.get('url', ''))})", style="dim")
    else:
        t.append("● ", style="dim")
        t.append(_safe(name), style="bold")
    return t


def _format_log_line(msg: str, lang: str = "de", remote_host: str | None = None, reached: bool = False) -> Text | None:
    clean = _safe(msg)
    if clean.endswith(" arbeitet …"):
        return None  # spinner covers this
    t = Text("  ⎿  ", style="dim")
    if clean.startswith("bleibt lokal"):
        rest = clean.removeprefix("bleibt lokal").strip()
        is_blocklist = "(Sperrliste):" in rest
        rest = i18n.log_terms(rest, lang)
        if remote_host and not is_blocklist:
            badge = i18n.tr(lang, "badge_not_to_cloud")
            host_note = f" → {remote_host.split('.')[0]}"
            t.append(badge, style="bold #FFE84D on #3A3410")
            t.append(f" {rest}{host_note}", style="dim")
        else:
            t.append(i18n.tr(lang, "badge_stays_local"), style="bold #5FD497 on #14301F")
            t.append(f" {rest}", style="dim")
        return t
    if clean.startswith("an Cloud, ungeprüft"):
        rest = clean.removeprefix("an Cloud, ungeprüft").strip()
        t.append(i18n.tr(lang, "badge_unchecked"), style="bold #FF9478 on #3A1A12")
        t.append(f" {rest}", style="dim")
        return t
    if clean.startswith("an Cloud:"):
        rest = clean.removeprefix("an Cloud:").strip()
        t.append(i18n.tr(lang, "badge_to_cloud"), style="bold #FFE84D on #3A3410")
        t.append(f" {rest}", style="dim")
        return t
    if clean.startswith("lokales Ergebnis zurückgehalten"):
        t.append(i18n.tr(lang, "badge_withheld"), style="bold #FF9478 on #3A1A12")
        t.append(f" {i18n.server_message(clean, lang)}", style="dim")
        return t
    if m := re.match(r"lokales Ergebnis an Cloud \((\d+) Stellen ersetzt\)", clean):
        n = int(m.group(1))
        label = i18n.tr(lang, "badge_redacted_1") if n == 1 else i18n.tr(lang, "badge_redacted_n", n=n)
        t.append(label, style="bold #FFE84D on #3A3410")
        t.append(i18n.tr(lang, "log_redacted_sent"), style="dim")
        return t
    if clean.startswith("Webseiten-Abruf für dieses Gespräch gesperrt"):
        t.append(i18n.tr(lang, "log_webfetch_locked"), style="dim")
        return t
    if clean.startswith(("Nur lokal: nur das lokale Modell", "Privat-Modus:")):
        if remote_host:
            t.append(i18n.tr(lang, "badge_private"), style="bold #FFE84D on #3A3410")
            desc = i18n.tr(lang, "log_private_remote", host=remote_host)
            t.append(desc, style="dim")
        else:
            t.append(i18n.tr(lang, "badge_private"), style="bold #5FD497 on #14301F")
            t.append(i18n.tr(lang, "log_private_desc"), style="dim")
        return t
    if clean.startswith("lokales Modell unterstützt keine Bilder"):
        badge = i18n.tr(lang, "badge_vision")
        msg_txt = i18n.tr(lang, "log_no_vision")
        t.append(badge, style="bold #FFE84D on #3A3410")
        t.append(f" {msg_txt}", style="dim")
        return t
    if clean.startswith("lokales Modell "):
        txt = i18n.log_terms(clean, lang)
        if remote_host:
            txt += i18n.tr(lang, "log_on_host", host=remote_host.split(".")[0])
        t.append(txt, style="dim")
        return t
    if clean.startswith("Hinweis:"):
        rest = i18n.server_message(clean.removeprefix("Hinweis:").strip(), lang)
        badge = i18n.tr(lang, "badge_note")
        t.append(badge, style="bold #FFE84D on #3A3410")
        t.append(f" {rest}", style="dim")
        return t
    if "local model not reachable" in clean:
        t.append(i18n.tr(lang, "badge_local_offline"), style="bold #FF9478 on #3A1A12")
        if "eingebaute Modell" in clean:
            detail = i18n.server_message(clean, lang).split(":", 1)[-1].strip()
            t.append(f" {detail}", style="dim")
        else:
            t.append(i18n.tr(lang, "log_local_offline_partial", host=remote_host) if remote_host and reached
                     else i18n.tr(lang, "log_local_offline_desc"), style="dim")
        return t
    if clean.startswith("Tool-Fehler"):
        t.append(i18n.server_message(clean, lang), style="red")
        return t
    t.append(i18n.server_message(clean, lang), style="dim")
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
        self.runner.review_ui = True  # run_turn answers "review" events (review_outgoing)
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
        self._model_retry_at: dict[str, float] = {}  # after a failed CLI call: not before this time
        self._history_cache: tuple[float, list[dict]] = (0.0, [])
        self._reviews_answered: set[str] = set()  # review ids the user already answered here

    @property
    def lang(self) -> str:
        return i18n.normalize_lang(self.cfg.get("language"))

    def t(self, key: str, **kwargs) -> str:
        return i18n.tr(self.lang, key, **kwargs)

    def _folder_label(self, p: Path) -> str:
        names = i18n.FOLDER_NAMES.get(self.lang, i18n.FOLDER_NAMES["de"])
        return names.get(p.name, p.name) if p.parent == Path.home().resolve() else p.name

    def _cloud_models(self, cloud: str) -> list[tuple[str, str]]:
        """Return model (id, label) suggestions for `cloud`, combining live cached CLI models & curated defaults."""
        items: list[tuple[str, str]] = []
        seen: set[str] = set()
        if cloud in ("antigravity", "opencode") and cloud not in self._model_cache and cloud not in self._model_fetching \
                and time.monotonic() >= self._model_retry_at.get(cloud, 0.0):
            self._warm_cloud_models(cloud)
        if cloud == self.cfg.get("cloud"):
            active = self._active_cloud_model()
            if active:
                items.append((active, self.t("model_active")))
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
                r = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=8,
                    stdin=subprocess.DEVNULL, cwd=tempfile.gettempdir(), env=app._clean_env(),
                )
                if r.returncode == 0:
                    self._model_cache[cloud] = _parse_cli_models(cloud, r.stdout)
                else:  # e.g. not logged in yet: ask again later, not on every keystroke
                    self._model_retry_at[cloud] = time.monotonic() + 60
            except (OSError, subprocess.TimeoutExpired):
                self._model_retry_at[cloud] = time.monotonic() + 60
            finally:
                self._model_fetching.discard(cloud)

        threading.Thread(target=_fetch, daemon=True).start()

    def _active_cloud_model(self) -> str:
        return str(self.cfg.get("cloud_model") or self.detected_cloud_model or "").strip()

    def _remote_local_host(self) -> str | None:
        return core.remote_host(str(self.cfg.get("local_url", "http://localhost:1234/v1")))

    def print_banner(self) -> None:
        files = self.session._files("**/*") if hasattr(self.session, "_files") else []
        folder_names = ", ".join(self._folder_label(r) for r in self.session.roots) or self.t("none_paren")
        n_files = len(files)
        count_key = "files_count_cap" if n_files >= 500 else "files_count_one" if n_files == 1 else "files_count"
        count_txt = self.t(count_key, n=n_files)
        cloud = _esc(self.cfg.get("cloud", "claude"))
        cloud_m = self._active_cloud_model()
        cloud_desc = f"[bold]{cloud}[/] [dim]({_esc(cloud_m)})[/]" if cloud_m else f"[bold]{cloud}[/]"
        local_model = _esc((self.cfg.get("local_label") or self.cfg.get("local_model", "")))
        remote = self._remote_local_host()
        if remote:
            local_desc = f"[bold {WARN}]{local_model}[/] [dim]({_esc(self.t('local_remote', host=remote))})[/]"
        else:
            local_desc = f"[bold {SAFE}]{local_model}[/] [dim]({self.t('local_mac')})[/]"
        mode_tag = f"[bold {SAFE}]{self.t('mode_private')}[/]" if self.local_mode else f"[bold]{self.t('mode_hybrid')}[/]"
        gate_txt = f"[{SAFE}]{self.t('gate_active')}[/]" if not self.local_mode else f"[dim]{self.t('gate_inactive')}[/]"

        lines = [
            f"[bold]◈ Veilo[/]  [dim]v{_esc(_version())}[/]   Cloud: {cloud_desc}  ·  {self.t('banner_local')} {local_desc}",
            f"[dim]{self.t('banner_folders')}[/] [bold]{_esc(folder_names)}[/] [dim]({count_txt})[/]  ·  "
            f"[dim]Privacy Gate:[/] {gate_txt}  ·  {mode_tag}",
        ]
        if self.cfg.get("upload_anyway"):
            lines.append(f"[red]{self.t('banner_upload_anyway', n=len(self.cfg['upload_anyway']))}[/]")
        if self.cfg.get("always_local"):
            lines.append(f"[dim]{self.t('banner_always_local', n=len(self.cfg['always_local']))}[/]")
        if self.cfg.get("strict_privacy"):
            lines.append(f"[{SAFE}]{self.t('banner_strict')}[/]")
        if self.cfg.get("review_outgoing"):
            lines.append(f"[{SAFE}]{_esc(self.t('banner_review'))}[/]")
        if not self.local_mode and not shutil.which(app.CLOUD_BINARY.get(str(self.cfg.get("cloud", "")), "")):
            lines.append(f"[bold {WARN}]⚠ {self.t('not_installed', bin=_esc(app.CLOUD_BINARY.get(str(self.cfg.get('cloud', '')), cloud))).strip()} /cloud · /local[/]")
        elif not self.local_mode:
            auth_ok, _ = app.cloud_auth_status(str(self.cfg.get("cloud", "")))
            if auth_ok is False:
                lines.append(f"[bold {WARN}]{self.t('banner_not_logged_in', cloud=cloud)}[/]")
        home = Path.home().resolve()
        if any(core._path_is_under(home, r) and core._path_is_under(r, home) for r in self.session.roots):
            lines.append(f"[{WARN}]{self.t('banner_home_warn')}[/]")
        if self.cfg.get("cloud") == "opencode":
            lines.append(f"[dim]{self.t('banner_opencode_note')}[/]")
        elif self.cfg.get("cloud") == "codex":
            lines.append(f"[dim]{self.t('banner_codex_note')}[/]")
        if self.cfg.get("save_history", False):
            lines.append(f"[dim]{self.t('banner_history')}[/]")

        body = Text.from_markup("\n".join(lines))
        self.console.print(Panel(body, box=box.ROUNDED, border_style="dim", padding=(0, 2), expand=False))
        self.console.print(f"[dim]{self.t('banner_hint')}[/]\n")

    def _print_local_panel(self, ev: dict) -> None:
        text = _safe(ev.get("text") or "").strip()
        if not text:
            return
        model = _esc(ev.get("model") or self.cfg.get("local_model", "local"))
        files = [_safe(f) for f in (ev.get("files") or [])]
        withheld = bool(ev.get("withheld"))
        tokens = [_safe(t) for t in (ev.get("tokens") or [])]
        replaced = int(ev.get("replaced") or 0)
        remote = self._remote_local_host()

        if remote:
            title = self.t("local_panel_remote_title", model=model, host=_esc(remote))
        else:
            title = self.t("local_panel_mac_title", model=model)

        if withheld:
            subtitle = self.t("local_panel_withheld")
            border = "red"
        elif tokens:
            shown_toks = ", ".join(tokens[:8]) + (" …" if len(tokens) > 8 else "")
            subtitle = self.t("local_panel_redacted", n=replaced, toks=_esc(shown_toks))
            border = SAFE if not remote else WARN
        else:
            subtitle = self.t("local_panel_checked", n=replaced)
            border = SAFE if not remote else WARN

        body = Text()
        if files:
            body.append(self.t("local_panel_files", files=", ".join(files)), style="dim")
        body.append(text)
        self.console.print(
            Panel(body, title=title, title_align="left", subtitle=subtitle, subtitle_align="left",
                  box=box.ROUNDED, border_style=border, padding=(0, 1))
        )

    def _ask(self, prompt: str) -> str:
        """One line from the user (a method, so tests can answer for them)."""
        # run_turn only notes Ctrl+C in a flag, which nothing reads while this waits for a line: interrupt it here
        on_main = threading.current_thread() is threading.main_thread()  # only the main thread may set it
        prev = signal.signal(signal.SIGINT, signal.default_int_handler) if on_main else None
        try:
            return self.console.input(prompt)
        except KeyboardInterrupt:
            self.console.print()  # the terminal shows ^C: go on in a new line
            raise
        finally:
            if on_main:
                signal.signal(signal.SIGINT, prev)

    @staticmethod
    def _extra_rx(term: str) -> re.Pattern:
        # the same rule as Session._mark_extra: any whitespace between the words, any case
        return re.compile(r"\s+".join(map(re.escape, term.split())), re.IGNORECASE)

    def _review_body(self, text: str, extra: dict[str, bool], full: bool) -> Text:
        """The text as the cloud would get it: placeholders highlighted, passages the user adds underlined."""
        shown = text if full else text[:REVIEW_SHOWN]
        body = _highlight_tokens(shown)
        for term in extra:
            body.highlight_regex(self._extra_rx(term), EXTRA_STYLE)
        if len(text) > len(shown):
            body.append("\n")
            body.append_text(Text.from_markup(self.t("review_more", n=len(text) - len(shown)), style="dim"))
        return body

    def _handle_review(self, ev: dict) -> bool:
        """review_outgoing: show a text before it goes to the cloud; the user sends it, replaces more, or keeps it back.
        True when Ctrl+C asked to stop the whole turn (the text is kept back then too)."""
        rid, text = str(ev.get("id") or ""), _safe(ev.get("text") or "")
        label = _safe(ev.get("label") or "")
        label = i18n.review_label(label, self.lang)
        values = ev.get("values") or {}
        extra: dict[str, bool] = {}  # term -> also into private_terms
        full, action, stop_asking, stop_turn = False, "withhold", False, False
        while True:
            parts: list = [Text(self.t("review_sub", label=label, chars=len(text), n=ev.get("replaced") or 0), style="dim"),
                           Text(""), self._review_body(text, extra, full), Text("")]
            if values:
                vals = Text(f"{self.t('review_values')}: ", style="dim")
                for i, (tok, val) in enumerate(values.items()):
                    vals.append(("  " if i else "") + tok, style=TOKEN_STYLE)
                    vals.append(f" = {_safe(val)}")
                parts.append(vals)
            if extra:
                ex = Text(f"{self.t('review_extra')}: ", style="dim")
                for i, (term, always) in enumerate(extra.items()):
                    ex.append(("  " if i else "") + term, style=EXTRA_STYLE)
                    if always:
                        ex.append(f" ({self.t('review_always')})", style="dim")
                parts.append(ex)
            parts.append(Text(self.t("review_legend"), style="dim"))
            self.console.print(Panel(Group(*parts), title=f"[bold]{_esc(self.t('review_title'))}[/]",
                                     border_style=WARN, box=box.ROUNDED, expand=True))
            while True:
                try:
                    choice = self._ask(self.t("review_prompt")).strip().lower()
                except (EOFError, KeyboardInterrupt) as exc:
                    choice = "n"  # no clear yes: it stays here
                    stop_turn = isinstance(exc, KeyboardInterrupt)
                if choice in ("s", "a", "n", "e", "v"):
                    break
                self.console.print(self.t("review_choose"))
            if choice == "v":
                full = True
                continue
            if choice == "e":
                try:
                    term = " ".join(self._ask(self.t("review_ask_term")).split())[:200]
                except (EOFError, KeyboardInterrupt):
                    term = ""
                if not term:
                    continue
                matches = list(self._extra_rx(term).finditer(text))
                if not matches:
                    self.console.print(self.t("review_not_found", term=_esc(term)))
                    continue
                # a placeholder is already replaced: a passage that touches one cannot be replaced again
                tokens = [(m.start(), m.end()) for m in _TOKEN_RE.finditer(text)]
                if all(any(a < m.end() and m.start() < b for a, b in tokens) for m in matches):
                    self.console.print(self.t("review_is_token"))
                    continue
                always = False
                if len(re.sub(r"[\W_]", "", term)) >= 4:  # the private terms list needs 4 letters or digits
                    try:
                        always = self._ask(self.t("review_ask_always")).strip().lower() in _YES
                    except (EOFError, KeyboardInterrupt):
                        always = False
                extra[term] = always
                continue
            action, stop_asking = ("send", choice == "a") if choice in ("s", "a") else ("withhold", False)
            break
        always_terms = [t for t, a in extra.items() if a]
        if action == "send" and always_terms:
            try:
                ui.apply_settings(self.cfg, {"private_terms": [*(self.cfg.get("private_terms") or []), *always_terms]})
                self.console.print(self.t("review_terms_saved", terms=_esc(", ".join(always_terms))))
            except (ValueError, OSError) as exc:
                self.console.print(Text(f"{self.t('error_title')}: {_safe(exc)}", style="red"))
        self._reviews_answered.add(rid)
        ok = self.runner.answer_review(rid, {"action": action, "extra": list(extra) if action == "send" else [],
                                             "stop_asking": stop_asking})
        if not ok:
            self.console.print(self.t("review_closed", label=_esc(label)))
        elif action == "send":
            self.console.print(self.t("review_sent_extra", k=len(extra), label=_esc(label)) if extra
                               else self.t("review_sent", label=_esc(label)))
        else:
            self.console.print(self.t("review_withheld", label=_esc(label)))
        return stop_turn

    def run_turn(self, prompt: str) -> None:
        """Execute one turn via SessionRunner and stream tools, local AI, privacy and cloud answer."""
        q = self.runner.start_turn(prompt, self.conv_id, local=self.local_mode)
        if q is None:
            self.console.print(f"[red]{self.t('busy_err')}[/]")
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
        reached = False  # the local model's server got something this turn
        status_active = False

        cloud_name = _esc(self.cfg.get("cloud", "cloud"))
        status = self.console.status(
            f"[dim]{self.t('working_local') if self.local_mode else self.t('working_cloud', cloud=cloud_name)}[/]",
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
            nonlocal live, segment_text
            if live is not None:
                live.stop()
                live = None
            if segment_text:
                self.console.print(MarkedMarkdown(segment_text, hyperlinks=not is_local_only))
                segment_text = ""

        resume_status()
        esc: _EscWatcher | None = None
        # Ctrl-C while the turn runs only sets a flag, read below between waits. As a KeyboardInterrupt it could land
        # inside queue.get while that holds its lock, and Python then also raises "RuntimeError: release unlocked lock",
        # which ended the TUI instead of the turn.
        ctrl_c = threading.Event()
        own_sigint = threading.current_thread() is threading.main_thread()  # only the main thread may set it
        prev_sigint = signal.signal(signal.SIGINT, lambda *_: ctrl_c.set()) if own_sigint else None
        try:
            with _EscWatcher() as esc:
                while True:
                    try:
                        if ctrl_c.is_set():
                            ctrl_c.clear()
                            raise KeyboardInterrupt
                        if esc.pressed_esc():
                            if not stopped:
                                stopped = True
                                self.runner.stop()
                                pause_status()
                                flush_live()
                                self.console.print(f"  [dim]⎿  {self.t('cancel_esc')}[/]")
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
                            self.console.print(f"  [dim]⎿  {self.t('cancel_ctrlc')}[/]")
                            continue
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
                                where = self.t("on_host", host=_esc(remote)) if remote else ""
                                self.console.print(
                                    f"[bold {SAFE}]{self.t('local_ai_header')}[/] "
                                    f"[dim]({_esc((self.cfg.get('local_label') or self.cfg.get('local_model', '')))}{where})[/]"
                                )
                            else:
                                active_m = self._active_cloud_model()
                                m_tag = f" [dim]({_esc(active_m)})[/]" if active_m else ""
                                self.console.print(f"[bold]◆ {_esc(str(self.cfg.get('cloud', 'cloud')).capitalize())}[/]{m_tag}")
                        if live is None:
                            live = Live(
                                _Tail(MarkedMarkdown(segment_text, hyperlinks=not is_local_only)),
                                console=self.console,
                                refresh_per_second=12,
                                transient=True,
                            )
                            live.start()
                        else:
                            live.update(_Tail(MarkedMarkdown(segment_text, hyperlinks=not is_local_only)))

                    elif kind == "tool":
                        pause_status()
                        flush_live()
                        name = str(ev.get("name") or "")
                        if name == "WebSearchResult":
                            urls = ev.get("input", {}).get("urls") or []
                            if urls:
                                hosts = ", ".join(dict.fromkeys(_short_host(u) for u in urls))
                                self.console.print(Text(f"  ⎿  {self.t('sources_found', n=len(urls), hosts=hosts)}", style="dim"))
                        else:
                            self.console.print(_format_tool_header(name, ev.get("input") or {}, ev.get("shown") or {}, lang=self.lang))
                        if name == "mcp__veilo__ask_local":
                            resume_status(self.t("working_local_named", model=(self.cfg.get("local_label") or self.cfg.get("local_model", ""))))
                        else:
                            resume_status(self.t("working_cloud", cloud=self.cfg.get("cloud", "cloud")))

                    elif kind == "local_output":
                        pause_status()
                        flush_live()
                        self._print_local_panel(ev)
                        c = self.cfg.get("cloud", "cloud")
                        if ev.get("withheld"):
                            resume_status(self.t("working_withheld", cloud=c))
                        else:
                            resume_status(self.t("working_redacted", cloud=c))

                    elif kind == "log":
                        raw_msg = str(ev.get("msg") or "")
                        if raw_msg.startswith("an Cloud, ungeprüft"):
                            had_unchecked = True
                        line = _format_log_line(raw_msg, lang=self.lang, remote_host=self._remote_local_host(), reached=reached)
                        if line is not None:
                            pause_status()
                            flush_live()
                            self.console.print(line)
                            resume_status()

                    elif kind == "reached":
                        reached = True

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
                        self.console.print(f"  [dim]⎿  {self.t('aborted')}[/]")

                    elif kind == "error":
                        had_error = True
                        pause_status()
                        flush_live()
                        msg = _safe(ev.get("msg") or self.t("error_title"))
                        if ev.get("auth_required"):
                            cloud_err = _esc(ev.get("cloud") or self.cfg.get("cloud", "cloud"))
                            login_cmd = _safe(ev.get("login_cmd") or "")
                            body = Text()
                            body.append(self.t("auth_body_1", cloud=cloud_err))
                            body.append(self.t("auth_body_2"), style="dim")
                            body.append("/login", style="bold")
                            body.append(self.t("auth_body_3", cmd=login_cmd), style="dim")
                            body.append("/local", style="bold")
                            body.append(self.t("auth_body_4"), style="dim")
                            self.console.print(
                                Panel(body, title=f"[bold {WARN}]{self.t('auth_title', cloud=cloud_err)}[/]",
                                      border_style=WARN, box=box.ROUNDED, expand=False)
                            )
                        else:
                            offline = "local model not reachable" in msg
                            msg = i18n.server_message(msg, self.lang)
                            if offline:
                                remote = self._remote_local_host()
                                msg = (self.t("local_offline_partial", host=remote, msg=msg) if remote and reached
                                       else self.t("local_offline_panel", msg=msg))
                            elif ev.get("quota"):
                                msg = self.t("quota_hint") + "\n\n" + msg
                            self.console.print(
                                Panel(Text(msg), title=f"[bold red]{self.t('error_title')}[/]",
                                      border_style="red", box=box.ROUNDED, expand=False)
                            )

                    elif kind == "review":
                        pause_status()
                        flush_live()
                        esc.suspend()  # the user types an answer: echo and Enter as usual
                        try:
                            if self._handle_review(ev):
                                ctrl_c.set()  # like Ctrl+C at any other moment of the turn
                        finally:
                            esc.resume()
                        resume_status()

                    elif kind == "review_done":
                        if ev.get("id") not in self._reviews_answered:
                            pause_status()
                            flush_live()
                            self.console.print(self.t("review_timeout"))
                            resume_status()

                    elif kind == "withheld":
                        pause_status()
                        flush_live()
                        self.console.print(self.t("withheld_question"))

                    elif kind == "privacy":
                        self.last_privacy = ev.get("items") or []

                    elif kind == "outbox":
                        self.last_outbox = ev.get("items") or []

                    elif kind == "audit":
                        self.last_audit = ev.get("entries") or []
        finally:
            if own_sigint:
                signal.signal(signal.SIGINT, prev_sigint if prev_sigint is not None else signal.default_int_handler)
            pause_status()
            flush_live()
            self.typeahead = _typeahead(bytes(esc.typed)) if esc is not None else ""

        self._print_turn_footer(is_local_only, had_error=had_error, was_stopped=stopped, had_unchecked=had_unchecked, reached=reached)

    def _print_turn_footer(
        self,
        is_local_only: bool,
        *,
        had_error: bool = False,
        was_stopped: bool = False,
        had_unchecked: bool = False,
        reached: bool = True,
    ) -> None:
        self.console.print()
        remote = self._remote_local_host()
        if is_local_only and remote and (had_error or was_stopped) and not reached:
            self.console.print(f"[dim]{self.t('footer_label')} {self.t('footer_not_sent')}[/]\n")
            return
        if is_local_only:
            if remote:
                self.console.print(
                    f"[dim]{self.t('footer_label')}[/] [{WARN}]{self.t('footer_private_remote', host=_esc(remote))}[/]\n"
                )
            else:
                self.console.print(f"[dim]{self.t('footer_label')}[/] [{SAFE}]{self.t('footer_private_mac')}[/]\n")
            return
        if had_error and not self.last_outbox:
            self.console.print(f"[dim]{self.t('footer_label')} {self.t('footer_not_sent')}[/]\n")
            return

        sent_items = [item for item in self.last_privacy if len(item) >= 4 and item[3]]
        local_only_items = [item for item in self.last_privacy if len(item) >= 4 and not item[3]]
        n_sent = len(sent_items)
        n_local = len(local_only_items)
        n_out = len(self.last_outbox)

        parts = [f"[dim]{self.t('footer_label')}[/]"]
        if had_unchecked:
            parts.append(f"[bold red]{self.t('footer_unchecked')}[/]")
        elif n_sent:
            lbl = self.t("footer_redacted_1") if n_sent == 1 else self.t("footer_redacted_n", n=n_sent)
            parts.append(f"[{WARN}]{lbl}[/] [dim]{self.t('footer_yellow_hint')}[/]")
        else:
            parts.append(f"[dim]{self.t('footer_zero_redacted')}[/]")
        if n_local:
            parts.append(f"[dim]{self.t('footer_local_only', n=n_local)}[/]")
        if n_out:
            tr_lbl = self.t("footer_transfers_1") if n_out == 1 else self.t("footer_transfers_n", n=n_out)
            parts.append(f"[dim]{tr_lbl}[/]")
        if remote:
            parts.append(f"[{WARN}]{self.t('footer_remote_local', host=_esc(remote))}[/]")
        if self.fetch_locked:
            parts.append(f"[dim]{self.t('footer_web_off' if app.web_when_locked(self.cfg) == 'off' else 'footer_fetch_locked')}[/]")
        if was_stopped:
            parts.append(f"[dim]{self.t('footer_aborted')}[/]")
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
            for k, v in i18n.COMMANDS[self.lang].items():
                tbl.add_row(Text(k), Text(v))
            tbl.add_row(Text("Shift+Tab"), Text(self.t("help_shifttab")))
            tbl.add_row(Text("Esc+Enter / Ctrl+J"), Text(self.t("help_newline")))
            tbl.add_row(Text("Esc / Ctrl+C"), Text(self.t("help_cancel")))
            tbl.add_row(Text("Ctrl+D"), Text(self.t("help_quit")))
            self.console.print(Panel(tbl, title=f"[bold]{self.t('help_title')}[/]", border_style="dim", box=box.ROUNDED, expand=False))
            return True

        if cmd == "/lang":
            if not arg:
                self.console.print(self.t("lang_usage"))
                return True
            toks = arg.split()
            raw_lang = toks[0].lower()
            save = "--save" in toks[1:] or "save" in [x.lower() for x in toks[1:]]
            new_lang = i18n.parse_lang(raw_lang)
            if new_lang is None:
                self.console.print(Text(self.t("lang_unknown", val=_safe(raw_lang)), style="red"))
                return True
            self.cfg["language"] = new_lang
            if save:
                try:
                    ui.apply_settings(self.cfg, {"language": new_lang})
                    self.console.print(self.t("lang_saved"))
                except (ValueError, OSError) as exc:
                    self.console.print(Text(f"{_safe(i18n.server_message(str(exc), self.lang))}\n", style="red"))
            else:
                self.console.print(self.t("lang_set"))
            return True

        if cmd == "/local":
            self.local_mode = True
            remote = self._remote_local_host()
            if remote:
                self.console.print(self.t("switched_private_remote", host=_esc(remote)))
            else:
                self.console.print(self.t("switched_private_mac"))
            return True

        if cmd == "/hybrid":
            self.local_mode = False
            self.console.print(self.t("switched_hybrid", cloud=_esc(self.cfg["cloud"])))
            return True

        if cmd == "/strict":
            tokens = arg.split()
            save = "--save" in tokens
            rest = [t for t in tokens if t != "--save"]
            val = rest[0].lower() if rest else ""
            on = not bool(self.cfg.get("strict_privacy"))
            if val in ("on", "an", "true", "1"):
                on = True
            elif val in ("off", "aus", "false", "0"):
                on = False
            self.cfg["strict_privacy"] = on
            if save:
                try:
                    ui.apply_settings(self.cfg, {"strict_privacy": on})
                except (ValueError, OSError) as exc:
                    self.console.print(Text(f"{self.t('error_title')}: {_safe(exc)}\n", style="red"))
                    return True
                self.console.print(self.t("strict_on_saved") if on else self.t("strict_off_saved"))
            else:
                self.console.print(self.t("strict_on") if on else self.t("strict_off"))
            return True

        if cmd == "/review":
            tokens = arg.split()
            save = "--save" in tokens
            rest = [t for t in tokens if t != "--save"]
            val = rest[0].lower() if rest else ""
            on = not bool(self.cfg.get("review_outgoing"))
            if val in ("on", "an", "true", "1"):
                on = True
            elif val in ("off", "aus", "false", "0"):
                on = False
            self.cfg["review_outgoing"] = on
            if save:
                try:
                    ui.apply_settings(self.cfg, {"review_outgoing": on})
                except (ValueError, OSError) as exc:
                    self.console.print(Text(f"{self.t('error_title')}: {_safe(exc)}\n", style="red"))
                    return True
                self.console.print(self.t("review_on_saved") if on else self.t("review_off_saved"))
            else:
                self.console.print(self.t("review_on") if on else self.t("review_off"))
            return True

        if cmd == "/login":
            target = (arg.split()[0].lower() if arg else str(self.cfg.get("cloud", "claude"))).strip()
            if target not in app.CLOUD_LOGIN_CMD:
                self.console.print(
                    Text(self.t("unknown_cloud", name=_safe(target), allowed=", ".join(app.CLOUD_BINARY)), style="red")
                )
                return True
            login_cmd = app.CLOUD_LOGIN_CMD[target]
            if not shutil.which(login_cmd[0]):
                self.console.print(Text(self.t("not_installed", bin=login_cmd[0]), style="red"))
                return True
            self.console.print(self.t("login_start", target=_esc(target), cmd=_esc(" ".join(login_cmd))))
            try:
                r = subprocess.run(login_cmd, cwd=tempfile.gettempdir(), env=app._clean_env())
                if r.returncode == 0:
                    self.console.print(self.t("login_done", target=_esc(target)))
                else:
                    self.console.print(self.t("login_fail", code=r.returncode))
            except KeyboardInterrupt:
                self.console.print(self.t("login_cancel"))
            except OSError as exc:
                self.console.print(Text(f"{' '.join(login_cmd)}: {_safe(exc)}\n", style="red"))
            return True

        if cmd == "/status":
            res = ui.test_local(self.cfg, {})
            cloud_name = str(self.cfg.get("cloud", ""))
            auth_ok, _ = app.cloud_auth_status(cloud_name)
            tbl = Table(box=box.SIMPLE, show_header=False, pad_edge=False)
            tbl.add_column("key", style="bold", no_wrap=True)
            tbl.add_column("val")
            tbl.add_row(Text(self.t("status_mode")), Text(self.t("mode_private") if self.local_mode else self.t("mode_hybrid")))
            tbl.add_row(Text(self.t("status_lang")), Text(self.t("status_lang_val")))
            tbl.add_row(
                Text(self.t("status_review")),
                Text(self.t("status_review_on") if self.cfg.get("review_outgoing") else self.t("status_strict_off"),
                     style=SAFE if self.cfg.get("review_outgoing") else "dim"),
            )
            tbl.add_row(
                Text(self.t("status_strict")),
                Text(self.t("status_strict_on") if self.cfg.get("strict_privacy") else self.t("status_strict_off"),
                     style=SAFE if self.cfg.get("strict_privacy") else "dim"),
            )
            if app.web_never(self.cfg):
                fl_txt, fl_style = self.t("status_web_never"), SAFE
            elif self.fetch_locked:
                off = app.web_when_locked(self.cfg) == "off"
                fl_txt, fl_style = self.t("status_web_off" if off else "status_fetchlock_on"), SAFE
            elif cloud_name == "codex":
                fl_txt, fl_style = self.t("status_fetchlock_codex"), WARN
            else:
                fl_txt, fl_style = self.t("status_fetchlock_off"), "dim"
            tbl.add_row(Text(self.t("status_fetchlock")), Text(fl_txt, style=fl_style))
            cfg_model = str(self.cfg.get("cloud_model") or "").strip()
            if cfg_model:
                model_part = f" ({cfg_model})"
            elif self.detected_cloud_model:
                model_part = f" ({self.detected_cloud_model}, {self.t('status_default_tag')})"
            else:
                model_part = f" ({self.t('status_default_model')})"
            if auth_ok is True:
                cloud_txt = Text(_safe(f"{cloud_name}{model_part} — {self.t('status_logged_in')}"), style=SAFE)
            elif auth_ok is False:
                cloud_txt = Text(_safe(f"{cloud_name}{model_part} — {self.t('status_logged_out')}"), style=WARN)
            else:
                cloud_txt = Text(_safe(f"{cloud_name}{model_part}"))
            tbl.add_row(Text(self.t("status_cloud")), cloud_txt)
            remote = self._remote_local_host()
            loc_where = f"Remote: {remote}" if remote else self.t("status_this_mac")
            if res.get("ok"):
                models = res.get("models") or []
                avail = self.t("status_reachable_n", n=len(models)) if models else self.t("status_reachable")
                tbl.add_row(Text(self.t("status_local")), Text(_safe(f"{(self.cfg.get('local_label') or self.cfg.get('local_model', ''))} ({loc_where}) — {avail}"), style=SAFE))
            else:
                err_str = str(res.get("error", ""))
                if err_str == "INSECURE":
                    err_str = self.t("insecure_http")
                tbl.add_row(
                    Text(self.t("status_local")),
                    Text(_safe(f"{(self.cfg.get('local_label') or self.cfg.get('local_model', ''))} ({loc_where}) — {self.t('status_unreachable', err=err_str)}"), style="red"),
                )
            tbl.add_row(Text(self.t("status_folders")), Text(_safe(", ".join(str(r) for r in self.session.roots) or self.t("none_paren"))))
            tbl.add_row(Text(self.t("status_blocklist")), Text(_safe(", ".join(self.cfg.get("always_local") or []) or "—"), style="dim"))
            tbl.add_row(
                Text(self.t("status_allowlist")),
                Text(_safe(", ".join(self.cfg.get("upload_anyway") or []) or "—"), style="red" if self.cfg.get("upload_anyway") else "dim"),
            )
            self.console.print(Panel(tbl, title=f"[bold]{self.t('status_title')}[/]", border_style="dim", box=box.ROUNDED, expand=False))
            return True

        if cmd == "/new":
            if self.runner.busy.locked():
                self.console.print(Text(self.t("busy_err"), style="red"))
                return True
            self.runner.reset_session()
            self.conv_id = f"tui-{uuid.uuid4().hex[:12]}"
            self.fetch_locked = False
            self.detected_cloud_model = ""
            self.last_privacy = []
            self.last_outbox = []
            self.last_audit = []
            self.console.print(self.t("new_conv"))
            return True

        if cmd == "/privacy":
            if arg.lower() == "all":
                found = getattr(self.session, "found_in", {})
                sent = getattr(self.session, "sent", set())
                items = [[t, v, found.get(t, ""), t in sent] for t, v in self.session.pseudo.value_of.items()]
                title = self.t("privacy_title_all")
            else:
                items = self.last_privacy
                title = self.t("privacy_title_turn")
            if not items:
                self.console.print(self.t("privacy_empty"))
                return True
            tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False)
            tbl.add_column(self.t("privacy_col_tok"), style="bold")
            tbl.add_column(self.t("privacy_col_type"), style="dim")
            tbl.add_column(self.t("privacy_col_val"))
            tbl.add_column(self.t("privacy_col_src"), style="dim")
            tbl.add_column(self.t("privacy_col_status"), style=SAFE)
            for tok, val, src, was_sent in items:
                tbl.add_row(
                    Text(_safe(tok)),
                    Text(_token_category(str(tok), self.lang)),
                    Text(_safe(val), style=MARK_STYLE),
                    Text(_safe(i18n.server_message(src, self.lang) if src else "—")),
                    Text(self.t("privacy_sent") if was_sent else self.t("privacy_local_only")),
                )
            self.console.print(
                Panel(
                    tbl,
                    title=f"[bold]{_esc(title)}[/]",
                    subtitle=self.t("privacy_note"),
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
                    self.console.print(self.t("outbox_empty_remote", host=_esc(remote)))
                else:
                    self.console.print(self.t("outbox_empty"))
                return True
            for i, item in enumerate(self.last_outbox, 1):
                label = _esc(i18n.review_label(str(item.get("label") or "Transfer"), self.lang))
                replaced = int(item.get("replaced") or 0)
                raw_text = str(item.get("text") or "")
                total_len = len(raw_text)
                truncated = not show_full and total_len > 2000
                shown_text = (
                    raw_text[:2000] + self.t("outbox_truncated", n=total_len - 2000)
                    if truncated else raw_text
                )
                sub = (
                    self.t("outbox_sub_replaced", n=replaced, chars=total_len)
                    if replaced else self.t("outbox_sub_zero", chars=total_len)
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
            if arg.lower() == "clear":  # the record of what left this Mac: never wiped by a bare command or autocomplete
                self.console.print(self.t("audit_clear_confirm"))
                return True
            if arg.lower() == "clear yes":
                app.clear_audit()
                self.last_audit = []
                self.console.print(self.t("audit_cleared"))
                return True
            if arg.lower() == "turn":
                entries = list(reversed(self.last_audit))
                bad_lines = 0
                title = self.t("audit_title_turn")
            else:
                app.prune_audit(self.cfg.get("history_days") or None)
                backup = app.AUDIT_PATH.with_name(app.AUDIT_PATH.name + ".1")
                all_lines: list[str] = []
                with app._AUDIT_LOCK:
                    if not app.AUDIT_PATH.exists() and not backup.exists():
                        self.console.print(self.t("audit_none_file"))
                        return True
                    if backup.is_file():
                        all_lines.extend(backup.read_text(encoding="utf-8", errors="replace").splitlines())
                    if app.AUDIT_PATH.is_file():
                        all_lines.extend(app.AUDIT_PATH.read_text(encoding="utf-8", errors="replace").splitlines())
                limit = int(arg) if arg.isdigit() and int(arg) > 0 else 15
                entries, bad_lines = [], 0
                for raw in reversed(all_lines[-limit:]):
                    if not raw.strip():
                        continue
                    try:
                        obj = json.loads(raw)
                    except ValueError:
                        bad_lines += 1
                        continue
                    if not isinstance(obj, dict):
                        bad_lines += 1
                        continue
                    entries.append(obj)
                title = self.t("audit_title", path=app.AUDIT_PATH)
                if len(all_lines) > limit:
                    title += " · " + self.t("audit_cut", n=limit, total=len(all_lines))
            if not entries and not bad_lines:
                self.console.print(self.t("audit_empty"))
                return True
            tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False)
            tbl.add_column(self.t("audit_col_time"), style="dim", no_wrap=True)
            tbl.add_column("Tool", style="bold")
            tbl.add_column(self.t("audit_col_target"))
            tbl.add_column("Host", style=WARN)
            tbl.add_column(self.t("audit_col_chars"), justify="right", style="dim")
            tbl.add_column(self.t("audit_col_redacted"), justify="right", style=WARN)
            for e in entries:
                paths = _safe(", ".join(str(p) for p in (e.get("paths") or [])))
                if len(paths) > 70:  # keep the end: that is where the file name is
                    paths = "…" + paths[-69:]
                tool = str(e.get("tool", ""))
                host = _safe(e.get("host") or ("Web" if tool in ("WebSearch", "WebFetch") else "Cloud"))
                try:
                    n_out = int(e.get("chars_out") or 0)
                except (TypeError, ValueError):
                    n_out = 0
                size_str = (f"{round(n_out / 1024)} KB" if n_out >= 1024 else f"{n_out} B") if e.get("tool") == "local_image" else str(n_out)
                tbl.add_row(
                    Text(_safe(e.get("ts", ""))),
                    Text(_safe(i18n.AUDIT_TOOL[self.lang].get(tool, tool))),
                    Text(paths),
                    Text(host),
                    Text(size_str),
                    Text(str(e.get("redacted", 0))),
                )
            sub = self.t("audit_bad_lines", n=bad_lines) if bad_lines else None
            self.console.print(Panel(tbl, title=f"[bold]{_esc(title)}[/]", subtitle=sub, border_style="dim", box=box.ROUNDED))
            return True

        if cmd == "/history":
            sub_parts = arg.split()
            sure = bool(sub_parts) and sub_parts[-1].lower() == "yes"  # deleting needs it, like /audit clear
            if sub_parts and sub_parts[0].lower() == "clear":
                if not sure:
                    self.console.print(self.t("history_clear_confirm"))
                    return True
                if self.runner.busy.locked():
                    self.console.print(Text(self.t("busy_err"), style="red"))
                    return True
                n_del = history.clear_history()
                self.runner.reset_session()
                self.conv_id = f"tui-{uuid.uuid4().hex[:12]}"
                self.fetch_locked = False
                self.detected_cloud_model = ""
                self.last_privacy = []
                self.last_outbox = []
                self.last_audit = []
                self._history_cache = (0.0, [])
                self.console.print(self.t("history_cleared", n=n_del))
                return True
            convs = history.list_conversations(limit=25, max_age_days=self.cfg.get("history_days") or None)
            if sub_parts and sub_parts[0].lower() in ("delete", "del", "rm"):
                if len(sub_parts) < 2 or not sub_parts[1].isdigit():
                    self.console.print(self.t("history_bad_number"))
                    return True
                idx = int(sub_parts[1]) - 1
                if not (0 <= idx < len(convs)):
                    self.console.print(self.t("history_bad_number"))
                    return True
                if not sure:
                    self.console.print(self.t("history_rm_confirm", n=idx + 1))
                    return True
                cid = convs[idx]["id"]
                if cid == self.conv_id and self.runner.busy.locked():
                    self.console.print(Text(self.t("busy_err"), style="red"))
                    return True
                history.delete_conversation(cid)
                self.runner.convs.pop(cid, None)
                self._history_cache = (0.0, [])
                if cid == self.conv_id:
                    self.runner.reset_session()
                    self.conv_id = f"tui-{uuid.uuid4().hex[:12]}"
                    self.fetch_locked = False
                    self.detected_cloud_model = ""
                    self.last_privacy = []
                    self.last_outbox = []
                    self.last_audit = []
                self.console.print(self.t("history_deleted", n=idx + 1))
                return True
            if sub_parts and sub_parts[0].isdigit():
                if self.runner.busy.locked():
                    self.console.print(Text(self.t("busy_err"), style="red"))
                    return True
                idx = int(sub_parts[0]) - 1
                if not (0 <= idx < len(convs)):
                    self.console.print(self.t("history_bad_number"))
                    return True
                data = history.load_conversation(convs[idx]["id"])
                if not data:
                    return True
                # like /new: placeholders, counters and cloud sessions of the conversation before must not carry over
                self.runner.reset_session()
                self.conv_id = data["id"]
                is_private_conv = bool(data.get("local_only"))
                self.fetch_locked = history.fetch_locked(data, self.cfg)
                self.detected_cloud_model = ""
                self.last_privacy = []
                self.last_outbox = []
                self.last_audit = []
                if is_private_conv and not self.local_mode:
                    self.local_mode = True
                    remote = self._remote_local_host()
                    self.console.print(
                        self.t("switched_private_remote", host=_esc(remote)) if remote else self.t("switched_private_mac")
                    )
                self.console.print(f"[bold]{self.t('history_resumed')}[/] {_esc(data.get('title', ''))}")
                for turn in data.get("turns", []):
                    self.console.print(Text(f"❯ {_safe(turn.get('question', ''))}", style="bold"))
                    self.console.print(MarkedMarkdown(str(turn.get("answer", "")), hyperlinks=False))
                self.console.print()
                return True
            saving = self.cfg.get("save_history", False)
            if not convs:
                self.console.print(self.t("history_none" if saving else "history_off"))
                return True
            tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False)
            tbl.add_column("#", style="dim", justify="right", no_wrap=True)
            tbl.add_column(self.t("audit_col_time"), style="dim", no_wrap=True)
            tbl.add_column(self.t("history_col_conv"))
            tbl.add_column(self.t("history_col_turns"), style="dim", justify="right", no_wrap=True)
            for i, c in enumerate(convs, 1):
                prefix = "🔒 " if c.get("local_only") else ""
                tbl.add_row(str(i), Text(_safe(c.get("updated_at", ""))[:16].replace("T", " ")), Text(prefix + _safe(c.get("title", ""))), str(c.get("turn_count", 0)))
            title = self.t("history_title", path=history.history_dir())
            self.console.print(Panel(tbl, title=f"[bold]{_esc(title)}[/]", subtitle=f"[dim]{self.t('history_hint')}[/]", border_style="dim", box=box.ROUNDED))
            if not saving:
                self.console.print(self.t("history_off"))
            return True

        if cmd == "/folders":
            tbl = Table(box=box.SIMPLE_HEAD, pad_edge=False)
            tbl.add_column("Status", no_wrap=True)
            tbl.add_column("Name", style="bold")
            tbl.add_column(self.t("folders_col_path"), style="dim")
            for r in self.session.roots:
                tbl.add_row(Text(self.t("folders_connected"), style=SAFE), Text(_safe(self._folder_label(r))), Text(_safe(r)))
            for p in ui.suggested_folders(self.cfg):
                if p not in self.session.roots:
                    tbl.add_row(Text(self.t("folders_available"), style="dim"), Text(_safe(self._folder_label(p))), Text(_safe(p)))
            self.console.print(Panel(tbl, title=self.t("folders_title"), border_style="dim", box=box.ROUNDED))
            return True

        if cmd == "/add":
            raw_path = arg
            if not raw_path:
                if sys.platform == "darwin":
                    prompt_txt = self.t("add_prompt").replace('"', "")  # inside an AppleScript string
                    try:
                        r = subprocess.run(
                            ["osascript", "-e", f'POSIX path of (choose folder with prompt "{prompt_txt}")'],
                            capture_output=True, text=True, timeout=600,
                        )
                        if r.returncode != 0 or not r.stdout.strip():
                            if "-128" in (r.stderr or "") or r.returncode == 0:
                                self.console.print(self.t("add_cancelled"))
                            else:
                                self.console.print(self.t("add_usage"))
                            return True
                        raw_path = r.stdout.strip()
                    except (OSError, subprocess.TimeoutExpired):
                        self.console.print(self.t("add_usage"))
                        return True
                else:
                    self.console.print(self.t("add_usage"))
                    return True
            else:
                # Allow unquoted paths containing spaces (e.g. /add ~/Documents/Steuern 2025)
                try:
                    exists = Path(raw_path).expanduser().exists()
                except OSError:
                    exists = False
                if not exists:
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
                self.console.print(Text(self.t("add_done", path=_safe(p)), style=SAFE))
            except (ValueError, OSError) as exc:
                self.console.print(Text(f"{_safe(i18n.server_message(str(exc), self.lang))}\n", style="red"))
            return True

        if cmd == "/remove":
            if not arg:
                self.console.print(self.t("remove_usage"))
                return True
            candidates = [arg]
            try:
                parsed = shlex.split(arg)
                if parsed and parsed[0] != arg:
                    candidates.append(parsed[0])
            except ValueError:
                pass
            target = None
            needle = candidates[0]
            for cand in candidates:
                try:
                    resolved_cand = str(Path(cand).expanduser().resolve())
                except OSError:
                    resolved_cand = ""
                target = next(
                    (
                        r for r in self.session.roots
                        if r.name == cand
                        or self._folder_label(r) == cand
                        or ui.SHOWN_NAME.get(r.name, r.name) == cand
                        or (resolved_cand and str(r) == resolved_cand)
                    ),
                    None,
                )
                if target is not None:
                    needle = cand
                    break
            if target is None:
                self.console.print(Text(self.t("remove_missing", name=_safe(needle)), style="red"))
            else:
                self.session.roots.remove(target)
                self.console.print(Text(self.t("remove_done", path=_safe(target)), style="dim"))
                if not self.session.roots:
                    self.console.print(self.t("remove_empty_warn"))
            return True

        if cmd == "/cloud":
            if not arg:
                model_txt = f" ({_esc(self.cfg['cloud_model'])})" if self.cfg.get("cloud_model") else ""
                self.console.print(
                    self.t("cloud_current", cloud=_esc(self.cfg["cloud"]), model=model_txt, avail=", ".join(app.CLOUD_BINARY))
                )
                return True
            raw_tokens = arg.split()
            save = "--save" in raw_tokens
            tokens = [t for t in raw_tokens if t != "--save"]
            new_cloud = tokens[0].lower() if tokens else ""
            new_model = " ".join(tokens[1:]).strip() if len(tokens) > 1 else ""
            if new_cloud not in app.CLOUD_BINARY:
                self.console.print(
                    Text(self.t("unknown_cloud", name=_safe(new_cloud), allowed=", ".join(app.CLOUD_BINARY)), style="red")
                )
                return True
            if not shutil.which(app.CLOUD_BINARY[new_cloud]):
                self.console.print(Text(self.t("not_installed", bin=app.CLOUD_BINARY[new_cloud]), style="red"))
                return True
            if self.runner.busy.locked():
                self.console.print(Text(self.t("busy_err"), style="red"))
                return True
            self.cfg["cloud"] = new_cloud
            self.cfg["cloud_model"] = new_model
            self.detected_cloud_model = ""
            self.runner.reset_session()
            self.conv_id = f"tui-{uuid.uuid4().hex[:12]}"
            self.fetch_locked = False
            self.last_privacy = []
            self.last_outbox = []
            self.last_audit = []
            if save:
                try:
                    ui.apply_settings(self.cfg, {"cloud": new_cloud, "cloud_model": new_model})
                except (ValueError, OSError) as exc:
                    self.console.print(Text(f"{self.t('error_title')}: {_safe(exc)}\n", style="red"))
                    save = False
            m_info = f" ({_esc(new_model)})" if new_model else ""
            self.console.print(self.t("cloud_switched_saved" if save else "cloud_switched", cloud=_esc(new_cloud), model=m_info))
            auth_ok, _ = app.cloud_auth_status(new_cloud)
            if auth_ok is False:
                login_hint = " ".join(app.CLOUD_LOGIN_CMD.get(new_cloud, [new_cloud]))
                self.console.print(
                    Panel(
                        Text.from_markup(self.t("cloud_not_logged_in", cloud=_esc(new_cloud), cmd=_esc(login_hint))),
                        title=f"[bold {WARN}]{self.t('auth_title', cloud=_esc(new_cloud))}[/]",
                        border_style=WARN,
                        box=box.ROUNDED,
                        expand=False,
                    )
                )
            if new_cloud == "opencode":
                self.console.print(f"[dim]{self.t('banner_opencode_note')}[/]\n")
            elif new_cloud == "codex":
                self.console.print(f"[{WARN}]{self.t('banner_codex_note')}[/]\n")
            return True

        self.console.print(Text(self.t("unknown_cmd", cmd=_safe(cmd)), style="red"))
        return True

    def _build_completer(self):
        from prompt_toolkit.completion import Completer, Completion

        tui_ref = self

        class _VeiloCompleter(Completer):
            def get_completions(self, document, complete_event):
                text = document.text_before_cursor
                if not text.startswith("/"):
                    return
                lang = tui_ref.lang
                if " " not in text:
                    for cmd_name, desc in i18n.COMMANDS[lang].items():
                        if cmd_name.startswith(text.lower()):
                            yield Completion(cmd_name, start_position=-len(text), display_meta=desc)
                    return
                cmd_name, _, rest = text.partition(" ")
                cmd_l = cmd_name.lower()
                word = rest.lstrip()
                start = -len(word)
                if cmd_l == "/cloud":
                    parts = rest.lstrip().split(maxsplit=1)
                    if not parts or (len(parts) == 1 and not rest.endswith(" ")):
                        w = parts[0] if parts else ""
                        meta = i18n.tr(lang, "comp_cloud")
                        for c in app.CLOUD_BINARY:
                            if c.startswith(w.lower()):
                                yield Completion(c, start_position=-len(w), display_meta=meta)
                        return
                    chosen_cloud = parts[0].lower()
                    if chosen_cloud in app.CLOUD_BINARY:
                        m_prefix = parts[1].lstrip() if len(parts) > 1 else ""
                        m_low = m_prefix.lower()
                        models = tui_ref._cloud_models(chosen_cloud)
                        ordered = [m for m in models if m[0].lower().startswith(m_low)] + [
                            m for m in models if m_low and m_low in m[0].lower() and not m[0].lower().startswith(m_low)
                        ]
                        for mid, label in ordered:
                            yield Completion(mid, start_position=-len(m_prefix), display_meta=label)
                elif cmd_l == "/login":
                    meta = i18n.tr(lang, "comp_cloud")
                    for c in app.CLOUD_BINARY:
                        if c.startswith(word.lower()):
                            yield Completion(c, start_position=start, display_meta=meta)
                elif cmd_l == "/lang":
                    parts = rest.split(maxsplit=1)
                    if len(parts) <= 1 and not rest.endswith(" "):
                        for opt, meta in i18n.LANG_NAMES.items():
                            if opt.startswith(word.lower()):
                                yield Completion(opt, start_position=start, display_meta=meta)
                    else:
                        w = parts[1].strip() if len(parts) > 1 else ""
                        if "--save".startswith(w.lower()):
                            yield Completion("--save", start_position=-len(w), display_meta=i18n.tr(lang, "comp_save"))
                elif cmd_l == "/history":
                    now = time.monotonic()
                    ts, cached_convs = tui_ref._history_cache
                    if now - ts > 2.0:
                        cached_convs = history.list_conversations(
                            limit=10, max_age_days=tui_ref.cfg.get("history_days") or None
                        )
                        tui_ref._history_cache = (now, cached_convs)
                    h_parts = rest.split()
                    if h_parts and h_parts[0].lower() == "clear" and (len(h_parts) > 1 or rest.endswith(" ")):
                        w = h_parts[1] if len(h_parts) > 1 else ""
                        if "yes".startswith(w.lower()):
                            yield Completion("yes", start_position=-len(w), display_meta=i18n.tr(lang, "comp_confirm"))
                        return
                    if h_parts and h_parts[0].lower() in ("rm", "del", "delete") and (len(h_parts) > 1 or rest.endswith(" ")):
                        if len(h_parts) == 1 or (len(h_parts) == 2 and not rest.endswith(" ")):
                            w = h_parts[1] if len(h_parts) > 1 else ""
                            for idx, c in enumerate(cached_convs, 1):
                                num = str(idx)
                                if num.startswith(w):
                                    yield Completion(num, start_position=-len(w), display_meta=_safe(c.get("title", ""))[:40])
                        else:
                            w = h_parts[2] if len(h_parts) > 2 else ""
                            if "yes".startswith(w.lower()):
                                yield Completion("yes", start_position=-len(w), display_meta=i18n.tr(lang, "comp_confirm"))
                        return
                    opts = (("clear", i18n.tr(lang, "comp_history_clear")), ("rm", i18n.tr(lang, "comp_history_rm")))
                    for opt, meta in opts:
                        if opt.startswith(word.lower()):
                            yield Completion(opt, start_position=start, display_meta=meta)
                    for idx, c in enumerate(cached_convs, 1):
                        num = str(idx)
                        if num.startswith(word):
                            yield Completion(num, start_position=start, display_meta=_safe(c.get("title", ""))[:40])
                elif cmd_l == "/privacy":
                    if "all".startswith(word.lower()):
                        yield Completion("all", start_position=start, display_meta=i18n.tr(lang, "comp_privacy_all"))
                elif cmd_l == "/outbox":
                    if "full".startswith(word.lower()):
                        yield Completion("full", start_position=start, display_meta=i18n.tr(lang, "comp_outbox_full"))
                elif cmd_l == "/audit":
                    opts = (("turn", i18n.tr(lang, "comp_audit_turn")), ("15", i18n.tr(lang, "comp_audit_last", n=15)),
                            ("50", i18n.tr(lang, "comp_audit_last", n=50)), ("clear", i18n.tr(lang, "comp_audit_clear")))
                    for opt, meta in opts:
                        if opt.startswith(word.lower()):
                            yield Completion(opt, start_position=start, display_meta=meta)
                elif cmd_l in ("/strict", "/review"):
                    opts = (("on", i18n.tr(lang, "comp_on")), ("off", i18n.tr(lang, "comp_off")))
                    for opt, meta in opts:
                        if opt.startswith(word.lower()):
                            yield Completion(opt, start_position=start, display_meta=meta)
                elif cmd_l == "/remove":
                    for r in tui_ref.session.roots:
                        label = tui_ref._folder_label(r)
                        if label.lower().startswith(word.lower()) or r.name.lower().startswith(word.lower()):
                            comp = shlex.quote(r.name) if " " in r.name else r.name
                            yield Completion(comp, start_position=start, display_meta=str(r))
                elif cmd_l == "/add":
                    for p in ui.suggested_folders(tui_ref.cfg):
                        if p not in tui_ref.session.roots:
                            s = str(p)
                            if s.lower().startswith(word.lower()) or p.name.lower().startswith(word.lower()):
                                comp = shlex.quote(s) if " " in s else s
                                yield Completion(comp, start_position=start, display_meta=tui_ref._folder_label(p))

        return _VeiloCompleter()

    def _build_prompt_session(self):
        from prompt_toolkit import PromptSession
        from prompt_toolkit.formatted_text import HTML
        from prompt_toolkit.history import InMemoryHistory
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.styles import Style as PtStyle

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
            cols = shutil.get_terminal_size((120, 24)).columns
            remote = _safe(self._remote_local_host() or "")
            short_remote = remote.split(".")[0] if remote else ""
            if self.local_mode:
                mode_lbl = self.t("tb_private")
                mode = (
                    f'<style bg="#3A3410" fg="#FFE84D"><b> {html.escape(mode_lbl)} </b></style>'
                    if short_remote
                    else f'<style bg="#14301F" fg="#5FD497"><b> {html.escape(mode_lbl)} </b></style>'
                )
                gate_dot = "<style fg='#8B8D98'>Gate: ○</style>"
            else:
                mode_lbl = self.t("tb_hybrid")
                mode = f'<style bg="#23232A" fg="#E5E7EB"><b> {html.escape(mode_lbl)} </b></style>'
                gate_dot = "<style fg='#8B8D98'>Gate: </style><style fg='#5FD497'>●</style>"
            cloud = _safe(self.cfg.get("cloud", "claude"))
            cloud_m = _safe(self._active_cloud_model())
            cloud_tag = f"{cloud} ({cloud_m})" if cloud_m else cloud
            local_m = _safe((self.cfg.get("local_label") or self.cfg.get("local_model", "")))
            prog = ""  # the built-in model is still downloading or loading: kept whole when the toolbar is shortened
            if bst := getattr(self, "builtin_progress", None):
                if bst["state"] == "downloading":
                    pct = int(100 * min(1.0, bst.get("done_gb", 0) / (bst.get("size_gb") or 1)))
                    fill = pct // 10
                    prog = " " + "█" * fill + "░" * (10 - fill) + " " + self.t("tb_builtin_dl", pct=pct)
                else:
                    prog = " " + self.t("tb_builtin_load")
            local_tag = f"{local_m}@{short_remote}" if short_remote else local_m
            folders_txt = self.t("tb_folders", n=len(self.session.roots))
            strict_plain = f" · {self.t('tb_strict')}" if self.cfg.get("strict_privacy") else ""
            strict_tag = f" · <style fg='#5FD497'>{html.escape(self.t('tb_strict'))}</style>" if self.cfg.get("strict_privacy") else ""
            fl_name = "Web" if app.web_when_locked(self.cfg) == "off" else "WebFetch"
            web_locked = self.fetch_locked or app.web_never(self.cfg)
            fl_plain = f" · 🔒 {fl_name}" if web_locked else ""
            fl_tag = f" · <style fg='#FFE84D'>🔒 {fl_name}</style>" if web_locked else ""
            keys_txt = self.t("tb_keys")

            # Fit to terminal width (accounting for wide emoji like 🔒) so the toolbar never wraps on 80-col terminals.
            def _plain_len(c_tag: str, l_tag: str, k_txt: str) -> int:
                tail = f"   |   {k_txt}" if k_txt else ""
                s = f"  {mode_lbl}   {c_tag} · {l_tag}{prog} · {folders_txt} · Gate: ●{strict_plain}{fl_plain}{tail}"
                return len(s) + s.count("🔒")

            if _plain_len(cloud_tag, local_tag, keys_txt) > cols and len(local_m) > 24:
                local_m_short = local_m.rsplit("/", 1)[-1]
                if len(local_m_short) > 24:
                    local_m_short = local_m_short[:23] + "…"
                local_tag = f"{local_m_short}@{short_remote}" if short_remote else local_m_short
            if _plain_len(cloud_tag, local_tag, keys_txt) > cols:
                keys_txt = "Shift+Tab · /help"
            if _plain_len(cloud_tag, local_tag, keys_txt) > cols:
                keys_txt = ""
            if _plain_len(cloud_tag, local_tag, keys_txt) > cols:
                cloud_tag = cloud
            if _plain_len(cloud_tag, local_tag, keys_txt) > cols:
                max_local = max(8, len(local_tag) - (_plain_len(cloud_tag, local_tag, keys_txt) - cols) - 1)
                local_tag = local_tag[:max_local] + "…"

            if short_remote and "@" in local_tag:
                lm_part, rm_part = local_tag.rsplit("@", 1)
                local_html = f"{html.escape(lm_part)}<style fg='#FFE84D'>@{html.escape(rm_part)}</style>"
            else:
                local_html = html.escape(local_tag)
            if prog:
                local_html += f"<style fg='#FFE84D'>{html.escape(prog)}</style>"
            tail_html = f"<style fg='#8B8D98'>   |   {html.escape(keys_txt)}</style>" if keys_txt else ""
            return HTML(
                f" {mode}  <style fg='#8B8D98'>{html.escape(cloud_tag)} · {local_html} · {html.escape(folders_txt)} · </style>"
                f"{gate_dot}{strict_tag}{fl_tag}{tail_html}"
            )

        style = PtStyle.from_dict({
            "prompt": "bold",
            "prompt-local": f"bold {SAFE}",
            "bottom-toolbar": "bg:#18181C #D1D5DB",
            "completion-menu": "bg:#1F232A #F3F4F6",
            "completion-menu.completion": "bg:#1F232A #F3F4F6",
            "completion-menu.completion.current": "bg:#0B6B43 #FFFFFF bold",
            "completion-menu.meta.completion": "bg:#2A2F38 #D1D5DB",
            "completion-menu.meta.completion.current": "bg:#0B6B43 #E5E7EB",
        })
        ps = PromptSession(
            history=history,
            completer=completer,
            complete_while_typing=True,
            key_bindings=kb,
            bottom_toolbar=toolbar,
            style=style,
        )
        # prompt_toolkit hides bottom_toolbar when renderer_height_is_known is False — which happens
        # whenever the cursor sits on the bottom row of the terminal (_min_available_height == 0) or
        # when CPR is slow/unsupported. Keep it visible whenever the prompt is active (~is_done).
        from prompt_toolkit.filters import Condition, is_done
        from prompt_toolkit.layout.containers import ConditionalContainer

        def _fix_toolbar_filter(container) -> None:
            if isinstance(container, ConditionalContainer) and getattr(container.content, "style", None) == "class:bottom-toolbar":
                container.filter = Condition(lambda: ps.bottom_toolbar is not None) & ~is_done
                return
            for child in getattr(container, "get_children", lambda: [])():
                _fix_toolbar_filter(child)

        _fix_toolbar_filter(ps.layout.container)
        self._watch_builtin(ps)
        return ps

    def _watch_builtin(self, ps) -> None:
        """While the built-in model downloads or loads, keep its progress in the toolbar up to date."""
        if "_network" not in self.cfg:  # not the built-in model
            return
        from . import localmodel

        def watch() -> None:
            while "_network" in self.cfg:
                try:
                    st = localmodel.status(self.cfg.get("local_builtin") or "")
                except Exception:
                    st = {}
                busy = st.get("state") in ("downloading", "loading")
                self.builtin_progress = st if busy else None
                try:
                    ps.app.invalidate()
                except Exception:
                    pass
                if not busy:
                    return
                time.sleep(2)

        threading.Thread(target=watch, daemon=True).start()

    def _is_slash_command(self, line: str) -> bool:
        """Treat `/cmd ...` as a command, but allow prompts starting with file paths like `/Users/...`."""
        if not line.startswith("/"):
            return False
        first = line.split(maxsplit=1)[0]
        return "/" not in first[1:]

    def run(self, initial_prompt: str = "") -> None:
        # an older version wrote typed prompts here; history is in memory now, so the file only leaks old prompts
        (app.gate_mod.HOME / "tui_history").unlink(missing_ok=True)
        prev_quiet = app.say_quiet
        app.say_quiet = True
        try:
            with self.runner:
                rgb, typed_early = _ask_background()
                set_palette(_palette_for(rgb))
                self.typeahead = _typeahead(typed_early)
                self.print_banner()
                if initial_prompt.strip():
                    self.console.print(Text(f"❯ {_safe(initial_prompt.strip())}", style="bold"))
                    self.run_turn(initial_prompt.strip())

                if not sys.stdin.isatty():
                    return

                self._warm_cloud_models("antigravity")
                self._warm_cloud_models("opencode")
                ps = self._build_prompt_session()
                while True:
                    try:
                        typed, self.typeahead = getattr(self, "typeahead", ""), ""
                        line = ps.prompt(
                            lambda: [("class:prompt-local" if self.local_mode else "class:prompt", "❯ ")],
                            default=typed,
                        ).strip()
                    except KeyboardInterrupt:
                        continue
                    except EOFError:
                        break
                    if not line:
                        continue
                    if self._is_slash_command(line):
                        try:
                            if not self.handle_command(line):
                                break
                        except KeyboardInterrupt:
                            self.console.print()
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
