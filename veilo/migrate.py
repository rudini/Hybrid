"""One-time move of the data of the former project name "hybrid" to Veilo's places.

~/.config/hybrid (settings, API key, skills) becomes ~/.config/veilo, ~/.hybrid (audit log, history, state of the
background processes) becomes ~/.veilo, and the key in .env is renamed from HYBRID_LOCAL_API_KEY to
VEILO_LOCAL_API_KEY. Nothing is merged: a folder moves only while the new one does not exist yet.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
from pathlib import Path

OLD_ENV_KEY = "HYBRID_LOCAL_API_KEY"


def _stop_old_processes(old_home: Path) -> None:
    """The Privacy Gate and the built-in model of an older install still write to ~/.hybrid: stop them first."""
    sock = old_home / "gate.sock"
    if sock.exists():
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(5)
                s.connect(str(sock))
                s.sendall(json.dumps({"stop": True}).encode() + b"\n")
                s.recv(1024)
        except OSError:
            pass
    try:
        pid = int(json.loads((old_home / "localmodel.json").read_text())["pid"])
        r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=2)
        if r.returncode == 0 and "hybrid.localmodel" in r.stdout:  # only our old model server, never a reused PID
            os.killpg(pid, signal.SIGTERM)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        pass


def migrate(home: Path | None = None) -> list[str]:
    """Move the old folders once; returns what was moved (for a note on stderr)."""
    home = home or Path.home()
    moved = []
    old_home, new_home = home / ".hybrid", home / ".veilo"
    if old_home.is_dir() and not new_home.exists():
        _stop_old_processes(old_home)
        old_home.rename(new_home)
        moved.append(f"{old_home} -> {new_home}")
    old_cfg, new_cfg = home / ".config/hybrid", home / ".config/veilo"
    if old_cfg.is_dir() and not new_cfg.exists():
        old_cfg.rename(new_cfg)
        moved.append(f"{old_cfg} -> {new_cfg}")
    env = new_cfg / ".env"
    if env.is_file():
        text = env.read_text()
        if OLD_ENV_KEY in text:
            from .core import ENV_KEY, _write_private_file
            _write_private_file(env, text.replace(OLD_ENV_KEY, ENV_KEY))
    return moved
