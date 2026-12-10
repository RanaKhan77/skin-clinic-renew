"""#710 T2 / absorbed T5 (A3, D4, A5 SCOPE_ESCALATION) — the task-review envelope.

The reviewer returns exactly one `dia-task-review` block. `dia_envelope.parse_task_review`
validates it strictly: a closed field set, the closed `CORRECTION_TRIGGERS` vocabulary, finding
ids, owners and scopes, and the consistency rule — PASS iff zero trigger findings,
CHANGES_REQUIRED iff at least one, SCOPE_ESCALATION with no findings and a strictly wider
`requestedScope`. An inconsistent envelope is unusable and spends no correction budget.

`dia-coordinator-finding` can only ADD a trigger; `dia-classification-override` is honoured from
a human owner only, newest-wins per (review, finding); `dia_implement.effective_review_outcome`
applies both, purely.

Frozen comment dicts stand in for `dia_gh.list_issue_comments` output. No network, GitHub or clock.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

GOV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOV_DIR))

import dia_envelope as de  # noqa: E402
import dia_implement as di  # noqa: E402
from dia_markers import build_marker  # noqa: E402

REV = "a" * 40
OTHER_REV = "b" * 40
OWNER = "product-owner"
BOT = "coordinator-bot"
FEATURE = 710
TASK = 712
SIBLINGS = (711, 713, 714)
REVIEW_COMMENT = 5900000001
REPOSITORY = "example-org/example-repo"


def _fn(module, name):
    """The mechanism under test, looked up per test so its absence is a behavioural failure."""
    assert hasattr(module, name), (
        f"{module.__name__}.{name} does not exist — the task-review envelope mechanism "
        "(A3/D4) is not implemented"
    )
    return getattr(module, name)


def _finding(fid="F1", trigger=None, owner="verify", summary="a finding"):
    return {"id": fid, "trigger": trigger, "owner": owner, "summary": summary}


def _review(**over):
    base = {
        "v": 1,
        "feature": FEATURE,
        "task": TASK,
        "taskKey": "T2",
        "reviewedRevision": REV,
        "scope": "full",
        "basis": {"priorReviewComment": None, "deltaFrom": None},
        "verdict": "PASS",
        "findings": [],
        "reexecuted": [],
        "reviewerAgentId": "agent-f1-t2-rev",
    }
    base.update(over)
    return base


def _body(payload, tag="dia-task-review"):
    return "Independent review.\n\n" + build_marker(tag, payload)


def _lane(**over):
    lane = {
        "feature": FEATURE,
        "task": TASK,
        "siblingTasks": list(SIBLINGS),
        "currentTaskRevision": REV,
        "record": {
            "coordinatorId": "agent-f1-coord",
            "implementationAgentId": "agent-f1-t2-impl",
        },
    }
    lane.update(over)
    return lane


def _parse(payload, **lane_over):
    return _fn(de, "parse_task_review")(_body(payload), lane=_lane(**lane_over))


def _comment(cid, body, author=OWNER, edited=False):
    created = "2026-09-29T10:00:00Z"
    return {
        "id": cid,
        "author_login": author,
        "created_at": created,
        "updated_at": "2026-09-29T11:00:00Z" if edited else created,
        "body": body,
        # #714 F4: the API's own comment->issue association (dia-decision provenance).
        "issue_url": f"https://api.github.com/repos/{REPOSITORY}/issues/{TASK}",
    }


# ---------------------------------------------------------------------------
# Closed sets (inv#74 governed widening)
# ---------------------------------------------------------------------------


def test_the_trigger_vocabulary_is_the_closed_set_of_seven():
    assert _fn(de, "CORRECTION_TRIGGERS") == (
        "blocking",
        "production-correctness",
        "security-privacy",
        "unmet-acceptance-criterion",
        "invariant-violation",
        "architecture-contradiction",
        "false-evidence",
    )
    assert _fn(de, "TASK_REVIEW_VERDICTS") == ("PASS", "CHANGES_REQUIRED", "SCOPE_ESCALATION")
    assert _fn(de, "REVIEW_SCOPES") == (
        "full",
        "correction-delta",
        "reanchor-delta",
        "reanchor-interaction",
    )


def test_the_released_envelopes_are_unchanged():
    # AC16 / Contracts: `dia-review` and `dia-decision` are not touched by this Feature.
    assert de.REVIEW_TYPES == {"planning", "task", "discovered-bugs", "final-acceptance"}
    assert de.VERDICTS == {"pass", "changes-requested", "blocked"}
    assert de.REQUIRED_REVIEW_FIELDS == {
        "v",
        "reviewType",
        "subject",
        "reviewedRevision",
        "verdict",
        "suggestions",
    }
    legacy = (
        "```dia-review\n"
        '{"v": 1, "reviewType": "task", "subject": 712, "reviewedRevision": "x", '
        '"verdict": "pass", "suggestions": []}\n```'
    )
    assert de.parse_dia_review(legacy)["verdict"] == "pass"
    # A task-review block is not a dia-review block, and vice versa.
    assert de.parse_dia_review(_body(_review())) is None
    assert _fn(de, "parse_task_review")(legacy) is None


# ---------------------------------------------------------------------------
# AC1 — the full consistency matrix (verdict x trigger / non-trigger / none)
# ---------------------------------------------------------------------------

FINDING_SHAPES = {
    "trigger": [_finding("F1", trigger="production-correctness", owner=None)],
    "non-trigger": [_finding("F1", owner={"task": 713})],
    "none": [],
    "mixed": [
        _finding("F1", owner="verify"),
        _finding("F2", trigger="unmet-acceptance-criterion", owner=None),
    ],
}

CONSISTENT = {
    ("PASS", "non-trigger"),
    ("PASS", "none"),
    ("CHANGES_REQUIRED", "trigger"),
    ("CHANGES_REQUIRED", "mixed"),
    ("SCOPE_ESCALATION", "none"),
}


@pytest.mark.parametrize("verdict", ["PASS", "CHANGES_REQUIRED", "SCOPE_ESCALATION"])
@pytest.mark.parametrize("shape", sorted(FINDING_SHAPES))
def test_ac1_the_consistency_matrix(verdict, shape):
    payload = _review(verdict=verdict, findings=FINDING_SHAPES[shape])
    if verdict == "SCOPE_ESCALATION":
        payload["requestedScope"] = "full"
        payload["scope"] = "correction-delta"
        payload["basis"] = {"priorReviewComment": REVIEW_COMMENT, "deltaFrom": OTHER_REV}
    if (verdict, shape) in CONSISTENT:
        parsed = _parse(payload)
        assert parsed["verdict"] == verdict
    else:
        with pytest.raises(de.EnvelopeError):
            _parse(payload)


def test_ac1_an_inconsistent_envelope_is_unusable_and_spends_no_budget():
    classify = _fn(di, "classify_task_review")
    body = _body(_review(verdict="PASS", findings=FINDING_SHAPES["trigger"]))
    record = {"state": "active", "correctionProblemId": "blocking:F9", "correctionAttempts": 1}
    outcome = classify(body, lane=_lane())
    assert outcome["review"] is None
    assert outcome["usable"] is False
    assert outcome["opensCorrection"] is False
    assert outcome["consumesBudget"] is False
    assert outcome["problemIds"] == []
    assert outcome["action"] == "reappoint-reviewer"
    assert "inconsistent" in outcome["reason"] or "PASS" in outcome["reason"]
    # Nothing was consumed: the durable budget pair is exactly as before.
    assert record == {
        "state": "active",
        "correctionProblemId": "blocking:F9",
        "correctionAttempts": 1,
    }


def test_ac1_a_missing_envelope_is_unusable_too():
    outcome = _fn(di, "classify_task_review")("LGTM, no block here", lane=_lane())
    assert outcome["usable"] is False and outcome["consumesBudget"] is False
    assert outcome["action"] == "reappoint-reviewer"


def test_scope_escalation_is_not_usable_opens_no_correction_and_names_the_wider_scope():
    payload = _review(
        verdict="SCOPE_ESCALATION",
        scope="correction-delta",
        basis={"priorReviewComment": REVIEW_COMMENT, "deltaFrom": OTHER_REV},
        requestedScope="full",
    )
    outcome = _fn(di, "classify_task_review")(_body(payload), lane=_lane())
    assert outcome["verdict"] == "SCOPE_ESCALATION"
    assert outcome["usable"] is False
    assert outcome["opensCorrection"] is False
    assert outcome["consumesBudget"] is False
    assert outcome["requestedScope"] == "full"
    assert outcome["action"] == "reappoint-reviewer"


@pytest.mark.parametrize(
    "scope,requested,ok",
    [
        ("correction-delta", "full", True),
        ("correction-delta", "correction-delta", False),
        ("correction-delta", "reanchor-delta", False),
        ("reanchor-delta", "reanchor-interaction", True),
        ("reanchor-delta", "full", True),
        ("reanchor-interaction", "full", True),
        ("reanchor-interaction", "reanchor-delta", False),
        ("full", "full", False),
        ("full", "correction-delta", False),
    ],
)
def test_a5_a_scope_escalation_may_only_widen(scope, requested, ok):
    basis = (
        {"priorReviewComment": None, "deltaFrom": None}
        if scope == "full"
        else {"priorReviewComment": REVIEW_COMMENT, "deltaFrom": OTHER_REV}
    )
    payload = _review(
        verdict="SCOPE_ESCALATION", scope=scope, basis=basis, requestedScope=requested
    )
    if ok:
        assert _parse(payload)["requestedScope"] == requested
    else:
        with pytest.raises(de.EnvelopeError):
            _parse(payload)


def test_a5_requested_scope_is_present_only_on_scope_escalation():
    with pytest.raises(de.EnvelopeError):
        _parse(_review(requestedScope="full"))
    with pytest.raises(de.EnvelopeError):
        _parse(
            _review(
                verdict="SCOPE_ESCALATION",
                scope="correction-delta",
                basis={"priorReviewComment": REVIEW_COMMENT, "deltaFrom": OTHER_REV},
            )
        )


def test_a_delta_scope_needs_its_basis_and_a_full_scope_has_no_delta():
    with pytest.raises(de.EnvelopeError):
        _parse(_review(scope="correction-delta"))
    with pytest.raises(de.EnvelopeError):
        _parse(_review(basis={"priorReviewComment": REVIEW_COMMENT, "deltaFrom": OTHER_REV}))
    # A full re-review after a correction names its predecessor and no delta.
    parsed = _parse(_review(basis={"priorReviewComment": REVIEW_COMMENT, "deltaFrom": None}))
    assert parsed["basis"]["priorReviewComment"] == REVIEW_COMMENT


# ---------------------------------------------------------------------------
# The effective outcome (A3 / D4): PASS with non-trigger findings is a pass
# ---------------------------------------------------------------------------


def test_a_pass_with_only_non_trigger_findings_opens_no_correction():
    review = _parse(_review(findings=[_finding("F1", owner={"task": 713}), _finding("F2")]))
    outcome = _fn(di, "effective_review_outcome")(review, {})
    assert outcome["verdict"] == "PASS"
    assert outcome["usable"] is True
    assert outcome["opensCorrection"] is False
    assert outcome["consumesBudget"] is False
    assert outcome["problemIds"] == []
    assert [f["id"] for f in outcome["residualFindings"]] == ["F1", "F2"]
    assert outcome["residualFindings"][0]["owner"] == {"task": 713}
    assert outcome["action"] == "record-pass"


def test_changes_required_opens_a_correction_keyed_by_the_trigger_finding():
    review = _parse(_review(verdict="CHANGES_REQUIRED", findings=FINDING_SHAPES["mixed"]))
    outcome = _fn(di, "effective_review_outcome")(review, {})
    assert outcome["verdict"] == "CHANGES_REQUIRED"
    assert outcome["usable"] is False
    assert outcome["opensCorrection"] is True
    assert outcome["consumesBudget"] is True
    assert outcome["problemIds"] == ["unmet-acceptance-criterion:F2"]
    # #710 T8 (M4, AC24): the problem id is the trigger class; problemIds keeps the F-id.
    assert outcome["problemId"] == "unmet-acceptance-criterion"
    assert [f["id"] for f in outcome["residualFindings"]] == ["F1"]
    assert outcome["action"] == "open-correction"
    # The problem id is what the released budget gate consumes.
    rec = {"state": "active"}
    assert di.assert_correction_permitted(rec, problem_id=outcome["problemId"]) == 1


# ---------------------------------------------------------------------------
# AC2 — Product Owner override provenance, newest-wins per (review, finding)
# ---------------------------------------------------------------------------


def _override(finding="F1", trigger="production-correctness", review=REVIEW_COMMENT):
    return _body(
        {"v": 1, "reviewComment": review, "findingId": finding, "trigger": trigger},
        tag="dia-classification-override",
    )


def _select_overrides(comments):
    return _fn(de, "select_classification_overrides")(
        comments,
        review_comment_id=REVIEW_COMMENT,
        human_owner_logins={OWNER},
        repository=REPOSITORY,
        subject=TASK,
    )


def test_ac2_an_override_from_a_non_owner_is_ignored():
    review = _parse(_review(findings=[_finding("F1")]))
    overrides = _select_overrides([_comment(10, _override(), author=BOT)])
    assert overrides == {}
    outcome = _fn(di, "effective_review_outcome")(review, overrides)
    assert outcome["verdict"] == "PASS"


def test_ac2_an_owner_override_flips_the_effective_outcome_upwards():
    review = _parse(_review(findings=[_finding("F1")]))
    overrides = _select_overrides([_comment(10, _override())])
    assert overrides == {"F1": "production-correctness"}
    outcome = _fn(di, "effective_review_outcome")(review, overrides)
    assert outcome["verdict"] == "CHANGES_REQUIRED"
    assert outcome["problemIds"] == ["production-correctness:F1"]
    assert outcome["residualFindings"] == []


def test_ac2_an_owner_override_flips_the_effective_outcome_downwards():
    review = _parse(_review(verdict="CHANGES_REQUIRED", findings=FINDING_SHAPES["trigger"]))
    overrides = _select_overrides([_comment(10, _override(trigger=None))])
    assert overrides == {"F1": None}
    outcome = _fn(di, "effective_review_outcome")(review, overrides)
    assert outcome["verdict"] == "PASS"
    assert outcome["opensCorrection"] is False
    # A downgraded trigger finding had no owner; Verify owns its residual.
    assert outcome["residualFindings"][0]["owner"] == "verify"


def test_ac2_overrides_are_newest_wins_and_edited_or_foreign_ones_do_not_count():
    comments = [
        _comment(10, _override(trigger="security-privacy")),
        _comment(11, _override(trigger=None)),
        _comment(12, _override(trigger="blocking"), edited=True),  # edited: not honoured
        _comment(13, _override(trigger="blocking", review=REVIEW_COMMENT + 1)),  # other review
        _comment(14, _override(trigger="blocking"), author=BOT),  # non-owner
        _comment(15, _override(finding="F2", trigger="blocking")),
    ]
    assert _select_overrides(comments) == {"F1": None, "F2": "blocking"}


def test_ac2_a_malformed_owner_override_fails_closed_but_a_non_owner_one_cannot_wedge():
    bad = _body(
        {"v": 1, "reviewComment": REVIEW_COMMENT, "findingId": "F1", "trigger": "nitpick"},
        tag="dia-classification-override",
    )
    assert _select_overrides([_comment(10, bad, author=BOT)]) == {}
    with pytest.raises(de.EnvelopeError):
        _select_overrides([_comment(10, bad)])


# ---------------------------------------------------------------------------
# AC3 — a coordinator finding can only add a trigger
# ---------------------------------------------------------------------------


def _coordinator(cid="C1", trigger="production-correctness", revision=REV):
    return _body(
        {
            "v": 1,
            "feature": FEATURE,
            "task": TASK,
            "revision": revision,
            "trigger": trigger,
            "evidence": "independent evidence of a defect",
            "id": cid,
        },
        tag="dia-coordinator-finding",
    )


def _select_coordinator(comments, revision=REV):
    return _fn(de, "select_coordinator_findings")(
        comments, feature=FEATURE, task=TASK, revision=revision
    )


def test_ac3_a_coordinator_finding_adds_a_trigger():
    review = _parse(_review(findings=[_finding("F1")]))
    findings = _select_coordinator([_comment(20, _coordinator(), author=BOT)])
    outcome = _fn(di, "effective_review_outcome")(review, {}, coordinator_findings=findings)
    assert outcome["verdict"] == "CHANGES_REQUIRED"
    assert outcome["problemIds"] == ["coordinator:C1"]
    # #710 T8 (M4, AC24): a coordinator finding's identity is its own trigger class.
    assert outcome["problemId"] == "production-correctness"
    assert outcome["opensCorrection"] is True


def test_ac3_a_coordinator_finding_cannot_remove_a_trigger():
    review = _parse(_review(verdict="CHANGES_REQUIRED", findings=FINDING_SHAPES["trigger"]))
    findings = _select_coordinator([_comment(20, _coordinator(), author=BOT)])
    outcome = _fn(di, "effective_review_outcome")(review, {}, coordinator_findings=findings)
    assert outcome["problemIds"] == ["production-correctness:F1", "coordinator:C1"]
    # A non-trigger coordinator finding is not expressible at all.
    with pytest.raises(de.EnvelopeError):
        _select_coordinator([_comment(21, _coordinator(cid="C2", trigger=None), author=BOT)])


def test_ac3_a_coordinator_finding_binds_its_revision():
    findings = _select_coordinator(
        [_comment(20, _coordinator(revision=OTHER_REV), author=BOT)], revision=REV
    )
    assert findings == []


# ---------------------------------------------------------------------------
# AC4 — strict schema: unknown field, bad id, oversized summary
# ---------------------------------------------------------------------------


def test_ac4_an_unknown_field_is_refused():
    with pytest.raises(de.EnvelopeError):
        _parse(_review(notes="extra"))
    with pytest.raises(de.EnvelopeError):
        _parse(_review(findings=[dict(_finding(), severity="low")]))
    with pytest.raises(de.EnvelopeError):
        _parse(_review(basis={"priorReviewComment": None, "deltaFrom": None, "x": 1}))


@pytest.mark.parametrize("bad_id", ["F0", "f1", "X1", "F", "F01", "F1a", 1])
def test_ac4_a_bad_finding_id_is_refused(bad_id):
    with pytest.raises(de.EnvelopeError):
        _parse(_review(findings=[_finding(bad_id)]))


def test_ac4_a_duplicate_finding_id_is_refused():
    with pytest.raises(de.EnvelopeError):
        _parse(_review(findings=[_finding("F1"), _finding("F1")]))


def test_ac4_a_summary_over_500_characters_warns_and_an_empty_one_is_refused():
    """#798 (PRD S5): the length limit is a formatting limit — it warns
    (`dia_envelope.task_review_warnings`) and never voids the review; an empty
    summary is still a structural refusal."""
    assert de.task_review_warnings(_parse(_review(findings=[_finding(summary="x" * 500)]))) == []
    long = _parse(_review(findings=[_finding(summary="x" * 501)]))
    assert long and len(de.task_review_warnings(long)) == 1
    with pytest.raises(de.EnvelopeError):
        _parse(_review(findings=[_finding(summary="")]))


@pytest.mark.parametrize(
    "finding",
    [
        _finding(trigger="nitpick", owner=None),  # outside the closed set
        _finding(trigger="blocking", owner="verify"),  # a trigger finding has no owner
        _finding(owner=None),  # a non-trigger finding needs an owner
        _finding(owner={"task": TASK}),  # the owner is a SIBLING task
        _finding(owner={"task": 999}),  # not a sub-issue of the Feature
        _finding(owner={"task": "713"}),
        _finding(owner="someone"),
    ],
)
def test_ac4_trigger_and_owner_shape_is_enforced(finding):
    verdict = "CHANGES_REQUIRED" if finding["trigger"] else "PASS"
    with pytest.raises(de.EnvelopeError):
        _parse(_review(verdict=verdict, findings=[finding]))


def test_ac4_the_lane_binding_is_enforced():
    with pytest.raises(de.EnvelopeError):
        _parse(_review(), currentTaskRevision=OTHER_REV)  # reviewedRevision != lane revision
    with pytest.raises(de.EnvelopeError):
        _parse(_review(reviewerAgentId="agent-f1-t2-impl"))  # not distinct
    with pytest.raises(de.EnvelopeError):
        _parse(_review(reviewerAgentId="AGENT-F1-COORD"))  # case-folded distinctness
    with pytest.raises(de.EnvelopeError):
        _parse(_review(task=713))
    with pytest.raises(de.EnvelopeError):
        _parse(_review(feature=711))
    with pytest.raises(de.EnvelopeError):
        _parse(_review(reviewedRevision="abc"))


def test_ac4_every_re_execution_carries_a_reason():
    ok = _parse(_review(reexecuted=[{"node": "t.py::test_x", "reason": "boundary unclear"}]))
    assert ok["reexecuted"][0]["reason"] == "boundary unclear"
    for bad in (
        [{"node": "t.py::test_x", "reason": ""}],
        [{"node": "t.py::test_x"}],
        [{"node": "", "reason": "why"}],
        [{"node": "t.py::test_x", "reason": "r", "extra": 1}],
        ["t.py::test_x"],
    ):
        with pytest.raises(de.EnvelopeError):
            _parse(_review(reexecuted=bad))


def test_ac4_ambiguous_or_duplicate_key_blocks_are_refused():
    body = _body(_review()) + "\n\n" + build_marker("dia-task-review", _review())
    with pytest.raises(de.EnvelopeError):
        _fn(de, "parse_task_review")(body, lane=_lane())
    dup = "```dia-task-review\n" + json.dumps(_review())[:-1] + ', "v": 1}\n```'
    with pytest.raises(de.EnvelopeError):
        _fn(de, "parse_task_review")(dup, lane=_lane())


def test_ac4_malformed_coordinator_finding_fields_are_refused():
    payload = {
        "v": 1,
        "feature": FEATURE,
        "task": TASK,
        "revision": REV,
        "trigger": "blocking",
        "evidence": "e",
        "id": "C1",
    }
    for mutate in (
        {"id": "F1"},
        {"evidence": ""},
        {"revision": "short"},
        {"extra": True},
        {"trigger": "nitpick"},
    ):
        bad = dict(payload, **mutate)
        with pytest.raises(de.EnvelopeError):
            _select_coordinator([_comment(1, _body(bad, tag="dia-coordinator-finding"), BOT)])
