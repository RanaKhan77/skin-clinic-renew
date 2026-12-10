"""F443-R4 (#458) — NR-7: the frozen historical-identity guards are gone.

Ten governance suites each pinned a frozen 40-hex revision and asserted that
the CURRENT worktree was byte-identical to the blob at that revision. Those
assertions expire the moment a later sibling task lands, so every one of them
became a standing, recurring repair cost — which is the cost Feature #443
exists to remove.

This suite is the absence assertion for that removal. It asserts three things
about the REAL files under `scripts/governance/tests/`:

* no frozen `BASE_REV` pin, and no historical blob-comparison helper, remains
  (AC1);
* `test_canonical_reconciliation.py`'s meta-guard — the test asserting that its
  sibling suites still DECLARE a frozen pin — is gone (AC3);
* nothing was re-anchored: no replacement revision pin, content digest or shim
  took the removed pins' place (AC5 / R4-CC2).

The three revision constants that legitimately survive are SUBJECT MATTER, not
identity pins: `EPOCH` is the bound Release authority epoch the derived-binding
machinery resolves against, and `PROFILE_REV` / `OLDER_PROFILE_REV` are profile
revision VALUES fed to the code under test. None of them is compared against
worktree bytes.

Every assertion below reads the real repository. Nothing is mocked.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
TESTS_DIR = GOV_DIR / "tests"

#: This suite quotes the token it forbids, so it is the one file excluded from
#: the scan. Named literally — never a wildcard.
SELF_REL = "scripts/governance/tests/test_r4_no_historical_identity_guards.py"

#: The suites NR-7 names. Listed literally so the scan cannot silently stop
#: covering one of them. `test_conversion_ordering.py` was narrowed to the
#: surviving authority-mapping assertions and renamed by #443/R6 when the
#: implement-time decision-ordering gate was deleted; it is covered here under
#: its current name.
TEN_SUITES = (
    "test_canonical_reconciliation.py",
    "test_conversion_entry.py",
    "test_release_derived_authority_mapping.py",
    "test_derived_profile_definition.py",
    "test_dia_derived_binding.py",
    "test_dia_mode_enum.py",
    "test_lifecycle_mode_reporting.py",
    "test_namespace_registry.py",
    "test_release_derived_review_instruments.py",
    "test_skill_instruction_branches.py",
)

#: The frozen-pin constant name, assembled rather than written, so this file's
#: own prose cannot make the scan pass or fail by accident.
PIN_NAME = "BASE" + "_REV"

#: Helpers whose whole purpose was reading a blob at the frozen pin or diffing
#: the worktree against it.
HISTORICAL_HELPERS = (
    "_changed_paths",
    "_lines_at_base",
    "_base_lines",
    "_t9_changed_documents",
    "base_modules",
    "base_resolver",
)

#: Revision-valued constants that are subject matter for the code under test,
#: not worktree-identity pins.
SUBJECT_MATTER_REVISIONS = frozenset({"EPOCH", "PROFILE_REV", "OLDER_PROFILE_REV"})

_SHA40 = re.compile(r"^[0-9a-f]{40}$")


def _modules() -> list[Path]:
    paths = sorted(p for p in TESTS_DIR.glob("*.py") if p.name != Path(SELF_REL).name)
    assert len(paths) >= 10, f"the scan collected too few modules: {len(paths)}"
    return paths


def _source(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def _ten_suite_paths() -> list[Path]:
    paths = []
    for name in TEN_SUITES:
        path = TESTS_DIR / name
        assert path.is_file(), f"NR-7 names {name}, which is missing"
        paths.append(path)
    return paths


def test_the_scan_actually_covers_the_ten_named_suites():
    """Non-vacuity: the absence assertions below are worthless if they run over
    an empty or wrong file set."""
    covered = {p.name for p in _modules()}
    assert set(TEN_SUITES) <= covered, sorted(set(TEN_SUITES) - covered)


def test_no_frozen_revision_pin_remains_under_the_governance_tests():
    """AC1: the pin constant itself is gone — from the ten suites and from
    every other governance suite, so no sibling can reintroduce it by copy."""
    offenders = [
        f"{path.name}:{number}"
        for path in _modules()
        for number, line in enumerate(_source(path).splitlines(), 1)
        if PIN_NAME in line
    ]
    assert offenders == [], f"frozen historical pin still referenced: {offenders}"


def test_no_historical_blob_comparison_helper_remains_in_the_ten_suites():
    """AC1: the `_blob(...)` helper defaulted to the frozen pin, and the
    diff/show helpers existed only to materialise it. A `_blob` that survives
    must demand an explicit revision — no default, so nothing can silently be
    compared against a frozen base again."""
    offenders = []
    for path in _ten_suite_paths():
        tree = ast.parse(_source(path))
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name in HISTORICAL_HELPERS:
                offenders.append(f"{path.name}:{node.name}")
            if node.name == "_blob" and node.args.defaults:
                offenders.append(f"{path.name}:_blob still defaults its revision")
    assert offenders == [], f"historical-identity helpers survive: {offenders}"


def test_no_material_scope_diff_against_a_frozen_revision_remains():
    """AC1: the `git diff --name-only <frozen>..HEAD` material-scope assertions
    are gone too — they are the same guard wearing a different shape."""
    offenders = []
    for path in _ten_suite_paths():
        source = _source(path)
        for number, line in enumerate(source.splitlines(), 1):
            if "--name-only" in line or "ls-tree" in line:
                offenders.append(f"{path.name}:{number}: {line.strip()!r}")
    assert offenders == [], f"material-scope diffs against a frozen base survive: {offenders}"


def test_the_meta_guard_over_sibling_pins_is_deleted_outright():
    """AC3: `test_canonical_reconciliation.py` carried a guard ABOUT the other
    guards — it asserted each sibling still declared a frozen pin. It is
    removed outright rather than narrowed."""
    source = _source(TESTS_DIR / "test_canonical_reconciliation.py")
    tree = ast.parse(source)
    names = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert "test_the_frozen_base_rev_guard_residual_is_recorded_and_not_silently_refactored" not in names
    assert "REPAIRED_SIBLING_SUITES" not in source, (
        "the list of siblings the meta-guard policed must go with it"
    )


@pytest.mark.parametrize("name", TEN_SUITES)
def test_no_replacement_pin_or_digest_was_introduced(name):
    """AC5 / R4-CC2: removal only. Every module-level 40-hex constant that
    survives must be subject matter the code under test consumes, never a new
    anchor for the assertions just deleted."""
    tree = ast.parse(_source(TESTS_DIR / name))
    offenders = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not (isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            continue
        if not _SHA40.match(node.value.value):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id not in SUBJECT_MATTER_REVISIONS:
                offenders.append(f"{name}:{target.id}")
    assert offenders == [], f"a replacement revision pin was introduced: {offenders}"
