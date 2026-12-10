"""#710 T6 / absorbed T29 (B1–B11 wiring, HD, C4, C9) — the canonical coordinator skill for
parallel lanes, and the lean-spec supersession notes.

Static skill tests over `skills/implement/SKILL.md`, plus the pure functions the skill names for
the rules it states (so a sentence cannot drift from the behaviour it describes).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_implement as di  # noqa: E402
import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402

IMPLEMENT = ROOT / "skills" / "implement" / "SKILL.md"
LEAN_SPEC = ROOT / "Docs" / "governance" / "dia-workflow-lean-technical-spec.md"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _norm(text: str) -> str:
    for src, dst in (("—", "-"), ("–", "-"), ("’", "'"), ("→", "->")):
        text = text.replace(src, dst)
    return " ".join(text.lower().split())


@pytest.mark.parametrize(
    "step", ["start-lane", "reanchor", "appoint-reviewer", "enqueue", "integrate"]
)
def test_ac18_and_the_pure_hold_says_the_same(step):
    assert di.coordinator_step_permitted(step, feature_status="Blocked") is False
    assert di.coordinator_step_permitted(step, feature_status="In Progress") is True
    assert (
        di.integration_step(
            {"integrationQueue": [1], "lanes": [{"task": 1, "baseRevision": "a" * 40}]},
            busy_tasks=(),
            feature_head="a" * 40,
            feature_status="Blocked",
        )["action"]
        == "none"
    )


# ---------------------------------------------------------------------------
# AC19 — raising the limit is never a coordinator action
# ---------------------------------------------------------------------------


def test_ac20_c4_the_single_lane_decisions_reduce():
    lane = {"task": 7, "baseRevision": "a" * 40, "state": "active"}
    record = {"integrationQueue": [7], "lanes": [lane], "maxParallelTasks": 1}
    step = di.integration_step(
        record, busy_tasks=(), feature_head="a" * 40, feature_status="In Progress"
    )
    assert step == {"action": "integrate", "task": 7}


# ---------------------------------------------------------------------------
# The rest of the wiring: queue, re-anchor, RED anchor, B11; and C9 / catalogue
# ---------------------------------------------------------------------------


def test_c9_the_lean_spec_carries_the_supersession_notes_in_place():
    text = _read(LEAN_SPEC)
    for heading, nxt in (("### 2.4 `implement`", "### 2.5"), ("### 13.1 Resume", "### 13.2")):
        section = text[text.index(heading) : text.index(nxt)]
        assert "Supersession note (Feature #710" in section, heading
        assert "lanes" in section
    assert text.count("Supersession note (Feature #710") == 2


def test_the_catalogue_stays_at_seven_and_the_workflow_validates():
    assert len(inst.SKILLS) == 7
    assert inst.SKILLS == vw.SEVEN_LEAN
    assert vw.run_checks() == []
