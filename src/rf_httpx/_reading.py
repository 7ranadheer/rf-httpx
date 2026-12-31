"""Read a whole response: every Set-Cookie with its attributes, the redirect chain, a saved body."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx2

COOKIE_FIELDS = (
    "name",
    "value",
    "domain",
    "path",
    "expires",
    "max_age",
    "secure",
    "http_only",
    "same_site",
)


def parse_set_cookie(line: str) -> dict[str, Any]:
    """Split one ``Set-Cookie`` header into its name, value and attributes."""
    first, *attributes = line.split(";")
    name, _, value = first.partition("=")
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    cookie: dict[str, Any] = {
        "name": name.strip(),
        "value": value,
        "domain": None,
        "path": None,
        "expires": None,
        "max_age": None,
        "secure": False,
        "http_only": False,
        "same_site": None,
    }
    for item in attributes:
        key, _, text = item.partition("=")
        key, text = key.strip().lower(), text.strip()
        if key == "secure":
            cookie["secure"] = True
        elif key == "httponly":
            cookie["http_only"] = True
        elif key in ("domain", "path", "expires") and text:
            cookie[key] = text
        elif key == "samesite" and text:
            cookie["same_site"] = text
        elif key == "max-age":
            try:
                cookie["max_age"] = int(text)
            except ValueError:
                cookie["max_age"] = None
    return cookie


def set_cookies(response: httpx2.Response) -> list[dict[str, Any]]:
    return [parse_set_cookie(line) for line in response.headers.get_list("set-cookie")]


def redirect_chain(response: httpx2.Response) -> list[dict[str, Any]]:
    """Every hop that led to the response, then the response itself."""
    return [
        {
            "status": hop.status_code,
            "url": str(hop.url),
            "location": hop.headers.get("location"),
        }
        for hop in (*response.history, response)
    ]


def save_body(response: httpx2.Response, target: str | Path) -> Path:
    path = Path(target).expanduser()
    if path.is_dir():
        raise ValueError(
            f"'{path}' is a folder. Give the file name to write, such as {path}/report.pdf."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    return path.resolve()
