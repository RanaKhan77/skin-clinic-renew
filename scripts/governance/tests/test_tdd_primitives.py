"""T4 (#305) — TDD evidence primitives in dia_implement.

Behavior-exercising tests for classify_test_outcome,
detect_uncited_test_weakening, and scan_placeholders. Maps to AC1, AC3-AC4 and
the per-guard mutation rows (contracts C1-C4). Uses real captured pytest output.

AC2's `verify_test_precedes_impl` was deleted by Feature #443 / NR-4: the
machine-verified ancestry proof is replaced by a behavioural-RED INSTRUCTION in
`skills/implement/SKILL.md` that the independent reviewer reads off the diff.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dia_implement as di  # noqa: E402

# --- real captured pytest output fragments (boundary: producer=pytest) -----
GREEN_OUT = "collected 3 items\n\ntest_x.py ...   [100%]\n\n3 passed in 0.10s\n"
BEHAVIORAL_RED_OUT = (
    "collected 1 item\n\ntest_x.py F   [100%]\n\n"
    "=== FAILURES ===\n def test_thing():\n>   assert add(2, 2) == 5\nE   assert 4 == 5\n"
    "=== short test summary info ===\nFAILED test_x.py::test_thing - assert 4 == 5\n1 failed in 0.11s\n"
)
COLLECTION_ERR_OUT = (
    "==== ERRORS ====\n___ ERROR collecting test_x.py ___\n"
    "ModuleNotFoundError: No module named 'nope'\n"
    "!!! Interrupted: 1 error during collection !!!\n1 error in 0.05s\n"
)
ENV_ERR_OUT = (
    "collected 1 item\n\ntest_x.py E   [100%]\n\n=== ERRORS ===\n"
    "___ ERROR at setup of test_thing ___\n"
    "file conftest.py: fixture 'db' not found\n1 error in 0.06s\n"
)


# --- AC1: classify_test_outcome --------------------------------------------
def test_ac1_green():
    assert di.classify_test_outcome(GREEN_OUT, 0) == "green"


def test_ac1_behavioral_red():
    assert di.classify_test_outcome(BEHAVIORAL_RED_OUT, 1) == "behavioral-red"


def test_ac1_collection_error_not_red():
    # a collection/import error must NOT be classified as a behavioral RED
    assert di.classify_test_outcome(COLLECTION_ERR_OUT, 2) == "collection-error"


def test_ac1_env_error_not_red():
    assert di.classify_test_outcome(ENV_ERR_OUT, 1) == "env-error"


# --- AC3: detect_uncited_test_weakening ------------------------------------
OLD = "def test_a():\n    assert f() == 1\n    assert g() == 2\n"
WEAKER = "def test_a():\n    assert f() == 1\n"  # one assertion removed
SKIPPED = "@pytest.mark.skip\ndef test_a():\n    assert f() == 1\n    assert g() == 2\n"


def test_ac3_assertion_removed_flagged_when_uncited():
    findings = di.detect_uncited_test_weakening(OLD, WEAKER, citations=[])
    assert findings  # non-empty -> flagged


def test_ac3_skip_added_flagged_when_uncited():
    findings = di.detect_uncited_test_weakening(OLD, SKIPPED, citations=[])
    assert findings


def test_ac3_cited_weakening_allowed():
    findings = di.detect_uncited_test_weakening(OLD, WEAKER, citations=["R5"])
    assert findings == []


# --- AC4: scan_placeholders ------------------------------------------------
CLEAN = "def real():\n    return 1 + 1\n"
DIRTY = (
    "def a():\n    raise NotImplementedError\n\n"
    "def b():\n    ...\n\n"
    "# TODO: finish this\n"
    "# FIXME: broken\n"
    "@pytest.mark.skip\n"
    "@pytest.mark.xfail\n"
    "def test_z():\n    assert True\n"
)
EXPLAINED = "# TODO: deferred to #999  # placeholder-ok: tracked separately\nx = 1\n"


def test_ac4_clean_file_has_no_findings():
    assert di.scan_placeholders({"m.py": CLEAN}) == []


def test_ac4_flags_each_placeholder_kind():
    kinds = {f["kind"] for f in di.scan_placeholders({"m.py": DIRTY})}
    # AC4: every implemented placeholder kind must be detected
    assert {
        "not-implemented",
        "todo",
        "fixme",
        "placeholder-assert",
        "empty-stub",
        "unconditional-skip",
        "xfail",
    } <= kinds


def test_ac4_explained_marked_distinct_from_unexplained():
    findings = di.scan_placeholders({"m.py": EXPLAINED})
    assert findings and all(f["explained"] for f in findings)
    unexplained = di.scan_placeholders({"m.py": "# TODO: bare\n"})
    assert unexplained and not any(f["explained"] for f in unexplained)
