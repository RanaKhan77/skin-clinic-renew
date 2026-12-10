"""R2 (#443, NR-5) — the reservation collapsed to three states, with liveness
established TRANSIENTLY and nothing about it ever persisted.

What NR-5 actually changes, and why each property below is the real risk:

* the lifecycle is `active -> correcting -> active -> released`. The transition
  table, `GUARDED_WRITERS`, `apply_guarded_write` and guarded-field drift
  detection are gone — machinery whose whole job was to police a nine-state
  lifecycle that no longer exists;
* nine record fields are gone, `workerTermination` among them. That field was
  the wedge: written `unconfirmed` at acquisition, read as unconfirmed when
  absent OR unparseable, and checked unconditionally *before* authorization
  inside `authorize_destructive_clear` — so a dead coordinator left a
  reservation that could not be released, cleared or replaced by anyone;
* liveness is now decided at the moment it is needed and thrown away. Clearly
  active stops; clearly inactive lets the authorized recovery path run;
  anything else is INDETERMINATE, which stops *this attempt* and is never
  written down, so it can stop progress now but can never become permanent.

The three load-bearing safety properties (R2-CC1..CC3) are asserted against
real call sites, not against the source text:

* CC1 — the single-writer guarantee is still exactly one atomic
  create-if-absent ref write, and `held`/`ambiguous` still refuse at any age;
* CC2 — an INDETERMINATE liveness result is refused even with explicit human
  destructive authorization. Authorization can never buy past "another writer
  might be live";
* CC3 — no liveness or termination fact is persisted, and a blob that is
  missing an optional field or does not parse at all is RECOVERABLE.

The modules are imported lazily so a missing symbol is a per-test behavioural
failure rather than a collection error.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
import threading
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_gh  # noqa: E402
import dia_implement as di  # noqa: E402
from dia_markers import build_marker  # noqa: E402

FEATURE = 443
SESSION_A = "11111111-1111-4111-8111-111111111111"
SESSION_B = "22222222-2222-4222-8222-222222222222"

#: NR-5's "fields kept", verbatim and exhaustive.
KEPT_FIELDS = {
    "v",
    "feature",
    "task",
    "taskKey",
    "sessionId",
    "owner",
    "acquiredAt",
    "worktree",
    "taskBranch",
    "coordinatorId",
    "implementationAgentId",
    "reviewerAgentId",
    "state",
    # The durable correction budget is a PAIR (#443, NR-5 as amended): the count
    # alone carries no identity, so a resumed coordinator could not tell attempt
    # 2 of the same problem from attempt 1 of a new one. `correctionProblemId`
    # is required as a KEY and nullable in VALUE.
    "correctionProblemId",
    "correctionAttempts",
    "reviewPassed",
    "reviewedTaskRevision",
}

#: What the v2 record and its lane add to NR-5's kept fields (#710 B1): the limits, the queue,
#: the lanes list, the lane's base and its review comment id. #798 keeps nothing else.
V2_ADDED = {
    "authorizedMaxParallelTasks",
    "maxParallelTasks",
    "integrationQueue",
    "lanes",
    "baseRevision",
    "reviewCommentId",
}
#: The flat lane view: every kept field but the schema version, plus the lane's own two.
VIEW_FIELDS = (KEPT_FIELDS - {"v"}) | {"baseRevision", "reviewCommentId"}

#: NR-5's "fields deleted", verbatim and exhaustive.
DELETED_FIELDS = (
    "retiredReviewerAgentIds",
    "redCheckpointSha",
    "implCheckpointSha",
    "evidenceCheckpointSha",
    "coordinatorRerunResult",
    "officialStateSnapshot",
    "clearedBy",
    "clearedAt",
    "workerTermination",
)


def _dl():
    assert (
        importlib.util.find_spec("dia_lock") is not None
    ), "scripts/governance/dia_lock.py does not exist"
    return importlib.import_module("dia_lock")


class StubRefStore:
    """GitHub's REAL semantics for the two primitives the design rests on:
    create-if-absent (422 on an existing ref) and compare-and-swap (a
    mismatched old OID is rejected). Both serialised under one mutex, exactly
    as a single server-side operation is. Nothing here consults a clock."""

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
            if self.refs.get(ref) != expected_old_sha:
                raise dia_gh.RefCasError(f"! [rejected] {new_sha} -> {ref} (stale info)")
            self.refs[ref] = new_sha

    def read_ref(self, ref: str):
        return self.refs.get(ref)

    def read_blob(self, sha: str) -> str:
        return self.blobs[sha]

    def delete_ref(self, ref: str) -> None:
        self.deleted.append(ref)
        self.refs.pop(ref, None)


def _v2(dl, *, task=456, session=SESSION_A, reviewer="reviewer-agent-1"):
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
            task_key="R2",
            implementation_agent_id="dia-f443-impl-r2",
            reviewer_agent_id=reviewer,
            worktree="C:/dia-wt/f443-r2",
            task_branch="task/f443-r2",
            base_revision=None,
        ),
    )


def _record(dl, **kwargs):
    """The flat lane view the pure lifecycle gates read (`dia_lock.lane_view`)."""
    return dl.lane_view(_v2(dl, **kwargs))


# ===========================================================================
# AC1 — three states; the transition table and the guarded-writer machinery
#       are gone
# ===========================================================================


def test_ac1_the_lifecycle_is_exactly_three_states():
    dl = _dl()
    assert tuple(dl.RESERVATION_STATES) == ("active", "correcting", "released")


def test_ac1_a_reservation_is_born_active():
    dl = _dl()
    assert _record(dl)["state"] == "active"


def test_ac1_the_whole_lifecycle_runs_active_correcting_active_released():
    """The declared lifecycle, driven end to end through the real pure writer.
    Nothing in between: there is no checkpointing, reviewing or validating
    state left to pass through."""
    dl = _dl()
    rec = _record(dl)
    rec = di.apply_reservation_transition(rec, "correcting", problem_id="p")
    assert rec["state"] == "correcting"
    rec = di.apply_reservation_transition(rec, "active")
    assert rec["state"] == "active"
    rec = di.apply_reservation_transition(rec, "released")
    assert rec["state"] == "released"
    assert set(rec) == set(_record(dl)), "the lifecycle writes no field outside the lane view"


@pytest.mark.parametrize(
    "from_state,to_state",
    [
        # `active -> active` is deliberately absent: it is the legal self-step a
        # clean round-0 review outcome is written on (correction round 2), and
        # it is covered by `test_round0_*` below.
        ("correcting", "correcting"),
        ("correcting", "released"),
        ("released", "active"),
        ("released", "correcting"),
    ],
)
def test_ac1_an_illegal_step_fails_closed(from_state, to_state):
    dl = _dl()
    rec = dict(_record(dl), state=from_state)
    with pytest.raises(di.ImplementError):
        di.apply_reservation_transition(rec, to_state)


@pytest.mark.parametrize(
    "symbol", ["GUARDED_WRITERS", "apply_guarded_write", "set_worker_termination"]
)
def test_ac1_the_guarded_writer_machinery_is_gone_from_dia_lock(symbol):
    assert not hasattr(_dl(), symbol), f"dia_lock.{symbol} must be deleted (NR-5)"


@pytest.mark.parametrize(
    "symbol",
    [
        "RESERVATION_TRANSITIONS",
        "RESERVATION_GUARDED_FIELDS",
        "RESERVATION_GUARDED_FIELD_WRITERS",
    ],
)
def test_ac1_the_transition_table_and_guarded_registry_are_gone(symbol):
    assert not hasattr(di, symbol), f"dia_implement.{symbol} must be deleted (NR-5)"


def test_ac1_guarded_field_drift_detection_no_longer_exists():
    """A durable transition through the real CAS path succeeds; there is no
    guarded-field comparison left to refuse it, and no such reason is
    reachable."""
    dl = _dl()
    store = StubRefStore()
    rec = _v2(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    oid = store.read_ref(dl.reservation_ref(FEATURE))
    new_record, new_oid = dl.transition(
        store,
        feature=FEATURE,
        record=rec,
        expected_oid=oid,
        to_state="correcting",
        problem_id="p",
    )
    # #710 AC8: the durable record is v2; the lane carries the state.
    assert dl.lane_view(new_record)["state"] == "correcting"
    assert new_oid != oid
    assert not hasattr(dl, "_assert_no_guarded_drift")


# ===========================================================================
# AC2 — the record carries exactly the kept fields
# ===========================================================================


def test_ac2_the_schema_is_exactly_the_kept_field_set():
    dl = _dl()
    assert (set(dl.RESERVATION_V2_FIELDS) | set(dl.LANE_FIELDS)) - V2_ADDED == KEPT_FIELDS
    # #710 AC8: the v2 record and lane schemas never re-admit a deleted field.
    assert not set(DELETED_FIELDS) & (set(dl.RESERVATION_V2_FIELDS) | set(dl.LANE_FIELDS))


def test_ac2_a_freshly_built_reservation_carries_exactly_the_kept_fields():
    dl = _dl()
    assert set(_record(dl)) == VIEW_FIELDS


@pytest.mark.parametrize("field", DELETED_FIELDS)
def test_ac2_a_deleted_field_is_refused_by_the_closed_schema(field):
    """The schema is an allow-list, so a record still carrying one of the nine
    deleted fields is refused rather than silently accepted."""
    dl = _dl()
    for rec, target in ((_v2(dl), None), (_v2(dl), 0)):
        (rec if target is None else rec["lanes"][target])[field] = "anything"
        with pytest.raises(dl.LockError) as exc:
            dl.validate_reservation_record(rec)
        assert exc.value.reason == "ambiguous"


# ===========================================================================
# AC3 — the persisted worker-termination blocker is gone, with nothing
#       persisted replacing it
# ===========================================================================


@pytest.mark.parametrize(
    "symbol",
    [
        "record_worker_termination",
        "TERMINATION_BLOCKED_ACTIONS",
        "WORKER_TERMINATION_CONFIRMED",
        "WORKER_TERMINATION_UNCONFIRMED",
        "assert_action_permitted",
        "WorkerTerminationError",
    ],
)
def test_ac3_the_termination_surface_is_deleted_from_dia_implement(symbol):
    assert not hasattr(di, symbol), f"dia_implement.{symbol} must be deleted (NR-5)"


def test_ac3_dia_lock_no_longer_re_raises_a_termination_guard():
    assert not hasattr(_dl(), "assert_lock_action_permitted")


def test_ac3_clearing_no_longer_runs_an_unconditional_termination_precheck():
    """A record that carries no termination fact of any kind — because no such
    field exists — is clearable once a worker is transiently observed inactive
    and a human has authorized it."""
    dl = _dl()
    rec = _record(dl)
    out = di.authorize_destructive_clear(
        rec, human_authorization=True, actor="a-human", worker_liveness="inactive"
    )
    assert set(out) <= VIEW_FIELDS


def test_ac3_nothing_persisted_replaces_the_termination_field():
    """Whatever liveness the caller observes, none of it reaches the record."""
    dl = _dl()
    store = StubRefStore()
    rec = _v2(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    released = dl.release(store, feature=FEATURE, record=rec, worker_liveness="inactive")
    for key in released:
        assert "termination" not in key.lower()
        assert "liveness" not in key.lower()
    # #710 AC8: the released lane view carries the v2 lane fields, and still no
    # liveness or termination fact.
    assert set(released) <= VIEW_FIELDS


# ===========================================================================
# AC4 — liveness, established transiently, three outcomes
# ===========================================================================


def test_ac4_the_three_liveness_outcomes_are_declared():
    assert tuple(di.LIVENESS_OUTCOMES) == ("active", "inactive", "indeterminate")


@pytest.mark.parametrize(
    "observed,expected",
    [
        ("active", "active"),
        ("inactive", "inactive"),
        ("ACTIVE", "active"),
        (None, "indeterminate"),
        ("", "indeterminate"),
        ("probably gone", "indeterminate"),
        (True, "indeterminate"),
        (0, "indeterminate"),
    ],
)
def test_ac4_an_observation_that_is_not_definite_is_indeterminate(observed, expected):
    assert di.classify_worker_liveness(observed) == expected


def test_ac4_a_clearly_active_worker_stops_the_attempt():
    with pytest.raises(di.IsolationError) as exc:
        di.assert_worker_not_live("active", "release")
    assert exc.value.reason == "worker-active"


def test_ac4_a_clearly_inactive_worker_lets_recovery_proceed():
    assert di.assert_worker_not_live("inactive", "release") == "inactive"


def test_ac4_an_indeterminate_result_stops_this_attempt_as_recoverable():
    with pytest.raises(di.IsolationError) as exc:
        di.assert_worker_not_live(None, "clear")
    assert exc.value.reason == "worker-liveness-indeterminate"
    assert "recoverable" in str(exc.value).lower()


def test_ac4_release_evaluates_liveness_and_refuses_a_live_worker():
    dl = _dl()
    store = StubRefStore()
    rec = _v2(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    with pytest.raises(di.IsolationError) as exc:
        dl.release(store, feature=FEATURE, record=rec, worker_liveness="active")
    assert exc.value.reason == "worker-active"
    assert store.deleted == [], "the reservation is retained while a worker may be live"


def test_ac4_a_refused_release_writes_no_liveness_fact_anywhere():
    """The second attempt behaves exactly as the first: nothing was recorded,
    so an indeterminate answer cannot become a permanent wedge."""
    dl = _dl()
    store = StubRefStore()
    rec = _v2(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    with pytest.raises(di.IsolationError):
        dl.release(store, feature=FEATURE, record=rec, worker_liveness="indeterminate")
    durable, _oid = dl.read_reservation(store, feature=FEATURE)
    # #710 AC8: the durable record is v2; both closed field sets still hold.
    assert set(durable) <= set(dl.RESERVATION_V2_FIELDS)
    assert all(set(lane) <= set(dl.LANE_FIELDS) for lane in durable["lanes"])
    released = dl.release(store, feature=FEATURE, record=rec, worker_liveness="inactive")
    assert released["state"] == "released"
    assert store.deleted == [dl.reservation_ref(FEATURE)]


# ===========================================================================
# AC5 / CC1 — the retained safety: one atomic create, no takeover, ≤2
#             corrections per problem
# ===========================================================================


def test_cc1_acquisition_is_one_atomic_create_if_absent_write():
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_v2(dl))
    assert len(store.create_ref_calls) == 1
    assert store.cas_calls == []


def test_cc1_a_held_reservation_refuses_a_newcomer_at_any_age():
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_v2(dl))
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_v2(dl, session=SESSION_B))
    assert exc.value.reason == "held"
    assert len(store.refs) == 1


def test_cc1_an_unattributable_incumbent_is_ambiguous_never_a_guess():
    dl = _dl()
    store = StubRefStore()
    ref = dl.reservation_ref(FEATURE)
    store.refs[ref] = store.create_blob("{ not json")
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_v2(dl))
    assert exc.value.reason == "ambiguous"


def test_cc1_concurrent_acquirers_yield_exactly_one_winner():
    dl = _dl()
    store = StubRefStore()
    n = 8
    barrier = threading.Barrier(n)
    lock = threading.Lock()
    outcomes: list[str] = []

    def contend(i):
        rec = _v2(dl, session=f"{i:08d}-2222-4222-8222-222222222222")
        barrier.wait()
        try:
            outcome = dl.acquire(store, feature=FEATURE, record=rec)["outcome"]
        except dl.LockError as exc:
            outcome = exc.reason
        with lock:
            outcomes.append(outcome)

    threads = [threading.Thread(target=contend, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("acquired") == 1, outcomes
    assert len(store.refs) == 1


def test_ac5_the_correcting_edge_advances_the_durable_budget_pair():
    dl = _dl()
    rec = _record(dl)
    assert (rec["correctionProblemId"], rec["correctionAttempts"]) == (None, 0)
    rec = di.apply_reservation_transition(rec, "correcting", problem_id="p")
    assert (rec["correctionProblemId"], rec["correctionAttempts"]) == ("p", 1)
    assert rec["reviewPassed"] is False
    assert rec["reviewerAgentId"] is None


def test_ac5_a_transition_may_not_write_either_half_of_the_pair_itself():
    dl = _dl()
    for forged in ({"correctionAttempts": 0}, {"correctionProblemId": "q"}):
        with pytest.raises(di.ImplementError):
            di.apply_reservation_transition(_record(dl), "correcting", forged, problem_id="p")


def test_ac5_two_corrections_are_permitted_and_the_third_needs_the_tl_record():
    """Judged from the DURABLE pair, which is the only budget there is (K3, #798)."""
    dl = _dl()
    base = dict(_record(dl), state="active")
    assert di.assert_correction_permitted(base, problem_id="p") == 1
    one = dict(base, correctionProblemId="p", correctionAttempts=1)
    assert di.assert_correction_permitted(one, problem_id="p") == 2
    two = dict(base, correctionProblemId="p", correctionAttempts=2)
    with pytest.raises(di.IsolationError) as exc:
        di.assert_correction_permitted(two, problem_id="p")
    assert exc.value.reason == "k3-bound"
    assert di.assert_correction_permitted(two, problem_id="p", tl_record=6100000003) == 3
    # A genuinely different problem starts over: the pair is the CURRENT
    # consecutive problem, not correction history.
    assert di.assert_correction_permitted(two, problem_id="q") == 1


def test_ac5_the_pair_survives_the_real_durable_round_trip():
    dl = _dl()
    store = StubRefStore()
    acquired = dl.acquire(store, feature=FEATURE, record=_v2(dl))
    rec, oid = dl.transition(
        store,
        feature=FEATURE,
        record=acquired["record"],
        expected_oid=acquired["oid"],
        to_state="correcting",
        problem_id="p",
    )
    durable, _oid = dl.read_reservation(store, feature=FEATURE)
    lane = dl.lane_view(durable)  # #710 AC8: the pair lives on the v2 lane
    assert (lane["correctionProblemId"], lane["correctionAttempts"]) == ("p", 1)


def test_ac5_a_correction_is_not_a_legal_step_from_released():
    dl = _dl()
    rec = dict(_record(dl), state="released")
    with pytest.raises(di.ImplementError):
        di.assert_correction_permitted(rec, problem_id="p")


# ===========================================================================
# AC6 — reviewer assignment without retirement history
# ===========================================================================


def test_ac6_assign_reviewer_records_a_reviewer():
    dl = _dl()
    out = di.assign_reviewer(_record(dl), "reviewer-agent-2")
    assert out["reviewerAgentId"] == "reviewer-agent-2"


@pytest.mark.parametrize("role", ["coordinatorId", "implementationAgentId"])
def test_ac6_assign_reviewer_rejects_the_coordinator_and_the_implementer(role):
    dl = _dl()
    rec = _record(dl)
    with pytest.raises(di.IsolationError) as exc:
        di.assign_reviewer(rec, rec[role])
    assert exc.value.reason == "roles-not-distinct"


def test_ac6_a_reviewer_used_in_an_earlier_round_may_be_appointed_again():
    """NR-5, verbatim: retirement history is not retained and nothing replaces
    it. A round-3 reviewer may be a round-1 reviewer; the reviewer is
    fresh-context regardless, so the reused identity carries no reused state."""
    dl = _dl()
    rec = di.assign_reviewer(_record(dl), "reviewer-agent-2")
    rec = di.apply_reservation_transition(rec, "correcting", problem_id="p")
    assert rec["reviewerAgentId"] is None
    rec = di.apply_reservation_transition(rec, "active")
    rec = di.assign_reviewer(rec, "reviewer-agent-2")
    assert rec["reviewerAgentId"] == "reviewer-agent-2"


@pytest.mark.parametrize(
    "symbol",
    [
        "rehydrate_budget",
        "reconcile_reservations",
        "RESERVATION_RESUME_PLAN_KEYS",
        "assign_fresh_reviewer",
    ],
)
def test_ac6_the_history_reconstruction_helpers_are_deleted(symbol):
    assert not hasattr(di, symbol), f"dia_implement.{symbol} must be deleted (NR-5)"


# ===========================================================================
# CC2 — an indeterminate liveness result is never overridable by human
#       authorization
# ===========================================================================


@pytest.mark.parametrize("observed", [None, "", "unknown", "maybe", 1])
def test_cc2_explicit_human_authorization_cannot_buy_past_indeterminate(observed):
    dl = _dl()
    with pytest.raises(di.IsolationError) as exc:
        di.authorize_destructive_clear(
            _record(dl),
            human_authorization=True,
            actor="a-named-human",
            worker_liveness=observed,
        )
    assert exc.value.reason == "worker-liveness-indeterminate"


def test_cc2_authorization_cannot_buy_past_a_clearly_live_worker_either():
    dl = _dl()
    with pytest.raises(di.IsolationError) as exc:
        di.authorize_destructive_clear(
            _record(dl), human_authorization=True, actor="a-named-human", worker_liveness="active"
        )
    assert exc.value.reason == "worker-active"


def test_cc2_the_indeterminate_refusal_survives_the_durable_clear_path():
    dl = _dl()
    store = StubRefStore()
    rec = _v2(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    with pytest.raises(di.IsolationError):
        dl.clear(
            store,
            feature=FEATURE,
            record=rec,
            human_authorization=True,
            actor="a-named-human",
            worker_liveness="indeterminate",
        )
    assert store.deleted == [], "an indeterminate worker must retain the reservation"


def test_cc2_an_inactive_worker_plus_authorization_clears():
    dl = _dl()
    store = StubRefStore()
    rec = _v2(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    dl.clear(
        store,
        feature=FEATURE,
        record=rec,
        human_authorization=True,
        actor="a-named-human",
        worker_liveness="inactive",
    )
    assert store.deleted == [dl.reservation_ref(FEATURE)]


def test_cc2_an_inactive_worker_without_authorization_still_refuses():
    dl = _dl()
    with pytest.raises(di.IsolationError) as exc:
        di.authorize_destructive_clear(
            _record(dl), human_authorization=False, actor="a-human", worker_liveness="inactive"
        )
    assert exc.value.reason == "human-authorization-required"


# ===========================================================================
# CC3 — an unreadable or partial blob is RECOVERABLE, never a permanent
#       blocker
# ===========================================================================


def test_cc3_an_unparseable_blob_can_still_be_cleared_by_an_authorized_human():
    """The exact wedge NR-5 removes. A blob nobody can read used to be
    permanently un-clearable: it was read as an unconfirmed worker, and the
    unconditional precheck sat in front of authorization. The two real
    conditions — a transiently observed non-live worker and explicit human
    authorization — do not come from the blob, so they can still be met."""
    dl = _dl()
    store = StubRefStore()
    ref = dl.reservation_ref(FEATURE)
    store.refs[ref] = store.create_blob("{ this is not json at all")
    dl.clear(
        store,
        feature=FEATURE,
        record=None,
        human_authorization=True,
        actor="a-named-human",
        worker_liveness="inactive",
    )
    assert store.deleted == [ref]


def test_cc3_an_unparseable_blob_is_still_not_clearable_while_liveness_is_unknown():
    """Recoverable is not permissive: the unreadable blob is removable, but
    only once the real-world single-writer condition is established."""
    dl = _dl()
    store = StubRefStore()
    ref = dl.reservation_ref(FEATURE)
    store.refs[ref] = store.create_blob("{ this is not json at all")
    with pytest.raises(di.IsolationError) as exc:
        dl.clear(
            store,
            feature=FEATURE,
            record=None,
            human_authorization=True,
            actor="a-named-human",
            worker_liveness=None,
        )
    assert exc.value.reason == "worker-liveness-indeterminate"
    assert store.deleted == []


# ===========================================================================
# The UNCORRECTED round-0 happy path, end to end.
#
# Correction round 2. The collapsed machine had no legal edge on which a first
# round's passing review could be persisted: a reservation is born `active`,
# `reviewPassed` / `reviewedTaskRevision` are durable fields, and with
# `apply_guarded_write` deleted a transition's `updates` is their only write
# channel - but `active -> active` was refused. A clean task could therefore
# never reach `Review`, and worse, `assert_integration_permitted` passed on the
# coordinator's in-memory copy while `move_task_to_review` refused on the
# durable one, so the branch was integrated and only then found unmovable.
#
# Nothing covered this path, which is how three review rounds missed it: every
# existing test that persisted a review outcome went through `correcting`
# first, which is exactly the edge a clean task must not take.
# ===========================================================================

REVISION = "deadbeef" * 5


class StatusWritingStore(StubRefStore):
    """The transport stub plus the one Status write `move_task_to_review` makes."""

    def __init__(self):
        super().__init__()
        self.status_writes: list[tuple] = []

    def set_status(self, issue, expected_current, new_status):
        self.status_writes.append((issue, expected_current, new_status))


V = "c" * 40
REVIEW_COMMENT = 5900000001
REPOSITORY = "example-org/example-repo"


def _passing_review(task, task_key, reviewer):
    """#710 AC8 / F1: the one recording authority's inputs for a clean PASS of
    `REVISION`: the classified envelope and the task contract (#798: no VR
    facts or residual comments)."""
    body = build_marker(
        "dia-task-review",
        {
            "v": 1,
            "feature": FEATURE,
            "task": task,
            "taskKey": task_key,
            "reviewedRevision": REVISION,
            "scope": "full",
            "basis": {"priorReviewComment": None, "deltaFrom": None},
            "verdict": "PASS",
            "findings": [],
            "reexecuted": [],
            "reviewerAgentId": reviewer,
        },
    )
    contract = {"feature": FEATURE, "taskKey": task_key}
    return {
        "outcome": di.classify_task_review(body),
        "comment_id": REVIEW_COMMENT,
        "contract": contract,
    }


def test_round0_a_clean_task_persists_its_review_and_reaches_review_end_to_end():
    dl = _dl()
    store = StatusWritingStore()
    rec = _v2(dl)
    acquired = dl.acquire(store, feature=FEATURE, record=rec)
    oid = acquired["oid"]

    # The review passed. #710 AC8 / F1: the outcome is decided AND persisted by
    # the ONE recording authority (reviewCommentId) - a bare transition can no
    # longer write it.
    rec, oid = dl.record_review(
        store,
        feature=FEATURE,
        record=acquired["record"],
        expected_oid=oid,
        task=456,
        **_passing_review(456, "R2", "reviewer-agent-1"),
    )

    # It is durable, and no correction was consumed to get it there.
    durable, _oid = dl.read_reservation(store, feature=FEATURE)
    lane = dl.lane_view(durable)
    assert lane["reviewPassed"] is True
    assert lane["reviewedTaskRevision"] == REVISION
    assert lane["reviewCommentId"] == REVIEW_COMMENT
    assert lane["state"] == "active"
    assert lane["correctionAttempts"] == 0
    assert lane["reviewerAgentId"] == "reviewer-agent-1"

    # The gates read the DURABLE record and admit it.
    di.assert_review_usable(lane, current_task_revision=REVISION)
    di.assert_integration_permitted(lane, current_task_revision=REVISION)

    # And the task actually moves, through the gated path.
    dl.move_task_to_review(
        store, feature=FEATURE, task=456, record=durable, current_task_revision=REVISION
    )
    assert store.status_writes == [(456, "In Progress", "Review")]

    # Still no correction consumed, and the reservation releases normally.
    final, _oid = dl.read_reservation(store, feature=FEATURE)
    assert dl.lane_view(final)["correctionAttempts"] == 0
    released = dl.release(store, feature=FEATURE, record=final, worker_liveness="inactive")
    assert released["state"] == "released"


def test_round0_the_clean_edge_carries_no_correction_and_keeps_the_reviewer():
    """The self-step is a write, not a lifecycle event: it consumes no budget
    and retires nobody."""
    dl = _dl()
    rec = _record(dl)
    out = di.apply_reservation_transition(
        rec, "active", {"reviewPassed": True, "reviewedTaskRevision": REVISION}
    )
    assert out["state"] == "active"
    assert out["correctionAttempts"] == 0
    assert out["reviewerAgentId"] == rec["reviewerAgentId"]


def test_round0_the_clean_edge_is_still_bounded_by_the_updatable_set():
    """Permitting the self-step must not widen what a transition may write."""
    dl = _dl()
    for update in (
        {"correctionAttempts": 5},
        {"correctionProblemId": "forged"},
        {"implementationAgentId": "someone-else"},
        {"state": "released"},
        {"workerTermination": "confirmed"},
    ):
        with pytest.raises(di.ImplementError):
            di.apply_reservation_transition(_record(dl), "active", update)


def test_the_correction_path_still_invalidates_and_still_increments():
    """The other half of the contract, asserted alongside the clean path so the
    two can never drift apart: a correction is still unconditional."""
    dl = _dl()
    reviewed = di.apply_reservation_transition(
        _record(dl), "active", {"reviewPassed": True, "reviewedTaskRevision": REVISION}
    )
    corrected = di.apply_reservation_transition(reviewed, "correcting", problem_id="p")
    assert corrected["state"] == "correcting"
    assert corrected["reviewPassed"] is False
    assert corrected["reviewerAgentId"] is None
    assert corrected["correctionAttempts"] == 1
    # ...and the invalidated review cannot be relied on at any revision.
    with pytest.raises(di.ImplementError):
        di.assert_review_usable(corrected, current_task_revision=REVISION)
    with pytest.raises(di.IsolationError):
        di.assert_integration_permitted(corrected, current_task_revision=REVISION)
