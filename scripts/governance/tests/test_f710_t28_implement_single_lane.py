"""#710 T5 (planning unit T28) — the canonical single-lane `implement` skill and
`implementation-repair` (A1–A10, A14 wiring; D2, D3, D4; C9), and carry-forward
`714-5897692833-F2` (the review is recorded through `dia_lock.record_review` only).

Static skill tests: the canonical instruction text carries every Package A rule in the
executable order, so no session-local brief can reintroduce the old behaviour.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import install_skills as inst  # noqa: E402
import validate_workflow as vw  # noqa: E402

SKILLS = ROOT / "skills"
IMPLEMENT = SKILLS / "implement" / "SKILL.md"
REPAIR = SKILLS / "_shared" / "implementation-repair.md"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _norm(text: str) -> str:
    for src, dst in (("—", "-"), ("–", "-"), ("’", "'")):
        text = text.replace(src, dst)
    return " ".join(text.lower().split())


RETIRED_RECORDING = (
    re.compile(r"record_review_outcome\(\s*record,\s*passed="),
    re.compile(r"passed=True"),
    re.compile(r"reviewed_task_revision="),
    re.compile(r"updates=\{\s*\"reviewPassed\""),
    re.compile(r"\"reviewedTaskRevision\":\s*<"),
)


@pytest.mark.parametrize("pattern", RETIRED_RECORDING, ids=lambda p: p.pattern)
def test_f2_no_skill_instructs_the_retired_review_recording(pattern):
    offenders = [
        path.relative_to(ROOT).as_posix()
        for path in sorted(SKILLS.rglob("*.md"))
        if pattern.search(_read(path))
    ]
    assert offenders == [], offenders


TA7 = "a pass with only non-trigger findings opens no correction"


@pytest.mark.parametrize("path", [IMPLEMENT, REPAIR], ids=["implement", "repair"])
def test_ta7_a_pass_with_only_non_trigger_findings_opens_no_correction(path):
    assert TA7 in _norm(_read(path))


def test_the_tier_rules_are_linked_not_restated():
    text = _read(IMPLEMENT)
    assert "skills/_shared/task-implementation-brief.md" in text
    assert "skills/_shared/task-review-brief.md" in text
    assert "skills/_shared/proportionality.md" in text


def test_the_catalogue_stays_at_seven_and_the_workflow_validates():
    assert len(inst.SKILLS) == 7
    assert inst.SKILLS == vw.SEVEN_LEAN
    assert vw.run_checks() == []
