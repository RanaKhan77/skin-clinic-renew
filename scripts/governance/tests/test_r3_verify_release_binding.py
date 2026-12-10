"""R3 (#457) — Verify/Release binding, canonical-audit retirement, and the two
blocking workflow-correctness corrections that precede them.

Four contracts are exercised here, all behavioural (real call sites, real
records, real files — never a fixture or an import shim):

**B3 — the correction budget carries an identity, not just a count.**
``correctionProblemId`` joins the closed reservation schema as a REQUIRED key
with a nullable value. The `correcting` edge sets it, the durable pair
``(correctionProblemId, correctionAttempts)`` is the only budget authority, and
`assert_correction_permitted` judges from that pair rather than from an
in-memory dictionary a resumed coordinator would not have.

**B4 — one durable authority at integration.** The coordinator's pre-integration
gate and `move_task_to_review`'s Status gate must be the SAME durable read, or
they can disagree — which already merged a branch the durable gate then refused
to move.

**NR-6 — Verify records the revision it checked; Release permits nothing
substantive after it.** One front-matter line in the verification record, one
new condition in `assert_release_preflight` that compares CONTENT (a changed-path
set), never SHA equality.

**NR-10 — the canonical-document audit is retired with nothing in its place**,
while the four correctness properties it used to prove survive as instructions
and as one live, CI-enforced invariant-reference check.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
import subprocess
import sys
from pathlib import Path

import pytest

GOV = Path(__file__).resolve().parents[1]
ROOT = GOV.parents[1]
CI_ROOT = Path(__file__).resolve().parent / "fixtures" / "ci"  # the reference CI (DIA's workflows, pyproject, invariants)
sys.path.insert(0, str(GOV))

import dia_definition as dd  # noqa: E402
import dia_gh  # noqa: E402
import dia_implement as di  # noqa: E402
from dia_markers import build_marker  # noqa: E402

FEATURE = 443
TASK = 457
SESSION = "33333333-3333-4333-8333-333333333333"
REVISION = "abcdef12" * 5
OTHER_REVISION = "12345678" * 5


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _dl():
    assert importlib.util.find_spec("dia_lock") is not None
    return importlib.import_module("dia_lock")


def _drel():
    return importlib.import_module("dia_release")


def _vw():
    return importlib.import_module("validate_workflow")


class StubRefStore:
    """GitHub's real create-if-absent ref semantics, plus the single Status
    write `move_task_to_review` performs."""

    def __init__(self):
        self.refs: dict[str, str] = {}
        self.blobs: dict[str, str] = {}
        self.status_writes: list[tuple] = []
        self._n = 0

    def create_blob(self, content: str) -> str:
        self._n += 1
        sha = f"{self._n:040x}"
        self.blobs[sha] = content
        return sha

    def create_ref(self, ref: str, sha: str) -> None:
        if ref in self.refs:
            raise dia_gh.RefExistsError(f"HTTP 422: Reference already exists (create {ref})")
        self.refs[ref] = sha

    def read_ref(self, ref: str):
        return self.refs.get(ref)

    def read_blob(self, sha: str) -> str:
        return self.blobs[sha]

    def cas_update_ref(self, ref: str, sha: str, expected_oid: str) -> None:
        if self.refs.get(ref) != expected_oid:
            raise dia_gh.RefCasError(f"{ref} no longer points at {expected_oid}")
        self.refs[ref] = sha

    def delete_ref(self, ref: str) -> None:
        self.refs.pop(ref, None)

    def set_status(self, issue, expected_current, new_status):
        self.status_writes.append((issue, expected_current, new_status))


def _v2(dl):
    """A single-lane reservation in the one (strict, #798) schema."""
    return dl.build_reservation_record(
        feature=FEATURE,
        coordinator_id="dia-f443-coord",
        session_id=SESSION,
        owner="coordinator-login",
        acquired_at="A",
        authorized_max_parallel_tasks=1,
        lane=dl.build_lane(
            task=TASK,
            task_key="R3",
            implementation_agent_id="dia-f443-impl-r3",
            reviewer_agent_id="dia-f443-review-r3",
            worktree="C:/dia-wt/f443-r3",
            task_branch="task/f443-r3",
            base_revision=None,
        ),
    )


def _record(dl, **overrides):
    """The flat lane view the pure lifecycle gates read, with `overrides` applied."""
    rec = dl.lane_view(_v2(dl))
    rec.update(overrides)
    return rec


# ===========================================================================
# B3 — the durable per-problem correction budget
# ===========================================================================


def test_b3_a_new_reservation_carries_the_problem_id_key_with_a_null_value():
    """`correctionProblemId` is required as a KEY and nullable in VALUE, so a
    resumed coordinator always has somewhere to read the current problem from,
    and `None` unambiguously means "no correction has been attempted yet"."""
    dl = _dl()
    rec = _record(dl)
    assert "correctionProblemId" in rec, (
        "a new reservation does not carry `correctionProblemId` at all, so the "
        "durable budget has a count with no identity"
    )
    assert rec["correctionProblemId"] is None
    assert rec["correctionAttempts"] == 0
    assert "correctionProblemId" in dl.LANE_FIELDS
    # It survives the real durable round-trip; the pair lives on the lane.
    restored = dl.parse_reservation_blob(dl.serialize_reservation(_v2(dl)))
    assert dl.lane_view(restored)["correctionProblemId"] is None


def test_b3_a_record_missing_the_problem_id_key_is_not_a_valid_reservation():
    """Forward-looking only: an old blob simply fails the closed-schema check.
    There is no compatibility reader, no migration and no version bridge."""
    dl = _dl()
    legacy = _v2(dl)
    del legacy["lanes"][0]["correctionProblemId"]
    with pytest.raises(dl.LockError) as exc:
        dl.validate_reservation_record(legacy)
    assert exc.value.reason == "ambiguous"


def test_b3_the_correcting_edge_records_the_problem_identity():
    dl = _dl()
    corrected = di.apply_reservation_transition(_record(dl), "correcting", problem_id="P1")
    assert corrected["correctionProblemId"] == "P1"
    assert corrected["correctionAttempts"] == 1


def test_b3_a_second_attempt_on_the_same_problem_increments_the_pair():
    dl = _dl()
    rec = _record(dl, state="correcting", correctionProblemId="P1", correctionAttempts=1)
    back = di.apply_reservation_transition(rec, "active")
    second = di.apply_reservation_transition(back, "correcting", problem_id="P1")
    assert second["correctionProblemId"] == "P1"
    assert second["correctionAttempts"] == 2


def test_b3_a_different_problem_resets_the_consecutive_budget_to_one():
    dl = _dl()
    rec = _record(dl, correctionProblemId="P1", correctionAttempts=2)
    switched = di.apply_reservation_transition(rec, "correcting", problem_id="P2")
    assert switched["correctionProblemId"] == "P2"
    assert switched["correctionAttempts"] == 1


def test_b3_the_correcting_edge_requires_a_problem_identity():
    """A correction with no problem is a count with no identity — exactly the
    defect this correction removes — so the edge refuses it."""
    dl = _dl()
    for bad in (None, "", "   "):
        with pytest.raises(di.ImplementError):
            di.apply_reservation_transition(_record(dl), "correcting", problem_id=bad)


def test_b3_attempts_one_and_two_are_permitted_and_the_third_needs_the_tl_record():
    dl = _dl()
    fresh = _record(dl)
    assert di.assert_correction_permitted(fresh, problem_id="P1") == 1

    one = _record(dl, correctionProblemId="P1", correctionAttempts=1)
    assert di.assert_correction_permitted(one, problem_id="P1") == 2

    two = _record(dl, correctionProblemId="P1", correctionAttempts=2)
    with pytest.raises(di.IsolationError) as exc:
        di.assert_correction_permitted(two, problem_id="P1")
    assert exc.value.reason == "k3-bound"  # K3 (#798): attempt 3 needs the TL record


def test_b3_a_new_problem_is_permitted_even_at_an_exhausted_count():
    """The pair is the CURRENT CONSECUTIVE problem, so a different problem is
    attempt 1 regardless of how much the previous one spent."""
    dl = _dl()
    spent = _record(dl, correctionProblemId="P1", correctionAttempts=2)
    assert di.assert_correction_permitted(spent, problem_id="P2") == 1


def test_b3_assert_correction_permitted_takes_no_in_memory_budget():
    """The durable pair is the ONLY authority: no parallel in-memory dictionary
    may be threaded through the gate, because a resumed coordinator has none."""
    params = inspect.signature(di.assert_correction_permitted).parameters
    assert "budget" not in params, (
        "the gate still accepts an in-memory CorrectionBudget, so the durable "
        "pair is not the authority it claims to be"
    )


def test_b3_resume_continues_the_budget_from_the_durable_pair_alone():
    """A fresh process, holding nothing but the ref, refuses the third attempt.
    No reconstruction helper exists or is needed."""
    dl = _dl()
    store = StubRefStore()
    acquired = dl.acquire(store, feature=FEATURE, record=_v2(dl))
    rec, oid = acquired["record"], acquired["oid"]

    for _ in range(2):
        rec, oid = dl.transition(
            store,
            feature=FEATURE,
            record=rec,
            expected_oid=oid,
            to_state="correcting",
            problem_id="P1",
        )
        rec, oid = dl.transition(
            store, feature=FEATURE, record=rec, expected_oid=oid, to_state="active"
        )

    # A resumed coordinator knows nothing but the durable blob.
    resumed, _oid = dl.read_reservation(store, feature=FEATURE)
    resumed = dl.lane_view(resumed)  # #710 AC31: the durable pair lives on the v2 lane
    assert resumed["correctionProblemId"] == "P1"
    assert resumed["correctionAttempts"] == 2
    with pytest.raises(di.IsolationError):
        di.assert_correction_permitted(resumed, problem_id="P1")
    assert not hasattr(di, "rehydrate_budget")


def test_b3_the_reservation_path_no_longer_reads_an_in_memory_budget_class():
    """`CorrectionBudget` must not be a second source of truth for the
    reservation's budget: no reservation-path function may consult it."""
    src = _read("scripts/governance/dia_implement.py")
    start = src.index("def assert_correction_permitted")
    body = src[start : src.index("\ndef ", start + 10)]
    assert "CorrectionBudget" not in body


# ===========================================================================
# B4 — one durable authority at integration
# ===========================================================================


def _durable_fails_but_caller_passes(dl):
    """Set up the exact split that half-applied an integration: the durable
    reservation has NOT recorded a passing review; the coordinator's in-memory
    copy says it has."""
    store = StubRefStore()
    acquired = dl.acquire(store, feature=FEATURE, record=_v2(dl))
    forged = dict(acquired["record"])
    forged["reviewPassed"] = True
    forged["reviewedTaskRevision"] = REVISION
    return store, forged


def test_b4_dia_lock_exposes_a_durable_integration_gate():
    dl = _dl()
    assert hasattr(dl, "assert_integration_permitted"), (
        "there is no dia_lock-level durable integration gate, so the "
        "coordinator can only gate its own in-memory copy"
    )


def test_b4_the_durable_gate_refuses_when_the_durable_record_fails():
    """The in-memory copy passes `dia_implement.assert_integration_permitted`;
    the durable reservation does not. Integration must be refused."""
    dl = _dl()
    store, forged = _durable_fails_but_caller_passes(dl)

    di.assert_integration_permitted(forged, current_task_revision=REVISION)  # the split

    with pytest.raises(di.IsolationError):
        dl.assert_integration_permitted(
            store, feature=FEATURE, record=forged, current_task_revision=REVISION
        )


def test_b4_the_durable_gate_and_the_status_gate_agree_by_construction():
    """Both must refuse the same case, and no Status may be written."""
    dl = _dl()
    store, forged = _durable_fails_but_caller_passes(dl)
    with pytest.raises(di.IsolationError):
        dl.move_task_to_review(
            store, feature=FEATURE, task=TASK, record=forged, current_task_revision=REVISION
        )
    assert store.status_writes == []


def _passing_review():
    """#710 AC31: the recording inputs for a clean PASS of REVISION (#798: the outcome, the
    comment id and the task contract)."""
    body = build_marker(
        "dia-task-review",
        {
            "v": 1,
            "feature": FEATURE,
            "task": TASK,
            "taskKey": "R3",
            "reviewedRevision": REVISION,
            "scope": "full",
            "basis": {"priorReviewComment": None, "deltaFrom": None},
            "verdict": "PASS",
            "findings": [],
            "reexecuted": [],
            "reviewerAgentId": "dia-f443-review-r3",
        },
    )
    return {
        "outcome": di.classify_task_review(body),
        "comment_id": 5900000001,
        "contract": {"feature": FEATURE, "taskKey": "R3"},
    }


def test_b4_the_durable_gate_admits_a_genuinely_passing_durable_record():
    dl = _dl()
    store = StubRefStore()
    acquired = dl.acquire(store, feature=FEATURE, record=_v2(dl))
    # #710 AC31 / F1: a passing review is persisted only through the ONE
    # recording authority (reviewCommentId bound).
    rec, oid = dl.record_review(
        store,
        feature=FEATURE,
        record=acquired["record"],
        expected_oid=acquired["oid"],
        task=TASK,
        **_passing_review(),
    )
    durable = dl.assert_integration_permitted(
        store, feature=FEATURE, record=rec, current_task_revision=REVISION
    )
    assert dl.lane_view(durable)["reviewPassed"] is True
    dl.move_task_to_review(
        store, feature=FEATURE, task=TASK, record=rec, current_task_revision=REVISION
    )
    assert store.status_writes == [(TASK, "In Progress", "Review")]


def test_b4_the_durable_gate_cross_checks_identity():
    """A record describing a DIFFERENT reservation never passes, so the gate
    cannot be satisfied by handing it somebody else's record."""
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_v2(dl))
    alien = _record(dl, task=999, reviewPassed=True, reviewedTaskRevision=REVISION)
    with pytest.raises(dl.LockError) as exc:
        dl.assert_integration_permitted(
            store, feature=FEATURE, record=alien, current_task_revision=REVISION
        )
    assert exc.value.reason == "ambiguous"


def test_b4_the_gate_adds_no_third_condition():
    """Exactly the two NR-3 conditions, applied to the durable record — read off
    the EXECUTABLE statements, with the docstring excluded so prose about what
    was deliberately not built cannot satisfy or break the assertion."""
    tree = ast.parse(_read("scripts/governance/dia_lock.py"))
    fn = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "assert_integration_permitted"
    )
    statements = [n for n in fn.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    body = "\n".join(ast.unparse(n) for n in statements)
    assert "_durable_authority" in body
    assert "assert_integration_permitted" in body
    assert len(statements) == 3, f"the gate must be re-read, decide, return; got:\n{body}"
    for banned in ("coordinatorRerunResult", "rollback", "validate_evidence", "riskCase", "set_"):
        assert banned not in body


def test_b4_the_coordinator_is_instructed_to_use_the_durable_gate():
    text = _read("skills/implement/SKILL.md")
    integrate = text[text.index("6. **Integrate.**") : text.index("7. **Record actuals")]
    step0 = integrate  # #798 r5: the integrate step of the per-task loop
    assert "dia_lock.assert_integration_permitted" in step0, (
        "the coordinator still gates its own in-memory copy before integrating"
    )


# ===========================================================================
# NR-6 / AC1 — Verify records the revision it verified
# ===========================================================================


def test_ac1_the_verified_revision_round_trips_through_the_record():
    drel = _drel()
    doc = _read("Docs/templates/verification.md")
    written = drel.apply_verified_revision(doc, REVISION)
    assert drel.extract_verified_revision(written) == REVISION
    # One line, and it is front matter.
    assert written.startswith("---\n")
    assert written.count("verifiedRevision:") == 1


def test_ac1_rewriting_the_record_replaces_rather_than_appends():
    """Verify is idempotent: a second run must not accumulate records."""
    drel = _drel()
    doc = _read("Docs/templates/verification.md")
    once = drel.apply_verified_revision(doc, OTHER_REVISION)
    twice = drel.apply_verified_revision(once, REVISION)
    assert twice.count("verifiedRevision:") == 1
    assert drel.extract_verified_revision(twice) == REVISION


def test_ac1_a_missing_or_malformed_record_reads_as_absent():
    drel = _drel()
    assert drel.extract_verified_revision("# no front matter\n") is None
    assert drel.extract_verified_revision("---\nverifiedRevision: nope\n---\n") is None


def test_ac1_verify_is_instructed_to_write_the_record():
    text = _read("skills/verify/SKILL.md")
    assert "verifiedRevision" in text
    assert "dia_release.apply_verified_revision" in text


# ===========================================================================
# NR-6 / AC2 + R3-CC1/CC2 — Release permits no substantive change after Verify
# ===========================================================================


def _preflight_kwargs(**overrides):
    kwargs = {
        "pr": {
            "number": 454,
            "state": "OPEN",
            "is_draft": True,
            "merged": False,
            "head_sha": "f" * 40,
            "base_ref": "develop",
            "mergeable": "MERGEABLE",
        },
        "ci_conclusion": "success",
        "acceptance_review": {
            "reviewType": "final-acceptance",
            "verdict": "pass",
            "reviewedRevision": "f" * 40,
        },
        "feature_status": "Review",
        "main_branch": "main",
        "integration_branch": "develop",
        "feature": FEATURE,
        "verified_revision": REVISION,
        "changed_since_verified": [],
    }
    kwargs.update(overrides)
    return kwargs


def test_cc1_the_condition_is_satisfiable_after_verify_commits_its_own_record():
    """Verify's own commit advances the head, so SHA equality would be
    self-invalidating. The verification record alone must still pass."""
    drel = _drel()
    assert (
        drel.assert_release_preflight(
            **_preflight_kwargs(
                changed_since_verified=[f"Docs/features/{FEATURE}/verification.md"]
            )
        )
        is None
    )
    assert drel.assert_release_preflight(**_preflight_kwargs()) is None


def test_cc2_any_substantive_change_after_verify_fails_the_condition():
    drel = _drel()
    for path in (
        "scripts/governance/dia_lock.py",
        "skills/implement/SKILL.md",
        f"Docs/features/{FEATURE}/tech-spec.md",
    ):
        with pytest.raises(drel.ReleaseError) as exc:
            drel.assert_release_preflight(
                **_preflight_kwargs(
                    changed_since_verified=[
                        f"Docs/features/{FEATURE}/verification.md",
                        path,
                    ]
                )
            )
        assert "verif" in str(exc.value).lower()


def test_ac2_an_absent_or_malformed_verified_revision_fails_closed():
    drel = _drel()
    for bad in (None, "", "not-a-sha", "f" * 39):
        with pytest.raises(drel.ReleaseError):
            drel.assert_release_preflight(**_preflight_kwargs(verified_revision=bad))
    with pytest.raises(drel.ReleaseError):
        drel.assert_release_preflight(**_preflight_kwargs(changed_since_verified=None))


def test_ac2_exactly_one_new_condition_is_added():
    """No CI job, attestation, ancestry framework, proof ledger or second
    verification record comes with it."""
    src = _read("scripts/governance/dia_release.py")
    for banned in (
        "attestation",
        "regression_range",
        "FEATURE_REGRESSION_CHECKS",
        "assert_feature_regression_fresh",
        "ancestry",
        "ledger",
    ):
        assert banned not in src
    assert "verifiedRevision" in src


def test_ac2_release_is_instructed_to_supply_the_binding():
    text = _read("skills/release/SKILL.md")
    assert "verified_revision" in text
    assert "changed_since_verified" in text


# ===========================================================================
# NR-10 / AC3 + AC4 — the audit is retired, with nothing in its place
# ===========================================================================


def test_ac4_dia_canon_audit_is_deleted():
    assert not (ROOT / "scripts/governance/dia_canon_audit.py").exists()
    assert importlib.util.find_spec("dia_canon_audit") is None


def _live_instruction_files():
    return [
        *(ROOT / "skills").rglob("*.md"),
        *(ROOT / "Docs" / "governance" / "chatgpt-playbooks").rglob("*.md"),
        ROOT / "Docs/templates/tech-spec.md",
        ROOT / "Docs/templates/PRD.md",
        ROOT / "Docs/templates/verification.md",
        CI_ROOT / ".github/workflows/lint.yml",
    ]


def test_ac4_no_audit_marker_block_remains_anywhere_live():
    """The MARKER itself — a block a validator would parse — must be gone, this
    Feature's own tech spec included. Prose that NAMES the retired machinery in
    order to record its retirement is not a marker and is exactly what NR-10
    asks a spec to say."""
    paths = _live_instruction_files() + list((ROOT / "Docs" / "features" / "443").rglob("*.md"))
    offenders = []
    for path in paths:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for fence in ("```dia-canon-audit", "```dia-canon-candidate"):
            if fence in text:
                offenders.append(f"{path.relative_to(ROOT).as_posix()}: {fence}")
    assert offenders == []


def test_ac4_no_live_instruction_still_invokes_or_cites_the_audit():
    """No executable instruction may call the deleted module, record a
    candidate marker, or cite a retired invariant."""
    offenders = []
    for path in _live_instruction_files():
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for token in ("dia_canon_audit", "dia-canon-candidate", "inv#CDA", "dia-canon-audit"):
            if token in text:
                offenders.append(f"{path.relative_to(ROOT).as_posix()}: {token}")
    assert offenders == []


def test_ac4_the_shared_procedure_and_check_14_are_gone():
    assert not (ROOT / "skills/_shared/canonical-document-impact.md").exists()
    vw_src = _read("scripts/governance/validate_workflow.py")
    assert "_check_canonical_doc_wiring" not in vw_src
    assert "CANON_WIRED_SKILLS" not in vw_src


def test_ac4_the_ci_job_is_removed():
    text = (CI_ROOT / ".github/workflows/lint.yml").read_text(encoding="utf-8")
    assert "check-canonical-doc-audit" not in text
    assert "Canonical Document Impact Audit" not in text


def test_ac4_the_audit_lifecycle_functions_have_no_replacement_anywhere():
    banned = (
        "parse_candidate_markers",
        "merge_candidate_impacts",
        "unconsolidated_candidates",
        "build_audit_skeleton",
        "audit_required",
        "AUDIT_GLOBS",
    )
    offenders = []
    for path in (GOV).glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for token in banned:
            if token in text:
                offenders.append(f"{path.name}: {token}")
    assert offenders == []


def test_ac4_inv_cda_is_no_longer_defined():
    vw = _vw()
    defined = vw.valid_invariant_ids((CI_ROOT / "Docs/invariants.md").read_text(encoding="utf-8"))
    for retired in ("inv#CDA-1", "inv#CDA-2", "inv#CDA-3"):
        assert retired not in defined


# ===========================================================================
# NR-10 / AC3 + R3-CC3 — live invariant-reference validation survives
# ===========================================================================


def test_cc3_validate_invariant_refs_lives_in_validate_workflow():
    vw = _vw()
    invariants = (CI_ROOT / "Docs/invariants.md").read_text(encoding="utf-8")
    assert vw.validate_invariant_refs(["inv#74"], invariants).ok is True
    bad = vw.validate_invariant_refs(["inv#NOPE-999"], invariants)
    assert bad.ok is False
    assert any(p.code == "inv-invalid" for p in bad.problems)


def test_cc3_an_unknown_citation_on_the_live_surface_fails_the_validator(tmp_path):
    """Behavioural, not keyword-presence: a real skill file carrying a bogus
    `inv#N` must make `validate_workflow` report a failure."""
    vw = _vw()
    skill = ROOT / "skills/implement/SKILL.md"
    original = skill.read_text(encoding="utf-8")
    try:
        skill.write_text(original + "\n<!-- cites inv#NOPE-999 -->\n", encoding="utf-8")
        failures = vw.run_checks()
        assert any("inv#NOPE-999" in f for f in failures), (
            "an unresolvable invariant citation on the live workflow surface no "
            "longer fails validate_workflow, so it no longer fails CI"
        )
    finally:
        skill.write_text(original, encoding="utf-8")


def test_cc3_the_live_surface_currently_cites_only_real_invariants():
    vw = _vw()
    failures = [f for f in vw.run_checks() if "inv-invalid" in f or "cited invariant" in f]
    assert failures == []


def test_cc3_the_validator_runs_in_ci():
    """`validate_workflow.run_checks()` reaches CI through the governance suite,
    which the one authoritative corpus job collects (#710 A12, AR7: `ci-cd.yml`
    `coverage`; `test_ci_collects_governance_tests`).
    `test_validate_workflow.test_happy_path_real_repo_passes` asserts it returns
    NO failures, so an unresolvable citation fails the required CI run. No new
    CI job is added for this."""
    from test_f710_t11_workflows import _all_jobs, _is_corpus

    suite = _read("scripts/governance/tests/test_validate_workflow.py")
    assert "assert vw.run_checks() == []" in suite
    corpus = [(wf, key) for wf, key, job in _all_jobs() if _is_corpus(job)]
    assert corpus == [("ci-cd.yml", "coverage")], corpus


# ===========================================================================
# NR-10 / AC5 — the four retained correctness properties
# ===========================================================================


def _config_documents():
    import dia_config

    return dia_config.section("canonical_documents")["paths"]


def test_ac5_tech_spec_keeps_the_mandatory_canonical_read():
    text = _read("skills/tech-spec/SKILL.md")
    # The four documents are configuration (`canonical_documents`), not literals in the skill.
    assert "canonical_documents" in text, "tech-spec no longer names the canonical documents"
    assert len(_config_documents()) == 4


def test_ac5_verify_reads_the_four_documents_against_the_finished_feature():
    text = _read("skills/verify/SKILL.md")
    assert "canonical_documents" in text, "verify no longer reads the canonical documents"
    assert len(_config_documents()) == 4
    assert "genuinely changed" in text or "actually changed" in text


def test_ac5_final_acceptance_may_reject_stale_canonical_documentation():
    text = _read("Docs/governance/chatgpt-playbooks/final-acceptance-review.md")
    lowered = text.lower()
    assert "canonical" in lowered
    assert "stale" in lowered


# ===========================================================================
# Real boundary — the delivered condition over a REAL git range
# ===========================================================================


def test_real_git_range_drives_the_release_condition():
    """The changed-path set `release` feeds the gate is a real `git diff
    --name-only` over this repository, not a hand-made list."""
    drel = _drel()
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    changed = subprocess.run(
        ["git", "diff", "--name-only", f"{head}..{head}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert changed == []
    assert (
        drel.assert_release_preflight(
            **_preflight_kwargs(verified_revision=head, changed_since_verified=changed)
        )
        is None
    )

    parent = subprocess.run(
        ["git", "rev-parse", "HEAD~1"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    real_changed = subprocess.run(
        ["git", "diff", "--name-only", f"{parent}..{head}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert real_changed, "expected the last commit to have touched at least one path"
    with pytest.raises(drel.ReleaseError):
        drel.assert_release_preflight(
            **_preflight_kwargs(
                verified_revision=parent, changed_since_verified=real_changed
            )
        )


# ===========================================================================
# F501-T1 (#502) — NR-6 is UNCHANGED for every lane that is not a recorded
# Fast-Fix (#501, requirement 3) — what survives the lane's retirement (#798):
# every Feature, Standard/High-Risk or Release-derived, binds the NR-6 verified
# revision; no lane drops it.
# ===========================================================================

STANDARD_BODY = "A Standard/High-Risk Feature: no dia-mode marker at all.\n"
RELEASE_DERIVED_BODY = (
    'A Release-derived Feature.\n\n```dia-mode\n{"v": 1, "mode": "release-derived"}\n```\n'
)
FAST_FIX_BODY = 'A Fast-Fix Feature.\n\n```dia-mode\n{"v": 1, "mode": "fast-fix"}\n```\n'

NON_FAST_FIX_LANES = [
    pytest.param(STANDARD_BODY, id="standard-high-risk"),
    pytest.param(RELEASE_DERIVED_BODY, id="release-derived"),
]


@pytest.mark.parametrize("body", NON_FAST_FIX_LANES)
def test_f501_a_non_fast_fix_lane_still_refuses_a_missing_verified_revision(body):
    drel = _drel()
    assert dd.extract_dia_mode(body) in (None, {"v": 1, "mode": "release-derived"})
    with pytest.raises(drel.ReleaseError) as exc:
        drel.assert_release_preflight(**_preflight_kwargs(verified_revision=None))
    assert "verified revision" in str(exc.value).lower()


@pytest.mark.parametrize("body", NON_FAST_FIX_LANES)
def test_f501_a_non_fast_fix_lane_still_refuses_a_change_after_the_verified_revision(body):
    drel = _drel()
    changed = [
        f"Docs/features/{FEATURE}/verification.md",
        "scripts/governance/dia_release.py",
    ]
    with pytest.raises(drel.ReleaseError) as exc:
        drel.assert_release_preflight(**_preflight_kwargs(changed_since_verified=changed))
    assert "verif" in str(exc.value).lower()


@pytest.mark.parametrize("body", NON_FAST_FIX_LANES)
def test_f501_a_non_fast_fix_lane_still_refuses_an_unobserved_change_set(body):
    drel = _drel()
    with pytest.raises(drel.ReleaseError):
        drel.assert_release_preflight(**_preflight_kwargs(changed_since_verified=None))
