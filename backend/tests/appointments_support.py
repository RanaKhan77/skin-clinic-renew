"""Shared scene for the booking and arrival tests (F-08-T2; task #57). Every name, number and mobile is
invented (inv#8)."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.modules.access.models import AppUser
from app.modules.appointments import rules
from app.modules.appointments.models import Appointment
from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
from app.modules.masters.models.lists import AppointmentType, Gender
from app.modules.org.models import Branch
from app.modules.patients.models import Patient, Visit
from app.modules.settings.models import NumberSeriesCounter
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"
APPOINTMENTS = f"{API}/appointments"
ZONE = "Asia/Kolkata"  # the branch's time zone (the column default)
SECRET_NAME = "Quillon Varethby"  # invented; must never reach a log, an audit event or a title
SECRET_NUMBER = "ZQB0001"
EVERY_DAY = tuple(range(7))


def branch_now() -> datetime:
    return datetime.now(ZoneInfo(ZONE))


def today() -> date:
    return branch_now().date()


def next_monday(weeks_ahead: int = 2) -> date:
    base = today() + timedelta(weeks=weeks_ahead)
    return base + timedelta(days=(7 - base.weekday()) % 7)


MON = next_monday()
TUE = MON + timedelta(days=1)


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def doctor(
    db: Session,
    branch: Branch,
    name: str,
    *,
    start: time = time(9),
    end: time = time(11),
    minutes: int | None = 15,
    weekdays: tuple[int, ...] = EVERY_DAY,
    **fees: Any,
) -> Doctor:
    row = Doctor(organisation_id=branch.organisation_id, name=name, **fees)
    db.add(row)
    db.flush()
    db.add(DoctorBranch(organisation_id=branch.organisation_id, branch_id=branch.id, doctor_id=row.id))
    for weekday in weekdays:
        db.add(
            DoctorSchedule(
                organisation_id=branch.organisation_id,
                branch_id=branch.id,
                doctor_id=row.id,
                weekday=weekday,
                start_time=start,
                end_time=end,
                slot_minutes=minutes,
            )
        )
    db.flush()
    return row


def patient(db: Session, branch: Branch, number: str, name: str, mobile: str, **extra: Any) -> Patient:
    row = Patient(
        organisation_id=branch.organisation_id,
        branch_id=branch.id,
        patient_number=number,
        full_name=name,
        mobile=mobile,
        **extra,
    )
    db.add(row)
    db.flush()
    return row


def close_patient(db: Session, who: Patient, into: Patient, user_id: int) -> None:
    """Close ``who`` as a duplicate of ``into`` (F-06), written directly."""
    who.closed_into_id = into.id
    who.closed_at = datetime.now(UTC)
    who.closed_by = user_id
    who.closed_reason = "Invented duplicate"
    db.flush()


def consultation_id(db: Session, organisation_id: int) -> int:
    return int(
        db.scalar(
            select(AppointmentType.id).where(
                AppointmentType.organisation_id == organisation_id,
                AppointmentType.system_code == "consultation",
            )
        )
        or 0
    )


def appointment(
    db: Session,
    who: Patient,
    with_doctor: Doctor,
    day: date,
    start: time,
    *,
    minutes: int = 15,
    status: str = "scheduled",
    branch: Branch | None = None,
    overbooked: bool = False,
) -> Appointment:
    """An appointment written directly (as T1's tests do), for the states a booking cannot reach."""
    starts = rules.moment(day, start, ZONE)
    row = Appointment(
        organisation_id=who.organisation_id,
        branch_id=branch.id if branch else who.branch_id,
        patient_id=who.id,
        doctor_id=with_doctor.id,
        appointment_type_id=consultation_id(db, who.organisation_id),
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


def outside_branch(db: Session, world: SyntheticWorld) -> Branch:
    row = Branch(
        organisation_id=world.organisation.id,
        code=f"{world.organisation.code}X",
        name="Invented Camp Site",
        kind="outside_location",
    )
    db.add(row)
    db.flush()
    return row


_SEEDS = iter(range(700, 799))


def user_with(
    db: Session, world: SyntheticWorld, username: str, permissions: list[str], branch: Branch
) -> AppUser:
    gen = Synthetic(db, seed=next(_SEEDS))
    role = gen.role(world.organisation, f"invented_{username.replace('.', '_')}", permissions)
    return gen.user(world.organisation, username, PASSWORD, roles=[role], branches=[branch])


def role_user(db: Session, world: SyntheticWorld, username: str, role: str, branch: Branch) -> AppUser:
    return Synthetic(db, seed=next(_SEEDS)).user(
        world.organisation, username, PASSWORD, roles=[world.roles[role]], branches=[branch]
    )


def counts(db: Session) -> tuple[int, int, int]:
    """Patients, visits and appointments."""
    return (
        int(db.scalar(select(func.count()).select_from(Patient)) or 0),
        int(db.scalar(select(func.count()).select_from(Visit)) or 0),
        int(db.scalar(select(func.count()).select_from(Appointment)) or 0),
    )


def counters(db: Session) -> list[tuple[int, str, int]]:
    """Every number series counter: a refused save takes no number (inv#17)."""
    return [tuple(r) for r in db.execute(  # type: ignore[misc]
        select(NumberSeriesCounter.series_id, NumberSeriesCounter.period, NumberSeriesCounter.last_number)
        .order_by(NumberSeriesCounter.series_id, NumberSeriesCounter.period)
    )]  # fmt: skip


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def error(r: Any, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body = r.json()["error"]
    assert body["code"] == code, body
    return body


@dataclass
class Scene:
    client: TestClient
    db: Session
    world: SyntheticWorld
    admin: dict[str, str]
    a1: Branch
    a2: Branch
    d1: Doctor  # A1, every day 09:00-11:00, 15-minute slots, fees 500 and 200
    d2: Doctor  # A1, every day 10:00-11:00, 20-minute slots
    p1: Patient  # SECRET_NAME
    p2: Patient
    p3: Patient
    gender: Gender

    @property
    def org(self) -> int:
        return self.world.organisation.id

    def book(self, headers: dict[str, str] | None = None, **over: Any) -> Any:
        body: dict[str, Any] = {
            "patient_id": self.p1.id,
            "doctor_id": self.d1.id,
            "date": MON.isoformat(),
            "start_time": "09:00",
            "source": "phone",
        }
        body.update(over)
        body = {k: v for k, v in body.items() if v is not None}
        return self.client.post(APPOINTMENTS, json=body, headers={**(headers or self.admin), **key()})

    def post(self, path: str, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
        return self.client.post(
            f"{APPOINTMENTS}{path}", json=body, headers={**(headers or self.admin), **key()}
        )

    def get(self, path: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
        return self.client.get(f"{APPOINTMENTS}{path}", params=params, headers=headers or self.admin)


def make_scene(client: TestClient, db: Session, world: SyntheticWorld) -> Scene:
    a1, a2 = world.branches
    d1 = doctor(db, a1, "Dr Invented Asha", consultation_fee=Decimal("500"), registration_fee=Decimal("200"))
    d2 = doctor(db, a1, "Dr Invented Bimal", start=time(10), minutes=20)
    gender = db.scalar(select(Gender).where(Gender.organisation_id == world.organisation.id).limit(1))
    if gender is None:
        gender = Gender(organisation_id=world.organisation.id, name="Invented Gender")
        db.add(gender)
        db.flush()
    return Scene(
        client=client,
        db=db,
        world=world,
        admin=sign_in(client, world.users["admin"].username),
        a1=a1,
        a2=a2,
        d1=d1,
        d2=d2,
        p1=patient(db, a1, SECRET_NUMBER, SECRET_NAME, "+919000071001"),
        p2=patient(db, a1, "ZQB0002", "Invented Second Person", "+919000071002"),
        p3=patient(db, a1, "ZQB0003", "Invented Third Person", "+919000071003"),
        gender=gender,
    )


def walk_in_slot() -> tuple[date, str]:
    """Today and the start of the current five-minute slot on the branch clock (a walk-in)."""
    now = branch_now()
    if now.hour == 23 and now.minute >= 50:
        pytest.skip("no five-minute slot is left today on the branch clock")
    start = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
    if (start + timedelta(minutes=5) - now).total_seconds() < 3:
        start += timedelta(minutes=5)  # too close to the end of the slot: take the next one
    return now.date(), start.strftime("%H:%M")


def walk_in_doctor(db: Session, branch: Branch, name: str = "Dr Invented Allday") -> Doctor:
    return doctor(db, branch, name, start=time(0), end=time(23, 55), minutes=5)


def utc(day: date, at: str) -> datetime:
    return rules.moment(day, time.fromisoformat(at), ZONE).astimezone(UTC)
