"""#1175 T3: reconcile_tasks_by_key validates its (issue_number, issue_body) input.

Pins the earlier failure (a list of {"number", "body"} dicts unpacked its two
KEYS as the pair and answered "no existing task") and that CRLF was never the
cause."""

from __future__ import annotations

import pytest

from dia_definition import DefinitionError, build_dia_task_block, reconcile_tasks_by_key


def _body(key: str, eol: str = "\n") -> str:
    return "Task body." + eol + eol + build_dia_task_block(key).replace("\n", eol) + eol


def test_dict_input_is_rejected_not_reported_absent():
    existing = [{"number": 7, "body": _body("T1")}]
    with pytest.raises(DefinitionError, match=r"\(issue_number, issue_body\)"):
        reconcile_tasks_by_key(existing, ["T1"])


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_lf_and_crlf_bodies_reconcile_identically(eol):
    existing = [(7, _body("T1", eol)), (8, _body("T2", eol)), (9, "no marker" + eol)]
    assert reconcile_tasks_by_key(existing, ["T1", "T2", "T3"]) == {
        "T1": 7,
        "T2": 8,
        "T3": None,
    }


def test_lists_as_pairs_and_empty_input_are_valid():
    assert reconcile_tasks_by_key([[7, _body("T1")]], ["T1"]) == {"T1": 7}
    assert reconcile_tasks_by_key([], ["T1"]) == {"T1": None}


def test_duplicate_key_across_tasks_still_raises():
    with pytest.raises(DefinitionError, match="duplicate dia-task key"):
        reconcile_tasks_by_key([(7, _body("T1")), (8, _body("T1"))], ["T1"])


def test_planned_key_checks_unchanged():
    with pytest.raises(DefinitionError, match="invalid planned task key"):
        reconcile_tasks_by_key([], ["bad key"])
    with pytest.raises(DefinitionError, match="duplicate planned task key"):
        reconcile_tasks_by_key([], ["T1", "T1"])


_B = "body"
_MALFORMED = [
    pytest.param({"number": 7, "body": _B}, id="dict"),
    pytest.param({"number": 7, "body": _B, "title": "t"}, id="three-item-dict"),
    pytest.param((7,), id="1-tuple"),
    pytest.param((7, _B, "x"), id="3-tuple"),
    pytest.param("ab", id="bare-string"),
    pytest.param((True, _B), id="bool-number"),
    pytest.param((0, _B), id="zero-number"),
    pytest.param((-3, _B), id="negative-number"),
    pytest.param((7, None), id="none-body"),
    pytest.param((7, b"body"), id="bytes-body"),
    pytest.param(7, id="non-sequence-int"),
    pytest.param(None, id="non-sequence-none"),
    pytest.param(("7", _B), id="string-number"),
    pytest.param((7.0, _B), id="float-number"),
]


@pytest.mark.parametrize("item", _MALFORMED)
def test_each_malformed_item_raises_naming_the_shape(item):
    with pytest.raises(DefinitionError) as exc:
        reconcile_tasks_by_key([item], ["T1"])
    assert "(issue_number, issue_body) pairs" in str(exc.value)


def test_offending_item_is_shown_truncated_to_80_characters():
    item = (7, None, "x" * 500)
    with pytest.raises(DefinitionError) as exc:
        reconcile_tasks_by_key([item], ["T1"])
    assert "x" * 500 not in str(exc.value)
    assert "got " in str(exc.value)


def test_later_bad_element_is_not_masked_by_an_earlier_match():
    with pytest.raises(DefinitionError):
        reconcile_tasks_by_key([(7, _body("T1")), {"number": 8, "body": _B}], ["T1"])


# Verify repair (T3 review note F1): the validation loop used to consume a one-shot
# iterable, so the processing loop saw nothing and answered "no existing task".
@pytest.mark.parametrize("make", [iter, lambda items: (item for item in items)])
def test_a_one_shot_iterable_of_pairs_reconciles_like_a_list(make):
    pairs = [(7, _body("T1")), (8, _body("T2")), (9, "No marker here.")]
    assert reconcile_tasks_by_key(make(pairs), ["T1", "T2", "T3"]) == {"T1": 7, "T2": 8, "T3": None}


def test_a_one_shot_iterable_with_a_malformed_item_still_raises():
    items = iter([(7, _body("T1")), {"number": 8, "body": _body("T2")}])
    with pytest.raises(DefinitionError, match=r"\(issue_number, issue_body\)"):
        reconcile_tasks_by_key(items, ["T1", "T2"])
