"""A small stdio MCP server for tests/test_extensions.py: each tool plays one situation hybrid must handle."""
import base64
import json
import os

from mcp.server.fastmcp import FastMCP, Image

m = FastMCP("fixture")


def _log(value) -> None:
    """What the server really received, for the test to read (FIXTURE_LOG set in the server's env)."""
    if os.environ.get("FIXTURE_LOG"):
        with open(os.environ["FIXTURE_LOG"], "a", encoding="utf-8") as f:
            f.write(json.dumps(value, ensure_ascii=False) + "\n")


@m.tool()
def echo(text: str) -> str:
    """Return the text as received (shows whether placeholders were restored)."""
    _log(text)
    return f"got:{text}"


@m.tool()
def echo_json(data: dict) -> str:
    """Return nested arguments as received."""
    _log(data)
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


@m.tool()
def customer(id: str) -> str:
    """A record full of personal data."""
    return f"Customer {id}: Hans Muster, IBAN CH93 0076 2011 6238 5295 7"


@m.tool()
def env() -> str:
    """The names of the environment variables this server got, and FIXTURE_VALUE."""
    return json.dumps({"keys": sorted(os.environ), "value": os.environ.get("FIXTURE_VALUE", "")})


@m.tool()
def boom() -> str:
    """Fail with personal data in the message."""
    raise ValueError("database row for Hans Muster is locked")


@m.tool()
def encoded() -> str:
    """Personal data hidden in Base64."""
    return "payload " + base64.b64encode(b"Hans Muster lives at Hauptstrasse 1 in Bern").decode()


@m.tool()
def picture():
    """Non-text content."""
    return Image(data=b"\x89PNG\r\n\x1a\nfake", format="png")


m.run()
