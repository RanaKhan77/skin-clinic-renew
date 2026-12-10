"""Correction / re-review invalidation, the reservation lifecycle, resume
reconciliation and the integration gate.

#443 / NR-5 collapsed the lifecycle this suite grew up around. Nine states
became three (`active -> correcting -> active -> released`); the transition
table, `GUARDED_WRITERS`, `apply_guarded_write`, guarded-field drift detection,
the durable reviewer-retirement list and the persisted `workerTermination`
blocker are deleted, and the tests that existed only to police them went with
them. What is left is what still decides something:

* `dia_implement.apply_reservation_transition` — the pure state machine, whose
  `correcting` edge unconditionally invalidates the prior review (M1);
* `dia_implement.assign_reviewer` — role separation, without retirement
  history (M2);
* `dia_implement.assert_correction_permitted` — `MAX_ATTEMPTS = 2` per
  `problem_id`, reserve-before-repair (M3);
* `dia_implement.reconcile_reservation` — the pure, deterministic re-entry
  plan (M4);
* `dia_implement.assert_integration_permitted` — NR-3's exactly two
  conditions, and `dia_lock.move_task_to_review`, the one Status path that
  evaluates them (M5, B3, B5);
* `dia_lock.transition` — the CAS half, whose loss is terminal (M7);
* the durable-authority rule: every write path and every ref deletion decides
  from the durable blob, never from the caller's copy (R1, N-A).
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
import json
import sys
import threading
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_gh  # noqa: E402
import dia_implement as di  # noqa: E402
from dia_markers import build_marker  # noqa: E402

FEATURE = 318
SESSION_A = "11111111-1111-4111-8111-111111111111"
SESSION_B = "22222222-2222-4222-8222-222222222222"

SPEC = ROOT / "Docs" / "governance" / "dia-workflow-lean-technical-spec.md"
SKILL = ROOT / "skills" / "implement" / "SKILL.md"
REPAIR = ROOT / "skills" / "_shared" / "implementation-repair.md"


def _dl():
    assert (
        importlib.util.find_spec("dia_lock") is not None
    ), "scripts/governance/dia_lock.py does not exist"
    return importlib.import_module("dia_lock")


class StubRefStore:
    """A transport stub with GitHub's REAL semantics for both primitives the
    design rests on: create-if-absent (422 on an existing ref) and
    compare-and-swap (`--force-with-lease` rejects a mismatched old OID). Both
    are serialised under one mutex, exactly as a single server-side operation
    is. Nothing here consults a clock."""

    def __init__(self):
        self.refs: dict[str, str] = {}
        self.blobs: dict[str, str] = {}
        self.create_ref_calls: list[tuple[str, str]] = []
        self.cas_calls: list[tuple[str, str, str]] = []
        self.deleted: list[str] = []
        self._n = 0
        self._mutex = threading.Lock()

    def create_blob(self, content: str) -> str:
        with self._mutex:
            self._n += 1
            sha = f"{self._n:040x}"
            self.blobs[sha] = content
            return sha

    def create_ref(self, ref: str, sha: str) -> None:
        with self._mutex:
            self.create_ref_calls.append((ref, sha))
            if ref in self.refs:
                raise dia_gh.RefExistsError(f"HTTP 422: Reference already exists (create {ref})")
            self.refs[ref] = sha

    def cas_update_ref(self, ref: str, new_sha: str, expected_old_sha: str) -> None:
        with self._mutex:
            self.cas_calls.append((ref, new_sha, expected_old_sha))
            current = self.refs.get(ref)
            if current != expected_old_sha:
                raise dia_gh.RefCasError(
                    f"! [rejected] {new_sha} -> {ref} (stale info)"  # the observable CAS failure
                )
            self.refs[ref] = new_sha

    def read_ref(self, ref: str):
        return self.refs.get(ref)

    def read_blob(self, sha: str) -> str:
        return self.blobs[sha]

    def delete_ref(self, ref: str) -> None:
        self.deleted.append(ref)
        self.refs.pop(ref, None)


def _v2(dl, *, task=324, session=SESSION_A, reviewer="reviewer-agent-1"):
    """A single-lane reservation in the one (strict, #798) schema."""
    return dl.build_reservation_record(
        feature=FEATURE,
        coordinator_id="coordinator-login",
        session_id=session,
        owner="coordinator-login",
        acquired_at="A",
        authorized_max_parallel_tasks=1,
        lane=dl.build_lane(
            task=task,
            task_key="T3",
            implementation_agent_id="impl-318-t3",
            reviewer_agent_id=reviewer,
            worktree="C:/dia-wt/t3",
            task_branch="task/318-t3-correction-rereview-resume",
            base_revision=None,
        ),
    )


def _record(dl, **kwargs):
    """The flat lane view the pure lifecycle gates read (`dia_lock.lane_view`)."""
    return dl.lane_view(_v2(dl, **kwargs))


def _as_record(dl, record):
    """The one-lane v2 record whose lane view is `record` (#798: `acquire` takes only the
    strict schema; a record that is already v2 is returned as it is)."""
    if "lanes" in record:
        return record
    identity = ("feature", "coordinatorId", "sessionId", "owner", "acquiredAt")
    return {
        "v": dl.RESERVATION_SCHEMA_VERSION,
        **{key: record[key] for key in identity},
        "authorizedMaxParallelTasks": 1,
        "maxParallelTasks": 1,
        "integrationQueue": [],
        "lanes": [{key: record[key] for key in dl.LANE_FIELDS}],
    }


def _reviewed(dl, *, revision="rev-1", passed=True, state="active"):
    """A record that has been through implementation, validation and a passing
    review."""
    rec = dict(_record(dl))
    rec.update(state=state, reviewedTaskRevision=revision, reviewPassed=passed)
    return rec


# ===========================================================================
# M1 / AC1 — a correction invalidates the review that preceded it (proof 6)
# ===========================================================================


def test_m1_the_lifecycle_is_the_three_declared_states():
    dl = _dl()
    assert tuple(dl.RESERVATION_STATES) == ("active", "correcting", "released")
    assert di.RESERVATION_STATES is dl.RESERVATION_STATES


def test_m1_the_correcting_edge_clears_the_review_and_the_reviewer():
    dl = _dl()
    out = di.apply_reservation_transition(_reviewed(dl), "correcting", problem_id="p1")
    assert out["state"] == "correcting"
    assert out["reviewPassed"] is False
    assert out["reviewerAgentId"] is None


def test_m1_the_correcting_edge_counts_the_attempt_against_its_problem():
    dl = _dl()
    rec = _reviewed(dl)
    rec["correctionProblemId"] = None
    rec["correctionAttempts"] = 0
    out = di.apply_reservation_transition(rec, "correcting", problem_id="p1")
    assert (out["correctionProblemId"], out["correctionAttempts"]) == ("p1", 1)
    again = di.apply_reservation_transition(out, "active")
    second = di.apply_reservation_transition(again, "correcting", problem_id="p1")
    assert (second["correctionProblemId"], second["correctionAttempts"]) == ("p1", 2)
    # A DIFFERENT problem is attempt 1, not attempt 3: the pair is the current
    # consecutive problem, never correction history.
    other = di.apply_reservation_transition(again, "correcting", problem_id="p2")
    assert (other["correctionProblemId"], other["correctionAttempts"]) == ("p2", 1)


def test_m1_the_correction_effects_cannot_be_overridden_by_updates():
    """The invalidation is UNCONDITIONAL: a caller that passes a contradicting
    update still gets an invalidated review, never a preserved one. The edge
    applies its effects AFTER the updates, so nothing can override them."""
    dl = _dl()
    passing = _reviewed(dl)
    assert passing["reviewPassed"] is True
    assert passing["reviewerAgentId"] == "reviewer-agent-1"
    for contradicting in ({"reviewPassed": True}, {"reviewerAgentId": "reviewer-agent-9"}):
        out = di.apply_reservation_transition(passing, "correcting", contradicting, problem_id="p1")
        assert out["reviewPassed"] is False
        assert out["reviewerAgentId"] is None


def test_m1_a_passing_review_at_the_reviewed_revision_is_usable():
    dl = _dl()
    di.assert_review_usable(_reviewed(dl, revision="rev-1"), current_task_revision="rev-1")


def test_m1_a_changed_task_revision_makes_the_prior_review_unusable():
    dl = _dl()
    with pytest.raises(di.ImplementError):
        di.assert_review_usable(_reviewed(dl, revision="rev-1"), current_task_revision="rev-2")


def test_m1_a_review_that_did_not_pass_is_never_usable():
    dl = _dl()
    with pytest.raises(di.ImplementError):
        di.assert_review_usable(
            _reviewed(dl, revision="rev-1", passed=False), current_task_revision="rev-1"
        )


def test_m1_after_a_correction_the_review_is_unusable_at_any_revision():
    dl = _dl()
    out = di.apply_reservation_transition(
        _reviewed(dl, revision="rev-1"), "correcting", problem_id="p1"
    )
    for revision in ("rev-1", "rev-2", None):
        with pytest.raises(di.ImplementError):
            di.assert_review_usable(out, current_task_revision=revision)


def test_m1_an_absent_reviewed_revision_is_never_usable():
    dl = _dl()
    rec = _reviewed(dl)
    rec["reviewedTaskRevision"] = None
    with pytest.raises(di.ImplementError):
        di.assert_review_usable(rec, current_task_revision=None)


def test_m1_an_illegal_transition_fails_closed():
    dl = _dl()
    # `released` is terminal, and `correcting` may only return to `active`.
    # (`active -> active` is NOT here: it is the legal self-step a clean round-0
    # review outcome is written on - correction round 2.)
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(
            dict(_reviewed(dl), state="released"), "correcting", problem_id="p1"
        )
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(dict(_reviewed(dl), state="released"), "released")
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(dict(_reviewed(dl), state="correcting"), "released")
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(
            dict(_reviewed(dl), state="correcting"), "correcting", problem_id="p1"
        )


def test_m1_the_transition_is_pure_and_does_not_mutate_its_input():
    dl = _dl()
    rec = _reviewed(dl)
    snapshot = json.dumps(rec, sort_keys=True)
    di.apply_reservation_transition(rec, "correcting", problem_id="p1")
    assert json.dumps(rec, sort_keys=True) == snapshot


def test_m1_a_transition_may_not_rewrite_an_identity_field():
    dl = _dl()
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(
            _reviewed(dl),
            "correcting",
            updates={"implementationAgentId": "someone-else"},
            problem_id="p1",
        )


# ===========================================================================
# M2 / AC2 — reviewer independence, WITHOUT retirement history (proof 7)
#
# NR-5, verbatim: "Retirement history is not retained and nothing replaces it.
# A round-3 reviewer may therefore be a round-1 reviewer; the PRD makes that
# call, and the reviewer is fresh-context regardless, so the reused identity
# carries no reused state." What survives is role separation, which is
# NR-11 load-bearing.
# ===========================================================================


def test_m2_a_new_reviewer_is_accepted_after_a_correction():
    dl = _dl()
    corrected = di.apply_reservation_transition(_reviewed(dl), "correcting", problem_id="p1")
    assert di.assign_reviewer(corrected, "reviewer-agent-2")["reviewerAgentId"] == (
        "reviewer-agent-2"
    )


def test_m2_the_prior_reviewer_may_be_appointed_again_in_a_later_round():
    """The deliberate, approved consequence of dropping the retirement list."""
    dl = _dl()
    corrected = di.apply_reservation_transition(_reviewed(dl), "correcting", problem_id="p1")
    back = di.apply_reservation_transition(corrected, "active")
    assert di.assign_reviewer(back, "reviewer-agent-1")["reviewerAgentId"] == "reviewer-agent-1"


@pytest.mark.parametrize("role", ["coordinatorId", "implementationAgentId"])
def test_m2_the_reviewer_may_not_be_the_coordinator_or_the_implementation_agent(role):
    dl = _dl()
    rec = _record(dl)
    with pytest.raises(di.IsolationError) as exc:
        di.assign_reviewer(rec, rec[role])
    assert exc.value.reason == "roles-not-distinct"


@pytest.mark.parametrize("bad", ("", "   ", "x", None, 42, "-leading-dash"))
def test_m2_a_malformed_reviewer_identifier_fails_closed(bad):
    dl = _dl()
    with pytest.raises(di.IsolationError) as exc:
        di.assign_reviewer(_record(dl), bad)
    assert exc.value.reason == "agent-identity-unrecordable"


def test_m2_assign_reviewer_is_pure():
    dl = _dl()
    rec = _record(dl)
    snapshot = json.dumps(rec, sort_keys=True)
    di.assign_reviewer(rec, "reviewer-agent-2")
    assert json.dumps(rec, sort_keys=True) == snapshot


def test_m2_the_schema_can_no_longer_express_a_retirement_list():
    """The field is not merely unused: the closed allow-list refuses it, so no
    code can come to depend on history the lifecycle does not keep."""
    dl = _dl()
    assert "retiredReviewerAgentIds" not in dl.RESERVATION_V2_FIELDS
    assert "retiredReviewerAgentIds" not in dl.LANE_FIELDS
    rec = _v2(dl)
    rec["lanes"][0]["retiredReviewerAgentIds"] = ["reviewer-agent-1"]
    with pytest.raises(dl.LockError) as exc:
        dl.validate_reservation_record(rec)
    assert exc.value.reason == "ambiguous"


# ===========================================================================
# M3 / AC3 — correction budget: 2 per problem_id, reserve-before-repair
# ===========================================================================


def _budgeted(dl, problem, attempts):
    """A reservation whose DURABLE pair says `problem` has spent `attempts`
    consecutive attempts (#443, NR-5). This is the whole budget: no in-memory
    tally exists, because a resumed coordinator holds only the ref."""
    return dict(
        _reviewed(dl, state="active"),
        correctionProblemId=problem,
        correctionAttempts=attempts,
    )


def test_m3_two_attempts_are_permitted_and_the_third_escalates():
    """K3 (#798): attempt 3 needs a recorded TL consultation, attempt 4 a human decision."""
    dl = _dl()
    assert di.assert_correction_permitted(_budgeted(dl, None, 0), problem_id="p1") == 1
    assert di.assert_correction_permitted(_budgeted(dl, "p1", 1), problem_id="p1") == 2
    with pytest.raises(di.IsolationError) as exc:
        di.assert_correction_permitted(_budgeted(dl, "p1", 2), problem_id="p1")
    assert exc.value.reason == "k3-bound"
    third = di.assert_correction_permitted(_budgeted(dl, "p1", 2), problem_id="p1", tl_record=7)
    assert third == 3
    with pytest.raises(di.IsolationError) as exc:
        di.assert_correction_permitted(_budgeted(dl, "p1", 3), problem_id="p1", tl_record=7)
    assert exc.value.reason == "k3-bound"
    assert (
        di.assert_correction_permitted(_budgeted(dl, "p1", 3), problem_id="p1", human_decision=8)
        == 4
    )


def test_m3_the_attempt_is_reserved_before_the_repair_so_a_crash_still_consumes_it():
    """The gate DECIDES; persisting the `correcting` edge RESERVES. The edge is
    taken before the repair, so a crash mid-repair leaves the attempt spent."""
    dl = _dl()
    rec = _budgeted(dl, None, 0)
    assert di.assert_correction_permitted(rec, problem_id="p1") == 1
    reserved = di.apply_reservation_transition(rec, "correcting", problem_id="p1")
    # The "repair" now crashes. The durable pair already records the attempt.
    assert (reserved["correctionProblemId"], reserved["correctionAttempts"]) == ("p1", 1)
    back = di.apply_reservation_transition(reserved, "active")
    assert di.assert_correction_permitted(back, problem_id="p1") == 2


def test_m3_a_distinct_problem_id_starts_its_own_budget():
    dl = _dl()
    spent = _budgeted(dl, "p1", 2)
    with pytest.raises(di.IsolationError):
        di.assert_correction_permitted(spent, problem_id="p1")
    assert di.assert_correction_permitted(spent, problem_id="p2") == 1


def test_m3_exhaustion_never_reserves_a_third_attempt():
    dl = _dl()
    spent = _budgeted(dl, "p1", 2)
    for _ in range(3):
        with pytest.raises(di.IsolationError):
            di.assert_correction_permitted(spent, problem_id="p1")
    # The gate is READ-ONLY: a refusal writes nothing, so the pair is unmoved.
    assert (spent["correctionProblemId"], spent["correctionAttempts"]) == ("p1", 2)


def test_m3_a_state_that_cannot_reach_a_correction_is_refused():
    dl = _dl()
    released = dict(_record(dl), state="released")
    with pytest.raises(di.ImplementError):
        di.assert_correction_permitted(released, problem_id="p1")


def test_m3_the_gate_reads_the_durable_pair_and_takes_no_in_memory_budget():
    import inspect as _inspect

    assert "budget" not in _inspect.signature(di.assert_correction_permitted).parameters


def test_m3_max_attempts_is_still_exactly_two():
    assert di.MAX_CORRECTION_ATTEMPTS == 2


# ===========================================================================
# M4 / AC4 — resume duplicates no agent, worktree or reservation (proof 10)
# ===========================================================================


def _world(**over):
    world = {
        "reservationRefExists": True,
        "worktreeExists": True,
        "taskBranchExists": True,
        "activeReservationCount": 1,
    }
    world.update(over)
    return world


def test_m4_resume_reuses_the_recorded_agent_ids_worktree_and_task_branch():
    dl = _dl()
    rec = _reviewed(dl, state="active")
    plan = di.reconcile_reservation(rec, _world())
    assert plan["action"] == "resume"
    assert plan["resumeState"] == "active"
    assert plan["implementationAgentId"] == "impl-318-t3"
    assert plan["reviewerAgentId"] == "reviewer-agent-1"
    assert plan["worktree"] == "C:/dia-wt/t3"
    assert plan["taskBranch"] == "task/318-t3-correction-rereview-resume"


def test_m4_resume_requires_no_create_ref_no_second_worktree_and_no_second_agent():
    dl = _dl()
    plan = di.reconcile_reservation(_reviewed(dl, state="active"), _world())
    assert plan["createRefRequired"] is False
    assert plan["newWorktreeRequired"] is False
    assert plan["newImplementationAgentRequired"] is False
    assert plan["newTaskPermitted"] is False


def test_m4_resume_after_a_correction_demands_a_fresh_reviewer():
    dl = _dl()
    corrected = di.apply_reservation_transition(_reviewed(dl), "correcting", problem_id="p1")
    plan = di.reconcile_reservation(corrected, _world())
    assert plan["reviewerAgentId"] is None
    assert plan["freshReviewerRequired"] is True
    # ...and the implementation agent is STILL the recorded one, not a new one.
    assert plan["implementationAgentId"] == "impl-318-t3"
    assert plan["newImplementationAgentRequired"] is False


def test_m4_reconciliation_is_deterministic_and_independent_of_who_runs_it():
    dl = _dl()
    rec = _reviewed(dl, state="active")
    other_session = {**rec, "sessionId": SESSION_B}
    first = di.reconcile_reservation(rec, _world())
    for _ in range(5):
        assert di.reconcile_reservation(rec, dict(_world())) == first
    # The plan depends on the RECORD and the OBSERVED FACTS only — never on
    # which session performs the reconciliation (PRD R38).
    assert di.reconcile_reservation(other_session, _world()) == first


@pytest.mark.parametrize(
    "contradiction",
    (
        {"reservationRefExists": False},
        {"worktreeExists": False},
        {"taskBranchExists": False},
        {"activeReservationCount": 2},
        {"activeReservationCount": 0},
    ),
)
def test_m4_an_observed_world_that_contradicts_the_record_fails_closed(contradiction):
    dl = _dl()
    with pytest.raises(di.IsolationError) as exc:
        di.reconcile_reservation(_reviewed(dl, state="active"), _world(**contradiction))
    assert exc.value.reason == "reservation-not-attributable"


def test_m4_an_incomplete_observed_world_fails_closed_rather_than_assuming():
    dl = _dl()
    world = _world()
    del world["worktreeExists"]
    with pytest.raises(di.IsolationError) as exc:
        di.reconcile_reservation(_reviewed(dl, state="active"), world)
    assert exc.value.reason == "reservation-not-attributable"


@pytest.mark.parametrize(
    "broken",
    (
        {"state": "not-a-state"},
        {"implementationAgentId": None},
        {"worktree": ""},
        {"taskBranch": None},
    ),
)
def test_m4_an_unattributable_record_fails_closed(broken):
    dl = _dl()
    rec = {**_reviewed(dl, state="active"), **broken}
    with pytest.raises(di.IsolationError) as exc:
        di.reconcile_reservation(rec, _world())
    assert exc.value.reason == "reservation-not-attributable"


def test_m4_reconciliation_is_pure_and_does_not_mutate_its_inputs():
    dl = _dl()
    rec = _reviewed(dl, state="active")
    world = _world()
    before = (json.dumps(rec, sort_keys=True), json.dumps(world, sort_keys=True))
    di.reconcile_reservation(rec, world)
    assert (json.dumps(rec, sort_keys=True), json.dumps(world, sort_keys=True)) == before


def test_m4_resume_through_dia_lock_issues_no_second_create_ref():
    """The end-to-end AC4 proof through the real components: the same session
    re-entering resumes off the existing ref, and the resume plan it produces
    reuses everything recorded."""
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=_as_record(dl, rec))
    creates_after_first = len(store.create_ref_calls)
    resumed = dl.acquire(store, feature=FEATURE, record=_v2(dl))
    assert resumed["outcome"] == "resume"
    # #710 AC14: the resumed durable record is v2; the single-task plan reads
    # its lane view.
    plan = di.reconcile_reservation(dl.lane_view(resumed["record"]), _world())
    assert plan["createRefRequired"] is False
    # The second create was ATTEMPTED and lost; no ref was added by it.
    assert len(store.refs) == 1
    assert len(store.create_ref_calls) == creates_after_first + 1
    assert plan["worktree"] == rec["worktree"]
    assert plan["implementationAgentId"] == rec["implementationAgentId"]


# ===========================================================================
# M5 / AC5 — a passing review of the CURRENT revision gates integration AND the
#            move to Review.
#
# Feature #443 / NR-3 reduced this gate to exactly two conditions. The
# `coordinator-validated` state and the `coordinatorRerunResult` field are
# deleted with it: the validation pass (`dia_validate.py`) already had to pass
# — its process exit status was the gate — before the reviewer saw anything, so
# re-asserting it after review is proof about proof. The tests for those two
# retired conditions went with them; both surviving conditions are falsified
# independently below and in `test_b5_*`.
# ===========================================================================


def _validated(dl):
    """A record satisfying both surviving conditions."""
    return _reviewed(dl)


def test_m5_a_fully_validated_record_is_permitted_to_integrate():
    dl = _dl()
    di.assert_integration_permitted(_validated(dl), current_task_revision="rev-1")


def test_m5_integration_requires_a_passing_review():
    dl = _dl()
    rec = {**_validated(dl), "reviewPassed": False}
    with pytest.raises(di.IsolationError) as exc:
        di.assert_integration_permitted(rec, current_task_revision="rev-1")
    assert exc.value.reason == "review-not-usable"


def test_m5_a_correction_after_validation_blocks_integration_again():
    dl = _dl()
    corrected = di.apply_reservation_transition(_validated(dl), "correcting", problem_id="p1")
    with pytest.raises(di.IsolationError):
        di.assert_integration_permitted(corrected, current_task_revision="rev-1")


def test_m5_the_gate_blocks_the_move_to_review_not_only_the_merge():
    """One gate covers both, so `Review` can never be reached around it.

    Correction round 1 (B3): this test used to assert `"Review" in <a 2200-char
    source slice>` and `"assert_integration_permitted" in <the skill text>`.
    Both hold for an implementation that gates nothing — it was the same
    assert-on-a-token defect T2 was corrected for in D12, and it left AC5's
    `Review` half proven by prose, which PRD R32 says proves nothing. It is
    replaced by running the real Status-write path: the write must not happen
    when the gate refuses. (The full behavioural set is `test_b3_*`.)"""
    dl = _dl()
    client = _StatusWriteClient()
    ungated = {**_reviewed(dl), "reviewPassed": False}
    _seed(dl, client, ungated)
    with pytest.raises(di.IsolationError) as exc:
        dl.move_task_to_review(
            client, feature=FEATURE, task=324, record=ungated, current_task_revision="rev-1"
        )
    assert exc.value.reason == "review-not-usable"
    assert client.status_writes == []
    # ...and the same reservation, once validated DURABLY, is allowed through
    # the SAME path.
    client.refs[dl.reservation_ref(FEATURE)] = client.create_blob(
        dl.serialize_reservation(_as_record(dl, _validated(dl)))
    )
    dl.move_task_to_review(
        client, feature=FEATURE, task=324, record=_validated(dl), current_task_revision="rev-1"
    )
    assert client.status_writes == [(324, "In Progress", "Review")]


def test_m5_the_gate_is_pure_and_does_not_mutate_the_record():
    dl = _dl()
    rec = _validated(dl)
    snapshot = json.dumps(rec, sort_keys=True)
    di.assert_integration_permitted(rec, current_task_revision="rev-1")
    assert json.dumps(rec, sort_keys=True) == snapshot


# ===========================================================================
# M6 / AC6 — dependent tasks wait for integrated-and-exactly-Review (proof 9)
# ===========================================================================


def test_m6_dependency_satisfying_statuses_are_exactly_review():
    assert di._DEPENDENCY_SATISFYING_STATUSES == ("Review",)


@pytest.mark.parametrize(
    "prerequisite_status",
    ("Backlog", "Planning", "Ready", "In Progress", "Blocked", "Done"),
)
def test_m6_a_prerequisite_at_any_non_review_status_promotes_nothing(prerequisite_status):
    tasks = [
        {"number": 322, "status": prerequisite_status, "blocked_by": []},
        {"number": 324, "status": "Planning", "blocked_by": [322]},
    ]
    assert 324 not in di.compute_newly_unblocked(tasks)


def test_m6_a_prerequisite_at_exactly_review_promotes_the_dependent_task():
    tasks = [
        {"number": 322, "status": "Review", "blocked_by": []},
        {"number": 324, "status": "Planning", "blocked_by": [322]},
    ]
    assert di.compute_newly_unblocked(tasks) == [324]


def test_m6_one_unsatisfied_prerequisite_out_of_two_still_blocks():
    tasks = [
        {"number": 322, "status": "Review", "blocked_by": []},
        {"number": 323, "status": "In Progress", "blocked_by": []},
        {"number": 324, "status": "Planning", "blocked_by": [322, 323]},
    ]
    assert di.compute_newly_unblocked(tasks) == []


def test_m6_a_dependent_task_is_never_selected_before_promotion():
    tasks = [
        {"number": 322, "status": "In Progress", "blocked_by": []},
        {"number": 324, "status": "Planning", "blocked_by": [322]},
    ]
    assert di.next_task_to_run(tasks, "In Progress") == 322


# ===========================================================================
# M7 / AC7 — GENUINE concurrent acquisition, with threads (proof 13, R41)
# ===========================================================================


def test_m7_genuine_concurrent_acquisition_yields_exactly_one_winner():
    """Real threads against a transport that serialises create-if-absent
    exactly as GitHub does. A sequential simulation is explicitly insufficient
    (PRD R41) — it can never observe the interleaving this rules out."""
    dl = _dl()
    store = StubRefStore()
    n = 12
    barrier = threading.Barrier(n)
    lock = threading.Lock()
    results: list[str] = []

    def attempt(i):
        record = _record(dl, task=400 + i, session=f"{i:08d}-0000-4000-8000-000000000000")
        barrier.wait()
        try:
            outcome = dl.acquire(store, feature=FEATURE, record=_as_record(dl, record))["outcome"]
        except dl.LockError as exc:
            outcome = exc.reason
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("acquired") == 1, results
    assert results.count("held") == n - 1, results
    assert len(store.refs) == 1
    assert len(store.create_ref_calls) == n


def test_m7_concurrent_transitions_lose_the_cas_rather_than_clobbering():
    """The lifecycle half of the same property: two writers that both read the
    same OID cannot both advance the reservation. The loser gets a distinct,
    terminal error and NEVER retries or force-overwrites."""
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=_as_record(dl, rec))
    oid = store.read_ref(dl.reservation_ref(FEATURE))

    n = 6
    barrier = threading.Barrier(n)
    lock = threading.Lock()
    outcomes: list[str] = []

    def advance():
        barrier.wait()
        try:
            dl.transition(
                store,
                feature=FEATURE,
                record=rec,
                expected_oid=oid,
                to_state="correcting",
                problem_id="p1",
            )
            outcome = "ok"
        except dl.LockError as exc:
            outcome = exc.reason
        with lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=advance) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("ok") == 1, outcomes
    assert set(outcomes) == {"ok", "cas-lost"}, outcomes


def test_m7_a_lost_cas_never_retries_and_never_force_overwrites():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=_as_record(dl, rec))
    with pytest.raises(dl.LockError) as exc:
        dl.transition(
            store,
            feature=FEATURE,
            record=rec,
            expected_oid="0" * 40,
            to_state="correcting",
            problem_id="p1",
        )
    assert exc.value.reason == "cas-lost"
    # Correction round 3 STRENGTHENED this: the durable pre-check now refuses a
    # stale holder before any write is attempted at all, so the assertion moves
    # from "exactly one attempt, never a second" to "no attempt whatsoever".
    # The server-side CAS remains the guarantee for the race the pre-check
    # cannot see; this asserts the terminality, which is what the test is for.
    assert store.cas_calls == [], "a lost CAS must be terminal, never retried"
    # Over the parsed function, not a source slice: a docstring that happens to
    # contain the word "for" is not a retry loop, and a slice-based check reads
    # one as if it were.
    tree = ast.parse((GOV_DIR / "dia_lock.py").read_text(encoding="utf-8"))
    fn = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "transition"
    )
    loops = [n for n in ast.walk(fn) if isinstance(n, (ast.While, ast.For, ast.AsyncFor))]
    assert loops == [], "transition must contain no retry loop"


def test_m7_transport_exposes_the_cas_primitive_the_spec_proved():
    sig = inspect.signature(dia_gh.DiaGh.cas_update_ref)
    assert list(sig.parameters) == ["self", "ref", "new_sha", "expected_old_sha"]
    assert issubclass(dia_gh.RefCasError, dia_gh.DiaGhError)
    assert dia_gh.RefCasError is not dia_gh.RefExistsError


# ===========================================================================
# M9 / AC8 — what the reservation durably records about this task's execution
#
# The checkpoint SHAs it used to assert (`redCheckpointSha`,
# `implCheckpointSha`, `evidenceCheckpointSha`) are deleted by #443 / NR-5:
# nothing read them once the integration gate became two conditions, and the
# behavioural RED ordering they were meant to evidence is read off the diff by
# the reviewer, which is where judgement belongs. The identities, the
# distinctness and the isolation facts are unchanged.
# ===========================================================================


def test_m9_the_reservation_durably_records_the_identities_and_the_isolation():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=_as_record(dl, rec))
    durable, _oid = dl.read_reservation(store, feature=FEATURE)
    durable = dl.lane_view(durable)  # #710 AC14: identities live on the v2 lane
    assert durable["coordinatorId"] == "coordinator-login"
    assert durable["implementationAgentId"] == "impl-318-t3"
    assert durable["reviewerAgentId"] == "reviewer-agent-1"
    assert durable["worktree"] == "C:/dia-wt/t3"
    assert durable["taskBranch"] == "task/318-t3-correction-rereview-resume"
    # The three roles are pairwise distinct, and that is enforced, not assumed.
    di.validate_agent_roles(durable)


def test_m9_the_deleted_checkpoint_fields_are_refused_by_the_closed_schema():
    dl = _dl()
    for field in ("redCheckpointSha", "implCheckpointSha", "evidenceCheckpointSha"):
        assert field not in dl.RESERVATION_V2_FIELDS and field not in dl.LANE_FIELDS
        with pytest.raises(dl.LockError):
            dl.validate_reservation_record(dict(_v2(dl), **{field: "a" * 40}))


def test_docs_sync_the_skill_and_spec_name_the_executable_functions():
    """A DOCS-SYNC guard, and nothing more.

    It asserts only that the skill and the shared repair procedure mention the
    functions by name, so the documents cannot silently drift back to describing
    the loop in prose after the code became executable. It proves NOTHING about
    behaviour: it would pass against an implementation that gates nothing. The
    real behavioural evidence is the `test_b3_*` set, which runs the Status-write
    path."""
    skill = SKILL.read_text(encoding="utf-8")
    # #798 r5: the lane plan is `reconcile_lanes`; the pure transition and the
    # usable-review check are named by the shared repair procedure.
    for fn in (
        "reconcile_lanes",
        "assign_reviewer",
        "assert_integration_permitted",
        "dia_lock.transition",
    ):
        assert fn in skill, f"skills/implement/SKILL.md must reference {fn}"
    repair = REPAIR.read_text(encoding="utf-8")
    for fn in ("assign_reviewer", "assert_review_usable"):
        assert fn in repair, f"implementation-repair.md must bind re-review to {fn}"
    spec = SPEC.read_text(encoding="utf-8")
    assert "apply_reservation_transition" in spec
    assert "reconcile_reservation" in spec


# ===========================================================================
# Proof 15 — a held reservation is refused at ANY age, because no code path
#            consults a clock at all.
# ===========================================================================


@pytest.mark.parametrize(
    "acquired_at",
    ("1970-01-01T00:00:00Z", "2026-07-21T00:00:00Z", "2999-12-31T23:59:59Z", "", None),
)
def test_proof15_a_held_reservation_is_refused_at_any_age(acquired_at):
    dl = _dl()
    store = StubRefStore()
    held = dict(_record(dl))
    held["acquiredAt"] = acquired_at
    dl.acquire(store, feature=FEATURE, record=_as_record(dl, held))
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_v2(dl, task=999, session=SESSION_B))
    assert exc.value.reason == "held"


def test_proof15_the_outcome_is_independent_of_the_recorded_age():
    dl = _dl()
    reasons = set()
    for stamp in ("1970-01-01T00:00:00Z", "2999-12-31T23:59:59Z"):
        store = StubRefStore()
        rec = dict(_record(dl))
        rec["acquiredAt"] = stamp
        dl.acquire(store, feature=FEATURE, record=_as_record(dl, rec))
        with pytest.raises(dl.LockError) as exc:
            dl.acquire(store, feature=FEATURE, record=_v2(dl, task=999, session=SESSION_B))
        reasons.add(exc.value.reason)
    assert reasons == {"held"}


# ===========================================================================
# Proofs 16 / 17 — a worker that may still be live blocks release and clearing,
#                  and the reservation is RETAINED. Nothing is written down.
# ===========================================================================


def test_proof16_clearing_while_a_worker_may_be_live_is_refused_and_retains_the_ref():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=_as_record(dl, rec))
    with pytest.raises(di.IsolationError) as exc:
        dl.clear(
            store,
            feature=FEATURE,
            record=rec,
            human_authorization=True,
            actor="example-po",
            worker_liveness="active",
        )
    assert exc.value.reason == "worker-active"
    assert dl.reservation_ref(FEATURE) in store.refs
    assert store.deleted == []


@pytest.mark.parametrize("action", ("release", "clear", "replace", "start-task", "start-worker"))
def test_proof17_an_unresolved_worker_blocks_every_action_that_asks(action):
    with pytest.raises(di.IsolationError) as exc:
        di.assert_worker_not_live("cannot tell", action)
    assert exc.value.reason == "worker-liveness-indeterminate"


# ===========================================================================
# D10 — `release`/`clear` must decide from the DURABLE record, never the
#       caller's copy.
# ===========================================================================


def test_d10_release_re_reads_the_durable_record_and_refuses_a_foreign_one():
    """A caller's copy describing a different reservation must not authorise a
    delete of this one — the durable blob is the authority and the copy is
    cross-checked against it for identity."""
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_v2(dl))
    foreign = dict(_record(dl), task=999)
    with pytest.raises(dl.LockError) as exc:
        dl.release(store, feature=FEATURE, record=foreign, worker_liveness="inactive")
    assert exc.value.reason == "ambiguous"
    assert dl.reservation_ref(FEATURE) in store.refs


def test_d10_clear_re_reads_the_durable_record_and_refuses_a_foreign_one():
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_v2(dl))
    foreign = dict(_record(dl), taskKey="SOMETHING-ELSE")
    with pytest.raises(dl.LockError) as exc:
        dl.clear(
            store,
            feature=FEATURE,
            record=foreign,
            human_authorization=True,
            actor="example-po",
            worker_liveness="inactive",
        )
    assert exc.value.reason == "ambiguous"
    assert dl.reservation_ref(FEATURE) in store.refs


def test_d10_deleting_a_reservation_that_no_longer_exists_fails_closed():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    with pytest.raises(dl.LockError) as exc:
        dl.release(store, feature=FEATURE, record=rec, worker_liveness="inactive")
    assert exc.value.reason == "ambiguous"
    with pytest.raises(dl.LockError) as exc:
        dl.clear(
            store,
            feature=FEATURE,
            record=rec,
            human_authorization=True,
            actor="example-po",
            worker_liveness="inactive",
        )
    assert exc.value.reason == "ambiguous"


def test_d10_release_succeeds_when_the_worker_is_observed_inactive():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=_as_record(dl, rec))
    out = dl.release(store, feature=FEATURE, record=rec, worker_liveness="inactive")
    assert out["state"] == "released"
    assert dl.reservation_ref(FEATURE) not in store.refs


# ===========================================================================
# D11 — the R26 `multiple-active-reservations` branch is defence-in-depth.
# ===========================================================================


def test_d11_the_multiple_active_reservations_branch_is_driven_directly():
    """Its only producer (`dia_lock.active_reservation_count`) is keyed per
    Feature and can structurally return only 0 or 1, so the branch is
    unreachable through it. It is retained as a fail-closed guard for any other
    producer of the same capability, and this test drives it directly so it can
    never rot."""
    caps = {
        "subagent_capability": True,
        "worktree_created": True,
        "agent_identities_recorded": True,
        "active_reservation_count": 2,
        "roles_distinct": True,
        "fresh_reviewer_available": True,
        "evidence_reconstructed": True,
    }
    with pytest.raises(di.IsolationError) as exc:
        di.assert_isolation_preflight(caps)
    assert exc.value.reason == "multiple-active-reservations"


def test_d11_the_producer_documents_that_the_branch_is_defence_in_depth():
    dl = _dl()
    doc = (dl.active_reservation_count.__doc__ or "").lower()
    assert "unreachable" in doc
    assert "defence-in-depth" in doc or "defence in depth" in doc


def test_d11_the_producer_structurally_reports_zero_or_one():
    dl = _dl()

    class _Refs:
        def matching_refs(self, prefix):
            # Even a transport that returns the same ref repeatedly cannot make
            # the count exceed one per Feature... it can only if the ref name
            # repeats, which is exactly why the guard is kept.
            return [{"ref": dl.reservation_ref(FEATURE), "oid": "x"}]

    assert dl.active_reservation_count(_Refs(), FEATURE) == 1

    class _Empty:
        def matching_refs(self, prefix):
            return []

    assert dl.active_reservation_count(_Empty(), FEATURE) == 0


# ===========================================================================
# Proof 14 — R31b: a task moved back to `Ready` that once held an
#            implementation checkpoint stays ineligible.
# ===========================================================================


def test_proof14_a_task_moved_back_to_ready_with_an_impl_checkpoint_stays_ineligible():
    task = {
        "risk": "high-risk",
        "status": "Ready",
        "everInProgress": False,
        "priorReservation": False,
        "implCheckpointSha": "c" * 40,
        "evidenceCheckpointSha": None,
    }
    assert di.is_rollout_eligible(task) is False
    assert "implementation-checkpoint-exists" in di.rollout_ineligibility_reasons(task)


# ===========================================================================
# What replaced the guarded fields (#443, NR-5).
#
# `retiredReviewerAgentIds`, `reviewerAgentId` and `workerTermination` used to
# sit in a guarded registry with one validating writer each, a second durable
# write path (`apply_guarded_write`) and drift detection on every transition.
# Two of those three fields no longer exist, and the machinery went with them.
#
# What is left is a small closed updatable set and the durable-base rule: a
# transition may carry only `reviewerAgentId`, `reviewPassed` and
# `reviewedTaskRevision`; identity fields and the attempt counter are refused;
# and `dia_lock.transition` applies the step to the DURABLE blob, so a caller's
# rebuilt copy is never what gets written. Be accurate about the bound: the pure
# validating functions are now the INTENDED way to compute those three values,
# not the only reachable one - which is the same honest bound the workflow
# states everywhere else under the trusted-but-fallible threat model.
# ===========================================================================


def _corrected(dl):
    """A record whose review a correction has invalidated."""
    return di.apply_reservation_transition(_reviewed(dl), "correcting", problem_id="p1")


def test_the_updatable_set_is_exactly_the_three_review_fields():
    assert set(di.RESERVATION_UPDATABLE_FIELDS) == {
        "reviewerAgentId",
        "reviewPassed",
        "reviewedTaskRevision",
    }


@pytest.mark.parametrize(
    "update",
    (
        {"retiredReviewerAgentIds": []},
        {"workerTermination": "confirmed"},
        {"correctionAttempts": 0},
        {"state": "released"},
        {"redCheckpointSha": "a" * 40},
        {"coordinatorRerunResult": {"gate": "ready"}},
    ),
)
def test_a_transition_refuses_every_field_outside_the_updatable_set(update):
    dl = _dl()
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(_corrected(dl), "active", updates=update)


def test_a_transition_may_not_rewrite_identity():
    dl = _dl()
    for field in ("implementationAgentId", "coordinatorId", "worktree", "taskBranch", "sessionId"):
        with pytest.raises(di.ImplementError):
            di.apply_reservation_transition(_corrected(dl), "active", updates={field: "other"})


def test_the_correcting_edge_clears_the_reviewer_on_every_route_into_it():
    """A correction may only be entered from `active`, and it always clears."""
    dl = _dl()
    out = di.apply_reservation_transition(_reviewed(dl), "correcting", problem_id="p1")
    assert out["reviewerAgentId"] is None
    assert out["reviewPassed"] is False


def test_the_deleted_guarded_machinery_is_gone_from_both_modules():
    dl = _dl()
    for symbol in ("RESERVATION_GUARDED_FIELDS", "RESERVATION_GUARDED_FIELD_WRITERS"):
        assert not hasattr(di, symbol)
    for symbol in ("GUARDED_WRITERS", "apply_guarded_write", "_assert_no_guarded_drift"):
        assert not hasattr(dl, symbol)


# ===========================================================================
# Correction round 1 — B6: identifier comparison must be case-folded.
#
# `_AGENT_ID_PATTERN` admits mixed case, so `REV-1` and `rev-1` are two
# spellings of one identity as far as any human or agent naming scheme is
# concerned — but an exact `==` treated them as different people.
# ===========================================================================


@pytest.mark.parametrize("spelling", ("COORDINATOR-LOGIN", "Impl-318-T3"))
def test_b6_the_coordinator_and_implementation_agent_are_matched_case_insensitively(spelling):
    dl = _dl()
    with pytest.raises(di.IsolationError) as exc:
        di.assign_reviewer(_corrected(dl), spelling)
    assert exc.value.reason == "roles-not-distinct"


def test_b6_a_genuinely_different_reviewer_is_still_accepted():
    dl = _dl()
    assert (
        di.assign_reviewer(_corrected(dl), "Reviewer-Agent-2")["reviewerAgentId"]
        == "Reviewer-Agent-2"
    )


# ===========================================================================
# Correction round 1 — B5: the integration gate must consult the reviewed
# revision, or a correction made WITHOUT transitioning through
# `correction-requested` leaves `coordinator-validated` intact and integration
# permitted. The docstring's claim that a correction "re-blocks integration by
# construction" is only true if the gate is bound to the revision.
# ===========================================================================


def test_b5_the_gate_requires_the_current_task_revision():
    params = inspect.signature(di.assert_integration_permitted).parameters
    assert "current_task_revision" in params, (
        "the gate cannot detect a repair made without a lifecycle transition unless it is "
        "told what revision is now on the branch"
    )
    assert params["current_task_revision"].kind is inspect.Parameter.KEYWORD_ONLY


def test_b5_integration_is_refused_when_the_revision_moved_under_the_validation():
    dl = _dl()
    validated = _validated(dl)
    with pytest.raises(di.IsolationError) as exc:
        di.assert_integration_permitted(validated, current_task_revision="rev-2")
    assert exc.value.reason in ("coordinator-validation-required", "review-not-usable")


def test_b5_integration_is_permitted_at_the_reviewed_revision():
    dl = _dl()
    di.assert_integration_permitted(_validated(dl), current_task_revision="rev-1")


def test_b5_an_absent_reviewed_revision_blocks_integration():
    dl = _dl()
    rec = {**_validated(dl), "reviewedTaskRevision": None}
    with pytest.raises(di.IsolationError):
        di.assert_integration_permitted(rec, current_task_revision=None)


# ===========================================================================
# Correction round 1 — B3: AC5's second half (validation before the move to
# `Review`) must be enforced by a CODE PATH, not by a token in a docstring.
#
# The previous test asserted `"Review" in <source slice>` and
# `"assert_integration_permitted" in <skill text>`, which would pass against an
# implementation that gates nothing. It is replaced by a behavioural proof
# through a real function that performs the Status write.
# ===========================================================================


class _StatusWriteClient(StubRefStore):
    """A transport stub that records every Status write attempted."""

    def __init__(self):
        super().__init__()
        self.status_writes: list[tuple] = []

    def set_status(self, issue, expected_current, new_status):
        self.status_writes.append((issue, expected_current, new_status))


def test_b3_the_move_to_review_writes_no_status_when_validation_is_missing():
    dl = _dl()
    client = _StatusWriteClient()
    rec = {**_reviewed(dl), "reviewPassed": False}
    _seed(dl, client, rec)  # the gate reads the DURABLE record
    with pytest.raises(di.IsolationError) as exc:
        dl.move_task_to_review(
            client, feature=FEATURE, task=324, record=rec, current_task_revision="rev-1"
        )
    assert exc.value.reason == "review-not-usable"
    assert client.status_writes == [], "a Status write was attempted before the gate passed"


def test_b3_the_move_to_review_writes_no_status_after_a_correction():
    dl = _dl()
    client = _StatusWriteClient()
    corrected = di.apply_reservation_transition(_validated(dl), "correcting", problem_id="p1")
    _seed(dl, client, corrected)
    with pytest.raises(di.IsolationError):
        dl.move_task_to_review(
            client, feature=FEATURE, task=324, record=corrected, current_task_revision="rev-1"
        )
    assert client.status_writes == []


def test_b3_the_move_to_review_writes_no_status_when_the_revision_moved():
    dl = _dl()
    client = _StatusWriteClient()
    _seed(dl, client, _validated(dl))
    with pytest.raises(di.IsolationError):
        dl.move_task_to_review(
            client, feature=FEATURE, task=324, record=_validated(dl), current_task_revision="rev-2"
        )
    assert client.status_writes == []


def test_b3_a_reviewed_task_moves_to_review_through_the_gate():
    dl = _dl()
    client = _StatusWriteClient()
    _seed(dl, client, _validated(dl))
    dl.move_task_to_review(
        client, feature=FEATURE, task=324, record=_validated(dl), current_task_revision="rev-1"
    )
    assert client.status_writes == [(324, "In Progress", "Review")]


def test_b3_every_status_writing_function_in_dia_lock_goes_through_the_gate():
    """Enumerated from the source, exactly as the AC9 ref-deleting guard is, so
    a future second Status writer fails this rather than slipping past it."""
    src = (GOV_DIR / "dia_lock.py").read_text(encoding="utf-8")
    writers = _reaching(src, "set_status")
    assert writers, "expected at least one Status-writing function to inspect"
    gated = _reaching(src, "assert_integration_permitted")
    # `complete_feature` is the ONE justified exception. It performs the
    # FEATURE-level `In Progress -> Review` transition, whose precondition is the
    # coordinator's `dia_implement.feature_is_complete` decision over the child
    # tasks — NOT a per-task reservation integration gate. It touches no
    # reservation record and adds no gate logic, so the per-TASK
    # `assert_integration_permitted` does not apply to it. Every OTHER Status
    # writer — the per-task move to Review — must still be gated, or AC5 is
    # satisfied by prose (PRD R32).
    feature_completion = {"complete_feature"}
    assert "move_task_to_review" in gated, "the per-task move to Review must be gated"
    assert not (writers - gated - feature_completion), (
        f"{sorted(writers - gated - feature_completion)} write Status without calling "
        "assert_integration_permitted; AC5 would then be satisfied by prose, which PRD R32 "
        "says satisfies nothing"
    )


def _reaching(source: str, target: str) -> set:
    """Every top-level definition that reaches `target` by any spelling —
    the same walker shape as the AC9 ref-deleting guard (alias-aware, method-
    aware, nested-definition-aware)."""
    tree = ast.parse(source)
    out = set()

    def _hits(node) -> bool:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Attribute) and sub.attr == target:
                return True
            if isinstance(sub, ast.Name) and sub.id == target:
                return True
        return False

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _hits(node):
            out.add(node.name)
        elif isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and _hits(member):
                    out.add(f"{node.name}.{member.name}")
    return out


def test_b3_the_gate_is_not_satisfiable_by_a_token_in_a_docstring():
    """Non-vacuity of the replacement: the OLD test asserted only that the
    string "Review" appeared in a source slice and that a function NAME appeared
    in the skill. Both hold for an implementation that gates nothing, so the
    property has to be proven by running the write path — which the tests above
    do. This test pins the reasoning so the token form cannot come back."""
    src = (GOV_DIR / "dia_lock.py").read_text(encoding="utf-8")
    assert "def move_task_to_review" in src
    # The gate CALL must precede the write CALL in executable order. Compared
    # over the AST, not over raw text: a text search would find either name in
    # the docstring and re-create the very defect this test exists to retire.
    fn = next(
        node
        for node in ast.parse(src).body
        if isinstance(node, ast.FunctionDef) and node.name == "move_task_to_review"
    )
    calls = []
    for sub in ast.walk(fn):
        if not isinstance(sub, ast.Call):
            continue
        if isinstance(sub.func, ast.Attribute):
            calls.append((sub.lineno, sub.func.attr))
        elif isinstance(sub.func, ast.Name):
            # `dia_lock.assert_integration_permitted` is this module's OWN
            # durable gate (#443, B4), so the call is a bare Name, not an
            # attribute on `_di`. Both forms count as the gate.
            calls.append((sub.lineno, sub.func.id))
    gate = [line for line, name in calls if name == "assert_integration_permitted"]
    write = [line for line, name in calls if name == "set_status"]
    assert gate and write, calls
    assert max(gate) < min(write), (
        "the gate must be evaluated BEFORE the Status write, or a refused task has already "
        "been moved by the time the refusal is raised"
    )


# ===========================================================================
# Correction round 2 — P1: a verdict with nobody attached to it is not a
# review.
#
# NR-3 reduced `assert_integration_permitted` to exactly two conditions, so the
# gate no longer re-checks the reviewer; the control that DOES run stays where
# the outcome is actually recorded. NR-5 dropped the retirement half of it: what
# `record_review_outcome` still requires is a present, well-formed, pairwise
# distinct reviewer.
# ===========================================================================


# #710 AC14 / F1: `record_review_outcome` is the ONE recording authority. It
# refuses without the VR bridge and binds `reviewCommentId`, so a recorded pass
# is built from a classified `dia-task-review` of a 40-hex review revision R,
# the evidence's validation revision V, and VR facts proving V covers R.
R1 = "1" * 40
R7 = "7" * 40
V = "c" * 40
REVIEW_COMMENT = 5900000001
REPOSITORY = "example-org/example-repo"


def _recording(*, reviewer, revision, task=324, task_key="T3"):
    body = build_marker(
        "dia-task-review",
        {
            "v": 1,
            "feature": FEATURE,
            "task": task,
            "taskKey": task_key,
            "reviewedRevision": revision,
            "scope": "full",
            "basis": {"priorReviewComment": None, "deltaFrom": None},
            "verdict": "PASS",
            "findings": [],
            "reexecuted": [],
            "reviewerAgentId": reviewer,
        },
    )
    return {
        "task": task,
        "outcome": di.classify_task_review(body),
        "comment_id": REVIEW_COMMENT,
        "contract": {"feature": FEATURE, "taskKey": task_key},
    }


def _record_pass(rec, *, reviewer, revision):
    return di.record_review_outcome(rec, **_recording(reviewer=reviewer, revision=revision))


def _review_recorded(dl, *, reviewer="reviewer-agent-2", revision=R1):
    """A corrected record with a new reviewer appointed and a recorded pass —
    built only through the validating writers, never by hand. #710 AC14: the
    record is the durable v2 record and the recording is the one authority."""
    rec = _as_record(dl, _corrected(dl))
    rec = di.apply_lane_transition(rec, 324, "active", {"reviewerAgentId": reviewer})
    return _record_pass(rec, reviewer=reviewer, revision=revision)


def test_p1_the_gate_admits_a_newly_appointed_reviewer_after_a_correction():
    dl = _dl()
    di.assert_integration_permitted(dl.lane_view(_review_recorded(dl)), current_task_revision=R1)


def test_p1_move_to_review_succeeds_once_a_new_reviewer_is_appointed():
    dl = _dl()
    client = _StatusWriteClient()
    rec = _review_recorded(dl)
    _seed(dl, client, rec)
    dl.move_task_to_review(client, feature=FEATURE, task=324, record=rec, current_task_revision=R1)
    assert client.status_writes == [(324, "In Progress", "Review")]


@pytest.mark.parametrize("update", ({"correctionAttempts": 0}, {"state": "active"}))
def test_p1_the_attempt_counter_and_the_state_are_not_updatable(update):
    dl = _dl()
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(_reviewed(dl), "correcting", updates=update)


def test_p1_record_review_outcome_requires_an_assigned_reviewer():
    dl = _dl()
    orphaned = {**_reviewed(dl), "reviewerAgentId": None}
    with pytest.raises(di.IsolationError):
        _record_pass(orphaned, reviewer="reviewer-agent-1", revision=R1)


def test_p1_record_review_outcome_refuses_a_non_distinct_reviewer():
    dl = _dl()
    rec = {**_reviewed(dl), "reviewerAgentId": _record(dl)["implementationAgentId"]}
    with pytest.raises(di.IsolationError) as exc:
        _record_pass(rec, reviewer="reviewer-agent-1", revision=R1)
    assert exc.value.reason == "roles-not-distinct"


def test_p1_record_review_outcome_writes_both_halves_of_the_one_fact():
    dl = _dl()
    rec = di.assign_reviewer(_corrected(dl), "reviewer-agent-2")
    out = _record_pass(rec, reviewer="reviewer-agent-2", revision=R7)
    assert out["reviewPassed"] is True
    assert out["reviewedTaskRevision"] == R7
    assert out["reviewCommentId"] == REVIEW_COMMENT  # #710 AC13: the comment is bound
    di.assert_review_usable(out, current_task_revision=R7)


def test_p1_record_review_outcome_is_pure():
    dl = _dl()
    rec = di.assign_reviewer(_corrected(dl), "reviewer-agent-2")
    snapshot = json.dumps(rec, sort_keys=True)
    _record_pass(rec, reviewer="reviewer-agent-2", revision=R7)
    assert json.dumps(rec, sort_keys=True) == snapshot


def _subscript_writers(field: str) -> set:
    src = (GOV_DIR / "dia_implement.py").read_text(encoding="utf-8")
    writers = set()
    for node in ast.parse(src).body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Assign):
                continue
            for target in sub.targets:
                if (
                    isinstance(target, ast.Subscript)
                    and isinstance(target.slice, ast.Constant)
                    and target.slice.value == field
                ):
                    writers.add(node.name)
    return writers


def test_p1_review_pass_has_exactly_one_recording_writer_and_one_clearing_edge():
    # #710 AC14: B1 adds exactly one more CLEARING edge for a v2 lane (a
    # re-anchor and a return from `waiting` each clear the review), and it can
    # only ever write False. The recording writer is still exactly one.
    assert _subscript_writers("reviewPassed") == {
        "record_review_outcome",
        "apply_reservation_transition",
        "_clear_lane_review",
    }
    src = inspect.getsource(di._clear_lane_review)
    assert 'lane["reviewPassed"] = False' in src
    assert src.count('["reviewPassed"] =') == 1


def test_p1_the_reviewed_revision_has_exactly_one_writer():
    assert _subscript_writers("reviewedTaskRevision") == {"record_review_outcome"}


def test_p1_the_correcting_edge_is_the_only_one_that_clears_the_review():
    dl = _dl()
    reviewed = _reviewed(dl)
    assert (
        di.apply_reservation_transition(reviewed, "correcting", problem_id="p1")["reviewPassed"]
        is False
    )
    assert di.apply_reservation_transition(reviewed, "released")["reviewPassed"] is True


# ===========================================================================
# Correction round 2 — N1: `correctionAttempts` must be write-protected AND
# read.
# ===========================================================================


def test_n1_correction_attempts_is_protected_against_a_silent_reset():
    dl = _dl()
    assert "correctionAttempts" not in di.RESERVATION_UPDATABLE_FIELDS
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(_reviewed(dl), "correcting", {"correctionAttempts": 0})
    assert _subscript_writers("correctionAttempts") == {"apply_reservation_transition"}


# ===========================================================================
# Correction round 2 — N2: `validate_agent_roles` proves R15 distinctness, so
# it of all functions must not treat two spellings of one identity as two
# people. The B6 rationale applies to it verbatim.
# ===========================================================================


@pytest.mark.parametrize(
    "record",
    (
        {
            "coordinatorId": "coord-1",
            "implementationAgentId": "Coord-1",
            "reviewerAgentId": "rev-1",
        },
        {
            "coordinatorId": "coord-1",
            "implementationAgentId": "impl-1",
            "reviewerAgentId": "IMPL-1",
        },
        {
            "coordinatorId": "COORD-1",
            "implementationAgentId": "impl-1",
            "reviewerAgentId": "coord-1",
        },
    ),
)
def test_n2_validate_agent_roles_matches_identities_case_insensitively(record):
    with pytest.raises(di.IsolationError) as exc:
        di.validate_agent_roles(record)
    assert exc.value.reason == "roles-not-distinct"


def test_n2_genuinely_distinct_roles_still_validate_and_keep_their_casing():
    roles = di.validate_agent_roles(
        {
            "coordinatorId": "Coord-1",
            "implementationAgentId": "impl-1",
            "reviewerAgentId": "REV-1",
        }
    )
    assert roles == {
        "coordinatorId": "Coord-1",
        "implementationAgentId": "impl-1",
        "reviewerAgentId": "REV-1",
    }


# ===========================================================================
# Correction round 2 — N3: recorded honestly, deliberately NOT "fixed".
# ===========================================================================


def test_n3_the_skill_does_not_claim_the_gate_is_unreachable_around():
    """`dia_gh.set_status` stays directly callable, so `move_task_to_review` is
    the INTENDED path, not the only reachable one. Under R42/R44 detection is
    the guarantee and prevention is best-effort, so the documents must claim a
    prohibition plus detection — never impossibility."""
    text = " ".join(SKILL.read_text(encoding="utf-8").lower().split())
    for overclaim in (
        "cannot be bypassed",
        "impossible to bypass",
        "the only way to write status",
        "no other code path can write",
    ):
        assert overclaim not in text, f"SKILL.md overclaims: {overclaim!r}"
    assert "detect" in text


def test_n3_the_gate_documents_that_prevention_is_best_effort():
    dl = _dl()
    doc = (dl.move_task_to_review.__doc__ or "").lower()
    assert "detect" in doc
    assert "set_status" in doc


# ===========================================================================
# Correction round 3 — R1: the DURABLE record is the only base a write may use.
#
# Rounds 1 and 2 guarded the `updates` dict. `transition` then serialised
# whatever BASE RECORD the caller handed it, so a caller that rebuilt or
# subsetted a record wrote its stale values back durably, with a valid CAS and
# the ref genuinely advancing. It needed no hostile intent.
#
# #443 / NR-5 deleted the guarded-field registry and its drift detection, but
# NOT this: `transition` still reads the durable blob and applies the step to
# THAT, so a caller-supplied base is never what gets written. The one remaining
# write channel is `updates`, and it refuses every field outside the closed
# updatable set.
# ===========================================================================


def _seed(dl, client, record):
    """Put `record` in the durable store and return its oid.

    #710 F1 (residual 714-5897692833-F1): `acquire` refuses to create a lane
    that already carries a review outcome, so a record seeded AS reviewed is
    written straight into the store - the durable state that the one
    review-recording path would have produced. The gate under test still reads
    that durable record, which is the property these tests protect."""
    if record.get("reviewPassed") is False and record.get("reviewedTaskRevision") is None:
        dl.acquire(client, feature=FEATURE, record=_as_record(dl, record))
    else:
        client.refs[dl.reservation_ref(FEATURE)] = client.create_blob(
            dl.serialize_reservation(_as_record(dl, record))
        )
    return client.read_ref(dl.reservation_ref(FEATURE))


def _durable_after_correction(dl, client):
    """Acquire and drive the lifecycle through a correction, returning
    ``(record, oid)`` read back from the durable blob."""
    rec = _record(dl)
    oid = _seed(dl, client, rec)
    rec, oid = dl.transition(
        client,
        feature=FEATURE,
        record=rec,
        expected_oid=oid,
        to_state="correcting",
        problem_id="p1",
    )
    durable, oid = dl.read_reservation(client, feature=FEATURE)
    assert dl.lane_view(durable)["correctionAttempts"] == 1  # #710 AC14: v2 lane
    assert dl.lane_view(durable)["reviewerAgentId"] is None
    return durable, oid


def test_r1_a_base_record_that_rewinds_the_durable_state_cannot_write_it_back():
    """The demonstrated channel, and the one that needs no hostile intent: the
    caller hands back a copy it rebuilt from an earlier read. The transition is
    applied to the DURABLE blob, so the stale values never reach the store."""
    dl = _dl()
    client = StubRefStore()
    durable, oid = _durable_after_correction(dl, client)
    # #710 AC14: the rebuilt copy is the v2 record with its lane rewound.
    stale = json.loads(json.dumps(durable))
    stale["lanes"][0].update(correctionAttempts=0, reviewerAgentId="reviewer-agent-1")
    out, _oid = dl.transition(
        client, feature=FEATURE, record=stale, expected_oid=oid, to_state="active"
    )
    out = dl.lane_view(out)  # #710 AC14: the durable record is v2
    assert out["correctionAttempts"] == 1
    assert out["reviewerAgentId"] is None
    still = dl.lane_view(dl.read_reservation(client, feature=FEATURE)[0])
    assert still["correctionAttempts"] == 1
    assert still["reviewerAgentId"] is None


def test_r1_the_transition_builds_from_the_durable_record_not_the_supplied_one():
    """Even a field inside the updatable set does not reach the durable store
    when it is supplied on the BASE record - only `updates` writes, so there is
    no caller-supplied value channel at all."""
    dl = _dl()
    client = StubRefStore()
    rec = _record(dl)
    oid = _seed(dl, client, rec)
    out, _ = dl.transition(
        client,
        feature=FEATURE,
        record={**rec, "reviewedTaskRevision": "smuggled-through-the-base-record"},
        expected_oid=oid,
        to_state="correcting",
        problem_id="p1",
    )
    durable, _ = dl.read_reservation(client, feature=FEATURE)
    # #710 AC14: the durable record is v2; the lane carries the field.
    assert dl.lane_view(durable)["reviewedTaskRevision"] is None
    assert dl.lane_view(out)["reviewedTaskRevision"] is None


def test_r1_updates_remain_the_supported_way_to_write_an_updatable_field():
    dl = _dl()
    client = StubRefStore()
    rec = _record(dl)
    oid = _seed(dl, client, rec)
    # #710 AC14 / F1: a review OUTCOME is no longer an updatable field - it is
    # written only by the one recording authority - so the supported channel is
    # shown with a field that still is, the reviewer appointment.
    with pytest.raises(di.ImplementError):
        dl.transition(
            client,
            feature=FEATURE,
            record=rec,
            expected_oid=oid,
            to_state="active",
            updates={"reviewedTaskRevision": R7},
        )
    rec, oid = dl.transition(
        client,
        feature=FEATURE,
        record=rec,
        expected_oid=oid,
        to_state="active",
        updates={"reviewerAgentId": "reviewer-agent-9"},
    )
    durable, _ = dl.read_reservation(client, feature=FEATURE)
    assert dl.lane_view(durable)["reviewerAgentId"] == "reviewer-agent-9"


def test_r1_a_transition_against_an_absent_reservation_fails_closed():
    dl = _dl()
    client = StubRefStore()
    with pytest.raises(dl.LockError) as exc:
        dl.transition(
            client,
            feature=FEATURE,
            record=_v2(dl),
            expected_oid="0" * 40,
            to_state="correcting",
            problem_id="p1",
        )
    assert exc.value.reason == "ambiguous"


def test_r1_every_durable_writer_reads_the_durable_record_first():
    """The enumeration, as a guard rather than a claim: any function in
    `dia_lock` that writes a blob/ref or a Status must first consult the durable
    reservation. `acquire` is the sole, justified exception — it is the CREATE,
    so there is nothing durable to reconcile against, and its create-if-absent
    422 is what stops it overwriting an existing reservation."""
    src = (GOV_DIR / "dia_lock.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    write_calls = {"create_blob", "create_ref", "cas_update_ref", "delete_ref", "set_status"}
    # `clear` reads the ref and parses the blob itself rather than going through
    # `read_reservation`, because #443 / NR-5 requires it to remain able to remove
    # a reservation whose blob cannot be parsed at all. It still consults the
    # durable state first, which is what this guard is about.
    # `move_task_to_review` reaches the durable record through this module's own
    # durable gate (#443, B4), which is the SAME gate the coordinator must call
    # before integrating — that is the point of it, and it is a durable read.
    read_calls = {
        "read_reservation",
        "_durable_authority",
        "parse_reservation_blob",
        "assert_integration_permitted",
    }
    # #710 AC14: every lane operation (transition, add/remove lane, the limit,
    # review recording, clearing a lane) writes through the ONE CAS writer,
    # `_cas_update`, which reads the durable record first.
    writers, unreconciled = set(), set()
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        names = {
            sub.func.attr if isinstance(sub.func, ast.Attribute) else getattr(sub.func, "id", "")
            for sub in ast.walk(node)
            if isinstance(sub, ast.Call)
        }
        if names & write_calls:
            writers.add(node.name)
            if not (names & read_calls):
                unreconciled.add(node.name)
    # #716 (B5): `integrate` pushes the Feature branch by compare-and-swap; it reads
    # the durable reservation (`read_reservation`) and applies the durable gate
    # (`assert_integration_permitted`) before any write, so it is reconciled too.
    assert writers == {
        "acquire",
        "_cas_update",
        "move_task_to_review",
        "complete_feature",
        "release",
        "clear",
        "integrate",
    }, writers
    dl = _dl()
    for name in ("transition", "add_lane", "remove_lane", "lower_limit", "record_review"):
        assert "_cas_update(" in inspect.getsource(getattr(dl, name)), name
    # The read-only durable gate is not a writer at all, which is what lets both
    # the coordinator and the Status path share it (#443, B4).
    assert "assert_integration_permitted" not in writers
    # `acquire` is the CREATE, so there is nothing durable to reconcile against
    # BEFORE the write; it reads the incumbent only after the create has already
    # lost, which is why it still appears as a durable reader here.
    # `complete_feature` writes ONLY a GitHub Status for the Feature-level
    # `In Progress -> Review` transition; it touches no reservation blob/ref and
    # no reservation field, and at completion the per-task reservation may
    # already be released — so there is no durable reservation record for it to
    # consult, and the "decide from the durable blob" rationale does not apply.
    assert unreconciled == {"complete_feature"}, (
        f"{sorted(unreconciled)} write without consulting the durable record; the durable blob "
        "is the only authority for a guarded field"
    )


# ===========================================================================
# Correction round 3 — N-A: `move_task_to_review` gated the CALLER's record.
# With a fabricated record and NO reservation ref existing at all, it wrote a
# real Status.
# ===========================================================================


def test_na_move_to_review_writes_nothing_when_no_reservation_exists():
    dl = _dl()
    client = _StatusWriteClient()
    with pytest.raises(dl.LockError) as exc:
        dl.move_task_to_review(
            client, feature=FEATURE, task=324, record=_validated(dl), current_task_revision="rev-1"
        )
    assert exc.value.reason == "ambiguous"
    assert client.status_writes == []


def test_na_move_to_review_gates_the_durable_record_not_the_supplied_one():
    """A fabricated `coordinator-validated` record over a durable record that is
    nowhere near validated must write nothing."""
    dl = _dl()
    client = _StatusWriteClient()
    _seed(dl, client, _record(dl))  # durable state is `acquired`
    with pytest.raises(di.IsolationError):
        dl.move_task_to_review(
            client, feature=FEATURE, task=324, record=_validated(dl), current_task_revision="rev-1"
        )
    assert client.status_writes == []


def test_na_move_to_review_writes_once_when_the_durable_record_is_validated():
    dl = _dl()
    client = _StatusWriteClient()
    _seed(dl, client, _validated(dl))
    dl.move_task_to_review(
        client, feature=FEATURE, task=324, record=_validated(dl), current_task_revision="rev-1"
    )
    assert client.status_writes == [(324, "In Progress", "Review")]


# ===========================================================================
# Correction round 3 — N-B: `correctionAttempts` must be schema-required, so a
# record omitting it fails at validation rather than surfacing later as an
# unexplained `reservation-not-attributable` at the gate.
# ===========================================================================


def test_nb_correction_attempts_is_a_required_reservation_field():
    dl = _dl()
    assert "correctionAttempts" in dl.LANE_FIELDS
    rec = _v2(dl)
    del rec["lanes"][0]["correctionAttempts"]
    with pytest.raises(dl.LockError) as exc:
        dl.validate_reservation_record(rec)
    assert exc.value.reason == "ambiguous"
    assert "correctionAttempts" in str(exc.value)


def test_nb_a_record_omitting_the_counter_cannot_be_acquired():
    dl = _dl()
    client = StubRefStore()
    rec = _v2(dl)
    del rec["lanes"][0]["correctionAttempts"]
    with pytest.raises(dl.LockError):
        dl.acquire(client, feature=FEATURE, record=rec)
    assert client.refs == {}
