"""#710 T5 — carry-forward `714-5897692833-F1`: a born lane begins unreviewed.

Both lane-creation paths — `dia_lock.acquire` (#798: a v2 record only) and
`dia_lock.add_lane` / `dia_implement.apply_add_lane` — refuse a new lane unless
``reviewPassed`` is False and ``reviewedTaskRevision`` and ``reviewCommentId`` are None. The
review fields are written only by `dia_implement.record_review_outcome` /
`dia_lock.record_review`, so no lane can be born able to pass `assert_integration_permitted`.

Every transport is an in-memory fake: no GitHub, no network, no real `refs/dia/*`.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_gh  # noqa: E402
import dia_implement as di  # noqa: E402
import dia_lock as dl  # noqa: E402

FEATURE = 710
SESSION = "11111111-1111-4111-8111-111111111111"
BASE = "a" * 40
REVIEWED = "d" * 40

#: A born lane carrying any of these is refused on both creation paths.
REVIEW_SMUGGLES = [
    {"reviewPassed": True, "reviewedTaskRevision": REVIEWED},
    {"reviewPassed": True},
    {"reviewedTaskRevision": REVIEWED},
    {"reviewCommentId": 5900000001},
    {"reviewPassed": True, "reviewedTaskRevision": REVIEWED, "reviewCommentId": 5900000001},
]


class Store:
    def __init__(self):
        self.refs: dict = {}
        self.blobs: dict = {}
        self._n = 0

    def create_blob(self, content):
        self._n += 1
        sha = f"{self._n:040x}"
        self.blobs[sha] = content
        return sha

    def create_ref(self, ref, sha):
        if ref in self.refs:
            raise dia_gh.RefExistsError(ref)
        self.refs[ref] = sha

    def cas_update_ref(self, ref, sha, expected):
        if self.refs.get(ref) != expected:
            raise dia_gh.RefCasError(ref)
        self.refs[ref] = sha

    def read_ref(self, ref):
        return self.refs.get(ref)

    def read_blob(self, sha):
        return self.blobs[sha]


def _lane(task=712, key="t3", **review):
    lane = dl.build_lane(
        task=task,
        task_key=key.upper(),
        implementation_agent_id=f"dia-f710-{key}-impl",
        worktree=f".dia-worktrees/f710-{key}",
        task_branch=f"task/f710-{key}",
        base_revision=BASE,
    )
    lane.update(review)
    return lane


def _record(lane=None, authorized=1):
    return dl.build_reservation_record(
        feature=FEATURE,
        coordinator_id="dia-f710-coord",
        session_id=SESSION,
        owner="example-po",
        acquired_at="audit-only",
        authorized_max_parallel_tasks=authorized,
        lane=lane or _lane(),
    )


# ---------------------------------------------------------------------------
# acquire — the creation path
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("review", REVIEW_SMUGGLES)
def test_acquire_refuses_a_v2_first_lane_born_reviewed(review):
    store = Store()
    with pytest.raises(di.ImplementError, match="born unreviewed"):
        dl.acquire(store, feature=FEATURE, record=_record(_lane(**review)))
    assert store.refs == {} and store.blobs == {}


def test_acquire_still_creates_a_clean_lane_and_resumes_a_reviewed_incumbent():
    store = Store()
    out = dl.acquire(store, feature=FEATURE, record=_record())
    assert out["outcome"] == "acquired"
    assert out["record"]["lanes"][0]["reviewPassed"] is False
    # The durable lane may carry a review once it is recorded through the one
    # recording path; a resume returns that incumbent, it is not a birth.
    incumbent = dl.read_reservation(store, feature=FEATURE)[0]
    incumbent["lanes"][0].update(reviewPassed=True, reviewedTaskRevision=REVIEWED)
    store.blobs[store.refs[dl.reservation_ref(FEATURE)]] = dl.serialize_reservation(incumbent)
    resumed = dl.acquire(store, feature=FEATURE, record=_record())
    assert resumed["outcome"] == "resume"
    assert resumed["record"]["lanes"][0]["reviewPassed"] is True


# ---------------------------------------------------------------------------
# add_lane / apply_add_lane — the later-lane creation path
# ---------------------------------------------------------------------------


def _second(record, **review):
    return _lane(task=713, key="t4", **review)


@pytest.mark.parametrize("review", REVIEW_SMUGGLES)
def test_apply_add_lane_refuses_a_lane_born_reviewed(review):
    record = _record(authorized=2)
    with pytest.raises(di.ImplementError, match="born unreviewed"):
        di.apply_add_lane(record, _second(record, **review))


@pytest.mark.parametrize("review", REVIEW_SMUGGLES)
def test_add_lane_refuses_a_lane_born_reviewed_and_writes_nothing(review):
    store = Store()
    out = dl.acquire(store, feature=FEATURE, record=_record(authorized=2))
    record, oid = out["record"], out["oid"]
    with pytest.raises(di.ImplementError, match="born unreviewed"):
        dl.add_lane(
            store, feature=FEATURE, record=record, expected_oid=oid, lane=_second(record, **review)
        )
    assert dl.read_reservation(store, feature=FEATURE) == (record, oid)


def test_add_lane_still_admits_a_clean_lane():
    store = Store()
    out = dl.acquire(store, feature=FEATURE, record=_record(authorized=2))
    new, _ = dl.add_lane(
        store,
        feature=FEATURE,
        record=out["record"],
        expected_oid=out["oid"],
        lane=_second(out["record"]),
    )
    born = new["lanes"][1]
    assert (born["reviewPassed"], born["reviewedTaskRevision"], born["reviewCommentId"]) == (
        False,
        None,
        None,
    )
    with pytest.raises(di.ImplementError):
        di.assert_integration_permitted(di.lane_view(new, 713), current_task_revision=REVIEWED)
