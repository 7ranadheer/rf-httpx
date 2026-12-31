"""Assert JSON Match: subset and exact modes, ignored paths, order, tolerance and placeholders."""

from __future__ import annotations

import httpx2
import pytest

from rf_httpx._match import compare_json, parse_pattern, show
from rf_httpx.httpy import HTTPX


def diffs(actual, expected, **options):
    return compare_json(actual, expected, **options)


# ── subset and exact ─────────────────────────────────────────────────────────


def test_subset_allows_extra_keys_at_every_depth():
    actual = {"a": 1, "b": {"c": 2, "d": 3}, "e": 4}
    assert diffs(actual, {"a": 1, "b": {"c": 2}}) == []


def test_exact_reports_extra_keys_with_their_path():
    actual = {"a": 1, "b": {"c": 2, "d": 3}}
    assert diffs(actual, {"a": 1, "b": {"c": 2}}, mode="exact") == ["$.b.d: unexpected key"]


def test_missing_key_and_wrong_value_are_both_listed():
    out = diffs({"a": 1, "b": 2}, {"a": 9, "c": 3})
    assert out == ["$.a: expected 9, got 1", "$.c: missing (expected 3)"]


def test_type_mismatch_names_both_types():
    assert diffs({"a": "1"}, {"a": 1}) == ['$.a: expected number 1, got string "1"']


def test_true_is_not_one_and_null_is_not_empty():
    assert diffs({"a": True}, {"a": 1})
    assert diffs({"a": None}, {"a": ""})
    assert diffs({"a": 1}, {"a": True})


def test_int_and_float_with_equal_value_match():
    assert diffs({"a": 2.0}, {"a": 2}) == []


def test_object_expected_but_array_found():
    assert diffs({"a": [1]}, {"a": {"x": 1}}) == ["$.a: expected an object, got array [1]"]


# ── arrays ───────────────────────────────────────────────────────────────────


def test_arrays_compare_item_by_item_with_indexed_paths():
    out = diffs({"items": [{"id": 1}, {"id": 2}]}, {"items": [{"id": 1}, {"id": 3}]})
    assert out == ["$.items[1].id: expected 3, got 2"]


def test_array_length_must_match_when_ordered():
    assert diffs([1, 2, 3], [1, 2]) == ["$: expected 2 items, got 3"]


def test_ignore_order_matches_any_arrangement():
    assert diffs([3, 1, 2], [1, 2, 3], ignore_order=True) == []


def test_ignore_order_subset_lets_the_response_hold_more_items():
    assert diffs([1, 2, 3, 4], [4, 1], ignore_order=True) == []


def test_ignore_order_exact_needs_the_same_count():
    assert diffs([1, 2, 3], [1, 2], ignore_order=True, mode="exact") == [
        "$: expected 2 items, got 3"
    ]


def test_ignore_order_finds_a_full_assignment_when_a_wildcard_overlaps():
    actual = [{"id": 1}, {"id": 2}]
    assert diffs(actual, [{"id": "<any>"}, {"id": 1}], ignore_order=True) == []


def test_ignore_order_reports_the_closest_item_for_an_unmatched_one():
    out = diffs(
        [{"id": 1, "n": "a"}, {"id": 2, "n": "b"}], [{"id": 2, "n": "z"}], ignore_order=True
    )
    assert out[0].startswith("$[0]: no item in the array matches; the closest is item 1:")
    assert out[1] == '    $[1].n: expected "z", got "b"'  # the path names the actual item


def test_ignore_order_against_an_empty_array():
    assert diffs([], [1], ignore_order=True) == [
        "$: expected at least 1 items, got 0",
        "$[0]: no item to match with",
    ]


# ── ignore ───────────────────────────────────────────────────────────────────


def test_ignored_key_may_differ_or_be_absent():
    assert diffs({"id": 1, "n": 1}, {"id": 2, "n": 1}, ignore=["id"]) == []
    assert diffs({"n": 1}, {"id": 2, "n": 1}, ignore=["id"]) == []


def test_ignored_key_is_not_reported_as_unexpected_in_exact_mode():
    assert diffs({"id": 1, "n": 1}, {"n": 1}, mode="exact", ignore=["id"]) == []


def test_wildcard_and_double_wildcard_paths():
    actual = {"items": [{"id": 1, "at": "x"}, {"id": 2, "at": "y", "deep": {"at": "z"}}]}
    expected = {"items": [{"id": 1, "at": "?"}, {"id": 2, "at": "?", "deep": {"at": "?"}}]}
    assert diffs(actual, expected, ignore=["items[*].at"]) != []
    assert diffs(actual, expected, ignore=["**.at"]) == []
    assert diffs(actual, expected, ignore=["$.items[*].at", "items[1].deep.at"]) == []


def test_an_index_pattern_ignores_only_that_item():
    out = diffs([{"a": 1}, {"a": 1}], [{"a": 2}, {"a": 2}], ignore=["[0].a"])
    assert out == ["$[1].a: expected 2, got 1"]


def test_parse_pattern_forms():
    assert parse_pattern("$.items[*].id") == ("items", "*", "id")
    assert parse_pattern("**.etag") == ("**", "etag")
    assert parse_pattern("a[2]") == ("a", 2)
    with pytest.raises(ValueError, match="not a path to ignore"):
        parse_pattern("$")


def test_show_quotes_keys_that_are_not_plain_names():
    assert show(("a b", 0, "c")) == '$["a b"][0].c'


# ── tolerance ────────────────────────────────────────────────────────────────


def test_tolerance_accepts_close_numbers_only():
    assert diffs({"p": 9.994}, {"p": 10}, tolerance=0.01) == []
    assert diffs({"p": 9.9}, {"p": 10}, tolerance=0.01) == ["$.p: expected 10, got 9.9"]


def test_negative_tolerance_is_rejected():
    with pytest.raises(ValueError, match="cannot be negative"):
        diffs(1, 1, tolerance=-1)


# ── placeholders ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("placeholder", "good", "bad"),
    [
        ("<any>", {"x": 1}, None),
        ("<string>", "a", 1),
        ("<number>", 1.5, "1"),
        ("<integer>", 3, 3.5),
        ("<boolean>", False, 0),
        ("<array>", [], {}),
        ("<object>", {}, []),
        ("<uuid>", "123e4567-e89b-12d3-a456-426614174000", "nope"),
        ("<datetime>", "2026-12-20T10:30:00Z", "2026-12-20"),
        ("<date>", "2026-12-20", "20/12/2026"),
        ("<regex:A-\\d+>", "A-42", "A-x"),
    ],
)
def test_placeholder_accepts_its_kind_and_rejects_others(placeholder, good, bad):
    assert diffs({"v": good}, {"v": placeholder}) == []
    if placeholder != "<any>":
        out = diffs({"v": bad}, {"v": placeholder})
        assert out and out[0].startswith(f"$.v: expected {placeholder}")


def test_any_accepts_null_but_not_a_missing_key():
    assert diffs({"v": None}, {"v": "<any>"}) == []
    assert diffs({}, {"v": "<any>"}) == ['$.v: missing (expected "<any>")']


def test_missing_placeholder_requires_the_key_to_be_absent():
    assert diffs({"a": 1}, {"gone": "<missing>"}) == []
    assert diffs({"gone": 1}, {"gone": "<missing>"}) == ["$.gone: expected to be absent, got 1"]


def test_text_that_only_looks_like_a_placeholder_is_literal():
    assert diffs({"v": "a <any> b"}, {"v": "a <any> b"}) == []
    assert diffs({"v": "x"}, {"v": "a <any> b"})


def test_bad_regular_expression_is_a_value_error():
    with pytest.raises(ValueError, match="not a valid regular expression"):
        diffs({"v": "a"}, {"v": "<regex:(>"})


def test_mode_must_be_known():
    with pytest.raises(ValueError, match="mode must be one of"):
        diffs(1, 1, mode="loose")


# ── masking ──────────────────────────────────────────────────────────────────


def test_values_under_a_secret_key_are_masked_in_the_report():
    out = diffs({"user": {"password": "hunter2"}}, {"user": {"password": "other"}})
    assert out == ["$.user.password: expected ***redacted***, got ***redacted***"]


# ── the keyword ──────────────────────────────────────────────────────────────


def response(body):
    request = httpx2.Request("GET", "http://x.test/u")
    return httpx2.Response(200, json=body, request=request)


@pytest.fixture
def http():
    return HTTPX()


def test_keyword_passes_and_returns_the_value(http):
    resp = response({"items": [{"id": 1}], "n": 1})
    assert http.assert_json_match(resp, {"id": 1}, path="items[0]") == {"id": 1}


def test_keyword_accepts_a_parsed_value_and_json_text(http):
    assert http.assert_json_match({"a": 1, "b": 2}, '{"a": 1}') == {"a": 1, "b": 2}
    assert http.assert_json_match([1, 2], "[1, 2]") == [1, 2]


def test_keyword_failure_lists_every_difference(http):
    resp = response({"a": 1, "b": 2})
    with pytest.raises(AssertionError) as caught:
        http.assert_json_match(resp, {"a": 9, "b": 8})
    text = str(caught.value)
    assert "Response JSON does not match the expected value (mode=subset, 2 differences)" in text
    assert "$.a: expected 9, got 1" in text and "$.b: expected 8, got 2" in text


def test_keyword_failure_says_how_many_more_beyond_the_limit(http):
    body = {f"k{i}": i for i in range(30)}
    wrong = {f"k{i}": -1 for i in range(30)}
    with pytest.raises(AssertionError, match=r"30 differences[\s\S]*and 10 more"):
        http.assert_json_match(body, wrong)


def test_keyword_names_the_path_and_takes_a_custom_message(http):
    with pytest.raises(AssertionError, match=r"Response JSON items does not match"):
        http.assert_json_match({"items": [1]}, [2], path="items")
    with pytest.raises(AssertionError, match=r"^custom$"):
        http.assert_json_match({"a": 1}, {"a": 2}, message="custom")


def test_keyword_ignore_accepts_one_path_or_a_list(http):
    http.assert_json_match({"id": 1, "t": 5}, {"id": 2, "t": 5}, ignore="id")
    http.assert_json_match({"id": 1, "t": 5}, {"id": 2, "t": 6}, ignore=["id", "t"])


def test_keyword_rejects_bad_inputs_with_its_own_name(http):
    with pytest.raises(ValueError, match="Assert JSON Match: mode must be one of"):
        http.assert_json_match({}, {}, mode="loose")
    with pytest.raises(ValueError, match="Assert JSON Match: 'a b c' is not a valid path"):
        http.assert_json_match({}, {}, path="a b c")
    with pytest.raises(ValueError, match="Assert JSON Match: expected is not valid JSON"):
        http.assert_json_match({}, "{nope")
    with pytest.raises(ValueError, match="Assert JSON Match: tolerance"):
        http.assert_json_match({}, {}, tolerance=-1)


def test_keyword_on_a_response_without_json_says_so(http):
    request = httpx2.Request("GET", "http://x.test/u")
    resp = httpx2.Response(200, text="<html>", request=request)
    with pytest.raises(AssertionError, match="not valid JSON"):
        http.assert_json_match(resp, {})
