"""Appointments schema, holidays and leave with their clashes, the needs-attention list, and the day
view and slot reads (F-08-T1; task #56 AC1, AC3, AC4, AC5; PRD #55 req. 1 to 4, 17, 21, 22; tech spec
#55 §Architecture, §Contracts migration ``f_08_appointments`` and routes, §Security; inv#2, inv#3,
inv#4, inv#5, inv#6, inv#8, inv#14).

Booking is T2's, so the appointments these tests need are written directly to the table. Every name,
number and mobile is invented (inv#8).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.access.models import AppUser
from app.modules.appointments import rules
from app.modules.appointments.models import (
    Appointment,
    AppointmentStatusEvent,
    DoctorLeave,
    Holiday,
)
from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
from app.modules.masters.models.lists import AppointmentType
from app.modules.org.models import Branch
from app.modules.patients.models import Patient
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"
ZONE = "Asia/Kolkata"  # the branch's time zone (the column default)
TABLES = ("appointment", "appointment_status_event", "holiday", "doctor_leave")
SECRET_NAME = "Quillon Varethby"  # invented; must never reach a log or another branch's answer
SECRET_NUMBER = "ZQA0001"


def _next_monday(weeks_ahead: int = 2) -> date:
    base = datetime.now(ZoneInfo(ZONE)).date() + timedelta(weeks=weeks_ahead)
    return base + timedelta(days=(7 - base.weekday()) % 7)


MON = _next_monday()
TUE = MON + timedelta(days=1)


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


# --- Invented data written directly ---------------------------------------------------------------


def _doctor(db: Session, branch: Branch, name: str, *timings: tuple[int, time, time, int | None]) -> Doctor:
    doctor = Doctor(organisation_id=branch.organisation_id, name=name)
    db.add(doctor)
    db.flush()
    db.add(DoctorBranch(organisation_id=branch.organisation_id, branch_id=branch.id, doctor_id=doctor.id))
    for weekday, start, end, minutes in timings:
        db.add(
            DoctorSchedule(
                organisation_id=branch.organisation_id,
                branch_id=branch.id,
                doctor_id=doctor.id,
                weekday=weekday,
                start_time=start,
                end_time=end,
                slot_minutes=minutes,
            )
        )
    db.flush()
    return doctor


def _patient(db: Session, branch: Branch, number: str, name: str) -> Patient:
    row = Patient(
        organisation_id=branch.organisation_id,
        branch_id=branch.id,
        patient_number=number,
        full_name=name,
        mobile="+9190000" + number[-5:].rjust(5, "0"),
    )
    db.add(row)
    db.flush()
    return row


def _type_id(db: Session, organisation_id: int) -> int:
    return db.scalar(
        select(AppointmentType.id).where(
            AppointmentType.organisation_id == organisation_id, AppointmentType.system_code == "consultation"
        )
    )


def _appointment(
    db: Session,
    patient: Patient,
    doctor: Doctor,
    day: date,
    start: time,
    *,
    minutes: int = 15,
    status: str = "scheduled",
    overbooked: bool = False,
    branch: Branch | None = None,
) -> Appointment:
    starts = rules.moment(day, start, ZONE)
    row = Appointment(
        organisation_id=patient.organisation_id,
        branch_id=branch.id if branch else patient.branch_id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        appointment_type_id=_type_id(db, patient.organisation_id),
        local_date=day,
        starts_at=starts,
        ends_at=starts + timedelta(minutes=minutes),
        status=status,
        source="phone",
        overbooked=overbooked,
    )
    db.add(row)
    db.flush()
    return row


@dataclass
class Scene:
    client: TestClient
    db: Session
    world: SyntheticWorld
    admin: dict[str, str]
    a1: Branch
    a2: Branch
    d1: Doctor  # A1, Monday 09:00-11:00 (15 min) and Tuesday 09:00-10:00 (30 min)
    d2: Doctor  # A1, Monday 10:00-11:00 (20 min)
    patient: Patient  # SECRET_NAME at A1
    other: Patient


@pytest.fixture
def scene(client, db, world) -> Scene:
    a1, a2 = world.branches
    d1 = _doctor(db, a1, "Dr Invented Asha", (0, time(9), time(11), 15), (1, time(9), time(10), 30))
    d2 = _doctor(db, a1, "Dr Invented Bimal", (0, time(10), time(11), 20))
    return Scene(
        client=client,
        db=db,
        world=world,
        admin=sign_in(client, world.users["admin"].username),
        a1=a1,
        a2=a2,
        d1=d1,
        d2=d2,
        patient=_patient(db, a1, SECRET_NUMBER, SECRET_NAME),
        other=_patient(db, a1, "ZQA0002", "Invented Other Person"),
    )


def _ok(r, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _error(r, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    error = r.json()["error"]
    assert error["code"] == code, error
    return error


# --- AC1: the schema ------------------------------------------------------------------------------


def test_the_migration_creates_the_four_tables_with_their_keys_and_indexes(engine):
    insp = inspect(engine)
    assert set(TABLES) <= set(insp.get_table_names())
    for table in TABLES:
        cols = {c["name"] for c in insp.get_columns(table)}
        assert {
            "id",
            "created_at",
            "updated_at",
            "created_by",
            "updated_by",
            "is_active",
            "version",
            "organisation_id",
            "branch_id",
            "legacy_source",
            "legacy_table",
            "legacy_id",
        } <= cols, table
        assert f"uq_{table}_legacy" in {ix["name"] for ix in insp.get_indexes(table)}, table
    appointment = {c["name"]: c for c in insp.get_columns("appointment")}
    for name in (
        "patient_id",
        "doctor_id",
        "appointment_type_id",
        "local_date",
        "starts_at",
        "ends_at",
        "status",
        "source",
    ):
        assert appointment[name]["nullable"] is False, name
    for name in ("note", "arrived_at", "visit_id", "missed_at", "rebooked_from_id", "journey_id"):
        assert appointment[name]["nullable"] is True, name
    fks = {
        (fk["constrained_columns"][0], fk["referred_table"]) for fk in insp.get_foreign_keys("appointment")
    }
    assert {
        ("patient_id", "patient"),
        ("doctor_id", "doctor"),
        ("appointment_type_id", "appointment_type"),
        ("visit_id", "visit"),
        ("rebooked_from_id", "appointment"),
    } <= fks
    assert not any(col == "journey_id" for col, _ in fks)  # STUB(F-10): no key until journeys exist
    with engine.connect() as conn:
        index = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_appointment_doctor_slot'")
        ).scalar_one()
        holiday = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_holiday_branch_date_active'")
        ).scalar_one()
        checks = set(
            conn.execute(
                text(
                    "SELECT conname FROM pg_constraint WHERE contype = 'c' AND conrelid::regclass::text"
                    " IN ('appointment', 'appointment_status_event', 'doctor_leave')"
                )
            ).scalars()
        )
    assert "UNIQUE" in index and "(doctor_id, starts_at)" in index
    assert "'scheduled'" in index and "'arrived'" in index and "NOT overbooked" in index
    assert "UNIQUE" in holiday and "(branch_id, holiday_date)" in holiday and "is_active" in holiday
    assert {
        "ck_appointment_times",
        "ck_appointment_status",
        "ck_appointment_source",
        "ck_appointment_visit_when_arrived",
        "ck_appointment_not_rebooked_from_itself",
        "ck_appointment_status_event_kind",
        "ck_doctor_leave_dates",
        "ck_doctor_leave_part_day",
    } <= checks


def test_the_double_booking_backstop_refuses_a_second_holder_of_a_slot(db, scene):
    _appointment(db, scene.patient, scene.d1, MON, time(9))
    # An overbooked extra patient and a cancelled appointment do not hold the slot.
    _appointment(db, scene.other, scene.d1, MON, time(9), overbooked=True)
    _appointment(db, scene.other, scene.d1, MON, time(9), status="cancelled")
    with pytest.raises(IntegrityError), db.begin_nested():
        _appointment(db, scene.other, scene.d1, MON, time(9))


def test_the_status_check_keeps_room_for_completed_and_refuses_others(db, scene):
    row = _appointment(db, scene.patient, scene.d1, MON, time(9))
    with db.begin_nested():
        db.execute(text("UPDATE appointment SET status = 'completed' WHERE id = :i"), {"i": row.id})
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text("UPDATE appointment SET status = 'postponed' WHERE id = :i"), {"i": row.id})


def test_part_day_leave_is_one_date_with_both_times(db, scene):
    def leave(**kw) -> None:
        db.add(
            DoctorLeave(
                organisation_id=scene.a1.organisation_id, branch_id=scene.a1.id, doctor_id=scene.d1.id, **kw
            )
        )
        db.flush()

    with db.begin_nested():
        leave(date_from=MON, date_to=MON, from_time=time(10), to_time=time(11))
    for bad in (
        {"date_from": MON, "date_to": TUE, "from_time": time(10), "to_time": time(11)},
        {"date_from": MON, "date_to": MON, "from_time": time(10)},
        {"date_from": MON, "date_to": MON, "from_time": time(11), "to_time": time(10)},
        {"date_from": TUE, "date_to": MON},
    ):
        with pytest.raises(IntegrityError), db.begin_nested():
            leave(**bad)


def test_the_migration_round_trips(engine):
    """Downgrade to F-05's head removes exactly the four tables; upgrade restores them."""
    from alembic.config import Config

    from alembic import command
    from app.core.db import _normalise
    from tests.conftest import BACKEND, TEST_URI

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    try:
        command.downgrade(cfg, "c7e1a9d4b2f6")
        down = set(inspect(engine).get_table_names())
    finally:
        command.upgrade(cfg, "head")
    assert not down & set(TABLES)
    assert {"patient", "visit", "doctor_schedule"} <= down
    assert set(TABLES) <= set(inspect(engine).get_table_names())


def test_every_column_names_its_source_or_is_marked_added():
    shared = {
        "id",
        "created_at",
        "updated_at",
        "is_active",
        "version",
        "created_by",
        "updated_by",
        "organisation_id",
        "legacy_source",
        "legacy_table",
        "legacy_id",
    }
    empty = [
        f"{model.__tablename__}.{column.name}"
        for model in (Appointment, AppointmentStatusEvent, Holiday, DoctorLeave)
        for column in model.__table__.c
        if column.name not in shared and not column.info.get("source")
    ]
    assert empty == []
    assert Appointment.__table__.c.patient_id.info["source"].startswith("Tbl_AppointmentEntry")
    assert AppointmentStatusEvent.__table__.c.reason.info["source"].startswith(
        "Tbl_AppointmentRescheduledHistory"
    )


def test_the_permissions_and_their_default_roles():
    from app.core.permissions import DEFAULT_ROLES, MODULE_TITLES, PERMISSIONS

    codes = {
        "appointments.view": {"admin", "manager", "reception", "doctor", "procedure_staff"},
        "appointments.view_all": {"admin", "manager", "reception", "procedure_staff"},
        "appointments.manage": {"admin", "reception"},
        "appointments.overbook": {"admin", "manager"},
        "appointments.schedule.manage": {"admin", "manager"},
    }
    for code, roles in codes.items():
        assert PERMISSIONS[code][0] == "appointments", code
        assert set(DEFAULT_ROLES[code]) == roles, code
    assert MODULE_TITLES["appointments"] == "Appointments"


def test_the_seeded_roles_get_the_defaults_when_synced(db, world):
    from app.modules.access.models import Permission, RolePermission

    held = {
        role: set(
            db.scalars(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == world.roles[role].id, Permission.code.like("appointments.%"))
            )
        )
        for role in ("manager", "reception", "doctor", "procedure_staff", "pharmacist")
    }
    assert held["doctor"] == {"appointments.view"}
    assert held["reception"] == {"appointments.view", "appointments.view_all", "appointments.manage"}
    assert "appointments.view_all" not in held["doctor"] and held["pharmacist"] == set()


def test_the_activity_history_names_the_four_tables():
    from app.modules.audit.activity import TABLE_LABELS

    for table in TABLES:
        assert table in TABLE_LABELS, table


# --- The day view and the slots (PRD req. 1, 20) --------------------------------------------------


def test_the_day_view_has_a_column_per_doctor_working_that_day_with_slot_states(db, scene):
    booked = _appointment(db, scene.patient, scene.d1, MON, time(9, 15))
    cancelled = _appointment(db, scene.other, scene.d1, MON, time(9, 30), status="cancelled")
    body = _ok(
        scene.client.get(f"{API}/appointments/day", params={"date": MON.isoformat()}, headers=scene.admin)
    )
    assert body["date"] == MON.isoformat() and body["branch_id"] == scene.a1.id
    columns = {c["doctor_id"]: c for c in body["columns"]}
    assert set(columns) == {scene.d1.id, scene.d2.id}
    d1 = columns[scene.d1.id]
    assert d1["doctor"] == "Dr Invented Asha"
    assert [s["start"] for s in d1["slots"]][:3] == ["09:00", "09:15", "09:30"] and len(d1["slots"]) == 8
    states = {s["start"]: s for s in d1["slots"]}
    assert states["09:00"]["state"] == "free" and states["09:00"]["appointment_ids"] == []
    assert states["09:15"]["state"] == "taken" and states["09:15"]["appointment_ids"] == [booked.id]
    assert states["09:30"]["state"] == "free"  # the cancelled appointment frees its slot
    assert [s["start"] for s in columns[scene.d2.id]["slots"]] == ["10:00", "10:20", "10:40"]
    ids = {a["id"] for a in body["appointments"]}
    assert booked.id in ids and cancelled.id not in ids
    assert [a["id"] for a in body["cancelled"]] == [cancelled.id]
    row = next(a for a in body["appointments"] if a["id"] == booked.id)
    assert (row["start"], row["end"], row["status"], row["doctor_id"]) == (
        "09:15",
        "09:30",
        "scheduled",
        scene.d1.id,
    )
    assert row["patient_name"] == SECRET_NAME and row["patient_number"] == SECRET_NUMBER
    assert row["clash"] is None and row["version"] == 1
    # Tuesday: only Dr Asha works (30-minute slots).
    body = _ok(
        scene.client.get(f"{API}/appointments/day", params={"date": TUE.isoformat()}, headers=scene.admin)
    )
    assert [(c["doctor_id"], [s["start"] for s in c["slots"]]) for c in body["columns"]] == [
        (scene.d1.id, ["09:00", "09:30"])
    ]


def test_the_day_view_marks_past_slots_on_the_branch_clock(db, scene):
    today = datetime.now(ZoneInfo(ZONE)).date()
    doctor = _doctor(db, scene.a1, "Dr Invented Allday", (today.weekday(), time(0), time(23, 30), 60))
    body = _ok(
        scene.client.get(f"{API}/appointments/day", params={"date": today.isoformat()}, headers=scene.admin)
    )
    assert body["today"] == today.isoformat()
    column = next(c for c in body["columns"] if c["doctor_id"] == doctor.id)
    now = datetime.now(UTC)
    for slot in column["slots"]:
        end = rules.moment(today, time.fromisoformat(slot["end"]), ZONE)
        if end <= now - timedelta(seconds=5):
            assert slot["state"] == "past", slot
        elif end > now + timedelta(seconds=5):
            assert slot["state"] == "free", slot


def test_the_slot_list_of_one_doctor(db, scene):
    _appointment(db, scene.patient, scene.d2, MON, time(10, 20))
    body = _ok(
        scene.client.get(
            f"{API}/appointments/slots",
            params={"doctor_id": scene.d2.id, "date": MON.isoformat()},
            headers=scene.admin,
        )
    )
    assert body["doctor_id"] == scene.d2.id and body["branch_id"] == scene.a1.id
    assert [(s["start"], s["end"], s["state"]) for s in body["slots"]] == [
        ("10:00", "10:20", "free"),
        ("10:20", "10:40", "taken"),
        ("10:40", "11:00", "free"),
    ]
    # A doctor who does not work at the branch has no slots there.
    elsewhere = _doctor(db, scene.a2, "Dr Invented Elsewhere", (0, time(9), time(10), 15))
    _error(
        scene.client.get(
            f"{API}/appointments/slots",
            params={"doctor_id": elsewhere.id, "date": MON.isoformat()},
            headers=scene.admin,
        ),
        422,
        "doctor_not_at_branch",
    )


def test_the_slot_length_falls_back_to_the_doctor_then_the_setting(db, scene, set_setting):
    doctor = _doctor(db, scene.a1, "Dr Invented Chain", (0, time(9), time(10), None))
    params = {"doctor_id": doctor.id, "date": MON.isoformat()}

    def starts() -> list[str]:
        r = scene.client.get(f"{API}/appointments/slots", params=params, headers=scene.admin)
        return [s["start"] for s in _ok(r)["slots"]]

    assert starts() == ["09:00", "09:15", "09:30", "09:45"]  # the setting's default, 15
    set_setting("appointments.slot_minutes", 20, organisation_id=scene.a1.organisation_id)
    assert starts() == ["09:00", "09:20", "09:40"]
    doctor.slot_minutes = 30
    db.flush()
    assert starts() == ["09:00", "09:30"]


# --- Holidays (PRD req. 2, 4) ---------------------------------------------------------------------


def _holiday(s: Scene, day: date, name: str = "Invented Festival", headers=None) -> Any:
    return s.client.post(
        f"{API}/appointments/holidays",
        json={"holiday_date": day.isoformat(), "name": name},
        headers={**(headers or s.admin), **_key()},
    )


def test_a_holiday_is_added_edited_deactivated_and_reactivated_never_deleted(db, scene):
    made = _ok(_holiday(scene, MON), 201)
    holiday = made["holiday"]
    assert (holiday["holiday_date"], holiday["name"], holiday["is_active"]) == (
        MON.isoformat(),
        "Invented Festival",
        True,
    )
    assert holiday["branch_id"] == scene.a1.id and made["clashes"] == []
    _error(_holiday(scene, MON, "Invented Second"), 409, "holiday_exists")
    url = f"{API}/appointments/holidays/{holiday['id']}"
    edited = _ok(
        scene.client.patch(
            url, json={"name": "Invented Fair", "version": holiday["version"]}, headers=scene.admin
        )
    )
    assert edited["holiday"]["name"] == "Invented Fair"
    _error(
        scene.client.patch(url, json={"name": "Stale", "version": holiday["version"]}, headers=scene.admin),
        409,
        "stale_record",
    )
    version = edited["holiday"]["version"]
    off = _ok(scene.client.post(f"{url}/deactivate", json={"version": version}, headers=scene.admin))
    assert off["holiday"]["is_active"] is False
    # Another holiday may now take the date; reactivating the first one is then refused.
    other = _ok(_holiday(scene, MON, "Invented Replacement"), 201)["holiday"]
    _error(
        scene.client.post(
            f"{url}/reactivate", json={"version": off["holiday"]["version"]}, headers=scene.admin
        ),
        409,
        "holiday_exists",
    )
    _ok(
        scene.client.post(
            f"{API}/appointments/holidays/{other['id']}/deactivate",
            json={"version": other["version"]},
            headers=scene.admin,
        )
    )
    on = _ok(
        scene.client.post(
            f"{url}/reactivate", json={"version": off["holiday"]["version"]}, headers=scene.admin
        )
    )
    assert on["holiday"]["is_active"] is True and on["clashes"] == []
    listed = _ok(scene.client.get(f"{API}/appointments/holidays", headers=scene.admin))["items"]
    assert {(h["name"], h["is_active"]) for h in listed} == {
        ("Invented Fair", True),
        ("Invented Replacement", False),
    }
    assert db.get(Holiday, holiday["id"]) is not None


def test_a_holiday_name_is_required(scene):
    _error(_holiday(scene, MON, "   "), 422, "required")


def test_no_appointments_route_deletes_anything():
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith(f"{API}/appointments"):
            assert "DELETE" not in route.methods, ctx.path


def test_a_holiday_over_booked_appointments_saves_lists_the_clashes_and_changes_none(db, scene):
    first = _appointment(db, scene.patient, scene.d1, MON, time(9))
    second = _appointment(db, scene.other, scene.d2, MON, time(10))
    arrived = _appointment(db, scene.other, scene.d1, MON, time(9, 30), status="arrived")
    before = {a.id: (a.status, a.version, a.starts_at, a.updated_at) for a in (first, second, arrived)}
    made = _ok(_holiday(scene, MON), 201)
    clashes = made["clashes"]
    assert sorted(c["id"] for c in clashes) == sorted([first.id, second.id])  # Scheduled ones only
    row = next(c for c in clashes if c["id"] == first.id)
    assert (row["patient_name"], row["doctor"], row["local_date"], row["start"]) == (
        SECRET_NAME,
        "Dr Invented Asha",
        MON.isoformat(),
        "09:00",
    )
    for a in (first, second, arrived):
        db.refresh(a)
        assert (a.status, a.version, a.starts_at, a.updated_at) == before[a.id]
    assert (
        db.scalar(
            select(AppointmentStatusEvent.id).where(AppointmentStatusEvent.appointment_id.in_(list(before)))
        )
        is None
    )
    # The day view shows the blocked slots and the clash marks.
    body = _ok(
        scene.client.get(f"{API}/appointments/day", params={"date": MON.isoformat()}, headers=scene.admin)
    )
    assert body["holiday"]["id"] == made["holiday"]["id"]
    for column in body["columns"]:
        assert {s["state"] for s in column["slots"]} == {"holiday"}
        assert all(s["block"]["kind"] == "holiday" for s in column["slots"])
    marks = {a["id"]: a["clash"] for a in body["appointments"]}
    assert marks[first.id]["kind"] == "holiday" and marks[second.id]["kind"] == "holiday"
    assert marks[arrived.id] is None

    # Needs attention until each one is moved or cancelled.
    def attention() -> list[int]:
        r = scene.client.get(f"{API}/appointments/attention", headers=scene.admin)
        return [a["id"] for a in _ok(r)["items"]]

    assert sorted(attention()) == sorted([first.id, second.id])
    first.status = "cancelled"
    db.flush()
    assert attention() == [second.id]
    second.starts_at, second.ends_at = (
        rules.moment(TUE, time(9), ZONE),
        rules.moment(TUE, time(9, 30), ZONE),
    )
    second.local_date = TUE
    db.flush()
    assert attention() == []


def test_deactivating_the_holiday_clears_its_clashes(db, scene):
    booked = _appointment(db, scene.patient, scene.d1, MON, time(9))
    holiday = _ok(_holiday(scene, MON), 201)["holiday"]
    assert [
        a["id"] for a in _ok(scene.client.get(f"{API}/appointments/attention", headers=scene.admin))["items"]
    ] == [booked.id]
    _ok(
        scene.client.post(
            f"{API}/appointments/holidays/{holiday['id']}/deactivate",
            json={"version": holiday["version"]},
            headers=scene.admin,
        )
    )
    assert _ok(scene.client.get(f"{API}/appointments/attention", headers=scene.admin))["items"] == []


def test_attention_lists_only_today_and_later(db, scene):
    past = MON - timedelta(weeks=5)
    old = _appointment(db, scene.patient, scene.d1, past, time(9))
    db.add(
        Holiday(
            organisation_id=scene.a1.organisation_id,
            branch_id=scene.a1.id,
            holiday_date=past,
            name="Invented Old Holiday",
        )
    )
    db.flush()
    assert old.id not in [
        a["id"] for a in _ok(scene.client.get(f"{API}/appointments/attention", headers=scene.admin))["items"]
    ]


# --- Doctors' leave (PRD req. 3, 4) ---------------------------------------------------------------


def _leave(s: Scene, body: dict[str, Any], headers=None) -> Any:
    return s.client.post(f"{API}/appointments/leave", json=body, headers={**(headers or s.admin), **_key()})


def test_whole_day_leave_blocks_that_doctor_only_and_lists_its_clashes(db, scene):
    mine = _appointment(db, scene.patient, scene.d1, TUE, time(9))
    theirs = _appointment(db, scene.other, scene.d2, MON, time(10))
    made = _ok(
        _leave(
            scene,
            {
                "doctor_id": scene.d1.id,
                "date_from": MON.isoformat(),
                "date_to": TUE.isoformat(),
                "reason": "Invented conference",
            },
        ),
        201,
    )
    leave = made["leave"]
    assert (leave["doctor_id"], leave["date_from"], leave["date_to"], leave["from_time"]) == (
        scene.d1.id,
        MON.isoformat(),
        TUE.isoformat(),
        None,
    )
    assert [c["id"] for c in made["clashes"]] == [mine.id]
    db.refresh(mine)
    assert mine.status == "scheduled" and mine.version == 1
    body = _ok(
        scene.client.get(f"{API}/appointments/day", params={"date": MON.isoformat()}, headers=scene.admin)
    )
    columns = {c["doctor_id"]: c for c in body["columns"]}
    assert {s["state"] for s in columns[scene.d1.id]["slots"]} == {"leave"}
    assert {s["state"] for s in columns[scene.d2.id]["slots"]} == {"free", "taken"}
    assert theirs.id in {a["id"] for a in body["appointments"]}
    assert [row["id"] for row in body["leave"]] == [leave["id"]]


def test_part_day_leave_blocks_only_its_period(db, scene):
    inside = _appointment(db, scene.patient, scene.d1, MON, time(10))
    outside = _appointment(db, scene.other, scene.d1, MON, time(9))
    made = _ok(
        _leave(
            scene,
            {
                "doctor_id": scene.d1.id,
                "date_from": MON.isoformat(),
                "from_time": "09:45",
                "to_time": "10:30",
            },
        ),
        201,
    )
    assert made["leave"]["date_to"] == MON.isoformat()
    assert (made["leave"]["from_time"], made["leave"]["to_time"]) == ("09:45", "10:30")
    assert [c["id"] for c in made["clashes"]] == [inside.id]
    slots = _ok(
        scene.client.get(
            f"{API}/appointments/slots",
            params={"doctor_id": scene.d1.id, "date": MON.isoformat()},
            headers=scene.admin,
        )
    )["slots"]
    states = {s["start"]: s["state"] for s in slots}
    assert states["09:00"] == "taken" and states["09:30"] == "free"
    assert [states[t] for t in ("09:45", "10:00", "10:15")] == ["leave"] * 3
    assert states["10:30"] == "free"
    assert outside.id not in [
        a["id"] for a in _ok(scene.client.get(f"{API}/appointments/attention", headers=scene.admin))["items"]
    ]


def test_overlapping_leave_is_refused_and_invalid_times_are_named(db, scene):
    first = _ok(
        _leave(scene, {"doctor_id": scene.d1.id, "date_from": MON.isoformat(), "date_to": TUE.isoformat()}),
        201,
    )
    _error(
        _leave(
            scene,
            {
                "doctor_id": scene.d1.id,
                "date_from": TUE.isoformat(),
                "from_time": "09:00",
                "to_time": "09:30",
            },
        ),
        422,
        "leave_overlap",
    )
    # Another doctor's leave on the same days is fine.
    _ok(_leave(scene, {"doctor_id": scene.d2.id, "date_from": MON.isoformat()}), 201)
    # Two part-day leaves on one day may sit side by side, not overlap.
    wed = TUE + timedelta(days=1)
    _ok(
        _leave(
            scene,
            {
                "doctor_id": scene.d1.id,
                "date_from": wed.isoformat(),
                "from_time": "09:00",
                "to_time": "10:00",
            },
        ),
        201,
    )
    _ok(
        _leave(
            scene,
            {
                "doctor_id": scene.d1.id,
                "date_from": wed.isoformat(),
                "from_time": "10:00",
                "to_time": "11:00",
            },
        ),
        201,
    )
    _error(
        _leave(
            scene,
            {
                "doctor_id": scene.d1.id,
                "date_from": wed.isoformat(),
                "from_time": "10:30",
                "to_time": "12:00",
            },
        ),
        422,
        "leave_overlap",
    )
    for body in (
        {
            "doctor_id": scene.d1.id,
            "date_from": MON.isoformat(),
            "date_to": TUE.isoformat(),
            "from_time": "09:00",
            "to_time": "10:00",
        },
        {"doctor_id": scene.d1.id, "date_from": MON.isoformat(), "from_time": "09:00"},
        {"doctor_id": scene.d1.id, "date_from": MON.isoformat(), "from_time": "11:00", "to_time": "10:00"},
    ):
        _error(_leave(scene, body), 422, "invalid_times")
    error = _error(
        _leave(scene, {"doctor_id": scene.d1.id, "date_from": TUE.isoformat(), "date_to": MON.isoformat()}),
        422,
        "invalid_dates",
    )
    assert error["field"] == "date_to"
    elsewhere = _doctor(db, scene.a2, "Dr Invented Elsewhere", (0, time(9), time(10), 15))
    _error(
        _leave(scene, {"doctor_id": elsewhere.id, "date_from": MON.isoformat()}), 422, "doctor_not_at_branch"
    )
    # Deactivated leave no longer counts; reactivating it over a new one is refused.
    url = f"{API}/appointments/leave/{first['leave']['id']}"
    off = _ok(
        scene.client.post(
            f"{url}/deactivate", json={"version": first["leave"]["version"]}, headers=scene.admin
        )
    )
    assert off["leave"]["is_active"] is False
    _ok(_leave(scene, {"doctor_id": scene.d1.id, "date_from": MON.isoformat()}), 201)
    _error(
        scene.client.post(
            f"{url}/reactivate", json={"version": off["leave"]["version"]}, headers=scene.admin
        ),
        422,
        "leave_overlap",
    )


def test_leave_is_edited_with_its_version_and_lists_new_clashes(db, scene):
    later = _appointment(db, scene.patient, scene.d1, TUE, time(9, 30), minutes=30)
    made = _ok(_leave(scene, {"doctor_id": scene.d1.id, "date_from": MON.isoformat()}), 201)
    url = f"{API}/appointments/leave/{made['leave']['id']}"
    edited = _ok(
        scene.client.patch(
            url,
            json={
                "date_from": TUE.isoformat(),
                "date_to": TUE.isoformat(),
                "version": made["leave"]["version"],
            },
            headers=scene.admin,
        )
    )
    assert edited["leave"]["date_from"] == TUE.isoformat()
    assert [c["id"] for c in edited["clashes"]] == [later.id]
    _error(
        scene.client.patch(
            url, json={"reason": "Stale", "version": made["leave"]["version"]}, headers=scene.admin
        ),
        409,
        "stale_record",
    )
    listed = _ok(scene.client.get(f"{API}/appointments/leave", headers=scene.admin))["items"]
    assert [(row["id"], row["date_from"]) for row in listed] == [(made["leave"]["id"], TUE.isoformat())]


# --- AC4: isolation, permissions, the doctor's own column, no names in logs -----------------------


def test_another_organisations_records_answer_not_found(db, scene, other_world):
    booked = _appointment(db, scene.patient, scene.d1, MON, time(9))
    holiday = _ok(_holiday(scene, MON), 201)["holiday"]
    leave = _ok(_leave(scene, {"doctor_id": scene.d1.id, "date_from": TUE.isoformat()}), 201)["leave"]
    b1 = other_world.branches[0]
    own = _doctor(db, b1, "Dr Invented Other Org", (0, time(9), time(10), 15))
    intruder = sign_in(scene.client, other_world.users["admin"].username)
    _intruder_sees_nothing(scene, intruder, booked, holiday, leave, own_doctor=own)


def test_another_branchs_records_answer_not_found(db, scene):
    booked = _appointment(db, scene.patient, scene.d1, MON, time(9))
    holiday = _ok(_holiday(scene, MON), 201)["holiday"]
    leave = _ok(_leave(scene, {"doctor_id": scene.d1.id, "date_from": TUE.isoformat()}), 201)["leave"]
    user = Synthetic(db, seed=561).user(
        scene.world.organisation,
        "orga.admin.second",
        PASSWORD,
        roles=[scene.world.roles["admin"]],
        branches=[scene.a2],
    )
    own = _doctor(db, scene.a2, "Dr Invented Second Branch", (0, time(9), time(10), 15))
    intruder = sign_in(scene.client, user.username)
    _intruder_sees_nothing(scene, intruder, booked, holiday, leave, own_doctor=own)
    # Asking for the first branch by header is refused before anything is read.
    r = scene.client.get(
        f"{API}/appointments/day",
        params={"date": MON.isoformat()},
        headers={**intruder, "X-Branch-Id": str(scene.a1.id)},
    )
    assert r.status_code == 403 and SECRET_NAME not in r.text


def _intruder_sees_nothing(
    s: Scene, h: dict[str, str], booked, holiday, leave, *, own_doctor: Doctor
) -> None:
    c = s.client
    day = {"date": MON.isoformat()}

    def clean(r) -> None:
        assert SECRET_NAME not in r.text and SECRET_NUMBER not in r.text and "Dr Invented Asha" not in r.text

    r = c.get(f"{API}/appointments/day", params=day, headers=h)
    body = _ok(r)
    clean(r)
    assert booked.id not in {a["id"] for a in body["appointments"]} and body["holiday"] is None
    assert [col["doctor_id"] for col in body["columns"]] == [own_doctor.id]
    r = c.get(f"{API}/appointments/slots", params={"doctor_id": s.d1.id, **day}, headers=h)
    assert r.status_code == 404, r.text
    clean(r)
    r = c.get(
        f"{API}/appointments/slots", params={"doctor_id": s.d1.id, "branch_id": s.a1.id, **day}, headers=h
    )
    assert r.status_code == 404, r.text
    r = c.get(f"{API}/appointments/attention", headers=h)
    assert _ok(r)["items"] == [] and SECRET_NAME not in r.text
    for path in ("holidays", "leave"):
        r = c.get(f"{API}/appointments/{path}", headers=h)
        assert _ok(r)["items"] == [], path
    for url, payload in (
        (
            f"{API}/appointments/holidays/{holiday['id']}",
            {"name": "Taken over", "version": holiday["version"]},
        ),
        (f"{API}/appointments/leave/{leave['id']}", {"reason": "Taken over", "version": leave["version"]}),
    ):
        r = c.patch(url, json=payload, headers=h)
        assert r.status_code == 404, r.text
        for action in ("deactivate", "reactivate"):
            r = c.post(f"{url}/{action}", json={"version": payload["version"]}, headers=h)
            assert r.status_code == 404, (url, action, r.text)
    # Our doctor cannot be given leave from the other side, and our holiday date stays ours alone.
    r = _leave(s, {"doctor_id": s.d1.id, "date_from": MON.isoformat()}, headers=h)
    assert r.status_code in (404, 422) and SECRET_NAME not in r.text
    r = _holiday(s, MON, "Invented Their Own", headers=h)
    made = _ok(r, 201)
    assert made["clashes"] == [] and SECRET_NAME not in r.text
    assert made["holiday"]["branch_id"] != s.a1.id
    s.db.refresh(booked)
    assert booked.status == "scheduled" and booked.version == 1
    assert s.db.get(Holiday, holiday["id"]).name == "Invented Festival"


ROUTES = (
    ("GET", "/appointments/day", None),
    ("GET", "/appointments/options", None),  # F-08-T4
    ("GET", "/appointments/slots?doctor_id={d}&date={mon}", None),
    ("GET", "/appointments/attention", None),
    ("GET", "/appointments/holidays", None),
    ("POST", "/appointments/holidays", {"holiday_date": "{mon}", "name": "Invented"}),
    ("PATCH", "/appointments/holidays/{h}", {"name": "Invented", "version": 1}),
    ("POST", "/appointments/holidays/{h}/deactivate", {"version": 1}),
    ("POST", "/appointments/holidays/{h}/reactivate", {"version": 1}),
    ("GET", "/appointments/leave", None),
    ("POST", "/appointments/leave", {"doctor_id": "{d}", "date_from": "{mon}"}),
    ("PATCH", "/appointments/leave/{l}", {"reason": "Invented", "version": 1}),
    ("POST", "/appointments/leave/{l}/deactivate", {"version": 1}),
    ("POST", "/appointments/leave/{l}/reactivate", {"version": 1}),
    # F-08-T2: booking, reschedule, cancel, arrival and the Arrived today list.
    (
        "POST",
        "/appointments",
        {"patient_id": "{p}", "doctor_id": "{d}", "date": "{mon}", "start_time": "09:00", "source": "phone"},
    ),
    ("GET", "/appointments/{a}", None),
    ("POST", "/appointments/{a}/reschedule", {"date": "{mon}", "start_time": "09:30", "version": 1}),
    ("POST", "/appointments/{a}/cancel", {"reason": "Invented", "version": 1}),
    ("POST", "/appointments/{a}/arrive", {}),
    ("GET", "/appointments/arrived", None),
    ("GET", "/appointments/missed", None),  # F-08-T3
    ("POST", "/appointments/{a}/close-missed", {"reason": "Invented"}),  # F-08-T3
)
READS = {"GET"}


def _fill(value: Any, ids: dict[str, Any]) -> Any:
    if isinstance(value, str):
        filled = value.format(**ids)
        return int(filled) if value in ("{d}", "{p}") else filled
    if isinstance(value, dict):
        return {k: _fill(v, ids) for k, v in value.items()}
    return value


def test_every_route_without_its_permission_answers_forbidden(db, scene):
    holiday = _ok(_holiday(scene, MON), 201)["holiday"]
    leave = _ok(_leave(scene, {"doctor_id": scene.d1.id, "date_from": TUE.isoformat()}), 201)["leave"]
    booked = _appointment(db, scene.patient, scene.d1, MON, time(10))
    ids = {
        "d": scene.d1.id, "mon": MON.isoformat(), "h": holiday["id"], "l": leave["id"], "a": booked.id,
        "p": scene.other.id,
    }  # fmt: skip
    # The front desk role holds nothing; a viewer holds only appointments.view.
    nobody = sign_in(scene.client, scene.world.users[f"desk_{scene.a1.code}"].username)
    viewer_role = Synthetic(db, seed=562).role(
        scene.world.organisation, "invented_viewer", ["appointments.view", "appointments.view_all"]
    )
    viewer_user = Synthetic(db, seed=563).user(
        scene.world.organisation, "orga.viewer", PASSWORD, roles=[viewer_role], branches=[scene.a1]
    )
    viewer = sign_in(scene.client, viewer_user.username)
    for method, path, body in ROUTES:
        url = API + _fill(path, ids)
        payload = _fill(body, ids)
        r = scene.client.request(method, url, json=payload, headers={**nobody, **_key()})
        assert r.status_code == 403, (method, path, r.text)
        r = scene.client.request(method, url, json=payload, headers={**viewer, **_key()})
        if method in READS:
            assert r.status_code == 200, (method, path, r.text)
        else:
            assert r.status_code == 403, (method, path, r.text)
    routes = {
        (m, ctx.path)
        for ctx in iter_route_contexts(create_app().routes)
        if isinstance(ctx.original_route, APIRoute) and ctx.path.startswith(f"{API}/appointments")
        for m in ctx.original_route.methods
    }
    covered = {
        (
            m,
            API
            + p.split("?")[0]
            .replace("{h}", "{holiday_id}")
            .replace("{l}", "{leave_id}")
            .replace("{a}", "{appointment_id}"),
        )
        for m, p, _ in ROUTES
    }
    assert routes == covered, routes ^ covered


def _doctor_user(s: Scene, db: Session, doctor: Doctor) -> AppUser:
    user = Synthetic(db, seed=564).user(
        s.world.organisation, "orga.doctor.own", PASSWORD, roles=[s.world.roles["doctor"]], branches=[s.a1]
    )
    user.doctor_id = doctor.id
    db.flush()
    return user


def test_a_doctor_without_view_all_sees_only_their_own_column(db, scene):
    mine = _appointment(db, scene.patient, scene.d1, MON, time(9))
    theirs = _appointment(db, scene.other, scene.d2, MON, time(10))
    _ok(_leave(scene, {"doctor_id": scene.d1.id, "date_from": TUE.isoformat()}), 201)
    _ok(_leave(scene, {"doctor_id": scene.d2.id, "date_from": TUE.isoformat()}), 201)
    _ok(_holiday(scene, MON + timedelta(weeks=1)), 201)
    user = _doctor_user(scene, db, scene.d1)
    h = sign_in(scene.client, user.username)
    body = _ok(scene.client.get(f"{API}/appointments/day", params={"date": MON.isoformat()}, headers=h))
    assert [c["doctor_id"] for c in body["columns"]] == [scene.d1.id]
    assert {a["id"] for a in body["appointments"]} == {mine.id}
    r = scene.client.get(
        f"{API}/appointments/slots", params={"doctor_id": scene.d2.id, "date": MON.isoformat()}, headers=h
    )
    assert r.status_code == 404, r.text
    assert (
        _ok(
            scene.client.get(
                f"{API}/appointments/slots",
                params={"doctor_id": scene.d1.id, "date": MON.isoformat()},
                headers=h,
            )
        )["doctor_id"]
        == scene.d1.id
    )
    assert {
        row["doctor_id"] for row in _ok(scene.client.get(f"{API}/appointments/leave", headers=h))["items"]
    } == {scene.d1.id}
    assert len(_ok(scene.client.get(f"{API}/appointments/holidays", headers=h))["items"]) == 1
    # A user linked to no doctor and without view_all sees no column at all.
    plain_role = Synthetic(db, seed=565).role(
        scene.world.organisation, "invented_plain", ["appointments.view"]
    )
    plain = Synthetic(db, seed=566).user(
        scene.world.organisation, "orga.plain", PASSWORD, roles=[plain_role], branches=[scene.a1]
    )
    body = _ok(
        scene.client.get(
            f"{API}/appointments/day",
            params={"date": MON.isoformat()},
            headers=sign_in(scene.client, plain.username),
        )
    )
    assert body["columns"] == [] and body["appointments"] == []
    # Granted view_all, the doctor sees every column.
    Synthetic(db, seed=567).grant(scene.world.roles["doctor"], ["appointments.view_all"])
    body = _ok(scene.client.get(f"{API}/appointments/day", params={"date": MON.isoformat()}, headers=h))
    assert {c["doctor_id"] for c in body["columns"]} == {scene.d1.id, scene.d2.id}
    assert {a["id"] for a in body["appointments"]} == {mine.id, theirs.id}


def test_patient_fields_need_patients_view(db, scene):
    booked = _appointment(db, scene.patient, scene.d1, MON, time(9))
    role = Synthetic(db, seed=568).role(
        scene.world.organisation, "invented_diary_only", ["appointments.view", "appointments.view_all"]
    )
    user = Synthetic(db, seed=569).user(
        scene.world.organisation, "orga.diary", PASSWORD, roles=[role], branches=[scene.a1]
    )
    r = scene.client.get(
        f"{API}/appointments/day",
        params={"date": MON.isoformat()},
        headers=sign_in(scene.client, user.username),
    )
    row = next(a for a in _ok(r)["appointments"] if a["id"] == booked.id)
    assert row["patient_name"] is None and row["patient_number"] is None and row["patient_id"] is None
    assert SECRET_NAME not in r.text and SECRET_NUMBER not in r.text


def test_no_patient_name_reaches_a_log(db, scene, caplog, monkeypatch):
    _appointment(db, scene.patient, scene.d1, MON, time(9))
    # The migration's logging configuration disables the existing loggers; turn them back on here.
    for name in ("app.request", "app.errors"):
        monkeypatch.setattr(logging.getLogger(name), "disabled", False)
    caplog.set_level(logging.DEBUG)
    _ok(scene.client.get(f"{API}/appointments/day", params={"date": MON.isoformat()}, headers=scene.admin))
    made = _ok(_holiday(scene, MON), 201)
    assert made["clashes"][0]["patient_name"] == SECRET_NAME  # in the answer to an allowed user only
    _ok(scene.client.get(f"{API}/appointments/attention", headers=scene.admin))
    _ok(_leave(scene, {"doctor_id": scene.d1.id, "date_from": MON.isoformat()}), 201)
    _error(_holiday(scene, MON), 409, "holiday_exists")
    assert caplog.records, "the request log should have written something"
    assert SECRET_NAME not in caplog.text and SECRET_NUMBER not in caplog.text


def test_holiday_and_leave_changes_are_in_the_activity_history(db, scene):
    from app.modules.audit.models import AuditLog

    holiday = _ok(_holiday(scene, MON), 201)["holiday"]
    _ok(
        scene.client.post(
            f"{API}/appointments/holidays/{holiday['id']}/deactivate",
            json={"version": holiday["version"]},
            headers=scene.admin,
        )
    )
    leave = _ok(_leave(scene, {"doctor_id": scene.d1.id, "date_from": MON.isoformat()}), 201)["leave"]
    rows = db.execute(
        select(AuditLog.action, AuditLog.table_name, AuditLog.record_id, AuditLog.user_id).where(
            AuditLog.table_name.in_(("holiday", "doctor_leave"))
        )
    ).all()
    found = {(a, t, r) for a, t, r, _ in rows}
    assert ("insert", "holiday", str(holiday["id"])) in found
    assert ("deactivate", "holiday", str(holiday["id"])) in found
    assert ("insert", "doctor_leave", str(leave["id"])) in found
    assert {u for *_, u in rows} == {scene.world.users["admin"].id}


def test_an_outside_location_has_no_diary(db, scene):
    scene.a2.kind = "outside_location"
    db.flush()
    h = {**scene.admin, "X-Branch-Id": str(scene.a2.id)}
    _error(scene.client.get(f"{API}/appointments/day", headers=h), 409, "outside_location")
    _error(_holiday(scene, MON, headers=h), 409, "outside_location")


# --- Invented development data (inv#8) ------------------------------------------------------------


def test_seed_synthetic_adds_invented_appointments_holidays_and_leave(db, world):
    gen = Synthetic(db, seed=1)
    gen.masters(world)
    gen.patients(world, count=4)
    made = gen.appointments(world)
    org = world.organisation.id
    rows = db.scalars(select(Appointment).where(Appointment.organisation_id == org)).all()
    assert len(rows) >= 3 and len(made["appointments"]) == len(rows)
    assert {r.status for r in rows} <= {"scheduled", "arrived", "cancelled"}
    for row in rows:
        patient = db.get(Patient, row.patient_id)
        assert patient.full_name.startswith("Invented")
        assert (
            db.scalar(
                select(AppointmentStatusEvent.id).where(
                    AppointmentStatusEvent.appointment_id == row.id, AppointmentStatusEvent.kind == "booked"
                )
            )
            is not None
        )
    holidays = db.scalars(select(Holiday).where(Holiday.organisation_id == org)).all()
    assert holidays and all(h.name.startswith("Invented") for h in holidays)
    assert db.scalars(select(DoctorLeave).where(DoctorLeave.organisation_id == org)).all()
