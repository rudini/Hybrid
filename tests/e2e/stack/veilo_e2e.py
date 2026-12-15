"""Starts the real Veilo (`hybrid --ui` or `hybrid --tui`) for one acceptance-test scenario.

Only three things are stand-ins, everything else is the shipped code:
- the Privacy Gate's model (PII-Tracer, 1.2 GB): `StandInGate` finds the names and addresses the scenario lists and runs
  the real fixed patterns and rules (`gate.prepare`);
- the local model: an OpenAI-compatible server on loopback (`local_model.py`);
- the cloud CLIs (`claude`, `codex`, `opencode`, `agy`) and the macOS folder picker (`osascript`): scripts in the
  scenario's `bin/` that do what the scenario's `.e2e/cloud.json` and `.e2e/picker.txt` say (`fake_cloud.py`).

Usage: veilo_e2e.py <scenario-dir> --ui|--tui [hybrid arguments ...]
The scenario dir holds `home/` (HOME: config, ~/.hybrid, the user's folders) and `.e2e/` (what the stand-ins do and
what they saw). With --ui the URL is printed as `hybrid UI: <url>` on stderr, as the macOS app reads it.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

STACK = Path(__file__).resolve().parent
REPO = STACK.parents[2]


CLOUD_CLIS = ("claude", "codex", "opencode", "agy", "osascript")


def _sealed_path(bin_dir: Path) -> str:
    """PATH with the stand-ins first and without any directory that holds a real cloud CLI: a scenario where one is
    "not installed" must not reach the real service (or anything else outside this machine)."""
    keep = [d for d in os.environ.get("PATH", "").split(os.pathsep)
            if d and not any((Path(d) / name).exists() for name in CLOUD_CLIS)]
    return os.pathsep.join([str(bin_dir), *keep])


def _write_shims(scenario: Path) -> Path:
    """Executable stand-ins on PATH, each running fake_cloud.py with this Python."""
    bin_dir = scenario / "bin"
    bin_dir.mkdir(exist_ok=True)
    cloud = json.loads((scenario / ".e2e/cloud.json").read_text()) if (scenario / ".e2e/cloud.json").exists() else {}
    missing = set(cloud.get("missing_clis") or [])
    for name in CLOUD_CLIS:
        shim = bin_dir / name
        if name in missing:
            shim.unlink(missing_ok=True)
            continue
        shim.write_text(f"#!/bin/sh\nexec {sys.executable} {STACK / 'fake_cloud.py'} {name} \"$@\"\n")
        shim.chmod(0o755)
    return bin_dir


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{json.dumps(k)} = {_toml_value(x)}" for k, x in v.items()) + "}"
    return json.dumps(str(v))


def main() -> None:
    scenario = Path(sys.argv[1]).resolve()
    args = sys.argv[2:]
    home = scenario / "home"
    e2e = scenario / ".e2e"
    home.mkdir(parents=True, exist_ok=True)
    e2e.mkdir(exist_ok=True)
    os.environ["HOME"] = str(home)  # before hybrid is imported: config, ~/.hybrid and the suggested folders live here
    os.environ["VEILO_E2E"] = str(e2e)
    os.environ["PATH"] = _sealed_path(_write_shims(scenario))
    sys.path.insert(0, str(REPO))
    sys.path.insert(0, str(STACK))

    import local_model

    setup = json.loads((e2e / "setup.json").read_text()) if (e2e / "setup.json").exists() else {}
    cfg = {"local_url": local_model.start(e2e), "local_model": "mock-local-7b", **(setup.get("config") or {})}
    if cfg.get("local_url") == "unreachable":  # a local server that is not running
        cfg["local_url"] = "http://127.0.0.1:9/v1"
    config_path = home / ".config/hybrid/config.toml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text("".join(f"{k} = {_toml_value(v)}\n" for k, v in cfg.items()))
    config_path.chmod(0o600)

    from hybrid import app, gate as gate_mod
    from stand_in_gate import StandInGate

    gate_mod.Gate = StandInGate  # app.main() builds the gate through the module
    sys.argv = ["hybrid", *args]
    app.main()


if __name__ == "__main__":
    main()
