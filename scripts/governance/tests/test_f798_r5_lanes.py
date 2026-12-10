"""#798 T4 PF-5 — the r5 lane and integration path, and the strict reservation schema.

Tech spec §5 (scheduling), §9 (reservation), §4 (readiness ordering, S5):

* lanes are admitted by `dia_lock.add_lane` directly, within the record's limit, with no
  PROVEN_DISJOINT proof and no claim (A8 is the coordinator's judgement);
* `dia_lock.integrate` calls `dia_r4.stale` for every other lane: a stale lane's review is
  cleared and it leaves the queue, so it needs a delta re-review; a moved Feature head and a
  review bound to another revision are refused;
* only the queue head integrates; `release` with indeterminate liveness keeps the reservation;
  `reconcile_lanes` respawns a dead agent in its recorded worktree;
* `dia_implement.current_result` discards a result for a superseded head (PRD L5);
* the strict parser refuses an r4-shaped (claim, provenAgainst, waitReason, RED lane fields)
  or v1 reservation record with `LockError`, never reinterpreting or rewriting it (AC8);
* `validate_reusable_draft_pr` accepts an open non-draft integration-based PR (PRD C6);
* an over-long finding summary warns instead of voiding the review (PRD S5).

Real git in temporary repositories; the reservation and GitHub are in-memory fakes
(`fixtures/f710/b9/lane_world.py`). No network, no real `refs/dia/*`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures" / "f710" / "b9"))

import dia_implement as di  # noqa: E402
import dia_lock as dl  # noqa: E402
import lane_world as lw  # noqa: E402
from dia_markers import build_marker  # noqa: E402

FEATURE = lw.FEATURE
SESSION = "11111111-1111-4111-8111-111111111111"
FILES = {
    "services/svc_a/a.py": "A = 1\n",
    "services/svc_a/b.py": "B = 1\n",
    "services/svc_b/c.py": "C = 1\n",
}
A, B, C = 802, 803, 804

#: The r4 lane fields the strict r5 schema no longer has.
R4_LANE_FIELDS = {
    "claim": {"v": 1, "paths": ["**"], "contracts": [], "resources": [], "artifacts": []},
    "provenAgainst": {},
    "waitReason": None,
    "redRequirement": "phase-gated",
    "phase": "implementation",
    "redRevision": None,
    "redMode": "reconstructed",
}


def _lane(task, key, base, worktree=None):
    return {
        "task": task,
        "taskKey": key,
        "implementationAgentId": f"dia-f798-{key.lower()}-impl",
        "reviewerAgentId": None,
        "worktree": str(worktree) if worktree else f".dia-worktrees/f798-{key.lower()}",
        "taskBranch": f"task/f710-{key.lower()}",
        "state": "active",
        "baseRevision": base,
        "correctionProblemId": None,
        "correctionAttempts": 0,
        "reviewedTaskRevision": None,
        "reviewPassed": False,
        "reviewCommentId": None,
    }


def _record(lane, authorized=2):
    return {
        "v": 2,
        "feature": FEATURE,
        "coordinatorId": "dia-f798-coord",
        "sessionId": SESSION,
        "owner": "example-po",
        "acquiredAt": "audit-only",
        "authorizedMaxParallelTasks": authorized,
        "maxParallelTasks": authorized,
        "integrationQueue": [],
        "lanes": [lane],
    }


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    return lw.LaneWorld(tmp_path_factory.mktemp("f798-r5-template"), FILES)


@pytest.fixture
def world(tmp_path, template):
    return lw.LaneWorld(tmp_path, template=template)


def _start(world, key, task, authorized=2):
    wt = world.worktree(key, world.base)
    out = dl.acquire(
        world.client, feature=FEATURE, record=_record(_lane(task, key, world.base, wt), authorized)
    )
    return out["record"], out["oid"]


def _add(world, record, oid, key, task):
    wt = world.worktree(key, world.base)
    return dl.add_lane(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        lane=_lane(task, key, world.base, wt),
    )


def _review(world, record, oid, task, key):
    """Appoint a reviewer by CAS, post a PASS review at the worktree head and record it."""
    revision = lw.git(world.worktrees[key], "rev-parse", "HEAD")
    reviewer = f"dia-f798-{key.lower()}-rev"
    record, oid = dl.transition(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=task,
        to_state="active",
        updates={"reviewerAgentId": reviewer},
    )
    text = lw.review_body(task, key, revision, reviewer)
    comment_id = world.client.comment_on_issue(task, text)
    outcome = di.classify_task_review(text, lane=dl.lane_view(record, task))
    record, oid = dl.record_review(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=task,
        outcome=outcome,
        comment_id=comment_id,
        contract={"feature": FEATURE, "taskKey": key},
    )
    return record, oid, revision


def _ready(world, record, oid, task, key, path):
    lw.commit(world.worktrees[key], {path: f"{key} = 2\n"}, f"feat: {key}")
    record, oid, revision = _review(world, record, oid, task, key)
    record, oid = dl.enqueue(world.client, feature=FEATURE, record=record, expected_oid=oid, task=task)
    return record, oid, revision


def _integrate(world, record, oid, task, revision, **over):
    """`revision` is the head the test expects on the task branch; `integrate` reads the
    branch itself (#798 R5-D3) and takes no caller-supplied task revision."""
    kwargs = {
        "feature": FEATURE,
        "record": record,
        "expected_oid": oid,
        "task": task,
        "repo_root": world.coord,
        "feature_branch": lw.FEATURE_BRANCH,
        "worker_liveness": "inactive",
    }
    kwargs.update(over)
    return dl.integrate(world.client, **kwargs)


# ---------------------------------------------------------------------------
# Admission: `dia_lock.add_lane` directly, within the limit
# ---------------------------------------------------------------------------


def test_build_lane_is_the_strict_r5_shape():
    built = dl.build_lane(
        task=A,
        task_key="T4",
        implementation_agent_id="dia-f798-t4-impl",
        worktree=".dia-worktrees/f798-t4",
        task_branch="task/f710-t4",
        base_revision="a" * 40,
    )
    assert built == _lane(A, "T4", "a" * 40)
    assert set(dl.LANE_FIELDS) == set(built)
    assert di.LANE_STATES == ("active", "correcting")


def test_two_lanes_are_admitted_at_limit_two_without_any_proof(world):
    record, oid = _start(world, "T4", A, authorized=2)
    record, oid = _add(world, record, oid, "T5", B)
    assert [lane["task"] for lane in record["lanes"]] == [A, B]
    durable, durable_oid = dl.read_reservation(world.client, feature=FEATURE)
    assert (durable, durable_oid) == (record, oid)
    with pytest.raises(di.ImplementError, match="no free lane"):
        _add(world, record, oid, "T6", C)


def test_a_second_lane_is_refused_at_limit_one(world):
    record, oid = _start(world, "T4", A, authorized=1)
    with pytest.raises(di.ImplementError, match="no free lane"):
        _add(world, record, oid, "T5", B)
    assert dl.read_reservation(world.client, feature=FEATURE) == (record, oid)


def test_a_two_lane_record_needs_no_proof_and_refuses_a_duplicate_task():
    """Re-expresses #777 `test_b_reservation_record_without_proofs` (retention matrix)."""
    record = _record(_lane(A, "T4", "a" * 40))
    record["lanes"].append(_lane(B, "T5", "a" * 40))
    assert dl.validate_reservation_record(record) is record
    record["lanes"][1].update(task=A)
    with pytest.raises(dl.LockError):
        dl.validate_reservation_record(record)


def test_reanchor_moves_the_base_and_clears_the_review_without_proofs(world):
    """Re-expresses #777 `test_b_reanchor_without_proofs`: the merge-based re-anchor is kept,
    its review is cleared, so the delta re-review applies."""
    record, oid = _start(world, "T4", A)
    record, oid = _add(world, record, oid, "T6", C)
    lw.commit(world.worktrees["T4"], {"services/svc_a/a.py": "A = 2\n"}, "feat: T4")
    record, oid, _r = _review(world, record, oid, A, "T4")
    moved = world.agent_push({"services/svc_b/c.py": "C = 5\n"})
    lw.git(world.coord, "fetch", "-q", "origin")
    out = dl.reanchor(
        world.client,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=A,
        worktree=world.worktrees["T4"],
        feature_head=moved,
        worker_liveness="inactive",
    )
    assert out["action"] == "validate" and out["conflictFree"] is True
    lane = dl.lane_view(out["record"], A)
    assert lane["baseRevision"] == moved
    assert (lane["reviewPassed"], lane["reviewCommentId"], lane["reviewerAgentId"]) == (
        False,
        None,
        None,
    )
    assert lw.git(world.worktrees["T4"], "merge-base", "--is-ancestor", moved, "HEAD") == ""


# ---------------------------------------------------------------------------
# Integration: staleness, head binding, moved head, queue order
# ---------------------------------------------------------------------------


def test_another_lanes_integration_makes_a_same_service_lane_stale(world):
    record, oid = _start(world, "T4", A)
    record, oid = _add(world, record, oid, "T5", B)
    record, oid, ra = _ready(world, record, oid, A, "T4", "services/svc_a/a.py")
    record, oid, _rb = _ready(world, record, oid, B, "T5", "services/svc_a/b.py")
    assert record["integrationQueue"] == [A, B]
    out = _integrate(world, record, oid, A, ra)
    assert out["rereview"] == [B]
    durable, durable_oid = dl.read_reservation(world.client, feature=FEATURE)
    assert (durable, durable_oid) == (out["record"], out["oid"])
    lane = dl.lane_view(durable, B)
    assert (lane["reviewPassed"], lane["reviewCommentId"], lane["reviewerAgentId"]) == (
        False,
        None,
        None,
    ), "a stale lane's review is cleared: a delta re-review is required"
    assert durable["integrationQueue"] == [], "a stale lane leaves the integration queue"
    with pytest.raises(di.ImplementError):
        dl.enqueue(world.client, feature=FEATURE, record=durable, expected_oid=durable_oid, task=B)


def test_a_lane_in_another_service_is_not_stale(world):
    record, oid = _start(world, "T4", A)
    record, oid = _add(world, record, oid, "T6", C)
    record, oid, ra = _ready(world, record, oid, A, "T4", "services/svc_a/a.py")
    record, oid, _rc = _ready(world, record, oid, C, "T6", "services/svc_b/c.py")
    out = _integrate(world, record, oid, A, ra)
    assert out["rereview"] == []
    lane = dl.lane_view(out["record"], C)
    assert lane["reviewPassed"] is True
    assert out["record"]["integrationQueue"] == [C]


def test_integrate_refuses_a_review_bound_to_another_revision(world):
    record, oid = _start(world, "T4", A)
    record, oid, _ra = _ready(world, record, oid, A, "T4", "services/svc_a/a.py")
    moved = lw.commit(world.worktrees["T4"], {"services/svc_a/a.py": "A = 3\n"}, "more work")
    head = world.feature_head()
    with pytest.raises(di.IsolationError) as refused:
        _integrate(world, record, oid, A, moved)
    assert refused.value.reason == "review-not-usable"
    assert world.feature_head() == head, "nothing was integrated"


def test_integrate_refuses_a_moved_feature_head(world):
    record, oid = _start(world, "T4", A)
    record, oid, ra = _ready(world, record, oid, A, "T4", "services/svc_a/a.py")
    moved = world.agent_push({"services/svc_b/c.py": "C = 9\n"})
    with pytest.raises(dl.LockError) as refused:
        _integrate(world, record, oid, A, ra)
    assert refused.value.reason == "feature-head-mismatch"
    assert world.feature_head() == moved
    assert dl.read_reservation(world.client, feature=FEATURE) == (record, oid)


def test_only_the_queue_head_integrates_with_two_passing_lanes(world):
    record, oid = _start(world, "T4", A)
    record, oid = _add(world, record, oid, "T6", C)
    record, oid, ra = _ready(world, record, oid, A, "T4", "services/svc_a/a.py")
    record, oid, rc = _ready(world, record, oid, C, "T6", "services/svc_b/c.py")
    step = di.integration_step(
        record, busy_tasks=(), feature_head=world.base, feature_status="In Progress"
    )
    assert step == {"action": "integrate", "task": A}
    with pytest.raises(di.ImplementError, match="head of the integration queue"):
        _integrate(world, record, oid, C, rc)
    out = _integrate(world, record, oid, A, ra)
    assert out["record"]["integrationQueue"] == [C]


# ---------------------------------------------------------------------------
# Crash, release and superseded results
# ---------------------------------------------------------------------------


def test_release_with_indeterminate_liveness_keeps_the_reservation(world):
    record, oid = _start(world, "T4", A)
    with pytest.raises(di.IsolationError) as refused:
        dl.release(world.client, feature=FEATURE, record=record, worker_liveness=None)
    assert refused.value.reason == "worker-liveness-indeterminate"
    assert dl.read_reservation(world.client, feature=FEATURE) == (record, oid)


def test_reconcile_lanes_respawns_a_dead_agent_in_its_recorded_worktree():
    record = _record(_lane(A, "T4", "a" * 40, ".dia-worktrees/f798-t4"))
    record["lanes"].append(_lane(B, "T5", "a" * 40, ".dia-worktrees/f798-t5"))
    facts = {
        "worktreeExists": True,
        "taskBranchExists": True,
        "taskStatus": "In Progress",
    }
    plan = di.reconcile_lanes(
        record,
        {
            "reservationRefExists": True,
            "activeReservationCount": 1,
            "activeLaneCount": 2,
            "tasksInProgress": [A, B],
            "lanes": {
                str(A): {**facts, "workerLiveness": "inactive"},
                str(B): {**facts, "workerLiveness": "active"},
            },
        },
    )
    by_task = {entry["task"]: entry for entry in plan["lanes"]}
    assert by_task[A]["agent"] == "respawn"
    assert by_task[A]["worktree"] == ".dia-worktrees/f798-t4"
    assert by_task[A]["implementationAgentId"] == "dia-f798-t4-impl"
    assert by_task[A]["newWorktreeRequired"] is False
    assert by_task[B]["agent"] == "running"


@pytest.mark.parametrize(
    ("result_head", "current_head", "kept"),
    [
        ("a" * 40, "a" * 40, True),
        ("a" * 40, "b" * 40, False),
        (None, "b" * 40, False),
        ("a" * 39, "a" * 39, False),
    ],
)
def test_a_result_for_a_superseded_head_is_discarded(result_head, current_head, kept):
    result = {"verdict": "PASS"}
    got = di.current_result(result, result_head=result_head, current_head=current_head)
    assert (got is result) is kept
    if not kept:
        assert got is None


# ---------------------------------------------------------------------------
# AC8: the strict parser, fail-closed, never reinterpreting or rewriting
# ---------------------------------------------------------------------------


def _blob(record) -> str:
    return json.dumps(record, sort_keys=True, indent=2)


def test_the_strict_parser_reads_an_r5_record():
    record = _record(_lane(A, "T4", "a" * 40))
    assert dl.parse_reservation_blob(_blob(record)) == record


@pytest.mark.parametrize("field", sorted(R4_LANE_FIELDS))
def test_the_strict_parser_refuses_an_r4_shaped_lane(field):
    lane = _lane(A, "T4", "a" * 40)
    lane[field] = R4_LANE_FIELDS[field]
    with pytest.raises(dl.LockError) as refused:
        dl.parse_reservation_blob(_blob(_record(lane)))
    assert refused.value.reason == "ambiguous"


def test_the_strict_parser_refuses_a_full_r4_record():
    lane = {**_lane(A, "T4", "a" * 40), **R4_LANE_FIELDS}
    with pytest.raises(dl.LockError):
        dl.parse_reservation_blob(_blob(_record(lane)))


def test_the_strict_parser_refuses_a_v1_record():
    v1 = {
        "v": 1,
        "feature": FEATURE,
        "task": A,
        "taskKey": "T4",
        "coordinatorId": "dia-f798-coord",
        "implementationAgentId": "dia-f798-t4-impl",
        "reviewerAgentId": None,
        "sessionId": SESSION,
        "owner": "example-po",
        "acquiredAt": "audit-only",
        "worktree": ".dia-worktrees/f798-t4",
        "taskBranch": "task/f710-t4",
        "state": "active",
        "correctionProblemId": None,
        "correctionAttempts": 0,
        "reviewedTaskRevision": None,
        "reviewPassed": False,
    }
    with pytest.raises(dl.LockError) as refused:
        dl.parse_reservation_blob(_blob(v1))
    assert refused.value.reason == "ambiguous"
    with pytest.raises(dl.LockError):
        dl.acquire(lw.Client(None), feature=FEATURE, record=v1)


def test_an_r4_shaped_durable_record_is_never_rewritten(world):
    record, oid = _start(world, "T4", A)
    r4 = json.loads(world.client.read_blob(oid))
    r4["lanes"][0].update(R4_LANE_FIELDS)
    planted = world.client.create_blob(_blob(r4))
    ref = dl.reservation_ref(FEATURE)
    world.client.refs[ref] = planted
    with pytest.raises(dl.LockError):
        dl.read_reservation(world.client, feature=FEATURE)
    with pytest.raises(dl.LockError):
        dl.transition(
            world.client,
            feature=FEATURE,
            record=record,
            expected_oid=planted,
            task=A,
            to_state="active",
            updates={"reviewerAgentId": "dia-f798-t4-rev"},
        )
    with pytest.raises(dl.LockError):
        dl.acquire(world.client, feature=FEATURE, record=record)
    assert world.client.refs[ref] == planted
    assert json.loads(world.client.read_blob(planted)) == r4


# ---------------------------------------------------------------------------
# AC3: readiness ordering — a non-draft PR is reusable
# ---------------------------------------------------------------------------


class _PrClient:
    integration_branch = "develop"

    def __init__(self, **pr):
        self.pr = {
            "state": "OPEN",
            "is_draft": False,
            "merged": False,
            "base_ref": "develop",
            **pr,
        }

    def read_pr(self, number):
        return dict(self.pr)


@pytest.mark.parametrize("draft", [True, False])
def test_an_open_unmerged_integration_based_pr_is_reusable_draft_or_not(draft):
    pr = di.validate_reusable_draft_pr(_PrClient(is_draft=draft), 805)
    assert pr["is_draft"] is draft


@pytest.mark.parametrize(
    "bad",
    [{"state": "CLOSED"}, {"merged": True}, {"base_ref": "main"}, {"state": "MERGED"}],
)
def test_a_closed_merged_or_wrong_base_pr_is_still_refused(bad):
    with pytest.raises(di.ImplementError):
        di.validate_reusable_draft_pr(_PrClient(**bad), 805)


# ---------------------------------------------------------------------------
# AC7 / PRD S5: an over-long summary warns; a structural error still voids
# ---------------------------------------------------------------------------


def _review_text(**over):
    payload = {
        "v": 1,
        "feature": FEATURE,
        "task": A,
        "taskKey": "T4",
        "reviewedRevision": "c" * 40,
        "scope": "full",
        "basis": {"priorReviewComment": None, "deltaFrom": None},
        "verdict": "PASS",
        "findings": [{"id": "F1", "trigger": None, "owner": "verify", "summary": "x" * 900}],
        "reexecuted": [],
        "reviewerAgentId": "dia-f798-t4-rev",
    }
    payload.update(over)
    return build_marker("dia-task-review", payload)


def test_an_over_long_summary_is_recorded_with_a_warning():
    outcome = di.classify_task_review(_review_text())
    assert outcome["verdict"] == "PASS"
    assert outcome["review"] is not None
    assert any("F1" in warning for warning in outcome["warnings"])
    lane = _lane(A, "T4", "a" * 40)
    lane["reviewerAgentId"] = "dia-f798-t4-rev"
    recorded = di.record_review_outcome(
        _record(lane),
        task=A,
        outcome=outcome,
        comment_id=6100000001,
        contract={"feature": FEATURE, "taskKey": "T4"},
    )
    bound = dl.lane_view(recorded, A)
    assert (bound["reviewPassed"], bound["reviewedTaskRevision"]) == (True, "c" * 40)


def test_a_pass_with_non_trigger_findings_is_recorded_without_residual_comments():
    """Re-expresses #777 `test_b_review_without_residual_comments`: non-trigger findings go to
    Verify's triage (kernel A9.3); no per-finding residual comment is required."""
    findings = [
        {"id": "F1", "trigger": None, "owner": "verify", "summary": "naming"},
        {"id": "F2", "trigger": None, "owner": {"task": B}, "summary": "a follow-up"},
    ]
    outcome = di.classify_task_review(_review_text(findings=findings))
    assert len(outcome["residualFindings"]) == 2
    lane = _lane(A, "T4", "a" * 40)
    lane["reviewerAgentId"] = "dia-f798-t4-rev"
    recorded = di.record_review_outcome(
        _record(lane),
        task=A,
        outcome=outcome,
        comment_id=6100000002,
        contract={"feature": FEATURE, "taskKey": "T4"},
    )
    bound = dl.lane_view(recorded, A)
    assert (bound["reviewPassed"], bound["reviewCommentId"]) == (True, 6100000002)


def test_a_review_within_the_limit_carries_no_warning():
    findings = [{"id": "F1", "trigger": None, "owner": "verify", "summary": "short"}]
    assert di.classify_task_review(_review_text(findings=findings))["warnings"] == []


def test_a_structurally_invalid_envelope_is_still_voided():
    findings = [{"id": "F1", "trigger": "blocking", "owner": None, "summary": "x" * 900}]
    outcome = di.classify_task_review(_review_text(findings=findings))  # PASS with a trigger
    assert outcome["review"] is None
    assert outcome["action"] == "reappoint-reviewer"
    empty = [{"id": "F1", "trigger": None, "owner": "verify", "summary": ""}]
    assert di.classify_task_review(_review_text(findings=empty))["review"] is None
