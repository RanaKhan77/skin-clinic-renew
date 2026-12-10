"""F431-T10 (#441) — canonical documents, governance records, and the
Canonical Document Impact Audit reconciliation.

This task's deliverable is documentation, so the temptation is a suite of
keyword greps. That is explicitly NOT what these tests are. Every claim a
canonical document makes here is paired with a **live probe of the thing it
claims**, executed through the real governance primitives against the real
artifacts:

* the recorded ``dia-mode`` closed set is compared against the set the real
  ``dia_definition.build_dia_mode_block`` / ``extract_dia_mode`` pair actually
  admits, swept over a candidate corpus — not against a copied literal;
* the definition-shape behaviour is **reproduced**, not asserted: the real
  per-shape matchers are run against the synthetic authority documents at the
  bound epoch, and the shape that actually defines ``RM-2`` / ``Q1a`` /
  ``TS-30a`` is the one the fixtures were written to carry;
* the ``Q*`` partial coverage (fail closed on an identifier only mentioned) is
  **recounted** from the document at the epoch;
* the mutable-marker residual is **demonstrated open** by flipping a Feature
  body's mode through the real parser and showing the real
  ``compute_task_plan_fingerprint`` does not move.

Assertions about the wording of one project's own records (its invariants,
glossary, codebase-state and onboarding documents) are not part of this suite:
those records are not engine behaviour. Only the live probes that accompanied
them are kept.

Nothing here claims that deterministic code understands documentation
semantics. Structure and reproducible facts are what is proved; correctness of
the prose is a distinct reviewer's call.

The rows that exercised the Canonical Document Impact Audit are removed with
nothing in their place: the audit, its module, its markers and ``inv#CDA-1..3``
are retired (#443, NR-10/AC4). Every assertion about how the code behaves NOW
is kept.

The frozen byte-identity and material-scope assertions this suite used to carry
are removed by Feature #443 (NR-7): they compared the worktree against a blob at
a pinned historical revision, so they expired whenever a later sibling task
landed. Every remaining assertion reads the CURRENT tree or exercises the
CURRENT code.
"""

from __future__ import annotations

import inspect
import json
import re
import sys
from pathlib import Path

import pytest
from authority_fixtures import fake_epoch_git  # noqa: F401  (serves the synthetic epoch from fixtures)

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
import dia_envelope as de  # noqa: E402
import dia_implement as di  # noqa: E402
import dia_release as drel  # noqa: E402
import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402

#: The bound Release authority epoch this Feature's subject matter references.
EPOCH = "5ee0c0de5ee0c0de5ee0c0de5ee0c0de5ee0c0de"

pytestmark = pytest.mark.usefixtures("fake_epoch_git")


TECH_SPEC_REL = "Docs/features/431/tech-spec.md"
LEAN_SPEC_REL = "Docs/governance/dia-workflow-lean-technical-spec.md"
GUIDE_REL = "Docs/dia-lean-workflow-guide.md"
IMPLEMENT_SKILL_REL = "skills/implement/SKILL.md"
FEATURE_STATUS_SKILL_REL = "skills/feature-status/SKILL.md"


#: Candidate mode values swept through the real write and read guards. The
#: accepted subset is DERIVED from this sweep, never copied from the module.
MODE_CANDIDATES = (
    "fast-fix",
    "release-derived",
    "Fast-Fix",
    "FAST-FIX",
    "release_derived",
    "releasederived",
    "release-derived ",
    " release-derived",
    "fastfix",
    "standard",
    "high-risk",
    "",
    "None",
)


# ---------------------------------------------------------------------------
# repository helpers
# ---------------------------------------------------------------------------


def _worktree(rel_path: str) -> str:
    path = ROOT / rel_path
    assert path.is_file(), f"missing file: {rel_path}"
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


# ---------------------------------------------------------------------------
# document helpers
# ---------------------------------------------------------------------------


def _section(text: str, heading_prefix: str) -> str:
    """A markdown section: from the line starting with `heading_prefix` up to
    the next heading of the same or shallower depth."""
    lines = text.splitlines()
    depth = len(heading_prefix) - len(heading_prefix.lstrip("#"))
    start = None
    for i, line in enumerate(lines):
        if line.startswith(heading_prefix):
            start = i
            break
    assert start is not None, f"section {heading_prefix!r} not found"
    for j in range(start + 1, len(lines)):
        stripped = lines[j].lstrip("#")
        this_depth = len(lines[j]) - len(stripped)
        if lines[j].startswith("#") and 0 < this_depth <= depth:
            return "\n".join(lines[start:j])
    return "\n".join(lines[start:])


def _table_row(text: str, first_cell_marker: str) -> list[str]:
    """The cells of the single table row whose first cell contains
    `first_cell_marker`."""
    matches = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells and first_cell_marker in cells[0]:
            matches.append(cells)
    assert len(matches) == 1, f"expected exactly one row for {first_cell_marker!r}, got {matches}"
    return matches[0]


def _backticked(text: str) -> list[str]:
    return re.findall(r"`([^`]+)`", text)


def _shapes_defining(document_text: str, identifier: str) -> set[str]:
    """Which of `dia_definition.DEFINITION_SHAPES` actually define `identifier`
    in this document. Uses the module's own matchers in its own declared order,
    so no second implementation of the shape rules exists here."""
    shapes: set[str] = set()
    for line in document_text.splitlines():
        for name, matcher in zip(dd.DEFINITION_SHAPES, dd._DEFINITION_MATCHERS, strict=True):
            if matcher(line, identifier):
                shapes.add(name)
    return shapes


# ===========================================================================
# T10-M1 — inv#74: the widened dia-mode set is recorded, and still closed
# ===========================================================================


def _accepted_modes_by_sweep() -> set[str]:
    """The set of values the real read guard accepts. Derived by execution,
    never copied from the module. (#798: `fast-fix` is still read but no longer
    written, so the recorded membership is the read set.)"""
    accepted = set()
    for candidate in MODE_CANDIDATES:
        block = "```dia-mode\n" + json.dumps({"v": 1, "mode": candidate}) + "\n```"
        try:
            parsed = dd.extract_dia_mode(f"Feature body\n\n{block}\n")
        except dd.DefinitionError:
            continue
        if parsed and parsed.get("mode") == candidate:
            accepted.add(candidate)
    return accepted


def test_m1_the_recorded_dia_mode_set_equals_the_set_the_code_accepts():
    """inv#74 requires the authoritative record of a closed vocabulary to state
    its membership. The membership is swept out of the live guards."""
    accepted = _accepted_modes_by_sweep()
    assert accepted == {"fast-fix", "release-derived"}, accepted

def test_m1_absence_of_the_marker_is_a_state_and_not_a_value():
    """Absence is the Standard/High-Risk state and the real parser returns None for it."""
    assert dd.extract_dia_mode("a Feature body with no marker at all") is None


# ===========================================================================
# T10-M2 — inv#CDA-1: no Feature mode escapes the canonical audit
# ===========================================================================


def test_m2_the_audit_that_no_mode_could_escape_is_retired_for_every_mode():
    """T10-M2 recorded that no Feature mode escaped the canonical audit. The
    audit is now retired for ALL of them (#443, NR-10/AC4), which preserves that
    property in the only way a removal can: there is nothing left to escape, for
    any mode, and no smaller audit took its place."""
    import importlib.util

    assert importlib.util.find_spec("dia_canon_audit") is None
    assert not (ROOT / "scripts/governance/dia_canon_audit.py").exists()
    assert "```dia-canon-audit" not in _worktree("Docs/templates/tech-spec.md")
    assert "Canonical Document Impact Plan" not in dd.DERIVED_PROFILE_SECTIONS
    for retired in ("inv#CDA-1", "inv#CDA-2", "inv#CDA-3"):
        assert retired not in _worktree("skills/verify/SKILL.md")
        assert retired not in _worktree("skills/release/SKILL.md")


# ===========================================================================
# T10-M3 — the R-n and Rn namespaces stay separate
# ===========================================================================

def test_m3_the_R_hyphen_n_and_Rn_namespaces_are_refused_under_each_others_key():
    """The real registry refuses each identifier under the other's key."""
    with pytest.raises(dd.DerivedBindingError) as first:
        dd.resolve_namespace("responsibilities", "R-5")
    assert first.value.reason == dd.IDENTIFIER_OUTSIDE_NAMESPACE
    with pytest.raises(dd.DerivedBindingError) as second:
        dd.resolve_namespace("baselineDecisions", "R5")
    assert second.value.reason == dd.IDENTIFIER_OUTSIDE_NAMESPACE


# ===========================================================================
# T10-M4 — codebase-state reflects the material implemented state
# ===========================================================================

#: (label, name of the implemented thing, live probe of it).
MATERIAL_STATE_CLAIMS = (
    ("mode enum", "DIA_MODES", lambda: dd.DIA_MODES == ("fast-fix", "release-derived")),
    ("derived binding", "build_dia_derived_block", lambda: callable(dd.build_dia_derived_block)),
    ("epoch reader", "read_path_at_epoch", lambda: callable(dd.read_path_at_epoch)),
    ("namespace registry", "NAMESPACE_REGISTRY", lambda: len(dd.NAMESPACE_REGISTRY) == 11),
    (
        "identifier existence",
        "validate_identifier_existence",
        lambda: callable(dd.validate_identifier_existence),
    ),
    (
        "definition-time profile",
        "validate_derived_profile",
        lambda: callable(dd.validate_derived_profile),
    ),
    ("conversion entry", "CONVERSION_TRIGGER", lambda: bool(dd.CONVERSION_TRIGGER)),
    (
        "mode predicate",
        "is_release_derived_mode",
        lambda: di.is_release_derived_mode({"v": 1, "mode": "release-derived"}) is True,
    ),
    ("mode-aware next action", "resolve_next_action", lambda: callable(di.resolve_next_action)),
)


@pytest.mark.parametrize(
    "label,needle,probe", MATERIAL_STATE_CLAIMS, ids=[c[0] for c in MATERIAL_STATE_CLAIMS]
)
def test_m4_each_material_change_is_live(label, needle, probe):
    assert probe(), f"the live probe for {label!r} ({needle}) failed"


def test_m4_resolve_next_action_is_genuinely_mode_aware():
    """The record claims `resolve_next_action` became mode-aware. Prove it: two
    snapshots differing ONLY by the supplied mode must produce different
    actions, and the derived one must never ask for a Feature-local PRD."""
    base = {"feature": 431, "prd_present": False, "spec_present": False}
    standalone = di.resolve_next_action(dict(base))
    derived = di.resolve_next_action(dict(base, dia_mode={"v": 1, "mode": "release-derived"}))
    assert standalone != derived
    assert "no PRD yet" in standalone["text"], standalone
    assert "release-derived" in derived["text"], derived
    assert "PRD" not in derived["text"], derived


def test_m4_feature_status_supplies_the_mode_through_the_single_parser():
    skill = _worktree(FEATURE_STATUS_SKILL_REL)
    assert "extract_dia_mode" in skill, FEATURE_STATUS_SKILL_REL
    assert "dia_mode" in skill


# ===========================================================================
# T10-M4b — the three recording obligations carried into this task
# ===========================================================================


def test_definition_shapes_are_mixed_within_one_corpus():
    """The authority documents mix the three definition shapes within one
    corpus. This reproduces which shape defines which identifier with the
    module's own matchers, so the claim is a measured fact."""
    baseline = dd.read_path_at_epoch(ROOT, EPOCH, dd.RELEASE_1_BASELINE_PATH)
    reasoner = dd.read_path_at_epoch(ROOT, EPOCH, dd.REASONER_GATEWAY_TECH_SPEC_PATH)

    # `RM-*` is defined by a bold-led list item, not a table row.
    assert _shapes_defining(baseline, "RM-2") == {"leading-bold-run"}
    # Neither `Q*` form is a table row.
    assert _shapes_defining(baseline, "Q1a") == {"leading-bold-run"}
    assert _shapes_defining(baseline, "Q4") == {"markdown-heading"}
    # `TS-30a` exists only as a heading; `TS-31a` only as a table first cell.
    assert _shapes_defining(reasoner, "TS-30a") == {"markdown-heading"}
    assert _shapes_defining(reasoner, "TS-31a") == {"table-first-cell"}
def test_the_q_namespace_partial_coverage_is_recounted():
    """A fail-closed limitation, not a licence to weaken the validator: an
    identifier that only appears in prose is not defined. The two numbers are
    recounted from the document at the epoch."""
    baseline = dd.read_path_at_epoch(ROOT, EPOCH, dd.RELEASE_1_BASELINE_PATH)
    q = next(ns for ns in dd.NAMESPACE_REGISTRY if ns.name == "Q")
    token = re.compile(r"(?<![0-9A-Za-z_-])(" + q.pattern.pattern + r")(?![0-9A-Za-z_-])")
    appearing = sorted(set(token.findall(baseline)))
    defined = sorted(i for i in appearing if dd.document_defines_identifier(baseline, i))
    assert len(appearing) == 7, appearing
    assert defined == ["Q1a", "Q1b", "Q4"], defined
def test_definition_not_mention_semantics_are_preserved():
    """The limitation above must not have been 'fixed' by relaxing the rule."""
    baseline = dd.read_path_at_epoch(ROOT, EPOCH, dd.RELEASE_1_BASELINE_PATH)
    # The baseline's own sentence "no R-10 exists" must still not define R-10.
    assert "R-10" in baseline
    assert not dd.document_defines_identifier(baseline, "R-10")
    # And the shapes tuple must still be exactly the three T3 established.
    assert dd.DEFINITION_SHAPES == (
        "table-first-cell",
        "markdown-heading",
        "leading-bold-run",
    )


def _post_implementation_snapshot(planning_gate: str) -> dict:
    """A #431-shaped lifecycle snapshot at the point Verify runs: derived mode,
    spec present, task plan present, every child task at Review, verification
    not yet done. Only `planning_gate` varies between the two calls below, so
    any difference in the resolved action is attributable to it."""
    return {
        "feature": 431,
        "dia_mode": {"v": 1, "mode": "release-derived"},
        "spec_present": True,
        "task_plan_present": True,
        "planning_gate": planning_gate,
        "planning_package_id": "b7f0" * 16,
        "package_changed": False,
        "tasks": [{"n": n, "status": "Review"} for n in range(432, 442)],
        "verification_done": False,
        "merged": False,
        "head": "9cb2c710",
    }


def test_the_freshness_proxy_residual_is_recorded_as_resolved_and_its_machinery_is_gone():
    """(e) The residual this record named had three consumers, and #443/NR-8
    removed the mechanism that produced it rather than working around it.

    What is probed live, not asserted in prose:

    * the freshness proxy and its lineage trailer are **absent** from
      `dia_envelope` — the three helpers, the regex and the resolver;
    * `resolve_next_action` no longer has a separate spec gate to be stale:
      one `planning_gate`, bound to the planning package id, yields exactly one
      action, and a stale one asks for `Review planning`, never a retired
      command;
    * Release stays outside it, exactly as before — `assert_release_preflight`
      takes no planning gate at all;
    """
    # --- the machinery is gone ----------------------------------------------
    for symbol in (
        "resolve_planning_freshness",
        "gather_freshness_range",
        "format_lineage_trailer",
        "parse_lineage_trailer",
        "_LINEAGE_RE",
    ):
        assert not hasattr(de, symbol), f"dia_envelope.{symbol} must be deleted (#443, NR-8)"

    # --- the resolver: one planning gate, one action ------------------------
    accepted = di.resolve_next_action(_post_implementation_snapshot("accepted"))
    stale = di.resolve_next_action(_post_implementation_snapshot("stale"))
    assert accepted == {"kind": "claude-command", "text": "Verify Feature #431"}, accepted
    assert stale == {
        "kind": "chatgpt-review",
        "text": "Review planning for #431",
        "revision": "b7f0" * 16,
    }, stale
    for retired in ("Review PRD", "Review technical specification", "Review task plan"):
        assert retired not in stale["text"], stale

    # --- the release boundary is unchanged ----------------------------------
    preflight = inspect.signature(drel.assert_release_preflight).parameters
    assert "spec_gate" not in preflight and "planning" not in " ".join(preflight), preflight
# ===========================================================================
# T10-M5 — Architecture.summary.md stays no-change, with a concrete reason
# ===========================================================================


# ===========================================================================
# T10-M6 — governance records carry the third mode consistently
# ===========================================================================


def test_m6_the_lean_spec_carries_the_third_mode_in_2_1_2_3_and_11():
    spec = _worktree(LEAN_SPEC_REL)
    s21 = _section(spec, "### 2.1 ")
    assert "--release-derived" in s21, s21
    s23 = _section(spec, "### 2.3 ")
    assert "release-derived" in s23, s23
    s11 = _section(spec, "## 11. ")
    assert "Release-derived" in s11, s11


def test_m6_the_lean_spec_acceptance_criteria_cover_the_third_mode():
    spec = _worktree(LEAN_SPEC_REL)
    ac21 = _table_row(spec, "AC21")
    assert "release-derived" in " ".join(ac21).lower(), ac21
    ac14 = _table_row(spec, "AC14")
    assert "5+3" in " ".join(ac14), ac14


@pytest.mark.parametrize("rel", (GUIDE_REL,))
def test_m6_the_release_derived_interaction_accounting_agrees_across_records(rel):
    cells = _table_row(_worktree(rel), "**Release-derived**")
    claude, chatgpt = _backticked(cells[1]), _backticked(cells[2])
    assert len(claude) == 5, (rel, claude)
    assert len(chatgpt) == 2, (rel, chatgpt)
    assert not any("Write tech spec" in c for c in claude), (rel, claude)
    assert not any("Review PRD" in c for c in chatgpt), (rel, chatgpt)
    assert any("Review planning" in c for c in chatgpt), (rel, chatgpt)


@pytest.mark.parametrize("rel", (GUIDE_REL,))
def test_m6_the_command_tables_name_the_real_entry_points(rel):
    text = _worktree(rel)
    assert "--release-derived" in text, rel
    assert (
        dd.CONVERSION_TRIGGER in text
    ), f"{rel} must name the conversion trigger by its live literal"


def test_m6_validate_workflow_still_passes():
    assert vw.run_checks() == []


# ===========================================================================
# T10-M7 — the mutable-marker residual, stated and demonstrably open
# ===========================================================================


def test_m7_a_post_hoc_mode_flip_does_not_move_the_task_plan_fingerprint():
    """The residual is demonstrated, not asserted. The real parser sees a real
    mode change on the Feature body; the real fingerprint does not move,
    because the Feature body is not one of its inputs."""
    tasks = [
        {"n": 441, "key": "F431-T10", "body": "Canonical reconciliation\n"},
        {"n": 440, "key": "F431-T9", "body": "Review instruments\n"},
    ]
    edges = [[441, 440]]
    before = dd.compute_task_plan_fingerprint(tasks, edges)

    fast = 'Feature body\n\n```dia-mode\n{"v": 1, "mode": "fast-fix"}\n```\n'
    derived = f"Feature body\n\n{dd.build_dia_mode_block('release-derived')}\n"
    assert dd.extract_dia_mode(fast)["mode"] == "fast-fix"
    assert dd.extract_dia_mode(derived)["mode"] == "release-derived"

    after = dd.compute_task_plan_fingerprint(tasks, edges)
    assert before == after, "the fingerprint must be unchanged — that IS the residual"


# ===========================================================================
# T10-M8 — the audit is fully reconciled at --phase verify
# ===========================================================================


# ===========================================================================
# T10-M9 — boundary regressions at the Feature boundary
# ===========================================================================


def test_boundary_the_delegation_bundle_contract_is_the_closed_eleven():
    # #798: `preparedContextDigest` (the #710 A8 widening) is narrowed away with
    # `dia_context`; the closed eleven are the original contract again.
    """The byte-identity halves of this assertion compared the live modules
    against the blob at the frozen base; #443/NR-7 removes them. The closed
    delegation-bundle contract is asserted LIVE against the real module and is
    kept — it is the contract this Feature actually depends on."""
    assert di.IMPLEMENTATION_CONTEXT_KEYS == (
        "prdRevision",
        "prdBody",
        "techSpecRevision",
        "techSpecBody",
        "taskBody",
        "fingerprint",
        "dependencyFacts",
        "repositoryPaths",
        "checkpoint",
        "worktree",
        "taskBranch",
    )


def test_boundary_exactly_seven_installed_skills_each_disable_model_invocation():
    """The installed set is read off the real installer and cross-checked
    against the real workflow validator's own list, never restated here. The
    `skills/` directory also holds pre-lean, uninstalled adapters, so counting
    directories would be the wrong measure."""
    assert len(inst.SKILLS) == 7, inst.SKILLS
    assert inst.SKILLS == vw.SEVEN_LEAN, (inst.SKILLS, vw.SEVEN_LEAN)
    for name in inst.SKILLS:
        rel = f"skills/{name}/SKILL.md"
        text = _worktree(rel)
        assert "disable-model-invocation: true" in text, rel
