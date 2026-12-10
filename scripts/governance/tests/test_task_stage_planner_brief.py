"""The implementation brief offers the task-stage planner as advisory and never as a replacement."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BRIEF = (ROOT / "skills/_shared/task-implementation-brief.md").read_text(encoding="utf-8")


def test_brief_offers_the_planner_as_advisory_with_a_safe_fallback():
    flat = " ".join(BRIEF.split())
    assert "smallest sufficient tests" in flat
    assert "optional assistance" in flat
    assert "demonstrated as a problem" in flat
    assert "<planner tool> plan" in BRIEF
    assert "run your declared tests as usual" in flat


def test_brief_keeps_required_tests_and_gates_out_of_reuse():
    assert "never to a required test or another task's run" in BRIEF
    assert "never replaces K2, A9.1, K4 or Final acceptance" in BRIEF


@pytest.mark.skipif(
    not (Path(__file__).resolve().parents[3] / "tools" / "task-stage-testing").is_dir(),
    reason="the task-stage planner tool is a DIA tools/ script that is not part of this package",
)
def test_planner_the_brief_names_exists():
    assert (ROOT / "tools/task-stage-testing/task_stage_testing.py").is_file()
