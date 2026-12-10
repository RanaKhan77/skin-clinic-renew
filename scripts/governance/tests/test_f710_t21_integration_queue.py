"""#710 T6 / absorbed T21 (B5) — the serialised integration queue and the Feature-branch
compare-and-swap.

* `dia_lock.enqueue` / `dequeue` move the durable queue by compare-and-swap, in event order.
* `dia_implement.integration_step(record, busy_tasks=, feature_head=, feature_status=)` is the
  pure decision: only the queue HEAD, only while it is idle, only while the Feature is `In
  Progress`; a head whose base moved re-anchors first (B6), never integrates directly.
* `dia_lock.integrate` integrates the head: `assert_integration_permitted` on the durable lane,
  `git merge --no-ff <reviewedTaskRevision>` onto the Feature head `H`, `tree(new) ==
  tree(reviewed)`, then `cas_update_ref("refs/heads/<feature>", new, expected=H)`, then
  `move_task_to_review` and the lane's removal. A tree mismatch aborts; a lost CAS stops (case
  13). #798: no claims, proofs, Package B clamp or bracket (`test_f798_r5_lanes.py` adds PF-5).

Real git in temporary repositories (a bare ``origin`` stands in for GitHub's Feature branch);
the reservation and GitHub are in-memory fakes. No network, no clock, no real ``refs/dia/*``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures" / "f710" / "b9"))

import dia_implement as di  # noqa: E402
import dia_lock as dl  # noqa: E402
import lane_world as lw  # noqa: E402

FILES = {
    "pkg_a/__init__.py": "",
    "pkg_a/core.py": "def a():\n    return 1\n",
    "pkg_b/__init__.py": "",
    "pkg_b/core.py": "def b():\n    return 2\n",
}
A, B = 712, 713


def _fn(module, name):
    assert hasattr(module, name), (
        f"{module.__name__}.{name} does not exist — the serialised integration queue / "
        "Feature-branch CAS (B5) is not implemented"
    )
    return getattr(module, name)


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    return lw.LaneWorld(tmp_path_factory.mktemp("t21-template"), FILES)


@pytest.fixture
def world(tmp_path, template):
    return lw.LaneWorld(tmp_path, template=template)


def _one_lane(world):
    wt = world.worktree("T3", world.base)
    lane = lw.lane(A, "T3", world.base, worktree=wt)
    out = dl.acquire(world.client, feature=lw.FEATURE, record=lw.reservation(lane))
    return out["record"], out["oid"]


def _two_lanes(world):
    wt_a = world.worktree("T3", world.base)
    wt_b = world.worktree("T4", world.base)
    first = lw.lane(A, "T3", world.base, worktree=wt_a)
    out = dl.acquire(world.client, feature=lw.FEATURE, record=lw.reservation(first, authorized=2))
    record, oid = out["record"], out["oid"]
    second = lw.lane(B, "T4", world.base, worktree=wt_b)
    return dl.add_lane(
        world.client, feature=lw.FEATURE, record=record, expected_oid=oid, lane=second
    )


def _implement(world, key, path, text):
    return lw.commit(world.worktrees[key], {path: text}, f"feat: {key}")


def _reviewed_and_queued(world, record, oid, task, key, path, text):
    _implement(world, key, path, text)
    record, oid, r = lw.review(world, record, oid, task, key)
    record, oid = _fn(dl, "enqueue")(
        world.client, feature=lw.FEATURE, record=record, expected_oid=oid, task=task
    )
    return record, oid, r


def _integrate(world, record, oid, task, revision, **over):
    """`revision` is the head the test expects on the task branch; `integrate` reads the
    branch itself (#798 R5-D3) and takes no caller-supplied task revision."""
    kwargs = {
        "feature": lw.FEATURE,
        "record": record,
        "expected_oid": oid,
        "task": task,
        "repo_root": world.coord,
        "feature_branch": lw.FEATURE_BRANCH,
        "worker_liveness": "inactive",
    }
    kwargs.update(over)
    return _fn(dl, "integrate")(world.client, **kwargs)


# ---------------------------------------------------------------------------
# Integrating the head: merge --no-ff, tree equality, CAS, Review, removal
# ---------------------------------------------------------------------------


def test_the_head_integrates_by_merge_tree_check_and_cas(world):
    record, oid = _one_lane(world)
    h = world.feature_head()
    record, oid, r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "X = 2\n")
    out = _integrate(world, record, oid, A, r)
    new = world.feature_head()
    assert out["featureHead"] == new != h
    assert lw.git(world.coord, "rev-list", "--parents", "-n", "1", new).split()[1:] == [h, r]
    assert world.tree(new) == world.tree(r), "tree(new head) == tree(reviewed)"
    assert world.local_head() == new
    assert world.client.status_writes == [(A, "In Progress", "Review")]
    assert out["record"] is None, "the last lane is released"
    assert dl.read_reservation(world.client, feature=lw.FEATURE) == (None, None)


def test_integration_removes_a_non_last_lane_and_dequeues_it(world):
    record, oid = _two_lanes(world)
    record, oid, r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "X = 2\n")
    assert record["integrationQueue"] == [A]
    out = _integrate(world, record, oid, A, r)
    durable, durable_oid = dl.read_reservation(world.client, feature=lw.FEATURE)
    assert (durable, durable_oid) == (out["record"], out["oid"])
    assert [ln["task"] for ln in durable["lanes"]] == [B]
    assert durable["integrationQueue"] == []


def test_ac6_a_tree_mismatch_aborts_and_writes_nothing(world):
    record, oid = _one_lane(world)
    record, oid, r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "X = 2\n")
    # The Feature head moves on without the lane being re-anchored: the reviewed revision no
    # longer contains H, so the merge result cannot equal the reviewed tree.
    lw.commit(world.coord, {"pkg_b/core.py": "Y = 3\n"}, "another integration")
    lw.git(world.coord, "push", "-q", "origin", f"HEAD:{lw.FEATURE_BRANCH}")
    h = world.feature_head()
    with pytest.raises(dl.LockError) as exc:
        _integrate(world, record, oid, A, r)
    assert exc.value.reason == "tree-mismatch"
    assert world.feature_head() == h and world.local_head() == h
    assert world.client.status_writes == []
    assert dl.read_reservation(world.client, feature=lw.FEATURE)[1] == oid


def test_ac6_case13_a_lost_feature_branch_cas_stops_and_writes_nothing(world):
    record, oid = _two_lanes(world)
    record, oid, r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "X = 2\n")
    h = world.feature_head()
    rogue = {}
    world.client.before_branch_cas = lambda: rogue.setdefault(
        "sha", world.agent_push({"pkg_b/core.py": "ROGUE = 1\n"})
    )
    with pytest.raises(dl.LockError) as exc:
        _integrate(world, record, oid, A, r)
    assert exc.value.reason == "feature-branch-cas-lost"
    assert world.feature_head() == rogue["sha"] != h
    assert world.local_head() == h, "the coordinator's local merge is undone"
    assert world.client.status_writes == []
    assert dl.read_reservation(world.client, feature=lw.FEATURE)[1] == oid


def test_only_the_queue_head_integrates(world):
    record, oid = _two_lanes(world)
    record, oid, _ra = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "1\n")
    record, oid, rb = _reviewed_and_queued(world, record, oid, B, "T4", "pkg_b/core.py", "2\n")
    assert record["integrationQueue"] == [A, B]
    h = world.feature_head()
    with pytest.raises(di.ImplementError):
        _integrate(world, record, oid, B, rb)
    assert world.feature_head() == h and world.client.status_writes == []


def test_integration_is_gated_on_the_durable_review(world):
    record, oid = _one_lane(world)
    record, oid, r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "X = 2\n")
    moved = _implement(world, "T3", "pkg_a/core.py", "X = 3\n")
    with pytest.raises(di.IsolationError):
        _integrate(world, record, oid, A, moved)
    assert world.feature_head() == world.base


def test_integration_needs_the_worker_observed_inactive_before_any_write(world):
    record, oid = _one_lane(world)
    record, oid, r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "X = 2\n")
    for liveness in ("active", None):
        with pytest.raises(di.IsolationError):
            _integrate(world, record, oid, A, r, worker_liveness=liveness)
    assert world.feature_head() == world.base and world.client.status_writes == []


def test_a_stale_expected_oid_is_cas_lost_before_any_git_write(world):
    record, oid = _one_lane(world)
    record, oid, r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "X = 2\n")
    with pytest.raises(dl.LockError) as exc:
        _integrate(world, record, "0" * 40, A, r)
    assert exc.value.reason == "cas-lost"
    assert world.feature_head() == world.base


def test_the_coordinator_worktree_must_be_at_the_feature_head(world):
    record, oid = _one_lane(world)
    record, oid, r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "X = 2\n")
    lw.commit(world.coord, {"pkg_b/core.py": "LOCAL = 1\n"}, "unpushed local commit")
    with pytest.raises(dl.LockError) as exc:
        _integrate(world, record, oid, A, r)
    assert exc.value.reason == "feature-head-mismatch"
    assert world.feature_head() == world.base


# ---------------------------------------------------------------------------
# AC7 / case 4 — integration is exclusive while another lane validates
# ---------------------------------------------------------------------------


def test_ac7_case4_the_idle_head_integrates_while_another_lane_validates(world):
    record, oid = _two_lanes(world)
    record, oid, ra = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "1\n")
    step = _fn(di, "integration_step")
    h = world.feature_head()
    decided = step(record, busy_tasks={B}, feature_head=h, feature_status="In Progress")
    assert decided == {"action": "integrate", "task": A}
    out = _integrate(world, record, oid, A, ra)
    record, oid = out["record"], out["oid"]
    # B was validating meanwhile; its review now passes at its OLD base.
    record, oid, _rb = _reviewed_and_queued(world, record, oid, B, "T4", "pkg_b/core.py", "2\n")
    y = world.feature_head()
    decided = step(record, busy_tasks=set(), feature_head=y, feature_status="In Progress")
    assert decided == {"action": "reanchor", "task": B}, "never a direct integration"


def test_a_busy_head_blocks_integration_and_nothing_overtakes_it(world):
    record, oid = _two_lanes(world)
    record, oid, _ra = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "1\n")
    record, oid, _rb = _reviewed_and_queued(world, record, oid, B, "T4", "pkg_b/core.py", "2\n")
    decided = di.integration_step(
        record, busy_tasks={A}, feature_head=world.feature_head(), feature_status="In Progress"
    )
    assert decided == {"action": "none", "task": None}


@pytest.mark.parametrize("status", ["Blocked", "Review", None])
def test_a_feature_scope_hold_stops_integration_and_reanchor(world, status):
    record, oid = _one_lane(world)
    record, oid, _r = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "1\n")
    for head in (world.base, "f" * 40):
        decided = di.integration_step(
            record, busy_tasks=set(), feature_head=head, feature_status=status
        )
        assert decided["action"] == "none"


def test_an_empty_queue_integrates_nothing(world):
    record, _oid = _one_lane(world)
    decided = di.integration_step(
        record, busy_tasks=set(), feature_head=world.base, feature_status="In Progress"
    )
    assert decided == {"action": "none", "task": None}


# ---------------------------------------------------------------------------
# AC8 — queue invariants: enqueue order, leaving on correcting, place kept on re-anchor
# ---------------------------------------------------------------------------


def test_ac8_enqueue_is_a_cas_in_event_order(world):
    record, oid = _two_lanes(world)
    _implement(world, "T4", "pkg_b/core.py", "2\n")
    record, oid, _r = lw.review(world, record, oid, B, "T4")
    _implement(world, "T3", "pkg_a/core.py", "1\n")
    record, oid, _r = lw.review(world, record, oid, A, "T3")
    record, oid = dl.enqueue(
        world.client, feature=lw.FEATURE, record=record, expected_oid=oid, task=B
    )
    stale = oid
    record, oid = dl.enqueue(
        world.client, feature=lw.FEATURE, record=record, expected_oid=oid, task=A
    )
    assert record["integrationQueue"] == [B, A], "queue order is enqueue order"
    with pytest.raises(dl.LockError) as exc:
        dl.dequeue(world.client, feature=lw.FEATURE, record=record, expected_oid=stale, task=A)
    assert exc.value.reason == "cas-lost"
    record, oid = dl.dequeue(
        world.client, feature=lw.FEATURE, record=record, expected_oid=oid, task=B
    )
    assert record["integrationQueue"] == [A]


def test_ac8_an_unreviewed_lane_is_never_enqueued(world):
    record, oid = _one_lane(world)
    with pytest.raises(di.ImplementError):
        dl.enqueue(world.client, feature=lw.FEATURE, record=record, expected_oid=oid, task=A)


def test_ac8_a_lane_leaves_the_queue_on_correcting_and_re_enters_at_the_tail(world):
    record, oid = _two_lanes(world)
    record, oid, _ra = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "1\n")
    record, oid, _rb = _reviewed_and_queued(world, record, oid, B, "T4", "pkg_b/core.py", "2\n")
    corrected = di.apply_lane_transition(record, A, "correcting", problem_id="blocking:F1")
    assert corrected["integrationQueue"] == [B]
    record, oid = dl.transition(
        world.client,
        feature=lw.FEATURE,
        record=record,
        expected_oid=oid,
        task=A,
        to_state="correcting",
        problem_id="blocking:F1",
    )
    record, oid = dl.transition(
        world.client, feature=lw.FEATURE, record=record, expected_oid=oid, task=A, to_state="active"
    )
    _implement(world, "T3", "pkg_a/core.py", "11\n")
    record, oid, _r = lw.review(world, record, oid, A, "T3")
    record, oid = dl.enqueue(
        world.client, feature=lw.FEATURE, record=record, expected_oid=oid, task=A
    )
    assert record["integrationQueue"] == [B, A]


def test_ac8_a_re_anchor_self_step_keeps_the_queue_place(world):
    record, oid = _two_lanes(world)
    record, oid, _ra = _reviewed_and_queued(world, record, oid, A, "T3", "pkg_a/core.py", "1\n")
    record, oid, _rb = _reviewed_and_queued(world, record, oid, B, "T4", "pkg_b/core.py", "2\n")
    out = di.apply_lane_transition(record, A, "active", {"baseRevision": "f" * 40})
    assert out["integrationQueue"] == [A, B]
    assert dl.lane_view(out, A)["reviewPassed"] is False
