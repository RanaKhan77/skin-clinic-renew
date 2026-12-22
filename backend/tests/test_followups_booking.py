"""Booking from a follow-up and what F-08 does to it afterwards (F-16 slice 3; decision 7910169204 on #106,
scope 2; AC2, AC3, AC7; REQ-FUP-002, REQ-FUP-006, BR-FUP-036, AC-FUP-02). End to end through the API.
Every name, number and mobile is invented (inv#8)."""

from datetime import UTC, datetime, time, timedelta

import pytest
from sqlalchemy import func, select

from app.modules.appointments.models import Appointment, DoctorLeave
from app.modules.consultations.models import FollowUp
from app.modules.followups.models import FollowUpCall
from app.modules.followups.statuses import BOOKED, CLOSED, DONE, OPEN
from tests.appointments_support import MON, TUE, appointment, error, ok
from tests.followups_support import F, key, make


@pytest.fixture
def f(client, db, world, set_setting) -> F:
    made = make(client, db, world)
    # Today's 09:00 appointments must not be past their cut-off whatever the time of the run.
    set_setting("appointments.missed_cutoff", "next_morning", organisation_id=made.org)
    return made


def _appointments(f: F) -> int:
    return int(f.db.scalar(select(func.count()).select_from(Appointment)) or 0)


def _booked_to(f: F, row: FollowUp, appt: Appointment) -> FollowUp:
    """A follow-up booked for ``appt``, written directly (for the states a booking cannot reach)."""
    row.state, row.appointment_id = BOOKED, appt.id
    row.booked_at, row.booked_by = datetime.now(UTC), f.c.world.users["admin"].id
    f.db.flush()
    return row


# --- AC2: one appointment on the same treatment, and the follow-up Booked, both or neither ---------


def test_ac2_booking_makes_one_appointment_on_the_follow_ups_journey_and_marks_it_booked(f):
    c = f.c
    journey = c.journey(c.p1)
    row = f.follow_up(due_in=1, journey=journey)
    before = _appointments(f)
    body = ok(f.book(row), 201)
    assert _appointments(f) == before + 1
    made = f.db.get(Appointment, body["appointment"]["id"])
    assert made is not None and made.journey_id == journey.id and made.patient_id == c.p1.id
    assert (made.doctor_id, made.local_date, made.branch_id) == (c.d1.id, MON, row.branch_id)
    stored = f.stored(row.id)
    assert (stored.state, stored.appointment_id) == (BOOKED, made.id) and stored.booked_at is not None
    assert body["follow_up"]["status"] == BOOKED and body["follow_up"]["appointment_id"] == made.id
    assert row.id not in f.ids("due")


def test_ac2_a_booking_f08_refuses_leaves_the_follow_up_open_and_makes_no_appointment(f):
    c = f.c
    row = f.follow_up(due_in=1, journey=c.journey(c.p1))
    ok(f.book(f.follow_up(due_in=1, journey=c.journey(c.p1))), 201)  # takes MON 09:00
    before = _appointments(f)
    error(f.book(row), 409, "slot_taken")
    error(f.book(row, start_time="09:07"), 422, "not_a_slot")
    f.db.add(
        DoctorLeave(organisation_id=f.org, branch_id=c.a1.id, doctor_id=c.d1.id, date_from=TUE, date_to=TUE)
    )
    f.db.flush()
    error(f.book(row, date=TUE.isoformat()), 422, "slot_blocked")
    assert _appointments(f) == before
    stored = f.stored(row.id)
    assert (stored.state, stored.appointment_id, stored.version) == (OPEN, None, row.version)


def test_ac2_the_journey_rule_of_f08_applies(f):
    c = f.c
    journey = c.journey(c.p1)
    row = f.follow_up(due_in=1, journey=journey)
    journey.status = "on_hold"
    f.db.flush()
    error(f.book(row), 409, "journey_not_active")
    assert f.stored(row.id).state == OPEN


def test_booking_needs_appointments_manage_too(f):
    c = f.c
    row = f.follow_up(due_in=1, journey=c.journey(c.p1))
    only = c.user(permissions=["followups.view", "followups.manage"])
    r = c.client.post(
        f"/api/v1/followups/{row.id}/book", json={"version": row.version}, headers={**only, **key()}
    )
    error(r, 403, "forbidden")
    error(f.book(row, who="manager"), 403, "forbidden")
    error(f.book(row, who="doctor"), 403, "forbidden")
    assert f.stored(row.id).state == OPEN


def test_a_stale_copy_a_booked_or_a_closed_follow_up_is_refused(f):
    c = f.c
    row = f.follow_up(due_in=1, journey=c.journey(c.p1))
    error(f.book(row, version=row.version + 5), 409, "stale_record")
    error(f.book(row, version=None), 422, "version_required")
    ok(f.book(row), 201)
    error(f.book(row, start_time="09:15"), 409, "follow_up_not_open")
    closed = f.follow_up(due_in=1, journey=c.journey(c.p1))
    closed.state, closed.closed_at, closed.close_reason = CLOSED, datetime.now(UTC), "Invented"
    f.db.flush()
    error(f.book(closed, start_time="09:30"), 409, "follow_up_not_open")


def test_one_request_id_books_once(f):
    c = f.c
    row = f.follow_up(due_in=1, journey=c.journey(c.p1))
    body = {"version": row.version, "doctor_id": c.d1.id, "date": MON.isoformat(), "start_time": "09:00",
            "source": "phone"}  # fmt: skip
    idem = key()
    first = c.client.post(
        f"/api/v1/followups/{row.id}/book", json=body, headers={**c.users["reception"], **idem}
    )
    again = c.client.post(
        f"/api/v1/followups/{row.id}/book", json=body, headers={**c.users["reception"], **idem}
    )
    assert first.status_code == again.status_code == 201 and first.json() == again.json()
    assert (
        f.db.scalar(select(func.count()).select_from(Appointment).where(Appointment.patient_id == c.p1.id))
        == 1
    )


def test_with_journeys_off_the_appointment_takes_no_journey(f, set_setting):
    c = f.c
    journey = c.journey(c.p1)
    row = f.follow_up(due_in=1, journey=journey)
    set_setting("journeys.enabled", False, organisation_id=f.org)
    made = ok(f.book(row), 201)["appointment"]
    assert made["journey_id"] is None and f.stored(row.id).state == BOOKED


# --- AC3: reschedule, cancel, missed and rebook, arrival --------------------------------------------


def _appointment_post(f: F, path: str, body: dict, status: int = 200) -> dict:
    r = f.c.client.post(f"/api/v1/appointments{path}", json=body, headers={**f.c.users["reception"], **key()})
    return ok(r, status)


def test_ac3_a_reschedule_keeps_it_booked_and_a_cancel_returns_it_to_the_list(f):
    c = f.c
    row = f.follow_up(due_in=1, journey=c.journey(c.p1))
    appt = ok(f.book(row), 201)["appointment"]
    moved = _appointment_post(
        f,
        f"/{appt['id']}/reschedule",
        {"date": TUE.isoformat(), "start_time": "09:15", "version": appt["version"]},
    )["appointment"]
    stored = f.stored(row.id)
    assert (stored.state, stored.appointment_id) == (BOOKED, appt["id"])
    _appointment_post(
        f, f"/{appt['id']}/cancel", {"reason": "Invented: travelling", "version": moved["version"]}
    )
    stored = f.stored(row.id)
    assert (stored.state, stored.appointment_id, stored.booked_at) == (OPEN, None, None)
    assert row.id in f.ids("due")  # back on its list


def test_ac3_a_cancel_returns_an_overdue_follow_up_to_the_overdue_list(f):
    c = f.c
    row = f.follow_up(due_in=-20, journey=c.journey(c.p1))
    appt = ok(f.book(row), 201)["appointment"]
    assert row.id not in f.ids("overdue")
    _appointment_post(f, f"/{appt['id']}/cancel", {"reason": "Invented", "version": appt["version"]})
    assert row.id in f.ids("overdue")


def test_ac3_a_missed_appointment_shows_under_missed_and_rebooking_makes_it_booked_again(f):
    c = f.c
    row = f.follow_up(due_in=-3, journey=c.journey(c.p1))
    missed = appointment(f.db, c.p1, c.d1, f.today - timedelta(days=2), time(9))
    missed.journey_id = row.list_journey_id
    _booked_to(f, row, missed)
    listed = f.tab("missed")
    assert [(i["id"], i["follow_up_id"]) for i in listed["items"]] == [(missed.id, row.id)]
    assert row.id not in f.ids("due") and row.id not in f.ids("overdue")
    rebooked = _appointment_post(
        f, "", {"patient_id": c.p1.id, "doctor_id": c.d1.id, "date": MON.isoformat(), "start_time": "09:00",
                "source": "phone", "rebooked_from_id": missed.id, "journey_id": row.list_journey_id}, 201,
    )["appointment"]  # fmt: skip
    stored = f.stored(row.id)
    assert (stored.state, stored.appointment_id) == (BOOKED, rebooked["id"])
    assert rebooked["follow_up_id"] == row.id
    assert f.tab("missed")["items"] == []


def test_ac3_closing_a_missed_appointment_returns_its_follow_up_to_the_list(f):
    c = f.c
    row = f.follow_up(due_in=-3, journey=c.journey(c.p1))
    missed = appointment(f.db, c.p1, c.d1, f.today - timedelta(days=2), time(9))
    _booked_to(f, row, missed)
    _appointment_post(
        f, f"/{missed.id}/close-missed", {"reason": "Invented: no rebooking", "version": missed.version}
    )
    stored = f.stored(row.id)
    assert (stored.state, stored.appointment_id) == (OPEN, None) and row.id in f.ids("due")


def test_ac3_arrival_makes_it_done(f):
    c = f.c
    row = f.follow_up(due_in=0, journey=c.journey(c.p1))
    today_appt = appointment(f.db, c.p1, c.d1, f.today, time(9))
    _booked_to(f, row, today_appt)
    _appointment_post(f, f"/{today_appt.id}/arrive", {"version": today_appt.version}, 201)
    stored = f.stored(row.id)
    assert (stored.state, stored.appointment_id) == (DONE, today_appt.id) and stored.done_at is not None
    item = ok(f.get(f"/{row.id}"))["follow_up"]
    assert item["status"] == DONE and item["appointment"]["status"] == "arrived"


def test_an_appointment_not_from_a_follow_up_changes_no_follow_up(f):
    c = f.c
    row = f.follow_up(due_in=1, journey=c.journey(c.p1))
    other = appointment(f.db, c.p1, c.d1, MON, time(10))
    _appointment_post(f, f"/{other.id}/cancel", {"reason": "Invented", "version": other.version})
    assert f.stored(row.id).version == row.version


# --- REQ-FUP-006: planned follow-ups are told apart from other visits ------------------------------


def test_appointments_the_arrived_list_and_the_visit_list_show_the_follow_up(f):
    c = f.c
    row = f.follow_up(due_in=0, journey=c.journey(c.p1))
    today_appt = appointment(f.db, c.p1, c.d1, f.today, time(9))
    plain = appointment(f.db, c.p2, c.d1, f.today, time(9, 15))
    _booked_to(f, row, today_appt)
    headers = c.users["reception"]
    day = ok(c.client.get("/api/v1/appointments/day", params={"date": f.today.isoformat()}, headers=headers))
    shown = {a["id"]: a["follow_up_id"] for a in day["appointments"]}
    assert shown[today_appt.id] == row.id and shown[plain.id] is None
    detail = ok(c.client.get(f"/api/v1/appointments/{today_appt.id}", headers=headers))
    assert detail["appointment"]["follow_up_id"] == row.id
    _appointment_post(f, f"/{today_appt.id}/arrive", {"version": today_appt.version}, 201)
    _appointment_post(f, f"/{plain.id}/arrive", {"version": plain.version}, 201)
    arrived = ok(c.client.get("/api/v1/appointments/arrived", headers=headers))["items"]
    assert {a["appointment_id"]: a["follow_up_id"] for a in arrived} == {
        today_appt.id: row.id,
        plain.id: None,
    }
    visits = ok(c.client.get(f"/api/v1/patients/{c.p1.id}/visits", headers=headers))["items"]
    assert [v["follow_up_id"] for v in visits] == [row.id]
    others = ok(c.client.get(f"/api/v1/patients/{c.p2.id}/visits", headers=headers))["items"]
    assert [v["follow_up_id"] for v in others] == [None]


# --- AC7: a resubmitted consultation keeps the booking ----------------------------------------------


def test_ac7_resubmitting_the_consultation_keeps_the_booking_and_the_calls(f):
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
    appt = ok(f.book(row), 201)["appointment"]
    assert appt["journey_id"] == journey.id
    f.reopen_consultation(cid)
    f.save_follow_up(cid, 9, journey)
    f.submit(cid)
    stored = f.listed_of(cid)
    assert (stored.id, stored.state, stored.appointment_id) == (row.id, BOOKED, appt["id"])
    assert stored.list_due_on == f.today + timedelta(days=9)
    assert len(f.calls(follow_up_id=row.id)) == 1
