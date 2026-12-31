"""Walk a paginated list: Link headers, next URLs, cursors, page numbers and offsets."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import httpx2

from ._response import response_json

STYLES = ("link", "next_url", "cursor", "page", "offset")
_LINK = re.compile(r"<([^>]*)>\s*((?:;\s*[^;,]+)*)")


def link_next(response: httpx2.Response) -> str | None:
    """The URL of ``rel="next"`` in the ``Link`` header, resolved against the request URL."""
    for header in response.headers.get_list("link"):
        for target, attrs in _LINK.findall(header):
            rel = re.search(r'rel\s*=\s*"?([^";]+)"?', attrs)
            if rel and "next" in rel.group(1).lower().split():
                return str(response.url.join(target))
    return None


def origin(url: httpx2.URL) -> tuple[str, str, int | None]:
    return (url.scheme, url.host, url.port)


def walk(
    fetch: Callable[[Any, dict | None], httpx2.Response],
    url: str,
    *,
    style: str,
    items: str,
    search: Callable[[Any, str], Any],
    next_path: str,
    param: str,
    size_param: str,
    page_size: int,
    start: int,
    max_pages: int,
    max_items: int,
    params: dict | None,
) -> tuple[list[Any], int]:
    """Fetch pages until there are no more; returns the items and the number of pages."""
    found: list[Any] = []
    target: Any = url
    first: dict = dict(params or {})
    if page_size and style in ("page", "offset"):
        first[size_param] = page_size
    counter = start
    if style in ("page", "offset"):
        first[param] = counter
    query: dict | None = first
    seen_cursors: set[str] = set()
    for pages in range(1, max_pages + 1):
        response = fetch(target, query)
        body = response_json(response)
        page = search(body, items) if items else body
        if not isinstance(page, list):
            hint = (
                " Give items= the path to the list, such as items=data."
                if not items and isinstance(body, dict)
                else ""
            )
            raise AssertionError(
                f"Page {pages}: expected a list of items but found {type(page).__name__}.{hint}"
            )
        found.extend(page)
        if max_items and len(found) >= max_items:
            return found[:max_items], pages
        more = _more(style, response, body, page, search, next_path, page_size, seen_cursors, pages)
        if more is None:
            return found, pages
        if style in ("link", "next_url"):
            following = response.url.join(more)
            if origin(following) != origin(response.url):
                raise AssertionError(
                    f"The next page is at {following.host}, not {response.url.host}. "
                    "Pagination never follows a link to another host, so no request was sent there."
                )
            target = str(following)
            query = None
        elif style == "cursor":
            query = {**(query or {}), param: more}
        else:
            counter += 1 if style == "page" else len(page)
            query = {**(query or {}), param: counter}
    raise AssertionError(
        f"Stopped after max_pages={max_pages} and the server still has more. "
        f"Raise max_pages (fetched {len(found)} items so far)."
    )


def _more(
    style: str,
    response: httpx2.Response,
    body: Any,
    page: list,
    search: Callable[[Any, str], Any],
    next_path: str,
    page_size: int,
    seen: set[str],
    pages: int,
) -> Any:
    if style == "link":
        return link_next(response)
    if style in ("next_url", "cursor"):
        if not next_path:
            raise ValueError(
                f"Get All Pages: style={style} needs next_path, the path to the next value."
            )
        value = search(body, next_path)
        if value is None or value is False or value == "":
            return None
        if style == "cursor":
            if str(value) in seen:
                raise AssertionError(
                    f"The cursor '{value}' came back on page {pages + 1}: the server repeats a page."
                )
            seen.add(str(value))
        return value
    if not page:
        return None
    if page_size and len(page) < page_size:
        return None
    return True
