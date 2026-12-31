"""Read an XML or SOAP response: pick elements by path, ignore namespace prefixes, find a SOAP fault."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

import httpx2
import xmltodict

FAULT_FIELDS = ("code", "reason", "detail")


def parse_xml(response: httpx2.Response) -> ET.Element:
    """The root element of the body; refuses entity declarations."""
    body = response.content
    if re.search(rb"<!ENTITY", body):
        raise AssertionError(
            "Response body declares XML entities, which RFHTTPX does not expand. "
            "Check the service or read the body with Get Response Body."
        )
    try:
        return ET.fromstring(body)
    except ET.ParseError as exc:
        status = (
            ""
            if response.is_success
            else f" (the response was {response.status_code} {response.reason_phrase})"
        )
        raise AssertionError(
            f"Response body is not valid XML{status}: {exc}.\n"
            f"Content-Type : {response.headers.get('content-type', 'unknown')}\n"
            f"Body         : {response.text[:500]}"
        ) from exc


def _local(name: str) -> str:
    return name.rsplit("}", 1)[-1]


def strip_namespaces(root: ET.Element) -> ET.Element:
    """Rename every tag and attribute to its local name, so paths do not need prefixes."""
    for element in root.iter():
        if isinstance(element.tag, str):
            element.tag = _local(element.tag)
        if any(key.startswith("{") for key in element.attrib):
            element.attrib = {_local(key): value for key, value in element.attrib.items()}
    return root


def convert(element: ET.Element) -> Any:
    """Text for a plain element; a dictionary (``@attribute``, ``#text``, children) otherwise."""
    if not len(element) and not element.attrib:
        return (element.text or "").strip()
    parsed = xmltodict.parse(ET.tostring(element, encoding="unicode"))
    return next(iter(parsed.values()))


def select(
    root: ET.Element,
    path: str,
    namespaces: dict[str, str] | None = None,
    as_list: bool = False,
) -> Any:
    """Return what ``path`` finds: ``None`` for nothing, one value, or a list for several."""
    if namespaces is None:
        strip_namespaces(root)
    holder = ET.Element("#document")
    holder.append(root)
    text = path.strip()
    attribute = None
    if text.startswith("@"):
        text, attribute = "", text[1:]
    elif "/@" in text:
        text, _, attribute = text.rpartition("/@")
    try:
        if not text:
            found = [root]
        elif text.startswith("/"):
            found = holder.findall("." + text, namespaces)
        else:
            found = root.findall("./" + text, namespaces)
            if not found:
                found = holder.findall("./" + text, namespaces)
    except (SyntaxError, KeyError, TypeError) as exc:
        raise ValueError(f"'{path}' is not a valid XML path ({exc}).") from exc
    values: list[Any]
    if attribute is not None:
        key = attribute if namespaces is not None else _local(attribute)
        values = [e.attrib[key] for e in found if key in e.attrib]
    else:
        values = [convert(e) for e in found]
    if as_list:
        return values
    if not values:
        return None
    return values[0] if len(values) == 1 else values


def soap_fault(root: ET.Element) -> dict[str, Any] | None:
    """A SOAP 1.1 or 1.2 fault as ``code``, ``reason`` and ``detail``; ``None`` without one."""
    strip_namespaces(root)
    fault = next((e for e in root.iter("Fault")), None)
    if fault is None:
        return None

    def text(*names: str) -> str | None:
        for name in names:
            found = fault.find(f".//{name}") if name != "." else None
            if found is not None:
                return "".join(found.itertext()).strip()
        return None

    detail = fault.find("detail")
    if detail is None:
        detail = fault.find("Detail")
    return {
        "code": text("faultcode", "Code/Value", "Value"),
        "reason": text("faultstring", "Reason/Text", "Text"),
        "detail": convert(detail) if detail is not None else None,
    }
