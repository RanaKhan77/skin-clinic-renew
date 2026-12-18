"""Closing a duplicate patient into the kept one, and reopening it (F-06-T3; task #47 AC1, AC2; PRD #44
req. 10, 12; REQ-REG-009; tech spec #44 §Architecture "Close a duplicate", §Contracts settings and
routes; review #45 F2; inv#3, inv#5, inv#6, inv#11).

End to end through the API. Every name, number and mobile is invented (inv#8).
"""

import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.modules.access.models import AppUser
from app.modules.audit.activity import TYPES
from app.modules.audit.models import AuditLog
from app.modules.masters.models.doctors import Doctor
from app.modules.org.models import Branch
from app.modules.patients.models import Patient, Visit
from app.modules.settings.catalogue import CATALOGUE
from tests.conftest import PASSWORD, sign_in

API = "/api/v1"
PATIENTS = f"{API}/patients"
SEARCH = f"{PATIENTS}/search"
DUPLICATES = f"{PATIENTS}/duplicates"
SWITCH = "registration.close_duplicates"
CLOSED_EVENT = "patient_closed_as_duplicate"
REOPENED_EVENT = "patient_reopened"


# --- Helpers -------------------------------------------------------------------------------------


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


def _visit(db: Session, patient: Patient, doctor: Doctor, number: str) -> Visit:
    row = Visit(
        organisation_id=patient.organisation_id,
        branch_id=patient.branch_id,
        patient_id=patient.id,
        visit_number=number,
        visited_at=datetime.now(UTC),
        doctor_id=doctor.id,
    )
    db.add(row)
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


_USER_SEEDS = iter(range(340, 399))


def _user(db: Session, world: SyntheticWorld, role_code: str, branch: Branch, name: str) -> AppUser:
    return Synthetic(db, seed=next(_USER_SEEDS)).user(
        world.organisation, name, PASSWORD, roles=[world.roles[role_code]], branches=[branch]
    )


def _close(client, headers, patient: Patient | int, kept: Patient | int | None, reason="Invented duplicate",
           version: int | None = 1, **extra):  # fmt: skip
    pid = patient if isinstance(patient, int) else patient.id
    body: dict = {"reason": reason, "version": version, **extra}
    if kept is not None:
        body["kept_patient_id"] = kept if isinstance(kept, int) else kept.id
    return client.post(f"{PATIENTS}/{pid}/close", json=body, headers=headers)


def _reopen(client, headers, patient: Patient | int, version: int | None):
    pid = patient if isinstance(patient, int) else patient.id
    return client.post(f"{PATIENTS}/{pid}/reopen", json={"version": version}, headers=headers)


def _error(r) -> str:
    return r.json()["error"]["code"]


def _search(client, headers, q: str = "", **body) -> list[int]:
    r = client.post(SEARCH, json={"q": q, **body}, headers=headers)
    assert r.status_code == 200, r.text
    return [row["id"] for row in r.json()["items"]]


def _events(db: Session, action: str, patient: Patient) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.action == action,
                AuditLog.table_name == "patient",
                AuditLog.record_id == str(patient.id),
            )
        )
    )


@pytest.fixture
def made(db, world):
    return Synthetic(db, seed=1).masters(world)


@pytest.fixture
def doctor(db, world, made) -> Doctor:
    return db.get(Doctor, made["doctors"][0]["id"])


@pytest.fixture
def admin(client, world) -> dict[str, str]:
    return sign_in(client, world.users["admin"].username)


@pytest.fixture
def kept(db, world) -> Patient:
    return _patient(
        db,
        world.branches[0],
        "ZQC0001",
        "Invented Kept Person",
        "+919000040001",
        date_of_birth=date(1990, 5, 5),
    )


@pytest.fixture
def duplicate(db, world) -> Patient:
    return _patient(
        db, world.branches[0], "ZQC0002", "Invented Kept Persson", "+919000040002",
        date_of_birth=date(1990, 5, 5),
    )  # fmt: skip


# --- The switch and the declarations (AC2) --------------------------------------------------------


def test_the_close_duplicates_switch_is_catalogued():
    assert SWITCH in CATALOGUE
    defn = CATALOGUE[SWITCH]
    assert (defn.scope, defn.type, defn.default, defn.area, defn.stage) == (
        "organisation", "bool", True, "registration", "built"
    )  # fmt: skip


def test_the_close_and_reopen_events_have_activity_labels():
    assert CLOSED_EVENT in TYPES and REOPENED_EVENT in TYPES
    assert TYPES[CLOSED_EVENT].label == "Patient closed as a duplicate"
    assert TYPES[REOPENED_EVENT].label == "Patient reopened"


def test_registration_options_report_the_switch(client, db, world, admin, made, set_setting):
    r = client.get(f"{API}/reception/options", headers=admin)
    assert r.status_code == 200 and r.json().get("close_duplicates") is True, r.text
    set_setting(SWITCH, False, organisation_id=world.organisation.id)
    assert client.get(f"{API}/reception/options", headers=admin).json().get("close_duplicates") is False


# --- Close (AC1) ----------------------------------------------------------------------------------


def test_close_links_the_duplicate_to_the_kept_patient_and_records_who_and_why(
    client, db, world, admin, kept, duplicate
):
    r = _close(client, admin, duplicate, kept, reason="  Invented: registered twice  ")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["closed_into"]["id"] == kept.id
    assert body["closed_into"]["patient_number"] == "ZQC0001"
    assert body["closed_reason"] == "Invented: registered twice"
    assert body["closed_at"] is not None
    assert body["closed_by"] == world.users["admin"].id
    assert body["version"] == 2
    db.refresh(duplicate)
    assert duplicate.closed_into_id == kept.id
    assert duplicate.closed_by == world.users["admin"].id
    assert duplicate.closed_reason == "Invented: registered twice"
    assert duplicate.closed_at is not None
    assert duplicate.is_active is True  # nothing deleted or deactivated (inv#5)


def test_a_closed_patient_stays_readable_and_the_kept_one_lists_it(client, db, world, admin, kept, duplicate):
    assert _close(client, admin, duplicate, kept).status_code == 200
    r = client.get(f"{PATIENTS}/{duplicate.id}", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["closed_into"]["id"] == kept.id
    r = client.get(f"{PATIENTS}/{kept.id}", headers=admin)
    assert [c["id"] for c in r.json()["closed_records"]] == [duplicate.id]


def test_a_closed_patient_leaves_search_duplicates_and_the_default_list(
    client, db, world, admin, kept, duplicate
):
    for q in ("persson", "9000040002", "ZQC0002", ""):
        assert duplicate.id in _search(client, admin, q), q
    assert _close(client, admin, duplicate, kept).status_code == 200
    for q in ("persson", "9000040002", "ZQC0002", ""):
        assert duplicate.id not in _search(client, admin, q), q
    assert kept.id in _search(client, admin, "")
    r = client.post(DUPLICATES, json={"mobile": "9000040002"}, headers=admin)
    assert r.status_code == 200 and r.json()["items"] == [], r.text
    r = client.post(
        DUPLICATES, json={"full_name": "Invented Kept Persson", "date_of_birth": "1990-05-05"}, headers=admin
    )
    assert [i["id"] for i in r.json()["items"]] == [kept.id]
    # The closed filter shows it, with its link.
    r = client.post(SEARCH, json={"q": "", "filter": "closed"}, headers=admin)
    assert [i["id"] for i in r.json()["items"]] == [duplicate.id]
    assert r.json()["items"][0]["closed_into"]["id"] == kept.id


def test_visits_stay_on_the_closed_record_and_nothing_moves(
    client, db, world, admin, kept, duplicate, doctor
):
    visit = _visit(db, duplicate, doctor, "ZQC-V1")
    assert _close(client, admin, duplicate, kept).status_code == 200
    db.refresh(visit)
    assert visit.patient_id == duplicate.id
    r = client.get(f"{PATIENTS}/{duplicate.id}/visits", headers=admin)
    assert [v["id"] for v in r.json()["items"]] == [visit.id]
    assert client.get(f"{API}/visits/{visit.id}/slip", headers=admin).status_code == 200
    assert client.get(f"{PATIENTS}/{kept.id}/visits", headers=admin).json()["items"] == []


def test_a_closed_patient_refuses_new_visits_and_edits(client, db, world, admin, kept, duplicate, doctor):
    assert _close(client, admin, duplicate, kept).status_code == 200
    r = client.post(
        f"{PATIENTS}/{duplicate.id}/visits",
        json={"doctor_id": doctor.id},
        headers={**admin, "Idempotency-Key": uuid.uuid4().hex},
    )
    assert r.status_code == 409 and _error(r) == "patient_closed", r.text
    r = client.patch(
        f"{PATIENTS}/{duplicate.id}", json={"version": 2, "full_name": "Invented X"}, headers=admin
    )
    assert r.status_code == 409 and _error(r) == "patient_closed", r.text
    assert db.scalar(select(Visit.id).where(Visit.patient_id == duplicate.id)) is None


def test_a_closed_patient_cannot_be_closed_again(client, db, world, admin, kept, duplicate):
    other = _patient(db, world.branches[0], "ZQC0003", "Invented Third", "+919000040003")
    assert _close(client, admin, duplicate, kept).status_code == 200
    r = _close(client, admin, duplicate, other, version=2)
    assert r.status_code == 409 and _error(r) == "patient_closed", r.text
    db.refresh(duplicate)
    assert duplicate.closed_into_id == kept.id


def test_a_chain_of_closed_records_is_refused(client, db, world, admin, kept, duplicate):
    third = _patient(db, world.branches[0], "ZQC0003", "Invented Third", "+919000040003")
    assert _close(client, admin, duplicate, kept).status_code == 200
    # Into a closed patient: refused.
    r = _close(client, admin, third, duplicate)
    assert r.status_code == 409 and _error(r) == "kept_patient_closed", r.text
    # A patient that has records closed into it: refused.
    r = _close(client, admin, kept, third)
    assert r.status_code == 409 and _error(r) == "patient_has_duplicates", r.text
    db.refresh(third)
    db.refresh(kept)
    assert third.closed_into_id is None and kept.closed_into_id is None


def test_the_kept_patient_must_be_another_open_active_visible_clinic_patient(
    client, db, world, admin, kept, duplicate
):
    a1, a2 = world.branches
    inactive = _patient(db, a1, "ZQC0010", "Invented Inactive", "+919000040010", is_active=False)
    camp = _patient(db, _outside_branch(db, world), "ZQC0011", "Invented Camp", "+919000040011")
    elsewhere = _patient(db, a2, "ZQC0012", "Invented Elsewhere", "+919000040012")
    r = _close(client, admin, duplicate, duplicate)
    assert r.status_code == 409 and _error(r) == "same_patient", r.text
    r = _close(client, admin, duplicate, inactive)
    assert r.status_code == 409 and _error(r) == "kept_patient_inactive", r.text
    for target in (camp.id, 2**62, -1):
        r = _close(client, admin, duplicate, target)
        assert r.status_code == 409 and _error(r) == "kept_patient_not_found", (target, r.text)
        assert "Invented Camp" not in r.text
    # A user of the first branch only cannot keep a patient of the second.
    first = sign_in(client, _user(db, world, "admin", a1, "orga.admin.first").username)
    r = _close(client, first, duplicate, elsewhere)
    assert r.status_code == 409 and _error(r) == "kept_patient_not_found", r.text
    assert "Invented Elsewhere" not in r.text
    db.refresh(duplicate)
    assert duplicate.closed_into_id is None and duplicate.version == 1


def test_an_outside_location_patient_cannot_be_closed(client, db, world, admin, kept):
    camp = _patient(db, _outside_branch(db, world), "ZQC0013", "Invented Camp Two", "+919000040013")
    r = _close(client, admin, camp, kept)
    assert r.status_code == 404, r.text
    db.refresh(camp)
    assert camp.closed_into_id is None


@pytest.mark.parametrize(
    ("body", "field", "code"),
    [
        ({"reason": None}, "reason", "required"),
        ({"reason": "   "}, "reason", "required"),
        ({"kept_patient_id": None}, "kept_patient_id", "required"),
        ({"version": None}, "version", "version_required"),
    ],
)
def test_the_kept_patient_the_reason_and_the_version_are_required(
    client, db, world, admin, kept, duplicate, body, field, code
):
    full = {"kept_patient_id": kept.id, "reason": "Invented duplicate", "version": 1, **body}
    r = client.post(f"{PATIENTS}/{duplicate.id}/close", json=full, headers=admin)
    assert r.status_code == 422, r.text
    assert (_error(r), r.json()["error"]["field"]) == (code, field)
    db.refresh(duplicate)
    assert duplicate.closed_into_id is None


def test_a_stale_version_is_refused(client, db, world, admin, kept, duplicate):
    duplicate.notes = "Invented change"
    db.flush()  # version 2 now
    r = _close(client, admin, duplicate, kept, version=1)
    assert r.status_code == 409 and _error(r) == "stale_record", r.text


def test_the_reason_refuses_control_characters_and_long_text(client, db, world, admin, kept, duplicate):
    r = _close(client, admin, duplicate, kept, reason="Invented\x1bSecret")
    assert r.status_code == 422 and r.json()["error"]["field"] == "reason", r.text
    assert "Secret" not in r.text
    r = _close(client, admin, duplicate, kept, reason="x" * 201)
    assert r.status_code == 422 and r.json()["error"]["field"] == "reason", r.text
    r = _close(client, admin, duplicate, kept, extra_field=1)
    assert r.status_code == 422, r.text


# --- Reopen (AC1) ---------------------------------------------------------------------------------


def test_reopen_clears_the_close_and_the_patient_is_back(client, db, world, admin, kept, duplicate, doctor):
    assert _close(client, admin, duplicate, kept).status_code == 200
    r = _reopen(client, admin, duplicate, 2)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["closed_into"] is None and body["closed_at"] is None and body["closed_reason"] is None
    assert body["closed_by"] is None
    assert body["version"] == 3
    db.refresh(duplicate)
    assert (duplicate.closed_into_id, duplicate.closed_at, duplicate.closed_by, duplicate.closed_reason) == (
        None, None, None, None
    )  # fmt: skip
    assert duplicate.id in _search(client, admin, "persson")
    r = client.post(
        f"{PATIENTS}/{duplicate.id}/visits",
        json={"doctor_id": doctor.id},
        headers={**admin, "Idempotency-Key": uuid.uuid4().hex},
    )
    assert r.status_code == 201, r.text


def test_reopen_of_an_open_patient_or_a_stale_copy_is_refused(client, db, world, admin, kept, duplicate):
    r = _reopen(client, admin, duplicate, 1)
    assert r.status_code == 409 and _error(r) == "patient_not_closed", r.text
    assert _close(client, admin, duplicate, kept).status_code == 200
    r = _reopen(client, admin, duplicate, 1)
    assert r.status_code == 409 and _error(r) == "stale_record", r.text
    r = _reopen(client, admin, duplicate, None)
    assert r.status_code == 422 and _error(r) == "version_required", r.text


# --- Audit events (AC2; inv#6) --------------------------------------------------------------------


def test_close_and_reopen_write_their_audit_events(client, db, world, admin, kept, duplicate):
    assert _close(client, admin, duplicate, kept, reason="Invented registered twice").status_code == 200
    closed = _events(db, CLOSED_EVENT, duplicate)
    assert len(closed) == 1
    assert closed[0].user_id == world.users["admin"].id
    assert closed[0].organisation_id == world.organisation.id
    assert closed[0].after == {"kept_patient_id": kept.id}
    assert "Invented" not in str(closed[0].after) and "Invented" not in (closed[0].description or "")
    # The row change itself is audited with before and after values.
    changes = db.scalars(
        select(AuditLog).where(
            AuditLog.action == "update",
            AuditLog.table_name == "patient",
            AuditLog.record_id == str(duplicate.id),
        )
    ).all()
    assert any(c.after and c.after.get("closed_into_id") == kept.id for c in changes)

    assert _reopen(client, admin, duplicate, 2).status_code == 200
    reopened = _events(db, REOPENED_EVENT, duplicate)
    assert len(reopened) == 1
    assert reopened[0].after == {"closed_into_id": kept.id}
    r = client.get(
        f"{API}/admin/activity",
        params={"table": "patient", "record_id": str(duplicate.id)},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    labels = {i["action"]: i.get("type_label") for i in r.json()["items"]}
    assert CLOSED_EVENT in labels and REOPENED_EVENT in labels


def test_a_refused_close_writes_no_event(client, db, world, admin, kept, duplicate):
    assert _close(client, admin, duplicate, duplicate).status_code == 409
    assert _events(db, CLOSED_EVENT, duplicate) == []


# --- The switch and the permission (AC2) ----------------------------------------------------------


def test_the_switch_off_refuses_close_but_not_reopen(client, db, world, admin, kept, duplicate, set_setting):
    third = _patient(db, world.branches[0], "ZQC0003", "Invented Third", "+919000040003")
    assert _close(client, admin, third, kept).status_code == 200
    set_setting(SWITCH, False, organisation_id=world.organisation.id)
    r = _close(client, admin, duplicate, kept)
    assert r.status_code == 409 and _error(r) == "close_duplicates_disabled", r.text
    db.refresh(duplicate)
    assert duplicate.closed_into_id is None
    assert _events(db, CLOSED_EVENT, duplicate) == []
    # A record closed earlier can still be reversed.
    assert _reopen(client, admin, third, 2).status_code == 200


@pytest.mark.parametrize("switch", [True, False], ids=["switch-on", "switch-off"])
def test_an_id_the_user_cannot_see_answers_404_whether_the_switch_is_on_or_off(
    client, db, world, other_world, kept, duplicate, set_setting, switch
):
    """Visibility is checked before the switch: another organisation's or branch's patient, and an id
    that does not exist, answer 404 in every state of the switch (Verify R4; review #47 F4; AC3)."""
    second = Synthetic(db, seed=399).user(
        world.organisation, "orga.admin.second", PASSWORD, roles=[world.roles["admin"]],
        branches=[world.branches[1]],
    )  # fmt: skip
    for organisation in (world.organisation, other_world.organisation):
        set_setting(SWITCH, switch, organisation_id=organisation.id)
    for headers in (sign_in(client, other_world.users["admin"].username), sign_in(client, second.username)):
        for target in (duplicate.id, 999_999_999):
            r = _close(client, headers, target, kept)
            assert r.status_code == 404 and _error(r) == "not_found", r.text
    db.refresh(duplicate)
    assert duplicate.closed_into_id is None
    assert _events(db, CLOSED_EVENT, duplicate) == []


def test_only_patients_close_duplicate_may_close_or_reopen(client, db, world, kept, duplicate):
    a1 = world.branches[0]
    closed = _patient(
        db, a1, "ZQC0020", "Invented Already Closed", "+919000040020",
        closed_into_id=kept.id, closed_at=datetime.now(UTC), closed_by=world.users["admin"].id,
        closed_reason="Invented duplicate",
    )  # fmt: skip
    reception = sign_in(client, _user(db, world, "reception", a1, "orga.reception.close").username)
    doctor = sign_in(client, _user(db, world, "doctor", a1, "orga.doctor.close").username)
    desk = sign_in(client, world.users[f"desk_{a1.code}"].username)
    for headers in (reception, doctor, desk):
        r = _close(client, headers, duplicate, kept)
        assert r.status_code == 403 and _error(r) == "forbidden", r.text
        r = _reopen(client, headers, closed, 1)
        assert r.status_code == 403 and _error(r) == "forbidden", r.text
    db.refresh(duplicate)
    db.refresh(closed)
    assert duplicate.closed_into_id is None and closed.closed_into_id == kept.id
    # A role holding only the close permission may close and reopen.
    gen = Synthetic(db, seed=398)
    role = gen.role(world.organisation, "duplicate_closer", ["patients.close_duplicate"])
    closer = gen.user(world.organisation, "orga.closer", PASSWORD, roles=[role], branches=[a1])
    headers = sign_in(client, closer.username)
    assert _close(client, headers, duplicate, kept).status_code == 200
    assert _reopen(client, headers, closed, 1).status_code == 200


# --- The database keeps who closed it and why (review #45 F2) -------------------------------------


@pytest.mark.parametrize("missing", ["closed_by", "closed_reason", "closed_at"])
def test_the_database_refuses_a_close_without_who_when_or_why(db, world, kept, missing):
    values = {
        "closed_into_id": kept.id,
        "closed_at": datetime.now(UTC),
        "closed_by": world.users["admin"].id,
        "closed_reason": "Invented duplicate",
    }
    values[missing] = None
    with pytest.raises(IntegrityError), db.begin_nested():
        _patient(db, world.branches[0], "ZQC0030", "Invented Half Closed", "+919000040030", **values)


def test_the_database_refuses_close_columns_without_the_kept_patient(db, world):
    with pytest.raises(IntegrityError), db.begin_nested():
        _patient(
            db, world.branches[0], "ZQC0031", "Invented Half Open", "+919000040031",
            closed_by=world.users["admin"].id, closed_reason="Invented", closed_at=datetime.now(UTC),
        )  # fmt: skip
