"""Branches, outside locations and departments (F-02-T01; REQ-ACC-001, REQ-LOC-007; PRD req. 1-3, 15).

All names and codes are invented.
"""

import uuid
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import inspect, select

from alembic import command
from app.core.db import _normalise
from app.devdata.synthetic import Synthetic
from app.modules.audit.models import AuditLog
from app.modules.org import models as org_models
from app.modules.org.models import Branch
from tests.conftest import PASSWORD, TEST_URI, sign_in

API = "/api/v1/admin"
BACKEND = Path(__file__).resolve().parents[1]


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _create_branch(client, headers, **fields):
    body = {"code": "NEWB", "name": "Lakeside Clinic", "kind": "clinic", **fields}
    return client.post(f"{API}/branches", headers={**headers, **_key()}, json=body)


def _create_department(client, headers, branch_id, **fields):
    body = {"code": "DERM", "name": "Dermatology Suite", **fields}
    return client.post(f"{API}/branches/{branch_id}/departments", headers={**headers, **_key()}, json=body)


def _audit(db, table, record_id):
    return db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == table, AuditLog.record_id == str(record_id))
        .order_by(AuditLog.id)
    ).all()


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


@pytest.fixture
def outside_on(set_setting, world):
    set_setting("locations.outside_enabled", True, organisation_id=world.organisation.id)


# --- AC1: schema ------------------------------------------------------------------------------


def test_migration_creates_the_f02_schema(engine):
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert {"department", "user_department"} <= tables
    org_cols = {c["name"] for c in insp.get_columns("organisation")}
    assert {
        "display_name", "accent_colour", "bill_header_lines", "licence_holder",
        "licence_users_allowed", "licence_branches_allowed", "support_ends_on",
    } <= org_cols  # fmt: skip
    branch_cols = {c["name"] for c in insp.get_columns("branch")}
    assert {"display_name", "logo_file_id", "accent_colour", "bill_header_lines"} <= branch_cols
    checks = {c["name"] for c in insp.get_check_constraints("branch")}
    assert "ck_branch_kind" in checks
    uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("department")}
    assert ("branch_id", "code") in uniques
    uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("user_department")}
    assert ("user_id", "department_id") in uniques


def test_migration_round_trips(engine):
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    try:
        # To F-02's parent revision, so later migrations (F-03, F-21 onward) are undone too.
        command.downgrade(cfg, "d741c2399f22")
        down_tables = set(inspect(engine).get_table_names())
        down_checks = {c["name"] for c in inspect(engine).get_check_constraints("branch")}
    finally:
        command.upgrade(cfg, "head")
    assert "department" not in down_tables and "user_department" not in down_tables
    assert "stored_file" in down_tables  # nothing before F-02 was undone
    assert "ck_branch_kind" not in down_checks
    assert {"department", "user_department"} <= set(inspect(engine).get_table_names())


def test_branch_kind_is_closed_in_the_database(db, world):
    from sqlalchemy.exc import IntegrityError

    branch = world.branches[0]
    with pytest.raises(IntegrityError), db.begin_nested():
        branch.kind = "warehouse"
        db.flush()


# --- AC2: branches and departments ------------------------------------------------------------


def test_admin_creates_edits_and_deactivates_a_branch_with_audit(client, admin, world, db):
    r = _create_branch(client, admin, address="12 Lake Road", gstin="32ABCDE1234F1Z5", phone="9000099001")
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["code"] == "NEWB" and created["kind"] == "clinic" and created["is_active"]
    assert created["version"] == 1
    branch_id = created["id"]
    assert db.get(Branch, branch_id).organisation_id == world.organisation.id

    r = client.patch(
        f"{API}/branches/{branch_id}", headers=admin, json={"name": "Lakeside Skin Clinic", "version": 1}
    )
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Lakeside Skin Clinic" and r.json()["version"] == 2

    r = client.patch(f"{API}/branches/{branch_id}", headers=admin, json={"is_active": False, "version": 2})
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is False
    assert db.get(Branch, branch_id) is not None  # never deleted

    r = client.get(f"{API}/branches/{branch_id}", headers=admin)
    assert r.status_code == 200 and r.json()["is_active"] is False
    listed = client.get(f"{API}/branches", headers=admin).json()
    assert branch_id in {b["id"] for b in listed}
    assert {b["id"] for b in listed} >= {b.id for b in world.branches}

    actions = [(a.action, a.before, a.after) for a in _audit(db, "branch", branch_id)]
    assert actions[0][0] == "insert" and actions[0][2]["code"] == "NEWB"
    assert actions[1] == ("update", {"name": "Lakeside Clinic"}, {"name": "Lakeside Skin Clinic"})
    assert actions[2] == ("deactivate", {"is_active": True}, {"is_active": False})


def test_branch_code_is_unique_per_organisation(client, admin, world, other_world):
    taken = world.branches[0].code
    r = _create_branch(client, admin, code=taken)
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_code"
    r = _create_branch(client, admin, code=taken.lower())
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_code"

    r = client.patch(
        f"{API}/branches/{world.branches[1].id}", headers=admin, json={"code": taken, "version": 1}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_code"

    # Another organisation's code does not count.
    r = _create_branch(client, admin, code=other_world.branches[0].code)
    assert r.status_code == 201, r.text


def test_admin_creates_edits_and_deactivates_departments_with_audit(client, admin, world, db):
    branch = world.branches[0]
    r = _create_department(client, admin, branch.id)
    assert r.status_code == 201, r.text
    dept = r.json()
    assert dept["branch_id"] == branch.id and dept["code"] == "DERM" and dept["is_active"]

    r = client.patch(
        f"{API}/departments/{dept['id']}", headers=admin, json={"name": "Skin Care Suite", "version": 1}
    )
    assert r.status_code == 200 and r.json()["name"] == "Skin Care Suite"
    r = client.patch(
        f"{API}/departments/{dept['id']}", headers=admin, json={"is_active": False, "version": 2}
    )
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert db.get(org_models.Department, dept["id"]) is not None

    listed = client.get(f"{API}/branches/{branch.id}/departments", headers=admin).json()
    assert [d["id"] for d in listed] == [dept["id"]]
    assert client.get(f"{API}/branches/{world.branches[1].id}/departments", headers=admin).json() == []

    actions = [(a.action, a.before, a.after) for a in _audit(db, "department", dept["id"])]
    assert actions[0][0] == "insert" and actions[0][2]["name"] == "Dermatology Suite"
    assert actions[1] == ("update", {"name": "Dermatology Suite"}, {"name": "Skin Care Suite"})
    assert actions[2] == ("deactivate", {"is_active": True}, {"is_active": False})


def test_department_code_is_unique_per_branch(client, admin, world):
    first, second = world.branches
    assert _create_department(client, admin, first.id).status_code == 201
    r = _create_department(client, admin, first.id, name="Another Suite")
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_code"
    # The same code in another branch is allowed.
    other = _create_department(client, admin, second.id)
    assert other.status_code == 201, other.text

    laser = _create_department(client, admin, first.id, code="LASR", name="Laser Room").json()
    r = client.patch(f"{API}/departments/{laser['id']}", headers=admin, json={"code": "derm", "version": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_code"


# --- AC3: outside locations -------------------------------------------------------------------


def test_outside_location_refused_while_switched_off(client, admin, world):
    options = client.get(f"{API}/branches/options", headers=admin)
    assert options.status_code == 200, options.text
    assert options.json()["kinds"] == ["clinic"]
    assert options.json()["outside_enabled"] is False

    r = _create_branch(client, admin, code="CAMP", kind="outside_location")
    assert r.status_code == 422 and r.json()["error"]["code"] == "outside_locations_disabled"

    r = client.patch(
        f"{API}/branches/{world.branches[0].id}",
        headers=admin,
        json={"kind": "outside_location", "version": 1},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "outside_locations_disabled"


def test_outside_location_accepted_when_switched_on(client, admin, world, outside_on):
    options = client.get(f"{API}/branches/options", headers=admin).json()
    assert options["kinds"] == ["clinic", "outside_location"] and options["outside_enabled"] is True

    r = _create_branch(client, admin, code="CAMP", kind="outside_location")
    assert r.status_code == 201 and r.json()["kind"] == "outside_location"
    r = client.patch(
        f"{API}/branches/{world.branches[0].id}",
        headers=admin,
        json={"kind": "outside_location", "version": 1},
    )
    assert r.status_code == 200 and r.json()["kind"] == "outside_location"


def test_unknown_branch_kind_is_refused(client, admin, outside_on):
    r = _create_branch(client, admin, code="WARE", kind="warehouse")
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


# --- AC4: isolation ---------------------------------------------------------------------------


def test_other_organisation_ids_answer_404_on_every_route(client, admin, other_world, db):
    foreign_branch = other_world.branches[0]
    foreign_dept = org_models.Department(
        organisation_id=other_world.organisation.id, branch_id=foreign_branch.id, code="FOR", name="Far Suite"
    )
    db.add(foreign_dept)
    db.flush()

    calls = [
        ("get", f"{API}/branches/{foreign_branch.id}", None),
        ("patch", f"{API}/branches/{foreign_branch.id}", {"name": "Taken Over", "version": 1}),
        ("get", f"{API}/branches/{foreign_branch.id}/departments", None),
        ("post", f"{API}/branches/{foreign_branch.id}/departments", {"code": "X1", "name": "Intruder Suite"}),
        ("patch", f"{API}/departments/{foreign_dept.id}", {"name": "Taken Over", "version": 1}),
    ]
    for method, url, body in calls:
        r = client.request(method, url, headers={**admin, **_key()}, json=body)
        assert r.status_code == 404, (method, url, r.status_code, r.text)

    assert foreign_branch.id not in {b["id"] for b in client.get(f"{API}/branches", headers=admin).json()}
    db.refresh(foreign_branch)
    db.refresh(foreign_dept)
    assert foreign_branch.name != "Taken Over" and foreign_dept.name == "Far Suite"
    assert db.scalar(select(org_models.Department).where(org_models.Department.code == "X1")) is None


def test_user_without_all_branches_gets_404_for_another_branchs_departments(client, world, db):
    held, not_held = world.branches
    gen = Synthetic(db, seed=3)
    role = gen.role(world.organisation, "branch_admin", ["admin.branches.view", "admin.branches.manage"])
    gen.user(world.organisation, "orga.branchadmin", PASSWORD, roles=[role], branches=[held])
    headers = sign_in(client, "orga.branchadmin")

    dept = org_models.Department(
        organisation_id=world.organisation.id, branch_id=not_held.id, code="HID", name="Hidden"
    )
    db.add(dept)
    db.flush()

    assert client.get(f"{API}/branches/{held.id}/departments", headers=headers).status_code == 200
    calls = [
        ("get", f"{API}/branches/{not_held.id}", None),
        ("get", f"{API}/branches/{not_held.id}/departments", None),
        ("post", f"{API}/branches/{not_held.id}/departments", {"code": "X2", "name": "Intruder Suite"}),
        ("patch", f"{API}/departments/{dept.id}", {"name": "Changed", "version": 1}),
    ]
    for method, url, body in calls:
        r = client.request(method, url, headers={**headers, **_key()}, json=body)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
    listed = {b["id"] for b in client.get(f"{API}/branches", headers=headers).json()}
    assert listed == {held.id}


# --- AC5: version and idempotency -------------------------------------------------------------


def test_outdated_version_is_refused(client, admin, world):
    branch = world.branches[0]
    assert (
        client.patch(
            f"{API}/branches/{branch.id}", headers=admin, json={"name": "A", "version": 1}
        ).status_code
        == 200
    )
    r = client.patch(f"{API}/branches/{branch.id}", headers=admin, json={"name": "B", "version": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_record"

    dept = _create_department(client, admin, branch.id).json()
    assert (
        client.patch(
            f"{API}/departments/{dept['id']}", headers=admin, json={"name": "A", "version": 1}
        ).status_code
        == 200
    )
    r = client.patch(f"{API}/departments/{dept['id']}", headers=admin, json={"name": "B", "version": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_record"

    r = client.patch(f"{API}/branches/{branch.id}", headers=admin, json={"name": "C"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "version_required"


def test_repeated_create_with_the_same_key_creates_one_row(client, admin, world, db):
    key = {"Idempotency-Key": uuid.uuid4().hex}
    body = {"code": "ONCE", "name": "Once Clinic", "kind": "clinic"}
    first = client.post(f"{API}/branches", headers={**admin, **key}, json=body)
    again = client.post(f"{API}/branches", headers={**admin, **key}, json=body)
    assert first.status_code == 201 and again.status_code == 201
    assert again.json() == first.json() and again.headers.get("idempotent-replay") == "true"
    count = db.scalars(
        select(Branch).where(Branch.organisation_id == world.organisation.id, Branch.code == "ONCE")
    ).all()
    assert len(count) == 1

    key = {"Idempotency-Key": uuid.uuid4().hex}
    dbody = {"code": "ONCE", "name": "Once Suite"}
    url = f"{API}/branches/{world.branches[0].id}/departments"
    first = client.post(url, headers={**admin, **key}, json=dbody)
    again = client.post(url, headers={**admin, **key}, json=dbody)
    assert first.status_code == 201 and again.json() == first.json()
    assert (
        len(db.scalars(select(org_models.Department).where(org_models.Department.code == "ONCE")).all()) == 1
    )

    r = client.post(f"{API}/branches", headers=admin, json=body)
    assert r.status_code == 400 and r.json()["error"]["code"] == "idempotency_key_required"


# --- AC6: permissions -------------------------------------------------------------------------


def test_routes_refuse_users_without_the_permission(client, world, db):
    branch = world.branches[0]
    dept = org_models.Department(
        organisation_id=world.organisation.id, branch_id=branch.id, code="PERM", name="Suite"
    )
    db.add(dept)
    db.flush()
    view = [
        ("get", f"{API}/branches", None),
        ("get", f"{API}/branches/options", None),
        ("get", f"{API}/branches/{branch.id}", None),
        ("get", f"{API}/branches/{branch.id}/departments", None),
    ]
    manage = [
        ("post", f"{API}/branches", {"code": "NOPE", "name": "No Clinic"}),
        ("patch", f"{API}/branches/{branch.id}", {"name": "No", "version": 1}),
        ("post", f"{API}/branches/{branch.id}/departments", {"code": "NOPE", "name": "No Suite"}),
        ("patch", f"{API}/departments/{dept.id}", {"name": "No", "version": 1}),
    ]
    desk = sign_in(client, world.users[f"desk_{branch.code}"].username)
    for method, url, body in view + manage:
        r = client.request(method, url, headers={**desk, **_key()}, json=body)
        assert r.status_code == 403, (method, url, r.status_code)

    gen = Synthetic(db, seed=4)
    viewer_role = gen.role(world.organisation, "branch_viewer", ["admin.branches.view"])
    gen.user(
        world.organisation, "orga.viewer", PASSWORD, roles=[viewer_role], branches=[branch], all_branches=True
    )
    viewer = sign_in(client, "orga.viewer")
    for method, url, _ in view:
        assert client.request(method, url, headers=viewer).status_code == 200, url
    for method, url, body in manage:
        r = client.request(method, url, headers={**viewer, **_key()}, json=body)
        assert r.status_code == 403, (method, url, r.status_code)

    assert client.get(f"{API}/branches").status_code == 401
