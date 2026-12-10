"""dia_lock.py — the ONE atomic, non-expiring reservation per Feature
(Feature #318 / T2, PRD R4, R35-R41).

**The primitive.** `refs/dia/reservation/<feature>` is created by a single
`dia_gh.create_ref`. GitHub's create-ref is create-if-absent: creating a ref
that already exists returns HTTP 422, server-side and atomically. That 422 is
the whole of the mutual-exclusion guarantee. There is **no check-then-create
anywhere** — the record behind an existing ref is read only *after* a create
has already lost, so the read can never widen a race. Two concurrent acquirers
both call `create_ref`; exactly one is told it won.

**One ref per FEATURE, not per task.** That is the mechanical form of R4: a
second task cannot be reserved, because it would need the same ref. Keying per
task would have allowed two simultaneous reservations and satisfied R4 only by
convention.

**Nothing expires.** Under the approved trusted-but-fallible threat model (PRD
R42-R44) the reservation is held until the coordinator releases it. There is no
lease term, no renewal, no grace period, no reclamation of an abandoned holder,
and no automatic takeover at any age. A contending session gets exactly one of
two outcomes, `ambiguous` or `held`, and neither yields the lock; a session
whose own `sessionId` matches the record resumes. `sessionId` is compared for
*identification*, not authorization: a same-credential process could forge it,
and defending against that is an explicit non-goal (R43), not an oversight.

**No clock lives here.** The `acquiredAt` audit stamp is injected by the
caller from `dia_gh.utc_now_iso`. A governance test scans this module's
executable tokens for any time reference, so no decision can ever come to
depend on elapsed time.

**Recovery is human, and never permanently blocked (#443, NR-5).** Clearing a
reservation requires explicit human destructive authorization AND a worker
observed, at that moment, to be clearly inactive. Liveness is established
TRANSIENTLY every time it is needed and is never written into the record: an
indeterminate answer stops the current attempt and nothing else, so the next
attempt may establish the fact and proceed. Authorization never overrides an
indeterminate answer - that would be authorising past an unresolved possibility
that a second writer is live - but nor can an unreadable record make a
reservation permanently un-clearable, because the two conditions do not come
from the record.
"""

from __future__ import annotations

import json
import subprocess
import threading
import uuid

import dia_config
import dia_definition as _dd
import dia_gh
import dia_implement as _di

RESERVATION_REF_PREFIX = "refs/dia/reservation/"

#: The one schema every write produces and every read accepts (#710 B1, DD6;
#: strict since #798: no v1 read bridge, and no r4 lane field is read).
RESERVATION_SCHEMA_VERSION = 2

# The two outcomes available to a contending session, plus the self-resume
# case. Notably absent: anything that would hand the lock to a newcomer.
CONTENDING_OUTCOMES = ("ambiguous", "held", "resume")


# ---------------------------------------------------------------------------
# #710 B1 — the v2 record (inv#74 governed edit; lane fields narrowed by #798).
#
# The record identity and a `lanes` list, with the concurrency limits and the
# integration queue. Both field sets are closed allow-lists: the record can
# express no expiry, renewal, reclamation or authorship claim. #798 removed the
# lane fields of the retired mechanisms (`waitReason`, `claim`,
# `provenAgainst`, `redRequirement`, `phase`, `redRevision`, `redMode`); a
# record carrying any of them, or a v1 record, is refused as `ambiguous` and is
# never reinterpreted or rewritten.
# ---------------------------------------------------------------------------

RESERVATION_V2_FIELDS = (
    "v",
    "feature",
    "coordinatorId",
    "sessionId",
    "owner",
    "acquiredAt",
    "authorizedMaxParallelTasks",
    "maxParallelTasks",
    "integrationQueue",
    "lanes",
)

LANE_FIELDS = (
    "task",
    "taskKey",
    "implementationAgentId",
    "reviewerAgentId",
    "worktree",
    "taskBranch",
    "state",
    "baseRevision",
    "correctionProblemId",
    "correctionAttempts",
    "reviewedTaskRevision",
    "reviewPassed",
    "reviewCommentId",
)

# The lifecycle, defined once in the pure decisions module and re-exported here
# so the two cannot drift: `active -> correcting -> active -> released`.
RESERVATION_STATES = _di.RESERVATION_STATES

#: Lane states, defined once in the pure module.
LANE_STATES = _di.LANE_STATES

#: The flat projection of one lane (record identity plus lane fields) the
#: pure gates read.
lane_view = _di.lane_view


class LockError(RuntimeError):
    """A reservation operation failed closed. `.reason` is machine-readable so
    a caller can distinguish `held` (someone else legitimately holds it) from
    `ambiguous` (the record cannot be attributed and must never be guessed at)
    from a blocked destructive action."""

    def __init__(self, reason: str, message: str | None = None):
        self.reason = reason
        super().__init__(message or reason)


def reservation_ref(feature) -> str:
    """The single ref for a Feature. Per FEATURE, never per task."""
    return f"{RESERVATION_REF_PREFIX}{feature}"


def new_session_id() -> str:
    """A fresh identifier for one coordinator process — for identification and
    audit only, never a security control."""
    return str(uuid.uuid4())


def validate_reservation_record(record: dict) -> dict:
    """Fail closed (`LockError("ambiguous")`) on anything that cannot be
    attributed with confidence: a non-dict, any schema version but the current
    one (a v1 record included), a field outside the closed allow-lists (an r4
    lane field included), a missing required field, or a blank
    `sessionId`/`owner`. Every record-wide invariant is checked atomically
    (:func:`_validate_v2`). Returns the record it was given; it never
    reinterprets or rewrites it.

    Ambiguity is NEVER resolved by guessing, by recency, or by preferring the
    current session.
    """
    if not isinstance(record, dict):
        raise LockError("ambiguous", "reservation record is not an object")
    version = record.get("v")
    if isinstance(version, bool) or version != RESERVATION_SCHEMA_VERSION:
        raise LockError("ambiguous", f"unknown reservation schema version {version!r}")
    return _validate_v2(record)


def _ambiguous(detail: str):
    raise LockError("ambiguous", f"reservation v2 record: {detail}")


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _hex40(value) -> bool:
    return isinstance(value, str) and len(value) == 40 and set(value) <= set("0123456789abcdef")


def _validate_lane(lane) -> None:
    if not isinstance(lane, dict):
        _ambiguous(f"a lane must be an object, got {lane!r}")
    if set(lane) != set(LANE_FIELDS):
        _ambiguous(
            f"a lane's fields must be exactly the closed lane schema - missing "
            f"{sorted(set(LANE_FIELDS) - set(lane))}, foreign {sorted(set(lane) - set(LANE_FIELDS))}"
        )
    task = lane["task"]
    if not _positive_int(task):
        _ambiguous(f"lane task {task!r} is not an issue number")
    for key in ("taskKey", "implementationAgentId", "worktree", "taskBranch"):
        if not _text(lane[key]):
            _ambiguous(f"lane {task} has an unusable {key}={lane[key]!r}")
    if lane["reviewerAgentId"] is not None and not _text(lane["reviewerAgentId"]):
        _ambiguous(f"lane {task} reviewerAgentId={lane['reviewerAgentId']!r}")
    if lane["state"] not in _di.LANE_STATES:
        _ambiguous(f"lane {task} state {lane['state']!r} is not a lane state")
    if lane["baseRevision"] is not None and not _hex40(lane["baseRevision"]):
        _ambiguous(f"lane {task} baseRevision {lane['baseRevision']!r} is not 40-hex")
    if lane["correctionProblemId"] is not None and not _text(lane["correctionProblemId"]):
        _ambiguous(f"lane {task} correctionProblemId is unusable")
    attempts = lane["correctionAttempts"]
    if not isinstance(attempts, int) or isinstance(attempts, bool) or attempts < 0:
        _ambiguous(f"lane {task} correctionAttempts={attempts!r}")
    if lane["reviewedTaskRevision"] is not None and not _text(lane["reviewedTaskRevision"]):
        _ambiguous(f"lane {task} reviewedTaskRevision is unusable")
    if not isinstance(lane["reviewPassed"], bool):
        _ambiguous(f"lane {task} reviewPassed must be a boolean")
    if lane["reviewCommentId"] is not None and not _positive_int(lane["reviewCommentId"]):
        _ambiguous(f"lane {task} reviewCommentId must be a comment id or null")


def _validate_v2(record: dict) -> dict:
    """Every record-wide invariant of B1, checked atomically:

    * the closed record and lane field sets, every field required;
    * an attributable identity (`coordinatorId`, `sessionId`, `owner`);
    * ``1 <= maxParallelTasks <= authorizedMaxParallelTasks <= 3``;
    * ``1 <= len(lanes) <= authorizedMaxParallelTasks`` (a lowered limit may
      leave more lanes than ``maxParallelTasks``, because there is no
      preemption);
    * `task`, `taskKey`, `worktree` and `taskBranch` unique across lanes;
    * `integrationQueue` a duplicate-free subset of the `active` lanes."""
    if set(record) != set(RESERVATION_V2_FIELDS):
        _ambiguous(
            f"fields must be exactly {list(RESERVATION_V2_FIELDS)} - missing "
            f"{sorted(set(RESERVATION_V2_FIELDS) - set(record))}, foreign "
            f"{sorted(set(record) - set(RESERVATION_V2_FIELDS))}"
        )
    for key in ("coordinatorId", "sessionId", "owner"):
        if not _text(record[key]):
            _ambiguous(f"unusable {key}={record[key]!r}")
    if record["acquiredAt"] is not None and not isinstance(record["acquiredAt"], str):
        _ambiguous("acquiredAt is an audit string or null")
    authorized, maximum = record["authorizedMaxParallelTasks"], record["maxParallelTasks"]
    if not (
        _positive_int(authorized)
        and _positive_int(maximum)
        and maximum <= authorized <= _di.MAX_PARALLEL_TASKS_CEILING
    ):
        _ambiguous(
            f"limits must satisfy 1 <= maxParallelTasks ({maximum!r}) <= "
            f"authorizedMaxParallelTasks ({authorized!r}) <= {_di.MAX_PARALLEL_TASKS_CEILING}"
        )
    lanes = record["lanes"]
    if not isinstance(lanes, list) or not lanes:
        _ambiguous("a reservation holds at least one lane; removing the last lane is release")
    if len(lanes) > _di.effective_authorized_limit(record):
        _ambiguous(
            f"{len(lanes)} lanes exceed the authorised limit "
            f"{_di.effective_authorized_limit(record)}"
        )
    for lane in lanes:
        _validate_lane(lane)
    for key in ("task", "taskKey", "worktree", "taskBranch"):
        values = [lane[key] for lane in lanes]
        if len(set(values)) != len(values):
            _ambiguous(f"lane {key} values are not unique: {values}")
    queue = record["integrationQueue"]
    active = {lane["task"] for lane in lanes if lane["state"] == "active"}
    if (
        not isinstance(queue, list)
        or not all(_positive_int(t) and t in active for t in queue)
        or len(set(queue)) != len(queue)
    ):
        _ambiguous(f"integrationQueue {queue!r} is not a duplicate-free subset of active lanes")
    return record


def build_lane(
    *,
    task,
    task_key,
    implementation_agent_id,
    worktree,
    task_branch,
    base_revision,
    reviewer_agent_id=None,
) -> dict:
    """One new v2 lane, `active`, anchored at `base_revision`, unreviewed."""
    return {
        "task": task,
        "taskKey": task_key,
        "implementationAgentId": implementation_agent_id,
        "reviewerAgentId": reviewer_agent_id,
        "worktree": worktree,
        "taskBranch": task_branch,
        "state": "active",
        "baseRevision": base_revision,
        "correctionProblemId": None,
        "correctionAttempts": 0,
        "reviewedTaskRevision": None,
        "reviewPassed": False,
        "reviewCommentId": None,
    }


def build_reservation_record(
    *,
    feature,
    coordinator_id,
    session_id,
    owner,
    acquired_at,
    authorized_max_parallel_tasks,
    lane,
) -> dict:
    """A schema-valid v2 record holding its FIRST lane, which is what
    `acquire` creates. `maxParallelTasks` starts equal to the authorised limit
    (:func:`read_authorized_limit`) and can only be lowered."""
    record = {
        "v": RESERVATION_SCHEMA_VERSION,
        "feature": feature,
        "coordinatorId": coordinator_id,
        "sessionId": session_id,
        "owner": owner,
        "acquiredAt": acquired_at,
        "authorizedMaxParallelTasks": authorized_max_parallel_tasks,
        "maxParallelTasks": authorized_max_parallel_tasks,
        "integrationQueue": [],
        "lanes": [lane],
    }
    return validate_reservation_record(record)


def serialize_reservation(record: dict) -> str:
    """Every write is a validated v2 record."""
    return json.dumps(validate_reservation_record(record), sort_keys=True, indent=2)


def parse_reservation_blob(text: str) -> dict:
    """The durable record, validated by the strict schema: a v1 blob or an
    r4-shaped one is refused as `ambiguous`, never reinterpreted."""
    try:
        loaded = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise LockError("ambiguous", f"reservation blob is not valid JSON: {exc}") from exc
    return validate_reservation_record(loaded)


def acquire(client, *, feature, record: dict) -> dict:
    """Acquire the Feature's single reservation.

    The algorithm is exactly:

    1. write the record as a blob;
    2. **one** `create_ref` — atomic, create-if-absent;
    3. only on 422, read the incumbent record and decide.

    Step 3 contains no expiry test, no staleness test and no takeover branch.
    Losing the create is terminal for the loser. Returns
    ``{"outcome": "acquired"|"resume", "record": ..., "ref": ...}``; raises
    `LockError("held")` or `LockError("ambiguous")` otherwise.

    **This is the one durable writer that does not reconcile against a durable
    record, and that is correct**: it is the CREATE, so there is nothing to
    reconcile against, and create-if-absent is exactly what stops it
    overwriting an existing reservation. A caller re-acquiring while the ref
    exists loses the create and receives the INCUMBENT record on the resume
    path, so it cannot shrink a guarded field either.

    **Stated bound.** A reservation does not survive its own deliberate END.
    `release` and `clear` delete the ref, and a subsequent `acquire` starts a
    new reservation. That is by design: the reservation is per task-execution
    and both exits are gated.

    #710 B1: this creates the FIRST lane. What is written is a v2 record
    holding exactly one lane; every later lane is a compare-and-swap
    :func:`add_lane`. The lane must be born unreviewed
    (`dia_implement.assert_lane_born_unreviewed`, F1): a request carrying a
    review outcome is refused before anything is written.
    """
    first = validate_reservation_record(record)
    for lane in first["lanes"]:
        # F1: the lane this CREATE writes is born unreviewed. A resume below
        # returns the incumbent instead.
        _di.assert_lane_born_unreviewed(lane)
    if len(first["lanes"]) != 1:
        raise LockError(
            "ambiguous",
            f"acquire creates the first lane only, but the record holds {len(first['lanes'])} "
            "lanes; later lanes are added by compare-and-swap",
        )
    ref = reservation_ref(feature)
    blob = client.create_blob(serialize_reservation(first))
    try:
        client.create_ref(ref, blob)
    except dia_gh.RefExistsError as lost:
        # We lost. Read the incumbent ONLY now — after the create already
        # failed — so this read cannot widen any race.
        oid = client.read_ref(ref)
        if oid is None:
            raise LockError(
                "ambiguous",
                f"{ref} reported as already existing but could not be read back — refusing to "
                "guess at ownership",
            ) from lost
        incumbent = parse_reservation_blob(client.read_blob(oid))
        if incumbent.get("sessionId") == record.get("sessionId"):
            return {"outcome": "resume", "record": incumbent, "ref": ref, "oid": oid}
        raise LockError(
            "held",
            f"{ref} is held by {incumbent.get('owner')!r} (session "
            f"{incumbent.get('sessionId')!r}, lanes {[ln['task'] for ln in incumbent['lanes']]}). "
            "A held "
            "reservation is refused at any age: it ends only when its holder releases it, or "
            "when a human destructively clears it with the worker observed inactive.",
        ) from lost
    return {"outcome": "acquired", "record": first, "ref": ref, "oid": blob}


def read_reservation(client, *, feature):
    """The Feature's durable reservation as ``(record, oid)``, or
    ``(None, None)`` when no reservation ref exists.

    This is the DURABLE authority. Any decision that could remove or advance a
    reservation reads it here rather than trusting an in-memory copy, which may
    be arbitrarily out of date. A ref that exists but holds an unparseable or
    unattributable blob raises `LockError("ambiguous")` — never returns None,
    because "no reservation" and "a reservation I cannot read" must not lead to
    the same action.
    """
    ref = reservation_ref(feature)
    oid = client.read_ref(ref)
    if oid is None:
        return (None, None)
    return (parse_reservation_blob(client.read_blob(oid)), oid)


def _cas_update(client, *, feature, record: dict, expected_oid, what: str, decide):
    """The ONE compare-and-swap writer every lane operation goes through.

    It reads the DURABLE record, refuses early (`cas-lost`) when the ref no
    longer points at `expected_oid`, cross-checks the caller's copy for
    identity, lets the pure `decide(durable)` compute the new record, validates
    it (every v2 invariant, atomically) and moves the ref with
    `--force-with-lease` against `expected_oid`. A lost CAS is TERMINAL: no
    retry and no overwrite. Returns ``(new_record, new_oid)``."""
    durable, durable_oid = read_reservation(client, feature=feature)
    if durable is None:
        raise LockError(
            "ambiguous",
            f"{reservation_ref(feature)} does not exist, so there is no reservation to advance",
        )
    if durable_oid != expected_oid:
        # A courtesy, not the guarantee: it turns a stale holder's write into a
        # clean `cas-lost` instead of a confusing illegal-transition error, and
        # refuses before attempting any write at all. The server-side CAS below
        # is still what actually decides, because the record can move between
        # this read and that push.
        raise LockError(
            "cas-lost",
            f"{reservation_ref(feature)} points at {durable_oid!r}, not the expected "
            f"{expected_oid!r} — the reservation moved under this holder. Refusing to retry "
            "or to overwrite.",
        )
    _durable_authority(client, feature=feature, record=record)
    new_record = decide(durable)
    ref = reservation_ref(feature)
    blob = client.create_blob(serialize_reservation(new_record))
    try:
        client.cas_update_ref(ref, blob, expected_oid)
    except dia_gh.RefCasError as lost:
        raise LockError(
            "cas-lost",
            f"{ref} no longer points at {expected_oid!r}, so the compare-and-swap to "
            f"{what!r} was rejected server-side. Refusing to retry or to overwrite: the "
            "reservation changed under this holder and that must be surfaced.",
        ) from lost
    return (new_record, blob)


def _lane_task(durable: dict, record, task):
    """The lane a single-lane-shaped call acts on: the named `task`, else the
    caller's flat record's task, else the ONLY lane. A multi-lane record with
    no named lane is ambiguous: it is never guessed."""
    if task is None and isinstance(record, dict) and "lanes" not in record:
        task = record.get("task")
    if task is None:
        if len(durable["lanes"]) != 1:
            raise LockError(
                "ambiguous",
                f"the reservation holds {len(durable['lanes'])} lanes; name the lane to act on",
            )
        task = durable["lanes"][0]["task"]
    if not any(lane["task"] == task for lane in durable["lanes"]):
        raise LockError("ambiguous", f"the reservation holds no lane for task {task!r}")
    return task


def transition(
    client,
    *,
    feature,
    record: dict,
    expected_oid,
    to_state,
    updates=None,
    problem_id=None,
    task=None,
):
    """Advance ONE lane one legal step and persist the record by
    COMPARE-AND-SWAP, returning ``(new_record, new_oid)``.

    `problem_id` is required by, and only by, the `correcting` edge: it is what
    the durable budget pair records, and persisting the transition is what
    RESERVES the attempt (#443, NR-5). `task` names the lane; a single-lane
    record needs no name.

    The decision is made purely, by :func:`dia_implement.apply_lane_transition`;
    this function only validates and serialises the result, writes the blob,
    and moves the ref with `--force-with-lease` against `expected_oid`.
    `receive-pack` performs the old-OID check server-side and atomically, so a
    concurrent write can never be clobbered.

    **The DURABLE record is the base, always.** The caller's copy is used only
    for the identity cross-check every durable-authority caller performs; the
    transition is applied to the durable blob, so no caller-supplied value
    reaches the store except through `updates`, which refuses every field
    outside `dia_implement.LANE_UPDATABLE_FIELDS`. A review OUTCOME is not
    among them: it is persisted only by :func:`record_review` (F1).

    A durable record outside the strict schema (a v1 or r4-shaped blob) is
    refused as `ambiguous` before anything is written.

    A lost CAS raises `LockError("cas-lost")` and is TERMINAL: no retry loop,
    no re-read-and-try-again, and no force overwrite. Losing means the
    reservation moved under a holder that believed it still owned the OID it
    read, which is a condition to surface, never one to paper over. (The
    contrast is deliberate: `acquire` loses a CREATE, which means someone else
    holds the reservation; this loses a CAS, which means the record changed.)
    """

    def decide(durable):
        return _di.apply_lane_transition(
            durable,
            _lane_task(durable, record, task),
            to_state,
            updates,
            problem_id=problem_id,
        )

    return _cas_update(
        client,
        feature=feature,
        record=record,
        expected_oid=expected_oid,
        what=to_state,
        decide=decide,
    )


def add_lane(client, *, feature, record: dict, expected_oid, lane: dict):
    """Add a lane by compare-and-swap (B1; #798 r5): a free slot within
    ``maxParallelTasks`` and the task absent (`dia_implement.apply_add_lane`).
    The coordinator calls it directly once its A8 judgement admits the task."""
    return _cas_update(
        client,
        feature=feature,
        record=record,
        expected_oid=expected_oid,
        what="add_lane",
        decide=lambda durable: _di.apply_add_lane(durable, lane),
    )


def remove_lane(client, *, feature, record: dict, expected_oid, task, worker_liveness):
    """Remove a NON-last lane by compare-and-swap, after its integration, with
    its worker observed clearly inactive now. The last lane is released."""

    def decide(durable):
        _di.assert_worker_not_live(worker_liveness, f"remove lane {task}")
        return _di.apply_remove_lane(durable, task)

    return _cas_update(
        client,
        feature=feature,
        record=record,
        expected_oid=expected_oid,
        what="remove_lane",
        decide=decide,
    )


def enqueue(client, *, feature, record: dict, expected_oid, task):
    """Enqueue a lane whose review passed, by compare-and-swap (B5): the queue
    order is the order of these events, durable and replayable."""
    return _cas_update(
        client,
        feature=feature,
        record=record,
        expected_oid=expected_oid,
        what="enqueue",
        decide=lambda durable: _di.apply_enqueue(durable, task),
    )


def dequeue(client, *, feature, record: dict, expected_oid, task):
    """Remove a lane from the integration queue by compare-and-swap (B5)."""
    return _cas_update(
        client,
        feature=feature,
        record=record,
        expected_oid=expected_oid,
        what="dequeue",
        decide=lambda durable: _di.apply_dequeue(durable, task),
    )


def lower_limit(client, *, feature, record: dict, expected_oid, n):
    """The operational kill switch (B10): lower `maxParallelTasks` to `n` by
    compare-and-swap. Nothing is preempted and there is no raising edge (D1)."""
    return _cas_update(
        client,
        feature=feature,
        record=record,
        expected_oid=expected_oid,
        what="lower_limit",
        decide=lambda durable: _di.apply_lower_limit(durable, n),
    )


def record_review(client, *, feature, record: dict, expected_oid, task, **recording):
    """The ONE durable review-recording path (F1): the outcome is decided by
    :func:`dia_implement.record_review_outcome` — the envelope's lane binding,
    the reviewer's distinctness and the `reviewCommentId` — on the DURABLE
    lane, and persisted by compare-and-swap. On any refusal nothing is
    written, so the lane cannot integrate."""
    return _cas_update(
        client,
        feature=feature,
        record=record,
        expected_oid=expected_oid,
        what="record_review",
        decide=lambda durable: _di.record_review_outcome(durable, task=task, **recording),
    )


def read_authorized_limit(repo_root, *, feature, spec_sha) -> int:
    """The authorised concurrency limit (D1): the `dia-concurrency` block of
    the Feature's `tech-spec.md` (or derived profile, same path) AT the
    approved `spec_sha` of the planning package. Absent means 1. A block
    outside ``{1, 2, 3}``, an ambiguous one, or a revision git cannot read is
    refused - never guessed."""
    if not _commit_exists(repo_root, str(spec_sha)):
        raise LockError("ambiguous", f"the approved spec revision {spec_sha!r} cannot be read")
    path = f"{dia_config.feature_docs_dir()}/{feature}/tech-spec.md"
    shown = _local_git(repo_root, "show", f"{spec_sha}:{path}")
    if shown.returncode != 0:
        raise LockError("ambiguous", f"{path} is absent at the approved spec revision {spec_sha}")
    try:
        return _dd.read_dia_concurrency(shown.stdout)
    except _dd.DefinitionError as exc:
        raise LockError(
            "ambiguous", f"the design slot's concurrency limit is refused: {exc}"
        ) from exc


# The bound on how long a post-transition hook may run before it is abandoned.
# It is a plain integer number of seconds passed to a thread join — it consults
# no clock and gates no decision. The transition result is already computed and
# persisted before any hook runs; this bound only stops a misbehaving hook from
# delaying the coordinator once the durable outcome is a fait accompli.
_POST_TRANSITION_HOOK_BUDGET_SECONDS = 20


def _run_post_transition_hook(hook, *, budget_seconds=None) -> None:
    """Run an OPTIONAL post-transition hook in strict isolation, then return.

    This is the isolation seam for best-effort side effects
    (optional publishing) that the coordinator wants to happen AFTER — and only after — a
    transition has already been decided and persisted. The contract is total:

    * ``hook is None`` -> no-op.
    * otherwise the hook runs on a DAEMON thread and this function joins it for
      at most ``budget_seconds``; if the hook has not finished by then the
      thread is ABANDONED (a daemon thread does not keep the process alive) and
      this function returns anyway.
    * EVERY exception the hook raises is swallowed, and this function itself
      NEVER raises and returns nothing.

    Because the caller has already computed and persisted the transition result
    before invoking this, the hook can neither veto it, roll it back, alter its
    exit status, nor — thanks to the join bound — delay the caller indefinitely.
    No signals are used (they are unavailable off the main thread and on
    Windows); the bound is a thread ``join``.

    ``dia_lock`` imports no publishing module. The hook is a zero-arg
    callable the coordinator (the skill) constructs; isolation is by dependency
    injection, so a hook bug can never sit on any transition's code path.
    """
    if hook is None:
        return None
    if budget_seconds is None:
        budget_seconds = _POST_TRANSITION_HOOK_BUDGET_SECONDS

    def _guarded():
        try:
            hook()
        except Exception:
            # Best-effort: a hook failure is never surfaced anywhere.
            pass

    try:
        worker = threading.Thread(target=_guarded, daemon=True)
        worker.start()
        worker.join(budget_seconds)
    except Exception:
        # Even a failure to START the isolator must never disturb the caller.
        pass
    return None


def assert_integration_permitted(
    client, *, feature, record: dict, current_task_revision, task=None
) -> dict:
    """The ONE durable integration authority (#443, B4). READ-ONLY: it writes
    nothing, anywhere, and returns the durable reservation it decided from.

    The coordinator calls this before integrating a task branch, and
    :func:`move_task_to_review` calls it before its Status write, so the two can
    no longer disagree. They could before: the coordinator gated its own
    IN-MEMORY copy while this module re-read the DURABLE one, and a run where
    the copy passed and the record did not integrated the branch and was then
    refused the Status move - a half-applied integration with no way back.

    The decision is unchanged and is not re-implemented here: the durable record
    is cross-checked for identity against the caller's copy
    (:func:`_durable_authority`) and handed to
    `dia_implement.assert_integration_permitted`, which is still exactly two
    conditions - ``reviewPassed is True`` and
    ``reviewedTaskRevision == current_task_revision``. No third condition, no
    re-validation, no transaction or rollback machinery: making both call sites
    read the same durable fact is the whole fix.

    #710: the gate reads the durable LANE (`lane_view`), named by `task` when
    the record holds several; its two conditions are unchanged.
    """
    durable = _durable_authority(client, feature=feature, record=record)
    _di.assert_integration_permitted(
        _di.lane_view(durable, _lane_task(durable, record, task)),
        current_task_revision=current_task_revision,
    )
    return durable


def move_task_to_review(
    client, *, feature, task, record: dict, current_task_revision, on_review=None
) -> None:
    """Move `task` **In Progress -> Review**, and ONLY through the coordinator
    validation gate (AC5, PRD R21 — correction round 1, B3).

    Why this lives here rather than in the skill's prose: AC5 has two halves,
    "before integration" and "before `Review`", and only the first was ever a
    code path. The second was a sentence in `skills/implement/SKILL.md` and a
    test asserting the string "Review" appeared in a docstring — which is
    exactly what PRD R32 says satisfies nothing. This function is the missing
    path. `dia_implement` stays pure and cannot perform the write, and
    `dia_gh.set_status` is transport with no knowledge of reservations, so the
    gate and the write can only meet in this module, which holds both the
    reservation and the client.

    The gate is evaluated FIRST and the write happens only if it returns. On
    refusal `IsolationError` propagates unchanged — deliberately NOT wrapped in
    `LockError`, because the failure is "this task is not validated", not "the
    reservation is unavailable", and collapsing them would hide which one
    happened. No Status is written on any refusal path.

    **What this does and does not guarantee (PRD R42-R44; #798 L7).**
    `dia_gh.set_status` remains directly callable, so this is the INTENDED
    path, not the only reachable one. Making it unreachable is not attempted:
    under the trusted-branch assumption the implementation-agent guard
    (`dia_agent_guard.py`) denies agent GitHub writes in their documented
    forms, and detection at integration, Verify and release covers the known
    bypasses. Calling `set_status` directly for this transition is a
    prohibition, and no stronger claim than that may be made for it.

    The gate is applied to the DURABLE reservation, never to `record`
    (correction round 3, N-A). Gating the caller's copy meant a fabricated
    record produced a real Status write **with no reservation ref existing at
    all** — the gate was reading its own input. `record` is now used only for
    the identity cross-check every durable-authority caller performs.

    It is the SAME gate the coordinator must call before integrating
    (:func:`assert_integration_permitted`), not a second one that happens to
    agree (#443, B4).
    """
    assert_integration_permitted(
        client,
        feature=feature,
        record=record,
        current_task_revision=current_task_revision,
        task=task,
    )
    client.set_status(task, "In Progress", "Review")
    # STRICTLY best-effort, POST-transition, isolated, bounded-timeout. The
    # Status write above has already succeeded and returned; the hook runs only
    # after that and can never affect it (see `_run_post_transition_hook`). The
    # default `on_review=None` preserves the exact behaviour of every existing
    # caller.
    _run_post_transition_hook(on_review)


def complete_feature(client, *, feature, on_complete=None) -> None:
    """Perform the Feature completion transition **In Progress -> Review**, then
    run an OPTIONAL best-effort post-transition hook.

    This is the code path for Feature completion — previously the skill wrote
    the Status directly. It mirrors that write exactly (`dia_gh.set_status`) and
    adds NO new gate logic: the coordinator decides the Feature is complete
    (`dia_implement.feature_is_complete`) before calling this. What it adds is
    the same isolation seam as `move_task_to_review`: after the transition has
    succeeded and returned, an injected `on_complete` hook (an optional
    roll-up publish, built by the coordinator) runs strictly
    best-effort, isolated, and bounded — it can never veto, roll back, alter the
    exit status of, or indefinitely delay the completion. `on_complete=None`
    makes this a bare, faithful `set_status`.
    """
    client.set_status(feature, "In Progress", "Review")
    _run_post_transition_hook(on_complete)


def _assert_same_reservation(durable: dict, record: dict | None) -> None:
    """Refuse when the caller's copy describes a DIFFERENT reservation than the
    durable one. Identity only - never a value comparison - so acting on
    another Feature's or task's reservation fails closed rather than silently
    succeeding. A caller with no record at all has nothing to cross-check."""
    supplied = record or {}
    mismatched = [
        key
        for key in ("feature", "sessionId")
        if key in supplied and supplied.get(key) != durable.get(key)
    ]
    if "lanes" not in supplied and "task" in supplied:
        # A flat (single-lane, v1-shaped) record names one lane: it must exist
        # in the durable record under the same task key.
        lane = next((ln for ln in durable["lanes"] if ln["task"] == supplied["task"]), None)
        if lane is None:
            mismatched.append("task")
        elif "taskKey" in supplied and supplied["taskKey"] != lane["taskKey"]:
            mismatched.append("taskKey")
    mismatched = sorted(mismatched)
    if mismatched:
        raise LockError(
            "ambiguous",
            f"the supplied record disagrees with the durable reservation on {mismatched} - "
            "refusing to act on a reservation that may not be the one described",
        )


def _durable_authority(client, *, feature, record: dict) -> dict:
    """Re-read and re-validate the DURABLE reservation, and return it as the
    authority for whatever the caller is about to do.

    A function that decides from its own input has not decided anything, so
    every write path, the Status gate and the release path read the durable
    blob here first. The caller's record is cross-checked against it for
    identity only. A caller with no record at all (`None`) still gets the
    durable authority - there is simply nothing to cross-check.
    """
    durable, _oid = read_reservation(client, feature=feature)
    if durable is None:
        raise LockError(
            "ambiguous",
            f"{reservation_ref(feature)} does not exist, so there is no reservation to act on - "
            "refusing to guess at what was already removed",
        )
    _assert_same_reservation(durable, record)
    return durable


def release(client, *, feature, record: dict, worker_liveness) -> dict:
    """Release the reservation - the normal end of a task, after integration.

    `worker_liveness` is what the coordinator observed JUST NOW about the
    delegated worker (`"active"` / `"inactive"`); anything else is
    indeterminate. Releasing while a worker may still be live is exactly how a
    second writer would come to exist, so a live or indeterminate observation
    refuses and the reservation is RETAINED - but nothing about the refusal is
    written down, so a later attempt that can establish the fact simply
    proceeds.

    #710 B1: release removes the LAST lane, by deleting the ref - exactly
    today's per-task release at one lane. With other lanes still held it
    refuses (`lanes-remaining`): a non-last lane is removed by
    :func:`remove_lane`. Returns the released lane's view.
    """
    durable = _durable_authority(client, feature=feature, record=record)
    if len(durable["lanes"]) != 1:
        raise LockError(
            "lanes-remaining",
            f"{len(durable['lanes'])} lanes are held; release removes the last lane only",
        )
    _di.assert_worker_not_live(worker_liveness, "release")
    client.delete_ref(reservation_ref(feature))
    out = _di.lane_view(durable)
    out["state"] = "released"
    return out


def clear_lane(
    client,
    *,
    feature,
    record: dict,
    expected_oid,
    task,
    human_authorization,
    actor,
    worker_liveness,
):
    """Destructively clear ONE lane (B1): the same two conditions as
    :func:`clear`, in the same order - the lane's worker observed clearly
    inactive now, then explicit human authorization from a named actor. A
    non-last lane is removed by compare-and-swap and ``(new_record, new_oid)``
    is returned; clearing the last lane IS :func:`clear` of the whole ref, and
    None is returned."""
    durable, _oid = read_reservation(client, feature=feature)
    if durable is None or not any(lane["task"] == task for lane in durable["lanes"]):
        raise LockError("ambiguous", f"the reservation holds no lane for task {task!r}")
    if len(durable["lanes"]) == 1:
        clear(
            client,
            feature=feature,
            record=record,
            human_authorization=human_authorization,
            actor=actor,
            worker_liveness=worker_liveness,
        )
        return None

    def decide(current):
        _di.authorize_destructive_clear(
            _di.lane_view(current, task),
            human_authorization=human_authorization,
            actor=actor,
            worker_liveness=worker_liveness,
        )
        return _di.apply_remove_lane(current, task)

    return _cas_update(
        client,
        feature=feature,
        record=record,
        expected_oid=expected_oid,
        what="clear_lane",
        decide=decide,
    )


def clear(client, *, feature, record: dict, human_authorization, actor, worker_liveness) -> dict:
    """Destructively clear a held reservation. Requires BOTH a worker observed
    clearly inactive at this moment AND explicit human destructive
    authorization, in that order.

    Liveness is checked first and unconditionally by
    `dia_implement.authorize_destructive_clear`, so authorization alone can
    never override a live - or an unresolved - worker. This is the only
    privilege-adjacent operation in the design and there is no automatic path
    to it.

    **An unreadable record does not block a clear** (#443, NR-5, R2-CC3). This
    is the one ref-removing path that does not require a parseable blob: a
    reservation nobody can read used to be permanently un-clearable, because it
    was read as an unconfirmed worker and the unconditional precheck sat in
    front of authorization. Neither of the two real conditions comes from the
    blob, so both can still be met. When the record IS readable it is still
    cross-checked for identity, so clearing a reservation that is not the one
    described still fails closed.
    """
    ref = reservation_ref(feature)
    oid = client.read_ref(ref)
    if oid is None:
        raise LockError(
            "ambiguous",
            f"{ref} does not exist, so there is no reservation to clear - refusing to guess at "
            "what was already removed",
        )
    try:
        durable = parse_reservation_blob(client.read_blob(oid))
    except LockError:
        # Unreadable is RECOVERABLE, never a permanent blocker. There is no
        # identity to cross-check, which is stated rather than hidden: a clear
        # of an unattributable reservation is a human-authorized act on a
        # reservation nobody can describe.
        durable = None
    if durable is not None:
        _assert_same_reservation(durable, record)
    _di.authorize_destructive_clear(
        durable or {},
        human_authorization=human_authorization,
        actor=actor,
        worker_liveness=worker_liveness,
    )
    client.delete_ref(ref)
    return dict(durable or {})


def _git_or_refuse(repo_root, reason: str, *args) -> str:
    done = _local_git(repo_root, *args)
    if done.returncode != 0:
        raise LockError(reason, f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout.strip()


def integrate(
    client,
    *,
    feature,
    record: dict,
    expected_oid,
    task,
    repo_root,
    feature_branch,
    worker_liveness,
    on_review=None,
) -> dict:
    """Integrate the head of the integration queue into the Feature branch
    (B5). The coordinator is the only caller, one integration at a time.

    In order, and nothing is written before every check has passed:

    1. the lane's agent is observed clearly inactive NOW (`worker_liveness`);
    2. the durable reservation still sits at `expected_oid` (else `cas-lost`)
       and `task` is the head of its queue;
    3. `assert_integration_permitted` on the DURABLE lane - its two conditions,
       unchanged - with the task revision this function reads ITSELF:
       ``refs/heads/<taskBranch>`` in `repo_root` (#798 R5-D3). The caller
       supplies no task revision, so a commit added to the task branch after
       its review is refused here (`review-not-usable`) before any write; an
       unreadable task branch is refused the same way;
    4. the coordinator worktree `repo_root` is at the Feature head `H` the
       client reads (else `feature-head-mismatch`);
    5. ``git merge --no-ff <reviewedTaskRevision>`` onto `H`, and
       ``tree(new head) == tree(reviewed)``: the reviewed revision already
       contains `H` (B6), so anything else - a conflict or a tree mismatch -
       aborts and restores `H` locally (`integration-conflict` /
       `tree-mismatch`);
    6. ``client.cas_update_ref("refs/heads/<feature_branch>", new, expected=H)``.
       A lost CAS is an unattributed Feature-branch mutation (case 13): the
       local merge is undone and `LockError("feature-branch-cas-lost")` stops
       the coordinator.

    Then :func:`move_task_to_review` (the same durable gate) and the lane's
    removal: for a non-last lane, one compare-and-swap removes it (and its
    queue entry) and clears the review of every other lane the integrated
    change makes stale (kernel A8 / D4, `dia_implement.lanes_needing_rereview`:
    the same component directory, or either side a configured fan-out path); such a lane leaves
    the queue and receives a delta re-review against the new Feature head
    (`dia_implement.apply_delta_rereview`). A lane whose changed paths git
    cannot list fails closed (re-review). The last lane is released
    (:func:`release`). The dependency frontier's promotion follows in the
    coordinator loop. Returns ``{"featureHead", "record", "oid", "rereview"}`` -
    the record None once the last lane is released, and `rereview` the lanes
    whose review was cleared."""
    _di.assert_worker_not_live(worker_liveness, f"integrate lane {task}")
    durable, durable_oid = read_reservation(client, feature=feature)
    if durable is None or durable_oid != expected_oid:
        raise LockError(
            "cas-lost",
            f"{reservation_ref(feature)} points at {durable_oid!r}, not the expected "
            f"{expected_oid!r}; refusing to integrate on a reservation that moved",
        )
    _assert_same_reservation(durable, record)
    _di.assert_queue_head(durable, task)
    branch = _di.lane_view(durable, task)["taskBranch"]
    tip = _local_git(
        repo_root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}"
    )
    current_task_revision = tip.stdout.strip() if tip.returncode == 0 else None
    assert_integration_permitted(
        client,
        feature=feature,
        record=durable,
        current_task_revision=current_task_revision,
        task=task,
    )
    reviewed = _di.lane_view(durable, task)["reviewedTaskRevision"]
    head = client.read_branch_oid(feature_branch)
    local = _git_or_refuse(repo_root, "feature-head-mismatch", "rev-parse", "HEAD")
    if not head or local != head:
        raise LockError(
            "feature-head-mismatch",
            f"the coordinator worktree is at {local}, the Feature branch at {head!r}; "
            "integration starts only from the Feature head",
        )
    merged = _local_git(
        repo_root,
        "merge",
        "--no-ff",
        "--no-edit",
        "-m",
        f"merge: integrate #{task} into {feature_branch} (#{feature})",
        str(reviewed),
    )
    if merged.returncode != 0:
        _local_git(repo_root, "merge", "--abort")
        _local_git(repo_root, "reset", "-q", "--hard", head)
        raise LockError(
            "integration-conflict", f"merging {reviewed} onto {head} did not apply cleanly"
        )
    new = _git_or_refuse(repo_root, "integration-conflict", "rev-parse", "HEAD")
    trees = [
        _local_git(repo_root, "rev-parse", f"{revision}^{{tree}}").stdout.strip()
        for revision in (new, reviewed)
    ]
    if not trees[0] or trees[0] != trees[1]:
        _local_git(repo_root, "reset", "-q", "--hard", head)
        raise LockError(
            "tree-mismatch",
            f"tree({new}) != tree({reviewed}): the reviewed revision does not contain the "
            f"Feature head {head}; re-anchor it (B6) - integration aborted",
        )
    try:
        client.cas_update_ref(f"refs/heads/{feature_branch}", new, head)
    except dia_gh.RefCasError as lost:
        _local_git(repo_root, "reset", "-q", "--hard", head)
        raise LockError(
            "feature-branch-cas-lost",
            f"refs/heads/{feature_branch} no longer points at {head}: an unattributed "
            "Feature-branch mutation (case 13). Integration stops.",
        ) from lost
    move_task_to_review(
        client,
        feature=feature,
        task=task,
        record=durable,
        current_task_revision=current_task_revision,
        on_review=on_review,
    )
    if len(durable["lanes"]) > 1:
        rereview = _di.lanes_needing_rereview(
            _changed_paths(repo_root, head, str(reviewed)),
            {
                lane["task"]: _changed_paths(repo_root, head, f"refs/heads/{lane['taskBranch']}")
                for lane in durable["lanes"]
                if lane["task"] != task
            },
        )

        def decide(current):
            _di.assert_worker_not_live(worker_liveness, f"remove lane {task}")
            return _di.apply_delta_rereview(_di.apply_remove_lane(current, task), rereview)

        new_record, new_oid = _cas_update(
            client,
            feature=feature,
            record=durable,
            expected_oid=durable_oid,
            what="integrate",
            decide=decide,
        )
    else:
        release(client, feature=feature, record=durable, worker_liveness=worker_liveness)
        new_record, new_oid, rereview = None, None, []
    return {"featureHead": new, "record": new_record, "oid": new_oid, "rereview": rereview}


def _changed_paths(repo_root, a: str, b: str):
    """``git diff --name-only a...b`` (the changes on `b` since its merge-base
    with `a`), or None when git cannot say."""
    done = _local_git(repo_root, "diff", "--name-only", "--no-renames", f"{a}...{b}")
    if done.returncode != 0:
        return None
    return [line for line in done.stdout.splitlines() if line.strip()]


def patch_id(repo_root, a: str, b: str):
    """``git diff a b | git patch-id --stable``: the id of the patch between
    two revisions (line numbers and whitespace ignored), ``""`` for an empty
    diff, None when git cannot say (A5 patch identity)."""
    diff = subprocess.run(
        ["git", "-C", str(repo_root), "diff", "--no-renames", "--full-index", a, b],
        capture_output=True,
    )
    if diff.returncode != 0:
        return None
    if not diff.stdout.strip():
        return ""
    ident = subprocess.run(
        ["git", "-C", str(repo_root), "patch-id", "--stable"],
        input=diff.stdout,
        capture_output=True,
    )
    if ident.returncode != 0:
        return None
    return ident.stdout.decode("ascii", "replace").split(" ", 1)[0].strip()


def reanchor(
    client,
    *,
    feature,
    record: dict,
    expected_oid,
    task,
    worktree,
    feature_head,
    worker_liveness,
    repaired=False,
) -> dict:
    """Re-anchor lane `task` on the current Feature head `Y` (B6, DD7): merge
    `Y` into the lane's task branch in its own worktree - never a rebase, so
    every reviewed and evidenced SHA stays reachable - and move
    ``baseRevision`` to `Y` by the `active` self-step, which clears the review
    and keeps the queue position.

    Refused before any git write when the lane's agent is not observed clearly
    inactive now, when the durable record moved (`cas-lost`), or when `Y` is
    the lane's base already.

    * A merge that applies cleanly is committed as `M` (``conflictFree``); the
      base moves by CAS. ``patchIdentical`` compares
      :func:`patch_id` of ``diff(X, tip)`` and ``diff(Y, M)``.
    * A conflict is aborted and nothing is written: ``action`` is
      ``reanchor-repair``, the lane's implementation agent performs the merge
      (a normal delegated phase), and the coordinator calls again with
      ``repaired=True``: the worktree head must then contain `Y`, the base
      moves, and ``conflictFree`` is False.

    A fresh (delta) review at `M` follows, since the re-anchor cleared the
    review. Returns ``{"action", "merge", "conflictFree", "patchIdentical",
    "record", "oid"}``."""
    _di.assert_worker_not_live(worker_liveness, f"re-anchor lane {task}")
    durable, durable_oid = read_reservation(client, feature=feature)
    if durable is None or durable_oid != expected_oid:
        raise LockError(
            "cas-lost",
            f"{reservation_ref(feature)} points at {durable_oid!r}, not the expected "
            f"{expected_oid!r}; refusing to re-anchor on a reservation that moved",
        )
    _assert_same_reservation(durable, record)
    lane = _di.lane_view(durable, task)
    base = lane["baseRevision"]
    if not _hex40(feature_head) or feature_head == base:
        raise _di.ImplementError(
            f"lane {task} is anchored on {base!r} and the Feature head is {feature_head!r}: "
            "there is nothing to re-anchor"
        )
    updates = {"baseRevision": feature_head}
    validate_reservation_record(_di.apply_lane_transition(durable, task, "active", updates))
    branch = _local_git(worktree, "symbolic-ref", "--short", "HEAD").stdout.strip()
    if branch != lane["taskBranch"]:
        raise LockError(
            "worktree-mismatch",
            f"{worktree} is on {branch!r}, not lane {task}'s task branch {lane['taskBranch']!r}",
        )
    tip = _git_or_refuse(worktree, "worktree-mismatch", "rev-parse", "HEAD")
    if repaired:
        if _is_ancestor(worktree, feature_head, tip) is not True:
            raise LockError(
                "reanchor-incomplete",
                f"the re-anchor repair at {tip} does not contain the Feature head {feature_head}",
            )
        merge, conflict_free, identical = tip, False, False
    else:
        merged = _local_git(
            worktree,
            "merge",
            "--no-ff",
            "--no-edit",
            "-m",
            f"merge: re-anchor #{task} onto the Feature head {feature_head[:12]} (#{feature})",
            feature_head,
        )
        if merged.returncode != 0:
            _local_git(worktree, "merge", "--abort")
            return {
                "action": "reanchor-repair",
                "merge": None,
                "conflictFree": False,
                "patchIdentical": None,
                "record": durable,
                "oid": durable_oid,
            }
        merge = _git_or_refuse(worktree, "worktree-mismatch", "rev-parse", "HEAD")
        conflict_free = True
        before, after = patch_id(worktree, base, tip), patch_id(worktree, feature_head, merge)
        identical = before is not None and before == after
    new_record, new_oid = transition(
        client,
        feature=feature,
        record=durable,
        expected_oid=durable_oid,
        task=task,
        to_state="active",
        updates=updates,
    )
    return {
        "action": "validate",
        "merge": merge,
        "conflictFree": conflict_free,
        "patchIdentical": identical,
        "record": new_record,
        "oid": new_oid,
    }


def active_reservation_count(client, feature) -> int:
    """How many reservation refs currently exist for `feature`.

    This is the producer for `assert_isolation_preflight`'s
    `active_reservation_count` capability — without it that check had no caller
    and the `multiple-active-reservations` branch was unwireable.

    Honest bound on what this can report: the ref namespace is keyed per
    Feature, so this value is structurally 0 or 1 and the `> 1` branch is
    UNREACHABLE through this producer. That branch is deliberately retained as
    defence-in-depth — a fail-closed guard for any other producer of the same
    capability (for example one that counts live task worktrees or task
    branches), not because this function can trigger it. A governance test
    drives the branch directly so it cannot rot while unreachable. The value
    this function does carry is the 0 case: no reservation exists, so nothing
    authorises the task to run.
    """
    ref = reservation_ref(feature)
    return sum(1 for row in client.matching_refs(RESERVATION_REF_PREFIX) if row.get("ref") == ref)


# ---------------------------------------------------------------------------
# Local git helpers, from a LOCAL repository only (no GitHub, no network). An
# unexpected git failure leaves a fact UNOBSERVED, and every consumer treats an
# unobserved fact as not satisfied.
# ---------------------------------------------------------------------------


def _local_git(repo_root, *args):
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _commit_exists(repo_root, sha: str) -> bool:
    return _local_git(repo_root, "cat-file", "-e", f"{sha}^{{commit}}").returncode == 0


def _is_ancestor(repo_root, ancestor: str, descendant: str):
    """True / False from `git merge-base --is-ancestor`; None when git could not say."""
    code = _local_git(repo_root, "merge-base", "--is-ancestor", ancestor, descendant).returncode
    return {0: True, 1: False}.get(code)


# NOTE (correction round 1): a `purge(client, feature)` helper used to live here
# and deleted the reservation ref with no termination check and no human
# authorization. Its docstring claimed it "must never be reachable from the
# workflow", but nothing enforced that — it was public, uncalled, unasserted,
# and invisible to the token scans. It contradicted AC9 outright and was dead
# code, so it is gone. `release` and `clear` are the only ways a reservation ref
# is removed, and both go through the conjunctive gate. A governance test
# enumerates every ref-deleting function in this module and fails if any of them
# escapes that gate.
