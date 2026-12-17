"""Veilo."""

import importlib.metadata
import re
from pathlib import Path


def version() -> str:
    """The installed version; from source, the one in pyproject.toml."""
    try:
        return importlib.metadata.version("veilo")
    except importlib.metadata.PackageNotFoundError:
        try:
            text = (Path(__file__).parent.parent / "pyproject.toml").read_text("utf-8")
        except OSError:
            return "?"
        m = re.search(r'^version = "([^"]+)"', text, re.MULTILINE)
        return m.group(1) if m else "?"
