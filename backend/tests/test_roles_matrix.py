"""Roles, the permission matrix, seeded defaults and the lock-out guard (F-02-T03; REQ-ACC-003,
AC-ACC-03; PRD req. 7-9).

All organisation, user and role names are invented.
"""

import importlib
import uuid

import pytest
from sqlalchemy import func, select

from app.core import permissions as catalogue
from app.core.permissions import PERMISSIONS
from app.devdata.synthetic import Synthetic, sync_permissions
from app.modules.access.models import AppUser, Permission, Role, RolePermission, UserRole
from app.modules.audit.models import AuditLog
from app.modules.auth.deps import load_permissions
from app.modules.auth.models import AuthSession
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin"
GUARDED = ("admin.users.manage", "admin.roles.manage")

# The tech spec's permission catalogue (§3.2 defaults for the modules built so far).
SPEC_DEFAULTS = {
    "admin.branches.view": {"admin", "manager"},
    "admin.branches.manage": {"admin"},
    "admin.users.view": {"admin", "manager"},
    "admin.users.manage": {"admin"},
    "admin.roles.manage": {"admin"},
    "admin.settings.manage": {"admin"},
    "admin.settings.view": {"admin", "manager"},
    "admin.settings.billing": {"admin"},
    "admin.settings.reports": {"admin"},
    "audit.view": {"admin", "manager"},
    "files.upload": {"admin"},
    "files.view": {"admin"},
    "files.original": {"admin"},
    # F-04 (Master PRD §3.2 "Masters": Admin full, Manager view, Pharmacist pharmacy masters).
    "masters.view": {"admin", "manager"},
    "masters.manage": {"admin"},
    "masters.pharmacy.manage": {"admin", "pharmacist"},
    # F-05 (Master PRD §3.1: migration under the Organisation admin; tech spec #36 Permissions).
    "migration.view": {"admin", "manager"},
    "migration.manage": {"admin"},
    # F-06 (Master PRD §3.2 "Registration and patient profile": Admin full, Manager view, Reception
    # full, Doctor view, Procedure staff view, Pharmacist view; closing duplicates: Admin).
    "patients.view": {"admin", "manager", "reception", "doctor", "procedure_staff", "pharmacist"},
    "patients.manage": {"admin", "reception"},
    "patients.close_duplicate": {"admin"},
    # F-08 (Master PRD §3.2 "Appointments": Admin full, Manager view, Reception full, Doctor view
    # own, Procedure staff view; tech spec #55 Open architecture decision 3).
    "appointments.view": {"admin", "manager", "reception", "doctor", "procedure_staff"},
    "appointments.view_all": {"admin", "manager", "reception", "procedure_staff"},
    "appointments.manage": {"admin", "reception"},
    "appointments.overbook": {"admin", "manager"},
    "appointments.schedule.manage": {"admin", "manager"},
    # F-10 (PRD #62 req. 16; Product Owner decisions of 2026-12-19, differing from Master PRD §3.2 on
    # purpose: the administrator holds every code; doctors and administrators close and reopen).
    "journeys.view": {"admin", "manager", "reception", "doctor", "procedure_staff"},
    "journeys.view_all": {"admin", "manager", "reception", "procedure_staff"},
    "journeys.create": {"admin", "doctor"},
    "journeys.edit": {"admin", "doctor"},
    "journeys.close": {"admin", "doctor"},
    "journeys.cancel": {"admin", "doctor"},
    "journeys.reopen": {"admin", "doctor"},
    "journeys.notes.view": {"admin", "manager", "doctor", "procedure_staff"},
    "journeys.notes.create": {"admin", "doctor", "procedure_staff"},
    "journeys.sessions.view": {"admin", "manager", "doctor", "procedure_staff"},
    "journeys.sessions.complete": {"admin", "doctor", "procedure_staff"},
    # F-07 (PRD #70 req. 11; tech spec #70 Open architecture decisions 1 and 3, Product Owner
    # 2026-12-19): the administrator holds every code; reception does not update by default.
    "assessments.view": {"admin", "manager", "reception", "doctor", "procedure_staff"},
    "assessments.fill": {"admin", "reception", "doctor"},
    "assessments.update": {"admin", "doctor"},
    "checklists.manage": {"admin"},
    # F-09 (PRD #78 req. 13; tech spec #78 Open architecture decision 1, Product Owner 2026-12-20): the
    # administrator holds every code; the junior doctor (procedure staff) reads only; reception and the
    # pharmacist see no clinical notes.
    "consultations.view": {"admin", "manager", "doctor", "procedure_staff"},
    "consultations.write": {"admin", "doctor"},
    "consultations.amend": {"admin", "doctor"},
    "consultations.amend_all": {"admin"},
    # F-11 (Master PRD §3.2 "Billing and payments": Admin F, Manager A, Reception F; tech spec #95 Open
    # architecture decision 4, Product Owner 2026-12-21): reopening a closed day is the administrator's.
    "billing.view": {"admin", "manager", "reception"},
    "billing.print": {"admin", "manager", "reception"},
    "billing.create": {"admin", "reception"},
    "billing.edit": {"admin", "manager", "reception"},
    "billing.collect": {"admin", "reception"},
    "billing.cancel": {"admin", "manager"},
    "billing.refunds.approve": {"admin", "manager"},
    "billing.expenses": {"admin", "manager", "reception"},
    "billing.dayclose": {"admin", "manager", "reception"},
    "billing.dayclose.reopen": {"admin"},
    # F-14 (PRD #86 req. 11; tech spec #86 decision 2, Product Owner 2026-12-20): Master PRD §3.2
    # "Pharmacy and stock" (Admin F, Manager V, Pharmacist F); reception none by default.
    "pharmacy.view": {"admin", "manager", "pharmacist"},
    "pharmacy.purchases.manage": {"admin", "pharmacist"},
    "pharmacy.purchases.cancel": {"admin", "pharmacist"},
    "pharmacy.stock.adjust": {"admin", "pharmacist"},
    "pharmacy.suppliers.pay": {"admin", "pharmacist"},
    # F-16 (decision 7910169204 on #106, scope 6): the deliberate change of this file.
    "followups.view": {"admin", "manager", "reception"},
    "followups.manage": {"admin", "reception"},
    "followups.create": {"admin", "reception", "doctor", "procedure_staff"},
}
SEEDED = {
    "admin": "Organisation admin",
    "manager": "Manager / Owner",
    "reception": "Receptionist",
    "doctor": "Doctor",
    "procedure_staff": "Junior doctor / procedure staff",
    "pharmacist": "Pharmacist",
}


def _defaults():
    return getattr(catalogue, "DEFAULT_ROLES", {})


def _module_titles():
    return getattr(catalogue, "MODULE_TITLES", {})


def _seeded_roles():
    try:
        return importlib.import_module("app.modules.access.defaults").SEEDED_ROLES
    except (ModuleNotFoundError, AttributeError):
        return ()


def _bootstrap():
    return getattr(importlib.import_module("app.cli"), "bootstrap", None)


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _expected(role_code: str) -> set[str]:
    return {code for code, roles in SPEC_DEFAULTS.items() if role_code in roles}


def _grants(db, role_id: int) -> set[str]:
    return set(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id, RolePermission.is_active.is_(True))
        )
    )


def _roles_by_code(db, organisation_id: int) -> dict[str, Role]:
    return {r.code: r for r in db.scalars(select(Role).where(Role.organisation_id == organisation_id))}


def _audit_count(db) -> int:
    return db.scalar(select(func.count()).select_from(AuditLog)) or 0


def _matrix(client, headers, entries):
    return client.put(f"{API}/roles/matrix", headers=headers, json=entries)


def _entry(role: Role, codes) -> dict:
    return {"role_id": role.id, "version": role.version, "permission_codes": sorted(codes)}


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


@pytest.fixture
def manager(db, world):
    gen = Synthetic(db, seed=21)
    role = _roles_by_code(db, world.organisation.id).get("manager")
    roles = [role] if role is not None else []
    return gen.user(world.organisation, "orga.manager", PASSWORD, roles=roles, branches=world.branches)


# --- Catalogue -------------------------------------------------------------------------------


def test_catalogue_declares_defaults_and_module_titles_for_every_code():
    defaults = _defaults()
    assert set(defaults) == set(PERMISSIONS)
    seeded_codes = {r.code for r in _seeded_roles()}
    assert all(set(roles) <= seeded_codes for roles in defaults.values())
    assert {module for module, _ in PERMISSIONS.values()} <= set(_module_titles())
    for code, roles in SPEC_DEFAULTS.items():
        assert set(defaults[code]) == roles, code
    assert {r.code: r.name for r in _seeded_roles()} == SEEDED


# --- AC1: seeded roles, defaults, union ------------------------------------------------------


def test_new_synthetic_organisation_has_the_six_roles_with_their_defaults(db, world):
    roles = _roles_by_code(db, world.organisation.id)
    assert set(SEEDED) <= set(roles)
    for code, name in SEEDED.items():
        assert roles[code].name == name and roles[code].is_active
        assert _grants(db, roles[code].id) == _expected(code), code


def test_bootstrap_creates_the_six_roles_and_makes_the_first_user_admin(db):
    bootstrap = _bootstrap()
    assert bootstrap is not None, "app.cli.bootstrap(db, ...) is missing"
    user = bootstrap(
        db,
        org_code="BOOTX",
        org_name="Invented Glow Studio",
        branch_code="BX1",
        branch_name="Invented Hill Clinic",
        username="bootx.admin",
        full_name="Ira Invented",
        password=PASSWORD,
    )
    roles = _roles_by_code(db, user.organisation_id)
    assert set(roles) == set(SEEDED)
    for code in SEEDED:
        assert _grants(db, roles[code].id) == _expected(code), code
    held = set(db.scalars(select(UserRole.role_id).where(UserRole.user_id == user.id)))
    assert held == {roles["admin"].id}
    assert load_permissions(db, user.id) == frozenset(_expected("admin"))


def test_sync_creates_missing_seeded_roles_for_an_existing_organisation(db, world):
    bare = Synthetic(db, seed=22).organisation("BARE")
    assert _roles_by_code(db, bare.id) == {}
    sync_permissions(db)
    roles = _roles_by_code(db, bare.id)
    assert set(roles) == set(SEEDED)
    assert _grants(db, roles["manager"].id) == _expected("manager")


def test_a_user_with_two_roles_holds_the_union_of_their_permissions(client, db, world):
    gen = Synthetic(db, seed=23)
    filer = gen.role(world.organisation, "invented_filer", ["files.view", "files.upload"])
    user = gen.user(
        world.organisation, "orga.twohats", PASSWORD,
        roles=[world.roles["manager"], filer], branches=world.branches,
    )  # fmt: skip
    expected = _expected("manager") | {"files.view", "files.upload"}
    assert load_permissions(db, user.id) == frozenset(expected)
    headers = sign_in(client, "orga.twohats")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert set(me["permissions"]) == expected
    assert client.get(f"{API}/users", headers=headers).status_code == 200


# --- Roles API -------------------------------------------------------------------------------


def test_roles_list_and_permission_catalogue(client, admin, world, manager):
    r = client.get(f"{API}/roles", headers=admin)
    assert r.status_code == 200, r.text
    by_code = {x["code"]: x for x in r.json()}
    assert set(SEEDED) <= set(by_code)
    assert set(by_code["manager"]["permission_codes"]) == _expected("manager")
    assert by_code["manager"]["is_active"] is True and by_code["manager"]["version"] >= 1
    assert by_code["manager"]["name"] == "Manager / Owner"

    cat = client.get(f"{API}/permissions", headers=admin)
    assert cat.status_code == 200, cat.text
    groups = cat.json()
    assert {g["module"] for g in groups} == {m for m, _ in PERMISSIONS.values()}
    for group in groups:
        assert group["title"] == _module_titles()[group["module"]]
        for p in group["permissions"]:
            assert PERMISSIONS[p["code"]] == (group["module"], p["description"]) and p["id"]
    assert sum(len(g["permissions"]) for g in groups) == len(PERMISSIONS)

    # The manager views but does not change roles.
    m = sign_in(client, manager.username)
    assert client.get(f"{API}/roles", headers=m).status_code == 200
    assert client.get(f"{API}/permissions", headers=m).status_code == 200


def test_admin_adds_renames_and_deactivates_a_role(client, admin, world, db):
    key = _key()
    body = {"code": "invented_coach", "name": "Invented coach", "description": "Made-up role"}
    r = client.post(f"{API}/roles", headers={**admin, **key}, json=body)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["code"] == "invented_coach" and made["permission_codes"] == [] and made["version"] == 1
    again = client.post(f"{API}/roles", headers={**admin, **key}, json=body)
    assert again.status_code == 201 and again.json()["id"] == made["id"]
    count = db.scalar(
        select(func.count()).where(
            Role.organisation_id == world.organisation.id, Role.code == "invented_coach"
        )
    )
    assert count == 1

    dup = client.post(f"{API}/roles", headers={**admin, **_key()}, json=body)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_role_code"

    r = client.patch(
        f"{API}/roles/{made['id']}", headers=admin, json={"version": 1, "name": "Invented mentor"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Invented mentor" and r.json()["version"] == 2
    stale = client.patch(f"{API}/roles/{made['id']}", headers=admin, json={"version": 1, "name": "Late"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_record"

    r = client.patch(f"{API}/roles/{made['id']}", headers=admin, json={"version": 2, "is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert db.get(Role, made["id"]).is_active is False  # deactivated, never deleted


# --- AC2 (AC-ACC-03): a matrix change applies at the next request ----------------------------


def test_removing_a_permission_takes_effect_at_the_next_request(client, admin, world, db, manager):
    m = sign_in(client, manager.username)
    assert client.get(f"{API}/users", headers=m).status_code == 200

    role = world.roles["manager"]
    r = _matrix(client, admin, [_entry(role, _expected("manager") - {"admin.users.view"})])
    assert r.status_code == 200, r.text
    refused = client.get(f"{API}/users", headers=m)  # same token, no new sign-in
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "forbidden"

    db.refresh(role)
    r = _matrix(client, admin, [_entry(role, _expected("manager"))])
    assert r.status_code == 200, r.text
    assert client.get(f"{API}/users", headers=m).status_code == 200


def test_matrix_save_changes_several_roles_and_bumps_only_changed_versions(client, admin, world, db):
    manager, doctor, reception = (world.roles[c] for c in ("manager", "doctor", "reception"))
    versions = {r.id: r.version for r in (manager, doctor, reception)}
    r = _matrix(
        client,
        admin,
        [
            _entry(manager, _expected("manager") | {"files.view"}),
            _entry(doctor, _expected("doctor") | {"files.view", "files.upload"}),
            _entry(reception, _expected("reception")),  # unchanged
        ],
    )
    assert r.status_code == 200, r.text
    out = {x["id"]: x for x in r.json()}
    assert set(out[doctor.id]["permission_codes"]) == _expected("doctor") | {"files.view", "files.upload"}
    assert out[manager.id]["version"] == versions[manager.id] + 1
    assert out[doctor.id]["version"] == versions[doctor.id] + 1
    assert out[reception.id]["version"] == versions[reception.id]
    assert _grants(db, doctor.id) == _expected("doctor") | {"files.view", "files.upload"}

    # Removing a grant deactivates the row; granting it back reactivates the same row.
    db.refresh(doctor)
    assert _matrix(client, admin, [_entry(doctor, _expected("doctor") | {"files.view"})]).status_code == 200
    db.refresh(doctor)
    both = _expected("doctor") | {"files.view", "files.upload"}
    assert _matrix(client, admin, [_entry(doctor, both)]).status_code == 200
    rows = db.scalars(select(RolePermission).where(RolePermission.role_id == doctor.id)).all()
    assert len(rows) == len(both) and all(row.is_active for row in rows)


# --- AC3: sync-permissions -------------------------------------------------------------------


def _snapshot(db):
    roles = sorted((r.id, r.code, r.name, r.is_active, r.version) for r in db.scalars(select(Role)))
    grants = sorted(
        (g.id, g.role_id, g.permission_id, g.is_active, g.version) for g in db.scalars(select(RolePermission))
    )
    return roles, grants, _audit_count(db)


def test_sync_twice_changes_nothing_the_second_time(db, world, other_world):
    sync_permissions(db)
    before = _snapshot(db)
    sync_permissions(db)
    assert _snapshot(db) == before


def test_sync_never_restores_a_grant_the_administrator_removed(client, admin, world, db):
    role = world.roles["manager"]
    r = _matrix(client, admin, [_entry(role, _expected("manager") - {"audit.view"})])
    assert r.status_code == 200, r.text
    sync_permissions(db)
    assert "audit.view" not in _grants(db, role.id)


def test_sync_grants_a_new_code_to_its_default_roles_once(client, admin, world, other_world, db, monkeypatch):
    monkeypatch.setitem(PERMISSIONS, "audit.invented_probe", ("audit", "An invented permission"))
    monkeypatch.setitem(_defaults(), "audit.invented_probe", ("admin", "manager"))
    sync_permissions(db)
    for w in (world, other_world):
        roles = _roles_by_code(db, w.organisation.id)
        holders = {code for code in SEEDED if "audit.invented_probe" in _grants(db, roles[code].id)}
        assert holders == {"admin", "manager"}

    role = world.roles["manager"]
    db.refresh(role)
    r = _matrix(client, admin, [_entry(role, _grants(db, role.id) - {"audit.invented_probe"})])
    assert r.status_code == 200, r.text
    sync_permissions(db)
    assert "audit.invented_probe" not in _grants(db, role.id)
    probe = db.scalar(select(Permission.id).where(Permission.code == "audit.invented_probe"))
    rows = db.scalar(
        select(func.count()).where(RolePermission.role_id == role.id, RolePermission.permission_id == probe)
    )
    assert rows == 1


# --- AC4: the lock-out guard -----------------------------------------------------------------


def _refused_as_last_admin(r) -> None:
    assert r.status_code == 409, r.text
    assert r.json()["error"]["code"] == "last_administrator"


@pytest.mark.parametrize("code", GUARDED)
def test_removing_a_guarded_code_from_the_only_admin_role_is_refused(client, admin, world, db, code):
    role = world.roles["admin"]
    version, audits = role.version, _audit_count(db)
    r = _matrix(client, admin, [_entry(role, _grants(db, role.id) - {code})])
    _refused_as_last_admin(r)
    db.expire_all()
    assert code in _grants(db, role.id)
    assert db.get(Role, role.id).version == version
    assert _audit_count(db) == audits


def test_removing_the_admin_role_from_the_last_admin_is_refused(client, admin, world, db):
    me = world.users["admin"]
    version = me.version
    r = client.patch(
        f"{API}/users/{me.id}",
        headers=admin,
        json={"version": version, "role_ids": [world.roles["front_desk"].id]},
    )
    _refused_as_last_admin(r)
    db.expire_all()
    held = set(db.scalars(select(UserRole.role_id).where(UserRole.user_id == me.id, UserRole.is_active)))
    assert held == {world.roles["admin"].id}
    assert db.get(AppUser, me.id).version == version


def test_deactivating_the_admin_role_is_refused(client, admin, world, db):
    role = world.roles["admin"]
    r = client.patch(
        f"{API}/roles/{role.id}", headers=admin, json={"version": role.version, "is_active": False}
    )
    _refused_as_last_admin(r)
    db.expire_all()
    assert db.get(Role, role.id).is_active is True


def test_blocking_the_last_admin_is_refused(client, world, db):
    gen = Synthetic(db, seed=24)
    keeper = gen.role(world.organisation, "invented_user_keeper", ["admin.users.view", "admin.users.manage"])
    gen.user(world.organisation, "orga.userkeeper", PASSWORD, roles=[keeper], branches=[], all_branches=True)
    admin_user = world.users["admin"]
    admin_headers = sign_in(client, admin_user.username)
    keeper_headers = sign_in(client, "orga.userkeeper")

    r = client.post(f"{API}/users/{admin_user.id}/block", headers=keeper_headers)
    _refused_as_last_admin(r)
    db.expire_all()
    assert db.get(AppUser, admin_user.id).is_blocked is False
    live = db.scalar(
        select(func.count()).where(AuthSession.user_id == admin_user.id, AuthSession.revoked_at.is_(None))
    )
    assert live and live >= 1
    assert client.get(f"{API}/users", headers=admin_headers).status_code == 200


def test_guard_allows_the_change_while_another_admin_remains(client, admin, world, db):
    gen = Synthetic(db, seed=25)
    second = gen.user(
        world.organisation, "orga.secondadmin", PASSWORD,
        roles=[world.roles["admin"]], branches=[], all_branches=True,
    )  # fmt: skip
    me = world.users["admin"]
    r = client.patch(
        f"{API}/users/{me.id}",
        headers=admin,
        json={"version": me.version, "role_ids": [world.roles["manager"].id]},
    )
    assert r.status_code == 200, r.text
    # The second admin is now the last one: blocking them is refused.
    other = sign_in(client, second.username)
    gen.user(
        world.organisation, "orga.keeper2", PASSWORD,
        roles=[gen.role(world.organisation, "invented_keeper2", ["admin.users.manage"])],
        branches=[], all_branches=True,
    )  # fmt: skip
    k = sign_in(client, "orga.keeper2")
    _refused_as_last_admin(client.post(f"{API}/users/{second.id}/block", headers=k))
    assert client.get(f"{API}/roles", headers=other).status_code == 200


def test_blocked_or_system_users_do_not_count_as_administrators(client, admin, world, db):
    gen = Synthetic(db, seed=26)
    spare = gen.user(
        world.organisation,
        "orga.spare",
        PASSWORD,
        roles=[world.roles["admin"]],
        branches=[],
        all_branches=True,
    )
    spare.is_blocked = True
    db.flush()
    role = world.roles["admin"]
    _refused_as_last_admin(
        _matrix(client, admin, [_entry(role, _grants(db, role.id) - {"admin.roles.manage"})])
    )


def test_a_system_user_holding_the_admin_permissions_does_not_count_as_an_administrator(
    client, admin, world, db
):
    # Verify repair R3 (PRD req. 9): only the blocked case was covered; a system user is left out too.
    gen = Synthetic(db, seed=27)
    own = gen.role(world.organisation, "invented_system_admin", ["admin.users.manage", "admin.roles.manage"])
    system = gen.user(
        world.organisation, "orga.systemadmin", PASSWORD, roles=[own], branches=[], all_branches=True,
    )  # fmt: skip
    system.is_system = True
    db.flush()
    role = world.roles["admin"]
    _refused_as_last_admin(
        _matrix(client, admin, [_entry(role, _grants(db, role.id) - {"admin.roles.manage"})])
    )
    db.expire_all()
    assert "admin.roles.manage" in _grants(db, role.id)
    # The same user, not a system user, does count: the change then goes through.
    db.get(AppUser, system.id).is_system = False
    db.flush()
    role = db.get(Role, role.id)
    r = _matrix(client, admin, [_entry(role, _grants(db, role.id) - {"admin.roles.manage"})])
    assert r.status_code == 200, r.text


# --- AC5: adversarial ------------------------------------------------------------------------


def test_matrix_save_with_an_outdated_version_is_refused(client, admin, world, db):
    role = world.roles["doctor"]
    entry = _entry(role, {"files.view"})
    entry["version"] = role.version - 1 if role.version > 1 else role.version + 5
    r = _matrix(client, admin, [_entry(world.roles["reception"], {"files.view"}), entry])
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_record"
    db.expire_all()
    assert _grants(db, role.id) == _expected("doctor")
    assert _grants(db, world.roles["reception"].id) == _expected("reception")


def test_ids_of_another_organisation_answer_404(client, admin, world, other_world, db):
    foreign = other_world.roles["manager"]
    r = _matrix(client, admin, [_entry(foreign, {"files.view"})])
    assert r.status_code == 404, r.text
    r = client.patch(
        f"{API}/roles/{foreign.id}", headers=admin, json={"version": foreign.version, "name": "Taken"}
    )
    assert r.status_code == 404
    r = _matrix(client, admin, [_entry(world.roles["doctor"], {"no.such.permission"})])
    assert r.status_code == 404
    db.expire_all()
    assert db.get(Role, foreign.id).name == "Manager / Owner"
    assert _grants(db, foreign.id) == _expected("manager")
    listed = {x["id"] for x in client.get(f"{API}/roles", headers=admin).json()}
    assert foreign.id not in listed


def test_role_changes_need_admin_roles_manage(client, world, db, manager):
    role = world.roles["doctor"]
    writes = [
        ("put", f"{API}/roles/matrix", [_entry(role, {"files.view"})]),
        ("post", f"{API}/roles", {"code": "invented_x", "name": "Invented X"}),
        ("patch", f"{API}/roles/{role.id}", {"version": role.version, "name": "Changed"}),
    ]
    desk = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    m = sign_in(client, manager.username)
    for headers in (desk, m):
        for method, url, body in writes:
            r = client.request(method, url, headers={**headers, **_key()}, json=body)
            assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden", (method, url)
    for url in (f"{API}/roles", f"{API}/permissions"):
        assert client.get(url, headers=desk).status_code == 403
    db.expire_all()
    assert _grants(db, role.id) == _expected("doctor") and db.get(Role, role.id).name == "Doctor"


# --- AC6: audit ------------------------------------------------------------------------------


def test_grant_changes_are_audited_with_before_and_after(client, admin, world, db):
    role = world.roles["manager"]
    old = _expected("manager")
    new = (old - {"audit.view"}) | {"files.view"}
    r = _matrix(client, admin, [_entry(role, new)])
    assert r.status_code == 200, r.text

    event = db.scalars(
        select(AuditLog).where(
            AuditLog.action == "permissions_change",
            AuditLog.table_name == "role",
            AuditLog.record_id == str(role.id),
        )
    ).one()
    assert event.before == {"permission_codes": sorted(old)}
    assert event.after == {"permission_codes": sorted(new)}
    assert event.user_id == world.users["admin"].id

    audit_view = db.scalar(select(Permission.id).where(Permission.code == "audit.view"))
    row = db.scalar(
        select(RolePermission).where(
            RolePermission.role_id == role.id, RolePermission.permission_id == audit_view
        )
    )
    # In id order, the change this grant edit made is the latest row of the grant.
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == "role_permission", AuditLog.record_id == str(row.id))
        .order_by(AuditLog.id)
    ).all()
    assert rows[-1].action == "deactivate"
    assert rows[-1].before == {"is_active": True} and rows[-1].after == {"is_active": False}
    deactivations = [a for a in rows if a.action == "deactivate"]
    assert len(deactivations) == 1 and deactivations[0] is rows[-1]
