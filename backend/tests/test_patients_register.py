"""Registration, opening a visit, the charges preview and the OP slip (F-06-T2; task #46 AC1 to AC6;
PRD #44 req. 2, 4, 5, 7, 8, 12; AC-REG-01 to AC-REG-03; REQ-REG-002, REQ-REG-007, REQ-REG-008,
BR-REG-006, BR-REG-008, REQ-LOC-007; tech spec #44 §Architecture registration, numbering, charges,
§Contracts routes; inv#2, inv#3, inv#6, inv#10, inv#11, inv#17).

End to end through the API. Every name, number and mobile is invented (inv#8).
"""

import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.masters.models.lists import AppointmentType, Gender
from app.modules.org.models import Branch, Department
from app.modules.patients import service
from app.modules.patients.models import Patient, Visit
from app.modules.settings import numbering
from app.modules.settings.catalogue import CATALOGUE
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"
PATIENTS = f"{API}/patients"
CHARGES = f"{API}/visits/charges"


# --- Helpers -------------------------------------------------------------------------------------


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _patient(
    db: Session, branch: Branch, number: str, name: str, mobile: str | None = None, **extra
) -> Patient:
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


def _visit(db: Session, patient: Patient, doctor: Doctor, number: str, at: datetime, **extra) -> Visit:
    row = Visit(
        organisation_id=patient.organisation_id,
        branch_id=patient.branch_id,
        patient_id=patient.id,
        visit_number=number,
        visited_at=at,
        doctor_id=doctor.id,
        **extra,
    )
    db.add(row)
    db.flush()
    return row


def _doctor(db: Session, world: SyntheticWorld, name: str, branch: Branch | None, **fees) -> Doctor:
    row = Doctor(organisation_id=world.organisation.id, name=name, **fees)
    db.add(row)
    db.flush()
    if branch is not None:
        db.add(DoctorBranch(organisation_id=world.organisation.id, branch_id=branch.id, doctor_id=row.id))
        db.flush()
    return row


def _outside_branch(db: Session, world: SyntheticWorld) -> Branch:
    row = Branch(
        organisation_id=world.organisation.id,
        code=f"{world.organisation.code}X",
        name="Invented Camp Site",
        kind="outside_location",
    )
    db.add(row)
    db.flush()
    return row


_USER_SEEDS = iter(range(140, 199))


def _user(db: Session, world: SyntheticWorld, role_code: str, branch: Branch, name: str) -> AppUser:
    return Synthetic(db, seed=next(_USER_SEEDS)).user(
        world.organisation, name, PASSWORD, roles=[world.roles[role_code]], branches=[branch]
    )


def _admin_actor(world: SyntheticWorld) -> Actor:
    return Actor(
        user_id=world.users["admin"].id,
        organisation_id=world.organisation.id,
        branch_ids=frozenset(b.id for b in world.branches),
        all_branches=True,
        active_branch_id=world.branches[0].id,
        permissions=frozenset(PERMISSIONS),
    )


def _raise_next(db: Session, world: SyntheticWorld, branch: Branch, key: str, next_number: int) -> None:
    defn = numbering.SERIES[key]
    numbering.update_series(
        db, _admin_actor(world), branch_id=branch.id, key=key, pattern=defn.pattern,
        padding=defn.padding, reset_rule=defn.reset_rule, next_number=next_number, version=None,
    )  # fmt: skip
    db.flush()


def _counts(db: Session) -> tuple[int, int]:
    return (
        int(db.scalar(select(func.count()).select_from(Patient)) or 0),
        int(db.scalar(select(func.count()).select_from(Visit)) or 0),
    )


def _body(gender: Gender, doctor: Doctor, **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "full_name": "Invented Meera Thomas",
        "mobile": "9000020001",
        "gender_id": gender.id,
        "date_of_birth": "1991-04-12",
        "visit": {"doctor_id": doctor.id},
    }
    body.update(over)
    return body


def _register(client: TestClient, headers: dict[str, str], body: dict[str, Any], **extra_headers: str):
    return client.post(PATIENTS, json=body, headers={**headers, **_key(), **extra_headers})


def _ok(r) -> dict[str, Any]:
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def made(db, world):
    return Synthetic(db, seed=1).masters(world)


@pytest.fixture
def doctor(db, world, made) -> Doctor:
    row = db.get(Doctor, made["doctors"][0]["id"])
    row.consultation_fee = Decimal("500.00")
    row.free_consultation_days = 7
    row.registration_fee = Decimal("200.00")
    row.registration_validity_days = 365
    db.flush()
    return row


@pytest.fixture
def gender(db, world, made) -> Gender:
    return db.get(Gender, made["genders"][0]["id"])


@pytest.fixture
def consultation(db, world) -> AppointmentType:
    return db.scalar(
        select(AppointmentType).where(
            AppointmentType.organisation_id == world.organisation.id,
            AppointmentType.system_code == "consultation",
        )
    )


@pytest.fixture
def admin(client, world) -> dict[str, str]:
    return sign_in(client, world.users["admin"].username)


# --- Registration opens the visit (PRD req. 5, 7, 8) ---------------------------------------------


def test_the_op_number_series_is_catalogued():
    visit = numbering.SERIES["visit"] if "visit" in numbering.SERIES else None
    assert visit is not None
    assert (visit.label, visit.per_branch, visit.pattern, visit.padding, visit.reset_rule) == (
        "OP number", True, "OP{number}", 6, "never"
    )  # fmt: skip


def test_register_opens_the_visit_with_the_numbers_charges_and_slip(
    client, db, world, admin, gender, doctor, consultation
):
    a1 = world.branches[0]
    out = _ok(_register(client, admin, _body(gender, doctor, mobile="+91 90000-20001")))
    patient, visit, slip = out["patient"], out["visit"], out["slip"]
    assert patient["patient_number"] == f"{a1.code}00001"
    assert patient["mobile"] == "+919000020001"
    assert patient["full_name"] == "Invented Meera Thomas"
    assert patient["gender_id"] == gender.id and patient["branch_id"] == a1.id
    assert patient["date_of_birth"] == "1991-04-12" and patient["dob_is_estimated"] is False
    assert isinstance(patient["version"], int)
    assert visit["visit_number"] == "OP000001"
    assert visit["patient_id"] == patient["id"] and visit["doctor_id"] == doctor.id
    assert visit["branch_id"] == a1.id
    assert visit["appointment_type_id"] == consultation.id  # the default visit type
    assert (visit["consultation_fee_due"], visit["consultation_fee_note"]) == ("500.00", None)
    assert (visit["registration_fee_due"], visit["registration_fee_note"]) == ("200.00", None)
    assert slip["patient_number"] == patient["patient_number"]
    assert slip["visit_number"] == "OP000001"
    assert slip["full_name"] == "Invented Meera Thomas"
    assert slip["doctor"] == doctor.name
    assert slip["visit_type"] == consultation.name
    assert (slip["consultation_fee_due"], slip["registration_fee_due"]) == ("500.00", "200.00")
    stored = db.get(Visit, visit["id"])
    assert stored.consultation_fee_due == Decimal("500.00")
    assert stored.registration_fee_due == Decimal("200.00")
    assert _counts(db) == (1, 1)

    second = _ok(
        _register(
            client,
            admin,
            _body(
                gender,
                doctor,
                full_name="Invented Ravi Pillai",
                mobile="9000020002",
                date_of_birth="1979-08-30",
            ),
        )
    )
    assert second["patient"]["patient_number"] == f"{a1.code}00002"
    assert second["visit"]["visit_number"] == "OP000002"


def test_register_with_an_age_stores_an_estimated_date_of_birth(client, db, world, admin, gender, doctor):
    body = _body(gender, doctor)
    body.pop("date_of_birth")
    body["age"] = 30
    patient = _ok(_register(client, admin, body))["patient"]
    today = datetime.now(ZoneInfo(world.branches[0].time_zone)).date()
    assert patient["dob_is_estimated"] is True
    assert date.fromisoformat(patient["date_of_birth"]) == today.replace(year=today.year - 30)
    assert patient["age"] == 30


def test_the_age_is_counted_on_the_branch_local_date(client, db, world, admin, gender, doctor, set_setting):
    """Review #45 F3: the branch's time zone, not the organisation's. The two zones below are
    25 hours apart, so their dates always differ."""
    a1 = world.branches[0]
    a1.time_zone = "Pacific/Kiritimati"
    set_setting("org.time_zone", "Pacific/Pago_Pago", organisation_id=world.organisation.id)
    db.flush()
    at = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    assert service.branch_today(db, world.organisation.id, a1.id, now=at) == date(2026, 12, 18)
    assert service.branch_today(db, world.organisation.id, None, now=at) == date(2026, 12, 17)
    body = _body(gender, doctor)
    body.pop("date_of_birth")
    body["age"] = 40
    patient = _ok(_register(client, admin, body))["patient"]
    branch_day = datetime.now(ZoneInfo("Pacific/Kiritimati")).date()
    assert date.fromisoformat(patient["date_of_birth"]) == branch_day.replace(year=branch_day.year - 40)


def test_register_with_the_optional_fields(client, db, world, admin, gender, doctor, made):
    body = _body(
        gender,
        doctor,
        title="Ms",
        alternate_phone="9000020099",
        email="meera.invented@example.org",
        address="Invented House\nInvented Road",
        notes="Invented note",
        referred_by="Invented Friend",
        country_id=made["countries"][0]["id"],
        enquiry_source_id=made["enquiry-sources"][0]["id"],
    )
    patient = _ok(_register(client, admin, body))["patient"]
    assert patient["title"] == "Ms"
    assert patient["alternate_phone"] == "+919000020099"
    assert patient["email"] == "meera.invented@example.org"
    assert patient["address"] == "Invented House\nInvented Road"
    assert patient["country_id"] == made["countries"][0]["id"]
    assert patient["enquiry_source_id"] == made["enquiry-sources"][0]["id"]
    assert patient["referred_by"] == "Invented Friend"


# --- AC-REG-02: required fields (AC2) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "field", "message"),
    [
        ({"full_name": None}, "full_name", "Name is required"),
        ({"full_name": "   "}, "full_name", "Name is required"),
        ({"mobile": None}, "mobile", "Mobile is required"),
        ({"mobile": ""}, "mobile", "Mobile is required"),
        ({"gender_id": None}, "gender_id", "Gender is required"),
        ({"date_of_birth": None}, "date_of_birth", "Age or date of birth is required"),
        ({"visit": {}}, "visit.doctor_id", "Doctor is required"),
    ],
)
def test_each_missing_required_field_is_named_and_nothing_is_saved(
    client, db, world, admin, gender, doctor, change, field, message
):
    body = _body(gender, doctor)
    for name, value in change.items():
        if value is None:
            body.pop(name)
        else:
            body[name] = value
    r = _register(client, admin, body)
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert (error["code"], error["field"]) == ("required", field)
    assert message in error["message"]
    assert _counts(db) == (0, 0)
    # No number was taken: the next save gets the first number of each series.
    out = _ok(_register(client, admin, _body(gender, doctor)))
    assert out["patient"]["patient_number"] == f"{world.branches[0].code}00001"
    assert out["visit"]["visit_number"] == "OP000001"


def test_an_unusable_mobile_or_value_is_refused_naming_the_field(
    client, db, world, admin, gender, doctor, other_world
):
    for change, field in (
        ({"mobile": "12345"}, "mobile"),
        ({"alternate_phone": "12"}, "alternate_phone"),
        ({"email": "not-an-email"}, "email"),
        ({"age": 151, "date_of_birth": None}, "age"),
        ({"date_of_birth": "2999-01-01"}, "date_of_birth"),
    ):
        body = _body(gender, doctor, **change)
        if body.get("date_of_birth") is None:
            body.pop("date_of_birth")
        r = _register(client, admin, body)
        assert r.status_code == 422, (change, r.text)
        assert r.json()["error"]["field"] == field, (change, r.text)
    assert _counts(db) == (0, 0)


def test_a_master_value_of_another_organisation_or_inactive_is_refused(
    client, db, world, admin, gender, doctor, other_world
):
    foreign = Synthetic(db, seed=2).masters(other_world)
    r = _register(client, admin, _body(gender, doctor, gender_id=foreign["genders"][0]["id"]))
    assert r.status_code == 422 and r.json()["error"]["field"] == "gender_id", r.text
    r = _register(client, admin, _body(gender, doctor, country_id=foreign["countries"][0]["id"]))
    assert r.status_code == 422 and r.json()["error"]["field"] == "country_id", r.text
    gender.is_active = False
    db.flush()
    r = _register(client, admin, _body(gender, doctor))
    assert r.status_code == 422 and r.json()["error"]["field"] == "gender_id", r.text
    assert _counts(db) == (0, 0)


def test_control_characters_are_refused_and_never_echoed(client, db, world, admin, gender, doctor):
    r = _register(client, admin, _body(gender, doctor, full_name="Invented\x00Zorvane"))
    assert r.status_code == 422
    assert r.json()["error"]["field"] == "full_name"
    assert "Zorvane" not in r.text
    r = _register(client, admin, _body(gender, doctor, notes="Invented\x07bell"))
    assert r.status_code == 422 and r.json()["error"]["field"] == "notes"
    assert _counts(db) == (0, 0)


# --- AC-REG-01: possible duplicates before the save (AC1) -----------------------------------------


def test_a_mobile_of_an_existing_patient_is_listed_and_the_save_refused_until_confirmed(
    client, db, world, admin, gender, doctor
):
    a1 = world.branches[0]
    existing = _patient(db, a1, "ZQX0001", "Invented Other Person", "+919000020001")
    r = _register(client, admin, _body(gender, doctor, mobile="90000 20001"))
    assert r.status_code == 409, r.text
    error = r.json()["error"]
    assert error["code"] == "possible_duplicates"
    items = error["details"]["items"]
    assert [i["id"] for i in items] == [existing.id]
    assert items[0]["reasons"] == ["same_mobile"]
    assert _counts(db) == (1, 0)

    out = _ok(_register(client, admin, _body(gender, doctor, mobile="90000 20001", confirm_new=True)))
    assert out["patient"]["patient_number"] == f"{a1.code}00001"  # the refused save took no number
    event = db.scalar(select(AuditLog).where(AuditLog.action == "patient_saved_despite_duplicate"))
    assert event is not None
    assert event.record_id == str(out["patient"]["id"])
    assert event.after == {"candidate_patient_ids": [existing.id]}


def test_a_similar_name_with_the_same_exact_date_of_birth_is_listed(client, db, world, admin, gender, doctor):
    a1 = world.branches[0]
    existing = _patient(db, a1, "ZQX0002", "Anitha Kumari", "+919000020071", date_of_birth=date(1990, 5, 1))
    r = _register(
        client,
        admin,
        _body(gender, doctor, full_name="Anita K", mobile="9000020072", date_of_birth="1990-05-01"),
    )
    assert r.status_code == 409, r.text
    items = r.json()["error"]["details"]["items"]
    assert [(i["id"], i["reasons"]) for i in items] == [(existing.id, ["similar_name_same_dob"])]
    # A different date of birth is not a duplicate.
    _ok(
        _register(
            client,
            admin,
            _body(gender, doctor, full_name="Anita K", mobile="9000020072", date_of_birth="1990-05-02"),
        )
    )


def test_a_similar_name_with_the_same_estimated_birth_year_is_listed(
    client, db, world, admin, gender, doctor
):
    a1 = world.branches[0]
    year = datetime.now(ZoneInfo(a1.time_zone)).date().year
    existing = _patient(
        db, a1, "ZQX0003", "Invented Lakshmanan", "+919000020081",
        date_of_birth=date(year - 45, 1, 1), dob_is_estimated=True,
    )  # fmt: skip
    body = _body(gender, doctor, full_name="Lakshmanan Invented", mobile="9000020082")
    body.pop("date_of_birth")
    body["age"] = 45
    r = _register(client, admin, body)
    assert r.status_code == 409, r.text
    assert [i["id"] for i in r.json()["error"]["details"]["items"]] == [existing.id]


def test_the_same_mobile_check_cannot_be_switched_off(client, db, world, admin, gender, doctor, set_setting):
    """Product Owner decision S2: always on; the setting is not read and stays Later stage."""
    assert CATALOGUE["registration.mobile_duplicate_check"].stage == "later"
    # Its help says so, not "never blocks" (Verify R10; review #46 F6).
    help_text = CATALOGUE["registration.mobile_duplicate_check"].help
    assert "never blocks" not in help_text
    assert "always runs the same-mobile check" in help_text and "not read" in help_text
    set_setting("registration.mobile_duplicate_check", "off", organisation_id=world.organisation.id)
    _patient(db, world.branches[0], "ZQX0004", "Invented Third Person", "+919000020001")
    r = _register(client, admin, _body(gender, doctor))
    assert r.status_code == 409 and r.json()["error"]["code"] == "possible_duplicates"


# --- AC-REG-03: the patient number (AC3) ----------------------------------------------------------


def test_a_migrated_patient_keeps_its_number_and_the_next_new_patient_continues_the_series(
    client, db, world, admin, gender, doctor
):
    a1 = world.branches[0]
    migrated = _patient(db, a1, f"{a1.code}00007", "Invented Migrated Person", "+919000020301", legacy_id="7")
    _raise_next(db, world, a1, "patient", 8)
    out = _ok(_register(client, admin, _body(gender, doctor)))
    assert out["patient"]["patient_number"] == f"{a1.code}00008"
    db.refresh(migrated)
    assert migrated.patient_number == f"{a1.code}00007"


def test_a_number_already_in_use_answers_patient_number_in_use_and_saves_nothing(
    client, db, world, admin, gender, doctor
):
    a1 = world.branches[0]
    _patient(db, a1, f"{a1.code}00001", "Invented Loaded Person", "+919000020401", legacy_id="1")
    r = _register(client, admin, _body(gender, doctor))
    assert r.status_code == 409, r.text
    error = r.json()["error"]
    assert error["code"] == "patient_number_in_use"
    assert "Patient number" in error["message"]
    assert f"{a1.code}00001" not in r.text
    assert _counts(db) == (1, 0)
    # The counter was not moved: once the administrator raises it, numbering continues.
    entry = next(
        e
        for e in numbering.list_series(db, _admin_actor(world))
        if e["key"] == "patient" and e["branch_id"] == a1.id
    )
    assert entry["next_number"] == 1
    _raise_next(db, world, a1, "patient", 2)
    assert (
        _ok(_register(client, admin, _body(gender, doctor)))["patient"]["patient_number"] == f"{a1.code}00002"
    )


def test_an_op_number_already_in_use_answers_visit_number_in_use_and_saves_nothing(
    client, db, world, admin, gender, doctor
):
    a1 = world.branches[0]
    loaded = _patient(db, a1, "ZQX0005", "Invented Loaded Visit", "+919000020501")
    _visit(db, loaded, doctor, "OP000001", datetime(2025, 1, 2, tzinfo=UTC), legacy_id="1")
    r = _register(client, admin, _body(gender, doctor))
    assert r.status_code == 409, r.text
    assert r.json()["error"]["code"] == "visit_number_in_use"
    assert "OP number" in r.json()["error"]["message"]
    assert _counts(db) == (1, 1)


# --- Opening a visit (AC5) ------------------------------------------------------------------------


def test_a_doctor_not_at_the_branch_is_refused(client, db, world, admin, gender, doctor):
    away = _doctor(db, world, "Dr Invented Away", world.branches[1], consultation_fee=Decimal("300"))
    nowhere = _doctor(db, world, "Dr Invented Nowhere", None)
    off = _doctor(db, world, "Dr Invented Off", world.branches[0])
    off.is_active = False
    unlinked = _doctor(db, world, "Dr Invented Unlinked", world.branches[0])
    link = db.scalar(select(DoctorBranch).where(DoctorBranch.doctor_id == unlinked.id))
    link.is_active = False
    db.flush()
    for d in (away, nowhere, off, unlinked):
        r = _register(client, admin, _body(gender, doctor, visit={"doctor_id": d.id}))
        assert r.status_code == 422, r.text
        assert (r.json()["error"]["code"], r.json()["error"]["field"]) == (
            "doctor_not_at_branch",
            "visit.doctor_id",
        )
    assert _counts(db) == (0, 0)


def test_the_visit_type_and_department_are_checked(client, db, world, admin, gender, doctor, made):
    a1, a2 = world.branches
    review = db.get(AppointmentType, made["appointment-types"][0]["id"])
    here = Department(
        organisation_id=world.organisation.id, branch_id=a1.id, code="DRM", name="Invented Dermatology"
    )
    there = Department(
        organisation_id=world.organisation.id, branch_id=a2.id, code="DRM", name="Invented Dermatology 2"
    )
    db.add_all([here, there])
    db.flush()
    chosen = {"doctor_id": doctor.id, "appointment_type_id": review.id, "department_id": here.id}
    out = _ok(_register(client, admin, _body(gender, doctor, visit=chosen)))
    assert out["visit"]["appointment_type_id"] == review.id
    assert out["visit"]["department_id"] == here.id
    assert out["slip"]["department"] == "Invented Dermatology"
    assert out["slip"]["visit_type"] == review.name
    r = _register(
        client,
        admin,
        _body(gender, doctor, mobile="9000020601", visit={"doctor_id": doctor.id, "department_id": there.id}),
    )
    assert r.status_code == 422 and r.json()["error"]["field"] == "visit.department_id", r.text
    review.is_active = False
    db.flush()
    r = _register(
        client,
        admin,
        _body(
            gender,
            doctor,
            mobile="9000020602",
            visit={"doctor_id": doctor.id, "appointment_type_id": review.id},
        ),
    )
    assert r.status_code == 422 and r.json()["error"]["field"] == "visit.appointment_type_id", r.text
    assert _counts(db) == (1, 1)


def test_the_visit_department_defaults_to_the_doctor_department_at_the_branch(
    client, db, world, admin, gender, doctor
):
    a1 = world.branches[0]
    dept = Department(
        organisation_id=world.organisation.id, branch_id=a1.id, code="CSM", name="Invented Cosmetology"
    )
    db.add(dept)
    db.flush()
    doctor.department_id = dept.id
    db.flush()
    out = _ok(_register(client, admin, _body(gender, doctor)))
    assert out["visit"]["department_id"] == dept.id


def test_an_outside_location_branch_is_refused(client, db, world, admin, gender, doctor):
    camp = _outside_branch(db, world)
    db.add(DoctorBranch(organisation_id=world.organisation.id, branch_id=camp.id, doctor_id=doctor.id))
    patient = _patient(db, world.branches[0], "ZQX0006", "Invented Clinic Person", "+919000020701")
    db.flush()
    at_camp = {**admin, "X-Branch-Id": str(camp.id)}
    r = _register(client, at_camp, _body(gender, doctor))
    assert r.status_code == 409 and r.json()["error"]["code"] == "outside_location", r.text
    r = client.post(
        f"{PATIENTS}/{patient.id}/visits", json={"doctor_id": doctor.id}, headers={**at_camp, **_key()}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "outside_location", r.text
    r = client.post(CHARGES, json={"doctor_id": doctor.id}, headers=at_camp)
    assert r.status_code == 409 and r.json()["error"]["code"] == "outside_location", r.text
    assert _counts(db) == (1, 0)


def test_the_same_idempotency_key_gives_one_patient_and_one_visit(client, db, world, admin, gender, doctor):
    headers = {**admin, **_key()}
    first = client.post(PATIENTS, json=_body(gender, doctor), headers=headers)
    again = client.post(PATIENTS, json=_body(gender, doctor), headers=headers)
    assert first.status_code == again.status_code == 201
    assert again.headers.get("Idempotent-Replay") == "true"
    assert first.json() == again.json()
    assert _counts(db) == (1, 1)
    patient_id = first.json()["patient"]["id"]
    visit_headers = {**admin, **_key()}
    one = client.post(f"{PATIENTS}/{patient_id}/visits", json={"doctor_id": doctor.id}, headers=visit_headers)
    two = client.post(f"{PATIENTS}/{patient_id}/visits", json={"doctor_id": doctor.id}, headers=visit_headers)
    assert one.status_code == two.status_code == 201
    assert one.json() == two.json()
    assert _counts(db) == (1, 2)


def test_a_save_without_an_idempotency_key_is_refused(client, db, world, admin, gender, doctor):
    r = client.post(PATIENTS, json=_body(gender, doctor), headers=admin)
    assert r.status_code == 400 and r.json()["error"]["code"] == "idempotency_key_required"
    assert _counts(db) == (0, 0)


# --- Charges (AC5; Product Owner decision S1) -----------------------------------------------------


def _open(client, headers, patient_id: int, doctor_id: int, **extra) -> dict[str, Any]:
    r = client.post(
        f"{PATIENTS}/{patient_id}/visits",
        json={"doctor_id": doctor_id, **extra},
        headers={**headers, **_key()},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _charges(visit: dict[str, Any]) -> tuple[str, str | None, str, str | None]:
    return (
        visit["consultation_fee_due"],
        visit["consultation_fee_note"],
        visit["registration_fee_due"],
        visit["registration_fee_note"],
    )


def test_a_revisit_inside_the_window_is_free_and_registration_still_valid(
    client, db, world, admin, gender, doctor
):
    out = _ok(_register(client, admin, _body(gender, doctor)))
    again = _open(client, admin, out["patient"]["id"], doctor.id)
    assert again["visit"]["visit_number"] == "OP000002"
    assert _charges(again["visit"]) == ("0.00", "free_revisit", "0.00", "registration_valid")
    assert again["slip"]["consultation_fee_due"] == "0.00"


def test_a_revisit_outside_the_windows_is_charged(client, db, world, admin, doctor):
    a1 = world.branches[0]
    p = _patient(db, a1, "ZQX0010", "Invented Window Person", "+919000021001")
    now = datetime.now(UTC)
    _visit(db, p, doctor, "ZQ-1", now - timedelta(days=8), consultation_fee_due=Decimal("500"))
    _visit(db, p, doctor, "ZQ-2", now - timedelta(days=366), registration_fee_due=Decimal("200"))
    assert _charges(_open(client, admin, p.id, doctor.id)["visit"]) == ("500.00", None, "200.00", None)


def test_charges_are_counted_per_doctor(client, db, world, admin, doctor):
    a1 = world.branches[0]
    other = _doctor(
        db, world, "Dr Invented Second", a1, consultation_fee=Decimal("650.00"), free_consultation_days=10,
        registration_fee=Decimal("150.00"), registration_validity_days=None,
    )  # fmt: skip
    p = _patient(db, a1, "ZQX0011", "Invented Two Doctors", "+919000021101")
    _visit(
        db, p, doctor, "ZQ-3", datetime.now(UTC) - timedelta(days=1),
        consultation_fee_due=Decimal("500"), registration_fee_due=Decimal("200"),
    )  # fmt: skip
    assert _charges(_open(client, admin, p.id, other.id)["visit"]) == ("650.00", None, "150.00", None)
    # Validity empty: the registration fee only at the first visit to that doctor.
    assert _charges(_open(client, admin, p.id, other.id)["visit"]) == (
        "0.00",
        "free_revisit",
        "0.00",
        "registration_valid",
    )


def test_empty_fees_and_empty_free_days_are_zero_and_always_charged(client, db, world, admin):
    a1 = world.branches[0]
    free = _doctor(db, world, "Dr Invented No Fees", a1)
    always = _doctor(
        db, world, "Dr Invented Always", a1, consultation_fee=Decimal("400.50"), free_consultation_days=0
    )
    p = _patient(db, a1, "ZQX0012", "Invented Fee Person", "+919000021201")
    assert _charges(_open(client, admin, p.id, free.id)["visit"]) == ("0.00", None, "0.00", None)
    assert _charges(_open(client, admin, p.id, always.id)["visit"]) == ("400.50", None, "0.00", None)
    assert _charges(_open(client, admin, p.id, always.id)["visit"]) == ("400.50", None, "0.00", None)


def test_the_charges_preview_uses_the_same_rule(client, db, world, admin, gender, doctor):
    r = client.post(CHARGES, json={"doctor_id": doctor.id}, headers=admin)
    assert r.status_code == 200, r.text
    assert _charges(r.json()) == ("500.00", None, "200.00", None)
    out = _ok(_register(client, admin, _body(gender, doctor)))
    preview = client.post(
        CHARGES, json={"doctor_id": doctor.id, "patient_id": out["patient"]["id"]}, headers=admin
    )
    assert preview.status_code == 200, preview.text
    opened = _open(client, admin, out["patient"]["id"], doctor.id)
    assert (
        _charges(preview.json())
        == _charges(opened["visit"])
        == ("0.00", "free_revisit", "0.00", "registration_valid")
    )
    r = client.post(
        CHARGES, json={"doctor_id": _doctor(db, world, "Dr Invented Elsewhere", None).id}, headers=admin
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "doctor_not_at_branch"


def test_a_closed_or_inactive_patient_gets_no_new_visit(client, db, world, admin, doctor):
    a1 = world.branches[0]
    kept = _patient(db, a1, "ZQX0013", "Invented Kept", "+919000021301")
    closed = _patient(
        db, a1, "ZQX0014", "Invented Closed", "+919000021302",
        closed_into_id=kept.id, closed_at=datetime.now(UTC), closed_reason="Invented duplicate",
        closed_by=world.users["admin"].id,
    )  # fmt: skip
    inactive = _patient(db, a1, "ZQX0015", "Invented Inactive", "+919000021303", is_active=False)
    r = client.post(
        f"{PATIENTS}/{closed.id}/visits", json={"doctor_id": doctor.id}, headers={**admin, **_key()}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "patient_closed", r.text
    r = client.post(
        f"{PATIENTS}/{inactive.id}/visits", json={"doctor_id": doctor.id}, headers={**admin, **_key()}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "patient_inactive", r.text
    assert _counts(db) == (3, 0)


# --- OP slip (PRD req. 8) -------------------------------------------------------------------------


def test_the_op_slip_has_the_print_header_and_paper_size(
    client, db, world, admin, gender, doctor, set_setting
):
    set_setting("print.paper.consultation_bill", "A5", organisation_id=world.organisation.id)
    out = _ok(_register(client, admin, _body(gender, doctor)))
    r = client.get(f"{API}/visits/{out['visit']['id']}/slip", headers=admin)
    assert r.status_code == 200, r.text
    slip = r.json()
    assert slip["paper_size"] == "A5"
    assert slip["header"]["branch_id"] == world.branches[0].id
    assert slip["header"]["name"]
    for key in (
        "patient_number", "full_name", "visit_number", "visited_at", "visit_date", "doctor",
        "department", "visit_type", "registration_fee_due", "consultation_fee_due",
    ):  # fmt: skip
        assert key in slip, key
    assert slip["visit_date"] == datetime.now(ZoneInfo(world.branches[0].time_zone)).date().isoformat()


def test_the_op_slip_gives_the_date_and_time_in_the_branch_zone(client, db, world, admin, doctor):
    """The slip's date and time are the branch's wall clock, worked out by the server, so the printed
    pair belongs together whatever the browser's zone (Verify R7; review #48 F2)."""
    a1 = world.branches[0]
    a1.time_zone = "Pacific/Kiritimati"  # UTC+14: 11:30 UTC on 16 Dec is 01:30 on 17 Dec there
    p = _patient(db, a1, "ZQX0035", "Invented Slip Person", "+919000023501")
    v = _visit(db, p, doctor, "ZQ-35", datetime(2026, 12, 16, 11, 30, tzinfo=UTC))
    r = client.get(f"{API}/visits/{v.id}/slip", headers=admin)
    assert r.status_code == 200, r.text
    assert (r.json()["visit_date"], r.json().get("visit_time")) == ("2026-12-17", "01:30")


# --- Permissions and isolation (AC6) --------------------------------------------------------------


def test_the_t2_routes_need_their_permissions(client, db, world, gender, doctor):
    a1 = world.branches[0]
    p = _patient(db, a1, "ZQX0020", "Invented Guarded", "+919000022001")
    v = _visit(db, p, doctor, "ZQ-20", datetime.now(UTC))
    desk = sign_in(client, world.users[f"desk_{a1.code}"].username)  # no permissions
    doc = sign_in(client, _user(db, world, "doctor", a1, "orga.doctor.t2").username)
    reception = sign_in(client, _user(db, world, "reception", a1, "orga.reception.t2").username)
    manage_calls = [
        ("POST", PATIENTS, _body(gender, doctor)),
        ("POST", f"{PATIENTS}/{p.id}/visits", {"doctor_id": doctor.id}),
        ("POST", CHARGES, {"doctor_id": doctor.id}),
    ]
    for headers in (desk, doc):
        for method, url, body in manage_calls:
            r = client.request(method, url, json=body, headers={**headers, **_key()})
            assert r.status_code == 403, (method, url, r.text)
    assert client.get(f"{API}/visits/{v.id}/slip", headers=desk).status_code == 403
    assert client.get(f"{API}/visits/{v.id}/slip", headers=doc).status_code == 200
    assert _counts(db) == (1, 1)
    _ok(_register(client, reception, _body(gender, doctor)))


def test_another_organisation_cannot_use_or_read_these_records(
    client, db, world, other_world, gender, doctor
):
    a1 = world.branches[0]
    p = _patient(db, a1, "ZQX0021", "Invented Ours", "+919000022101")
    v = _visit(db, p, doctor, "ZQ-21", datetime.now(UTC))
    foreign = sign_in(client, other_world.users["admin"].username)
    foreign_masters = Synthetic(db, seed=2).masters(other_world)
    their_gender = foreign_masters["genders"][0]["id"]
    r = _register(client, foreign, {**_body(gender, doctor), "gender_id": their_gender})
    assert r.status_code == 422 and r.json()["error"]["code"] == "doctor_not_at_branch", r.text
    their_doctor = foreign_masters["doctors"][0]["id"]
    r = client.post(
        f"{PATIENTS}/{p.id}/visits", json={"doctor_id": their_doctor}, headers={**foreign, **_key()}
    )
    assert r.status_code == 404, r.text
    assert client.get(f"{API}/visits/{v.id}/slip", headers=foreign).status_code == 404
    r = client.post(CHARGES, json={"doctor_id": their_doctor, "patient_id": p.id}, headers=foreign)
    assert r.status_code == 404, r.text
    assert _counts(db) == (1, 1)


def test_another_branch_cannot_use_or_read_these_records(client, db, world, doctor):
    a1, a2 = world.branches
    p = _patient(db, a1, "ZQX0022", "Invented Branch One", "+919000022201")
    v = _visit(db, p, doctor, "ZQ-22", datetime.now(UTC))
    _doctor(db, world, "Dr Invented Branch Two", a2)
    there = sign_in(client, _user(db, world, "reception", a2, "orga.reception.b2").username)
    r = client.post(f"{PATIENTS}/{p.id}/visits", json={"doctor_id": doctor.id}, headers={**there, **_key()})
    assert r.status_code == 404, r.text
    assert client.get(f"{API}/visits/{v.id}/slip", headers=there).status_code == 404
    r = client.post(CHARGES, json={"doctor_id": doctor.id, "patient_id": p.id}, headers=there)
    assert r.status_code == 404, r.text
    assert _counts(db) == (1, 1)


def test_a_visit_of_an_outside_location_patient_has_no_slip_here(client, db, world, admin, doctor):
    camp = _outside_branch(db, world)
    p = _patient(db, camp, "ZQX0023", "Invented Camp Person", "+919000022301")
    v = _visit(db, p, doctor, "ZQ-23", datetime.now(UTC))
    assert client.get(f"{API}/visits/{v.id}/slip", headers=admin).status_code == 404


# --- Serialisation of concurrent saves (Verify R1; review #46 F3, #47 F1) ---------------------------
#
# Two requests racing each other need committed data on two connections, and every row these tests
# use lives in the rolled-back test transaction, invisible to a second connection. So the tests
# prove the locks are taken, and in the right order: the SQL the request sends is read with a
# SQLAlchemy event, and the transaction-scoped advisory locks held by this backend are read from
# pg_locks. PostgreSQL's FOR UPDATE and advisory locks then make the second request wait for the
# first one's commit; under READ COMMITTED its next statement sees that commit.


@contextmanager
def _statements(engine) -> Iterator[list[str]]:
    seen: list[str] = []

    def hook(conn, cursor, statement, parameters, context, executemany) -> None:
        seen.append(" ".join(statement.split()))

    event.listen(engine, "before_cursor_execute", hook)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", hook)


def _first(seen: list[str], pattern: str) -> int:
    found = [i for i, statement in enumerate(seen) if re.search(pattern, statement)]
    assert found, f"no statement matches {pattern!r}"
    return found[0]


def _advisory_locks(db: Session) -> int:
    return int(
        db.scalar(
            text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()")
        )
        or 0
    )


_PATIENT_LOCK = r"FROM patient .*FOR UPDATE"
_CHARGES_READ = r"^SELECT visit\.visited_at, visit\.consultation_fee_due"
_DUPLICATE_BY_MOBILE = r"FROM patient .*patient\.mobile = "


def test_opening_a_visit_locks_the_patient_before_it_is_checked_and_charged(
    client, engine, db, world, admin, doctor
):
    p = _patient(db, world.branches[0], "ZQX0031", "Invented Lock Person", "+919000023101")
    with _statements(engine) as seen:
        _ok(
            client.post(
                f"{PATIENTS}/{p.id}/visits", json={"doctor_id": doctor.id}, headers={**admin, **_key()}
            )
        )
    lock = _first(seen, _PATIENT_LOCK)
    assert lock < _first(seen, _CHARGES_READ) < _first(seen, r"^INSERT INTO visit ")
    assert "WHERE patient.id = " in seen[lock] or "patient.id IN" in seen[lock]


def test_registration_holds_a_lock_on_the_organisation_and_mobile_before_the_duplicate_check(
    client, engine, db, world, admin, gender, doctor
):
    assert _advisory_locks(db) == 0
    with _statements(engine) as seen:
        _ok(_register(client, admin, _body(gender, doctor, mobile="9000023201")))
    assert _first(seen, r"pg_advisory_xact_lock") < _first(seen, _DUPLICATE_BY_MOBILE)
    assert _first(seen, _DUPLICATE_BY_MOBILE) < _first(seen, r"^INSERT INTO patient ")
    assert _advisory_locks(db) == 1
    # Another mobile is another lock; the same mobile again (confirmed as new) is the same lock.
    _ok(
        _register(
            client,
            admin,
            _body(
                gender,
                doctor,
                full_name="Invented Other Name",
                mobile="9000023202",
                date_of_birth="1970-02-02",
            ),
        )
    )
    assert _advisory_locks(db) == 2
    again = _body(gender, doctor, full_name="Invented Third Name", mobile="+91 90000 23201", confirm_new=True)
    _ok(_register(client, admin, again))
    assert _advisory_locks(db) == 2


def test_an_edit_takes_the_mobile_lock_only_when_the_mobile_changes(client, engine, db, world, admin, gender):
    p = _patient(
        db, world.branches[0], "ZQX0033", "Invented Edit Lock", "+919000023301",
        gender_id=gender.id, date_of_birth=date(1990, 1, 1),
    )  # fmt: skip
    r = client.patch(f"{PATIENTS}/{p.id}", json={"version": 1, "mobile": "9000023301"}, headers=admin)
    assert r.status_code == 200, r.text
    assert _advisory_locks(db) == 0
    with _statements(engine) as seen:
        r = client.patch(
            f"{PATIENTS}/{p.id}", json={"version": r.json()["version"], "mobile": "9000023302"}, headers=admin
        )
    assert r.status_code == 200, r.text
    assert _first(seen, r"pg_advisory_xact_lock") < _first(seen, _DUPLICATE_BY_MOBILE)
    assert _advisory_locks(db) == 1


def test_a_database_refusal_other_than_a_clash_answers_422_with_no_field(db, world, doctor):
    """A check the database refuses (here a negative charge) answers 422 ``invalid_value`` whose field
    is null, the error shape's "no field", never an empty string (Verify R3; review #46 F5)."""
    from app.core.errors import AppError, Conflict

    p = _patient(db, world.branches[0], "ZQX0034", "Invented Check Person", "+919000023401")
    db.add(
        Visit(
            organisation_id=p.organisation_id, branch_id=p.branch_id, patient_id=p.id,
            visit_number="ZQ-34", visited_at=datetime.now(UTC), doctor_id=doctor.id,
            consultation_fee_due=Decimal("-1.00"),
        )
    )  # fmt: skip
    with pytest.raises(AppError) as caught:
        service._flush(db, Conflict("clash", code="visit_number_in_use"))
    assert (caught.value.status_code, caught.value.code) == (422, "invalid_value")
    assert caught.value.field is None
