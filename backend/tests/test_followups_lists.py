"""The follow-up lists, add by hand, a journey's follow-ups, coming appointments and the consultation's
follow-up (F-16 slice 2; decision 7910169204 on #106, scope 1, 4; AC1, AC4, AC7; REQ-FUP-001, 003, 004,
005, 008, 009). End to end through the API. Every name, number and mobile is invented (inv#8)."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.consultations.models import FollowUp
from app.modules.followups.models import FollowUpCall
from app.modules.followups.statuses import CLOSED, CONSULTATION, MANUAL, OPEN
from app.modules.journeys.models import JourneySession
from app.modules.masters.models.lists import AppointmentType
from tests.appointments_support import MON, appointment, close_patient, error, ok, patient
from tests.followups_support import FOLLOWUPS, SECRET_NOTE, F, key, make


@pytest.fixture
def f(client, db, world) -> F:
    return make(client, db, world)


# --- AC1: the Due and Overdue lists follow the settings and the branch's calendar ------------------


def test_ac1_the_due_list_starts_lead_days_before_and_overdue_starts_after_the_grace(f, set_setting):
    set_setting("followups.lead_days", 3, organisation_id=f.org)
    set_setting("followups.overdue_grace_days", 7, organisation_id=f.org)
    in_lead = f.follow_up(due_in=3)
    too_early = f.follow_up(due_in=4)
    last_due_day = f.follow_up(due_in=-7)
    overdue = f.follow_up(due_in=-8)
    due = f.ids("due")
    assert in_lead.id in due and last_due_day.id in due
    assert too_early.id not in due and overdue.id not in due
    assert f.ids("overdue") == [overdue.id]
    row = {i["id"]: i for i in f.tab("due")["items"]}[in_lead.id]
    assert row["status"] == "due" and row["due_on"] == (f.today + timedelta(days=3)).isoformat()
    assert {i["status"] for i in f.tab("overdue")["items"]} == {"overdue"}


def test_ac1_changing_the_settings_moves_the_limits(f, set_setting):
    set_setting("followups.lead_days", 5, organisation_id=f.org)
    set_setting("followups.overdue_grace_days", 1, organisation_id=f.org)
    five = f.follow_up(due_in=5)
    late = f.follow_up(due_in=-2)
    assert five.id in f.ids("due") and late.id in f.ids("overdue")


def test_ac1_the_lists_follow_each_branchs_own_calendar(f):
    """A branch on the far east of the date line is a day or two ahead of one on the far west: the same
    due date is in the lead time at the first and not yet at the second."""
    c = f.c
    c.a1.time_zone, c.a2.time_zone = "Pacific/Kiritimati", "Pacific/Pago_Pago"
    f.db.flush()
    east_today = datetime.now(ZoneInfo("Pacific/Kiritimati")).date()
    due = east_today + timedelta(days=3)
    east = f.follow_up(due_in=(due - f.today).days)
    west = f.follow_up(due_in=(due - f.today).days, branch_id=c.a2.id)
    assert east.id in f.ids("due", who="admin")
    assert west.id not in f.tab_at(c.a2.id, "due")


def test_only_open_follow_ups_of_the_active_branch_are_listed(f):
    c = f.c
    mine = f.follow_up(due_in=1)
    other_branch = f.follow_up(due_in=1, branch_id=c.a2.id)
    closed = f.follow_up(due_in=1)
    closed.state, closed.closed_at, closed.closed_by, closed.close_reason = (
        CLOSED, datetime.now(UTC), c.world.users["admin"].id, "Invented",
    )  # fmt: skip
    f.db.flush()
    due = f.ids("due", who="admin")
    assert mine.id in due and other_branch.id not in due and closed.id not in due
    assert other_branch.id in f.tab_at(c.a2.id, "due")


def test_a_closed_or_merged_or_inactive_patients_follow_ups_are_not_listed(f):
    c = f.c
    kept = f.follow_up(c.p2, due_in=1)
    merged = patient(f.db, c.a1, "ZFU0101", "Invented Merged Person", "+919000086101")
    gone = f.follow_up(merged, due_in=1)
    close_patient(f.db, merged, c.p2, c.world.users["admin"].id)
    sleeping = patient(f.db, c.a1, "ZFU0102", "Invented Inactive Person", "+919000086102")
    hidden = f.follow_up(sleeping, due_in=1)
    sleeping.is_active = False
    f.db.flush()
    due = f.ids("due")
    assert kept.id in due and gone.id not in due and hidden.id not in due


def test_counts_search_and_paging(f, set_setting):
    c = f.c
    set_setting("patients.page_size", 2, organisation_id=f.org)
    rows = [f.follow_up(due_in=i) for i in range(3)]
    other = f.follow_up(c.p2, due_in=0)
    f.follow_up(due_in=-30)
    body = f.tab("due")
    assert body["counts"]["due"] == 4 and body["counts"]["overdue"] == 1
    assert set(body["counts"]) == {"due", "overdue", "missed", "sessions", "closed"}
    assert body["total"] == 4 and body["page_size"] == 2 and len(body["items"]) == 2
    second = f.tab("due", page=2)
    assert len(second["items"]) == 2
    assert {i["id"] for i in body["items"] + second["items"]} == {r.id for r in rows} | {other.id}
    # Due first: by due date, then id.
    assert [i["due_on"] for i in body["items"]] == sorted(i["due_on"] for i in body["items"])
    found = f.tab("due", q=c.p2.patient_number)
    assert [i["id"] for i in found["items"]] == [other.id] and found["total"] == 1
    assert found["counts"]["due"] == 4  # the tab counts ignore the search
    by_name = f.tab("due", q="corvin")
    assert [i["id"] for i in by_name["items"]] == [other.id]


def test_a_listed_row_carries_the_patient_journey_purpose_and_who_it_is_from(f):
    c = f.c
    journey = c.journey(c.p1)
    row = f.follow_up(due_in=1, journey=journey, purpose="Invented: review the peel")
    item = {i["id"]: i for i in f.tab("due")["items"]}[row.id]
    assert item["patient_id"] == c.p1.id and item["patient_number"] == c.p1.patient_number
    assert item["patient_name"] == c.p1.full_name and item["mobile"] == c.p1.mobile
    assert item["journey"] == {"id": journey.id, "label": c.treatment.name}
    assert item["purpose"] == "Invented: review the peel" and item["source"] == MANUAL
    assert item["version"] == row.version and item["last_call"] is None


def test_an_unknown_tab_or_order_is_refused(f):
    error(f.get("", tab="nothing"), 422, "invalid_value")
    error(f.get("", tab="due", order="nothing"), 422, "invalid_value")


def test_the_lists_need_followups_view(f):
    for who in ("doctor", "procedure_staff", "pharmacist"):
        error(f.get("", who, tab="due"), 403, "forbidden")
    ok(f.get("", "manager", tab="due"))


# --- The two other tabs: missed appointments (F-08) and sessions not booked -----------------------


def test_the_missed_tab_lists_f08s_missed_appointments(f):
    c = f.c
    yesterday = f.today - timedelta(days=1)
    missed = appointment(f.db, c.p1, c.d1, yesterday, time(9))
    body = f.tab("missed")
    assert [i["id"] for i in body["items"]] == [missed.id]
    assert body["counts"]["missed"] == 1 and body["items"][0]["status"] == "missed"
    assert body["items"][0]["last_call"] is None and body["items"][0]["follow_up_id"] is None
    assert f.tab("missed", q="nobody-invented")["items"] == []


def _session_type(f: F) -> AppointmentType:
    row = AppointmentType(organisation_id=f.org, name="Invented Session", counts_as_session=True)
    f.db.add(row)
    f.db.flush()
    return row


def test_the_sessions_tab_lists_active_journeys_with_a_plan_left_and_nothing_coming(f):
    c = f.c
    session_type = _session_type(f)
    waiting = c.journey(c.p1)
    waiting.planned_sessions = 4
    coming = c.journey(c.p2)
    coming.planned_sessions = 4
    finished = c.journey(c.p1)
    finished.planned_sessions = 1
    no_plan = c.journey(c.p2)
    on_hold = c.journey(c.p1, status="on_hold")
    on_hold.planned_sessions = 3
    f.db.flush()
    booked = appointment(f.db, c.p2, c.d1, MON, time(9))
    booked.journey_id, booked.appointment_type_id = coming.id, session_type.id
    f.db.add(
        JourneySession(
            organisation_id=f.org, branch_id=c.a1.id, journey_id=finished.id, session_date=f.today,
            status="completed", source="manual", completed_at=datetime.now(UTC),
        )
    )  # fmt: skip
    f.db.flush()
    body = f.tab("sessions")
    assert [i["id"] for i in body["items"]] == [waiting.id] and body["counts"]["sessions"] == 1
    item = body["items"][0]
    assert (item["planned"], item["completed"], item["left"]) == (4, 0, 4)
    assert item["journey"] == {"id": waiting.id, "label": c.treatment.name} and item["last_call"] is None
    assert no_plan.id not in {i["id"] for i in body["items"]}


# --- Add by hand ------------------------------------------------------------------------------------


def test_reception_adds_a_follow_up_by_hand_with_a_journey(f):
    c = f.c
    journey = c.journey(c.p1)
    made = ok(f.add(journey_id=journey.id, note=SECRET_NOTE), 201)["follow_up"]
    row = f.stored(made["id"])
    assert (row.source, row.consultation_id, row.state, row.kind) == (MANUAL, None, OPEN, "date")
    assert row.list_due_on == row.due_on == f.today + timedelta(days=7)
    assert row.list_journey_id == row.journey_id == journey.id and row.branch_id == c.a1.id
    assert row.created_by is not None and row.purpose == "Invented: call about the next session"
    assert made["status"] == "due" and made["note"] == SECRET_NOTE and made["from"]
    assert made["id"] not in f.ids("due")  # due in 7 days: outside the 3-day lead time


def test_a_doctor_and_procedure_staff_add_one_and_the_pharmacist_cannot(f):
    c = f.c
    journey = c.journey(c.p1)
    ok(f.add("doctor", journey_id=journey.id), 201)
    ok(f.add("procedure_staff", journey_id=journey.id), 201)
    error(f.add("pharmacist", journey_id=journey.id), 403, "forbidden")
    error(f.add("manager", journey_id=journey.id), 403, "forbidden")


def test_add_refusals(f, set_setting):
    c = f.c
    journey = c.journey(c.p1)
    assert error(f.add(journey_id=journey.id, purpose=None), 422, "required")["field"] == "purpose"
    assert error(f.add(journey_id=journey.id, due_on=None), 422, "required")["field"] == "due_on"
    past = (f.today - timedelta(days=1)).isoformat()
    assert error(f.add(journey_id=journey.id, due_on=past), 422, "invalid_value")["field"] == "due_on"
    assert error(f.add(), 422, "journey_required")["field"] == "journey_id"
    other = c.journey(c.p2)
    error(f.add(journey_id=other.id), 422, "journey_other_patient")
    elsewhere = c.journey(c.p1, branch=c.a2)
    error(f.add(journey_id=elsewhere.id), 422, "invalid_value")  # a branch reception does not hold
    error(f.add("admin", journey_id=elsewhere.id), 422, "journey_other_branch")
    held = c.journey(c.p1, status="on_hold")
    error(f.add(journey_id=held.id), 409, "journey_not_active")
    error(f.add(journey_id=journey.id, patient_id=None), 422, "required")
    error(f.add(journey_id=journey.id, patient_id=999_999_999), 404, "not_found")
    assert f.db.scalar(select(func.count()).select_from(FollowUp).where(FollowUp.source == MANUAL)) == 0


def test_a_doctor_cannot_add_on_another_doctors_journey(f):
    c = f.c
    theirs = c.journey(c.p1, with_doctor=c.d2)
    error(f.add("doctor", journey_id=theirs.id), 422, "invalid_value")


def test_with_journeys_off_none_is_needed_and_one_given_is_refused(f, set_setting):
    c = f.c
    set_setting("journeys.enabled", False, organisation_id=f.org)
    journey = c.journey(c.p1)
    error(f.add(journey_id=journey.id), 409, "journeys_disabled")
    made = ok(f.add(), 201)["follow_up"]
    assert made["journey"] is None


def test_a_closed_patient_gets_no_follow_up(f):
    c = f.c
    journey = c.journey(c.p1)
    close_patient(f.db, c.p1, c.p2, c.world.users["admin"].id)
    error(f.add(journey_id=journey.id), 409, "patient_closed")


def test_one_request_id_adds_one_follow_up_and_the_note_is_masked_in_the_audit(f):
    c = f.c
    journey = c.journey(c.p1)
    body = {
        "patient_id": c.p1.id, "journey_id": journey.id, "purpose": "Invented: call back",
        "due_on": (f.today + timedelta(days=2)).isoformat(), "note": SECRET_NOTE,
    }  # fmt: skip
    idem = key()
    first = c.client.post(FOLLOWUPS, json=body, headers={**c.users["reception"], **idem})
    again = c.client.post(FOLLOWUPS, json=body, headers={**c.users["reception"], **idem})
    assert first.status_code == again.status_code == 201 and first.json() == again.json()
    assert f.db.scalar(select(func.count()).select_from(FollowUp).where(FollowUp.source == MANUAL)) == 1
    audit = f.db.scalars(select(AuditLog).where(AuditLog.table_name == "follow_up")).all()
    assert audit and all(SECRET_NOTE not in str(a.after) for a in audit)
    assert all("Invented: call back" not in str(a.after) for a in audit)  # what it is for, too


# --- A journey's follow-ups and a follow-up's detail -------------------------------------------------


def test_the_journey_page_lists_its_follow_ups_for_its_doctor(f):
    c = f.c
    journey = c.journey(c.p1)
    mine = f.follow_up(due_in=20, journey=journey)
    f.follow_up(due_in=20)
    for who in ("doctor", "reception", "procedure_staff"):
        assert [i["id"] for i in ok(f.get(f"/journeys/{journey.id}", who))["items"]] == [mine.id]
    error(f.get(f"/journeys/{journey.id}", "doctor2"), 404, "not_found")  # another doctor's journey
    error(f.get(f"/journeys/{journey.id}", "pharmacist"), 403, "forbidden")


def test_a_follow_ups_detail_with_its_calls(f):
    row = f.follow_up(due_in=1)
    f.db.add(
        FollowUpCall(
            organisation_id=f.org, branch_id=row.branch_id, follow_up_id=row.id, outcome_id=f.outcome().id,
            called_at=datetime.now(UTC), called_by=f.c.world.users["admin"].id,
        )
    )  # fmt: skip
    f.db.flush()
    body = ok(f.get(f"/{row.id}"))
    assert body["follow_up"]["id"] == row.id and len(body["calls"]) == 1
    assert body["calls"][0]["outcome"] == "No answer"
    assert body["follow_up"]["last_call"]["outcome"] == "No answer"
    error(f.get("/999999999"), 404, "not_found")


# --- AC4: coming appointments across every active treatment ------------------------------------------


def test_ac4_a_patient_with_two_active_treatments_shows_the_coming_appointments_of_both(f):
    c = f.c
    first, second = c.journey(c.p1), c.journey(c.p1)
    one = appointment(f.db, c.p1, c.d1, MON, time(9))
    two = appointment(f.db, c.p1, c.d1, MON + timedelta(days=1), time(9, 15))
    one.journey_id, two.journey_id = first.id, second.id
    past = appointment(f.db, c.p1, c.d1, f.today - timedelta(days=2), time(9))
    cancelled = appointment(f.db, c.p1, c.d1, MON, time(10), status="cancelled")
    f.db.flush()
    items = ok(f.get(f"/patients/{c.p1.id}/coming"))["items"]
    assert [i["id"] for i in items] == [one.id, two.id]
    assert {i["journey"]["id"] for i in items} == {first.id, second.id}
    assert past.id not in {i["id"] for i in items} and cancelled.id not in {i["id"] for i in items}
    error(f.get("/patients/999999999/coming"), 404, "not_found")


# --- AC7: the consultation's follow-up --------------------------------------------------------------


def test_ac7_only_a_submitted_consultation_puts_its_follow_up_on_the_list(f):
    cid, journey = f.consultation(due_in=2)
    assert f.tab("due")["items"] == []
    f.submit(cid)
    row = f.listed_of(cid)
    assert (row.source, row.state, row.list_due_on, row.list_journey_id) == (
        CONSULTATION, OPEN, f.today + timedelta(days=2), journey.id,
    )  # fmt: skip
    item = {i["id"]: i for i in f.tab("due")["items"]}[row.id]
    assert item["from"] == f.c.d1.name and item["source"] == CONSULTATION


def test_ac7_a_reopened_consultation_changes_the_list_only_when_submitted_again(f):
    cid, journey = f.consultation(due_in=2)
    f.submit(cid)
    row = f.listed_of(cid)
    f.db.add(
        FollowUpCall(
            organisation_id=f.org, branch_id=row.branch_id, follow_up_id=row.id, outcome_id=f.outcome().id,
            called_at=datetime.now(UTC),
        )
    )  # fmt: skip
    f.db.flush()
    f.reopen_consultation(cid)
    later = f.c.journey(f.c.p1)
    ok(f.c.link(cid, later.id), 201)
    f.save_follow_up(cid, 30, later)
    assert row.id in f.ids("due")  # the draft changed nothing on the list
    assert f.listed_of(cid).list_due_on == f.today + timedelta(days=2)
    f.submit(cid)
    again = f.listed_of(cid)
    assert again.id == row.id and again.list_due_on == f.today + timedelta(days=30)
    assert again.list_journey_id == later.id and row.id not in f.ids("due")
    assert len(f.calls(follow_up_id=row.id)) == 1  # the calls stay


def test_ac7_the_listed_row_keeps_its_place_when_f09_replaces_its_active_row(f):
    cid, journey = f.consultation(due_in=1)
    f.submit(cid)
    row = f.listed_of(cid)
    f.reopen_consultation(cid)
    c = f.c
    ok(c.client.put(
        f"/api/v1/consultations/{cid}", json={"version": c.version(cid), "follow_up": None},
        headers={**c.users["doctor"], **key()},
    ))  # fmt: skip
    f.save_follow_up(cid, 2, journey)
    f.submit(cid)
    again = f.listed_of(cid)
    assert again.id == row.id and again.list_due_on == f.today + timedelta(days=2)
    assert f.ids("due") == [row.id]


def test_ac7_resubmitted_as_not_required_it_leaves_the_list(f):
    cid, _ = f.consultation(due_in=1)
    f.submit(cid)
    row = f.listed_of(cid)
    f.reopen_consultation(cid)
    f.save_follow_up(cid, None, None)
    f.submit(cid)
    assert f.stored(row.id).list_due_on is None and f.ids("due") == []


def test_a_not_required_follow_up_never_reaches_the_list(f):
    c = f.c
    cid = c.started(c.visit(c.p1))["id"]
    journey = c.journey(c.p1)
    ok(c.link(cid, journey.id), 201)
    f.save_follow_up(cid, None, None)
    f.submit(cid)
    assert f.db.scalar(select(FollowUp.state).where(FollowUp.consultation_id == cid)) is None


# --- The Closed tab (Product Owner decision 4 of 22 December 2026 on #106) ---------------------------


def _closed(f: F, row: FollowUp, minutes_ago: int) -> None:
    row.state, row.close_reason = CLOSED, "Invented: moved away"
    row.closed_at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    row.closed_by = f.c.world.users["admin"].id
    f.db.flush()


def test_the_closed_tab_lists_the_branchs_closed_follow_ups_newest_closed_first(f, set_setting):
    c = f.c
    set_setting("patients.page_size", 2, organisation_id=f.org)
    older, newer, newest = f.follow_up(due_in=1), f.follow_up(c.p2, due_in=-30), f.follow_up(due_in=40)
    _closed(f, older, 30)
    _closed(f, newer, 20)
    _closed(f, newest, 10)
    elsewhere = f.follow_up(due_in=1, branch_id=c.a2.id)
    _closed(f, elsewhere, 5)
    still_open = f.follow_up(due_in=1)
    body = f.tab("closed")
    assert body["counts"]["closed"] == 3 and body["total"] == 3 and body["page_size"] == 2
    assert [i["id"] for i in body["items"]] == [newest.id, newer.id]
    assert [i["id"] for i in f.tab("closed", page=2)["items"]] == [older.id]
    item = body["items"][0]
    assert item["status"] == CLOSED and item["close_reason"] == "Invented: moved away" and item["closed_at"]
    assert [i["id"] for i in f.tab("closed", q=c.p2.patient_number)["items"]] == [newer.id]
    assert still_open.id not in {i["id"] for i in body["items"]} and elsewhere.id in f.tab_at(
        c.a2.id, "closed"
    )
    ok(f.reopen(newest))
    assert newest.id not in f.ids("closed") and f.tab("due")["counts"]["closed"] == 2


def test_the_closed_tab_needs_followups_view(f):
    for who in ("doctor", "pharmacist"):
        error(f.get("", who, tab="closed"), 403, "forbidden")


# --- Review N5: the Missed tab and the coming appointments follow F-08's own visibility ---------------


def test_without_appointments_view_the_missed_tab_and_coming_appointments_show_nothing(f):
    c = f.c
    appointment(f.db, c.p1, c.d1, f.today - timedelta(days=1), time(9))
    appointment(f.db, c.p1, c.d1, MON, time(9))
    headers = c.user(permissions=["followups.view", "patients.view"])
    body = ok(c.client.get(FOLLOWUPS, params={"tab": "missed"}, headers=headers))
    assert body["items"] == [] and body["counts"]["missed"] == 0
    assert ok(c.client.get(f"{FOLLOWUPS}/patients/{c.p1.id}/coming", headers=headers))["items"] == []


def test_coming_appointments_follow_f08s_doctor_rule(f):
    c = f.c
    own = c.new_doctor("Dr Invented Ownrule")
    mine = appointment(f.db, c.p1, own, MON, time(9))
    appointment(f.db, c.p1, c.d1, MON, time(10))  # another doctor's
    headers = c.user(permissions=["followups.view", "patients.view", "appointments.view"], doctor_id=own.id)
    items = ok(c.client.get(f"{FOLLOWUPS}/patients/{c.p1.id}/coming", headers=headers))["items"]
    assert [i["id"] for i in items] == [mine.id]


def test_a_closed_follow_up_taken_off_the_lists_by_a_resubmit_leaves_the_closed_tab_and_cannot_reopen(f):
    """Review 2 X1: closed, then its consultation resubmitted as "not required": it is on no list."""
    cid, _ = f.consultation(due_in=2)
    f.submit(cid)
    row = f.listed_of(cid)
    ok(f.close(row))
    assert row.id in f.ids("closed")
    f.reopen_consultation(cid)
    f.save_follow_up(cid, None, None)
    f.submit(cid)
    assert f.stored(row.id).list_due_on is None
    body = f.tab("closed")
    assert row.id not in {i["id"] for i in body["items"]} and body["counts"]["closed"] == 0
    error(f.reopen(row), 409, "follow_up_not_open")
    assert f.stored(row.id).state == CLOSED
