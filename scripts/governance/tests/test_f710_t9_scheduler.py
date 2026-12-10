"""#710 T5 (planning unit T9) — critical-path and risk-first task selection (A7, DD5).

`dia_implement.select_next_tasks` ranks the lawful Ready tasks by the DD5 key
``(-chainLength, -descendants, -exposesDecision, number)`` with unit weights,
over the committed graph only: no clock, no duration estimate. Tasks that
already hold a lane resume first, and a `Blocked` Feature selects nothing.

The graph fixtures under ``fixtures/f710/graphs/`` are frozen. `f690.json` is
the #690 graph the Tech Spec measures (16 tasks, 45 edges); the simulator below
is the pure one-tick-per-task list scheduler TA-12 / TA-13 are stated over.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pytest

GOV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV))

import dia_implement as di  # noqa: E402

GRAPHS = Path(__file__).resolve().parent / "fixtures" / "f710" / "graphs"
FIXTURES = sorted(GRAPHS.glob("*.json"))


def _load(name: str) -> dict:
    return json.loads((GRAPHS / name).read_text(encoding="utf-8"))


def _schedule(doc: dict) -> dict:
    return {int(k): v for k, v in (doc.get("schedule") or {}).items()}


def _graph(doc: dict, status: dict) -> list:
    return [
        {"number": t["number"], "status": status[t["number"]], "blocked_by": list(t["blocked_by"])}
        for t in doc["tasks"]
    ]


def simulate(doc: dict, lanes: int, policy: str) -> tuple:
    """Unit-weight list scheduling: each tick, promote Planning tasks whose
    predecessors are all at Review, fill the free lanes by `policy`, and finish
    every running task. Returns (start order, makespan in ticks)."""
    status = {t["number"]: "Planning" for t in doc["tasks"]}
    deps = {t["number"]: list(t["blocked_by"]) for t in doc["tasks"]}
    order, ticks = [], 0
    while any(value != "Review" for value in status.values()):
        for number in status:
            if status[number] == "Planning" and all(status[d] == "Review" for d in deps[number]):
                status[number] = "Ready"
        if policy == "a7":
            picked = di.select_next_tasks(
                _graph(doc, status),
                "In Progress",
                schedule_facts=_schedule(doc),
                lanes=[],
                limit=lanes,
            )
        else:
            picked = sorted(n for n in status if status[n] == "Ready")[:lanes]
        assert picked, "a live graph must always have a startable task"
        order.extend(picked)
        ticks += 1
        for number in picked:
            status[number] = "Review"
    return order, ticks


# ---------------------------------------------------------------------------
# The frozen fixtures
# ---------------------------------------------------------------------------


def test_the_690_fixture_is_the_measured_graph():
    doc = _load("f690.json")
    assert len(doc["tasks"]) == 16
    assert sum(len(t["blocked_by"]) for t in doc["tasks"]) == 45
    numbers = {t["number"] for t in doc["tasks"]}
    assert all(set(t["blocked_by"]) <= numbers for t in doc["tasks"])


# ---------------------------------------------------------------------------
# TA-12 / TA-13 (AC1, AC2)
# ---------------------------------------------------------------------------


def test_ta12_the_690_chain_root_is_selected_no_later_than_third_at_one_lane():
    doc = _load("f690.json")
    order, makespan = simulate(doc, 1, "a7")
    assert order.index(697) + 1 <= 3, order  # T5 (#697), the head of the longest chain
    assert makespan == 16
    lowest, lowest_makespan = simulate(doc, 1, "lowest")
    assert lowest.index(697) + 1 == 6, "the baseline the spec measures against"
    assert lowest_makespan == makespan == 16


@pytest.mark.parametrize("lanes, structural", [(2, 9), (3, 7)])
def test_the_690_structural_makespan_matches_the_spec_baseline(lanes, structural):
    doc = _load("f690.json")
    assert simulate(doc, lanes, "a7")[1] == structural
    assert simulate(doc, lanes, "lowest")[1] == structural


@pytest.mark.parametrize("fixture", FIXTURES, ids=lambda p: p.stem)
@pytest.mark.parametrize("lanes", [1, 2, 3])
def test_ta13_a7_makespan_never_exceeds_lowest_number_order(fixture, lanes):
    doc = json.loads(fixture.read_text(encoding="utf-8"))
    assert simulate(doc, lanes, "a7")[1] <= simulate(doc, lanes, "lowest")[1]


def test_a7_strictly_beats_lowest_number_when_the_long_chain_is_numbered_last():
    doc = _load("chain-behind-low-numbers.json")
    assert simulate(doc, 2, "a7")[1] < simulate(doc, 2, "lowest")[1]


# ---------------------------------------------------------------------------
# The DD5 key
# ---------------------------------------------------------------------------


def _ready(*numbers, edges=()):
    tasks = {n: {"number": n, "status": "Ready", "blocked_by": []} for n in numbers}
    for blocked, blocking in edges:
        tasks.setdefault(blocked, {"number": blocked, "status": "Planning", "blocked_by": []})
        tasks[blocked]["blocked_by"].append(blocking)
    return sorted(tasks.values(), key=lambda t: t["number"])


def test_chain_length_outranks_descendants_and_number():
    # 9 heads a chain of 3; 1 has more direct descendants but a shorter chain.
    tasks = _ready(1, 9, edges=[(20, 1), (21, 1), (22, 1), (30, 9), (31, 30)])
    ranked = di.rank_ready_tasks(tasks, schedule_facts={})
    assert [r["task"] for r in ranked] == [9, 1]
    assert ranked[0]["key"] == {"chain": 3, "descendants": 2, "exposesDecision": False}
    assert ranked[1]["key"] == {"chain": 2, "descendants": 3, "exposesDecision": False}
    assert [r["rank"] for r in ranked] == [1, 2]


def test_descendants_break_a_chain_tie_then_a_declared_decision_then_the_number():
    tasks = _ready(5, 6, 7, 8, edges=[(40, 6), (41, 6), (42, 7)])
    ranked = di.rank_ready_tasks(tasks, schedule_facts={8: {"exposesDecision": True}})
    assert [r["task"] for r in ranked] == [6, 7, 8, 5]


def test_finished_tasks_do_not_lengthen_a_chain():
    tasks = [
        {"number": 1, "status": "Ready", "blocked_by": []},
        {"number": 2, "status": "Ready", "blocked_by": []},
        {"number": 3, "status": "Review", "blocked_by": [2]},
    ]
    ranked = di.rank_ready_tasks(tasks, schedule_facts={})
    assert [r["key"]["chain"] for r in ranked] == [1, 1]
    assert [r["task"] for r in ranked] == [1, 2]


def test_a_malformed_schedule_fact_is_read_as_false():
    tasks = _ready(1, 2)
    ranked = di.rank_ready_tasks(tasks, schedule_facts={2: {"exposesDecision": "yes"}, 1: None})
    assert [r["task"] for r in ranked] == [1, 2]


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------


def test_a_blocked_feature_selects_nothing_even_with_lanes_and_ready_tasks():
    tasks = _ready(1, 2)
    assert (
        di.select_next_tasks(tasks, "Blocked", schedule_facts={}, lanes=[{"task": 1}], limit=1)
        == []
    )


def test_tasks_with_a_lane_resume_first_and_consume_no_free_slot():
    tasks = _ready(1, 2, 3)
    tasks[2]["status"] = "In Progress"
    out = di.select_next_tasks(
        tasks, "In Progress", schedule_facts={}, lanes=[{"task": 3}], limit=1
    )
    assert out == [3, 1]


def test_limit_zero_only_resumes():
    tasks = _ready(1, 2)
    assert di.select_next_tasks(tasks, "In Progress", schedule_facts={}, lanes=[], limit=0) == []


def test_only_ready_tasks_are_candidates():
    tasks = [
        {"number": 1, "status": "Planning", "blocked_by": []},
        {"number": 2, "status": "Review", "blocked_by": []},
        {"number": 3, "status": "Backlog", "blocked_by": []},
        {"number": 4, "status": "Ready", "blocked_by": []},
    ]
    assert di.select_next_tasks(tasks, "In Progress", schedule_facts={}, lanes=[], limit=3) == [4]


def test_the_safe_predicate_skips_a_candidate_and_sees_what_was_chosen():
    tasks = _ready(1, 2, 3)
    seen = []

    def safe(task, chosen):
        seen.append((task, tuple(chosen)))
        return task != 1

    out = di.select_next_tasks(
        tasks, "In Progress", schedule_facts={}, lanes=[], limit=2, safe=safe
    )
    assert out == [2, 3]
    assert seen == [(1, ()), (2, ()), (3, (2,))]


def test_selection_is_deterministic_under_shuffled_input():
    doc = _load("f690.json")
    status = {t["number"]: "Ready" for t in doc["tasks"]}
    base = di.select_next_tasks(
        _graph(doc, status), "In Progress", schedule_facts={}, lanes=[], limit=16
    )
    rng = random.Random(710)
    for _ in range(20):
        graph = _graph(doc, status)
        rng.shuffle(graph)
        for task in graph:
            rng.shuffle(task["blocked_by"])
        again = di.select_next_tasks(graph, "In Progress", schedule_facts={}, lanes=[], limit=16)
        assert again == base


# ---------------------------------------------------------------------------
# `next_task_to_run` is the thin one-lane wrapper
# ---------------------------------------------------------------------------


def test_next_task_to_run_takes_the_first_a7_candidate_on_the_690_frontier():
    doc = _load("f690.json")
    status = {t["number"]: "Planning" for t in doc["tasks"]}
    status[692] = "Review"
    for number in (693, 694, 696, 697):
        status[number] = "Ready"
    # Lowest-number order would take T1 (#693); T2 (#694) heads a 5-task chain
    # with 8 descendants.
    assert di.next_task_to_run(_graph(doc, status), "In Progress") == 694


def test_next_task_to_run_still_resumes_in_progress_first_and_halts_when_blocked():
    tasks = _ready(1, 2)
    tasks[1]["status"] = "In Progress"
    assert di.next_task_to_run(tasks, "In Progress") == 2
    assert di.next_task_to_run(tasks, "Blocked") is None
    assert di.next_task_to_run([], "In Progress") is None


# ---------------------------------------------------------------------------
# The `dia-task-lane` reason record
# ---------------------------------------------------------------------------

BASE = "a" * 40


def test_the_task_lane_record_carries_rank_frontier_key_and_limit():
    """#798: the lane record carries no claim (claims are retired)."""
    tasks = _ready(3, 4, edges=[(9, 4)])
    ranked = di.rank_ready_tasks(tasks, schedule_facts={})
    record = di.task_lane_record(
        feature=710,
        task=4,
        base_revision=BASE,
        ranked=ranked,
        max_parallel_tasks=1,
    )
    assert record == {
        "v": 1,
        "feature": 710,
        "task": 4,
        "baseRevision": BASE,
        "rank": 1,
        "frontier": [4, 3],
        "key": {"chain": 2, "descendants": 1, "exposesDecision": False},
        "maxParallelTasks": 1,
    }
    body = di.build_task_lane_comment(record)
    assert body.startswith("```dia-task-lane\n")


@pytest.mark.parametrize(
    "override",
    [{"task": 99}, {"base_revision": "HEAD"}, {"max_parallel_tasks": 4}],
)
def test_the_task_lane_record_refuses_what_it_cannot_state_truthfully(override):
    ranked = di.rank_ready_tasks(_ready(3), schedule_facts={})
    kwargs = {
        "feature": 710,
        "task": 3,
        "base_revision": BASE,
        "ranked": ranked,
        "max_parallel_tasks": 1,
    }
    kwargs.update(override)
    with pytest.raises(di.ImplementError):
        di.task_lane_record(**kwargs)
