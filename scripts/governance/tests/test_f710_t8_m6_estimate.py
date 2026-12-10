"""#710 T8 / M6 (EST) and Y-M7-1 (OBL) — the Estimate section and its External obligations table.

* Y-M6-1: `dia_definition.validate_estimate_section(spec_text)` accepts a complete section and
  names each missing subsection and each bad External obligations column. It checks presence
  and shape only, never values.
* Y-M7-1: it enforces the `Blocks` vocabulary and the `met:` / `open` status prefix.
* Y-M6-2: no decision module reads Estimate values.
* Y-M6-3 / Y-M6-4 (F3): the seams — `tech-spec` before the High-Risk architecture handoff,
  `task-plan` operation 6 before the package id for every new Standard-lifecycle and
  Release-derived package — and the `review-planning` playbook's blocking Design-axis check.
* Y-M6-RD (A1): `"Estimate"` joins the closed `DERIVED_PROFILE_SECTIONS` after `Rollback` and
  before `Escalation`; the renderer emits it, `validate_derived_profile` requires it, and
  `feature-define` step 7d checks its shape before the architecture handoff (7e).

Pure functions over fixture text (`fixtures/f710/r7/estimate_standard_spec.md`) and static
skill text; no network, GitHub or clock.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "f710" / "r7"
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402

SUBSECTIONS = (
    "Effort",
    "Proof and validation cardinality",
    "Confidence and unknowns",
    "Cheaper safe alternative",
    "Actuals and forecast",
    "External obligations",
)
HEADER = "| Id | Obligation | Owner | Evidence / status | Blocks |"
#: #756: the proof inventory inside `### Proof and validation cardinality`.
PROOF_INVENTORY_HEADER = (
    "| Proof id / family | Approved requirement / outcome protected | Tier / owner "
    "| Subject / proof surface | Cardinality / bounded scope | Expected cost "
    "| Release blocking | Evidence consumed at |"
)


def _validate(text, **kwargs):
    fn = getattr(dd, "validate_estimate_section", None)
    assert callable(fn), "dia_definition.validate_estimate_section does not exist (#710 T8 M6)"
    return fn(text, **kwargs)


@pytest.fixture(scope="module")
def spec():
    return (FIXTURES / "estimate_standard_spec.md").read_text(encoding="utf-8")


def _drop_subsection(text, name):
    out, dropping = [], False
    for line in text.splitlines(True):
        if line.startswith("### ") or line.startswith("## "):
            dropping = line.strip() == f"### {name}"
        if not dropping:
            out.append(line)
    result = "".join(out)
    assert result != text
    return result


def _norm(text):
    return " ".join(text.split())


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Y-M6-1 — presence and shape
# ---------------------------------------------------------------------------


def test_y_m6_1_a_complete_section_is_accepted(spec):
    assert _validate(spec) == []
    assert _validate(spec, implementation_started=True) == []
    assert dd.ESTIMATE_SUBSECTIONS == SUBSECTIONS
    assert dd.EXTERNAL_OBLIGATION_COLUMNS == (
        "Id",
        "Obligation",
        "Owner",
        "Evidence / status",
        "Blocks",
    )
    assert dd.OBLIGATION_BLOCKS == (
        "implementation",
        "merge",
        "deployment",
        "distribution",
        "none",
    )


def test_y_m6_1_a_missing_section_is_named(spec):
    text = spec[: spec.index("## Estimate")] + spec[spec.index("## CF-68") :]
    problems = _validate(text)
    assert problems and all("Estimate" in p for p in problems), problems


@pytest.mark.parametrize("name", [s for s in SUBSECTIONS if s != "Actuals and forecast"])
def test_y_m6_1_each_missing_subsection_is_named(spec, name):
    problems = _validate(_drop_subsection(spec, name))
    assert any(f"### {name}" in p for p in problems), problems


def test_y_m6_1_actuals_are_required_once_implementation_has_started(spec):
    without = _drop_subsection(spec, "Actuals and forecast")
    assert _validate(without) == []
    problems = _validate(without, implementation_started=True)
    assert any("### Actuals and forecast" in p for p in problems), problems


def test_y_m6_1_a_heading_with_no_content_is_named(spec):
    text = spec.replace("MEDIUM. Unknown: host contention.\n", "")
    problems = _validate(text)
    assert any("### Confidence and unknowns" in p for p in problems), problems


@pytest.mark.parametrize(
    "header, bad",
    [
        ("| Id | Obligation | Owner | Status | Blocks |", ["Evidence / status", "Status"]),
        ("| Id | Obligation | Owner | Evidence / status |", ["Blocks"]),
        ("| Id | Obligation | Evidence / status | Blocks | Owner |", ["Owner"]),
    ],
)
def test_y_m6_1_each_bad_column_is_named(spec, header, bad):
    problems = _validate(spec.replace(HEADER, header))
    joined = " ".join(problems)
    assert problems
    for column in bad:
        assert column in joined, problems


def test_y_m6_1_a_missing_table_is_named(spec):
    start = spec.index(HEADER)
    end = spec.index("## CF-68")
    text = spec[:start] + "None.\n\n" + spec[end:]
    problems = _validate(text)
    assert any("External obligations" in p for p in problems), problems


def test_y_m6_1_an_empty_table_is_a_lawful_none(spec):
    start = spec.index("| `EXT-9001-1`")
    end = spec.index("## CF-68")
    assert _validate(spec[:start] + "\n" + spec[end:]) == []


def test_y_m6_1_values_never_change_the_outcome(spec):
    for p50, p90 in (("1 h", "2 h"), ("400 h", "9000 h"), ("unknown", "?")):
        text = spec.replace("| 6 h | 14 h |", f"| {p50} | {p90} |")
        assert _validate(text) == []
    assert _validate(spec.replace("MEDIUM.", "VERY LOW, honestly.")) == []


# ---------------------------------------------------------------------------
# Y-M7-1 — the Blocks vocabulary and the status prefix
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "old, new, needle",
    [
        ("| open | implementation |", "| open | later |", "Blocks"),
        ("| open | none |", "| open | none — before the first merge to main |", "Blocks"),
        ("| open | implementation |", "| pending | implementation |", "status"),
        ("| met: settings change 2026-09-30 | merge |", "| met: | merge |", "status"),
        ("| met: settings change 2026-09-30 | merge |", "| done | merge |", "status"),
        ("| `EXT-9001-1` |", "| OBL-1 |", "Id"),
    ],
)
def test_y_m7_1_the_vocabulary_and_the_status_prefix_are_enforced(spec, old, new, needle):
    assert old in spec
    problems = _validate(spec.replace(old, new, 1))
    assert any(needle in p for p in problems), problems


def test_y_m7_1_the_rows_parse_with_their_cells(spec):
    rows = dd.external_obligation_rows(spec)
    assert [r["Id"] for r in rows] == [f"EXT-9001-{k}" for k in range(1, 6)]
    assert [r["Blocks"] for r in rows] == [
        "implementation",
        "merge",
        "deployment",
        "distribution",
        "none",
    ]
    assert rows[1]["Evidence / status"].startswith("met:")
    assert dd.external_obligation_rows("# No estimate here\n") == []


# ---------------------------------------------------------------------------
# Y-M6-2 — no decision module reads Estimate values
# ---------------------------------------------------------------------------

#: #798: `dia_validate`, `dia_impact`, `dia_rerun` and `dia_context` are deleted.
DECISION_MODULES = (
    "dia_implement.py",
    "dia_lock.py",
    "dia_envelope.py",
    "dia_release.py",
    "dia_ci_mode.py",
)
VALUE_TOKENS = ("P50", "P90") + tuple(s for s in SUBSECTIONS if s != "External obligations")
#: #756: the proof-inventory names join the Y-M6-2 list.
INVENTORY_TOKENS = (
    "proof_inventory_rows",
    "PROOF_INVENTORY_SUBSECTION",
    "PROOF_INVENTORY_COLUMNS",
    "PROOF_INVENTORY_YES_CELLS",
    "RELEASE_BLOCKING_VALUES",
    "PROOF_PLACEHOLDER_VALUES",
)


@pytest.mark.parametrize("module", DECISION_MODULES)
def test_y_m6_2_no_decision_module_reads_an_estimate_value(module):
    text = (GOV_DIR / module).read_text(encoding="utf-8")
    for token in (
        VALUE_TOKENS + INVENTORY_TOKENS + ("validate_estimate_section", "estimate_section")
    ):
        assert token not in text, f"{module} reads {token!r}"


def test_y_m6_2_the_validator_reads_no_number():
    source = (GOV_DIR / "dia_definition.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    fn = next(
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "validate_estimate_section"
    )
    body = ast.get_source_segment(source, fn)
    for banned in ("float(", "int(", "P50", "P90", 're.findall(r"\\d'):
        assert banned not in body


# ---------------------------------------------------------------------------
# Y-M6-RD (A1) — the Release-derived profile owns the section
# ---------------------------------------------------------------------------

ESTIMATE_BODY = (
    "### Effort\n\n| | P50 | P90 |\n|---|---|---|\n| Critical path | 2 h | 5 h |\n\n"
    "### Proof and validation cardinality\n\nOne configuration; largest node 30 s.\n\n"
    + PROOF_INVENTORY_HEADER
    + "\n|---|---|---|---|---|---|---|---|\n"
    "| PF-1 Focused module | PRD-H03 | Tier 2 / implementer | the validator | 1 module "
    "| under 30 s | yes | the task evidence record |\n\n"
    "### Confidence and unknowns\n\nMEDIUM.\n\n"
    "### Cheaper safe alternative\n\nNone cheaper that is safe: 2 h / 5 h.\n\n"
    "### Actuals and forecast\n\nNot started.\n\n"
    "### External obligations\n\n" + HEADER + "\n|---|---|---|---|---|\n"
)


def test_y_m6_rd_estimate_is_in_the_closed_set_after_rollback_before_escalation():
    sections = dd.DERIVED_PROFILE_SECTIONS
    assert "Estimate" in sections
    assert sections.index("Estimate") == sections.index("Rollback") + 1
    assert sections.index("Escalation") == sections.index("Estimate") + 1
    assert "Estimate" in dd.DERIVED_PROFILE_PROSE_SECTIONS
    assert len(sections) == 12


def test_y_m6_rd_the_shape_check_runs_on_a_rendered_profile_section():
    profile = (
        "# P\n\n## Rollback\n\nRevert.\n\n## Estimate\n\n"
        + ESTIMATE_BODY
        + "\n## Escalation\n\nNone.\n"
    )
    assert _validate(profile) == []
    broken = profile.replace(
        "### Cheaper safe alternative\n\nNone cheaper that is safe: 2 h / 5 h.\n\n", ""
    )
    assert any("Cheaper safe alternative" in p for p in _validate(broken))


def test_y_m6_rd_the_template_carries_the_estimate_in_both_parts():
    text = _read("Docs", "templates", "tech-spec.md")
    marker = "# Release-derived implementation profile"
    standard, derived = text[: text.index(marker)], text[text.index(marker) :]
    for part in (standard, derived):
        assert "\n## Estimate\n" in part
        for name in SUBSECTIONS:
            assert f"\n### {name}\n" in part, name
        assert HEADER in part
    assert (
        derived.index("## Rollback") < derived.index("## Estimate") < derived.index("## Escalation")
    )


def test_y_m6_rd_feature_define_7d_checks_the_estimate_before_the_handoff():
    text = _norm(_read("skills", "feature-define", "SKILL.md"))
    step_d = text[
        text.index("d. **Before handoff**") : text.index("e. **Sequencing after handoff.**")
    ]
    validate = step_d.index("dia_definition.validate_derived_profile(")
    estimate = step_d.index("dia_definition.validate_estimate_section(")
    assert validate < estimate
    assert "non-empty result stops" in step_d
    assert "architecture" in step_d
    stops = _norm(_read("skills", "feature-define", "SKILL.md"))
    assert "validate_estimate_section" in stops[stops.index("## Stop conditions") :]


# ---------------------------------------------------------------------------
# Y-M6-3 / Y-M6-4 (F3) — the seams and the playbook
# ---------------------------------------------------------------------------


def test_y_m6_3_tech_spec_checks_before_the_high_risk_architecture_handoff():
    text = _norm(_read("skills", "tech-spec", "SKILL.md"))
    ops = text[text.index("## Operations") : text.index("## Outputs")]
    assert "dia_definition.validate_estimate_section(" in ops
    assert "High-Risk architecture" in ops
    assert ops.index("dia_definition.validate_estimate_section(") > ops.index(
        "Write `<feature_docs_dir>/<id>/tech-spec.md`"
    )


def test_y_m6_3_task_plan_checks_every_new_package_before_its_id():
    text = _norm(_read("skills", "task-plan", "SKILL.md"))
    op6 = text[text.index("6. Compute the task-plan fingerprint") : text.index("7. **Carry")]
    check = op6.index("dia_definition.validate_estimate_section(")
    assert check < op6.index("dia_definition.compute_planning_package_id(")
    for phrase in ("Standard-lifecycle", "Release-derived", "before r7"):
        assert phrase in op6, phrase
    assert "non-empty result stops" in op6


def test_y_m6_3_a_standard_package_without_an_estimate_stops_and_with_one_proceeds(spec):
    without = spec[: spec.index("## Estimate")] + spec[spec.index("## CF-68") :]
    assert _validate(without), "no package id may be computed for this package"
    assert _validate(spec) == []


def test_y_m6_4_review_planning_blocks_on_an_absent_estimate_with_values_advisory():
    text = _norm(_read("Docs", "governance", "chatgpt-playbooks", "review-planning.md"))
    design = text[text.index("### Design axis") : text.index("### Task-plan axis")]
    assert "Estimate" in design
    assert "blocking" in design
    assert "advisory" in design
    assert "re-plan" in design


def test_scope_change_and_repair_step_7_carry_the_estimate_items():
    for rel in (
        ("skills", "_shared", "scope-change.md"),
        ("skills", "_shared", "implementation-repair.md"),
    ):
        text = _norm(_read(*rel))
        for name in SUBSECTIONS:
            assert name in text, (rel, name)
    repair = _norm(_read("skills", "_shared", "implementation-repair.md"))
    step8 = repair[repair.index("8. **If unresolved:**") : repair.index("9. **")]
    assert "Estimate" in step8


def test_fast_routes_without_an_estimate_check_or_a_fast_fix_marker():
    # #798: `--fast` routes to Micro or a single-task Normal Feature; the Fast-Fix lane
    # and its marker are retired.
    text = _read("skills", "feature-define", "SKILL.md")
    fast = text[text.index("6. **`--fast`:**") : text.index("7. **`--release-derived`:**")]
    assert "validate_estimate_section" not in fast
    assert "no Fast-Fix marker" in _norm(fast)


def test_y_m6_rd_the_renderer_emits_the_estimate_in_the_closed_order_and_requires_it():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_derived_profile_definition as tdp

    kwargs = {
        "feature": tdp.CLEAN_FEATURE,
        "title": "Bounded slice",
        "release": "release-1",
        "release_feature": "F-A",
        "milestone": "M0",
        "authority_epoch": tdp.EPOCH,
        "authorities": tdp.AUTHORITIES,
        "implements": tdp.IMPLEMENTS,
        "escalations": [],
    }
    bodies = dict(tdp.PROSE_BODIES, Estimate=ESTIMATE_BODY)
    profile = dd.build_derived_profile(sections=bodies, **kwargs)
    headings = [h for h, _ in dd.split_profile_sections(profile)]
    assert headings == list(dd.DERIVED_PROFILE_SECTIONS)
    assert _validate(profile) == []
    without = dict(bodies)
    del without["Estimate"]
    with pytest.raises(dd.DefinitionError) as exc:
        dd.build_derived_profile(sections=without, **kwargs)
    assert exc.value.reason == dd.PROFILE_SECTION_MISSING
    invalid = dict(bodies, Estimate=ESTIMATE_BODY.replace("### Effort", "### Effort guess"))
    assert any(
        "### Effort" in p for p in _validate(dd.build_derived_profile(sections=invalid, **kwargs))
    )
