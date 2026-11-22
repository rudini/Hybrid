"""Guard hook for the Antigravity CLI (agy): only the hybrid MCP tools and web search may run.

agy loads <workspace>/.agents/hooks.json; hybrid writes one into the empty workdir that points here.
  agy_hook.py <fetch_lock> <marker> pre         PreToolUse: decide one tool call (JSON on stdin and stdout)
  agy_hook.py <fetch_lock> <marker> invocation  PreInvocation: touch <marker>, so hybrid can tell that the
                                                hooks were loaded at all (it stops the run otherwise)

Runs with `python -I` and imports nothing from hybrid: it must work from any directory.
Deny by default: a tool not named here (file viewers, run_command, subagents, other MCP servers) is blocked.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HYBRID_TOOLS = ("list_files", "read_file", "ask_local")
# agy's own names for MCP tools are not documented; accept the bare name and server-prefixed forms.
_HYBRID = re.compile(r"(?:mcp[_:./-]+)?(?:hybrid[_:./-]+)?(" + "|".join(HYBRID_TOOLS) + r")")


def hybrid_tool(name: str) -> str | None:
    """The hybrid tool a tool name stands for, or None."""
    m = _HYBRID.fullmatch(name or "")
    return m.group(1) if m else None


def decide(name: str, locked: bool) -> tuple[str, str]:
    if hybrid_tool(name):
        return "auto_approve", ""
    if name == "search_web":
        return "auto_approve", ""
    if name == "read_url_content":
        if locked:
            return "deny", "Fetching web pages is off: file contents were shared in this conversation. Use search_web."
        return "auto_approve", ""
    return "deny", ("Not available in hybrid: you have no access to the user's files or a shell. "
                    "Use the hybrid tools list_files, read_file and ask_local, and search_web.")


def main() -> None:
    lock, marker, event = sys.argv[1], sys.argv[2], sys.argv[3]
    if event == "invocation":
        Path(marker).touch()
        print("{}")
        return
    try:
        call = json.load(sys.stdin).get("toolCall") or {}
    except ValueError:
        call = {}
    decision, reason = decide(str(call.get("name", "")), bool(lock) and Path(lock).exists())
    print(json.dumps({"decision": decision, **({"reason": reason} if reason else {})}))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # never fail open
        print(json.dumps({"decision": "deny", "reason": "hybrid guard hook failed"}))
