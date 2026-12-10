"""#710 T2 / absorbed T26 (A4, AR4, VR) — the canonical review brief and the review-quality gates.

`skills/_shared/task-review-brief.md` is the ONLY reviewer brief. The coordinator fills its slots
with `dia_implement.fill_task_review_brief`, which refuses any missing input (A4's input list) and
appends nothing. The deterministic, release-blocking review-quality set TA-14:

a. the fill function refuses any missing required input slot;
b. the brief carries no identical-rerun obligation and says proven nodes are not re-executed;
c. it explicitly permits targeted or adversarial execution with a recorded reason;
d. the `dia-task-review` consistency matrix is enforced.

TA-7 / TA-8: the replayed fixture 10 (reviewer first pass versus correction re-review, scripted
findings): a PASS never opens a correction, and an unreasoned re-execution voids the review.
(#798: TA-14e and TA-9, the seeded-defect fixtures and trial of the deleted `dia_validate`, and the
`reviewer_reexecutions` count of the deleted benchmark are retired.) No network or clock.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
ROOT = GOV_DIR.parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_envelope as de  # noqa: E402
import dia_implement as di  # noqa: E402
from dia_markers import build_marker  # noqa: E402

BRIEF = ROOT / "skills" / "_shared" / "task-review-brief.md"
PROPORTIONALITY = ROOT / "skills" / "_shared" / "proportionality.md"

#: The reviewer inputs (#798 r5, kernel A7.2): the scope SHA, the task body, the Feature
#: head and verified evidence, plus the diff and the inherited failures. The retired
#: validation-pass, bridge, guard and residual slots are gone.
A4_INPUT_SLOTS = {
    "taskBody",
    "spec",
    "scopeRevision",
    "featureHead",
    "diff",
    "evidence",
    "inheritedFailures",
}


def _fn(module, name):
    assert hasattr(module, name), (
        f"{module.__name__}.{name} does not exist — the canonical review brief and the "
        "review-quality gates (A4, TA-14) are not implemented"
    )
    return getattr(module, name)


def _norm(text):
    for src, dst in (("’", "'"), ("—", "-"), ("–", "-"), ("`", "")):
        text = text.replace(src, dst)
    return " ".join(text.lower().split())


def _brief():
    assert BRIEF.is_file(), "skills/_shared/task-review-brief.md (the canonical brief) is missing"
    return BRIEF.read_text(encoding="utf-8")


def _inputs():
    slots = _fn(di, "REVIEW_BRIEF_SLOTS")
    return {slot: f"<{slot} value>" for slot in slots}


# ---------------------------------------------------------------------------
# TA-14a — the fill function refuses any missing required input slot
# ---------------------------------------------------------------------------


def test_ta14a_the_slots_cover_every_a4_input():
    slots = set(_fn(di, "REVIEW_BRIEF_SLOTS"))
    assert A4_INPUT_SLOTS <= slots
    placeholders = set(re.findall(r"\{\{(\w+)\}\}", _brief()))
    assert placeholders == slots, "the template and the fill function must agree exactly"


def test_ta14a_a_complete_fill_leaves_no_slot_and_appends_nothing():
    filled = _fn(di, "fill_task_review_brief")(_brief(), _inputs())
    assert "{{" not in filled and "}}" not in filled
    for value in _inputs().values():
        assert value in filled
    template_without_slots = re.sub(r"\{\{\w+\}\}", "", _brief())
    filled_without_values = filled
    for value in _inputs().values():
        filled_without_values = filled_without_values.replace(value, "")
    assert filled_without_values == template_without_slots


@pytest.mark.parametrize("slot", sorted(A4_INPUT_SLOTS | {"reviewedRevision", "scope"}))
def test_ta14a_a_missing_or_empty_input_is_refused(slot):
    fill = _fn(di, "fill_task_review_brief")
    missing = _inputs()
    del missing[slot]
    with pytest.raises(di.ImplementError):
        fill(_brief(), missing)
    for empty in ("", "   ", None):
        with pytest.raises(di.ImplementError):
            fill(_brief(), dict(_inputs(), **{slot: empty}))


def test_ta14a_an_unknown_input_or_a_foreign_template_is_refused():
    fill = _fn(di, "fill_task_review_brief")
    with pytest.raises(di.ImplementError):
        fill(_brief(), dict(_inputs(), extraObligation="also run the whole suite"))
    with pytest.raises(di.ImplementError):
        fill(_brief() + "\n{{somethingElse}}\n", _inputs())
    with pytest.raises(di.ImplementError):
        fill(_brief().replace("{{diff}}", ""), _inputs())


# ---------------------------------------------------------------------------
# TA-14b / c — no identical-rerun obligation; targeted and adversarial execution permitted
# ---------------------------------------------------------------------------

RERUN_OBLIGATIONS = (
    "run the named tests yourself",
    "re-run the named tests",
    "rerun the named tests",
    "re-run each named test",
    "run each named test",
    "re-run the focused tests",
    "run the focused tests yourself",
    "re-execute every",
    "run the full suite",
    "run the repo-wide suite",
)


def test_ta14b_the_brief_carries_no_identical_rerun_obligation():
    text = _norm(_brief())
    for phrase in RERUN_OBLIGATIONS:
        assert phrase not in text, f"the canonical brief must not oblige {phrase!r}"
    assert "do not re-run what the evidence already shows green at this revision" in text


def test_ta14c_targeted_and_adversarial_execution_is_permitted_with_a_reason():
    text = _norm(_brief())
    assert "run any targeted or adversarial test that reading cannot settle" in text
    assert "record each in reexecuted with its reason" in text


def test_the_brief_links_the_standing_rules_and_states_the_ambiguity_rule():
    text = _norm(_brief())
    assert "skills/_shared/proportionality.md" in text
    assert "ambiguity fails closed" in text
    for trigger in de.CORRECTION_TRIGGERS:
        assert trigger in text


def test_proportionality_gains_the_one_sentence_as_a_prohibition():
    text = _norm(PROPORTIONALITY.read_text(encoding="utf-8"))
    sentence = (
        "identical re-execution of a node the evidence already shows green at the reviewed "
        "revision is not a review obligation"
    )
    assert text.count(sentence) == 1
    assert "four rules follow, stated as prohibitions" in text


def test_the_brief_is_a_shared_reference_page_not_an_installed_skill():
    text = _brief()
    assert not text.startswith("---\n")
    assert "not an installed skill" in text.lower()
    assert not (ROOT / ".claude" / "skills" / "task-review-brief").exists()


def test_the_brief_is_the_only_reviewer_brief():
    # C9 / A4: no second reviewer brief exists beside the canonical one.
    briefs = [p.name for p in (ROOT / "skills").rglob("*review*brief*.md")]
    assert briefs == ["task-review-brief.md"]


# ---------------------------------------------------------------------------
# TA-14d — the consistency matrix is enforced (deterministic)
# ---------------------------------------------------------------------------

REV = "a" * 40


def _envelope(verdict, findings, **extra):
    payload = {
        "v": 1,
        "feature": 710,
        "task": 712,
        "taskKey": "T2",
        "reviewedRevision": REV,
        "scope": "full",
        "basis": {"priorReviewComment": None, "deltaFrom": None},
        "verdict": verdict,
        "findings": findings,
        "reexecuted": [],
        "reviewerAgentId": "dia-f710-t2-rev",
    }
    payload.update(extra)
    return build_marker("dia-task-review", payload)


TRIGGER = {"id": "F1", "trigger": "blocking", "owner": None, "summary": "s"}
NON_TRIGGER = {"id": "F1", "trigger": None, "owner": "verify", "summary": "s"}


@pytest.mark.parametrize(
    "verdict,findings,ok",
    [
        ("PASS", [], True),
        ("PASS", [NON_TRIGGER], True),
        ("PASS", [TRIGGER], False),
        ("CHANGES_REQUIRED", [TRIGGER], True),
        ("CHANGES_REQUIRED", [NON_TRIGGER], False),
        ("CHANGES_REQUIRED", [], False),
    ],
)
def test_ta14d_the_consistency_matrix_is_enforced(verdict, findings, ok):
    outcome = di.classify_task_review(_envelope(verdict, findings))
    assert (outcome["review"] is not None) is ok
    if not ok:
        assert outcome["consumesBudget"] is False and outcome["usable"] is False


# ---------------------------------------------------------------------------
# TA-7 / TA-8 — replayed fixture 10: reviewer first pass versus correction re-review
# ---------------------------------------------------------------------------

V0, R0, V1, R1 = "1" * 40, "2" * 40, "3" * 40, "4" * 40
LANE_RECORD = {
    "state": "active",
    "coordinatorId": "dia-f710-coord",
    "implementationAgentId": "dia-f710-t2-impl",
    "reviewerAgentId": "dia-f710-t2-rev",
}

#: Fixture 10, scripted: a first pass with a non-trigger and a trigger finding, then a
#: correction-delta re-review PASS carrying only the non-trigger finding. A second task's first
#: pass is a PASS with only non-trigger findings. Reviewer prose is replayed, never regenerated.
#: The data is `fixtures/f710/sim/f10_reviews.json`; its revision tokens bind to this test's
#: revisions.
F10_REVIEWS = Path(__file__).resolve().parent / "fixtures" / "f710" / "sim" / "f10_reviews.json"
_F10 = json.loads(F10_REVIEWS.read_text(encoding="utf-8"))
_TOKENS = {"R0": R0, "R1": R1}
PROVEN = list(_F10["provenNodes"])
FIXTURE_10 = [
    {
        **step,
        "revision": _TOKENS[step["revision"]],
        "basis": {
            **step["basis"],
            "deltaFrom": _TOKENS.get(step["basis"]["deltaFrom"], step["basis"]["deltaFrom"]),
        },
    }
    for step in _F10["reviews"]
]


def _scripted(step):
    return _envelope(
        step["verdict"],
        step["findings"],
        reviewedRevision=step["revision"],
        scope=step["scope"],
        basis=step["basis"],
        reexecuted=step["reexecuted"],
    )


def test_ta7_replayed_fixture_10():
    corrections_by_pass, record = 0, dict(LANE_RECORD)
    for step in FIXTURE_10:
        lane = {"currentTaskRevision": step["revision"], "siblingTasks": _F10["siblingTasks"]}
        outcome = di.classify_task_review(_scripted(step), lane=lane)
        assert outcome["review"] is not None, outcome["reason"]
        if outcome["verdict"] == "PASS" and outcome["opensCorrection"]:
            corrections_by_pass += 1
        if outcome["opensCorrection"]:
            di.assert_correction_permitted(record, problem_id=outcome["problemId"])
            record = di.apply_reservation_transition(
                record, "correcting", problem_id=outcome["problemId"]
            )
            record = di.apply_reservation_transition(record, "active")
            record = di.assign_reviewer(record, "dia-f710-t2-rev2")
    assert corrections_by_pass == 0  # TA-7
    assert record["correctionAttempts"] == 1  # the one trigger opened exactly one cycle


def test_ta8_an_unreasoned_reexecution_is_never_usable():
    step = dict(FIXTURE_10[1], reexecuted=[{"node": PROVEN[0], "reason": ""}])
    outcome = di.classify_task_review(_scripted(step), lane={"currentTaskRevision": R1})
    assert outcome["review"] is None and outcome["action"] == "reappoint-reviewer"
