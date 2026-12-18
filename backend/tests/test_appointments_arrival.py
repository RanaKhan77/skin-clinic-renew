"""Arrival opens the F-06 visit, the Arrived today list, the doctor's notification, and Book and arrive
for a walk-in (F-08-T2; task #57 AC5, AC6; Master PRD F-08-T02, F-08-T04; PRD #55 req. 12 to 14, 23;
AC-APT-02; REQ-APT-003, REQ-APT-005; BR-APT-015; tech spec #55 §Architecture arrival, Arrived today;
inv#2, inv#6, inv#11, inv#17, inv#21).

End to end through the API. Every name, number and mobile is invented (inv#8).
"""

import uuid
from datetime import time, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.appointments.models import Appointment, AppointmentStatusEvent
from app.modules.masters.models.doctors import DoctorBranch
from app.modules.notifications.models import Notification
from app.modules.patients.models import Visit
from tests.appointments_support import (
    APPOINTMENTS,
    MON,
    SECRET_NAME,
    SECRET_NUMBER,
    Scene,
    appointment,
    close_patient,
    counters,
    counts,
    error,
    make_scene,
    ok,
    role_user,
    today,
    walk_in_doctor,
    walk_in_slot,
)
from tests.conftest import sign_in


@pytest.fixture
def scene(client, db, world, set_setting) -> Scene:
    made = make_scene(client, db, world)
    # Today's 09:00 appointments must not be past their cut-off whatever the time of the run (F-08-T3):
    # with the next-morning mode they become Missed only tomorrow.
    set_setting("appointments.missed_cutoff", "next_morning", organisation_id=made.org)
    return made


def _arrive(scene: Scene, row_id: int, headers: dict[str, str] | None = None, **body: Any) -> Any:
    return scene.post(f"/{row_id}/arrive", body, headers=headers)


def _today_appointment(scene: Scene, **over: Any) -> Appointment:
    return appointment(
        scene.db, over.pop("who", scene.p1), over.pop("doctor", scene.d1), today(), time(9), **over
    )


def _unchanged(db: Session, row: Appointment, before: tuple[int, int, int], numbers: list[Any]) -> None:
    db.refresh(row)
    assert (row.status, row.visit_id, row.arrived_at, row.version) == ("scheduled", None, None, 1)
    assert counts(db) == before and counters(db) == numbers
    assert (
        db.scalar(select(AppointmentStatusEvent.id).where(AppointmentStatusEvent.appointment_id == row.id))
        is None
    )


# --- AC-APT-02: arrival opens the visit ------------------------------------------------------------


def test_arrival_opens_the_visit_with_its_op_number_and_charges(db, scene):
    row = _today_appointment(scene)
    body = ok(_arrive(scene, row.id), 201)
    visit = body["visit"]
    assert visit["visit_number"]
    assert (visit["patient_id"], visit["doctor_id"], visit["branch_id"]) == (
        scene.p1.id,
        scene.d1.id,
        scene.a1.id,
    )
    assert visit["appointment_type_id"] == row.appointment_type_id  # the visit type is the appointment's type
    # The charges come from F-06's rule: a first visit to this doctor carries both fees.
    assert (visit["consultation_fee_due"], visit["registration_fee_due"]) == ("500.00", "200.00")
    assert body["slip"]["visit_number"] == visit["visit_number"]
    assert body["slip"]["patient_number"] == SECRET_NUMBER
    assert body["appointment"]["status"] == "arrived"
    db.refresh(row)
    assert (row.status, row.visit_id) == ("arrived", visit["id"]) and row.arrived_at is not None
    events = db.scalars(
        select(AppointmentStatusEvent).where(AppointmentStatusEvent.appointment_id == row.id)
    ).all()
    assert [(e.kind, e.visit_id) for e in events] == [("arrived", visit["id"])]
    assert db.get(Visit, visit["id"]).visit_number == visit["visit_number"]


def test_the_patient_is_in_arrived_today_at_once(db, scene):
    row = _today_appointment(scene)
    other = _today_appointment(scene, who=scene.p2, doctor=scene.d2)
    assert ok(scene.get("/arrived"))["items"] == []
    visit = ok(_arrive(scene, row.id), 201)["visit"]
    items = ok(scene.get("/arrived"))["items"]
    assert [(i["appointment_id"], i["doctor_id"], i["visit_number"]) for i in items] == [
        (row.id, scene.d1.id, visit["visit_number"])
    ]
    item = items[0]
    assert (item["patient_name"], item["patient_number"], item["appointment_type"]) == (
        SECRET_NAME, SECRET_NUMBER, "Consultation",
    )  # fmt: skip
    assert item["arrival_time"]
    ok(_arrive(scene, other.id), 201)
    assert [i["doctor_id"] for i in ok(scene.get("/arrived", doctor_id=scene.d2.id))["items"]] == [
        scene.d2.id
    ]
    assert len(ok(scene.get("/arrived"))["items"]) == 2


def test_the_linked_doctor_user_is_told_with_the_op_number_and_no_name(db, scene):
    doctor_user = role_user(db, scene.world, "orga.doctor.asha", "doctor", scene.a1)
    doctor_user.doctor_id = scene.d1.id
    db.flush()
    row = _today_appointment(scene)
    visit = ok(_arrive(scene, row.id), 201)["visit"]
    sent = db.scalars(select(Notification).where(Notification.kind == "patient_arrived")).all()
    assert [(n.recipient_user_id, n.title, n.record_table, n.record_id) for n in sent] == [
        (doctor_user.id, f"Patient arrived: OP {visit['visit_number']}", "visit", str(visit["id"]))
    ]
    assert SECRET_NAME not in sent[0].title and SECRET_NUMBER not in sent[0].title


def test_with_no_linked_doctor_user_nobody_is_told(db, scene):
    role_user(db, scene.world, "orga.doctor.unlinked", "doctor", scene.a1)  # a doctor user of no doctor
    ok(_arrive(scene, _today_appointment(scene).id), 201)
    assert db.scalars(select(Notification).where(Notification.kind == "patient_arrived")).all() == []


def test_a_repeated_arrival_gives_one_visit(db, scene):
    row = _today_appointment(scene)
    headers = {**scene.admin, "Idempotency-Key": uuid.uuid4().hex}
    first = scene.client.post(f"{APPOINTMENTS}/{row.id}/arrive", json={}, headers=headers)
    visit = ok(first, 201)["visit"]
    before = counts(db)
    again = scene.client.post(f"{APPOINTMENTS}/{row.id}/arrive", json={}, headers=headers)  # the same key
    assert again.status_code in (200, 201) and again.json()["visit"]["id"] == visit["id"]
    click = ok(_arrive(scene, row.id), 200)  # another click, another key
    assert click["visit"]["id"] == visit["id"] and click["slip"]["visit_number"] == visit["visit_number"]
    assert counts(db) == before
    assert db.scalars(select(Visit).where(Visit.patient_id == scene.p1.id)).all() != []
    assert len(db.scalars(select(Visit).where(Visit.patient_id == scene.p1.id)).all()) == 1


def test_a_first_arrival_that_loses_the_race_answers_200_with_the_stored_visit(db, scene, monkeypatch):
    """Verify R2 (review #57 F6): two first clicks with different request ids. The loser's request
    reaches the locked read after the winner committed; the route's unlocked pre-check, if any, saw
    the appointment Scheduled. That read is replayed here by making any such pre-check answer "not
    yet arrived" (one session cannot run two requests at once; the row lock that serialises them is
    unchanged). The loser answers 200 with the stored visit, and one visit exists."""
    from app.modules.appointments import service

    row = _today_appointment(scene)
    visit = ok(_arrive(scene, row.id), 201)["visit"]
    monkeypatch.setattr(service, "already_arrived", lambda *args, **kwargs: False, raising=False)
    loser = ok(_arrive(scene, row.id), 200)
    assert loser["visit"]["id"] == visit["id"]
    assert len(db.scalars(select(Visit).where(Visit.patient_id == scene.p1.id)).all()) == 1


def test_an_arrival_needs_a_request_id_also_once_arrived(db, scene):
    """Verify R2: the already-arrived answer goes through the request-id rule like the first one."""
    row = _today_appointment(scene)
    path = f"{APPOINTMENTS}/{row.id}/arrive"
    error(scene.client.post(path, json={}, headers=scene.admin), 400, "idempotency_key_required")
    ok(_arrive(scene, row.id), 201)
    error(scene.client.post(path, json={}, headers=scene.admin), 400, "idempotency_key_required")


def test_a_request_id_reused_for_another_body_or_endpoint_is_refused_once_arrived(db, scene):
    """Verify R2: as ``run_once`` does elsewhere, a request id is bound to its endpoint and body."""
    row = _today_appointment(scene)
    other = _today_appointment(scene, who=scene.p2, doctor=scene.d2)
    headers = {**scene.admin, "Idempotency-Key": uuid.uuid4().hex}
    ok(scene.client.post(f"{APPOINTMENTS}/{row.id}/arrive", json={}, headers=headers), 201)
    reused_body = scene.client.post(f"{APPOINTMENTS}/{row.id}/arrive", json={"version": 1}, headers=headers)
    error(reused_body, 409, "idempotency_key_reused")
    elsewhere = {**scene.admin, "Idempotency-Key": uuid.uuid4().hex}
    ok(scene.client.post(f"{APPOINTMENTS}/{other.id}/arrive", json={}, headers=elsewhere), 201)
    error(
        scene.client.post(f"{APPOINTMENTS}/{row.id}/arrive", json={}, headers=elsewhere),
        409,
        "idempotency_key_reused",
    )
    assert counts(db)[1] == 2


def test_arrival_on_another_date_changes_nothing(db, scene):
    row = appointment(db, scene.p1, scene.d1, today() + timedelta(days=1), time(9))
    before, numbers = counts(db), counters(db)
    error(_arrive(scene, row.id), 422, "arrive_today_only")
    _unchanged(db, row, before, numbers)


def test_a_closed_or_inactive_patient_stops_the_arrival_and_changes_nothing(db, scene):
    row = _today_appointment(scene, who=scene.p2)
    close_patient(db, scene.p2, scene.p1, scene.world.users["admin"].id)
    db.flush()
    before, numbers = counts(db), counters(db)
    error(_arrive(scene, row.id), 409, "patient_closed")
    _unchanged(db, row, before, numbers)
    other = _today_appointment(scene, who=scene.p3, doctor=scene.d2)
    scene.p3.is_active = False
    db.flush()
    before = counts(db)
    error(_arrive(scene, other.id), 409, "patient_inactive")
    _unchanged(db, other, before, numbers)


def test_a_doctor_no_longer_at_the_branch_stops_the_arrival_and_changes_nothing(db, scene):
    row = _today_appointment(scene)
    link = db.scalar(
        select(DoctorBranch).where(
            DoctorBranch.doctor_id == scene.d1.id, DoctorBranch.branch_id == scene.a1.id
        )
    )
    link.is_active = False
    db.flush()
    before, numbers = counts(db), counters(db)
    error(_arrive(scene, row.id), 422, "doctor_not_at_branch")
    _unchanged(db, row, before, numbers)


def test_arrival_is_marked_at_the_appointments_own_branch(db, scene):
    elsewhere = appointment(db, scene.p1, scene.d1, today(), time(9), branch=scene.a2)
    db.add(DoctorBranch(organisation_id=scene.org, branch_id=scene.a2.id, doctor_id=scene.d1.id))
    db.flush()
    before, numbers = counts(db), counters(db)
    err = error(_arrive(scene, elsewhere.id), 409, "switch_branch")
    assert err["message"] == "Switch to the appointment's branch to mark arrival"
    _unchanged(db, elsewhere, before, numbers)
    body = ok(_arrive(scene, elsewhere.id, headers={**scene.admin, "X-Branch-Id": str(scene.a2.id)}), 201)
    assert body["visit"]["branch_id"] == scene.a2.id


def test_only_a_scheduled_appointment_arrives(db, scene):
    gone = _today_appointment(scene, status="cancelled")
    error(_arrive(scene, gone.id), 409, "appointment_not_scheduled")
    assert counts(db)[1] == 0


def test_arrival_from_an_outdated_copy_answers_409(db, scene):
    row = _today_appointment(scene)
    error(_arrive(scene, row.id, version=7), 409, "stale_record")
    assert counts(db)[1] == 0


def test_arrival_needs_appointments_manage(db, scene):
    viewer = role_user(db, scene.world, "orga.procedure1", "procedure_staff", scene.a1)
    row = _today_appointment(scene)
    r = _arrive(scene, row.id, headers=sign_in(scene.client, viewer.username))
    assert r.status_code == 403, r.text
    assert counts(db)[1] == 0


# --- Book and arrive for a walk-in (PRD req. 10, 13) ----------------------------------------------


def test_book_and_arrive_for_a_walk_in(db, scene):
    walk_in = walk_in_doctor(db, scene.a1)
    day, start = walk_in_slot()
    body = ok(
        scene.book(
            doctor_id=walk_in.id, date=day.isoformat(), start_time=start, source="walk_in", arrive=True
        ),
        201,
    )
    assert body["appointment"]["status"] == "arrived" and body["appointment"]["source"] == "walk_in"
    assert body["visit"]["visit_number"] and body["slip"]["visit_number"] == body["visit"]["visit_number"]
    row = db.get(Appointment, body["appointment"]["id"])
    assert row.visit_id == body["visit"]["id"]
    kinds = db.scalars(
        select(AppointmentStatusEvent.kind)
        .where(AppointmentStatusEvent.appointment_id == row.id)
        .order_by(AppointmentStatusEvent.id)
    ).all()
    assert kinds == ["booked", "arrived"]
    assert [i["appointment_id"] for i in ok(scene.get("/arrived"))["items"]] == [row.id]


def test_book_and_arrive_is_for_today_only(db, scene):
    before, numbers = counts(db), counters(db)
    error(scene.book(arrive=True, date=MON.isoformat()), 422, "arrive_today_only")
    assert counts(db) == before and counters(db) == numbers


def test_book_and_arrive_a_new_walk_in_patient(db, scene):
    walk_in = walk_in_doctor(db, scene.a1)
    day, start = walk_in_slot()
    fields = {
        "full_name": "Invented Walk In", "mobile": "9000071301", "gender_id": scene.gender.id, "age": 40,
    }  # fmt: skip
    body = ok(
        scene.book(
            patient_id=None, new_patient=fields, doctor_id=walk_in.id, date=day.isoformat(), start_time=start,
            source="walk_in", arrive=True,
        ),
        201,
    )  # fmt: skip
    assert body["patient"]["patient_number"] and body["visit"]["patient_id"] == body["patient"]["id"]
