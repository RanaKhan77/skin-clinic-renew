"""F431-T3 (#434) — the FR-15a/FR-15b namespace registry and epoch-bound
identifier existence validation, hosted in `dia_definition.py`.

Covers matrix rows T3-M1…T3-M9 and acceptance criteria 1–9 of F431-T3.

Everything here is behavioural and every definition-side assertion is made
against the synthetic authority documents (``fixtures/authority/epoch-5ee0c0de/``)
as they stand at the bound Release authority epoch `5ee0c0de…`, read through the
epoch reader `dia_definition.read_path_at_epoch` (git is answered from the
fixtures by ``authority_fixtures.fake_epoch_git``). The lines quoted below
(`inv#DR-03`, "no `R-10` exists", "`TS-09` and `TS-29` unused", the `RS-12` row
that mentions `RS-26`, the `TS-01, TS-31a/b, TS-32` mapping cell) are located in
the fixture files at the epoch and asserted to be present before they are used
as evidence. The documents are fictional; the identifier shapes are the ones the
engine recognises.

The check is EXISTENCE ONLY. It answers one question — does this identifier
have an authoritative definition in its authoritative document at the bound
epoch — and nothing else. Whether a design complies with, weakens or
supersedes what that identifier says is FR-16 and belongs to the independent
reviewer; no such judgement is made, attempted or claimed here.

`_DEF_LINE_RE` is reused as a DESIGN PATTERN only (the definition-versus-mention
distinction). Its code is not copied. It used to live in `dia_canon_audit.py`;
that module is deleted and the regex moved verbatim into `validate_workflow.py`
(#443, NR-10), which is where the reuse assertion now reads it from.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from authority_fixtures import fake_epoch_git  # noqa: F401  (serves the synthetic epoch from fixtures)

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_implement as di  # noqa: E402

#: The synthetic Release authority epoch (served from fixtures).
EPOCH = "5ee0c0de5ee0c0de5ee0c0de5ee0c0de5ee0c0de"

pytestmark = pytest.mark.usefixtures("fake_epoch_git")

PRD_PATH = "docs/authority/prd.md"
AJ_PATH = "docs/authority/acceptance-journeys.md"
TS_PATH = "docs/authority/gateway-tech-spec.md"
BASELINE_PATH = "docs/authority/release-baseline-draft.md"
ARCH_PATH = "docs/authority/target-architecture.md"
PP_PATH = "docs/authority/principles.md"

AUTHORITY_PATHS = (PRD_PATH, AJ_PATH, TS_PATH, BASELINE_PATH, ARCH_PATH, PP_PATH)

#: The eleven FR-15a namespaces, their `implements` key, their authoritative
#: path, one identifier that IS defined in that document at the epoch, and one
#: well-formed identifier that is NOT. Every value was read from the real
#: document at the epoch.
NAMESPACE_CASES = (
    ("PRD-H", "prd", PRD_PATH, "PRD-H03", "PRD-H09"),
    ("PRD-U", "prd", PRD_PATH, "PRD-U05", "PRD-U25"),
    ("AJ", "aj", AJ_PATH, "AJ-28", "AJ-29"),
    ("TS", "ts", TS_PATH, "TS-31a", "TS-09"),
    ("RS", "register", BASELINE_PATH, "RS-26", "RS-36"),
    ("RM", "register", BASELINE_PATH, "RM-2", "RM-13"),
    ("R-n", "baselineDecisions", BASELINE_PATH, "R-5", "R-10"),
    ("Q", "decisions", BASELINE_PATH, "Q1a", "Q15"),
    ("W", "workItems", BASELINE_PATH, "W-3", "W-15"),
    ("R1-R7", "responsibilities", ARCH_PATH, "R5", "R8"),
    ("PP", "principles", PP_PATH, "PP-02", "PP-99"),
)

NAMESPACE_NAMES = tuple(case[0] for case in NAMESPACE_CASES)


CHANGED_FILES = (
    "scripts/governance/dia_definition.py",
    "scripts/governance/tests/test_namespace_registry.py",
)


# ---------------------------------------------------------------------------
# helpers — resolved lazily so a missing helper fails as a behavioural
# assertion inside a test, not as a collection-time import error
# ---------------------------------------------------------------------------


def _helper(name):
    fn = getattr(dd, name, None)
    assert fn is not None, f"dia_definition.{name} is missing"
    assert callable(fn), f"dia_definition.{name} is not callable"
    return fn


def _const(name):
    value = getattr(dd, name, None)
    assert value is not None, f"dia_definition.{name} is missing"
    return value


def _reason(name: str) -> str:
    value = getattr(dd, name, None)
    assert isinstance(value, str) and value, f"dia_definition.{name} is missing"
    return value


def _registry():
    registry = _const("NAMESPACE_REGISTRY")
    assert len(registry) > 0, "NAMESPACE_REGISTRY is empty"
    return registry


def _namespace(name):
    for entry in _registry():
        if entry.name == name:
            return entry
    raise AssertionError(f"namespace {name!r} is absent from NAMESPACE_REGISTRY")


def _resolve(key, identifier):
    return _helper("resolve_namespace")(key, identifier)


def _canonical(namespace, identifier):
    return _helper("canonical_identifier")(namespace, identifier)


def _line_defines(line, identifier):
    return _helper("line_defines_identifier")(line, identifier)


def _doc_defines(text, identifier):
    return _helper("document_defines_identifier")(text, identifier)


def _validate_existence(repo_root, binding):
    return _helper("validate_identifier_existence")(repo_root, binding)


# ---------------------------------------------------------------------------
# real-document access — through F431-T2's epoch reader, never off disk
# ---------------------------------------------------------------------------

_DOCS: dict = {}


def _doc(path: str) -> str:
    if path not in _DOCS:
        _DOCS[path] = dd.read_path_at_epoch(ROOT, EPOCH, path)
    return _DOCS[path]


def _line_containing(path: str, needle: str) -> str:
    matches = [ln for ln in _doc(path).splitlines() if needle in ln]
    assert matches, f"{needle!r} does not occur in {path} at {EPOCH}"
    return matches[0]


def _binding(implements, epoch: str = EPOCH) -> dict:
    return {
        "v": 1,
        "release": "release-1",
        "releaseFeature": "F-A",
        "milestone": "M0",
        "authorityEpoch": epoch,
        "authorities": [{"path": PRD_PATH, "governs": ["PRD-H03"]}],
        "implements": implements,
        "escalations": [],
    }


def _worktree(rel_path: str) -> str:
    return (ROOT / rel_path).read_bytes().decode("utf-8").replace("\r\n", "\n")


# ---------------------------------------------------------------------------
# T3-M1 — FR-15a: all eleven namespaces, exact paths, none invented (AC1, AC2)
# ---------------------------------------------------------------------------


def test_m1_registry_covers_exactly_the_eleven_namespaces():
    names = tuple(entry.name for entry in _registry())
    assert sorted(names) == sorted(NAMESPACE_NAMES), (
        "the registry must cover exactly the eleven FR-15a namespaces and invent none; "
        f"got {sorted(names)}"
    )
    assert len(set(names)) == len(names), "namespace names must be unique"


@pytest.mark.parametrize(
    "name,key,path,present,absent", NAMESPACE_CASES, ids=[c[0] for c in NAMESPACE_CASES]
)
def test_m1_namespace_pins_its_authoritative_path(name, key, path, present, absent):
    entry = _namespace(name)
    assert entry.implements_key == key
    assert entry.path == path, f"{name} must be pinned to {path}"


def test_m1_every_registry_path_resolves_at_the_epoch():
    for path in sorted({entry.path for entry in _registry()}):
        assert path in AUTHORITY_PATHS, f"{path!r} is not one of the six authority documents"
        assert dd.read_path_at_epoch(ROOT, EPOCH, path).strip(), f"{path} is empty at {EPOCH}"


def test_m1_a_registry_path_is_exact_and_a_near_miss_path_is_refused():
    """The registry pins an exact path. A path that differs only by a suffix the
    document does not carry resolves to nothing at the epoch."""
    entry = _namespace("R-n")
    assert entry.path.endswith("-draft.md")
    corrected = entry.path.replace("-draft.md", ".md")
    with pytest.raises(dd.DerivedBindingError) as exc:
        dd.read_path_at_epoch(ROOT, EPOCH, corrected)
    assert exc.value.reason == dd.EPOCH_PATH_ABSENT


@pytest.mark.parametrize(
    "name,key,path,present,absent", NAMESPACE_CASES, ids=[c[0] for c in NAMESPACE_CASES]
)
def test_m1_namespace_resolves_a_real_identifier_at_the_epoch(name, key, path, present, absent):
    """One behavioural case per namespace against the real document (AC2)."""
    entry = _resolve(key, present)
    assert entry.name == name
    assert _doc_defines(_doc(entry.path), _canonical(entry, present)) is True


@pytest.mark.parametrize(
    "name,key,path,present,absent", NAMESPACE_CASES, ids=[c[0] for c in NAMESPACE_CASES]
)
def test_m1_namespace_refuses_an_absent_identifier_at_the_epoch(name, key, path, present, absent):
    entry = _resolve(key, absent)
    assert entry.name == name
    assert _doc_defines(_doc(entry.path), _canonical(entry, absent)) is False


# ---------------------------------------------------------------------------
# T3-M2 — S3: `R-5` and `R5` are never conflated (AC3)
# ---------------------------------------------------------------------------


def test_m2_baseline_decision_and_responsibility_are_different_documents():
    decision = _resolve("baselineDecisions", "R-5")
    responsibility = _resolve("responsibilities", "R5")
    assert decision.name == "R-n"
    assert responsibility.name == "R1-R7"
    assert decision.path != responsibility.path
    assert decision.path == BASELINE_PATH
    assert responsibility.path == ARCH_PATH
    assert _doc_defines(_doc(BASELINE_PATH), "R-5") is True
    assert _doc_defines(_doc(ARCH_PATH), "R5") is True


def test_m2_hyphenated_baseline_decision_is_not_a_responsibility():
    """`R-5` declared under `responsibilities` is refused as OUTSIDE that
    namespace — it is never resolved into the target-architecture document."""
    with pytest.raises(dd.DerivedBindingError) as exc:
        _resolve("responsibilities", "R-5")
    assert exc.value.reason == _reason("IDENTIFIER_OUTSIDE_NAMESPACE")


def test_m2_unhyphenated_responsibility_is_not_a_baseline_decision():
    with pytest.raises(dd.DerivedBindingError) as exc:
        _resolve("baselineDecisions", "R5")
    assert exc.value.reason == _reason("IDENTIFIER_OUTSIDE_NAMESPACE")


def test_m2_neither_document_defines_the_other_form():
    assert _doc_defines(_doc(ARCH_PATH), "R-5") is False
    assert _doc_defines(_doc(BASELINE_PATH), "R5") is False


# ---------------------------------------------------------------------------
# T3-M3 — S3: left-boundary collisions are rejected (AC4)
# ---------------------------------------------------------------------------


def test_m3_inv_dr_03_does_not_satisfy_r_03():
    line = _line_containing(BASELINE_PATH, "inv#DR-03")
    assert "DR-03" in line
    assert _line_defines(line, "R-03") is False
    assert _doc_defines(_doc(BASELINE_PATH), "R-03") is False


def test_m3_fr_4_does_not_satisfy_r_4():
    assert _line_defines("| **FR-4** | governed conversion |", "R-4") is False
    assert _line_defines("### FR-4 — governed conversion", "R-4") is False
    assert _line_defines("**FR-4 — governed conversion**", "R-4") is False
    # the genuine definition of R-4 in the real baseline still resolves
    assert _doc_defines(_doc(BASELINE_PATH), "R-4") is True


def test_m3_right_boundary_is_enforced_too():
    """`R-1` must not be satisfied by `R-10`, nor `TS-30` by `TS-30a`."""
    assert _line_defines("| **R-10** | invented decision |", "R-1") is False
    assert _line_defines("| TS-30a | sqlglot |", "TS-30") is False


# ---------------------------------------------------------------------------
# T3-M4 — FR-15a: a definition, never a mention (AC5)
# ---------------------------------------------------------------------------


def test_m4_the_no_r10_exists_sentence_does_not_define_r10():
    line = _line_containing(BASELINE_PATH, "no R-10 exists")
    assert _line_defines(line, "R-10") is False
    assert _doc_defines(_doc(BASELINE_PATH), "R-10") is False


def test_m4_unused_ts_ids_named_in_prose_resolve_absent():
    line = _line_containing(TS_PATH, "`TS-09` and `TS-29` unused")
    assert _line_defines(line, "TS-09") is False
    assert _line_defines(line, "TS-29") is False
    assert _doc_defines(_doc(TS_PATH), "TS-09") is False
    assert _doc_defines(_doc(TS_PATH), "TS-29") is False


def test_m4_rs26_inside_the_rs12_row_is_a_mention():
    line = _line_containing(BASELINE_PATH, "the legacy hook is removed earlier")
    assert "RS-26" in line and line.lstrip().startswith("| RS-12 ")
    assert _line_defines(line, "RS-12") is True
    assert _line_defines(line, "RS-26") is False


# ---------------------------------------------------------------------------
# T3-M5 — S3: a multi-id first cell is a mapping row, not a definition (AC6)
# ---------------------------------------------------------------------------


def test_m5_multi_id_first_cell_defines_nothing():
    line = _line_containing(TS_PATH, "| TS-01, TS-31a/b, TS-32 |")
    for identifier in ("TS-01", "TS-31a", "TS-31b", "TS-32"):
        assert _line_defines(line, identifier) is False, f"{identifier} defined by a mapping row"


def test_m5_the_subpart_registry_row_is_not_a_definition():
    line = _line_containing(TS_PATH, "| `TS-31a`, `TS-31b` |")
    assert _line_defines(line, "TS-31a") is False
    assert _line_defines(line, "TS-31b") is False


def test_m5_a_sole_occupant_first_cell_does_define():
    line = _line_containing(TS_PATH, "| TS-31a | `/internal/example/")
    assert _line_defines(line, "TS-31a") is True
    assert _doc_defines(_doc(TS_PATH), "TS-31a") is True


def test_m5_an_identifier_in_a_non_first_cell_is_a_mention():
    assert _line_defines("| F-A | TS-01 | owner |", "TS-01") is False


# ---------------------------------------------------------------------------
# T3-M6 — FR-15a: PRD bare/prefixed canonicalisation (AC7)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bare,prefixed", [("H03", "PRD-H03"), ("U05", "PRD-U05")])
def test_m6_bare_and_prefixed_prd_forms_resolve_identically(bare, prefixed):
    key = "prd"
    assert _canonical(_resolve(key, bare), bare) == prefixed
    assert _canonical(_resolve(key, prefixed), prefixed) == prefixed
    assert _resolve(key, bare).name == _resolve(key, prefixed).name
    assert _doc_defines(_doc(PRD_PATH), prefixed) is True


@pytest.mark.parametrize("bare", ["H03", "U05"])
def test_m6_a_bare_form_is_never_itself_a_definition(bare):
    assert _doc_defines(_doc(PRD_PATH), bare) is False
    assert _line_defines(f"**J1 — Direct fact (finance)** *({bare}, U20)*", bare) is False


def test_m6_the_bare_form_is_canonicalised_before_lookup():
    binding = _binding({"prd": ["H03", "U05"]})
    resolved = _validate_existence(ROOT, binding)
    assert "PRD-H03" in resolved["PRD-H"]
    assert "PRD-U05" in resolved["PRD-U"]


# ---------------------------------------------------------------------------
# T3-M7 — FR-15b: `PP-*` structurally validated from a table row (AC2)
# ---------------------------------------------------------------------------


def test_m7_pp02_resolves_from_its_table_row():
    line = _line_containing(PP_PATH, "| PP-02 |")
    assert _line_defines(line, "PP-02") is True
    assert _doc_defines(_doc(PP_PATH), "PP-02") is True


def test_m7_pp99_fails_closed():
    binding = _binding({"principles": ["PP-99"]})
    with pytest.raises(dd.DerivedBindingError) as exc:
        _validate_existence(ROOT, binding)
    assert exc.value.reason == _reason("IDENTIFIER_UNDEFINED")
    assert "PP-99" in str(exc.value)


# ---------------------------------------------------------------------------
# T3-M8 — FR-15: an absent identifier fails closed with its reason (AC9)
# ---------------------------------------------------------------------------


def test_m8_a_valid_binding_returns_what_it_resolved():
    binding = _binding(
        {
            "prd": ["PRD-H03"],
            "aj": ["AJ-20"],
            "ts": ["TS-31a"],
            "register": ["RS-26", "RM-2"],
            "responsibilities": ["R5"],
            "baselineDecisions": ["R-9"],
            "principles": ["PP-02"],
            "decisions": ["Q1a"],
            "workItems": ["W-3"],
        }
    )
    resolved = _validate_existence(ROOT, binding)
    assert resolved["TS"] == ["TS-31a"]
    assert sorted(resolved["RS"] + resolved["RM"]) == ["RM-2", "RS-26"]
    assert resolved["R-n"] == ["R-9"]
    assert resolved["R1-R7"] == ["R5"]


def test_m8_an_absent_identifier_refuses_with_the_reported_reason():
    binding = _binding({"ts": ["TS-31a", "TS-09"]})
    with pytest.raises(dd.DerivedBindingError) as exc:
        _validate_existence(ROOT, binding)
    assert exc.value.reason == _reason("IDENTIFIER_UNDEFINED")
    message = str(exc.value)
    assert "TS-09" in message
    assert TS_PATH in message
    assert EPOCH in message


def test_m8_an_unknown_implements_key_fails_closed():
    binding = _binding({"invented": ["X-1"]})
    with pytest.raises(dd.DerivedBindingError) as exc:
        _validate_existence(ROOT, binding)
    assert exc.value.reason == _reason("NAMESPACE_UNKNOWN")


def test_m8_an_identifier_outside_its_namespace_fails_closed():
    binding = _binding({"principles": ["PRD-H03"]})
    with pytest.raises(dd.DerivedBindingError) as exc:
        _validate_existence(ROOT, binding)
    assert exc.value.reason == _reason("IDENTIFIER_OUTSIDE_NAMESPACE")


def test_m8_an_unresolvable_epoch_still_fails_closed():
    binding = _binding({"prd": ["PRD-H03"]}, epoch="0" * 40)
    with pytest.raises(dd.DerivedBindingError) as exc:
        _validate_existence(ROOT, binding)
    assert exc.value.reason == dd.EPOCH_UNRESOLVABLE


def test_m8_a_malformed_binding_never_reaches_a_lookup():
    with pytest.raises(dd.DerivedBindingError) as exc:
        _validate_existence(ROOT, {"v": 1, "implements": {"prd": ["PRD-H03"]}})
    assert exc.value.reason == dd.BINDING_MALFORMED


def test_m8_ts_subparts_are_valid_only_where_actually_defined():
    """AC8. The four sub-part groups §0.3 enumerates are distinct identifiers
    and each is actually defined at the epoch — `TS-30a/b/c` by their own §14
    headings, `TS-31a/b` by sole-occupant first cells in §11.4, `TS-35c` and
    `TS-44a` by sole-occupant first cells in §0.3. A sub-part FORM that the
    document does not define resolves absent."""
    ts_doc = _doc(TS_PATH)
    for defined in ("TS-30a", "TS-30b", "TS-30c", "TS-31a", "TS-31b", "TS-35c", "TS-44a"):
        assert _doc_defines(ts_doc, defined) is True, f"{defined} must resolve"
    for undefined in ("TS-30d", "TS-31c", "TS-35a", "TS-44b"):
        assert _doc_defines(ts_doc, undefined) is False, f"{undefined} must fail closed"


# ---------------------------------------------------------------------------
# T3-M9 — FR-16/FR-17: no machine semantic analysis anywhere (AC9)
# ---------------------------------------------------------------------------

#: Mechanisms a semantic engine would need. None may appear anywhere in this
#: task's change surface. The tuple's own lines carry the exemption marker.
SEMANTIC_MECHANISM_TOKENS = (  # semantic-vocabulary-definition
    "openai",  # semantic-vocabulary-definition
    "anthropic",  # semantic-vocabulary-definition
    "embedding",  # semantic-vocabulary-definition
    "cosine",  # semantic-vocabulary-definition
    "similarity",  # semantic-vocabulary-definition
    "sentence_transformers",  # semantic-vocabulary-definition
    "spacy",  # semantic-vocabulary-definition
    "nltk",  # semantic-vocabulary-definition
)

#: Affirmative claims to do semantic work. Negations ("no machine semantic
#: analysis", "performs no semantic interpretation") are the correct wording
#: and must stay legal, so these match the CLAIM, not the topic.
SEMANTIC_CLAIM_PATTERNS = (  # semantic-vocabulary-definition
    r"\bperforms?\s+semantic\s+(analysis|interpretation)",  # semantic-vocabulary-definition
    r"\binterprets?\s+(the\s+)?meaning\b",  # semantic-vocabulary-definition
    r"\bdetects?\s+(a\s+)?(weakening|redefinition|supersession)\b",  # semantic-vocabulary-definition
)


@pytest.mark.parametrize("rel_path", CHANGED_FILES)
def test_m9_no_semantic_detection_claim_in_code_or_tests(rel_path):
    for number, line in enumerate(_worktree(rel_path).splitlines(), 1):
        if "semantic-vocabulary-definition" in line:
            continue
        lowered = line.lower()
        for token in SEMANTIC_MECHANISM_TOKENS:
            assert token not in lowered, f"{rel_path}:{number} uses {token!r}: {line!r}"
        for claim in SEMANTIC_CLAIM_PATTERNS:
            assert not re.search(
                claim, lowered
            ), f"{rel_path}:{number} claims semantic work: {line!r}"


def test_m9_the_registry_documents_existence_only():
    source = _worktree("scripts/governance/dia_definition.py")
    assert "existence only" in source.lower()
    assert "NAMESPACE_REGISTRY" in source
    definition_shapes = _const("DEFINITION_SHAPES")
    assert len(definition_shapes) >= 1
    for shape in definition_shapes:
        assert isinstance(shape, str) and shape


def test_m9_the_def_line_regex_is_reused_in_shape_not_in_code():
    """The invariant-reference definition regex moved verbatim out of the
    retired `dia_canon_audit.py` into `validate_workflow.py` (#443, NR-10). It
    is still reused here in SHAPE only: this module defines no `_DEF_LINE_RE`
    and copies none of its pattern."""
    host = _worktree("scripts/governance/validate_workflow.py")
    definition = _worktree("scripts/governance/dia_definition.py")
    assert "_DEF_LINE_RE" in host
    assert "_DEF_LINE_RE" not in definition
    pattern = re.search(r"_DEF_LINE_RE\s*=\s*re\.compile\(\s*(.+)", host)
    assert pattern is not None
    assert pattern.group(1).strip() not in definition


# ---------------------------------------------------------------------------
# Boundary — the validator really reads the real documents at the real epoch
# ---------------------------------------------------------------------------


def test_boundary_registry_validation_reads_the_authority_document_at_the_epoch():
    """The narrowest proof that the T3 registry consumes F431-T2's epoch
    reader against real repository history: the identical binding resolves at
    the bound epoch and refuses at a well-formed SHA that is not a commit."""
    binding = _binding({"principles": ["PP-02"]})
    assert _validate_existence(ROOT, binding)["PP"] == ["PP-02"]
    with pytest.raises(dd.DerivedBindingError) as exc:
        _validate_existence(ROOT, _binding({"principles": ["PP-02"]}, epoch="0" * 40))
    assert exc.value.reason == dd.EPOCH_UNRESOLVABLE


# ---------------------------------------------------------------------------
# Guards — hard boundary and placeholder hygiene
# ---------------------------------------------------------------------------


def test_guard_changed_files_carry_no_unresolved_placeholder():
    files = {path: _worktree(path) for path in CHANGED_FILES}
    unresolved = [f for f in di.scan_placeholders(files) if not f["explained"]]
    assert unresolved == [], f"unresolved placeholders: {unresolved}"
