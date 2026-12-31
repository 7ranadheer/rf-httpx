"""Small JSON and XML query helpers for the acceptance suites.

They read a value out of a response body with a JMESPath expression (JSON) or a dotted path
(XML, ``soap:Envelope.soap:Body.GetPrice.Item``, ``slideshow.@title`` for an attribute).
"""

from __future__ import annotations

import jmespath
import xmltodict
from robot.api.deco import keyword, library


def query_json(data, path: str):
    return jmespath.search(path, data)


def query_xml_string(xml: str, path: str) -> str:
    node = xmltodict.parse(xml)
    for part in path.split("."):
        node = node[part]
    return node["#text"] if isinstance(node, dict) else str(node)


@library(scope="GLOBAL")
class query_helpers:
    @keyword("Query JSON")
    def query_json_keyword(self, data, path: str):
        return query_json(data, path)

    @keyword("Query XML String")
    def query_xml_string_keyword(self, xml: str, path: str) -> str:
        return query_xml_string(xml, path)
