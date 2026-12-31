"""Get Response XML and Get SOAP Fault on plain XML and on SOAP 1.1 and 1.2 envelopes."""

from __future__ import annotations

import httpx2
import pytest
from assertionengine import AssertionOperator as Op

from rf_httpx.httpy import HTTPX

from .test_http_requests import connect, get

ORDER = (
    b"<order id='9' status='open'><line sku='A1'>2</line><line sku='B2' gift='yes'>5</line>"
    b"<note>rush</note><ship><city>Ottawa</city></ship></order>"
)
SOAP11 = b"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/" xmlns:u="urn:users">
  <soap:Body>
    <u:GetUserResponse>
      <u:Name>Alice</u:Name>
      <u:Age>30</u:Age>
      <u:Role id="r1">admin</u:Role>
      <u:Role id="r2">auditor</u:Role>
    </u:GetUserResponse>
  </soap:Body>
</soap:Envelope>"""
FAULT11 = b"""<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><s:Fault>
  <faultcode>s:Client</faultcode><faultstring>Invalid account</faultstring>
  <detail><code>E42</code></detail></s:Fault></s:Body></s:Envelope>"""
FAULT12 = b"""<env:Envelope xmlns:env="http://www.w3.org/2003/05/soap-envelope"><env:Body><env:Fault>
  <env:Code><env:Value>env:Sender</env:Value></env:Code>
  <env:Reason><env:Text xml:lang="en">Bad input</env:Text></env:Reason>
  <env:Detail><why>empty</why></env:Detail></env:Fault></env:Body></env:Envelope>"""


@pytest.fixture
def http():
    return HTTPX()


def xml(body, status=200):
    return httpx2.Response(status, headers=[("Content-Type", "text/xml")], content=body)


def fetch(http, body, status=200):
    connect(http, xml(body, status))
    return get(http)


# ── Get Response XML ─────────────────────────────────────────────────────────


def test_text_attribute_and_dictionary_results(http):
    resp = fetch(http, ORDER)
    assert http.get_response_xml(resp, "note") == "rush"
    assert http.get_response_xml(resp, "order/@id") == "9"
    assert http.get_response_xml(resp, "@status") == "open"
    assert http.get_response_xml(resp, "ship") == {"city": "Ottawa"}
    assert http.get_response_xml(resp, "ship/city") == "Ottawa"


def test_several_matches_give_a_list_and_one_gives_a_value(http):
    resp = fetch(http, ORDER)
    lines = http.get_response_xml(resp, "line")
    assert lines == [{"@sku": "A1", "#text": "2"}, {"@sku": "B2", "@gift": "yes", "#text": "5"}]
    assert http.get_response_xml(resp, "line/@sku") == ["A1", "B2"]
    assert http.get_response_xml(resp, "line[@sku='A1']/@sku") == "A1"


def test_predicates_descendants_and_absolute_paths(http):
    resp = fetch(http, ORDER)
    assert http.get_response_xml(resp, "//city") == "Ottawa"
    assert http.get_response_xml(resp, "/order/note") == "rush"
    assert http.get_response_xml(resp, "//line[@sku='B2']/@gift") == "yes"
    assert http.get_response_xml(resp, "order/line[2]/@sku") == "B2"


def test_nothing_found_is_none_and_as_list_is_empty(http):
    resp = fetch(http, ORDER)
    assert http.get_response_xml(resp, "missing") is None
    assert http.get_response_xml(resp, "missing", as_list=True) == []
    assert http.get_response_xml(resp, "note", as_list=True) == ["rush"]


def test_whole_document_as_a_dictionary(http):
    doc = http.get_response_xml(fetch(http, ORDER))
    assert doc["@id"] == "9"
    assert doc["note"] == "rush"


def test_namespace_prefixes_are_ignored_by_default(http):
    resp = fetch(http, SOAP11)
    assert http.get_response_xml(resp, "Body/GetUserResponse/Name") == "Alice"
    assert http.get_response_xml(resp, "Envelope/Body/GetUserResponse/Age") == "30"
    assert http.get_response_xml(resp, "//Role/@id") == ["r1", "r2"]
    assert http.get_response_xml(resp, "//Role", as_list=True)[0] == {"@id": "r1", "#text": "admin"}


def test_explicit_namespaces_use_the_prefixes_given(http):
    resp = fetch(http, SOAP11)
    ns = {"s": "http://schemas.xmlsoap.org/soap/envelope/", "u": "urn:users"}
    assert http.get_response_xml(resp, "s:Body/u:GetUserResponse/u:Name", namespaces=ns) == "Alice"
    assert http.get_response_xml(resp, "Body/GetUserResponse/Name", namespaces=ns) is None


def test_inline_assertions_and_type_conversion(http):
    resp = fetch(http, SOAP11)
    http.get_response_xml(resp, "//Name", Op["=="], "Alice")
    http.get_response_xml(resp, "//Name", Op.contains, "lic")
    assert http.get_response_xml(resp, "//Age") == "30"
    with pytest.raises(AssertionError, match=r"Response XML //Name.*Alice.*Bob"):
        http.get_response_xml(resp, "//Name", Op["=="], "Bob")
    with pytest.raises(AssertionError, match="not valid XML"):
        http.get_response_xml(fetch(http, b"not xml"), "x")


def test_a_bad_path_is_a_value_error(http):
    with pytest.raises(ValueError, match="is not a valid XML path"):
        http.get_response_xml(fetch(http, ORDER), "line[")


def test_invalid_body_names_the_status_and_content_type(http):
    resp = fetch(http, b"<html><p>oops", 502)
    with pytest.raises(
        AssertionError, match=r"not valid XML \(the response was 502[\s\S]*Content-Type : text/xml"
    ):
        http.get_response_xml(resp)


def test_entity_declarations_are_refused(http):
    body = b'<!DOCTYPE a [<!ENTITY x "boom">]><a>&x;</a>'
    with pytest.raises(AssertionError, match="declares XML entities"):
        http.get_response_xml(fetch(http, body))


def test_encoding_declaration_in_the_body_is_honoured(http):
    body = '<?xml version="1.0" encoding="iso-8859-1"?><a>caf\u00e9</a>'.encode("iso-8859-1")
    assert http.get_response_xml(fetch(http, body), "/a") == "caf\u00e9"


def test_non_response_is_a_type_error(http):
    with pytest.raises(TypeError, match="Get Response XML"):
        http.get_response_xml("<a/>")


# ── Get SOAP Fault ───────────────────────────────────────────────────────────


def test_soap_1_1_fault(http):
    resp = fetch(http, FAULT11, 500)
    fault = http.get_soap_fault(resp)
    assert fault == {"code": "s:Client", "reason": "Invalid account", "detail": {"code": "E42"}}
    http.get_soap_fault(resp, "reason", Op.contains, "Invalid")


def test_soap_1_2_fault(http):
    fault = http.get_soap_fault(fetch(http, FAULT12, 500))
    assert fault == {"code": "env:Sender", "reason": "Bad input", "detail": {"why": "empty"}}


def test_no_fault_is_none_and_can_be_asserted(http):
    resp = fetch(http, SOAP11)
    assert http.get_soap_fault(resp) is None
    http.get_soap_fault(resp, "", Op["=="], None)
    assert http.get_soap_fault(resp, "reason") is None


def test_fault_failure_names_the_field_and_a_bad_field_is_rejected(http):
    resp = fetch(http, FAULT11, 500)
    with pytest.raises(AssertionError, match="SOAP fault reason"):
        http.get_soap_fault(resp, "reason", Op["=="], "Other")
    with pytest.raises(ValueError, match="field must be one of code, reason, detail"):
        http.get_soap_fault(resp, "faultstring")
