"""Doctors with branches and weekly timings; treatments with effective-dated rates (F-04-T3; Master PRD
F-04-T01, F-04-T02; PRD #25 req. 2, 3, 11; tech spec #25 §Architecture (doctor, treatment),
§Contracts (migration 3), §Testing T3, Open architecture decision 4).

AC1 a doctor with every field, photo and signature; the user link unique and of the organisation.
AC2 doctor branches within the actor's branches; overlapping timings and a break outside the timing
refused; a branch-limited administrator cannot read or write another branch's timings (404).
AC3 a treatment takes its category's defaults; ``rate_on`` gives the earlier rate for earlier dates
and the new one from its date; saved values never change when a later rate is added; a rate already
in force cannot be withdrawn. AC4 required details replaced as a set with ``version``. AC5 writes
without permission, another organisation's ids and references and a stale version refused; the
migration round trip.

All names, codes and numbers are invented.
"""

import io
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from PIL import Image
from sqlalchemy import inspect

from app.devdata.synthetic import Synthetic
from app.modules.org.models import Department
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin/masters"
T3_TABLES = (
    "doctor",
    "doctor_branch",
    "doctor_schedule",
    "treatment_category",
    "procedure_master",
    "procedure_rate",
    "procedure_requirement",
)
T2_HEAD = "750b07c3d450"


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _create(client, headers, master, body):
    return client.post(f"{API}/{master}", headers={**headers, **_key()}, json=body)


def _made(client, headers, master, body) -> dict:
    r = _create(client, headers, master, body)
    assert r.status_code == 201, (master, r.text)
    return r.json()


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (32, 24), (120, 140, 160)).save(out, format="JPEG")
    return out.getvalue()


def _upload(client, headers, category: str) -> int:
    r = client.post(
        "/api/v1/files",
        headers=headers,
        data={"category": category},
        files={"file": ("invented.jpg", _jpeg(), "image/jpeg")},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _department(db, branch, code="IDRM", name="Invented Dermatology") -> Department:
    dept = Department(organisation_id=branch.organisation_id, branch_id=branch.id, code=code, name=name)
    db.add(dept)
    db.flush()
    return dept


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _role_user(db, world, role_code, username, seed, branches=None):
    return Synthetic(db, seed=seed).user(
        world.organisation,
        username,
        PASSWORD,
        roles=[world.roles[role_code]],
        branches=branches or world.branches,
    )


@pytest.fixture
def branch_admin(client, db, world):
    """An administrator of the masters limited to the first branch."""
    gen = Synthetic(db, seed=81)
    role = gen.role(world.organisation, "branch_masters_admin", ["masters.view", "masters.manage"])
    user = gen.user(
        world.organisation, "orga.mastersbranch", PASSWORD, roles=[role], branches=[world.branches[0]]
    )
    return sign_in(client, user.username)


def _doctor(client, headers, name="Dr Invented One", **extra) -> dict:
    return _made(client, headers, "doctors", {"name": name, **extra})


def _today(db, world) -> date:
    from app.modules.masters.billing import local_today

    return local_today(db, world.organisation.id)


# --- AC5: schema ---------------------------------------------------------------------------------


def test_migration_creates_the_t3_tables_and_the_user_link_key(engine):
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    for table in T3_TABLES:
        assert table in tables, table
        cols = {c["name"] for c in insp.get_columns(table)}
        assert {
            "id",
            "organisation_id",
            "is_active",
            "version",
            "created_by",
            "legacy_source",
            "legacy_id",
        } <= cols
        assert f"uq_{table}_legacy" in {ix["name"] for ix in insp.get_indexes(table)}, table
    for table in ("doctor_branch", "doctor_schedule"):
        assert "branch_id" in {c["name"] for c in insp.get_columns(table)}, table
    cols = {c["name"]: c for c in insp.get_columns("doctor")}
    assert str(cols["consultation_fee"]["type"]) == "NUMERIC(12, 2)"
    assert str(cols["consultation_commission_pct"]["type"]) == "NUMERIC(7, 3)"
    cols = {c["name"]: c for c in insp.get_columns("procedure_rate")}
    assert str(cols["amount"]["type"]) == "NUMERIC(12, 2)" and cols["amount"]["nullable"] is False
    assert cols["effective_from"]["nullable"] is False
    fks = {(fk["constrained_columns"][0], fk["referred_table"]) for fk in insp.get_foreign_keys("app_user")}
    assert ("doctor_id", "doctor") in fks
    assert "uq_app_user_doctor_id" in {ix["name"] for ix in insp.get_indexes("app_user")}


def test_t3_migration_round_trips(engine):
    """Downgrade to T2's revision removes exactly the T3 tables and the app_user.doctor_id key;
    upgrade restores them."""
    from alembic.config import Config

    from alembic import command
    from app.core.db import _normalise
    from tests.conftest import BACKEND, TEST_URI

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    try:
        command.downgrade(cfg, T2_HEAD)
        insp = inspect(engine)
        down = set(insp.get_table_names())
        user_fks = {fk["referred_table"] for fk in insp.get_foreign_keys("app_user")}
        user_cols = {c["name"] for c in insp.get_columns("app_user")}
    finally:
        command.upgrade(cfg, "head")
    assert not down & set(T3_TABLES)
    assert {"medicine", "supplier", "app_user"} <= down
    assert "doctor" not in user_fks and "doctor_id" in user_cols
    assert set(T3_TABLES) <= set(inspect(engine).get_table_names())


def test_catalogue_declares_doctors_and_treatments_soundly():
    from app.modules.masters.catalogue import MASTERS, check_catalogue

    assert {"doctors", "treatment-categories", "treatments"} <= set(MASTERS)
    for key, table in (
        ("doctors", "doctor"),
        ("treatment-categories", "treatment_category"),
        ("treatments", "procedure_master"),
    ):
        assert MASTERS[key].model.__tablename__ == table
    assert check_catalogue(MASTERS.values()) == []


def test_the_two_doctor_file_categories_are_private_images():
    from app.modules.files.models import FILE_CATEGORIES
    from app.modules.files.service import ALLOWED, CLINICAL, IMAGE_TYPES

    for category in ("doctor_photo", "doctor_signature"):
        assert category in FILE_CATEGORIES
        assert ALLOWED[category] == IMAGE_TYPES
        assert category not in CLINICAL


# --- AC1: doctor with every field, photo, signature and the user link -----------------------------


def _full_doctor(db, client, admin, world) -> dict:
    dept = _department(db, world.branches[0])
    return {
        "name": "Dr Invented Full",
        "designation": "Consultant (invented)",
        "department_id": dept.id,
        "consultation_fee": "750.50",
        "free_consultation_days": 7,
        "registration_fee": "200.00",
        "registration_validity_days": 365,
        "consultation_commission_pct": "12.500",
        "procedure_commission_pct": "7.250",
        "registration_number": "INV-REG-0001",
        "qualification": "MBBS, MD (invented)",
        "photo_file_id": _upload(client, admin, "doctor_photo"),
        "signature_file_id": _upload(client, admin, "doctor_signature"),
        "slot_minutes": 20,
    }


def test_a_doctor_is_saved_with_every_field_photo_and_signature(client, admin, db, world, storage):
    from app.modules.masters.catalogue import MASTERS

    body = _full_doctor(db, client, admin, world)
    assert set(body) == {f.name for f in MASTERS["doctors"].fields}
    row = _made(client, admin, "doctors", body)
    shown = client.get(f"{API}/doctors/{row['id']}", headers=admin)
    assert shown.status_code == 200, shown.text
    for values in (row["values"], shown.json()["values"]):
        assert values == body
    assert shown.json()["refs"]["department_id"]["name"] == "Invented Dermatology"


def test_doctor_files_must_be_of_their_own_category(client, admin, storage):
    clinical = _upload(client, admin, "clinical_photo")
    photo = _upload(client, admin, "doctor_photo")
    for field, file_id in (("photo_file_id", clinical), ("signature_file_id", photo)):
        r = _create(client, admin, "doctors", {"name": f"Dr Invented {field}", field: file_id})
        assert r.status_code == 422, r.text
        assert r.json()["error"] == {**r.json()["error"], "field": field, "code": "invalid_file"}


def test_doctor_values_are_checked(client, admin):
    for field, value in (
        ("consultation_fee", "-1"),
        ("consultation_fee", "1.005"),
        ("consultation_commission_pct", "100.5"),
        ("free_consultation_days", -1),
        ("slot_minutes", 0),
    ):
        r = _create(client, admin, "doctors", {"name": f"Dr Invented {field}", field: value})
        assert r.status_code == 422, (field, value, r.text)
        assert r.json()["error"]["field"] == field
    _doctor(client, admin, "Dr Invented Same")
    r = _create(client, admin, "doctors", {"name": "dr invented same"})
    assert r.status_code == 409 and r.json()["error"]["field"] == "name"


def _link(client, headers, doctor, user_id):
    current = client.get(f"{API}/doctors/{doctor['id']}/user", headers=headers).json()
    return client.put(
        f"{API}/doctors/{doctor['id']}/user",
        headers=headers,
        json={"version": current["version"], "user_id": user_id},
    )


def test_the_user_link_is_kept_on_the_user_and_is_unique(client, admin, db, world):
    from app.modules.access.models import AppUser

    doctor_user = _role_user(db, world, "doctor", "orga.doctorlink", 82)
    first = _doctor(client, admin, "Dr Invented Linked")
    second = _doctor(client, admin, "Dr Invented Other")

    r = _link(client, admin, first, doctor_user.id)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["id"] == doctor_user.id and r.json()["version"] > first["version"]
    db.refresh(doctor_user)
    assert doctor_user.doctor_id == first["id"]
    shown = client.get(f"{API}/doctors/{first['id']}/user", headers=admin).json()
    assert shown["user"]["id"] == doctor_user.id

    # One doctor per user: the same user cannot be linked to a second doctor.
    r = _link(client, admin, second, doctor_user.id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "user_already_linked"
    # One user per doctor: linking another user moves the link.
    other_user = _role_user(db, world, "doctor", "orga.doctorlink2", 83)
    assert _link(client, admin, first, other_user.id).status_code == 200
    db.refresh(doctor_user)
    db.refresh(other_user)
    assert doctor_user.doctor_id is None and other_user.doctor_id == first["id"]
    # Unlinking clears it.
    assert _link(client, admin, first, None).status_code == 200
    db.refresh(other_user)
    assert other_user.doctor_id is None
    assert db.query(AppUser).filter(AppUser.doctor_id == first["id"]).count() == 0


def test_another_organisations_user_cannot_be_linked(client, admin, other_world):
    doctor = _doctor(client, admin, "Dr Invented Borrower")
    foreign_user = other_world.users["admin"]
    r = _link(client, admin, doctor, foreign_user.id)
    assert r.status_code == 404, r.text
    assert r.json()["error"]["code"] == "unknown_reference" and r.json()["error"]["field"] == "user_id"
    assert foreign_user.username not in r.text and foreign_user.full_name not in r.text


def test_the_database_refuses_two_users_on_one_doctor(client, admin, db, world):
    from sqlalchemy.exc import IntegrityError

    doctor = _doctor(client, admin, "Dr Invented Unique")
    a = _role_user(db, world, "doctor", "orga.uniq1", 84)
    b = _role_user(db, world, "doctor", "orga.uniq2", 85)
    a.doctor_id = doctor["id"]
    db.flush()
    b.doctor_id = doctor["id"]
    with pytest.raises(IntegrityError), db.begin_nested():
        db.flush()


# --- AC2: branches and weekly timings -------------------------------------------------------------


def _branches(client, headers, doctor_id):
    return client.get(f"{API}/doctors/{doctor_id}/branches", headers=headers)


def _set_branches(client, headers, doctor_id, branch_ids, version=None):
    if version is None:
        version = _branches(client, headers, doctor_id).json()["version"]
    return client.put(
        f"{API}/doctors/{doctor_id}/branches",
        headers=headers,
        json={"version": version, "branch_ids": branch_ids},
    )


def _schedule_url(doctor_id, branch_id):
    return f"{API}/doctors/{doctor_id}/schedule?branch_id={branch_id}"


def _set_schedule(client, headers, doctor_id, branch_id, rows, version=None):
    if version is None:
        version = _branches(client, headers, doctor_id).json()["version"]
    return client.put(
        _schedule_url(doctor_id, branch_id), headers=headers, json={"version": version, "rows": rows}
    )


def _row(weekday=0, start="09:00", end="13:00", **extra):
    return {"weekday": weekday, "start_time": start, "end_time": end, **extra}


def test_doctor_branches_are_replaced(client, admin, world):
    b1, b2 = world.branches
    doctor = _doctor(client, admin)
    r = _set_branches(client, admin, doctor["id"], [b1.id, b2.id], version=doctor["version"])
    assert r.status_code == 200, r.text
    assert r.json()["branch_ids"] == sorted([b1.id, b2.id])
    r = _set_branches(client, admin, doctor["id"], [b2.id])
    assert r.status_code == 200 and r.json()["branch_ids"] == [b2.id]
    # A removed link is deactivated, not deleted, and comes back when chosen again.
    r = _set_branches(client, admin, doctor["id"], [b1.id, b2.id])
    assert r.json()["branch_ids"] == sorted([b1.id, b2.id])


def test_branch_limited_admin_sets_branches_only_within_their_own(client, admin, branch_admin, world):
    b1, b2 = world.branches
    doctor = _doctor(client, admin)
    assert (
        _set_branches(client, admin, doctor["id"], [b1.id, b2.id], version=doctor["version"]).status_code
        == 200
    )

    shown = _branches(client, branch_admin, doctor["id"])
    assert shown.status_code == 200 and shown.json()["branch_ids"] == [b1.id]
    # A branch the actor does not hold answers like a missing one.
    r = _set_branches(client, branch_admin, doctor["id"], [b1.id, b2.id])
    assert r.status_code == 404 and r.json()["error"]["field"] == "branch_ids"
    # Removing every own branch keeps the link to the branch the actor cannot see.
    r = _set_branches(client, branch_admin, doctor["id"], [])
    assert r.status_code == 200 and r.json()["branch_ids"] == []
    assert _branches(client, admin, doctor["id"]).json()["branch_ids"] == [b2.id]


def test_weekly_timings_are_replaced_per_branch(client, admin, world):
    b1, b2 = world.branches
    doctor = _doctor(client, admin)
    _set_branches(client, admin, doctor["id"], [b1.id, b2.id], version=doctor["version"])
    rows = [
        _row(0, "09:00", "13:00", slot_minutes=15, break_start="11:00", break_end="11:15"),
        _row(0, "15:00", "18:00"),
        _row(2, "10:00", "14:00", valid_from="2027-01-01", valid_to="2027-06-30"),
    ]
    r = _set_schedule(client, admin, doctor["id"], b1.id, rows)
    assert r.status_code == 200, r.text
    saved = r.json()["rows"]
    assert [(s["weekday"], s["start_time"], s["end_time"]) for s in saved] == [
        (0, "09:00:00", "13:00:00"),
        (0, "15:00:00", "18:00:00"),
        (2, "10:00:00", "14:00:00"),
    ]
    assert saved[0]["slot_minutes"] == 15 and saved[0]["break_start"] == "11:00:00"
    assert saved[2]["valid_from"] == "2027-01-01" and saved[2]["valid_to"] == "2027-06-30"
    assert _set_schedule(client, admin, doctor["id"], b2.id, [_row(1)]).status_code == 200
    # Replacing one branch's rows leaves the other branch's.
    assert _set_schedule(client, admin, doctor["id"], b1.id, [_row(4)]).status_code == 200
    one = client.get(_schedule_url(doctor["id"], b1.id), headers=admin).json()["rows"]
    two = client.get(_schedule_url(doctor["id"], b2.id), headers=admin).json()["rows"]
    assert [r["weekday"] for r in one] == [4] and [r["weekday"] for r in two] == [1]


def test_overlapping_timings_and_a_break_outside_are_refused(client, admin, world):
    b1 = world.branches[0]
    doctor = _doctor(client, admin)
    _set_branches(client, admin, doctor["id"], [b1.id], version=doctor["version"])
    for rows, code in (
        ([_row(0, "09:00", "13:00"), _row(0, "12:00", "15:00")], "schedule_overlap"),
        (
            [
                _row(1, "09:00", "13:00", valid_from="2027-01-01", valid_to="2027-03-31"),
                _row(1, "10:00", "11:00", valid_from="2027-03-01"),
            ],
            "schedule_overlap",
        ),
        ([_row(0, "13:00", "09:00")], "invalid_times"),
        ([_row(0, "09:00", "13:00", break_start="12:30", break_end="13:30")], "break_outside"),
        ([_row(0, "09:00", "13:00", break_start="08:30", break_end="09:30")], "break_outside"),
        ([_row(0, "09:00", "13:00", break_start="11:00")], "break_outside"),
        ([_row(0, valid_from="2027-02-01", valid_to="2027-01-01")], "invalid_dates"),
        ([_row(7)], "invalid_value"),
    ):
        r = _set_schedule(client, admin, doctor["id"], b1.id, rows)
        assert r.status_code == 422, (rows, r.text)
        assert r.json()["error"]["code"] == code, (rows, r.json())
    # Back-to-back rows, the same times on another weekday and validity periods that do not meet
    # are all accepted.
    ok = [
        _row(0, "09:00", "13:00"),
        _row(0, "13:00", "15:00"),
        _row(1, "09:00", "13:00", valid_to="2027-03-31"),
        _row(1, "09:00", "13:00", valid_from="2027-04-01"),
    ]
    assert _set_schedule(client, admin, doctor["id"], b1.id, ok).status_code == 200


def test_timings_need_a_branch_the_doctor_works_at(client, admin, world):
    b1, b2 = world.branches
    doctor = _doctor(client, admin)
    _set_branches(client, admin, doctor["id"], [b1.id], version=doctor["version"])
    r = _set_schedule(client, admin, doctor["id"], b2.id, [_row(0)])
    assert r.status_code == 422 and r.json()["error"]["code"] == "branch_not_linked"


def test_removing_a_branch_deactivates_the_doctors_timings_there(client, admin, db, world):
    """Verify R4: a branch taken off a doctor takes its weekly timings with it, audited."""
    from sqlalchemy import select

    from app.modules.audit.models import AuditLog
    from app.modules.masters.models.doctors import DoctorSchedule

    b1, b2 = world.branches
    doctor = _doctor(client, admin)
    _set_branches(client, admin, doctor["id"], [b1.id, b2.id], version=doctor["version"])
    assert _set_schedule(client, admin, doctor["id"], b1.id, [_row(0), _row(3)]).status_code == 200
    assert _set_schedule(client, admin, doctor["id"], b2.id, [_row(1)]).status_code == 200

    assert _set_branches(client, admin, doctor["id"], [b2.id]).status_code == 200
    rows = db.scalars(select(DoctorSchedule).where(DoctorSchedule.doctor_id == doctor["id"])).all()
    assert {(r.branch_id, r.weekday, r.is_active) for r in rows} == {
        (b1.id, 0, False),
        (b1.id, 3, False),
        (b2.id, 1, True),
    }
    removed = [r.id for r in rows if r.branch_id == b1.id]
    audited = db.scalars(
        select(AuditLog).where(
            AuditLog.table_name == "doctor_schedule", AuditLog.record_id.in_([str(i) for i in removed])
        )
    ).all()
    assert {a.record_id for a in audited if a.action == "deactivate"} == {str(i) for i in removed}
    # Choosing the branch again does not bring the old timings back.
    assert _set_branches(client, admin, doctor["id"], [b1.id, b2.id]).status_code == 200
    assert client.get(_schedule_url(doctor["id"], b1.id), headers=admin).json()["rows"] == []
    assert [
        r["weekday"] for r in client.get(_schedule_url(doctor["id"], b2.id), headers=admin).json()["rows"]
    ] == [1]


def test_branch_limited_admin_cannot_read_or_write_another_branchs_timings(
    client, admin, branch_admin, world
):
    b1, b2 = world.branches
    doctor = _doctor(client, admin)
    _set_branches(client, admin, doctor["id"], [b1.id, b2.id], version=doctor["version"])
    assert _set_schedule(client, admin, doctor["id"], b2.id, [_row(3)]).status_code == 200

    assert client.get(_schedule_url(doctor["id"], b2.id), headers=branch_admin).status_code == 404
    r = _set_schedule(client, branch_admin, doctor["id"], b2.id, [])
    assert r.status_code == 404
    assert [
        r["weekday"] for r in client.get(_schedule_url(doctor["id"], b2.id), headers=admin).json()["rows"]
    ] == [3]
    # Their own branch they may maintain.
    assert client.get(_schedule_url(doctor["id"], b1.id), headers=branch_admin).status_code == 200
    assert _set_schedule(client, branch_admin, doctor["id"], b1.id, [_row(5)]).status_code == 200


# --- AC3: treatments, category defaults and dated rates -------------------------------------------


def _category(client, admin, **extra):
    return _made(
        client,
        admin,
        "treatment-categories",
        {
            "name": "Invented Peels",
            "default_sessions": 6,
            "consent_required": True,
            "photos_required": True,
            **extra,
        },
    )


def test_a_treatment_takes_its_categorys_defaults(client, admin):
    category = _category(client, admin)
    made = _made(
        client, admin, "treatments",
        {"name": "Invented Peel", "clinical_type": "cosmetic", "treatment_category_id": category["id"]},
    )  # fmt: skip
    values = made["values"]
    assert values["default_sessions"] == 6
    assert values["consent_required"] is True and values["photos_required"] is True
    # Values sent with the treatment win over the category's.
    own = _made(
        client, admin, "treatments",
        {"name": "Invented Light Peel", "clinical_type": "cosmetic", "treatment_category_id": category["id"],
         "default_sessions": 2, "consent_required": False},
    )["values"]  # fmt: skip
    assert (
        own["default_sessions"] == 2 and own["consent_required"] is False and own["photos_required"] is True
    )
    # Without a category the plain defaults apply.
    plain = _made(client, admin, "treatments", {"name": "Invented Wash", "clinical_type": "cosmetic"})[
        "values"
    ]
    assert plain["default_sessions"] is None and plain["consent_required"] is False
    assert plain["is_clinical"] is True


def test_a_treatment_is_saved_with_every_field(client, admin):
    from app.modules.masters.catalogue import MASTERS

    category = _category(client, admin, name="Invented Lasers")
    tax = _made(client, admin, "tax-rates", {"name": "Invented Cosmetic", "cgst_pct": "9", "sgst_pct": "9"})
    body = {
        "code": "TRT-001",
        "name": "Invented Laser Session",
        "description": "An invented treatment.",
        "treatment_category_id": category["id"],
        "clinical_type": "medical",
        "is_clinical": True,
        "tax_rate_id": tax["id"],
        "hsn_sac": "999722",
        "duration_minutes": 45,
        "default_sessions": 4,
        "consent_required": True,
        "photos_required": False,
        "payment_before_queue": True,
        "package_validity_months": 12,
        "room": "Invented Room 2",
        "machine": "Invented Laser Unit",
    }
    assert set(body) == {f.name for f in MASTERS["treatments"].fields}
    row = _made(client, admin, "treatments", body)
    shown = client.get(f"{API}/treatments/{row['id']}", headers=admin).json()
    assert row["values"] == body and shown["values"] == body
    for field, value in (("clinical_type", "surgical"), ("duration_minutes", -5)):
        r = _create(
            client,
            admin,
            "treatments",
            {"name": f"Invented Bad {field}", "clinical_type": "cosmetic", field: value},
        )
        assert r.status_code == 422 and r.json()["error"]["field"] == field


def _rates(client, headers, treatment_id):
    return client.get(f"{API}/treatments/{treatment_id}/rates", headers=headers)


def _add_rate(client, headers, treatment_id, amount, effective_from):
    return client.post(
        f"{API}/treatments/{treatment_id}/rates",
        headers={**headers, **_key()},
        json={"amount": amount, "effective_from": effective_from.isoformat()},
    )


def test_rate_on_gives_the_rate_in_force_on_each_date(client, admin, db, world):
    treatment = _made(client, admin, "treatments", {"name": "Invented Facial", "clinical_type": "cosmetic"})
    today = _today(db, world)
    first = _add_rate(client, admin, treatment["id"], "1500.00", today)
    assert first.status_code == 201, first.text
    later = today + timedelta(days=10)
    second = _add_rate(client, admin, treatment["id"], "1750.50", later)
    assert second.status_code == 201, second.text

    from app.modules.masters.treatments import rate_on

    assert rate_on(db, treatment["id"], today - timedelta(days=1)) is None
    assert rate_on(db, treatment["id"], today).amount == Decimal("1500.00")
    assert rate_on(db, treatment["id"], later - timedelta(days=1)).amount == Decimal("1500.00")
    assert rate_on(db, treatment["id"], later).amount == Decimal("1750.50")
    assert rate_on(db, treatment["id"], later + timedelta(days=400)).amount == Decimal("1750.50")

    history = _rates(client, admin, treatment["id"]).json()
    assert [(r["amount"], r["effective_from"]) for r in history["items"]] == [
        ("1750.50", later.isoformat()),
        ("1500.00", today.isoformat()),
    ]
    assert history["current"]["amount"] == "1500.00"


def test_adding_a_later_rate_changes_no_saved_value(client, admin, db, world):
    treatment = _made(client, admin, "treatments", {"name": "Invented Booster", "clinical_type": "cosmetic"})
    today = _today(db, world)
    first = _add_rate(client, admin, treatment["id"], "900.00", today).json()
    from app.modules.masters.models.treatments import ProcedureMaster, ProcedureRate

    def snapshot(model, row_id):
        record = db.get(model, row_id)
        db.refresh(record)
        return {c.key: getattr(record, c.key) for c in record.__mapper__.column_attrs}

    before = (snapshot(ProcedureRate, first["id"]), snapshot(ProcedureMaster, treatment["id"]))
    assert _add_rate(client, admin, treatment["id"], "990.00", today + timedelta(days=1)).status_code == 201
    assert (snapshot(ProcedureRate, first["id"]), snapshot(ProcedureMaster, treatment["id"])) == before


def test_rate_rules(client, admin, db, world):
    treatment = _made(
        client, admin, "treatments", {"name": "Invented Rule Peel", "clinical_type": "cosmetic"}
    )
    today = _today(db, world)
    assert _add_rate(client, admin, treatment["id"], "100.00", today).status_code == 201
    for amount, when, code in (
        ("-1.00", today + timedelta(days=1), "out_of_range"),
        ("1.005", today + timedelta(days=1), "invalid_value"),
        ("120.00", today - timedelta(days=1), "rate_in_past"),
    ):
        r = _add_rate(client, admin, treatment["id"], amount, when)
        assert r.status_code == 422, (amount, when, r.text)
        assert r.json()["error"]["code"] == code
    r = _add_rate(client, admin, treatment["id"], "130.00", today)
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_rate"


def test_a_rate_not_yet_in_force_may_be_withdrawn_but_one_in_force_may_not(
    client, admin, db, world, monkeypatch
):
    treatment = _made(client, admin, "treatments", {"name": "Invented Withdraw", "clinical_type": "cosmetic"})
    today = _today(db, world)
    current = _add_rate(client, admin, treatment["id"], "500.00", today).json()
    future = _add_rate(client, admin, treatment["id"], "550.00", today + timedelta(days=5)).json()
    typo = _add_rate(client, admin, treatment["id"], "5600.00", today + timedelta(days=6)).json()

    url = f"{API}/treatments/{treatment['id']}/rates"
    r = client.post(f"{url}/{typo['id']}/deactivate", headers=admin, json={"version": typo["version"]})
    assert r.status_code == 200 and r.json()["is_active"] is False
    from app.modules.masters.treatments import rate_on

    assert rate_on(db, treatment["id"], today + timedelta(days=6)).amount == Decimal("550.00")
    # The date of a withdrawn rate may be used again.
    assert _add_rate(client, admin, treatment["id"], "560.00", today + timedelta(days=6)).status_code == 201

    # Ten days on, both earlier rates are in force or past: neither may be withdrawn.
    from app.modules.masters import treatments

    monkeypatch.setattr(treatments, "local_today", lambda db, organisation_id: today + timedelta(days=10))
    for rate in (current, future):
        r = client.post(f"{url}/{rate['id']}/deactivate", headers=admin, json={"version": rate["version"]})
        assert r.status_code == 409 and r.json()["error"]["code"] == "rate_in_use", r.text


# --- AC4: required details ------------------------------------------------------------------------


def _requirements(client, headers, treatment_id):
    return client.get(f"{API}/treatments/{treatment_id}/requirements", headers=headers)


def _put_requirements(client, headers, treatment_id, items, version):
    return client.put(
        f"{API}/treatments/{treatment_id}/requirements",
        headers=headers,
        json={"version": version, "items": items},
    )


def test_required_details_are_replaced_as_a_set_with_version(client, admin):
    treatment = _made(
        client, admin, "treatments", {"name": "Invented Hair Session", "clinical_type": "cosmetic"}
    )
    items = [
        {"label": "Area treated", "detail_type": "text", "required": True, "sort_order": 1},
        {"label": "Energy (J)", "detail_type": "number", "required": False, "sort_order": 2},
    ]
    r = _put_requirements(client, admin, treatment["id"], items, treatment["version"])
    assert r.status_code == 200, r.text
    saved = r.json()
    assert [(i["label"], i["detail_type"], i["required"]) for i in saved["items"]] == [
        ("Area treated", "text", True),
        ("Energy (J)", "number", False),
    ]
    assert saved["version"] == treatment["version"] + 1
    # The same version again is stale.
    r = _put_requirements(client, admin, treatment["id"], items, treatment["version"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_record"
    # Replace: keep one by id (renamed), drop one, add one.
    kept = saved["items"][0]
    r = _put_requirements(
        client, admin, treatment["id"],
        [{"id": kept["id"], "label": "Area", "detail_type": "text", "required": True, "sort_order": 1},
         {"label": "After photo", "detail_type": "photo", "required": True, "sort_order": 2}],
        saved["version"],
    )  # fmt: skip
    assert r.status_code == 200, r.text
    now = _requirements(client, admin, treatment["id"]).json()
    assert [(i["label"], i["detail_type"]) for i in now["items"]] == [
        ("Area", "text"),
        ("After photo", "photo"),
    ]
    assert now["items"][0]["id"] == kept["id"]
    # The treatment's own edit form sees the moved version.
    r = client.patch(
        f"{API}/treatments/{treatment['id']}",
        headers=admin,
        json={"version": treatment["version"], "name": "X"},
    )
    assert r.status_code == 409


def test_required_details_are_checked(client, admin):
    treatment = _made(client, admin, "treatments", {"name": "Invented Checked", "clinical_type": "cosmetic"})
    for items, code in (
        ([{"label": "Bad", "detail_type": "video"}], "invalid_value"),
        ([{"label": " ", "detail_type": "text"}], "required"),
        (
            [{"label": "Twice", "detail_type": "text"}, {"label": "twice", "detail_type": "text"}],
            "duplicate_value",
        ),
        ([{"id": 987654321, "label": "Ghost", "detail_type": "text"}], "unknown_reference"),
    ):
        r = _put_requirements(client, admin, treatment["id"], items, treatment["version"])
        assert r.status_code in (404, 409, 422), (items, r.text)
        assert r.json()["error"]["code"] == code, (items, r.json())
    r = _put_requirements(client, admin, treatment["id"], [], None)
    assert r.status_code == 422 and r.json()["error"]["code"] == "version_required"


# --- AC5: permissions, another organisation, stale versions ---------------------------------------


def _child_writes(doctor, treatment, branch_id, rate=None):
    d, t = doctor["id"], treatment["id"]
    writes = [
        ("put", f"{API}/doctors/{d}/branches", {"version": doctor["version"], "branch_ids": [branch_id]}),
        ("put", _schedule_url(d, branch_id), {"version": doctor["version"], "rows": []}),
        ("put", f"{API}/doctors/{d}/user", {"version": doctor["version"], "user_id": None}),
        ("post", f"{API}/treatments/{t}/rates", {"amount": "10.00", "effective_from": "2099-01-01"}),
        ("put", f"{API}/treatments/{t}/requirements", {"version": treatment["version"], "items": []}),
    ]
    if rate is not None:
        writes.append(
            ("post", f"{API}/treatments/{t}/rates/{rate['id']}/deactivate", {"version": rate["version"]})
        )
    return writes


def _child_reads(doctor, treatment, branch_id):
    d, t = doctor["id"], treatment["id"]
    return [
        f"{API}/doctors/{d}/branches",
        _schedule_url(d, branch_id),
        f"{API}/doctors/{d}/user",
        f"{API}/treatments/{t}/rates",
        f"{API}/treatments/{t}/requirements",
    ]


def test_writes_without_the_masters_permission_are_refused(client, admin, db, world):
    b1 = world.branches[0]
    doctor = _doctor(client, admin)
    _set_branches(client, admin, doctor["id"], [b1.id], version=doctor["version"])
    doctor = client.get(f"{API}/doctors/{doctor['id']}", headers=admin).json()
    treatment = _made(client, admin, "treatments", {"name": "Invented Guarded", "clinical_type": "cosmetic"})
    rate = _add_rate(client, admin, treatment["id"], "10.00", date(2098, 1, 1)).json()

    manager = sign_in(client, _role_user(db, world, "manager", "orga.manager3", 86).username)
    for url in _child_reads(doctor, treatment, b1.id):
        assert client.get(url, headers=manager).status_code == 200, url
    for method, url, body in _child_writes(doctor, treatment, b1.id, rate):
        r = client.request(method, url, headers={**manager, **_key()}, json=body)
        assert r.status_code == 403, (method, url, r.status_code)
    for master, body in (
        ("doctors", {"name": "Dr Invented Manager"}),
        ("treatments", {"name": "Invented Manager", "clinical_type": "cosmetic"}),
        ("treatment-categories", {"name": "Invented Manager"}),
    ):
        assert _create(client, manager, master, body).status_code == 403

    pharmacist = sign_in(client, _role_user(db, world, "pharmacist", "orga.pharmacist3", 87).username)
    for url in _child_reads(doctor, treatment, b1.id):
        assert client.get(url, headers=pharmacist).status_code == 403, url
    for method, url, body in _child_writes(doctor, treatment, b1.id, rate):
        r = client.request(method, url, headers={**pharmacist, **_key()}, json=body)
        assert r.status_code == 403, (method, url, r.status_code)


def test_another_organisations_doctor_and_treatment_answer_not_found(client, admin, world, other_world):
    foreign = sign_in(client, other_world.users["admin"].username)
    fb = other_world.branches[0]
    doctor = _doctor(client, foreign, "Dr Zeta Foreign")
    _set_branches(client, foreign, doctor["id"], [fb.id], version=doctor["version"])
    doctor = client.get(f"{API}/doctors/{doctor['id']}", headers=foreign).json()
    treatment = _made(client, foreign, "treatments", {"name": "Zeta Treatment", "clinical_type": "cosmetic"})
    rate = _add_rate(client, foreign, treatment["id"], "10.00", date(2098, 1, 1)).json()

    for url in _child_reads(doctor, treatment, fb.id):
        r = client.get(url, headers=admin)
        assert r.status_code == 404, (url, r.status_code)
        assert "Zeta" not in r.text
    for method, url, body in _child_writes(doctor, treatment, fb.id, rate):
        r = client.request(method, url, headers={**admin, **_key()}, json=body)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
    # Nothing of theirs changed.
    assert _branches(client, foreign, doctor["id"]).json()["branch_ids"] == [fb.id]
    assert [r["amount"] for r in _rates(client, foreign, treatment["id"]).json()["items"]] == ["10.00"]


def test_references_to_another_organisation_are_refused(client, admin, db, world, other_world, storage):
    own = _doctor(client, admin, "Dr Invented Home")
    foreign = sign_in(client, other_world.users["admin"].username)
    their_category = _made(client, foreign, "treatment-categories", {"name": "Zeta Category"})
    their_tax = _made(client, foreign, "tax-rates", {"name": "Zeta Tax", "cgst_pct": "9", "sgst_pct": "9"})
    their_dept = _department(db, other_world.branches[0], "ZDEP", "Zeta Department")
    their_photo = _upload(client, foreign, "doctor_photo")

    for master, body, field in (
        (
            "treatments",
            {
                "name": "Invented T1",
                "clinical_type": "cosmetic",
                "treatment_category_id": their_category["id"],
            },
            "treatment_category_id",
        ),
        (
            "treatments",
            {"name": "Invented T2", "clinical_type": "cosmetic", "tax_rate_id": their_tax["id"]},
            "tax_rate_id",
        ),
        ("doctors", {"name": "Dr Invented D1", "department_id": their_dept.id}, "department_id"),
        ("doctors", {"name": "Dr Invented D2", "photo_file_id": their_photo}, "photo_file_id"),
    ):
        r = _create(client, admin, master, body)
        assert r.status_code == 404, (master, field, r.text)
        assert r.json()["error"] == {**r.json()["error"], "code": "unknown_reference", "field": field}
        assert "Zeta" not in r.text
    r = _set_branches(client, admin, own["id"], [other_world.branches[0].id], version=own["version"])
    assert r.status_code == 404 and r.json()["error"]["field"] == "branch_ids"
    r = _set_schedule(client, admin, own["id"], other_world.branches[0].id, [_row(0)], version=own["version"])
    assert r.status_code == 404


def test_a_department_of_another_branch_is_refused_for_a_branch_limited_admin(
    client, admin, branch_admin, db, world
):
    own = _department(db, world.branches[0], "IOWN", "Invented Own Suite")
    other = _department(db, world.branches[1], "IOTH", "Invented Other Suite")
    assert _made(client, branch_admin, "doctors", {"name": "Dr Invented Own", "department_id": own.id})
    r = _create(client, branch_admin, "doctors", {"name": "Dr Invented Other", "department_id": other.id})
    assert r.status_code == 404 and r.json()["error"]["field"] == "department_id"
    # An administrator of every branch may choose it.
    assert _made(client, admin, "doctors", {"name": "Dr Invented Other", "department_id": other.id})


def test_stale_versions_are_refused_on_every_doctor_write(client, admin, world):
    b1 = world.branches[0]
    doctor = _doctor(client, admin)
    assert _set_branches(client, admin, doctor["id"], [b1.id], version=doctor["version"]).status_code == 200
    stale = doctor["version"]
    for r in (
        _set_branches(client, admin, doctor["id"], [], version=stale),
        _set_schedule(client, admin, doctor["id"], b1.id, [_row(0)], version=stale),
        client.put(
            f"{API}/doctors/{doctor['id']}/user", headers=admin, json={"version": stale, "user_id": None}
        ),
        client.patch(
            f"{API}/doctors/{doctor['id']}", headers=admin, json={"version": stale, "designation": "X"}
        ),
    ):
        assert r.status_code == 409 and r.json()["error"]["code"] == "stale_record", r.text


def test_a_deactivated_department_stays_on_its_doctor_and_is_refused_for_a_new_one(client, admin, db, world):
    dept = _department(db, world.branches[0], "IFAD", "Invented Fading Suite")
    doctor = _made(client, admin, "doctors", {"name": "Dr Invented Keeper", "department_id": dept.id})
    dept.is_active = False
    db.flush()
    r = client.patch(
        f"{API}/doctors/{doctor['id']}",
        headers=admin,
        json={"version": doctor["version"], "designation": "Senior (invented)", "department_id": dept.id},
    )
    assert r.status_code == 200, r.text
    r = _create(client, admin, "doctors", {"name": "Dr Invented New", "department_id": dept.id})
    assert r.status_code == 422 and r.json()["error"]["code"] == "inactive_reference"


def test_doctor_writes_are_audited(client, admin, db, world):
    from app.modules.audit.models import AuditLog

    b1 = world.branches[0]
    doctor = _doctor(client, admin, "Dr Invented Audited")
    _set_branches(client, admin, doctor["id"], [b1.id], version=doctor["version"])
    _set_schedule(client, admin, doctor["id"], b1.id, [_row(0)])
    tables = {
        row.table_name for row in db.query(AuditLog).filter(AuditLog.organisation_id == world.organisation.id)
    }
    assert {"doctor", "doctor_branch", "doctor_schedule"} <= tables


# --- Review corrections (attempt 1): F1 today's rate is in force; F2 hidden user link -----------


def test_a_rate_dated_today_is_in_force_and_cannot_be_withdrawn(client, admin, db, world):
    treatment = _made(
        client, admin, "treatments", {"name": "Invented Today Rate", "clinical_type": "cosmetic"}
    )
    today = _today(db, world)
    current = _add_rate(client, admin, treatment["id"], "400.00", today).json()
    future = _add_rate(client, admin, treatment["id"], "450.00", today + timedelta(days=1)).json()
    url = f"{API}/treatments/{treatment['id']}/rates"
    r = client.post(f"{url}/{current['id']}/deactivate", headers=admin, json={"version": current["version"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "rate_in_use", r.text
    history = {i["id"]: i for i in _rates(client, admin, treatment["id"]).json()["items"]}
    assert history[current["id"]]["is_active"] is True
    assert history[current["id"]]["may_withdraw"] is False
    assert history[future["id"]]["may_withdraw"] is True
    r = client.post(f"{url}/{future['id']}/deactivate", headers=admin, json={"version": future["version"]})
    assert r.status_code == 200 and r.json()["is_active"] is False


def test_a_link_held_by_a_user_the_actor_cannot_see_is_not_changed(client, admin, branch_admin, db, world):
    b1, b2 = world.branches
    hidden = _role_user(db, world, "doctor", "orga.hiddendoc", 88, branches=[b2])
    visible = _role_user(db, world, "doctor", "orga.visibledoc", 89, branches=[b1])
    doctor = _doctor(client, admin, "Dr Invented Hidden Link")
    assert _link(client, admin, doctor, hidden.id).status_code == 200

    shown = client.get(f"{API}/doctors/{doctor['id']}/user", headers=branch_admin).json()
    assert shown["user"] is None and shown["has_hidden_user"] is True
    for user_id in (visible.id, None):
        r = _link(client, branch_admin, doctor, user_id)
        assert r.status_code == 409 and r.json()["error"]["code"] == "user_link_hidden", r.text
        assert hidden.username not in r.text
        db.refresh(hidden)
        db.refresh(visible)
        assert hidden.doctor_id == doctor["id"] and visible.doctor_id is None

    # An administrator of every branch may still relink and clear.
    assert _link(client, admin, doctor, visible.id).status_code == 200
    db.refresh(hidden)
    db.refresh(visible)
    assert hidden.doctor_id is None and visible.doctor_id == doctor["id"]
    assert _link(client, admin, doctor, None).status_code == 200
    db.refresh(visible)
    assert visible.doctor_id is None
