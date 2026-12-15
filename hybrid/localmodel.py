"""Built-in local model: an MLX model on this Mac, chosen for its memory, downloaded once and served on loopback.

Like the Privacy Gate, the model runs in its own process that hybrid starts. `python -m hybrid.localmodel` downloads
the pinned model from Hugging Face and runs `mlx_vlm.server` (OpenAI-compatible: chat, tool calls, images) behind a
random key on 127.0.0.1. Unlike the gate it does not stay resident: it holds many GB of memory, so it ends with
the hybrid process that started it.
"""
from __future__ import annotations

import json
import os
import platform
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from . import gate as gate_mod
from .core import _write_private_file

# One model family (Qwen, Apache-2.0, text + tool calls + images), one size per class of Mac.
# Pinned revisions, as for the gate model: a later push to the repo must not reach this Mac unseen.
# gb: download and memory for the weights. kv: bytes of KV cache per context token
#     (2 x layers x kv_heads x head_dim x 2 bytes; from each model's config.json).
TIERS = [
    {"name": "Qwen3.5 2B", "repo": "mlx-community/Qwen3.5-2B-4bit", "rev": "674aaa7240b91e8012fcad5d791b7dfe5ba90207", "gb": 1.7, "kv": 49_152},
    {"name": "Qwen3.5 9B", "repo": "mlx-community/Qwen3.5-9B-4bit", "rev": "8b2b98c00a6b4d291155e4890773ca8f769aee53", "gb": 6.0, "kv": 131_072},
    {"name": "Qwen3.8 27B", "repo": "mlx-community/Qwen3.8-27B-4bit", "rev": "b935172e4bb5dcd0543774a34748fb92422e3027", "gb": 16.1, "kv": 262_144},
    {"name": "Qwen3.6 35B-A3B", "repo": "mlx-community/Qwen3.6-35B-A3B-4bit", "rev": "38740b847e4cb78f352aba30aa41c76e08e6eb46", "gb": 20.4, "kv": 81_920},
    {"name": "Qwen3.5 122B-A10B", "repo": "mlx-community/Qwen3.5-122B-A10B-4bit", "rev": "e9c67b08899964be5fdd069bb1b4bc8907fe68f5", "gb": 69.6, "kv": 98_304},
]
CONTEXTS = (32_768, 16_384)  # tokens; read_file hands the model 20 000 characters at a time, plus the conversation
USABLE = 0.75    # share of the Mac's memory the model may use; the rest is for macOS and other apps
OVERHEAD_GB = 3.5  # MLX runtime and image encoder, plus the Privacy Gate model that runs beside it
STATE = gate_mod.HOME / "localmodel.json"
LOG = gate_mod.HOME / "localmodel.log"


def machine() -> tuple[float, float]:
    """(memory, free disk where models are stored) in GB."""
    ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1e9
    cache = Path(os.environ.get("HF_HOME") or Path.home() / ".cache/huggingface")
    while not cache.exists():
        cache = cache.parent
    return ram, shutil.disk_usage(cache).free / 1e9


def need_gb(tier: dict, ctx: int) -> float:
    return tier["gb"] + tier["kv"] * ctx / 1e9 + OVERHEAD_GB


def fitting(ram_gb: float, disk_gb: float, downloaded: frozenset[str] = frozenset()) -> list[tuple[dict, int]]:
    """Every model that fits this Mac, largest first, each with the largest context that still fits.
    A smaller context is preferred over a smaller model. A model already on disk needs no free disk."""
    out = []
    for tier in reversed(TIERS):
        if tier["repo"] not in downloaded and tier["gb"] * 1.1 > disk_gb:
            continue
        ctx = next((c for c in CONTEXTS if need_gb(tier, c) <= ram_gb * USABLE), None)
        if ctx:
            out.append((tier, ctx))
    return out


def pick(ram_gb: float, disk_gb: float, downloaded: frozenset[str] = frozenset()) -> tuple[dict, int] | None:
    """The recommended model: the largest that fits; None if none does."""
    return next(iter(fitting(ram_gb, disk_gb, downloaded)), None)


def _cache_dir(tier: dict) -> Path:
    from huggingface_hub.constants import HF_HUB_CACHE

    return Path(HF_HUB_CACHE) / ("models--" + tier["repo"].replace("/", "--"))


def downloaded_gb(tier: dict) -> float:
    blobs = _cache_dir(tier) / "blobs"
    return sum(f.stat().st_size for f in blobs.iterdir() if f.is_file()) / 1e9 if blobs.is_dir() else 0.0


def choices() -> list[tuple[dict, int]]:
    ram, disk = machine()
    return fitting(ram, disk, frozenset(t["repo"] for t in TIERS if downloaded_gb(t) >= t["gb"] * 0.98))


def choice(repo: str = "") -> tuple[dict, int] | None:
    """The model the user chose if it fits this Mac, else the recommended one."""
    fit = choices()
    return next((c for c in fit if c[0]["repo"] == repo), fit[0] if fit else None)


def _state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


_proc: subprocess.Popen | None = None  # the model process, if this hybrid started it


def _pid_alive(pid: int) -> bool:
    if _proc and _proc.pid == pid:  # our own child: poll() also reaps it, else a crashed one stays "alive" as a zombie
        return _proc.poll() is None
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def _health(st: dict) -> dict | None:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{st['port']}/health", headers={"Authorization": f"Bearer {st['key']}"})
        with urllib.request.urlopen(req, timeout=2) as r:
            return json.load(r)
    except (OSError, ValueError, KeyError):
        return None


def status(repo: str = "") -> dict:
    """What the settings dialog and the status row show. state: unsupported | none | off | downloading | loading | ready.
    models: every model that fits, the recommended one first."""
    ram, disk = machine()
    base = {"ram_gb": round(ram), "disk_gb": round(disk)}
    if sys.platform != "darwin" or platform.machine() != "arm64":
        return base | {"state": "unsupported"}
    picked = choice(repo)
    if not picked:
        return base | {"state": "none"}
    tier, ctx = picked
    base["models"] = [{"repo": t["repo"], "name": t["name"], "size_gb": t["gb"]} for t, _ in choices()]
    info = base | {"model": tier["name"], "repo": tier["repo"], "size_gb": tier["gb"], "ctx": ctx,
                   "need_gb": round(need_gb(tier, ctx), 1), "done_gb": round(min(downloaded_gb(tier), tier["gb"]), 1)}
    st = _state()
    if not st or not _pid_alive(st.get("pid")) or st.get("repo") != tier["repo"]:  # another model runs: this one is off
        return info | {"state": "off"}
    health = _health(st)
    if health and health.get("model_ready"):
        return info | {"state": "ready"}
    return info | {"state": "loading" if info["done_gb"] >= tier["gb"] * 0.98 else "downloading"}


def start(repo: str = "") -> None:
    """Start the model process if it is not running. Returns at once: download and load take minutes."""
    global _proc
    picked = choice(repo)
    if not picked or status()["state"] == "unsupported":
        raise RuntimeError("Kein eingebautes Modell passt auf diesen Mac (zu wenig Arbeitsspeicher oder Plattenplatz).")
    tier, ctx = picked
    st = _state()
    if st and _pid_alive(st.get("pid")):
        if st.get("repo") == tier["repo"]:
            return
        stop()  # the user chose another model: two would not fit in memory
    gate_mod.HOME.mkdir(mode=0o700, exist_ok=True)
    with socket.socket() as s:  # a free loopback port
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    key = secrets.token_urlsafe(32)
    env = {k: v for k, v in os.environ.items() if not k.startswith("HYBRID_")} | {"MLX_VLM_SERVER_API_KEY": key}
    fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as log:
        proc = _proc = subprocess.Popen([sys.executable, "-m", "hybrid.localmodel", tier["repo"], tier["rev"], str(port), str(ctx)],
                                stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=env, start_new_session=True)
    _write_private_file(STATE, json.dumps({"pid": proc.pid, "port": port, "key": key, "repo": tier["repo"], "ctx": ctx}))


def _is_our_localmodel_pid(pid: int) -> bool:
    """Confirm a PID is still a `hybrid.localmodel` process (guards against PID reuse while downloading/loading)."""
    try:
        r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=2)
        return r.returncode == 0 and "hybrid.localmodel" in r.stdout
    except (OSError, subprocess.SubprocessError):
        return False


_verified: tuple[int, float] | None = None  # (port, when): the listener was checked to be our model server


def _listener_pid(port: int) -> int | None:
    """PID of the process that listens on the loopback port (lsof on macOS)."""
    try:
        r = subprocess.run(["lsof", "-nP", f"-iTCP@127.0.0.1:{port}", "-sTCP:LISTEN", "-Fp"],
                           capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return None
    pids = [int(line[1:]) for line in r.stdout.splitlines() if line.startswith("p") and line[1:].isdigit()]
    return pids[0] if len(pids) == 1 else None


def _parent_pid(pid: int) -> int | None:
    try:
        r = subprocess.run(["ps", "-p", str(pid), "-o", "ppid="], capture_output=True, text=True, timeout=2)
        return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None
    except (OSError, subprocess.SubprocessError):
        return None


def ensure_ours(local_url: str) -> None:
    """Before file text goes to the built-in model: the port must still be the one of the running model process,
    and the process that listens on it must be the server that process started. Another local program that took
    the port (while the model was downloading, or after it stopped) never gets the text or the key."""
    global _verified
    from urllib.parse import urlparse

    port = urlparse(local_url).port
    st = _state()
    if not port or not st or st.get("port") != port or not _pid_alive(st.get("pid")):
        raise RuntimeError("Das eingebaute Modell läuft nicht mehr: bitte Veilo neu starten.")
    if _verified and _verified[0] == port and time.monotonic() - _verified[1] < 10:
        return
    listener, ancestors = _listener_pid(port), []
    pid = listener
    for _ in range(3):  # the server is a child (or a worker of one) of the model process
        pid = _parent_pid(pid) if pid else None
        ancestors.append(pid)
    if listener is None or st["pid"] not in ancestors or not _is_our_localmodel_pid(st["pid"]):
        raise RuntimeError("Am Port des eingebauten Modells antwortet ein anderes Programm: es bekommt nichts.")
    _verified = (port, time.monotonic())


def stop(own_only: bool = False) -> None:
    """Stop the model process. own_only: only if this hybrid started it (at exit), never one another instance uses."""
    global _proc
    st = _state()
    if own_only and _proc is None:
        return
    if _proc is not None and _proc.poll() is None:
        try:
            os.killpg(_proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            _proc.terminate()
        try:
            _proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(_proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                _proc.kill()
            _proc.wait(timeout=2)
        _proc = None
    elif st and _pid_alive(st.get("pid")) and (_health(st) is not None or _is_our_localmodel_pid(st["pid"])):
        # Signal a PID from state only when health check or command line confirms it is still our server (no PID reuse).
        try:
            os.killpg(st["pid"], signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                os.kill(st["pid"], signal.SIGTERM)
            except OSError:
                pass
    STATE.unlink(missing_ok=True)


def apply(cfg: dict) -> None:
    """Point cfg at the built-in model while local_mode is "builtin", and back at the saved network model otherwise.
    Only in memory: the saved address, model name and key of the network model wait in cfg["_network"]."""
    if "_network" in cfg:
        cfg.update(cfg.pop("_network"))
    cfg.pop("local_label", None)
    if cfg.get("local_mode") != "builtin":
        return
    start(cfg.get("local_builtin") or "")
    st = _state()
    cfg["_network"] = {k: cfg[k] for k in ("local_url", "local_model", "local_api_key")}
    name = next(t["name"] for t in TIERS if t["repo"] == st["repo"])  # shown instead of the snapshot path
    cfg.update(local_url=f"http://127.0.0.1:{st['port']}/v1", local_api_key=st["key"],
               local_model=str(_snapshot(st["repo"])), local_label=name)


def _snapshot(repo: str) -> Path:
    """Where the pinned revision lies in the Hugging Face cache; the server knows the model by this path."""
    tier = next(t for t in TIERS if t["repo"] == repo)
    return _cache_dir(tier) / "snapshots" / tier["rev"]


def _serve(repo: str, rev: str, port: str, ctx: str) -> int:
    """The model process: download (resumes where it stopped), then serve until the hybrid that started us is gone."""
    from huggingface_hub import snapshot_download

    parent = os.getppid()
    try:  # once cached, start without contacting Hugging Face
        path = snapshot_download(repo, revision=rev, local_files_only=True)
    except Exception:
        path = snapshot_download(repo, revision=rev)
    if os.getppid() != parent:
        return 0
    child = subprocess.Popen([sys.executable, "-m", "mlx_vlm.server", "--model", path, "--host", "127.0.0.1",
                              "--port", port, "--max-kv-size", ctx])
    stopping = False

    def _on_term(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, _on_term)
    while not stopping and child.poll() is None and os.getppid() == parent:
        time.sleep(0.5)
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)
    return child.returncode if child.returncode is not None else 0


if __name__ == "__main__":
    sys.exit(_serve(*sys.argv[1:5]))
