"""#710 T4 / absorbed T16 (B1 transport and recovery, D1, A3; carry-forwards F1 and F4) — lane
lifecycle operations and review recording. #798 r5: no claims, proofs, Package B clamp, v1
bridge, `waiting` state, VR bridge or residual comments (retention matrix).

* `dia_lock`: the first lane by the atomic `create_ref`; `add_lane`, `remove_lane`, lane
  transitions and `lower_limit` by compare-and-swap; `release` of the LAST lane; `clear_lane`,
  human-authorised and liveness-gated; the authorised limit read from the `dia-concurrency` block
  of the tech spec at the approved `spec_sha`.
* `dia_implement.reconcile_lanes(record, world)`: pure, per-lane re-entry (cases 7 and 8).
* ONE review-recording authority (F1, AC13): `dia_implement.record_review_outcome` binds
  `reviewCommentId` and never records an inconsistent envelope. `dia_lock.record_review` is the
  one durable path; a lane transition cannot write the outcome.
* F4: `dia_envelope.select_classification_overrides` applies the `dia-decision` repository/subject
  provenance check.

Every transport is an in-memory fake or a temporary local repository: no GitHub, no network, no
real `refs/dia/*`, no clock.
"""

from __future__ import annotations

import copy
import subprocess
import sys
import threading
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_envelope as de  # noqa: E402
import dia_gh  # noqa: E402
import dia_implement as di  # noqa: E402
import dia_lock as dl  # noqa: E402
from dia_markers import build_marker  # noqa: E402

FEATURE = 710
REPOSITORY = "example-org/example-repo"
SESSION_A = "11111111-1111-4111-8111-111111111111"
SESSION_B = "22222222-2222-4222-8222-222222222222"
OWNER = "product-owner"
BOT = "coordinator-bot"
BASE = "a" * 40
V = "c" * 40
R = "d" * 40
REVIEW_COMMENT = 5900000001


def _fn(module, name):
    assert hasattr(module, name), (
        f"{module.__name__}.{name} does not exist — the lane lifecycle / review recording "
        "(B1, A3/VR) is not implemented"
    )
    return getattr(module, name)


class Store:
    """GitHub's create-if-absent refs and server-side CAS, in memory."""

    def __init__(self):
        self.refs: dict = {}
        self.blobs: dict = {}
        self.deleted: list = []
        self.status_writes: list = []
        self._n = 0
        self._mutex = threading.Lock()

    def create_blob(self, content):
        with self._mutex:
            self._n += 1
            sha = f"{self._n:040x}"
            self.blobs[sha] = content
            return sha

    def create_ref(self, ref, sha):
        with self._mutex:
            if ref in self.refs:
                raise dia_gh.RefExistsError(f"HTTP 422 {ref}")
            self.refs[ref] = sha

    def cas_update_ref(self, ref, sha, expected):
        with self._mutex:
            if self.refs.get(ref) != expected:
                raise dia_gh.RefCasError(f"{ref} moved")
            self.refs[ref] = sha

    def read_ref(self, ref):
        return self.refs.get(ref)

    def read_blob(self, sha):
        return self.blobs[sha]

    def delete_ref(self, ref):
        self.deleted.append(ref)
        self.refs.pop(ref, None)

    def set_status(self, issue, expected_current, new_status):
        self.status_writes.append((issue, expected_current, new_status))


def _lane(task=712, key="T3"):
    return _fn(dl, "build_lane")(
        task=task,
        task_key=key,
        implementation_agent_id=f"dia-f710-{key.lower()}-impl",
        worktree=f".dia-worktrees/f710-{key.lower()}",
        task_branch=f"task/f710-{key.lower()}",
        base_revision=BASE,
    )


def _record(authorized=1, session=SESSION_A, lane=None):
    return dl.build_reservation_record(
        feature=FEATURE,
        coordinator_id="dia-f710-coord",
        session_id=session,
        owner="example-po",
        acquired_at="audit-only",
        authorized_max_parallel_tasks=authorized,
        lane=lane or _lane(),
    )


def _acquired(authorized=1, session=SESSION_A):
    store = Store()
    out = dl.acquire(store, feature=FEATURE, record=_record(authorized, session))
    return store, out["record"], out["oid"]


def _second_lane(record):
    return _lane(task=713, key="T4")


# ---------------------------------------------------------------------------
# Acquire / add / remove / transition / release / clear_lane (B1)
# ---------------------------------------------------------------------------


def test_the_first_lane_is_created_by_one_atomic_create_ref():
    store, record, oid = _acquired()
    assert list(store.refs) == [dl.reservation_ref(FEATURE)]
    durable, durable_oid = dl.read_reservation(store, feature=FEATURE)
    assert durable == record and durable_oid == oid
    assert durable["v"] == 2 and [lane["task"] for lane in durable["lanes"]] == [712]


def test_a_second_first_lane_is_held_or_resumed_never_taken_over():
    store, _record_, _oid = _acquired()
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_record(session=SESSION_B))
    assert exc.value.reason == "held"
    assert dl.acquire(store, feature=FEATURE, record=_record())["outcome"] == "resume"


def test_acquire_refuses_a_record_with_more_than_its_first_lane():
    record = di.apply_add_lane(_record(authorized=2), _second_lane(_record(authorized=2)))
    with pytest.raises(dl.LockError):
        dl.acquire(Store(), feature=FEATURE, record=record)


def test_add_lane_is_a_cas_and_needs_a_free_effective_slot():
    store, record, oid = _acquired(authorized=2)
    new, new_oid = _fn(dl, "add_lane")(
        store, feature=FEATURE, record=record, expected_oid=oid, lane=_second_lane(record)
    )
    assert [lane["task"] for lane in new["lanes"]] == [712, 713]
    assert dl.read_reservation(store, feature=FEATURE) == (new, new_oid)
    with pytest.raises(dl.LockError) as exc:
        dl.add_lane(
            store, feature=FEATURE, record=record, expected_oid=oid, lane=_second_lane(record)
        )
    assert exc.value.reason == "cas-lost"


def test_a_lane_transition_moves_only_the_named_lane():
    store, record, oid = _acquired(authorized=2)
    record, oid = dl.add_lane(
        store, feature=FEATURE, record=record, expected_oid=oid, lane=_second_lane(record)
    )
    new, _ = dl.transition(
        store,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=713,
        to_state="correcting",
        problem_id="blocking:F1",
    )
    assert dl.lane_view(new, 713)["state"] == "correcting"
    assert dl.lane_view(new, 712) == dl.lane_view(record, 712)


def test_a_transition_on_a_multi_lane_record_must_name_its_lane():
    store, record, oid = _acquired(authorized=2)
    record, oid = dl.add_lane(
        store, feature=FEATURE, record=record, expected_oid=oid, lane=_second_lane(record)
    )
    with pytest.raises(dl.LockError) as exc:
        dl.transition(
            store,
            feature=FEATURE,
            record=record,
            expected_oid=oid,
            to_state="correcting",
            problem_id="p",
        )
    assert exc.value.reason == "ambiguous"


@pytest.mark.parametrize("field", ["reviewPassed", "reviewedTaskRevision", "reviewCommentId"])
def test_a_lane_transition_cannot_write_a_review_outcome(field):
    store, record, oid = _acquired()
    with pytest.raises(di.ImplementError):
        dl.transition(
            store,
            feature=FEATURE,
            record=record,
            expected_oid=oid,
            to_state="active",
            updates={field: True if field == "reviewPassed" else R},
        )


def test_remove_lane_is_liveness_gated_and_leaves_the_rest():
    store, record, oid = _acquired(authorized=2)
    record, oid = dl.add_lane(
        store, feature=FEATURE, record=record, expected_oid=oid, lane=_second_lane(record)
    )
    remove = _fn(dl, "remove_lane")
    with pytest.raises(di.IsolationError):
        remove(
            store,
            feature=FEATURE,
            record=record,
            expected_oid=oid,
            task=713,
            worker_liveness="active",
        )
    new, _ = remove(
        store,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=713,
        worker_liveness="inactive",
    )
    assert [lane["task"] for lane in new["lanes"]] == [712]
    assert dl.reservation_ref(FEATURE) in store.refs


def test_release_is_for_the_last_lane_only():
    store, record, oid = _acquired(authorized=2)
    record, oid = dl.add_lane(
        store, feature=FEATURE, record=record, expected_oid=oid, lane=_second_lane(record)
    )
    with pytest.raises(dl.LockError) as exc:
        dl.release(store, feature=FEATURE, record=record, worker_liveness="inactive")
    assert exc.value.reason == "lanes-remaining"
    record, oid = dl.remove_lane(
        store,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=713,
        worker_liveness="inactive",
    )
    released = dl.release(store, feature=FEATURE, record=record, worker_liveness="inactive")
    assert released["state"] == "released" and released["task"] == 712
    assert dl.reservation_ref(FEATURE) not in store.refs


def test_clear_lane_needs_authorisation_and_an_inactive_worker():
    store, record, oid = _acquired(authorized=2)
    record, oid = dl.add_lane(
        store, feature=FEATURE, record=record, expected_oid=oid, lane=_second_lane(record)
    )
    clear_lane = _fn(dl, "clear_lane")
    for auth, live in ((False, "inactive"), (True, "active"), (True, None)):
        with pytest.raises(di.IsolationError):
            clear_lane(
                store,
                feature=FEATURE,
                record=record,
                expected_oid=oid,
                task=713,
                human_authorization=auth,
                actor="example-po",
                worker_liveness=live,
            )
    new, new_oid = clear_lane(
        store,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=713,
        human_authorization=True,
        actor="example-po",
        worker_liveness="inactive",
    )
    assert [lane["task"] for lane in new["lanes"]] == [712]
    out = clear_lane(
        store,
        feature=FEATURE,
        record=new,
        expected_oid=new_oid,
        task=712,
        human_authorization=True,
        actor="example-po",
        worker_liveness="inactive",
    )
    assert out is None
    assert dl.reservation_ref(FEATURE) not in store.refs


# ---------------------------------------------------------------------------
# AC12 / case 14 — the limit lowered 3 -> 1 with lanes active
# ---------------------------------------------------------------------------


def test_case14_lowering_the_limit_adds_nothing_and_preempts_nothing():
    store, record, oid = _acquired(authorized=3)
    record, oid = dl.add_lane(
        store, feature=FEATURE, record=record, expected_oid=oid, lane=_second_lane(record)
    )
    before = copy.deepcopy(record["lanes"])
    lowered, oid = _fn(dl, "lower_limit")(
        store, feature=FEATURE, record=record, expected_oid=oid, n=1
    )
    assert lowered["maxParallelTasks"] == 1 and lowered["authorizedMaxParallelTasks"] == 3
    assert lowered["lanes"] == before, "no preemption and no evidence lost"
    third = _lane(task=714, key="T5")
    with pytest.raises(di.ImplementError):
        dl.add_lane(store, feature=FEATURE, record=lowered, expected_oid=oid, lane=third)
    with pytest.raises(di.ImplementError):
        dl.lower_limit(store, feature=FEATURE, record=lowered, expected_oid=oid, n=1)


# ---------------------------------------------------------------------------
# AC11 / case 12 — a status/reservation race has exactly one CAS winner
# ---------------------------------------------------------------------------


def test_case12_exactly_one_cas_winner_and_the_record_stays_valid():
    store, record, oid = _acquired()
    results: list = []
    barrier = threading.Barrier(2)

    def contender(problem):
        barrier.wait()
        try:
            dl.transition(
                store,
                feature=FEATURE,
                record=record,
                expected_oid=oid,
                to_state="correcting",
                problem_id=problem,
            )
            results.append("won")
        except dl.LockError as exc:
            results.append(exc.reason)

    threads = [threading.Thread(target=contender, args=(p,)) for p in ("p1", "p2")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["cas-lost", "won"]
    durable, _ = dl.read_reservation(store, feature=FEATURE)
    dl.validate_reservation_record(durable)
    assert dl.lane_view(durable)["correctionAttempts"] == 1


# ---------------------------------------------------------------------------
# The authorised limit (D1)
# ---------------------------------------------------------------------------


def _spec_repo(tmp_path, text):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    spec = repo / "Docs" / "features" / str(FEATURE) / "tech-spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(text, encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "-m", "spec")
    return repo, git("rev-parse", "HEAD")


@pytest.mark.parametrize(
    "text,expected",
    [
        ("# Spec\nno block\n", 1),
        ("# Spec\n" + build_marker("dia-concurrency", {"v": 1, "maxParallelTasks": 2}), 2),
        ("# Spec\n" + build_marker("dia-concurrency", {"v": 1, "maxParallelTasks": 3}), 3),
    ],
)
def test_the_authorised_limit_is_read_at_the_approved_spec_sha(tmp_path, text, expected):
    repo, sha = _spec_repo(tmp_path, text)
    assert _fn(dl, "read_authorized_limit")(repo, feature=FEATURE, spec_sha=sha) == expected


@pytest.mark.parametrize("n", [0, 4])
def test_an_out_of_set_authorised_limit_is_refused(tmp_path, n):
    text = "# Spec\n" + build_marker("dia-concurrency", {"v": 1, "maxParallelTasks": n})
    repo, sha = _spec_repo(tmp_path, text)
    with pytest.raises(dl.LockError):
        dl.read_authorized_limit(repo, feature=FEATURE, spec_sha=sha)


def test_an_unreadable_spec_sha_is_refused(tmp_path):
    repo, _sha = _spec_repo(tmp_path, "# Spec\n")
    with pytest.raises(dl.LockError):
        dl.read_authorized_limit(repo, feature=FEATURE, spec_sha="f" * 40)


# ---------------------------------------------------------------------------
# AC9 / AC10 — cases 7 and 8: deterministic recovery
# ---------------------------------------------------------------------------


def _world(record, **over):
    world = {
        "reservationRefExists": True,
        "activeReservationCount": 1,
        "activeLaneCount": len(record["lanes"]),
        "tasksInProgress": [lane["task"] for lane in record["lanes"]],
        "lanes": {
            lane["task"]: {
                "worktreeExists": True,
                "taskBranchExists": True,
                "taskStatus": "In Progress",
                "workerLiveness": "active",
            }
            for lane in record["lanes"]
        },
    }
    world.update(over)
    return world


def _two_lane_record():
    record = _record(authorized=2)
    return di.apply_add_lane(record, _second_lane(record))


def test_case7_a_crashed_lane_resumes_in_place_and_the_others_are_unaffected():
    record = _two_lane_record()
    world = _world(record)
    world["lanes"][713]["workerLiveness"] = "inactive"
    plan = _fn(di, "reconcile_lanes")(record, world)
    assert plan["action"] == "resume"
    by_task = {entry["task"]: entry for entry in plan["lanes"]}
    crashed, other = by_task[713], by_task[712]
    assert crashed["agent"] == "respawn"
    assert crashed["implementationAgentId"] == "dia-f710-t4-impl"
    assert crashed["worktree"] == ".dia-worktrees/f710-t4"
    assert other["agent"] == "running"
    for entry in plan["lanes"]:
        assert entry["createRefRequired"] is False
        assert entry["newWorktreeRequired"] is False
        assert entry["newImplementationAgentRequired"] is False
    assert plan["reconciled"] == [712, 713]


def test_an_indeterminate_lane_observation_is_observed_again_never_assumed():
    record = _two_lane_record()
    world = _world(record)
    world["lanes"][713]["workerLiveness"] = None
    entry = {e["task"]: e for e in di.reconcile_lanes(record, world)["lanes"]}[713]
    assert entry["agent"] == "observe-again"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda w: w["lanes"][713].update(worktreeExists=False),
        lambda w: w["lanes"][713].update(taskBranchExists=False),
        lambda w: w["lanes"][713].update(taskStatus="Review"),
        lambda w: w["lanes"][713].update(taskStatus="Blocked"),
        lambda w: w["lanes"].pop(713),
        lambda w: w.update(tasksInProgress=[712, 713, 799]),
        lambda w: w.update(activeLaneCount=1),
        lambda w: w.update(reservationRefExists=False),
        lambda w: w.update(activeReservationCount=2),
        lambda w: w.pop("tasksInProgress"),
    ],
)
def test_case8_any_contradiction_stops_before_any_integration(mutate):
    record = _two_lane_record()
    world = _world(record)
    mutate(world)
    with pytest.raises(di.IsolationError) as exc:
        di.reconcile_lanes(record, world)
    assert exc.value.reason == "reservation-not-attributable"


def test_case8_the_same_session_resumes_and_reconciles_every_lane_a_different_one_is_held():
    store, record, _oid = _acquired()
    resumed = dl.acquire(store, feature=FEATURE, record=_record())
    assert resumed["outcome"] == "resume"
    plan = di.reconcile_lanes(resumed["record"], _world(resumed["record"]))
    assert plan["reconciled"] == [712]
    with pytest.raises(dl.LockError) as exc:
        dl.acquire(store, feature=FEATURE, record=_record(session=SESSION_B))
    assert exc.value.reason == "held"


def test_lane_preflight_requires_a_reserved_lane():
    caps = {
        "subagent_capability": True,
        "worktree_created": True,
        "agent_identities_recorded": True,
        "active_reservation_count": 1,
        "roles_distinct": True,
        "fresh_reviewer_available": True,
        "evidence_reconstructed": True,
    }
    record = _record()
    _fn(di, "assert_lane_preflight")(caps, record=record, task=712)
    with pytest.raises(di.IsolationError) as exc:
        di.assert_lane_preflight(caps, record=record, task=799)
    assert exc.value.reason == "no-active-reservation"
    with pytest.raises(di.IsolationError):
        di.assert_lane_preflight({**caps, "active_reservation_count": 2}, record=record, task=712)


# ---------------------------------------------------------------------------
# F1 / AC13 — ONE review-recording authority: reviewCommentId, no inconsistent envelope
# ---------------------------------------------------------------------------

KEY = "T3"


def _contract():
    return {"feature": FEATURE, "taskKey": KEY}


def _finding(fid, trigger=None, owner="verify"):
    return {
        "id": fid,
        "trigger": trigger,
        "owner": None if trigger else owner,
        "summary": f"finding {fid}",
    }


def _review_body(findings=(), verdict=None):
    triggers = [f for f in findings if f["trigger"]]
    payload = {
        "v": 1,
        "feature": FEATURE,
        "task": 712,
        "taskKey": KEY,
        "reviewedRevision": R,
        "scope": "full",
        "basis": {"priorReviewComment": None, "deltaFrom": None},
        "verdict": verdict or ("CHANGES_REQUIRED" if triggers else "PASS"),
        "findings": list(findings),
        "reexecuted": [],
        "reviewerAgentId": "dia-f710-t3-rev",
    }
    return "Review.\n\n" + build_marker("dia-task-review", payload)


def _comment(cid, body, *, author=BOT, issue=712, edited=False):
    return {
        "id": cid,
        "body": body,
        "author_login": author,
        "created_at": "t0",
        "updated_at": "t1" if edited else "t0",
        "issue_url": f"https://api.github.com/repos/{REPOSITORY}/issues/{issue}",
    }


def _reviewed_record():
    record = _record()
    return di.apply_lane_transition(record, 712, "active", {"reviewerAgentId": "dia-f710-t3-rev"})


def _record_it(record, outcome, **over):
    kwargs = {
        "task": 712,
        "outcome": outcome,
        "comment_id": REVIEW_COMMENT,
        "contract": _contract(),
    }
    kwargs.update(over)
    return di.record_review_outcome(record, **kwargs)


def test_f1_there_is_exactly_one_recording_authority():
    assert not hasattr(
        di, "record_task_review_outcome"
    ), "the T2 bridge wrapper must be folded into record_review_outcome (F1)"
    with pytest.raises((TypeError, di.ImplementError)):
        di.record_review_outcome(_reviewed_record(), passed=True, reviewed_task_revision=R)


def test_ac13_a_pass_is_recorded_with_its_review_comment_id():
    outcome = di.classify_task_review(_review_body())
    out = _record_it(_reviewed_record(), outcome)
    lane = dl.lane_view(out)
    assert lane["reviewPassed"] is True
    assert lane["reviewedTaskRevision"] == R
    assert lane["reviewCommentId"] == REVIEW_COMMENT
    dl.validate_reservation_record(out)
    di.assert_integration_permitted(lane, current_task_revision=R)


def test_ac13_an_inconsistent_envelope_is_never_recorded_and_spends_no_budget():
    body = _review_body([_finding("F1", trigger="blocking")], verdict="PASS")
    outcome = di.classify_task_review(body)
    assert outcome["action"] == "reappoint-reviewer" and outcome["consumesBudget"] is False
    record = _reviewed_record()
    with pytest.raises(di.ImplementError):
        _record_it(record, outcome)
    assert dl.lane_view(record)["correctionAttempts"] == 0


def test_ac13_a_review_of_another_task_is_not_recorded_on_this_lane():
    outcome = di.classify_task_review(_review_body())
    with pytest.raises(di.ImplementError):
        _record_it(_reviewed_record(), outcome, task=713)


def test_f1_the_one_durable_path_persists_the_recorded_review():
    store, record, oid = _acquired()
    record, oid = dl.transition(
        store,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        to_state="active",
        updates={"reviewerAgentId": "dia-f710-t3-rev"},
    )
    outcome = di.classify_task_review(_review_body())
    new, _ = _fn(dl, "record_review")(
        store,
        feature=FEATURE,
        record=record,
        expected_oid=oid,
        task=712,
        outcome=outcome,
        comment_id=REVIEW_COMMENT,
        contract=_contract(),
    )
    durable, _ = dl.read_reservation(store, feature=FEATURE)
    assert durable == new and dl.lane_view(durable)["reviewCommentId"] == REVIEW_COMMENT
    dl.move_task_to_review(
        store, feature=FEATURE, task=712, record=durable, current_task_revision=R
    )
    assert store.status_writes == [(712, "In Progress", "Review")]


# ---------------------------------------------------------------------------
# The recording path: triggers, overrides and the untouched integration gates
# ---------------------------------------------------------------------------


def test_a_changes_required_review_is_recorded_as_not_passed():
    outcome = di.classify_task_review(_review_body([_finding("F1", trigger="blocking")]))
    assert outcome["verdict"] == "CHANGES_REQUIRED" and outcome["residualFindings"] == []
    out = _record_it(_reviewed_record(), outcome)
    assert dl.lane_view(out)["reviewPassed"] is False
    assert dl.lane_view(out)["reviewCommentId"] == REVIEW_COMMENT


def test_the_integration_gates_are_untouched():
    """A3 "integration gate unchanged"; T2 AC16 pins these sources byte for byte."""
    import hashlib
    import inspect

    digests = {
        "assert_review_usable": "592d6e78889971b40d922fbf90e4db933f606a7232cd7cb11977a690d4dbf701",
        "assert_integration_permitted": (
            "0c2632d7bf43dc36179857e11f4f45424fd1417d6cb464f23c3eeef352dedb97"
        ),
    }
    for name, digest in digests.items():
        src = inspect.getsource(getattr(di, name)).encode("utf-8")
        assert hashlib.sha256(src).hexdigest() == digest


# ---------------------------------------------------------------------------
# F4 — override provenance matches dia-decision's repository/subject check
# ---------------------------------------------------------------------------


def test_f4_an_override_on_another_issue_or_repository_is_ignored():
    select = de.select_classification_overrides
    payload = {"v": 1, "reviewComment": REVIEW_COMMENT, "findingId": "F1", "trigger": "blocking"}
    body = build_marker("dia-classification-override", payload)
    good = _comment(10, body, author=OWNER)
    other_issue = _comment(11, body, author=OWNER, issue=713)
    other_repo = {
        **good,
        "id": 12,
        "issue_url": "https://api.github.com/repos/evil/fork/issues/712",
    }
    no_url = {k: v for k, v in good.items() if k != "issue_url"}
    kwargs = {
        "review_comment_id": REVIEW_COMMENT,
        "human_owner_logins": {OWNER},
        "repository": REPOSITORY,
        "subject": 712,
    }
    assert select([good], **kwargs) == {"F1": "blocking"}
    for foreign in (other_issue, other_repo, no_url):
        assert select([foreign], **kwargs) == {}


def test_f4_the_provenance_arguments_are_required():
    with pytest.raises(TypeError):
        de.select_classification_overrides(
            [], review_comment_id=REVIEW_COMMENT, human_owner_logins={OWNER}
        )
