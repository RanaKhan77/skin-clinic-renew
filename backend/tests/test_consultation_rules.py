"""Consultation rules without a database (F-09-T1; task #79; PRD #78 req. 1, 5, 9, 10; REQ-CON-004,
REQ-CON-010, BR-CON-016, BR-CON-018, VR-026, VR-030; tech spec #78 §Testing T1; inv#9).

The queue status and order, the journey-tagging rule, the follow-up interval to a date, the whole-draft
save plan, the amend rule for items acted on downstream (Open architecture decision 14), the journeys a
consultation may link (decision 6) and what a submit needs.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import pytest

from app.modules.consultations import rules
from app.modules.consultations.rules import Plan, Problem, SubmitDraft, Tagged

# --- queue_status, queue_order -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (None, rules.WAITING),
        (rules.DRAFT, rules.IN_CONSULTATION),
        (rules.REOPENED, rules.IN_CONSULTATION),
        (rules.SUBMITTED, rules.DONE),
    ],
)
def test_queue_status_follows_the_consultation(status, expected):
    assert rules.queue_status(status) == expected


def test_queue_status_refuses_an_unknown_status():
    with pytest.raises(ValueError):
        rules.queue_status("invented")


@dataclass
class Row:
    visit_id: int
    visited_at: datetime


def test_queue_order_is_arrival_then_visit_id():
    t0 = datetime(2026, 12, 20, 4, 0, tzinfo=UTC)
    rows = [Row(9, t0 + timedelta(minutes=30)), Row(7, t0), Row(3, t0 + timedelta(minutes=30)), Row(5, t0)]
    assert [r.visit_id for r in rules.queue_order(rows)] == [5, 7, 3, 9]
    assert rules.queue_order([]) == []


# --- check_tags, unlink_blocked ----------------------------------------------------------------------


def test_every_item_tagged_to_a_link_passes():
    items = [Tagged(rules.DIAGNOSIS, 0, 1), Tagged(rules.PROCEDURE, 0, 2), Tagged(rules.FOLLOW_UP, 0, 1)]
    assert rules.check_tags({1, 2}, items, journeys_on=True) == []


def test_an_untagged_item_is_refused_while_journeys_are_on():
    problems = rules.check_tags({1}, [Tagged(rules.PRESCRIPTION_LINE, 3, None)], journeys_on=True)
    assert problems == [Problem("journey_required", "journey_id", rules.PRESCRIPTION_LINE, 3)]


def test_a_tag_outside_the_links_is_refused_naming_the_item():
    problems = rules.check_tags(
        {1}, [Tagged(rules.DIAGNOSIS, 0, 1), Tagged(rules.INVESTIGATION, 1, 9)], journeys_on=True
    )
    assert problems == [Problem("invalid_value", "journey_id", rules.INVESTIGATION, 1)]


def test_with_journeys_off_items_need_no_journey_but_a_tag_must_name_a_link():
    assert rules.check_tags(set(), [Tagged(rules.DIAGNOSIS, 0, None)], journeys_on=False) == []
    assert rules.check_tags({4}, [Tagged(rules.DIAGNOSIS, 0, 4)], journeys_on=False) == []
    assert rules.check_tags(set(), [Tagged(rules.DIAGNOSIS, 0, 4)], journeys_on=False) == [
        Problem("invalid_value", "journey_id", rules.DIAGNOSIS, 0)
    ]


def test_a_journey_with_items_cannot_be_unlinked():
    items = [Tagged(rules.DIAGNOSIS, 10, 1), Tagged(rules.PROCEDURE, 11, 2)]
    assert rules.unlink_blocked(2, items) is True
    assert rules.unlink_blocked(3, items) is False
    assert rules.unlink_blocked(1, []) is False


# --- follow_up_due -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "count", "unit", "due"),
    [
        (date(2026, 12, 20), 10, rules.DAYS, date(2026, 12, 30)),
        (date(2026, 12, 20), 2, rules.WEEKS, date(2027, 1, 3)),
        (date(2026, 12, 20), 1, rules.MONTHS, date(2027, 1, 20)),
        (date(2027, 1, 31), 1, rules.MONTHS, date(2027, 2, 28)),
        (date(2028, 1, 31), 1, rules.MONTHS, date(2028, 2, 29)),
        (date(2026, 8, 31), 3, rules.MONTHS, date(2026, 11, 30)),
        (date(2026, 3, 15), 12, rules.MONTHS, date(2027, 3, 15)),
        (date(2026, 11, 30), 14, rules.MONTHS, date(2028, 1, 30)),
    ],
)
def test_follow_up_due_counts_from_the_consultation_date(start, count, unit, due):
    assert rules.follow_up_due(start, count, unit) == due


@pytest.mark.parametrize(
    ("count", "unit"), [(0, rules.DAYS), (rules.INTERVAL_MAX + 1, rules.DAYS), (1, "years")]
)
def test_follow_up_due_refuses_an_interval_out_of_range(count, unit):
    with pytest.raises(ValueError):
        rules.follow_up_due(date(2026, 12, 20), count, unit)


# --- plan_items, amend_check -------------------------------------------------------------------------


CURRENT = {
    11: {"procedure_master_id": 1, "journey_id": 5, "instructions": "Invented a", "planned_sessions": 4},
    12: {"procedure_master_id": 2, "journey_id": 5, "instructions": None, "planned_sessions": 1},
    13: {"procedure_master_id": 3, "journey_id": 6, "instructions": None, "planned_sessions": 2},
}


def test_plan_items_keeps_changes_adds_and_deactivates():
    payload = [
        {
            "id": 11,
            "procedure_master_id": 1,
            "journey_id": 5,
            "instructions": "Invented a",
            "planned_sessions": 4,
        },
        {
            "id": 12,
            "procedure_master_id": 2,
            "journey_id": 5,
            "instructions": "Invented b",
            "planned_sessions": 1,
        },
        {"procedure_master_id": 4, "journey_id": 6, "instructions": None, "planned_sessions": 3},
    ]
    plan, problems = rules.plan_items(CURRENT, payload, kind=rules.PROCEDURE)
    assert problems == []
    assert plan.keep == [11]
    assert plan.change == {12: {"instructions": "Invented b"}}
    assert plan.add == [payload[2]]
    assert plan.deactivate == [13]


def test_plan_items_refuses_an_unknown_or_repeated_id_by_position():
    payload = [{"id": 11}, {"id": 99}, {"id": 11}]
    _, problems = rules.plan_items(CURRENT, payload, kind=rules.PROCEDURE)
    assert problems == [
        Problem("invalid_value", "id", rules.PROCEDURE, 1),
        Problem("invalid_value", "id", rules.PROCEDURE, 2),
    ]


def test_an_empty_payload_deactivates_every_item_and_deletes_none():
    plan, problems = rules.plan_items(CURRENT, [], kind=rules.PROCEDURE)
    assert problems == [] and plan.deactivate == [11, 12, 13] and not plan.add and not plan.change


def test_an_acted_on_item_cannot_be_removed():
    plan = Plan(deactivate=[11, 13])
    assert rules.amend_check(plan, {11}, rules.PROCEDURE_IDENTITY, kind=rules.PROCEDURE) == [
        Problem("item_acted_on", None, rules.PROCEDURE, 11)
    ]


@pytest.mark.parametrize("name", rules.PROCEDURE_IDENTITY)
def test_an_acted_on_procedure_keeps_its_identity_fields(name):
    plan = Plan(change={11: {name: "changed"}})
    assert rules.amend_check(plan, {11}, rules.PROCEDURE_IDENTITY, kind=rules.PROCEDURE) == [
        Problem("item_acted_on", name, rules.PROCEDURE, 11)
    ]


@pytest.mark.parametrize("name", rules.PRESCRIPTION_LINE_IDENTITY)
def test_an_acted_on_line_keeps_its_identity_fields(name):
    plan = Plan(change={21: {name: "changed"}})
    problems = rules.amend_check(plan, {21}, rules.PRESCRIPTION_LINE_IDENTITY, kind=rules.PRESCRIPTION_LINE)
    assert problems == [Problem("item_acted_on", name, rules.PRESCRIPTION_LINE, 21)]


def test_an_acted_on_item_may_change_its_free_text_and_new_items_may_be_added():
    procedure = Plan(
        change={11: {"instructions": "Invented new"}}, add=[{"procedure_master_id": 9}], keep=[12]
    )
    assert rules.amend_check(procedure, {11, 12}, rules.PROCEDURE_IDENTITY) == []
    line = Plan(change={21: {"dosage": "Invented 1-0-1", "remarks": "Invented"}})
    assert rules.amend_check(line, {21}, rules.PRESCRIPTION_LINE_IDENTITY) == []


def test_items_not_acted_on_change_and_go_freely():
    plan = Plan(change={12: {"procedure_master_id": 7, "journey_id": 6}}, deactivate=[13])
    assert rules.amend_check(plan, {11}, rules.PROCEDURE_IDENTITY) == []


# --- linkable ----------------------------------------------------------------------------------------


@dataclass
class Journey:
    patient_id: int = 1
    branch_id: int = 10
    status: str = "active"
    is_active: bool = True


def test_an_active_journey_of_the_patient_at_the_branch_links_whoever_its_doctor_is():
    assert rules.linkable(Journey(), 1, 10) is None


@pytest.mark.parametrize(
    "journey",
    [None, Journey(patient_id=2), Journey(branch_id=11), Journey(is_active=False)],
    ids=["none", "other patient", "other branch", "deactivated"],
)
def test_another_patients_or_branchs_journey_is_not_found(journey):
    assert rules.linkable(journey, 1, 10) == "not_found"


@pytest.mark.parametrize("status", ["on_hold", "completed", "discontinued"])
def test_a_journey_that_is_not_active_is_refused(status):
    assert rules.linkable(Journey(status=status), 1, 10) == "journey_not_active"


# --- submit_problems ---------------------------------------------------------------------------------


def test_a_complete_draft_has_no_problems():
    draft = SubmitDraft(
        journey_count=1, follow_up_kind=rules.FOLLOW_UP_NOT_REQUIRED, filled_fields=frozenset({3})
    )
    assert rules.submit_problems(draft, True, {3: "Invented weight"}) == []


def test_submit_needs_a_journey_the_follow_up_and_the_required_vitals():
    draft = SubmitDraft(journey_count=0, follow_up_kind=None, filled_fields=frozenset({3}))
    assert rules.submit_problems(draft, True, {3: "Invented weight", 5: "Invented pulse", 4: "Invented"}) == [
        Problem("journey_required", "journeys"),
        Problem("follow_up_required", "follow_up"),
        Problem("required", "vitals.4", "vital", 4),
        Problem("required", "vitals.5", "vital", 5),
    ]


def test_with_journeys_off_no_journey_is_needed():
    draft = SubmitDraft(journey_count=0, follow_up_kind=rules.FOLLOW_UP_DATE)
    assert rules.submit_problems(draft, False, {}) == []


# --- caps --------------------------------------------------------------------------------------------


def test_the_caps_and_kinds_match_the_tech_spec():
    assert rules.TEXT_MAX == 500 and rules.PRESCRIPTION_TEXT_MAX == 2000 and rules.DOSAGE_MAX == 100
    assert rules.VITAL_TEXT_MAX == 60 and rules.NOTE_MAX == 4000 and rules.DAYS_MAX == 999
    assert rules.PLANNED_MAX == 999 and rules.REASON_MAX == 500
    assert rules.STATUSES == ("draft", "submitted", "reopened")
    assert rules.NOTE_FIELDS == ("complaints", "findings", "treatment_advised")
    assert rules.FOLLOW_UP_KINDS == ("date", "interval", "not_required")
    assert rules.INTERVAL_UNITS == ("days", "weeks", "months")
