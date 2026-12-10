"""Focused W2 tests for dia_markers.py (#291): the shared fenced-block
primitive used by dia-review/dia-decision/dia-mode/dia-task."""

from __future__ import annotations

import pytest

from dia_markers import MarkerError, build_marker, extract_marker, find_fenced_blocks, strict_json_loads, try_extract_marker


def test_build_then_extract_round_trips():
    block = build_marker("dia-mode", {"v": 1, "mode": "fast-fix"})
    body = f"Some prose.\n\n{block}\n\nMore prose."
    assert try_extract_marker(body, "dia-mode") == {"v": 1, "mode": "fast-fix"}


def test_absent_marker_returns_none():
    assert try_extract_marker("no markers here", "dia-mode") is None


def test_extract_marker_raises_when_absent():
    with pytest.raises(MarkerError):
        extract_marker("no markers here", "dia-mode")


def test_ambiguous_two_blocks_fails_closed():
    body = (
        "```dia-review\n{\"a\":1}\n```\n\n"
        "```dia-review\n{\"a\":2}\n```"
    )
    with pytest.raises(MarkerError, match="ambiguous"):
        try_extract_marker(body, "dia-review")


def test_malformed_json_fails_closed():
    body = "```dia-review\n{not json\n```"
    with pytest.raises(MarkerError, match="not valid JSON"):
        try_extract_marker(body, "dia-review")


def test_non_object_json_fails_closed():
    body = "```dia-review\n[1,2,3]\n```"
    with pytest.raises(MarkerError, match="JSON object"):
        try_extract_marker(body, "dia-review")


def test_crlf_body_still_matches():
    body = "prose\r\n\r\n```dia-task\r\n{\"v\": 1, \"key\": \"W1\"}\r\n```\r\n"
    assert try_extract_marker(body, "dia-task") == {"v": 1, "key": "W1"}


def test_similar_tag_prefix_does_not_false_match():
    # A block tagged "dia-review-old" must never satisfy a lookup for "dia-review".
    body = "```dia-review-old\n{\"a\":1}\n```"
    assert find_fenced_blocks(body, "dia-review") == []


def test_find_fenced_blocks_returns_all_in_order():
    body = "```dia-task\n{\"k\":1}\n```\ntext\n```dia-task\n{\"k\":2}\n```"
    assert find_fenced_blocks(body, "dia-task") == ['{"k":1}', '{"k":2}']


# --- strict duplicate-key JSON rejection (correction 1) ----------------------

def test_strict_json_loads_rejects_duplicate_top_level_key():
    with pytest.raises(ValueError, match="duplicate key"):
        strict_json_loads('{"v":1,"v":2}')


def test_strict_json_loads_rejects_duplicate_key_in_nested_object():
    with pytest.raises(ValueError, match="duplicate key"):
        strict_json_loads('{"a":{"x":1,"x":2}}')


def test_strict_json_loads_rejects_duplicate_key_even_with_same_value():
    with pytest.raises(ValueError, match="duplicate key"):
        strict_json_loads('{"v":1,"v":1}')


def test_strict_json_loads_accepts_well_formed_object():
    assert strict_json_loads('{"a":1,"b":2}') == {"a": 1, "b": 2}


def test_try_extract_marker_rejects_duplicate_key_generic_tag():
    body = '```dia-mode\n{"v":1,"v":1,"mode":"fast-fix"}\n```'
    with pytest.raises(MarkerError, match="not valid JSON"):
        try_extract_marker(body, "dia-mode")
