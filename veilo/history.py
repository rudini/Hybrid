"""Local-only persistent conversation history stored under ~/.veilo/conversations/ (0o700 dir, 0o600 files)."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from . import gate as gate_mod
from .core import _write_private_file

CONV_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MAX_CONVERSATIONS = 100
_MARKED = re.compile(r"\ue000[^\ue002\ue001]*\ue002([^\ue001]*)\ue001")
_LOCK = threading.Lock()

# Optional override for tests
HISTORY_DIR: Path | None = None


def history_dir() -> Path:
    return HISTORY_DIR if HISTORY_DIR is not None else gate_mod.HOME / "conversations"


def _strip_marks(text: str) -> str:
    return _MARKED.sub(r"\1", text or "")


def _valid_id(conv_id: str) -> bool:
    return bool(isinstance(conv_id, str) and CONV_ID_RE.fullmatch(conv_id))


def _conv_path(conv_id: str) -> Path:
    if not _valid_id(conv_id):
        raise ValueError("invalid conversation id")
    d = history_dir()
    p = (d / f"{conv_id}.json").resolve()
    if not p.is_relative_to(d.resolve()):
        raise ValueError("invalid conversation path")
    return p


def _ensure_dir() -> Path:
    d = history_dir()
    d.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    d.mkdir(mode=0o700, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def _prune_old(max_age_days: int | None = None) -> None:
    d = history_dir()
    if not d.is_dir():
        return
    files = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    too_old = time.time() - max_age_days * 86400 if max_age_days else None
    for old in [f for i, f in enumerate(files) if i >= MAX_CONVERSATIONS or (too_old and f.stat().st_mtime < too_old)]:
        try:
            old.unlink()
        except OSError:
            pass


def save_turn(
    conv_id: str,
    question: str,
    answer: str,
    *,
    local_only: bool = False,
    cloud: str = "",
    model: str = "",
    known: list[list[str]] | None = None,
    known_blocked: list[list[str]] | None = None,
    max_age_days: int | None = None,
) -> dict | None:
    """Append a completed turn to the conversation's local JSON file (0o600)."""
    if not _valid_id(conv_id):
        return None
    q_clean = _strip_marks(question).strip()
    a_clean = _strip_marks(answer).strip()
    if not q_clean and not a_clean:
        return None
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    with _LOCK:
        _ensure_dir()
        p = _conv_path(conv_id)
        data: dict | None = None
        if p.is_file():
            try:
                loaded = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and isinstance(loaded.get("turns"), list):
                    data = loaded
            except (OSError, ValueError):
                data = None
        if data is None:
            title = " ".join(q_clean.split())[:80] or "Gespräch"
            data = {
                "id": conv_id,
                "title": title,
                "created_at": now,
                "updated_at": now,
                "local_only": bool(local_only),
                "turns": [],
            }
        data["updated_at"] = now
        if not local_only:
            data["local_only"] = False
        data["turns"].append({
            "ts": now,
            "question": q_clean,
            "answer": a_clean,
            "local_only": bool(local_only),
            "cloud": cloud,
            "model": model,  # with OpenCode the model names the provider: context goes back only to the same one
        })
        # [label, value] of the private values this conversation used. The file holds them in the answers anyway;
        # listed, a resumed conversation can make them known to the gate again before anything goes to a cloud.
        seen = [list(k) for k in data.get("known", []) if isinstance(k, list) and len(k) == 2]
        data["known"] = seen + [list(k) for k in (known or []) if list(k) not in seen]
        seen_blocked = [list(k) for k in data.get("known_blocked", []) if isinstance(k, list) and len(k) == 2]
        merged_blocked = seen_blocked + [list(k) for k in (known_blocked or []) if list(k) not in seen_blocked]
        if merged_blocked:
            data["known_blocked"] = merged_blocked
        _write_private_file(p, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        _prune_old(max_age_days)
        return data


def load_conversation(conv_id: str) -> dict | None:
    """Load a saved conversation by id, or None if not found/invalid."""
    if not _valid_id(conv_id):
        return None
    with _LOCK:
        p = _conv_path(conv_id)
        if not p.is_file():
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict) or not isinstance(data.get("turns"), list):
            return None
        return data


def shareable_turns(data: dict, cfg: dict) -> list[dict]:
    """The saved turns that go back to the configured cloud AI as context when this conversation continues.
    Private-mode turns never go to a cloud, and neither does what an earlier turn sent to another cloud."""
    return [t for t in data.get("turns", [])
            if not t.get("local_only") and t.get("cloud") == cfg.get("cloud")
            and t.get("model", "") == str(cfg.get("cloud_model") or "")]


def fetch_locked(data: dict, cfg: dict) -> bool:
    """True when continuing this conversation limits the web for the cloud AI (app.web_when_locked): the saved
    answers it gets may hold file contents."""
    return bool(shareable_turns(data, cfg))


def list_conversations(limit: int = MAX_CONVERSATIONS, max_age_days: int | None = None) -> list[dict]:
    """Return metadata for saved conversations, newest first (pruning expired conversations if max_age_days is set)."""
    with _LOCK:
        d = history_dir()
        if not d.is_dir():
            return []
        if max_age_days:
            _prune_old(max_age_days)
        items: list[dict] = []
        for p in sorted(d.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            if not _valid_id(p.stem):
                continue
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict) or not isinstance(data.get("turns"), list):
                continue
            items.append({
                "id": p.stem,  # the file name is what delete and open use; an "id" inside the file could disagree
                "title": str(data.get("title") or p.stem)[:80],
                "created_at": str(data.get("created_at") or ""),
                "updated_at": str(data.get("updated_at") or ""),
                "local_only": bool(data.get("local_only")),
                "turn_count": len(data["turns"]),
            })
            if len(items) >= limit:
                break
        return items


def delete_conversation(conv_id: str) -> bool:
    """Delete a single saved conversation. Returns True if removed."""
    if not _valid_id(conv_id):
        return False
    with _LOCK:
        p = _conv_path(conv_id)
        try:
            p.unlink()
            return True
        except FileNotFoundError:
            return False


def clear_history() -> int:
    """Delete all saved conversations. Returns the number of deleted files."""
    with _LOCK:
        d = history_dir()
        if not d.is_dir():
            return 0
        (d.parent / "tui_history").unlink(missing_ok=True)  # prompts an older version kept; "delete all" means these too
        n = 0
        for p in d.glob("*.json"):
            try:
                p.unlink()
                n += 1
            except OSError:
                pass
        return n
