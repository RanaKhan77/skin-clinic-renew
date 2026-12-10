"""Feature #443 / R1 — risk case, one validation pass, one evidence record.

Behavioural proofs for NR-1 (three risk cases), NR-2/NR-3 (one validation pass
whose process exit status is the gate, two-condition integration) and NR-4 (one
evidence record, and the retired surfaces genuinely gone).

Every test here calls a real production symbol. The `high-risk` lane's
obligations (this task is `high-risk` by rule 1 — it changes
`scripts/governance/`) are discharged by the adversarial group below: a
declaration can never LOWER a resolved case, and an absent/garbage declaration
resolves `ordinary`, never `docs-config`.
"""

from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_implement as di  # noqa: E402
import dia_markers as dm  # noqa: E402

SHA_A = "a" * 40
SHA_B = "b" * 40


# ===========================================================================
# M1 — NR-1: the closed three-value declaration, written and read back through
# the EXISTING dia_markers parser (no second parser, no classification module).
# ===========================================================================


def test_m1_risk_block_round_trips_through_the_shared_marker_parser():
    for case in ("docs-config", "ordinary", "high-risk"):
        block = dd.build_dia_risk_block(case)
        # The block is a real `dia-risk` fenced marker, readable by the shared
        # parser — not a private format.
        assert dm.extract_marker(block, "dia-risk") == {"v": 1, "case": case}
        body = f"## Task\n\nprose\n\n{block}\n\nmore prose\n"
        assert dd.extract_dia_risk(body) == case


def test_m1_writer_refuses_a_value_outside_the_closed_set():
    assert dd.RISK_CASES == ("docs-config", "ordinary", "high-risk")
    for bogus in ("trivial", "fast-fix", "HIGH-RISK", "", None, 1):
        with pytest.raises(dd.DefinitionError):
            dd.build_dia_risk_block(bogus)


def test_m1_reader_returns_none_for_an_absent_or_unusable_declaration():
    assert dd.extract_dia_risk("no marker at all") is None
    # Present but unusable: a payload with no `case`, a non-string `case`, two
    # blocks (ambiguous), and unparseable JSON. None of these may be reported
    # as a case — `resolve_risk_case` then treats them as "not declared".
    assert dd.extract_dia_risk(dm.build_marker("dia-risk", {"v": 1})) is None
    assert dd.extract_dia_risk(dm.build_marker("dia-risk", {"v": 1, "case": 7})) is None
    two = dd.build_dia_risk_block("ordinary") + "\n" + dd.build_dia_risk_block("high-risk")
    assert dd.extract_dia_risk(two) is None
    assert dd.extract_dia_risk("```dia-risk\n{not json\n```") is None


def test_m1_reader_surfaces_an_out_of_set_declaration_verbatim():
    """An unknown value is NOT laundered into a known one by the reader: it is
    returned as written so `resolve_risk_case` applies rule 3 to it."""
    body = dm.build_marker("dia-risk", {"v": 1, "case": "trivial"})
    assert dd.extract_dia_risk(body) == "trivial"


# ===========================================================================
# M2 / M3 — NR-1: `resolve_risk_case` is monotone upward only.
# These are the security-shaped contracts (R1-CC1..CC3).
# ===========================================================================


def test_m2_the_closed_set_is_the_same_in_both_modules():
    assert di.RISK_CASES == dd.RISK_CASES


def test_m3_docs_config_requires_the_declaration_and_the_diff_to_agree():
    assert di.resolve_risk_case("docs-config", ["Docs/features/443/PRD.md"]) == "docs-config"
    assert di.resolve_risk_case("docs-config", ["README.md", "Docs/x/y.md"]) == "docs-config"
    # The declaration alone is never sufficient — one non-docs path is enough.
    assert di.resolve_risk_case("docs-config", ["Docs/a.md", "configs/app.yaml"]) == "ordinary"


def test_cc1_a_declaration_can_never_lower_the_resolved_case():
    """R1-CC1: rule 1 outranks every declaration, for EVERY high-risk prefix."""
    for prefix in di.HIGH_RISK_PATH_PREFIXES:
        path = prefix + "thing.py"
        for declared in ("docs-config", "ordinary", None, "trivial"):
            assert di.resolve_risk_case(declared, [path]) == "high-risk"
    # Including when the high-risk path is buried among genuinely inert ones.
    assert (
        di.resolve_risk_case("docs-config", ["Docs/a.md", "scripts/governance/dia_gh.py"])
        == "high-risk"
    )
    # And when the path arrives with Windows separators.
    assert di.resolve_risk_case("docs-config", ["scripts\\governance\\dia_gh.py"]) == "high-risk"


def test_cc2_an_absent_unparseable_or_unknown_declaration_resolves_ordinary():
    """R1-CC2: never `docs-config`, even when the diff would have allowed it."""
    inert = ["Docs/features/443/PRD.md"]
    for declared in (None, "", "trivial", "DOCS-CONFIG", " docs-config", 1, True, ["docs-config"]):
        assert di.resolve_risk_case(declared, inert) == "ordinary"


def test_cc3_config_surfaces_never_reach_the_cheap_lane():
    """R1-CC3: `DOCS_CONFIG_PATHS` is `Docs/` and `*.md`, nothing else."""
    assert di.DOCS_CONFIG_PATHS == ("Docs/", "*.md")
    for path in (
        ".github/workflows/dia-lint.yml",
        "pyproject.toml",
        ".semgrep/dia-rules.yml",
        "frontend/src/app.tsx",
        "Docsy/notes.txt",
    ):
        assert di.resolve_risk_case("docs-config", [path]) == "ordinary"


def test_cc2_an_empty_change_set_never_buys_the_cheap_lane():
    """A diff that could not be computed is an absence, and absence never buys
    a lighter obligation (the same principle as R1-CC2)."""
    assert di.resolve_risk_case("docs-config", []) == "ordinary"
    assert di.resolve_risk_case("docs-config", None) == "ordinary"


def test_m2_a_high_risk_declaration_is_honoured_over_an_inert_diff():
    """Rule 2: ambiguity is resolved upward by declaration — the reviewer, not
    code, decides ambiguity."""
    assert di.resolve_risk_case("high-risk", ["Docs/a.md"]) == "high-risk"


# ===========================================================================
# M6 — NR-3: integration is gated on EXACTLY two conditions.
# ===========================================================================


def _reviewed(rev=SHA_A) -> dict:
    return {"reviewPassed": True, "reviewedTaskRevision": rev}


def test_m6_two_conditions_satisfied_permits_integration():
    di.assert_integration_permitted(_reviewed(), current_task_revision=SHA_A)


def test_m6_each_condition_independently_falsified_blocks_integration():
    # condition 1
    for passed in (False, None, "true", 1):
        rec = _reviewed()
        rec["reviewPassed"] = passed
        with pytest.raises(di.IsolationError):
            di.assert_integration_permitted(rec, current_task_revision=SHA_A)
    # condition 2
    with pytest.raises(di.IsolationError):
        di.assert_integration_permitted(_reviewed(SHA_B), current_task_revision=SHA_A)
    with pytest.raises(di.IsolationError):
        di.assert_integration_permitted({}, current_task_revision=SHA_A)


def test_m6_the_retired_third_and_fourth_conditions_are_not_re_asserted():
    """NR-3: the `coordinator-validated` state and `coordinatorRerunResult` are
    deleted — a record carrying neither still integrates, because the
    validation pass already had to pass before the reviewer saw anything."""
    rec = _reviewed()
    assert "state" not in rec and "coordinatorRerunResult" not in rec
    di.assert_integration_permitted(rec, current_task_revision=SHA_A)


def test_m6_the_gate_has_exactly_two_conditions():
    """Mechanical, not prose: the function body contains exactly two `if`
    guards, so a third condition cannot be added without this failing."""
    import inspect

    src = inspect.getsource(di.assert_integration_permitted)
    body = src.split('"""')[-1]
    assert body.count("    if ") == 2, body


# ===========================================================================
# M7 — NR-4: the retired surfaces are GONE, not merely unused.
# ===========================================================================

_RETIRED_IMPLEMENT_SYMBOLS = (
    "EVIDENCE_KINDS",
    "RED_OBLIGATION_ROWS",
    "completion_gate",
    "assemble_completion_evidence",
    "validate_completion_evidence",
    "validate_evidence_checkpoint",
    "verify_test_precedes_impl",
)

_RETIRED_DEFINITION_SYMBOLS = (
    "build_completion_checklist_block",
    "extract_completion_checklist",
    "build_critical_contracts_block",
    "extract_critical_contracts",
    "build_matrix_block",
    "extract_matrix",
    "validate_task_body_sections",
)


def test_m7_dia_complete_is_gone():
    assert not (GOV_DIR / "dia_complete.py").exists()
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("dia_complete")


@pytest.mark.parametrize("name", _RETIRED_IMPLEMENT_SYMBOLS)
def test_m7_retired_dia_implement_surfaces_are_gone(name):
    assert not hasattr(di, name)


@pytest.mark.parametrize("name", _RETIRED_DEFINITION_SYMBOLS)
def test_m7_retired_dia_definition_surfaces_are_gone(name):
    assert not hasattr(dd, name)


def test_m7_no_retired_marker_remains_in_the_live_workflow_instructions():
    retired = ("dia-evidence", "dia-checklist", "dia-matrix", "dia-critical-contracts")
    offenders = []
    for path in sorted((ROOT / "skills").rglob("*.md")):
        text = path.read_text(encoding="utf-8")
        for tag in retired:
            if tag in text:
                offenders.append(f"{path.relative_to(ROOT)}: {tag}")
    assert offenders == []


def _executable_names(path: Path) -> set:
    """Every identifier, attribute name and non-docstring string constant in
    real code. Docstrings and comments are excluded deliberately — a module must
    stay free to DOCUMENT what it replaced without tripping this sweep."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                docstrings.add(id(body[0].value))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                names.add(alias.name)
                if alias.asname:
                    names.add(alias.asname)
            if isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docstrings:
                names.add(node.value)
    return names


def test_m7_the_governance_tree_no_longer_references_the_retired_callables():
    """Executable sweep over the LIVE governance modules (tests excluded): a
    deleted callable must not survive as a call site, an import or a name
    anywhere in real code."""
    retired = set(_RETIRED_IMPLEMENT_SYMBOLS + _RETIRED_DEFINITION_SYMBOLS + ("dia_complete",))
    offenders = []
    for path in sorted(GOV_DIR.glob("*.py")):
        for name in sorted(retired & _executable_names(path)):
            offenders.append(f"{path.name}: {name}")
    assert offenders == []


def test_m7_the_executable_sweep_is_not_vacuous():
    """Non-vacuity: the sweep really does see executable names, and really would
    trip on a reintroduced call site."""
    names = _executable_names(GOV_DIR / "dia_implement.py")
    assert "resolve_risk_case" in names
    assert "assert_integration_permitted" in names


# ===========================================================================
# NR-4 — `skills/implement/SKILL.md` invokes the new pass and carries
# behavioural-RED as an instruction.
# ===========================================================================


def test_implement_skill_instructs_test_first_and_the_brief_behavioural_red():
    # #798 r5: the coordinator's validation pass (`dia_validate`) is retired; working
    # test-first is the implementer's obligation, and its brief requires behavioural RED.
    text = (ROOT / "skills" / "implement" / "SKILL.md").read_text(encoding="utf-8")
    assert "dia_validate" not in text
    assert "dia_complete" not in text
    assert "completion_gate" not in text
    lowered = " ".join(text.lower().split())
    assert "test-first" in lowered
    # The instruction is a real ordering obligation, not a passing mention.
    assert "tests committed failing before the implementation" in lowered
    brief = (ROOT / "skills" / "_shared" / "task-implementation-brief.md").read_text(
        encoding="utf-8"
    )
    assert "must fail behaviourally" in " ".join(brief.split())


def test_task_plan_skill_renders_the_risk_declaration_and_no_retired_section():
    text = (ROOT / "skills" / "task-plan" / "SKILL.md").read_text(encoding="utf-8")
    assert "build_dia_risk_block" in text
    for retired in (
        "build_completion_checklist_block",
        "build_critical_contracts_block",
        "build_matrix_block",
        "validate_task_body_sections",
    ):
        assert retired not in text
