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

HYBRID_TOOLS = ("list_files", "read_file", "ask_local", "mcp_tools", "mcp_call", "load_skill")
# Direct / prefixed MCP tool names. Bare "read_file" is intentionally excluded because agy's own built-in
# local file reader is also named "read_file" and must never read arbitrary user files.
_HYBRID_PREFIXED = re.compile(r"(?:mcp[_:./-]+)?hybrid[_:./-]+(" + "|".join(HYBRID_TOOLS) + r")")
_HYBRID_BARE = {"list_files", "ask_local"}
_MCP_SCHEMA_DIRS = (
    Path.home() / ".gemini" / "antigravity-cli" / "mcp" / "hybrid",
    Path.home() / ".gemini" / "antigravity" / "mcp" / "hybrid",
    Path.home() / ".gemini" / "antigravity-ide" / "mcp" / "hybrid",
)


_DESCRIPTIVE_KEYS = {"toolaction", "toolsummary"}  # agy's own labels for a call, shown to the user, never read


def _single_str_arg(args: dict, aliases: tuple[str, ...]) -> str | None:
    """Return the single unambiguous string value across case-insensitive key aliases, or None if missing/conflicting."""
    wanted = {a.casefold() for a in aliases}
    found = [v for k, v in args.items() if isinstance(k, str) and k.casefold() in wanted]
    if len(found) != 1 or not isinstance(found[0], str) or not found[0]:
        return None
    return found[0]


def _is_hybrid_schema_read(name: str, args: dict | None) -> bool:
    """agy stores lazy MCP tool schemas under ~/.gemini/antigravity*/mcp/hybrid/*.{json,md} and reads them
    with its built-in read_file before calling call_mcp_tool. Allow ONLY those schema files, nothing else."""
    if name != "read_file" or not isinstance(args, dict):
        return False
    aliases = ("Path", "path", "AbsolutePath", "file_path")
    raw = _single_str_arg(args, aliases)
    if not raw:
        return False
    # Every other argument must be harmless: a second key that names a file (TargetFile, uri, …) could be the one
    # agy actually reads, so any other string that looks like a path or URI denies the call.
    wanted = {a.casefold() for a in aliases}
    for k, v in args.items():
        if isinstance(k, str) and (k.casefold() in wanted or k.casefold() in _DESCRIPTIVE_KEYS):
            continue
        if isinstance(v, (dict, list)) or (isinstance(v, str) and re.search(r"[/\\~]|^[A-Za-z]:|://", v)):
            return False
    try:
        resolved = Path(raw).expanduser().resolve()
    except OSError:
        return False
    if resolved.suffix.lower() not in (".json", ".md"):
        return False
    for base in _MCP_SCHEMA_DIRS:
        try:
            if resolved.is_relative_to(base.resolve()):
                return True
        except OSError:
            continue
    return False


def hybrid_tool_call(name: str, args: dict | None = None) -> tuple[str, dict] | None:
    """If (name, args) invokes one of hybrid's MCP tools (eagerly or via agy's call_mcp_tool),
    return (bare_tool_name, tool_arguments); otherwise return None."""
    if name == "call_mcp_tool" and isinstance(args, dict):
        server = _single_str_arg(args, ("ServerName", "server_name", "server"))
        tool = _single_str_arg(args, ("ToolName", "tool_name", "tool"))
        if server == "hybrid" and tool in HYBRID_TOOLS:
            inner = args.get("Arguments") if "Arguments" in args else args.get("arguments")
            return str(tool), inner if isinstance(inner, dict) else {}
        return None
    if name in _HYBRID_BARE:
        return name, args if isinstance(args, dict) else {}
    m = _HYBRID_PREFIXED.fullmatch(name or "")
    if m:
        return m.group(1), args if isinstance(args, dict) else {}
    return None


def hybrid_tool(name: str, args: dict | None = None) -> str | None:
    """The hybrid tool a tool call stands for, or None."""
    hit = hybrid_tool_call(name, args)
    return hit[0] if hit else None


def decide(name: str, locked: bool, args: dict | None = None, strict: bool = False) -> tuple[str, str, list[str]]:
    """Return (decision, reason, permission_overrides) for one agy PreToolUse call."""
    if tool := hybrid_tool(name, args):
        return "allow", "", [f"mcp(hybrid/{tool})"]
    if _is_hybrid_schema_read(name, args):
        return "allow", "", []
    if name == "search_web":
        if strict and locked:
            return "deny", "Web search is off in strict privacy mode: file contents were shared in this conversation.", []
        return "allow", "", []
    if name == "read_url_content":
        if locked:
            return "deny", "Fetching web pages is off: file contents were shared in this conversation. Use search_web.", []
        return "allow", "", []
    return (
        "deny",
        "Not available in hybrid: you have no access to the user's files or a shell. "
        "Use the hybrid tools list_files, read_file and ask_local, and search_web.",
        [],
    )


def main() -> None:
    lock, marker, event = sys.argv[1], sys.argv[2], sys.argv[3]
    strict = len(sys.argv) > 4 and sys.argv[4] == "strict"
    if event == "invocation":
        Path(marker).touch()
        print("{}")
        return
    try:
        call = json.load(sys.stdin).get("toolCall") or {}
    except ValueError:
        call = {}
    name = str(call.get("name", ""))
    args = call.get("args") if isinstance(call.get("args"), dict) else {}
    decision, reason, overrides = decide(name, bool(lock) and Path(lock).exists(), args, strict=strict)
    out: dict = {"decision": decision}
    if reason:
        out["reason"] = reason
    if overrides:
        out["permissionOverrides"] = overrides
    print(json.dumps(out))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # never fail open
        print(json.dumps({"decision": "deny", "reason": "hybrid guard hook failed"}))
