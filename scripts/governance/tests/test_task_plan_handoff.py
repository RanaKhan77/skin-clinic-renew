"""The `task-plan` planning handoff is clear, points to the guide, and prescribes no outcome.

Intentional wording difference from DIA: DIA's `task-plan` Outputs only say the package id is
"communicated to the human"; this package fixes the shape of that handoff so the Feature number,
the package id and the human's four ordered actions are unambiguous. No stage, gate, review
contract or invocation setting changes.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "skills" / "task-plan" / "SKILL.md"
GUIDE = ROOT / "Docs" / "governance" / "chatgpt-playbooks" / "planning-review-guide.md"


def _skill() -> str:
    return SKILL.read_text(encoding="utf-8").replace("\r\n", "\n")


def _outputs() -> str:
    text = _skill()
    return text[text.index("## Outputs") : text.index("## Stop conditions")]


def _handoff() -> str:
    blocks = re.findall(r"```text\n(.*?)\n  ```", _outputs(), re.S)
    assert len(blocks) == 1, "expected exactly one handoff block in the Outputs section"
    return re.sub(r"(?m)^  ", "", blocks[0])


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def test_the_handoff_begins_with_the_feature_and_shows_the_package_id_labelled():
    handoff = _handoff()
    assert handoff.startswith("Feature #<N> is ready for planning review.")
    assert "Planning package ID (use as reviewedRevision): <64-hex package id>" in handoff


def test_the_handoff_gives_four_ordered_human_actions():
    handoff = _handoff()
    steps = re.findall(r"(?m)^(\d)\. ", handoff)
    assert steps == ["1", "2", "3", "4"]
    flat = _flat(handoff)
    order = [
        flat.index("Request the independent planning review"),
        flat.index("Post ChatGPT's complete reply, unchanged, as a comment on Feature #<N>"),
        flat.index("After you have considered and resolved its findings"),
        flat.index("Only when the planning gate accepts that decision"),
    ]
    assert order == sorted(order)
    assert "planning-review-guide.md" in flat
    assert "separate dia-decision" in flat
    assert "invoke it yourself: Implement Feature #<N> (/implement <N>)" in flat


def test_the_handoff_explains_that_a_changed_package_needs_a_new_review_and_decision():
    flat = _flat(_handoff())
    assert "If the PRD, the tech spec or any task changes" in flat
    assert "no longer cover the package" in flat and "repeat steps 1 to 3 with the new ID" in flat


def test_the_human_facing_handoff_carries_no_fingerprint_sha_or_verdict_content():
    handoff = _handoff()
    assert not re.search(r"[0-9a-f]{7,}", handoff.replace("<64-hex package id>", ""))
    for forbidden in ("fingerprint", "verdict", "suggestions", '"pass"', "approved", "S1"):
        assert forbidden not in handoff, forbidden


def test_the_outputs_forbid_prescribing_a_verdict_implying_authorization_or_auto_invoking():
    flat = _flat(_outputs())
    assert "omits the task-plan fingerprint and the commit SHAs unless one explains an actual blocker" in flat
    assert "never states or suggests the review's verdict or suggestion IDs" in flat
    assert "never implies that a ChatGPT verdict" in flat and "alone authorizes implementation" in flat
    assert "never invokes `implement` or any other skill" in flat
    assert "the human types each command" in flat


def test_the_detailed_steps_live_in_the_guide_and_are_not_duplicated_in_the_skill():
    assert GUIDE.is_file()
    skill = _skill()
    assert "gh issue comment" not in skill and "--body-file" not in skill
    assert "dia-review" not in _handoff() and "```dia-" not in skill


def test_the_fingerprint_and_package_id_computation_and_the_invocation_setting_are_unchanged():
    skill = _skill()
    assert "compute_task_plan_fingerprint" in skill and "compute_planning_package_id" in skill
    assert "consumes **no** planning decision" in _flat(skill)
    frontmatter = skill.split("\n---", 1)[0]
    assert "disable-model-invocation: true" in frontmatter
