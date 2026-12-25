"""Shared turn runner for veilo UIs (browser UI and terminal TUI).

Runs one conversation turn (cloud+local veilo or local-only), emitting structured events onto a queue:
  text, tool, log, local_output, reached, privacy, audit, outbox, fetchlock, localonly, stopped, error.
"""
from __future__ import annotations

import inspect
import json
import queue
import shutil
import re
import threading
import uuid
from pathlib import Path

from . import app, history
from .core import _SHORT, Pseudonyms, sanitize_terminal

_LABEL_OF = {short: label for label, short in _SHORT.items()}  # "PERSON" -> "private_person"

MARK_START = "\ue000"
MARK_SEP = "\ue002"
MARK_END = "\ue001"
_MARK_RE = re.compile(r"\ue000([^\ue002\ue001]+)\ue002([^\ue001]*)\ue001")
_SPOOF_RE = re.compile(r"[\ue000\ue001\ue002]")
_TOKEN_RE = re.compile(r"\[[A-Z]+_\d+\]")
# How long a text waits for the user's decision. The cloud CLIs give a tool call 30 minutes (tool_timeout_sec,
# timeoutSeconds); past this it is kept back, so nothing goes out without a click.
REVIEW_TIMEOUT_S = 25 * 60


def restore_marked(pseudo, text: str) -> str:
    """Single-pass replacement of placeholders with marked real values (\ue000token\ue002value\ue001).
    Strips any pre-existing PUA marker chars first so untrusted model output cannot spoof markers."""
    clean_text = _SPOOF_RE.sub("", text)
    lock = getattr(pseudo, "_lock", None)
    if lock:
        with lock:
            mapping = dict(pseudo.value_of)
    else:
        mapping = dict(pseudo.value_of)
    if not mapping:
        return clean_text

    def _sub(m: re.Match) -> str:
        tok = m.group(0)
        val = mapping.get(tok)
        if val is None:
            return tok
        safe_val = _SPOOF_RE.sub("", val)
        return f"{MARK_START}{tok}{MARK_SEP}{safe_val}{MARK_END}"

    return _TOKEN_RE.sub(_sub, clean_text)


def parse_marked(text: str) -> list[tuple[bool, str, str]]:
    """Split text containing marked restored values into (is_marked, token, value_or_plain) segments."""
    out: list[tuple[bool, str, str]] = []
    pos = 0
    for m in _MARK_RE.finditer(text):
        if m.start() > pos:
            out.append((False, "", text[pos:m.start()]))
        out.append((True, m.group(1), m.group(2)))
        pos = m.end()
    if pos < len(text):
        out.append((False, "", text[pos:]))
    return out


def strip_marked(text: str) -> str:
    """Return plain user-facing text with markers removed and restored values kept."""
    return _MARK_RE.sub(r"\2", text)


def _accepts_kw(fn, name: str) -> bool:
    """True if fn accepts keyword argument `name` (or **kwargs), without swallowing runtime TypeErrors."""
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.kind is inspect.Parameter.VAR_KEYWORD or (p.name == name and p.kind is not inspect.Parameter.POSITIONAL_ONLY) for p in params)


class SessionRunner:
    """Orchestrates conversation turns and privacy/audit event streaming for any veilo frontend."""

    def __init__(self, cfg: dict, session, gate, mcp_url: str, workdir: str) -> None:
        self.cfg = cfg
        self.session = session
        self.gate = gate
        self.mcp_url = mcp_url
        self.workdir = workdir
        self.busy = threading.Lock()
        self.state: dict = {"proc": None, "stopped": False}
        self.convs: dict[str, dict] = {}
        self._sink: dict = {"q": None}
        self._prev_say_hook = None
        self._prev_local_hook = None
        # review_outgoing: only a frontend that shows "review" events and answers them (the browser UI) turns this on
        self.review_ui = False
        self._reviews: dict[str, dict] = {}  # open questions: id -> {"done": Event, "answer": dict | None}
        self._reviews_lock = threading.Lock()
        self._conv: dict | None = None  # the conversation of the running turn

    def conversation(self, conv: str) -> dict:
        if conv not in self.convs:
            if len(self.convs) >= 200:  # shortcut: forget the oldest; their cloud sessions just can't be resumed here
                self.convs.pop(next(iter(self.convs)))
            self.convs[conv] = {"id": str(uuid.uuid4()), "first": True, "conv_key": conv}
        return self.convs[conv]

    def reset_conversations(self) -> None:
        self.convs.clear()

    def reset_session(self) -> None:
        """Reset pseudonyms, scan caches, and conversation state for a clean isolated new conversation."""
        self.convs.clear()
        lock = getattr(self.session, "_lock", None)
        if lock:
            with lock:
                self._clear_session_state()
        else:
            self._clear_session_state()

    def _clear_session_state(self) -> None:
        self.session.pseudo = Pseudonyms()
        if hasattr(self.session, "_scans"):
            self.session._scans.clear()
        if hasattr(self.session, "found_in"):
            self.session.found_in.clear()
        if hasattr(self.session, "_blocked_tokens"):
            self.session._blocked_tokens.clear()
        if hasattr(self.session, "_pre_registered"):
            self.session._pre_registered.clear()
        if hasattr(self.session, "sent"):
            self.session.sent.clear()
        if hasattr(self.session, "sent_this_turn"):
            self.session.sent_this_turn.clear()
        if hasattr(self.session, "outbox"):
            self.session.outbox.clear()

    def _save(self, conv_key: str, question: str, answer: str, **kw) -> None:
        """Keep the turn on this Mac, unless the user turned that off or it holds a secret the cloud must never get."""
        if not self.cfg.get("save_history", False) or (kw.get("local_only") and not self.cfg.get("save_private_history")):
            return
        try:
            if self.gate is not None and app.hard_secrets(self.gate, f"{question}\n{answer}"):
                return  # a key or card number typed in private mode is not written to disk either
            history.save_turn(conv_key, question, answer, max_age_days=self.cfg.get("history_days") or None, **kw)
        except Exception:  # saving is a convenience: a full disk or a gate hiccup must not fail the answer
            pass

    def _emit_log(self, msg: str) -> None:
        q = self._sink["q"]
        if q is not None:
            q.put({"type": "log", "msg": msg})

    def _emit_local(self, info: dict) -> None:
        q = self._sink["q"]
        if q is not None:
            q.put({"type": "local_output", **info})

    def _emit_reached(self) -> None:
        """Before any text goes to the local model's server, so a UI never says "nothing was sent" too early."""
        q = self._sink["q"]
        if q is not None:
            q.put({"type": "reached"})

    def install_hooks(self) -> None:
        self._prev_say_hook = app.say_hook
        app.say_hook = self._emit_log
        if hasattr(self.session, "local_hook"):
            self._prev_local_hook = self.session.local_hook
            self.session.local_hook = self._emit_local
        if hasattr(self.session, "reached_hook"):
            self.session.reached_hook = self._emit_reached
        if self.review_ui and hasattr(self.session, "review_hook"):
            self.session.review_hook = self._review

    def uninstall_hooks(self) -> None:
        app.say_hook = self._prev_say_hook
        if hasattr(self.session, "local_hook"):
            self.session.local_hook = self._prev_local_hook
        if hasattr(self.session, "reached_hook"):
            self.session.reached_hook = None
        if self.review_ui and hasattr(self.session, "review_hook"):
            self.session.review_hook = None
        self.withhold_reviews()

    def _review(self, item: dict) -> dict:
        """Called on a tool thread before a text goes to the cloud: show it in the UI and wait for the user.
        No answer (stop, timeout, closed page) keeps it back."""
        q, c = self._sink["q"], self._conv
        if q is None or self.state["stopped"]:
            return {"action": "withhold"}
        if c is not None and c.get("review_off"):  # "don't ask again in this conversation"
            return {"action": "send"}
        rid = uuid.uuid4().hex
        entry = {"done": threading.Event(), "answer": None}
        with self._reviews_lock:
            self._reviews[rid] = entry
        try:
            q.put({"type": "review", "id": rid, "label": item.get("label", ""), "text": item.get("text", ""),
                   "replaced": item.get("replaced", 0), "values": item.get("values", {})})
            entry["done"].wait(REVIEW_TIMEOUT_S)
            answer = entry["answer"] or {"action": "withhold"}
            if answer.get("action") == "send" and answer.get("stop_asking") and c is not None:
                c["review_off"] = True
            if entry["answer"] is None:
                q.put({"type": "review_done", "id": rid, "action": "withhold", "timeout": True})
            return answer
        finally:
            with self._reviews_lock:
                self._reviews.pop(rid, None)

    def answer_review(self, rid: str, answer: dict) -> bool:
        """The user's decision from the UI; False if that question is no longer open."""
        with self._reviews_lock:
            entry = self._reviews.get(rid)
        if entry is None or entry["done"].is_set():
            return False
        entry["answer"] = answer
        entry["done"].set()
        return True

    def withhold_reviews(self) -> None:
        """Keep back every text that waits for a decision (stop, or nobody is left who could decide)."""
        with self._reviews_lock:
            entries = list(self._reviews.values())
        for entry in entries:
            entry["done"].set()  # no answer: kept back

    def __enter__(self) -> SessionRunner:
        self.install_hooks()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop()
        self.uninstall_hooks()

    def stop(self) -> bool:
        """Stop the currently running cloud agent process or local_agent loop. Returns True when a turn was active."""
        if not self.busy.locked():
            return False
        self.state["stopped"] = True  # _on_start terminates a process that starts after this
        self.withhold_reviews()  # a text waiting for the user is kept back
        if hasattr(self.session, "cancel"):
            self.session.cancel()
        elif hasattr(self.session, "cancel_event"):
            self.session.cancel_event.set()
        proc = self.state["proc"]
        if proc and proc.poll() is None:
            app.stop(proc)
        return True

    def _on_tool(self, name: str, args: dict) -> None:
        # "input" is what the cloud actually sent (placeholders stay, also in URLs and search terms);
        # "shown" restores only local file arguments, for display on this Mac.
        safe_args = args if isinstance(args, dict) else {}
        shown = {}
        for k, v in safe_args.items():
            if k not in ("path", "paths", "pattern", "task"):
                continue
            if isinstance(v, str):
                shown[k] = self.session.pseudo.restore(v)
            elif isinstance(v, list):
                shown[k] = [self.session.pseudo.restore(x) if isinstance(x, str) else str(x) for x in v]
        if name in ("WebSearch", "WebFetch"):  # left the Mac for a search engine or web site
            target = str(safe_args.get("query") or safe_args.get("url") or "")
            self.session.audit(name, [target], len(target), 0)
            entry = {
                "label": "Suchbegriff an die Suchmaschine" if name == "WebSearch" else "Webseite abgerufen",
                "text": target,
                "replaced": 0,
            }
            lock = getattr(self.session, "_lock", None)
            if lock:
                with lock:
                    self.session.outbox.append(entry)
            else:
                self.session.outbox.append(entry)
        q = self._sink["q"]
        if q is not None:
            q.put({"type": "tool", "name": name, "input": safe_args, "shown": shown})

    def _on_start(self, proc) -> None:
        self.state["proc"] = proc
        if self.state["stopped"]:
            app.stop(proc)

    def start_turn(
        self,
        prompt: str,
        conv: str,
        *,
        local: bool = False,
        override_roots: list[Path] | None = None,
        override_msg: str | None = None,
        attached: list[str] | None = None,
    ) -> queue.Queue | None:
        """Start one turn in a background thread and return its event queue, or None if another turn is running."""
        if not self.busy.acquire(blocking=False):
            return None
        try:
            self.state["stopped"] = False  # reset here, not in the worker: a stop() right after this must count
            if hasattr(self.session, "cancel_event"):
                self.session.cancel_event.clear()
            q: queue.Queue = queue.Queue()
            self._sink["q"] = q
            c = self.conversation(conv)
            threading.Thread(
                target=self._run_turn,
                args=(prompt, q, c, local, override_roots, override_msg, attached or []),
                daemon=True,
            ).start()
            return q
        except BaseException:
            self._sink["q"] = None
            self.busy.release()
            raise

    @staticmethod
    def _not_installed(binary: str) -> dict:
        return {"type": "error", "msg": (
            f"{binary} ist auf diesem Mac nicht installiert. Installieren Sie es, wählen Sie in den "
            "Einstellungen eine andere Online-KI oder fragen Sie mit «Nur lokal».")}

    def _run_turn(
        self,
        prompt: str,
        q: queue.Queue,
        c: dict,
        local: bool,
        override_roots: list[Path] | None,
        override_msg: str | None,
        attached: list[str] = (),
    ) -> None:
        session = self.session
        with session.pseudo._lock:
            known_tokens = set(session.pseudo.value_of)
        if hasattr(session, "sent_this_turn"):
            session.sent_this_turn.clear()
        sent_before = set(getattr(session, "sent", ()))
        roots = session.roots
        if override_roots is not None:
            self.state["roots"] = roots  # what the UI shows as connected meanwhile
            session.roots = list(override_roots)
            if override_msg:
                app.say(override_msg)
        session.outbox.clear()  # one run at a time (busy): what this run sends, nothing older
        try:  # before the try below: an error here would leave busy held forever
            audit_at = app.AUDIT_PATH.stat().st_size
        except OSError:
            audit_at = 0
        conv_key = str(c.get("conv_key") or "")
        self._conv = c
        if self.cfg.get("review_outgoing") and not self.review_ui and not local:
            app.say("Hinweis: Diese Oberfläche kann nicht nachfragen; Texte gehen ohne Freigabe hinaus.")
        display_prompt = prompt.split("\n\n(Es geht nur um ", 1)[0].strip() if override_roots is not None else prompt
        try:
            if local:  # private mode: the local model answers; nothing goes to a cloud, so nothing needs redacting
                app.say("Nur lokal: nur das lokale Modell arbeitet, nichts geht in die Cloud")
                q.put({"type": "localonly"})
                if "local_msgs" not in c:
                    seeded = [{"role": "system", "content": app.LOCAL_BRIEF}]
                    saved = history.load_conversation(conv_key) if conv_key else None
                    if saved:
                        for t in saved.get("turns", [])[-10:]:
                            if t.get("question"):
                                seeded.append({"role": "user", "content": str(t["question"])})
                            if t.get("answer"):
                                seeded.append({"role": "assistant", "content": str(t["answer"])})
                    c["local_msgs"] = seeded
                base_msgs = c["local_msgs"]
                if attached and hasattr(session, "preload_files"):
                    # The cloud's note ("Es geht nur um …, list_files zeigt sie") confuses a small local model: it
                    # answers that it may read no other files and opens none. It gets the names and the contents.
                    working_msgs = [*base_msgs, {"role": "user", "content": display_prompt}]
                    problems, read, rest = session.preload_files(working_msgs, list(attached))
                    if problems and not read and not rest:  # nothing to answer from: say why, plainly
                        for line in problems:
                            q.put({"type": "error", "msg": line})
                        return
                    note = []
                    if read:
                        note.append(f"Angehängt: {', '.join(read)}. Der Inhalt ist in diesem Gespräch bereits gelesen; "
                                    "beantworte die Frage anhand davon.")
                    if rest:
                        note.append(f"Noch nicht gelesen: {', '.join(rest)}. Lies diese Anhänge bei Bedarf mit read_file.")
                    # the question comes before the reads that answer it, so its text is set once they are done
                    working_msgs[len(base_msgs)]["content"] = f"{display_prompt}\n\n({' '.join(note)})"
                    for line in problems:  # the others were read: the model answers from them and says what is missing
                        app.say(line)
                else:
                    working_msgs = [*base_msgs, {"role": "user", "content": prompt}]
                streamed = [False]

                def _emit_local_delta(piece: str) -> None:
                    clean_piece = _SPOOF_RE.sub("", piece)
                    if clean_piece:
                        streamed[0] = True
                        q.put({"type": "text", "text": clean_piece})

                if _accepts_kw(session.local_agent, "on_delta"):
                    answer = session.local_agent(working_msgs, on_delta=_emit_local_delta)
                else:
                    answer = session.local_agent(working_msgs)
                if self.state["stopped"]:
                    q.put({"type": "stopped"})
                else:
                    c["local_msgs"] = working_msgs
                    clean_answer = _SPOOF_RE.sub("", answer)
                    if not streamed[0]:
                        q.put({"type": "text", "text": clean_answer})
                    self._save(conv_key, display_prompt, clean_answer, local_only=True)
                return
            shown = app.hard_secrets(self.gate, prompt)
            if shown:
                q.put({
                    "type": "error",
                    "msg": f"Nicht gesendet: Ihre Frage enthält ein Passwort, einen Schlüssel oder eine Kartennummer ({shown}).",
                })
                return
            # before the question is approved, logged as sent and counted: without the program nothing can leave this Mac
            if missing := app.missing_cloud_cli(self.cfg):
                q.put(self._not_installed(missing))
                return
            app.say(f"{self.cfg['cloud']} arbeitet …")
            lock_path = Path(self.workdir) / f"nofetch-{c['id']}"
            session.fetch_lock = c.setdefault("lock", lock_path)
            if c.get("locked"):  # the temp file may have been cleaned up; the memory decides
                session.fetch_lock.parent.mkdir(parents=True, exist_ok=True)
                session.fetch_lock.touch()
            recap = ""
            if c["first"] and conv_key:
                saved = history.load_conversation(conv_key) or {}
                # The values this conversation replaced before are private values again: the pseudonym table was
                # reset since, and a fresh detector pass alone would miss some of them (file names, reformatted ids).
                for short, value in saved.get("known", []):
                    tok = session.pseudo.register(_LABEL_OF.get(str(short), "other_pii"), str(value))
                    if str(short) == "FILE" and hasattr(session, "_blocked_tokens"):
                        # Re-apply always_local blocklist protection on resumed file tokens
                        if app.matches(Path(str(value)), self.cfg.get("always_local") or []):
                            session._blocked_tokens.add(tok)
                for short, value in saved.get("known_blocked", []):
                    tok = session.pseudo.register(_LABEL_OF.get(str(short), "other_pii"), str(value))
                    if hasattr(session, "_blocked_tokens"):
                        session._blocked_tokens.add(tok)
                shareable = history.shareable_turns(saved, self.cfg)
                if shareable:
                    c["locked"] = True  # the saved answers may hold file contents: no WebFetch from here on
                    recap = session.redact_recap(
                        [f"User: {t.get('question') or ''}\nAssistant: {t.get('answer') or ''}" for t in shareable[-6:]])
            try:
                sent_q = session.redact_prompt(prompt)
            except app.NotReleased:
                q.put({"type": "withheld"})
                return
            cloud_prompt = f"[Previous conversation context]\n{recap}\n\n[Current question]\n{sent_q}" if recap else sent_q
            cmd = app.cloud_command(
                self.cfg, cloud_prompt, self.mcp_url, self.workdir,
                c["id"], c["first"], session.fetch_lock,
            )
            stderr_chunks: list[str] = []
            text_chunks: list[str] = []

            def _emit_text(t: str) -> None:
                text_chunks.append(t)
                q.put({"type": "text", "text": t})

            run_kw: dict = {
                "out": _emit_text,
                "on_tool": self._on_tool,
                "on_start": self._on_start,
            }
            if _accepts_kw(app.run_cloud, "on_stderr"):
                run_kw["on_stderr"] = stderr_chunks.append
            if _accepts_kw(app.run_cloud, "on_model"):
                run_kw["on_model"] = lambda m: q.put({"type": "model", "model": m})
            try:
                code = app.run_cloud(
                    cmd, self.workdir, lambda t: restore_marked(session.pseudo, t), **run_kw,
                )
            except FileNotFoundError:
                if shutil.which(cmd[0]):
                    raise
                q.put(self._not_installed(cmd[0]))
                return
            c["locked"] = c.get("locked") or session.fetch_lock.exists()
            q.put({"type": "fetchlock", "on": bool(c["locked"])})  # from the next question on, for every cloud AI
            if (self.state["stopped"] or code) and c["first"]:
                # a killed or failed first run may leave a half-made session behind: a retry with
                # --session-id on the same id fails with "Session ID ... is already in use"
                c["id"] = str(uuid.uuid4())
            if self.state["stopped"]:
                q.put({"type": "stopped"})
            elif code:
                err_text = ("".join(stderr_chunks) + "\n" + strip_marked("".join(text_chunks))).strip()
                cloud = self.cfg["cloud"]
                login_cmd = " ".join(app.cloud_login_command(cloud, str(self.cfg.get("cloud_model") or "")))
                if app.is_auth_error(err_text):
                    q.put({
                        "type": "error",
                        "auth_required": True,
                        "cloud": cloud,
                        "login_cmd": login_cmd,
                        "msg": (
                            f"Nicht bei {cloud} angemeldet (oder Sitzung abgelaufen). "
                            f"Bitte anmelden mit `{login_cmd}` (in der TUI: `/login`)."
                        ),
                    })
                else:
                    clean_err = sanitize_terminal(err_text)  # before matching: colour codes break \b in the quota check
                    detail = next((l.strip() for l in reversed(clean_err.splitlines()) if l.strip()), "")
                    suffix = f": {detail[:200]}" if detail else ""
                    q.put({"type": "error", "quota": app.is_quota_error(clean_err), "msg": f"{cloud} beendet mit Code {code}{suffix}"})
            else:
                c["first"] = False
                answer = "".join(text_chunks)
                with session._lock:
                    blocked = set(getattr(session, "_blocked_tokens", ()))
                    sent_this_turn = set(getattr(session, "sent_this_turn", ()))
                with session.pseudo._lock:
                    values = dict(session.pseudo.value_of)
                used = (set(_TOKEN_RE.findall(sent_q)) | {m[0] for m in _MARK_RE.findall(answer)}
                        | sent_this_turn) - blocked
                self._save(conv_key, display_prompt, answer, local_only=False, cloud=str(self.cfg.get("cloud", "")),
                           model=str(self.cfg.get("cloud_model") or ""),
                           known=[[t[1:].split("_")[0], values[t]] for t in sorted(used) if t in values],
                           known_blocked=[[t[1:].split("_")[0], values[t]] for t in sorted(blocked) if t in values])
        except Exception as exc:  # shown in the UI; the session keeps running
            q.put({"type": "error", "msg": f"{type(exc).__name__}: {exc}"})
        finally:
            try:
                self._conv = None
                if override_roots is not None:
                    session.roots = roots
                    self.state.pop("roots", None)
                self.state["proc"] = None
                # Values learned this turn + any previously known tokens actually sent again this turn.
                with session.pseudo._lock:
                    val_map = dict(session.pseudo.value_of)
                with session._lock:
                    sent_all = set(getattr(session, "sent", ()))
                    sent_turn = set(getattr(session, "sent_this_turn", ())) | (sent_all - sent_before)
                    pre_reg = set(getattr(session, "_pre_registered", ()))
                    found = dict(getattr(session, "found_in", {}))
                    outbox_items = list(session.outbox)
                new_tokens = [t for t in val_map if t not in known_tokens and (t not in pre_reg or t in sent_turn)]
                tokens = [t for t in new_tokens + sorted(sent_turn - set(new_tokens)) if t in val_map]
                if tokens:
                    q.put({
                        "type": "privacy",
                        "items": [[t, val_map[t], found.get(t, ""), t in sent_turn or t in sent_all] for t in tokens],
                    })
                try:  # what this turn wrote to the audit log: the record of everything that left the Mac
                    entries = []
                    with app._AUDIT_LOCK:
                        cur_size = app.AUDIT_PATH.stat().st_size
                        if cur_size < audit_at:  # rotated to audit.jsonl.1 mid-turn
                            prev = app.AUDIT_PATH.with_name(app.AUDIT_PATH.name + ".1")
                            if prev.is_file() and prev.stat().st_size > audit_at:
                                with prev.open(encoding="utf-8", errors="replace") as pf:
                                    pf.seek(audit_at)
                                    for line in pf:
                                        if not line.strip():
                                            continue
                                        try:
                                            obj = json.loads(line)
                                        except ValueError:
                                            continue
                                        if isinstance(obj, dict):
                                            entries.append(obj)
                            audit_at = 0
                        with app.AUDIT_PATH.open(encoding="utf-8", errors="replace") as f:
                            f.seek(audit_at)
                            for line in f:
                                if not line.strip():
                                    continue
                                try:
                                    obj = json.loads(line)
                                except ValueError:
                                    continue
                                if isinstance(obj, dict):
                                    entries.append(obj)
                    q.put({"type": "audit", "path": str(app.AUDIT_PATH), "entries": entries})
                except OSError:
                    pass
                q.put({"type": "outbox", "items": outbox_items})
            finally:
                self._sink["q"] = None
                # Release busy BEFORE putting None so the next turn immediately after EOF never gets spurious 409/busy.
                self.busy.release()
                q.put(None)
