"""T2 (#318) — `dia_lock`: the ONE atomic, non-expiring reservation per Feature.

`refs/dia/reservation/<feature>` is created by a single `create_ref`. GitHub's
create-ref is create-if-absent (422 on an existing ref), and that 422 is the
sole mutual-exclusion guarantee in the design: there is no check-then-create
anywhere, and the read of the existing record happens only AFTER the create has
already lost, so it can never widen a race.

Under the approved trusted-but-fallible threat model (PRD R42-R44) the
reservation is **non-expiring**. There is no TTL, heartbeat, grace period,
stale reclamation, or automatic takeover — a contending session gets exactly
`ambiguous` or `held`, or `RESUME` when its own `sessionId` matches, at ANY
age.

Maps to AC1, AC2, AC9 / matrix rows M1, M2, M3, M14.

The module under test is imported lazily (`_dl`) so that its absence is a
per-test behavioural failure rather than a collection error.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import inspect
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dia_gh  # noqa: E402
import dia_implement as di  # noqa: E402

FEATURE = 318
SESSION_A = "11111111-1111-4111-8111-111111111111"
SESSION_B = "22222222-2222-4222-8222-222222222222"


def _dl():
    """The module under test, imported lazily."""
    assert importlib.util.find_spec("dia_lock") is not None, (
        "scripts/governance/dia_lock.py does not exist — there is no atomic "
        "reservation primitive, so PRD R4/R35 are unenforced"
    )
    return importlib.import_module("dia_lock")


class StubRefStore:
    """A transport stub with GitHub's REAL create-if-absent semantics: a second
    `create_ref` on an existing ref raises `RefExistsError` (the 422), exactly
    as the service does. Nothing here consults a clock."""

    def __init__(self):
        self.refs: dict[str, str] = {}
        self.blobs: dict[str, str] = {}
        self.create_ref_calls: list[tuple[str, str]] = []
        self.read_ref_calls: list[str] = []
        self.deleted: list[str] = []
        self._n = 0
        self._mutex = threading.Lock()

    def create_blob(self, content: str) -> str:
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

    def read_ref(self, ref: str):
        self.read_ref_calls.append(ref)
        return self.refs.get(ref)

    def read_blob(self, sha: str) -> str:
        return self.blobs[sha]

    def delete_ref(self, ref: str) -> None:
        self.deleted.append(ref)
        self.refs.pop(ref, None)


def _record(dl, *, task=1, session=SESSION_A, owner="coordinator-login", acquired_at="A"):
    """A single-lane reservation in the one (strict, #798) schema."""
    return dl.build_reservation_record(
        feature=FEATURE,
        coordinator_id="coordinator-login",
        session_id=session,
        owner=owner,
        acquired_at=acquired_at,
        authorized_max_parallel_tasks=1,
        lane=dl.build_lane(
            task=task,
            task_key="T2",
            implementation_agent_id="impl-agent-1",
            reviewer_agent_id="reviewer-agent-1",
            worktree="C:/dia-wt/t2",
            task_branch="task/318-t2",
            base_revision=None,
        ),
    )


# --- AC1 / M1: one reservation per Feature, atomic acquisition ---------------


def test_m1_reservation_ref_is_one_per_feature():
    dl = _dl()
    assert dl.reservation_ref(FEATURE) == f"refs/dia/reservation/{FEATURE}"
    # Keyed per FEATURE, never per task: two tasks resolve to the same ref, so
    # a second reservation is mechanically impossible rather than conventional.
    assert dl.reservation_ref(FEATURE) == dl.reservation_ref(FEATURE)


def test_m1_first_acquire_succeeds_and_creates_exactly_one_ref():
    dl = _dl()
    store = StubRefStore()
    out = dl.acquire(store, feature=FEATURE, record=_record(dl, task=1))
    assert out["outcome"] == "acquired"
    assert list(store.refs) == [dl.reservation_ref(FEATURE)]
    assert len(store.create_ref_calls) == 1


def test_m1_second_task_cannot_hold_a_reservation_while_one_is_active():
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_record(dl, task=1, session=SESSION_A))
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_record(dl, task=2, session=SESSION_B))
    assert exc.value.reason == "held"
    # The live reservation is untouched — no takeover, no replacement.
    assert len(store.refs) == 1


def test_m1_acquisition_is_a_single_create_ref_with_no_prior_read():
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_record(dl))
    # No check-then-create: the winning path reads NO ref before creating.
    assert store.read_ref_calls == []
    assert len(store.create_ref_calls) == 1


def test_m1_losing_session_reads_the_record_only_after_losing_the_create():
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_record(dl, session=SESSION_A))
    with pytest.raises(dl.LockError):
        dl.acquire(store, feature=FEATURE, record=_record(dl, task=2, session=SESSION_B))
    # Exactly two creates were attempted and the read happened after the second.
    assert len(store.create_ref_calls) == 2
    assert store.read_ref_calls == [dl.reservation_ref(FEATURE)]


def test_m1_same_session_reacquiring_resumes_rather_than_duplicating():
    dl = _dl()
    store = StubRefStore()
    dl.acquire(store, feature=FEATURE, record=_record(dl, session=SESSION_A))
    out = dl.acquire(store, feature=FEATURE, record=_record(dl, session=SESSION_A))
    assert out["outcome"] == "resume"
    assert out["record"]["sessionId"] == SESSION_A
    assert len(store.refs) == 1


def test_m1_malformed_or_unattributable_record_is_ambiguous_never_a_guess():
    dl = _dl()
    store = StubRefStore()
    ref = dl.reservation_ref(FEATURE)
    bad = store.create_blob("{ this is not json")
    store.refs[ref] = bad
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_record(dl, session=SESSION_B))
    assert exc.value.reason == "ambiguous"


def test_m1_record_without_a_session_id_is_ambiguous_not_held():
    dl = _dl()
    store = StubRefStore()
    ref = dl.reservation_ref(FEATURE)
    store.refs[ref] = store.create_blob('{"v": 1, "feature": 318}')
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_record(dl, session=SESSION_B))
    assert exc.value.reason == "ambiguous"


def test_m1_contending_outcomes_are_exactly_ambiguous_held_or_resume():
    dl = _dl()
    assert set(dl.CONTENDING_OUTCOMES) == {"ambiguous", "held", "resume"}


def test_m1_concurrent_acquirers_yield_exactly_one_winner():
    dl = _dl()
    store = StubRefStore()
    results: list[str] = []
    barrier = threading.Barrier(8)

    def attempt(i):
        barrier.wait()
        try:
            out = dl.acquire(
                store,
                feature=FEATURE,
                # #710 AC8: a v2 lane's task is a positive issue number, so the
                # contenders are tasks 1..8 (task 0 is not attributable).
                record=_record(dl, task=i + 1, session=f"{i:08d}-0000-4000-8000-000000000000"),
            )
            results.append(out["outcome"])
        except dl.LockError as exc:
            results.append(exc.reason)

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("acquired") == 1
    assert results.count("held") == 7
    assert len(store.refs) == 1


# --- AC1 / M2: REAL boundary — a genuine create_ref 422 ----------------------


def _gh_available() -> bool:
    try:
        return (
            subprocess.run(
                ["gh", "auth", "status"], capture_output=True, text=True, timeout=30
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


def _scratch_feature() -> str:
    """A Feature identifier that CANNOT collide with a real reservation.

    Correction round 1, BLOCKING 3: the first version of this test contended
    against `FEATURE = 318` — the live Feature under implementation. No
    reservation ref existed, so `acquire` would have SUCCEEDED rather than
    raising, the assertion would have failed, and the run would have left a
    genuine `refs/dia/reservation/318` behind that the `finally` never removed.
    Under AC2/AC9 that ref is non-expiring with no takeover path and is
    clearable only by human destructive authorization after confirmed worker
    termination — it would have deadlocked the Feature this test exists to
    protect. The scratch id makes the collision impossible."""
    return f"t2-scratch-{uuid.uuid4().hex}"


def _delete_quietly(client, ref) -> None:
    try:
        client.delete_ref(ref)
    except dia_gh.DiaGhError:
        pass


def test_m2_real_create_ref_second_contending_create_returns_422():
    """M2 — the REAL boundary. `dia_lock`'s entire mutual-exclusion guarantee is
    GitHub's create-if-absent behaviour, so it must be exercised against the
    real service at least once rather than only against a stub.

    This test WRITES refs to the repository, so it is opt-in: it runs only when
    `DIA_LOCK_REAL_BOUNDARY=1` is set AND `gh` is authenticated. It is never
    faked — when it cannot run it SKIPS with a visible reason.

    It is self-contained and self-cleaning: it seeds the contention itself by
    acquiring first, uses a scratch Feature id that cannot collide with any
    real reservation, and removes EVERY ref it created — the scratch ref and
    the scratch reservation ref — in `finally`, tolerating already-absent refs.
    """
    if os.environ.get("DIA_LOCK_REAL_BOUNDARY") != "1":
        pytest.skip(  # placeholder-ok: conditional skip
            "M2 real-boundary create_ref test not run: it writes scratch refs to the "
            "real repository. Set DIA_LOCK_REAL_BOUNDARY=1 to opt in."
        )
    if not _gh_available():
        pytest.skip(  # placeholder-ok: conditional skip
            "M2 real-boundary create_ref test not run: `gh` is not authenticated."
        )
    dl = _dl()
    client = dia_gh.DiaGh.from_config()
    scratch_feature = _scratch_feature()
    ref = f"refs/dia/scratch/t2-{uuid.uuid4().hex}"
    reservation = dl.reservation_ref(scratch_feature)
    blob = client.create_blob('{"scratch": true}')
    try:
        # 1. The raw primitive: a second create on an existing ref is a 422.
        client.create_ref(ref, blob)
        with pytest.raises(dia_gh.RefExistsError):
            client.create_ref(ref, blob)
        assert client.read_ref(ref) == blob

        # 2. The lock's own contention path over the same real transport. The
        #    test SEEDS the contention rather than assuming a pre-existing
        #    reservation, so the second acquire genuinely contends.
        first = dl.acquire(
            client,
            feature=scratch_feature,
            record=_record(dl, session=SESSION_A),
        )
        assert first["outcome"] == "acquired"
        with pytest.raises(dl.LockError) as exc:
            dl.acquire(client, feature=scratch_feature, record=_record(dl, session=SESSION_B))
        assert exc.value.reason == "held"
        # 3. The same session re-entering resumes instead of duplicating.
        assert (
            dl.acquire(client, feature=scratch_feature, record=_record(dl, session=SESSION_A))[
                "outcome"
            ]
            == "resume"
        )
    finally:
        # EVERY ref this test created, including the scratch reservation.
        _delete_quietly(client, ref)
        _delete_quietly(client, reservation)


def test_m2_the_real_boundary_test_never_touches_a_live_feature_reservation():
    """Correction round 1, BLOCKING 3 — a static guard on the guard.

    The real-boundary test is opt-in and therefore normally unrun, so a
    regression in it would be invisible until the day someone opts in and
    poisons the repository. This test always runs: it reads the boundary
    test's source and asserts it can only ever act on a scratch Feature id and
    that it deletes the reservation ref it creates.

    T3 / D12 — the first version of THIS guard asserted `"feature=FEATURE" not
    in body`, a literal that appears nowhere in the boundary test and would not
    appear in most ways of reintroducing the defect (`feature = FEATURE` with
    spaces, `feature=318`, a helper that closes over `FEATURE`). It was
    effectively vacuous. It is re-anchored on the real invariant: every
    `feature=` argument inside the boundary test must resolve to the scratch
    identifier, never to a live Feature number by any spelling.
    """
    src = Path(__file__).read_text(encoding="utf-8")
    body = _boundary_test_source(src)
    offenders = _live_feature_arguments(body)
    assert not offenders, (
        f"the real-boundary test passes {offenders} as a Feature id — it must never contend "
        "against a live Feature. A stray reservation ref there is non-expiring and would "
        "deadlock the Feature this test exists to protect."
    )
    assert "scratch_feature" in body
    assert (
        "_delete_quietly(client, reservation)" in body
    ), "the real-boundary test must delete the reservation ref it creates"


def _boundary_test_source(src: str) -> str:
    start = src.index("def test_m2_real_create_ref_second_contending_create_returns_422")
    end = src.index("def test_m2_the_real_boundary_test_never_touches_a_live_feature_reservation")
    return src[start:end]


def _live_feature_arguments(body: str) -> list:
    """Every `feature=`/`feature_number=` argument in `body` that is not the
    scratch identifier — reported by AST, so whitespace and formatting cannot
    hide one, and an integer literal is caught as readily as a name."""
    tree = ast.parse(body)
    offenders = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg not in ("feature", "feature_number"):
                continue
            value = kw.value
            if isinstance(value, ast.Name) and value.id == "scratch_feature":
                continue
            offenders.append(ast.unparse(value))
    return offenders


def test_m2_the_live_feature_guard_is_not_vacuous():
    """T3 / D12 — the guard must actually reject a boundary test that contends
    against a live Feature, by every spelling the old literal check missed."""
    for offending in (
        "dl.acquire(client, feature=FEATURE, record=r)",
        "dl.acquire(client, feature = FEATURE, record=r)",
        "dl.acquire(client, feature=318, record=r)",
        "dl.acquire(client, feature=live_feature, record=r)",
    ):
        assert _live_feature_arguments(offending), f"guard missed {offending!r}"
    assert _live_feature_arguments("dl.acquire(client, feature=scratch_feature, record=r)") == []


# --- AC2 / M3: refused at ANY age; outcome independent of elapsed time -------


@pytest.mark.parametrize(
    "acquired_at",
    [
        "1970-01-01T00:00:00Z",
        "2020-01-01T00:00:00Z",
        "2026-07-21T00:00:00Z",
        "2999-12-31T23:59:59Z",
        "",
    ],
)
def test_m3_held_reservation_is_refused_at_any_age(acquired_at):
    dl = _dl()
    store = StubRefStore()
    dl.acquire(
        store, feature=FEATURE, record=_record(dl, session=SESSION_A, acquired_at=acquired_at)
    )
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_record(dl, task=2, session=SESSION_B))
    assert exc.value.reason == "held"


def test_m3_outcome_is_identical_for_the_oldest_and_newest_reservation():
    dl = _dl()
    reasons = set()
    for stamp in ("1970-01-01T00:00:00Z", "2999-12-31T23:59:59Z"):
        store = StubRefStore()
        dl.acquire(store, feature=FEATURE, record=_record(dl, acquired_at=stamp))
        with pytest.raises(dl.LockError) as exc:
            dl.acquire(store, feature=FEATURE, record=_record(dl, task=2, session=SESSION_B))
        reasons.add(exc.value.reason)
    assert reasons == {"held"}


def test_m3_acquired_at_is_recorded_but_never_influences_the_decision():
    dl = _dl()
    rec = _record(dl, acquired_at="2020-01-01T00:00:00Z")
    assert rec["acquiredAt"] == "2020-01-01T00:00:00Z"
    # Ownership is explicit and durable (R37) but purely informational.
    assert rec["owner"] == "coordinator-login"
    assert rec["sessionId"] == SESSION_A


# --- Reservation schema: cannot EXPRESS expiry / renewal / authorship --------


def test_reservation_schema_cannot_express_expiry_or_cryptographic_authorship():
    dl = _dl()
    for banned in (
        "expiresAt",
        "renewedAt",
        "reclaimedFrom",
        "prevOid",
        "sessionIdHash",
        "signature",
        "ttlSeconds",
        "heartbeatAt",
        "graceUntil",
    ):
        assert banned not in dl.RESERVATION_V2_FIELDS, f"{banned} must not be a record field"
        assert banned not in dl.LANE_FIELDS, f"{banned} must not be a lane field"
        rec = _record(dl)
        rec[banned] = "x"
        with pytest.raises(dl.LockError) as exc:
            dl.validate_reservation_record(rec)
        assert exc.value.reason == "ambiguous"
        lane_rec = _record(dl)
        lane_rec["lanes"][0][banned] = "x"
        with pytest.raises(dl.LockError) as exc:
            dl.validate_reservation_record(lane_rec)
        assert exc.value.reason == "ambiguous"


def test_reservation_record_carries_the_prd_r23_fields():
    dl = _dl()
    rec = _record(dl)
    view = dl.lane_view(rec)
    for field in (
        "feature",
        "task",
        "taskKey",
        "coordinatorId",
        "implementationAgentId",
        "reviewerAgentId",
        "sessionId",
        "owner",
        "acquiredAt",
        "worktree",
        "taskBranch",
        "state",
        "correctionAttempts",
    ):
        assert field in view, f"reservation record is missing PRD R23 field {field!r}"
    assert rec["v"] == dl.RESERVATION_SCHEMA_VERSION
    assert set(rec) == set(dl.RESERVATION_V2_FIELDS)
    assert set(rec["lanes"][0]) == set(dl.LANE_FIELDS)


def test_reservation_record_round_trips_through_the_ref_blob():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    oid = store.read_ref(dl.reservation_ref(FEATURE))
    restored = dl.parse_reservation_blob(store.read_blob(oid))
    assert restored == rec
    assert dl.parse_reservation_blob(dl.serialize_reservation(restored)) == restored
    assert dl.lane_view(restored)["task"] == dl.lane_view(rec)["task"]


# --- NR-5 / M14: liveness is transient, and no answer is ever written down ---
#
# This block used to drive `workerTermination`: a RECORD FIELD written
# `unconfirmed` at acquisition and checked unconditionally before authorization,
# so an inability to RECORD termination blocked release, clearing and
# replacement forever. #443 / NR-5 deletes it. The safety it carried - never
# release or clear while a second writer might be live - is unchanged; it is now
# established at the moment it is needed and then discarded.


def test_m14_a_live_worker_blocks_release_and_retains_the_reservation():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    with pytest.raises(di.IsolationError) as exc:
        dl.release(store, feature=FEATURE, record=rec, worker_liveness="active")
    assert exc.value.reason == "worker-active"
    # RETAINED: the ref still exists and was never deleted.
    assert dl.reservation_ref(FEATURE) in store.refs
    assert store.deleted == []


def test_m14_an_indeterminate_observation_blocks_release_recoverably():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    with pytest.raises(di.IsolationError) as exc:
        dl.release(store, feature=FEATURE, record=rec, worker_liveness=None)
    assert exc.value.reason == "worker-liveness-indeterminate"
    assert dl.reservation_ref(FEATURE) in store.refs
    # Nothing was written, so the next attempt is not prejudiced by this one.
    durable, _oid = dl.read_reservation(store, feature=FEATURE)
    # #710 AC8: the durable record is v2; both closed field sets still hold.
    assert set(durable) <= set(dl.RESERVATION_V2_FIELDS)
    assert all(set(lane) <= set(dl.LANE_FIELDS) for lane in durable["lanes"])
    dl.release(store, feature=FEATURE, record=rec, worker_liveness="inactive")
    assert dl.reservation_ref(FEATURE) not in store.refs


def test_m14_clearing_requires_both_authorization_and_an_inactive_worker():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    # Authorization ALONE can never override a live worker.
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


def test_m14_an_inactive_worker_without_authorization_still_refuses():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    with pytest.raises(di.IsolationError) as exc:
        dl.clear(
            store,
            feature=FEATURE,
            record=rec,
            human_authorization=False,
            actor="example-po",
            worker_liveness="inactive",
        )
    assert exc.value.reason == "human-authorization-required"
    assert dl.reservation_ref(FEATURE) in store.refs


def test_m14_clearing_succeeds_only_with_both_and_records_nothing():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    out = dl.clear(
        store,
        feature=FEATURE,
        record=rec,
        human_authorization=True,
        actor="example-po",
        worker_liveness="inactive",
    )
    # No `clearedBy` / `clearedAt`: the schema no longer has them, and nothing
    # persisted replaces them.
    # #710 AC8: the cleared record is v2; both closed field sets still hold.
    assert set(out) <= set(dl.RESERVATION_V2_FIELDS)
    assert all(set(lane) <= set(dl.LANE_FIELDS) for lane in out["lanes"])
    assert dl.reservation_ref(FEATURE) not in store.refs


def test_m14_release_succeeds_once_the_worker_is_observed_inactive():
    dl = _dl()
    store = StubRefStore()
    rec = _record(dl)
    dl.acquire(store, feature=FEATURE, record=rec)
    dl.release(store, feature=FEATURE, record=rec, worker_liveness="inactive")
    assert dl.reservation_ref(FEATURE) not in store.refs


# ---------------------------------------------------------------------------
# Correction round 1, BLOCKING 2 — no unguarded reservation-clearing path.
#
# `purge()` deleted the reservation ref with no termination check and no human
# authorization, contradicting AC9 outright. Its docstring said it must never be
# reachable from the workflow, but nothing enforced that: it was public,
# uncalled, and unasserted, and neither the M4 nor the M13 token scan could see
# it. These tests enumerate the module rather than naming one function, so a
# future unguarded deleter fails too.
# ---------------------------------------------------------------------------


def _functions_calling(source: str, target: str) -> set:
    """Every top-level definition that REACHES ``target``, by any spelling.

    T3 / D9 — the T2 version of this guard was defeatable three ways, each of
    which would have hidden an unguarded reservation delete:

    * it iterated ``tree.body`` only, so a **method** on a class or a **nested**
      helper defined inside another function was never inspected;
    * it matched only ``ast.Call`` nodes, so **aliasing** the bound method
      (``deleter = client.delete_ref`` then ``deleter(ref)``) was invisible;
    * a nested definition's finding was attributed to nothing at all.

    This version walks every definition at any nesting depth, attributes each
    finding to its ENCLOSING TOP-LEVEL definition, and counts an attribute or
    name REFERENCE — not merely a call — so taking a reference to the deleter
    is reported exactly like calling it.
    """
    tree = ast.parse(source)
    out = set()

    def _reaches(node) -> bool:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Attribute) and sub.attr == target:
                return True
            if isinstance(sub, ast.Name) and sub.id == target:
                return True
        return False

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _reaches(node):
                out.add(node.name)
        elif isinstance(node, ast.ClassDef):
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and _reaches(member):
                    out.add(f"{node.name}.{member.name}")
    return out


def test_d9_the_reach_guard_sees_aliases_methods_and_nested_definitions():
    """T3 / D9 — non-vacuity of the strengthening. Each probe below was
    INVISIBLE to the T2 guard; each must be visible now."""
    aliased = "def sneaky(client, ref):\n    deleter = client.delete_ref\n    deleter(ref)\n"
    nested = (
        "def outer(client, ref):\n"
        "    def inner():\n"
        "        client.delete_ref(ref)\n"
        "    inner()\n"
    )
    method = "class Helper:\n    def wipe(self, client, ref):\n        client.delete_ref(ref)\n"
    assert _functions_calling(aliased, "delete_ref") == {"sneaky"}
    assert _functions_calling(nested, "delete_ref") == {"outer"}
    assert _functions_calling(method, "delete_ref") == {"Helper.wipe"}
    # And the guard still reports nothing when nothing reaches the deleter.
    assert _functions_calling("def harmless():\n    return 1\n", "delete_ref") == set()


def _lock_source() -> str:
    return (Path(__file__).resolve().parents[1] / "dia_lock.py").read_text(encoding="utf-8")


def test_b2_every_ref_deleting_function_goes_through_the_liveness_gate():
    """Every function capable of deleting the reservation ref must first
    establish, transiently, that no worker is live - `release` directly, and
    `clear` through `authorize_destructive_clear`, which additionally requires
    explicit human authorization."""
    src = _lock_source()
    deleters = _functions_calling(src, "delete_ref")
    assert deleters, "expected at least one ref-deleting function to inspect"
    guarded = _functions_calling(src, "assert_worker_not_live") | _functions_calling(
        src, "authorize_destructive_clear"
    )
    unguarded = sorted(deleters - guarded)
    assert (
        not unguarded
    ), f"{unguarded} delete the reservation ref without establishing that no worker is live"


def test_b2_the_ref_deleting_surface_is_exactly_release_and_clear():
    assert _functions_calling(_lock_source(), "delete_ref") == {"release", "clear"}


def test_b2_no_public_callable_deletes_a_reservation_while_a_worker_may_be_live():
    """Behavioural enumeration: drive EVERY function that is CAPABLE of
    deleting the reservation ref (derived from the source, not hand-listed)
    with an INDETERMINATE liveness observation - the weakest refusal there is,
    and the one a human authorization must not be able to buy past - and assert
    none of them removes it."""
    dl = _dl()
    rec = _record(dl)
    ref = dl.reservation_ref(FEATURE)
    exercised = []
    for name in sorted(_functions_calling(_lock_source(), "delete_ref")):
        fn = getattr(dl, name, None)
        assert inspect.isfunction(fn), f"{name} is not a callable in dia_lock"
        params = inspect.signature(fn).parameters
        assert "client" in params and "worker_liveness" in params, (
            f"{name} deletes a reservation ref but takes no liveness observation, so it cannot "
            "be gated on the absence of a live worker"
        )
        store = StubRefStore()
        dl.acquire(store, feature=FEATURE, record=rec)
        kwargs = {"feature": FEATURE, "record": rec, "worker_liveness": "who knows"}
        if "human_authorization" in params:
            kwargs.update(human_authorization=True, actor="example-po")
        with pytest.raises(di.IsolationError) as exc:
            fn(store, **kwargs)
        assert exc.value.reason == "worker-liveness-indeterminate", name
        assert ref in store.refs, f"{name} removed the reservation with liveness unresolved"
        exercised.append(name)
    assert set(exercised) == {"clear", "release"}, f"unexpected clearing surface: {exercised}"


def test_b2_no_unauthorized_purge_helper_is_exposed():
    dl = _dl()
    assert not hasattr(
        dl, "purge"
    ), "an unguarded `purge` bypasses the AC9 conjunctive requirement entirely"


# ---------------------------------------------------------------------------
# Correction round 1, item 7 — `matching_refs` must have a real producer, or
# not exist. It is wired here: `active_reservation_count` is what feeds
# `assert_isolation_preflight`'s `active_reservation_count` capability.
# ---------------------------------------------------------------------------


class _MatchingRefsClient:
    def __init__(self, refs):
        self._refs = refs
        self.calls = []

    def matching_refs(self, prefix):
        self.calls.append(prefix)
        return [{"ref": r, "oid": "a" * 40} for r in self._refs if r.startswith(prefix)]


def test_item7_active_reservation_count_is_produced_from_matching_refs():
    dl = _dl()
    client = _MatchingRefsClient([])
    assert dl.active_reservation_count(client, FEATURE) == 0
    assert client.calls == [dl.RESERVATION_REF_PREFIX]

    held = _MatchingRefsClient([dl.reservation_ref(FEATURE)])
    assert dl.active_reservation_count(held, FEATURE) == 1


def test_item7_reservations_for_other_features_are_not_counted():
    dl = _dl()
    client = _MatchingRefsClient(
        [dl.reservation_ref(999), dl.reservation_ref(1000), dl.reservation_ref(FEATURE)]
    )
    assert dl.active_reservation_count(client, FEATURE) == 1


def test_item7_the_count_feeds_the_preflight_capability():
    dl = _dl()
    client = _MatchingRefsClient([dl.reservation_ref(FEATURE)])
    caps = {
        "subagent_capability": True,
        "worktree_created": True,
        "agent_identities_recorded": True,
        "active_reservation_count": dl.active_reservation_count(client, FEATURE),
        "roles_distinct": True,
        "fresh_reviewer_available": True,
        "evidence_reconstructed": True,
    }
    di.assert_isolation_preflight(caps)  # must not raise
    empty = _MatchingRefsClient([])
    caps["active_reservation_count"] = dl.active_reservation_count(empty, FEATURE)
    with pytest.raises(di.IsolationError) as exc:
        di.assert_isolation_preflight(caps)
    assert exc.value.reason == "no-active-reservation"
