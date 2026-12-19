"""Booking for an existing or a new patient, the taken slot and overbooking with its cap, reschedule and
cancel (F-08-T2; task #57 AC1 to AC4, AC6; Master PRD F-08-T02, F-08-T04; PRD #55 req. 5 to 11, 13,
16 to 18, 21 to 23; AC-APT-01; REQ-APT-001 to 004, 006, 008, 010; BR-APT-012, 013, 015; tech spec #55
§Architecture booking, double booking under concurrency, reschedule, cancel; inv#2, inv#3, inv#5,
inv#6, inv#8, inv#11, inv#17, inv#21).

End to end through the API, except the races: two bookings at once need committed data on two
connections, so those tests commit an invented organisation and remove it afterwards. Every name,
number and mobile is invented (inv#8).
"""

import logging
import threading
import time as clock
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import Connection, delete, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.modules.access.models import AppUser
from app.modules.appointments import service
from app.modules.appointments.models import Appointment, AppointmentStatusEvent, DoctorLeave, Holiday
from app.modules.appointments.schemas import AppointmentIn, HolidayIn, LeaveIn
from app.modules.audit.models import AuditLog
from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
from app.modules.masters.models.lists import AppointmentType
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient
from app.modules.settings.models import SettingValue
from tests.appointments_support import (
    MON,
    SECRET_NAME,
    TUE,
    Scene,
    appointment,
    close_patient,
    counters,
    counts,
    doctor,
    error,
    make_scene,
    ok,
    outside_branch,
    patient,
    role_user,
    today,
    user_with,
    utc,
    walk_in_doctor,
    walk_in_slot,
)
from tests.conftest import sign_in


@pytest.fixture
def scene(client, db, world) -> Scene:
    return make_scene(client, db, world)


def _events(db: Session, appointment_id: int) -> list[AppointmentStatusEvent]:
    return list(
        db.scalars(
            select(AppointmentStatusEvent)
            .where(AppointmentStatusEvent.appointment_id == appointment_id)
            .order_by(AppointmentStatusEvent.id)
        )
    )


# --- Booking checks 1 to 8 (PRD req. 5, 10, 13, 16, 18) ------------------------------------------


def test_a_booking_holds_the_patient_doctor_slot_type_and_source_and_writes_the_booked_event(db, scene):
    body = ok(scene.book(note="Invented note"), 201)
    row = body["appointment"]
    assert (row["status"], row["start"], row["end"], row["local_date"]) == (
        "scheduled", "09:00", "09:15", MON.isoformat(),
    )  # fmt: skip
    assert (row["patient_id"], row["doctor_id"], row["branch_id"]) == (scene.p1.id, scene.d1.id, scene.a1.id)
    assert (row["source"], row["note"], row["overbooked"]) == ("phone", "Invented note", False)
    assert row["appointment_type"] == "Consultation"  # the locked value is the default type
    assert "visit" not in body or body["visit"] is None  # a booking opens no visit
    stored = db.get(Appointment, row["id"])
    assert stored.journey_id is None  # PRD req. 18: the journey link stays empty until F-10
    assert stored.starts_at == utc(MON, "09:00") and stored.ends_at == utc(MON, "09:15")
    events = _events(db, stored.id)
    assert [(e.kind, e.to_starts_at, e.to_doctor_id, e.overbooked) for e in events] == [
        ("booked", utc(MON, "09:00"), scene.d1.id, False)
    ]
    assert events[0].user_id == scene.world.users["admin"].id
    audited = db.scalar(
        select(AuditLog).where(
            AuditLog.table_name == "appointment",
            AuditLog.record_id == str(stored.id),
            AuditLog.action == "insert",
        )
    )
    assert audited is not None


def test_the_same_request_id_books_once(db, scene):
    headers = {**scene.admin, "Idempotency-Key": uuid.uuid4().hex}
    body = {
        "patient_id": scene.p1.id, "doctor_id": scene.d1.id, "date": MON.isoformat(),
        "start_time": "09:00", "source": "phone",
    }  # fmt: skip
    first = ok(scene.client.post("/api/v1/appointments", json=body, headers=headers), 201)
    again = scene.client.post("/api/v1/appointments", json=body, headers=headers)
    assert again.status_code == 201 and again.headers.get("Idempotent-Replay") == "true"
    assert again.json()["appointment"]["id"] == first["appointment"]["id"]
    assert counts(db)[2] == 1


def test_an_inactive_appointment_type_is_refused_naming_the_field(db, scene):
    retired = AppointmentType(organisation_id=scene.org, name="Invented Retired Type", is_active=False)
    db.add(retired)
    db.flush()
    err = error(scene.book(appointment_type_id=retired.id), 422, "invalid_value")
    assert err["field"] == "appointment_type_id"
    assert counts(db)[2] == 0


def test_a_type_without_the_needs_journey_flag_books_without_a_journey(db, scene):
    # F-10 (task #64): the rule reads the type's flag; a flagged type is refused without a journey
    # in tests/test_journey_link.py.
    follow_up = AppointmentType(
        organisation_id=scene.org, name="Invented Follow-up", is_active=True, needs_journey=False
    )
    db.add(follow_up)
    db.flush()
    row = ok(scene.book(appointment_type_id=follow_up.id), 201)["appointment"]
    assert row["appointment_type_id"] == follow_up.id
    assert db.get(Appointment, row["id"]).journey_id is None


def test_an_outside_location_is_refused(db, scene):
    camp = outside_branch(db, scene.world)
    err = error(scene.book(branch_id=camp.id), 409, "outside_location")
    assert err["message"] == "Appointments are made only at clinic branches."
    assert counts(db)[2] == 0


def test_the_doctor_must_work_at_the_branch(db, scene):
    elsewhere = doctor(db, scene.a2, "Dr Invented Elsewhere")
    err = error(scene.book(doctor_id=elsewhere.id), 422, "doctor_not_at_branch")
    assert err["field"] == "doctor_id"
    err = error(scene.book(doctor_id=None), 422, "required")
    assert err["field"] == "doctor_id"


def test_the_time_must_be_the_start_of_a_slot(db, scene):
    for start in ("09:07", "11:00", "08:45"):
        err = error(scene.book(start_time=start), 422, "not_a_slot")
        assert err["field"] == "start_time", start
    assert error(scene.book(start_time=None), 422, "required")["field"] == "start_time"
    assert error(scene.book(date=None), 422, "required")["field"] == "date"
    assert counts(db)[2] == 0


def test_a_past_slot_is_refused_and_the_current_one_is_not(db, scene):
    yesterday = today() - timedelta(days=1)
    err = error(scene.book(date=yesterday.isoformat()), 422, "time_past")
    assert err["field"] == "start_time"
    walk_in = walk_in_doctor(db, scene.a1)
    day, start = walk_in_slot()
    row = ok(scene.book(doctor_id=walk_in.id, date=day.isoformat(), start_time=start, source="walk_in"), 201)
    assert row["appointment"]["start"] == start


def test_a_holiday_and_leave_block_the_slot(db, scene):
    r = scene.post("/holidays", {"holiday_date": MON.isoformat(), "name": "Invented Festival"})
    ok(r, 201)
    err = error(scene.book(), 422, "slot_blocked")
    assert err["details"]["kind"] == "holiday"
    r = scene.post(
        "/leave",
        {"doctor_id": scene.d1.id, "date_from": TUE.isoformat(), "from_time": "09:00", "to_time": "09:30"},
    )
    ok(r, 201)
    err = error(scene.book(date=TUE.isoformat(), start_time="09:15"), 422, "slot_blocked")
    assert err["details"]["kind"] == "leave"
    ok(scene.book(date=TUE.isoformat(), start_time="09:30"), 201)  # after the part-day leave


def test_the_source_is_required_and_from_the_fixed_list(db, scene):
    assert error(scene.book(source=None), 422, "required")["field"] == "source"
    assert error(scene.book(source="fax"), 422, "invalid_value")["field"] == "source"
    for n, source in enumerate(("walk_in", "phone", "website", "whatsapp", "other")):
        row = ok(
            scene.book(
                source=source, start_time=f"09:{15 * (n % 4):02d}", date=(MON if n < 4 else TUE).isoformat()
            ),
            201,
        )
        assert row["appointment"]["source"] == source


def test_exactly_one_of_patient_and_new_patient(db, scene):
    assert error(scene.book(patient_id=None), 422, "required")["field"] == "patient_id"
    both = scene.book(new_patient={"full_name": "Invented Both", "mobile": "9000071101"})
    assert error(both, 422, "invalid_value")["field"] == "new_patient"
    assert counts(db)[2] == 0


def test_a_closed_or_inactive_patient_cannot_be_booked(db, scene):
    close_patient(db, scene.p2, scene.p1, scene.world.users["admin"].id)
    scene.p3.is_active = False
    db.flush()
    error(scene.book(patient_id=scene.p2.id), 409, "patient_closed")
    error(scene.book(patient_id=scene.p3.id), 409, "patient_inactive")
    assert counts(db)[2] == 0


def test_another_organisations_patient_doctor_and_branch_answer_not_found(db, scene, other_world):
    b1 = other_world.branches[0]
    theirs = patient(db, b1, "ZQB0091", "Invented Their Patient", "+919000071091")
    their_doctor = doctor(db, b1, "Dr Invented Theirs")
    error(scene.book(patient_id=theirs.id), 404, "not_found")
    error(scene.book(doctor_id=their_doctor.id), 404, "not_found")
    error(scene.book(branch_id=b1.id), 404, "not_found")
    assert counts(db)[2] == 0


def test_booking_needs_appointments_manage(db, scene):
    viewer = user_with(
        db, scene.world, "orga.viewer2", ["appointments.view", "appointments.view_all"], scene.a1
    )
    r = scene.book(headers=sign_in(scene.client, viewer.username))
    assert r.status_code == 403, r.text
    assert counts(db)[2] == 0


# --- The taken slot and overbooking (PRD req. 11; AC-APT-01) ---------------------------------------


@pytest.mark.parametrize(
    ("setting_on", "with_permission"), [(False, False), (False, True), (True, False), (True, True)]
)
def test_a_taken_slot_answers_slot_taken_unless_the_setting_is_on_and_the_user_holds_the_permission(
    db, scene, set_setting, setting_on, with_permission
):
    if setting_on:
        set_setting("appointments.overbooking", True, organisation_id=scene.org)
    ok(scene.book(), 201)
    if with_permission:
        headers = scene.admin
    else:  # reception books but does not overbook by default
        headers = sign_in(
            scene.client, role_user(db, scene.world, "orga.reception1", "reception", scene.a1).username
        )
    allowed = setting_on and with_permission
    # Without asking to overbook, a taken slot is "Slot taken", with whether it may be overbooked.
    err = error(scene.book(headers=headers, patient_id=scene.p2.id), 409, "slot_taken")
    assert err["message"] == "Slot taken"
    assert err["details"]["can_overbook"] is allowed
    r = scene.book(headers=headers, patient_id=scene.p2.id, overbook=True)
    if allowed:
        row = ok(r, 201)["appointment"]
        assert row["overbooked"] is True and row["start"] == "09:00"
    else:
        err = error(r, 409, "slot_taken")
        assert err["details"]["can_overbook"] is False
    assert counts(db)[2] == (2 if allowed else 1)


def test_an_overbooking_has_its_flag_event_and_dedicated_audit_event(db, scene, set_setting):
    set_setting("appointments.overbooking", True, organisation_id=scene.org)
    first = ok(scene.book(), 201)["appointment"]
    extra = ok(scene.book(patient_id=scene.p2.id, overbook=True), 201)["appointment"]
    stored = db.get(Appointment, extra["id"])
    assert stored.overbooked is True
    assert [(e.kind, e.overbooked) for e in _events(db, stored.id)] == [("booked", True)]
    audit = db.scalars(select(AuditLog).where(AuditLog.action == "appointment_overbooked")).all()
    assert len(audit) == 1
    event = audit[0]
    assert (event.table_name, event.record_id) == ("appointment", str(stored.id))
    assert event.after["doctor_id"] == scene.d1.id
    assert event.after["holder_ids"] == [first["id"]]
    assert SECRET_NAME not in str(event.after) and "Invented Second Person" not in str(event.after)
    from app.modules.audit.activity import TYPES

    assert TYPES["appointment_overbooked"].label


@pytest.mark.parametrize("cap", [1, 2])
def test_the_overbooking_cap_holds(db, scene, set_setting, cap):
    set_setting("appointments.overbooking", True, organisation_id=scene.org)
    if cap != 1:
        set_setting("appointments.overbook_max_per_slot", cap, organisation_id=scene.org)
    ok(scene.book(), 201)
    extra_patients = [scene.p2, scene.p3]
    for who in extra_patients[:cap]:
        ok(scene.book(patient_id=who.id, overbook=True), 201)
    beyond = patient(scene.db, scene.a1, "ZQB0099", "Invented Beyond Person", "+919000071099")
    err = error(scene.book(patient_id=beyond.id, overbook=True), 409, "overbook_limit")
    assert err["message"] == "No more patients can be added to this slot"
    assert err["details"]["limit"] == cap
    # Once the cap is reached the slot is no longer offered for overbooking.
    assert error(scene.book(patient_id=beyond.id), 409, "slot_taken")["details"]["can_overbook"] is False
    assert counts(db)[2] == 1 + cap


def test_the_cap_counts_the_patients_in_the_slot_after_the_base_booking_is_cancelled(db, scene, set_setting):
    """Verify R3 (review #57 F2): the extra patients are the active appointments in the slot minus one.
    With cap 1: A, B as the extra one, A cancelled; the slot holds one patient, so C can be added
    (a plain booking is told the slot may be overbooked), and the cap then holds again."""
    set_setting("appointments.overbooking", True, organisation_id=scene.org)
    base = ok(scene.book(), 201)["appointment"]
    ok(scene.book(patient_id=scene.p2.id, overbook=True), 201)
    ok(scene.post(f"/{base['id']}/cancel", {"version": base["version"], "reason": "Invented reason"}))
    taken = error(scene.book(patient_id=scene.p3.id), 409, "slot_taken")
    assert taken["details"]["can_overbook"] is True
    third = ok(scene.book(patient_id=scene.p3.id, overbook=True), 201)["appointment"]
    assert third["start"] == "09:00"
    beyond = patient(scene.db, scene.a1, "ZQB0098", "Invented Later Person", "+919000071098")
    error(scene.book(patient_id=beyond.id, overbook=True), 409, "overbook_limit")
    assert error(scene.book(patient_id=beyond.id), 409, "slot_taken")["details"]["can_overbook"] is False


def test_the_overbooking_settings_are_built_and_declared():
    from app.modules.settings.catalogue import CATALOGUE

    assert CATALOGUE["appointments.overbooking"].stage == "built"
    cap = CATALOGUE["appointments.overbook_max_per_slot"]
    assert (cap.scope, cap.type, cap.default, cap.minimum, cap.maximum, cap.stage) == (
        "organisation", "int", 1, 1, 5, "built",
    )  # fmt: skip


# --- A leave save's lock cost does not grow with its length (review #57 F1) ------------------------


def _advisory_locks(db: Session) -> int:
    return int(
        db.scalar(
            text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()")
        )
        or 0
    )


@pytest.mark.parametrize("last_day", ["one_year", "2099-12-31"])
def test_a_long_leave_saves_with_a_small_constant_number_of_locks(db, scene, last_day):
    """A leave far into the future saves (no "out of shared memory") and the save holds the same few
    advisory locks as a one-day leave, whatever its length."""
    assert _advisory_locks(db) == 0
    date_to = (today() + timedelta(days=365)).isoformat() if last_day == "one_year" else last_day
    r = scene.post("/leave", {"doctor_id": scene.d1.id, "date_from": today().isoformat(), "date_to": date_to})
    assert r.status_code == 201, r.text[:300]
    assert r.json()["leave"]["date_to"] == date_to
    assert _advisory_locks(db) <= 2


# --- A slot overlapped by an earlier, longer appointment is taken (T1 review F1) -------------------


def test_a_slot_overlapped_by_an_appointment_that_started_earlier_is_taken(db, scene):
    long_one = appointment(db, scene.p2, scene.d1, MON, time(9), minutes=30)  # 09:00 to 09:30
    day = ok(scene.get("/day", date=MON.isoformat()))
    column = next(c for c in day["columns"] if c["doctor_id"] == scene.d1.id)
    states = {s["start"]: s for s in column["slots"]}
    assert states["09:15"]["state"] == "taken" and states["09:15"]["appointment_ids"] == [long_one.id]
    assert states["09:30"]["state"] == "free"
    slots = ok(scene.get("/slots", doctor_id=scene.d1.id, date=MON.isoformat()))["slots"]
    assert next(s for s in slots if s["start"] == "09:15")["state"] == "taken"
    error(scene.book(start_time="09:15"), 409, "slot_taken")
    ok(scene.book(start_time="09:30"), 201)


# --- A slot taken by the doctor at another branch (Verify R4; review #57 F3) ------------------------


def test_a_slot_taken_by_the_doctor_at_another_branch_shows_taken_with_ids_only(db, scene):
    """The booking check counts the doctor's appointments at any branch; the day view and the slot
    list now agree: the slot is taken, naming the other branch's appointment by id only."""
    db.add(DoctorBranch(organisation_id=scene.org, branch_id=scene.a2.id, doctor_id=scene.d1.id))
    db.flush()
    away = appointment(db, scene.p1, scene.d1, MON, time(9), minutes=30, branch=scene.a2)  # 09:00-09:30
    desk = role_user(db, scene.world, "orga.reception.a1only", "reception", scene.a1)
    for headers in (scene.admin, sign_in(scene.client, desk.username)):
        r = scene.get("/day", headers=headers, date=MON.isoformat())
        day = ok(r)
        column = next(c for c in day["columns"] if c["doctor_id"] == scene.d1.id)
        states = {s["start"]: s for s in column["slots"]}
        for start in ("09:00", "09:15"):
            assert states[start]["state"] == "taken", start
            assert states[start]["appointment_ids"] == [] and states[start]["other_branch_ids"] == [away.id]
        assert states["09:30"]["state"] == "free" and states["09:30"]["other_branch_ids"] == []
        assert away.id not in [a["id"] for a in day["appointments"]]
        listed = ok(scene.get("/slots", headers=headers, doctor_id=scene.d1.id, date=MON.isoformat()))
        slot = next(s for s in listed["slots"] if s["start"] == "09:15")
        assert (slot["state"], slot["other_branch_ids"]) == ("taken", [away.id])
        assert SECRET_NAME not in r.text and SECRET_NAME not in str(listed)
        assert scene.a2.name not in r.text
    error(scene.book(start_time="09:15"), 409, "slot_taken")


# --- A new patient through F-06's checks (PRD req. 17; AC3) ---------------------------------------


def _new_patient(scene: Scene, **over: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "full_name": "Invented Nila Varghese",
        "mobile": "9000071201",
        "gender_id": scene.gender.id,
        "date_of_birth": "1990-06-15",
    }
    fields.update(over)
    return {k: v for k, v in fields.items() if v is not None}


def test_a_new_patient_is_registered_and_booked_in_one_step_without_a_visit(db, scene):
    before = counts(db)
    body = ok(scene.book(patient_id=None, new_patient=_new_patient(scene)), 201)
    made = body["patient"]
    assert made["patient_number"] and made["full_name"] == "Invented Nila Varghese"
    stored = db.get(Patient, made["id"])
    assert stored.mobile == "+919000071201" and stored.branch_id == scene.a1.id
    assert body["appointment"]["patient_id"] == stored.id
    after = counts(db)
    assert (after[0] - before[0], after[1] - before[1], after[2] - before[2]) == (1, 0, 1)


def test_a_new_patient_missing_a_required_field_saves_nothing_and_takes_no_number(db, scene):
    before, numbers = counts(db), counters(db)
    err = error(scene.book(patient_id=None, new_patient=_new_patient(scene, gender_id=None)), 422, "required")
    assert err["field"] == "new_patient.gender_id" and err["message"] == "Gender is required."
    assert counts(db) == before and counters(db) == numbers


def test_possible_duplicates_are_listed_until_the_new_patient_is_confirmed(db, scene):
    before, numbers = counts(db), counters(db)
    same_mobile = _new_patient(scene, mobile="9000071001")  # the mobile of an existing patient
    err = error(scene.book(patient_id=None, new_patient=same_mobile), 409, "possible_duplicates")
    assert [i["id"] for i in err["details"]["items"]] == [scene.p1.id]
    assert counts(db) == before and counters(db) == numbers
    body = ok(scene.book(patient_id=None, new_patient={**same_mobile, "confirm_new": True}), 201)
    assert body["patient"]["id"] != scene.p1.id
    saved = db.scalars(select(AuditLog).where(AuditLog.action == "patient_saved_despite_duplicate")).all()
    assert [a.record_id for a in saved] == [str(body["patient"]["id"])]


def test_a_refused_booking_of_a_new_patient_takes_no_number_and_leaves_no_patient(db, scene):
    ok(scene.book(), 201)
    before, numbers = counts(db), counters(db)
    error(scene.book(patient_id=None, new_patient=_new_patient(scene)), 409, "slot_taken")
    error(scene.book(patient_id=None, new_patient=_new_patient(scene), start_time="09:07"), 422, "not_a_slot")
    assert counts(db) == before and counters(db) == numbers


def test_a_new_patient_needs_patients_manage(db, scene):
    desk = user_with(
        db, scene.world, "orga.diaryonly",
        ["appointments.view", "appointments.view_all", "appointments.manage", "patients.view"], scene.a1,
    )  # fmt: skip
    headers = sign_in(scene.client, desk.username)
    before = counts(db)
    r = scene.book(headers=headers, patient_id=None, new_patient=_new_patient(scene))
    assert r.status_code == 403, r.text
    assert counts(db) == before
    ok(scene.book(headers=headers), 201)  # an existing patient needs only appointments.manage


# --- Reschedule (PRD req. 8; AC4) -----------------------------------------------------------------


def _reschedule(scene: Scene, row: dict[str, Any], **body: Any) -> Any:
    return scene.post(f"/{row['id']}/reschedule", {"version": row["version"], **body})


def test_reschedule_keeps_the_earlier_times_as_events(db, scene):
    row = ok(scene.book(), 201)["appointment"]
    row = ok(_reschedule(scene, row, date=MON.isoformat(), start_time="10:00"))["appointment"]
    assert (row["start"], row["local_date"]) == ("10:00", MON.isoformat())
    row = ok(
        _reschedule(
            scene,
            row,
            date=TUE.isoformat(),
            start_time="10:20",
            doctor_id=scene.d2.id,
            reason="Invented reason",
        )
    )["appointment"]
    assert (row["start"], row["end"], row["doctor_id"]) == ("10:20", "10:40", scene.d2.id)
    events = _events(db, row["id"])
    assert [(e.kind, e.from_starts_at, e.to_starts_at) for e in events] == [
        ("booked", None, utc(MON, "09:00")),
        ("rescheduled", utc(MON, "09:00"), utc(MON, "10:00")),
        ("rescheduled", utc(MON, "10:00"), utc(TUE, "10:20")),
    ]
    assert (events[2].from_doctor_id, events[2].to_doctor_id, events[2].reason) == (
        scene.d1.id, scene.d2.id, "Invented reason",
    )  # fmt: skip
    details = ok(scene.get(f"/{row['id']}"))
    assert [e["kind"] for e in details["events"]] == ["rescheduled", "rescheduled", "booked"]  # newest first
    assert details["events"][1]["from_start"] == "09:00" and details["events"][1]["to_start"] == "10:00"
    # The earlier slot is free again.
    ok(scene.book(patient_id=scene.p2.id), 201)


def test_reschedule_from_an_outdated_copy_answers_409(db, scene):
    row = ok(scene.book(), 201)["appointment"]
    ok(_reschedule(scene, row, date=MON.isoformat(), start_time="10:00"))
    error(_reschedule(scene, row, date=MON.isoformat(), start_time="10:15"), 409, "stale_record")
    assert db.get(Appointment, row["id"]).starts_at == utc(MON, "10:00")


def test_reschedule_to_a_past_taken_or_blocked_time_is_refused_and_changes_nothing(db, scene):
    row = ok(scene.book(), 201)["appointment"]
    ok(scene.book(patient_id=scene.p2.id, start_time="10:00"), 201)
    yesterday = today() - timedelta(days=1)
    error(_reschedule(scene, row, date=yesterday.isoformat(), start_time="09:00"), 422, "time_past")
    error(_reschedule(scene, row, date=MON.isoformat(), start_time="10:00"), 409, "slot_taken")
    error(_reschedule(scene, row, date=MON.isoformat(), start_time="10:05"), 422, "not_a_slot")
    ok(scene.post("/holidays", {"holiday_date": TUE.isoformat(), "name": "Invented Festival"}), 201)
    error(_reschedule(scene, row, date=TUE.isoformat(), start_time="09:00"), 422, "slot_blocked")
    stored = db.get(Appointment, row["id"])
    db.refresh(stored)
    assert (stored.starts_at, stored.version) == (utc(MON, "09:00"), row["version"])
    assert [e.kind for e in _events(db, stored.id)] == ["booked"]


def test_only_a_scheduled_appointment_is_rescheduled(db, scene):
    gone = appointment(db, scene.p1, scene.d1, MON, time(9), status="cancelled")
    r = scene.post(
        f"/{gone.id}/reschedule", {"version": gone.version, "date": MON.isoformat(), "start_time": "10:00"}
    )
    error(r, 409, "appointment_not_scheduled")


# --- Cancel (PRD req. 9; AC4) ---------------------------------------------------------------------


def test_cancel_needs_a_reason(db, scene):
    row = ok(scene.book(), 201)["appointment"]
    for reason in (None, "", "   "):
        body = (
            {"version": row["version"]} if reason is None else {"version": row["version"], "reason": reason}
        )
        err = error(scene.post(f"/{row['id']}/cancel", body), 422, "required")
        assert err["field"] == "reason"
    assert db.get(Appointment, row["id"]).status == "scheduled"


def test_cancel_frees_the_slot_and_the_appointment_stays_readable(db, scene):
    row = ok(scene.book(), 201)["appointment"]
    cancelled = ok(
        scene.post(f"/{row['id']}/cancel", {"version": row["version"], "reason": "Invented reason"})
    )
    assert cancelled["appointment"]["status"] == "cancelled"
    events = _events(db, row["id"])
    assert [(e.kind, e.reason) for e in events] == [("booked", None), ("cancelled", "Invented reason")]
    ok(scene.book(patient_id=scene.p2.id), 201)  # the slot is free again
    details = ok(scene.get(f"/{row['id']}"))
    assert details["appointment"]["status"] == "cancelled" and details["events"][0]["kind"] == "cancelled"
    again = scene.post(
        f"/{row['id']}/cancel", {"version": cancelled["appointment"]["version"], "reason": "Invented again"}
    )
    error(again, 409, "appointment_not_scheduled")
    stale = scene.post(f"/{row['id']}/cancel", {"version": row["version"], "reason": "Invented reason"})
    assert stale.status_code == 409


def test_appointment_details_answer_not_found_for_another_organisation(db, scene, other_world):
    row = ok(scene.book(), 201)["appointment"]
    intruder = sign_in(scene.client, other_world.users["admin"].username)
    r = scene.get(f"/{row['id']}", headers=intruder)
    assert r.status_code == 404 and SECRET_NAME not in r.text
    for path, body in (
        ("reschedule", {"version": 1, "date": MON.isoformat(), "start_time": "10:00"}),
        ("cancel", {"version": 1, "reason": "Invented"}),
        ("arrive", {}),
    ):
        r = scene.post(f"/{row['id']}/{path}", body, headers=intruder)
        assert r.status_code == 404, (path, r.text)
    assert db.get(Appointment, row["id"]).status == "scheduled"


def test_no_patient_name_reaches_a_log(db, scene, caplog):
    caplog.set_level(logging.DEBUG)
    ok(scene.book(), 201)
    error(scene.book(patient_id=scene.p2.id), 409, "slot_taken")
    ok(
        scene.book(
            patient_id=None,
            new_patient=_new_patient(scene, full_name=SECRET_NAME + " Junior"),
            start_time="09:15",
        ),
        201,
    )
    assert SECRET_NAME not in caplog.text


# --- Two bookings at once (PRD req. 11, 23; inv#11; AC1, AC2) --------------------------------------
#
# These need real concurrent transactions, so their data is committed to the test database (audit off,
# so nothing append-only is written) and deleted at the end. Every session has its own connection.

WAIT_SECONDS = 5.0
JOIN_SECONDS = 15.0


@contextmanager
def _own_session(engine) -> Iterator[Session]:
    conn: Connection = engine.connect()
    conn.execute(text("SET lock_timeout = '10s'"))
    conn.commit()
    session = Session(bind=conn, expire_on_commit=False)
    session.info["audit_disabled"] = True
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        conn.rollback()
        conn.execute(text("RESET lock_timeout"))
        conn.commit()
        conn.close()


@dataclass
class Diary:
    actor: Actor
    branch_id: int
    doctor_id: int
    patient_ids: list[int]

    def body(self, n: int, **over: Any) -> AppointmentIn:
        values: dict[str, Any] = {
            "patient_id": self.patient_ids[n], "doctor_id": self.doctor_id, "date": MON,
            "start_time": time(9), "source": "phone",
        }  # fmt: skip
        values.update(over)
        return AppointmentIn(**values)


@contextmanager
def _committed_diary(engine, *, overbooking: bool = False, cap: int | None = None) -> Iterator[Diary]:
    """An invented organisation, clinic branch, doctor working every day 09:00 to 10:00, and four
    patients, committed; everything is removed afterwards."""
    with _own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "RC" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic"
            )
            setup.add(branch)
            setup.flush()
            setup.add(
                AppointmentType(organisation_id=org.id, name="Consultation", system_code="consultation")
            )
            race_doctor = Doctor(organisation_id=org.id, name="Dr Invented Race")
            setup.add(race_doctor)
            setup.flush()
            setup.add(DoctorBranch(organisation_id=org.id, branch_id=branch.id, doctor_id=race_doctor.id))
            for weekday in range(7):
                setup.add(
                    DoctorSchedule(
                        organisation_id=org.id, branch_id=branch.id, doctor_id=race_doctor.id,
                        weekday=weekday, start_time=time(9), end_time=time(10), slot_minutes=15,
                    )
                )  # fmt: skip
            patients = [
                Patient(
                    organisation_id=org.id,
                    branch_id=branch.id,
                    patient_number=f"{code}{i}",
                    full_name=f"Invented Race Person {i}",
                    mobile=f"+91900007{i:04d}",
                )  # fmt: skip
                for i in range(4)
            ]
            setup.add_all(patients)
            if overbooking:
                setup.add(
                    SettingValue(
                        organisation_id=org.id,
                        key="appointments.overbooking",
                        scope="organisation",
                        value=True,
                    )
                )
            if cap is not None:
                setup.add(
                    SettingValue(
                        organisation_id=org.id, key="appointments.overbook_max_per_slot",
                        scope="organisation", value=cap,
                    )
                )  # fmt: skip
            setup.flush()
            actor = Actor(
                user_id=None,
                organisation_id=org.id,
                branch_ids=frozenset({branch.id}),
                all_branches=False,
                active_branch_id=branch.id,
                permissions=frozenset(PERMISSIONS),
            )
            setup.commit()
            yield Diary(actor, branch.id, race_doctor.id, [p.id for p in patients])
        finally:
            setup.rollback()
            if org_id is not None:
                for model in (
                    AppointmentStatusEvent, Appointment, Holiday, DoctorLeave, SettingValue, Patient,
                    AppUser, DoctorSchedule, DoctorBranch, Doctor, AppointmentType, Branch,
                ):  # fmt: skip
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _pid(session: Session) -> int:
    return int(session.scalar(text("SELECT pg_backend_pid()")) or 0)


def _outcome(exc: Exception) -> str:
    if isinstance(exc, AppError):
        return exc.code
    return type(getattr(exc, "orig", None) or exc).__name__


def _attempt(action: Callable[[], Any]) -> tuple[str, Any]:
    try:
        return "ok", action()
    except Exception as exc:  # the outcome is what the test compares
        return _outcome(exc), None


def _race(
    engine, diary: Diary, first: Callable[[Session], Any], second: Callable[[Session], Any]
) -> tuple[str, str, bool, Any]:
    """Session 1 runs ``first`` and keeps its transaction open; session 2 runs ``second`` on its own
    connection and should wait. Then session 1 commits. Returns both outcomes, whether session 2
    waited on a lock, and session 2's result."""
    with _own_session(engine) as one, _own_session(engine) as two:
        one.info["actor"] = diary.actor
        two.info["actor"] = diary.actor
        first_outcome, _ = _attempt(lambda: first(one))
        result: dict[str, Any] = {}
        pid: list[int] = []
        pid_ready = threading.Event()

        def run() -> None:
            pid.append(_pid(two))
            pid_ready.set()
            outcome, value = _attempt(lambda: second(two))
            if outcome == "ok":
                outcome, _ = _attempt(two.commit)
            else:
                two.rollback()
            result["outcome"], result["value"] = outcome, value

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        waited = False
        try:
            waited = _waits_on_a_lock(engine, pid_ready, pid, worker)
            if first_outcome == "ok":
                one.commit()
        finally:
            one.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the second request never finished"
        return first_outcome, result["outcome"], waited, result["value"]


def _waits_on_a_lock(engine, pid_ready: threading.Event, pid: list[int], worker: threading.Thread) -> bool:
    if not pid_ready.wait(WAIT_SECONDS):
        return False
    deadline = clock.monotonic() + WAIT_SECONDS
    with engine.connect() as watcher:
        while clock.monotonic() < deadline and worker.is_alive():
            kind = watcher.execute(
                text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid[0]}
            ).scalar()
            watcher.rollback()
            if kind == "Lock":
                return True
            clock.sleep(0.02)
    return False


def _holders(engine, diary: Diary) -> list[tuple[int, bool]]:
    with _own_session(engine) as check:
        return [
            (row.patient_id, row.overbooked)
            for row in check.scalars(
                select(Appointment)
                .where(
                    Appointment.organisation_id == diary.actor.organisation_id,
                    Appointment.status == "scheduled",
                )
                .order_by(Appointment.id)
            )
        ]


def test_two_simultaneous_bookings_of_the_last_free_slot_give_one_booking_and_one_slot_taken(engine):
    with _committed_diary(engine) as diary:
        first, second, waited, _ = _race(
            engine, diary,
            lambda s: service.book(s, diary.actor, diary.body(0)),
            lambda s: service.book(s, diary.actor, diary.body(1)),
        )  # fmt: skip
        assert first == "ok"
        assert waited, "the second booking did not wait for the first one's doctor-day lock"
        assert second == "slot_taken"
        assert _holders(engine, diary) == [(diary.patient_ids[0], False)]


def test_the_unique_index_backs_the_lock(engine, monkeypatch):
    """With the doctor-day lock taken away, the second booking passes the slot check and is stopped
    by the partial unique index, answered as "Slot taken" and never as the database's message."""
    monkeypatch.setattr(service, "_lock_doctor_day", lambda *args, **kwargs: None, raising=False)
    with _committed_diary(engine) as diary:
        first, second, waited, _ = _race(
            engine, diary,
            lambda s: service.book(s, diary.actor, diary.body(0)),
            lambda s: service.book(s, diary.actor, diary.body(1)),
        )  # fmt: skip
        assert first == "ok"
        assert waited, "the second insert did not wait on the unique index"
        assert second == "slot_taken"
        assert _holders(engine, diary) == [(diary.patient_ids[0], False)]


@pytest.mark.parametrize("cap", [1, 2])
def test_concurrent_overbooking_still_respects_the_cap(engine, monkeypatch, cap):
    monkeypatch.setattr(service, "record_event", lambda *args, **kwargs: None, raising=False)
    with _committed_diary(engine, overbooking=True, cap=cap) as diary:
        with _own_session(engine) as setup:
            setup.info["actor"] = diary.actor
            outcome, _ = _attempt(lambda: service.book(setup, diary.actor, diary.body(0)))
            assert outcome == "ok"
            for n in range(1, cap):
                outcome, _ = _attempt(
                    lambda n=n: service.book(setup, diary.actor, diary.body(n, overbook=True))
                )
                assert outcome == "ok"
            setup.commit()
        first, second, waited, _ = _race(
            engine, diary,
            lambda s: service.book(s, diary.actor, diary.body(cap, overbook=True)),
            lambda s: service.book(s, diary.actor, diary.body(3, overbook=True)),
        )  # fmt: skip
        assert first == "ok"
        assert waited, "the second overbooking did not wait for the first"
        assert second == "overbook_limit"
        holders = _holders(engine, diary)
        assert len(holders) == 1 + cap and sum(over for _, over in holders) == cap


def test_a_leave_saved_while_a_booking_is_in_progress_waits_and_lists_it(engine):
    """T1 review F2: a leave save takes the doctor-day lock of every day it covers, so a booking in
    progress on one of them cannot be missed by the save's clash list."""
    with _committed_diary(engine) as diary:
        first, second, waited, saved = _race(
            engine, diary,
            lambda s: service.book(s, diary.actor, diary.body(0)),
            lambda s: service.add_leave(s, diary.actor, LeaveIn(doctor_id=diary.doctor_id, date_from=MON)),
        )  # fmt: skip
        assert first == "ok"
        assert waited, "the leave save did not wait for the booking in progress"
        assert second == "ok"
        assert [c["patient_id"] for c in saved["clashes"]] == [diary.patient_ids[0]]


def test_a_holiday_saved_while_a_booking_is_in_progress_waits_and_lists_it(engine):
    with _committed_diary(engine) as diary:
        first, second, waited, saved = _race(
            engine, diary,
            lambda s: service.book(s, diary.actor, diary.body(0)),
            lambda s: service.add_holiday(s, diary.actor, HolidayIn(holiday_date=MON, name="Invented Day")),
        )  # fmt: skip
        assert first == "ok"
        assert waited, "the holiday save did not wait for the booking in progress"
        assert second == "ok"
        assert [c["patient_id"] for c in saved["clashes"]] == [diary.patient_ids[0]]


def _close_as_duplicate(session: Session, diary: Diary) -> None:
    """F-06's close as written: the patient row locked and changed, the transaction left open."""
    closer = AppUser(
        organisation_id=diary.actor.organisation_id, username=f"invented.closer.{uuid.uuid4().hex[:8]}",
        full_name="Invented Closer",
    )  # fmt: skip
    session.add(closer)
    session.flush()
    who = session.scalar(
        select(Patient).where(Patient.id == diary.patient_ids[0]).with_for_update(of=Patient)
    )
    assert who is not None
    who.closed_into_id = diary.patient_ids[1]
    who.closed_at = datetime.now(UTC)
    who.closed_by = closer.id
    who.closed_reason = "Invented duplicate"
    session.flush()


def test_a_booking_racing_a_close_as_duplicate_waits_and_is_refused(engine):
    """Verify R1 (review #57 F4, inv#22): booking an existing patient locks the patient row and reads it
    afresh, so a close committed while the booking waits is seen and no Scheduled appointment is left
    on a closed patient."""
    with _committed_diary(engine) as diary:
        first, second, waited, _ = _race(
            engine, diary,
            lambda s: _close_as_duplicate(s, diary),
            lambda s: service.book(s, diary.actor, diary.body(0)),
        )  # fmt: skip
        assert first == "ok"
        assert second == "patient_closed"
        assert waited, "the booking did not wait for the close's lock on the patient"
        assert _holders(engine, diary) == []


def test_two_overlapping_leaves_saved_at_once_give_one_save_and_one_leave_overlap(engine):
    """Verify R10 (review #56 F3): leave overlap has no database backstop, so the save's lock is its
    guard. Two overlapping leaves for one doctor saved at once: the second waits for the first and is
    refused with leave_overlap; one leave is stored."""
    with _committed_diary(engine) as diary:
        two_days = LeaveIn(doctor_id=diary.doctor_id, date_from=MON, date_to=TUE)
        second_day = LeaveIn(doctor_id=diary.doctor_id, date_from=TUE)
        first, second, waited, _ = _race(
            engine, diary,
            lambda s: service.add_leave(s, diary.actor, two_days),
            lambda s: service.add_leave(s, diary.actor, second_day),
        )  # fmt: skip
        assert first == "ok"
        assert waited, "the second leave save did not wait for the first one's lock"
        assert second == "leave_overlap"
        with _own_session(engine) as check:
            stored = check.scalars(
                select(DoctorLeave).where(DoctorLeave.organisation_id == diary.actor.organisation_id)
            ).all()
            assert [(row.date_from, row.date_to) for row in stored] == [(MON, TUE)]
