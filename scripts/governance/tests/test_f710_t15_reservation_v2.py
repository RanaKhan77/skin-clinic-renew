"""#710 T4 / absorbed T15 (B1, B10, D1; A9 lane fields; DD6; inv#74) — reservation v2.

The reservation stays ONE ref per Feature. Its v2 record holds the coordinator identity, the
authorised and current concurrency limits, the integration queue and a `lanes` list, and
`validate_reservation_record` checks every record-wide invariant atomically; any violation is
`LockError("ambiguous")`. `dia_implement.apply_lane_transition` is the pure lane state machine;
`apply_add_lane`, `apply_remove_lane`, `apply_enqueue`, `apply_dequeue` and `apply_lower_limit`
are the record-level edges, and there is no raising edge (D1). #798 (r5): the lane carries no
claim, proof, wait reason or RED field, there is no `waiting` state, no v1 read bridge and no
Package B clamp; a v1 or r4-shaped record is refused (`test_f798_r5_lanes.py`).

Pure: no ref store, no GitHub, no clock.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_implement as di  # noqa: E402
import dia_lock as dl  # noqa: E402

FEATURE = 710
SESSION = "11111111-1111-4111-8111-111111111111"
BASE = "a" * 40
BASE2 = "b" * 40


def _fn(module, name):
    assert hasattr(module, name), (
        f"{module.__name__}.{name} does not exist — the reservation v2 / lane state machine "
        "(B1) is not implemented"
    )
    return getattr(module, name)


def _lane(task=712, key="T3", base=BASE, **over):
    lane = _fn(dl, "build_lane")(
        task=task,
        task_key=key,
        implementation_agent_id=f"dia-f710-{key.lower()}-impl",
        worktree=f".dia-worktrees/f710-{key.lower()}",
        task_branch=f"task/f710-{key.lower()}",
        base_revision=base,
    )
    lane.update(over)
    return lane


def _record(authorized=1, lane=None):
    return _fn(dl, "build_reservation_record")(
        feature=FEATURE,
        coordinator_id="dia-f710-coord",
        session_id=SESSION,
        owner="example-po",
        acquired_at="audit-only",
        authorized_max_parallel_tasks=authorized,
        lane=lane or _lane(),
    )


def _two_lanes(authorized=2):
    return _fn(di, "apply_add_lane")(_record(authorized=authorized), _lane(task=713, key="T4"))


def _ambiguous(record):
    with pytest.raises(dl.LockError) as exc:
        dl.validate_reservation_record(record)
    assert exc.value.reason == "ambiguous"


# ---------------------------------------------------------------------------
# The record and its closed schema
# ---------------------------------------------------------------------------


def test_a_fresh_record_is_v2_with_one_lane_and_validates():
    rec = _record()
    assert rec["v"] == 2
    assert set(rec) == set(_fn(dl, "RESERVATION_V2_FIELDS"))
    assert set(rec["lanes"][0]) == set(_fn(dl, "LANE_FIELDS"))
    assert rec["authorizedMaxParallelTasks"] == rec["maxParallelTasks"] == 1
    assert rec["integrationQueue"] == []
    lane = rec["lanes"][0]
    assert lane["state"] == "active" and lane["reviewCommentId"] is None
    assert dl.validate_reservation_record(rec) is rec
    json.loads(dl.serialize_reservation(rec))


def test_the_record_cannot_express_expiry_or_a_clock():
    for field in list(dl.RESERVATION_V2_FIELDS) + list(dl.LANE_FIELDS):
        lowered = field.lower()
        for banned in ("expire", "ttl", "heartbeat", "renew", "lease", "until", "stale"):
            assert banned not in lowered


# One adversarial test per record-wide invariant (AC4).


@pytest.mark.parametrize("where", ["record", "lane"])
def test_inv_closed_field_set(where):
    rec = _record()
    target = rec if where == "record" else rec["lanes"][0]
    target["expiresAt"] = "never"
    _ambiguous(rec)


@pytest.mark.parametrize("field", ["integrationQueue", "maxParallelTasks", "lanes", "sessionId"])
def test_inv_every_record_field_is_required(field):
    rec = _record()
    del rec[field]
    _ambiguous(rec)


@pytest.mark.parametrize("field", ["baseRevision", "reviewCommentId", "correctionProblemId"])
def test_inv_every_lane_field_is_required(field):
    rec = _record()
    del rec["lanes"][0][field]
    _ambiguous(rec)


@pytest.mark.parametrize("v", [3, 0, "2", True])
def test_inv_unknown_schema_version(v):
    rec = _record()
    rec["v"] = v
    _ambiguous(rec)


@pytest.mark.parametrize(
    "field,value", [("sessionId", " "), ("owner", None), ("coordinatorId", "")]
)
def test_inv_identity_must_be_attributable(field, value):
    rec = _record()
    rec[field] = value
    _ambiguous(rec)


@pytest.mark.parametrize(
    "authorized,maximum",
    [(1, 0), (1, 2), (4, 4), (0, 0), (True, True), (2, 2.0)],
)
def test_inv_limits_are_ordered_and_bounded(authorized, maximum):
    rec = _record()
    rec["authorizedMaxParallelTasks"], rec["maxParallelTasks"] = authorized, maximum
    _ambiguous(rec)


def test_inv_a_record_holds_at_least_one_lane():
    rec = _record()
    rec["lanes"] = []
    _ambiguous(rec)


def test_inv_lanes_never_exceed_the_authorised_limit():
    rec = _two_lanes(authorized=2)
    dl.validate_reservation_record(rec)
    rec["lanes"].append(_lane(task=714, key="T5"))
    _ambiguous(rec)


def test_inv_after_lowering_lanes_may_exceed_max_but_not_authorised():
    rec = _fn(di, "apply_lower_limit")(_two_lanes(authorized=2), 1)
    assert rec["maxParallelTasks"] == 1 and len(rec["lanes"]) == 2
    dl.validate_reservation_record(rec)


@pytest.mark.parametrize("field", ["task", "taskKey", "worktree", "taskBranch"])
def test_inv_lane_identity_is_unique(field):
    rec = _two_lanes()
    rec["lanes"][1][field] = rec["lanes"][0][field]
    _ambiguous(rec)


@pytest.mark.parametrize("queue", [[712, 712], [999], ["712"]])
def test_inv_the_queue_is_a_duplicate_free_subset_of_active_lanes(queue):
    rec = _record()
    rec["lanes"][0]["reviewPassed"] = True
    rec["integrationQueue"] = queue
    _ambiguous(rec)


def test_inv_a_non_active_lane_is_never_queued():
    rec = _record()
    rec["lanes"][0]["state"] = "correcting"
    rec["integrationQueue"] = [712]
    _ambiguous(rec)


@pytest.mark.parametrize("state", ["released", "reviewing", "waiting", None])
def test_inv_lane_state_is_closed(state):
    rec = _record()
    rec["lanes"][0]["state"] = state
    _ambiguous(rec)


@pytest.mark.parametrize(
    "field,value",
    [
        ("baseRevision", "HEAD"),
        ("reviewCommentId", "5900"),
        ("correctionAttempts", -1),
    ],
)
def test_inv_lane_values_are_closed(field, value):
    rec = _record()
    rec["lanes"][0][field] = value
    _ambiguous(rec)


# ---------------------------------------------------------------------------
# Every legal and illegal lane edge (AC4)
# ---------------------------------------------------------------------------


def test_legal_active_self_step_reanchors_and_clears_the_review():
    rec = _record()
    rec["lanes"][0].update(reviewPassed=True, reviewerAgentId="dia-rev", reviewCommentId=5)
    rec["integrationQueue"] = [712]
    out = di.apply_lane_transition(rec, 712, "active", {"baseRevision": BASE2})
    lane = out["lanes"][0]
    assert lane["baseRevision"] == BASE2
    assert lane["reviewPassed"] is False and lane["reviewCommentId"] is None
    assert lane["reviewerAgentId"] is None
    assert out["integrationQueue"] == [712], "a re-anchor keeps the queue position"
    dl.validate_reservation_record(out)
    assert rec["lanes"][0]["baseRevision"] == BASE, "pure: the input is not mutated"


def test_legal_active_to_correcting_writes_the_budget_pair_and_leaves_the_queue():
    rec = _record()
    rec["lanes"][0].update(reviewPassed=True, reviewerAgentId="dia-rev")
    rec["integrationQueue"] = [712]
    out = di.apply_lane_transition(rec, 712, "correcting", problem_id="blocking:F1")
    lane = out["lanes"][0]
    assert lane["state"] == "correcting"
    assert (lane["correctionProblemId"], lane["correctionAttempts"]) == ("blocking:F1", 1)
    assert lane["reviewPassed"] is False and lane["reviewerAgentId"] is None
    assert out["integrationQueue"] == []
    dl.validate_reservation_record(out)
    with pytest.raises(di.ImplementError):
        di.apply_lane_transition(rec, 712, "correcting")


def test_legal_correcting_to_active():
    rec = di.apply_lane_transition(_record(), 712, "correcting", problem_id="p")
    out = di.apply_lane_transition(rec, 712, "active")
    assert out["lanes"][0]["state"] == "active"
    assert out["lanes"][0]["correctionAttempts"] == 1


@pytest.mark.parametrize(
    "start,target",
    [
        ("correcting", "correcting"),
        ("correcting", "released"),
        ("correcting", "waiting"),
        ("active", "released"),
        ("active", "reviewing"),
        ("active", "waiting"),
    ],
)
def test_illegal_edges_are_refused(start, target):
    rec = _record()
    if start == "correcting":
        rec = di.apply_lane_transition(rec, 712, "correcting", problem_id="p")
    with pytest.raises(di.ImplementError):
        di.apply_lane_transition(rec, 712, target, problem_id="p")


@pytest.mark.parametrize("field", ["task", "taskKey", "implementationAgentId", "worktree"])
def test_lane_identity_is_immutable(field):
    with pytest.raises(di.ImplementError):
        di.apply_lane_transition(_record(), 712, "active", {field: "forged"})


@pytest.mark.parametrize(
    "field",
    ["state", "claim", "provenAgainst", "correctionAttempts", "correctionProblemId", "expiresAt"],
)
def test_a_lane_transition_writes_only_its_updatable_set(field):
    with pytest.raises(di.ImplementError):
        di.apply_lane_transition(_record(), 712, "active", {field: "x"})


def test_an_unknown_lane_is_refused():
    with pytest.raises(di.ImplementError):
        di.apply_lane_transition(_record(), 999, "active")


# ---------------------------------------------------------------------------
# Record-level edges; no raising edge (D1)
# ---------------------------------------------------------------------------


def test_add_lane_requires_a_free_slot_and_an_absent_task():
    rec = _two_lanes(authorized=2)
    with pytest.raises(di.ImplementError):
        di.apply_add_lane(rec, _lane(task=714, key="T5"))
    with pytest.raises(di.ImplementError):
        di.apply_add_lane(_record(authorized=2), _lane(task=712, key="T9"))


def test_remove_lane_drops_the_lane_and_its_queue_slot():
    rec = _two_lanes()
    rec["lanes"][1]["reviewPassed"] = True
    rec = di.apply_enqueue(rec, 713)
    out = di.apply_remove_lane(rec, 713)
    assert [lane["task"] for lane in out["lanes"]] == [712]
    assert out["integrationQueue"] == []
    dl.validate_reservation_record(out)


def test_removing_the_last_lane_is_release_not_remove():
    with pytest.raises(di.ImplementError):
        di.apply_remove_lane(_record(), 712)


def test_enqueue_needs_a_passed_active_lane_and_is_duplicate_free():
    rec = _record()
    with pytest.raises(di.ImplementError):
        di.apply_enqueue(rec, 712)
    rec["lanes"][0]["reviewPassed"] = True
    queued = di.apply_enqueue(rec, 712)
    assert queued["integrationQueue"] == [712]
    with pytest.raises(di.ImplementError):
        di.apply_enqueue(queued, 712)
    assert di.apply_dequeue(queued, 712)["integrationQueue"] == []
    with pytest.raises(di.ImplementError):
        di.apply_dequeue(rec, 712)


def test_lower_limit_only_lowers():
    rec = _record(authorized=3)
    assert di.apply_lower_limit(rec, 1)["maxParallelTasks"] == 1
    assert di.apply_lower_limit(rec, 2)["maxParallelTasks"] == 2
    for n in (3, 4, 0, -1, True, 1.0):
        with pytest.raises(di.ImplementError):
            di.apply_lower_limit(rec, n)
    lowered = di.apply_lower_limit(rec, 1)
    with pytest.raises(di.ImplementError):
        di.apply_lower_limit(lowered, 1)


def test_there_is_no_raising_edge():
    for module in (di, dl):
        for name in dir(module):
            lowered = name.lower()
            assert not ("raise" in lowered and "limit" in lowered), name
            assert not ("increase" in lowered or "set_limit" in lowered), name
    rec = _record(authorized=3)
    with pytest.raises(di.ImplementError):
        di.apply_lane_transition(rec, 712, "active", {"maxParallelTasks": 3})


# ---------------------------------------------------------------------------
# AC7 — the clock scan stays green, with no banned token in either module
# ---------------------------------------------------------------------------


def _scanner():
    spec = importlib.util.spec_from_file_location(
        "f710_clock_scan", GOV_DIR / "tests" / "test_coordinator_isolation.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ac7_no_banned_temporal_token_in_dia_lock_or_dia_implement():
    scan = _scanner()
    assert scan.SCANNED_MODULES == ("dia_implement.py", "dia_lock.py")
    for module in ("dia_lock.py", "dia_implement.py"):
        tokens = {t.lower() for t in scan._executable_tokens(GOV_DIR / module)}
        tokens -= scan.PRE_EXISTING_ALLOWED[module]
        for banned in scan.BANNED_TEMPORAL_TOKENS:
            assert not [t for t in tokens if banned in t], (module, banned)
        assert not [t for t in tokens if "stale" in t or "since_" in t]
