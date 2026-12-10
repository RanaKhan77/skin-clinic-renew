"""#710 T4 / absorbed T4 (A7, D1/B10) — the planning markers. (#798: the `dia-claims` marker
and its universal-claim reading are retired with claim management.)

* `dia-schedule` (task body): ``{v, exposesDecision}`` (A7). Absent or malformed reads ``False``.
* `dia-concurrency` (design slot, `tech-spec.md`): ``{v, maxParallelTasks ∈ {1, 2, 3}}`` (D1).
  Absent or malformed reads ``1``.

Every marker goes through the one `dia_markers` parser. An out-of-set value is refused on WRITE;
on READ a malformed block maps to the fail-closed default (AC1, AC2). The `task-plan` skill emits
an optional `dia-schedule` in every task body (AC3).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
REPO = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_definition as dd  # noqa: E402
from dia_markers import build_marker  # noqa: E402


def _fn(name):
    assert hasattr(dd, name), (
        f"dia_definition.{name} does not exist — the #710 planning-marker mechanism "
        "(B3 / A7 / D1) is not implemented"
    )
    return getattr(dd, name)


def _body(tag, payload, prose="Task body."):
    return prose + "\n\n" + build_marker(tag, payload) + "\n"


# ---------------------------------------------------------------------------
# AC1 — dia-schedule round trip, refusal on write, fail-closed default on read
# ---------------------------------------------------------------------------


def test_ac1_schedule_round_trip_and_default():
    build, extract = _fn("build_dia_schedule_block"), _fn("extract_dia_schedule")
    assert extract(build(True)) is True
    assert extract(build(False)) is False
    assert extract("no schedule") is False


@pytest.mark.parametrize("value", [1, 0, "true", None])
def test_ac1_a_non_boolean_schedule_is_refused_on_write_and_false_on_read(value):
    with pytest.raises(dd.DefinitionError):
        _fn("build_dia_schedule_block")(value)
    body = _body("dia-schedule", {"v": 1, "exposesDecision": value})
    assert _fn("extract_dia_schedule")(body) is False


def test_ac1_a_schedule_with_a_foreign_field_is_false_on_read():
    body = _body("dia-schedule", {"v": 1, "exposesDecision": True, "priority": 9})
    assert _fn("extract_dia_schedule")(body) is False


# ---------------------------------------------------------------------------
# AC2 — dia-concurrency: absent reads 1; 4 or 0 is refused
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("n", [1, 2, 3])
def test_ac2_concurrency_round_trip(n):
    block = _fn("build_dia_concurrency_block")(n)
    assert _fn("extract_dia_concurrency")("# Tech spec\n\n" + block) == n


def test_ac2_absent_concurrency_reads_one():
    assert _fn("extract_dia_concurrency")("# A tech spec with no concurrency block") == 1


@pytest.mark.parametrize("n", [0, 4, -1, True, 2.0, "2", None])
def test_ac2_an_out_of_set_limit_is_refused_on_write(n):
    with pytest.raises(dd.DefinitionError):
        _fn("build_dia_concurrency_block")(n)


@pytest.mark.parametrize(
    "payload",
    [
        {"v": 1, "maxParallelTasks": 4},
        {"v": 1, "maxParallelTasks": 0},
        {"v": 2, "maxParallelTasks": 2},
        {"v": 1, "maxParallelTasks": 2, "raise": True},
        {"v": 1, "maxParallelTasks": True},
    ],
)
def test_ac2_a_malformed_limit_reads_the_fail_closed_one(payload):
    assert _fn("extract_dia_concurrency")(_body("dia-concurrency", payload)) == 1


def test_ac2_an_ambiguous_design_slot_reads_one():
    text = _body("dia-concurrency", {"v": 1, "maxParallelTasks": 3}) + build_marker(
        "dia-concurrency", {"v": 1, "maxParallelTasks": 2}
    )
    assert _fn("extract_dia_concurrency")(text) == 1


def test_markers_use_the_one_parser():
    src = (GOV_DIR / "dia_definition.py").read_text(encoding="utf-8")
    for tag in ("dia-schedule", "dia-concurrency"):
        assert f'"{tag}"' in src
    region = src.split("DIA_SCHEDULE_TAG = ", 1)[1].split("def extract_dia_concurrency", 1)[0]
    assert "json.loads" not in region


# ---------------------------------------------------------------------------
# AC3 — the task-plan skill emits the markers
# ---------------------------------------------------------------------------


def test_ac3_task_plan_emits_the_optional_schedule():
    skill = (REPO / "skills" / "task-plan" / "SKILL.md").read_text(encoding="utf-8")
    assert "dia_definition.build_dia_schedule_block" in skill
