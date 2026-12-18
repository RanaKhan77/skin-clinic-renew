"""Editing patient details with the version and the audit (F-06-T2; task #46 AC4, AC6; PRD #44 req. 4,
6, 12; AC-REG-04; REQ-REG-006, BR-REG-007; tech spec #44 §Architecture edit; inv#3, inv#6, inv#11).

End to end through the API. Every name, number and mobile is invented (inv#8).
"""

from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.modules.access.models import AppUser
from app.modules.masters.models.lists import Gender
from app.modules.org.models import Branch
from app.modules.patients.models import Patient
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"
PATIENTS = f"{API}/patients"
ACTIVITY = f"{API}/admin/activity"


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


_USER_SEEDS = iter(range(240, 299))


def _user(db: Session, world: SyntheticWorld, role_code: str, branch: Branch, name: str) -> AppUser:
    return Synthetic(db, seed=next(_USER_SEEDS)).user(
        world.organisation, name, PASSWORD, roles=[world.roles[role_code]], branches=[branch]
    )


@pytest.fixture
def made(db, world):
    return Synthetic(db, seed=1).masters(world)


@pytest.fixture
def gender(db, world, made) -> Gender:
    return db.get(Gender, made["genders"][0]["id"])


@pytest.fixture
def admin(client, world) -> dict[str, str]:
    return sign_in(client, world.users["admin"].username)


@pytest.fixture
def person(db, world, gender) -> Patient:
    return _patient(
        db, world.branches[0], "ZQE0001", "Invented Edit Person", "+919000030001",
        gender_id=gender.id, date_of_birth=date(1988, 3, 3),
    )  # fmt: skip


def _patch(client, headers, patient: Patient | int, body: dict[str, Any]):
    pid = patient if isinstance(patient, int) else patient.id
    return client.patch(f"{PATIENTS}/{pid}", json=body, headers=headers)


def test_an_edited_mobile_shows_old_and_new_in_the_activity_history(client, db, world, admin, person):
    """AC-REG-04."""
    r = _patch(client, admin, person, {"version": person.version, "mobile": "90000 30002"})
    assert r.status_code == 200, r.text
    assert r.json()["mobile"] == "+919000030002"
    assert r.json()["version"] == 2
    found = client.get(ACTIVITY, params={"table": "patient", "record_id": str(person.id)}, headers=admin)
    assert found.status_code == 200, found.text
    changes = [i for i in found.json()["items"] if i["action"] == "update"]
    assert changes, found.json()
    assert changes[0]["before"]["mobile"] == "+919000030001"
    assert changes[0]["after"]["mobile"] == "+919000030002"
    assert changes[0]["table_label"] == "Patient"


def test_a_stale_version_answers_409_and_changes_nothing(client, db, world, admin, person):
    assert _patch(client, admin, person, {"version": 1, "full_name": "Invented Edit Once"}).status_code == 200
    r = _patch(client, admin, person, {"version": 1, "full_name": "Invented Edit Twice"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_record", r.text
    db.refresh(person)
    assert person.full_name == "Invented Edit Once"
    r = _patch(client, admin, person, {"full_name": "Invented Edit Twice"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "version_required", r.text


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"full_name": "  "}, "full_name"),
        ({"full_name": None}, "full_name"),
        ({"mobile": None}, "mobile"),
        ({"gender_id": None}, "gender_id"),
        ({"date_of_birth": None}, "date_of_birth"),
    ],
)
def test_a_required_field_cannot_be_emptied(client, db, world, admin, person, change, field):
    r = _patch(client, admin, person, {"version": person.version, **change})
    assert r.status_code == 422, r.text
    assert (r.json()["error"]["code"], r.json()["error"]["field"]) == ("required", field)
    db.refresh(person)
    assert person.version == 1


def test_an_age_replaces_the_date_of_birth_as_an_estimate(client, db, world, admin, person):
    r = _patch(client, admin, person, {"version": person.version, "date_of_birth": None, "age": 50})
    assert r.status_code == 200, r.text
    today = datetime.now(ZoneInfo(world.branches[0].time_zone)).date()
    assert r.json()["date_of_birth"] == today.replace(year=today.year - 50).isoformat()
    assert r.json()["dob_is_estimated"] is True
    r = _patch(client, admin, person, {"version": r.json()["version"], "date_of_birth": "1980-02-02"})
    assert r.status_code == 200 and r.json()["dob_is_estimated"] is False, r.text


def test_a_changed_mobile_of_another_patient_needs_confirmation(client, db, world, admin, person):
    other = _patient(db, world.branches[0], "ZQE0002", "Invented Other Edit", "+919000030003")
    r = _patch(client, admin, person, {"version": person.version, "mobile": "9000030003"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "possible_duplicates", r.text
    assert [i["id"] for i in r.json()["error"]["details"]["items"]] == [other.id]
    db.refresh(person)
    assert person.mobile == "+919000030001"
    r = _patch(
        client, admin, person, {"version": person.version, "mobile": "9000030003", "confirm_new": True}
    )
    assert r.status_code == 200 and r.json()["mobile"] == "+919000030003", r.text


def test_an_unchanged_shared_mobile_does_not_block_other_edits(client, db, world, admin, person):
    _patient(db, world.branches[0], "ZQE0003", "Invented Shared Mobile", "+919000030001")
    r = _patch(
        client, admin, person, {"version": person.version, "mobile": "+919000030001", "notes": "Invented"}
    )
    assert r.status_code == 200, r.text


def test_a_closed_patient_cannot_be_edited(client, db, world, admin, person):
    closed = _patient(
        db, world.branches[0], "ZQE0004", "Invented Closed Edit", "+919000030004",
        closed_into_id=person.id, closed_at=datetime.now(UTC), closed_reason="Invented duplicate",
        closed_by=world.users["admin"].id,
    )  # fmt: skip
    r = _patch(client, admin, closed, {"version": closed.version, "full_name": "Invented Changed"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "patient_closed", r.text
    db.refresh(closed)
    assert closed.full_name == "Invented Closed Edit"


def test_the_patient_number_and_unknown_fields_cannot_be_edited(client, db, world, admin, person):
    r = _patch(client, admin, person, {"version": person.version, "patient_number": "ZQE9999"})
    assert r.status_code == 422, r.text
    db.refresh(person)
    assert person.patient_number == "ZQE0001"


def test_control_characters_are_refused_in_an_edit(client, db, world, admin, person):
    r = _patch(client, admin, person, {"version": person.version, "referred_by": "Invented\x1bEscape"})
    assert r.status_code == 422 and r.json()["error"]["field"] == "referred_by"
    assert "Escape" not in r.text


def test_edits_need_patients_manage_and_another_scope_answers_404(client, db, world, other_world, person):
    a1, a2 = world.branches
    doc = sign_in(client, _user(db, world, "doctor", a1, "orga.doctor.edit").username)
    there = sign_in(client, _user(db, world, "reception", a2, "orga.reception.edit").username)
    here = sign_in(client, _user(db, world, "reception", a1, "orga.reception.here").username)
    foreign = sign_in(client, other_world.users["admin"].username)
    body = {"version": person.version, "full_name": "Invented Intruder"}
    assert _patch(client, doc, person, body).status_code == 403
    assert _patch(client, there, person, body).status_code == 404
    assert _patch(client, foreign, person, body).status_code == 404
    db.refresh(person)
    assert (person.full_name, person.version) == ("Invented Edit Person", 1)
    assert _patch(client, here, person, {"version": 1, "full_name": "Invented Desk Edit"}).status_code == 200


def test_an_edit_returns_the_details(client, db, world, admin, person, made):
    country_id = made["countries"][0]["id"]
    body = {"version": person.version, "email": "edit.invented@example.org", "country_id": country_id}
    r = _patch(client, admin, person, body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["email"] == "edit.invented@example.org"
    assert data["country_id"] == made["countries"][0]["id"]
    assert data["country"] == "Invented Country"
    assert data["patient_number"] == "ZQE0001"
    stored = db.scalar(select(Patient).where(Patient.id == person.id))
    assert stored.email == "edit.invented@example.org"
