"""Users, blocking and password reset (F-02-T02; REQ-ACC-002, REQ-ACC-006, REQ-ACC-010; PRD req. 4-6, 15).

All names, usernames, mobile numbers and passwords are invented.
"""

import logging
import re
import uuid

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.permissions import ACCESS_ATTR
from app.devdata.synthetic import Synthetic
from app.modules.access.models import AppUser, UserBranch, UserDepartment, UserRole
from app.modules.audit.models import AuditLog
from app.modules.auth.models import AuthSession, IdempotencyRequest
from app.modules.org.models import Department
from app.modules.settings.service import get_setting
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin"
AUTH = "/api/v1/auth"
TEMP_PASSWORD = "Temp-start-7731"
NEW_PASSWORD = "Fresh-choice-5520"


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _department(db, branch, code, name="Invented Suite"):
    dept = Department(organisation_id=branch.organisation_id, branch_id=branch.id, code=code, name=name)
    db.add(dept)
    db.flush()
    return dept


def _user_body(world, **fields):
    body = {
        "username": "orga.newuser",
        "full_name": "Asha Invented",
        "mobile": "9000077001",
        "email": "asha@example.invalid",
        "role_ids": [world.roles["front_desk"].id],
        "branch_ids": [world.branches[0].id],
        "department_ids": [],
    }
    body.update(fields)
    return body


def _create(client, headers, body):
    return client.post(f"{API}/users", headers={**headers, **_key()}, json=body)


def _active_links(db, model, attr, user_id):
    return {
        getattr(row, attr)
        for row in db.scalars(select(model).where(model.user_id == user_id, model.is_active.is_(True)))
    }


def _audit(db, table, record_id):
    return db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == table, AuditLog.record_id == str(record_id))
        .order_by(AuditLog.id)
    ).all()


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _own_client(app) -> TestClient:
    """A second browser: its own refresh cookie."""
    return TestClient(app, base_url="http://testserver")


# --- AC1: create and edit ---------------------------------------------------------------------


def test_admin_creates_a_user_with_roles_branches_and_departments(client, admin, world, db):
    first, second = world.branches
    d1, d2 = _department(db, first, "DERM"), _department(db, second, "LASR")
    body = _user_body(
        world,
        role_ids=[world.roles["front_desk"].id, world.roles["admin"].id],
        branch_ids=[first.id, second.id],
        default_branch_id=second.id,
        department_ids=[d1.id, d2.id],
        temporary_password=TEMP_PASSWORD,
    )
    r = _create(client, admin, body)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["username"] == "orga.newuser" and out["full_name"] == "Asha Invented"
    assert sorted(out["role_ids"]) == sorted(body["role_ids"])
    assert sorted(out["branch_ids"]) == sorted([first.id, second.id])
    assert out["default_branch_id"] == second.id
    assert sorted(out["department_ids"]) == sorted([d1.id, d2.id])
    assert out["is_blocked"] is False and out["must_change_password"] is True and out["version"] == 1
    assert "password" not in r.text.lower().replace("must_change_password", "")

    user = db.get(AppUser, out["id"])
    assert user.organisation_id == world.organisation.id
    assert _active_links(db, UserRole, "role_id", user.id) == set(body["role_ids"])
    assert _active_links(db, UserDepartment, "department_id", user.id) == {d1.id, d2.id}

    got = client.get(f"{API}/users/{user.id}", headers=admin)
    assert got.status_code == 200 and got.json() == out
    listed = client.get(f"{API}/users", headers=admin).json()
    assert user.id in {u["id"] for u in listed}

    # The new user signs in with the temporary password and is asked to change it.
    me = client.post(f"{AUTH}/login", json={"login": "orga.newuser", "password": TEMP_PASSWORD})
    assert me.status_code == 200 and me.json()["user"]["must_change_password"] is True
    assert me.json()["user"]["active_branch_id"] == second.id

    inserted = _audit(db, "app_user", user.id)[0]
    assert inserted.action == "insert" and inserted.after["password_hash"] == "***"


def test_admin_edits_roles_branches_and_departments(client, admin, world, db):
    first, second = world.branches
    d1, d2 = _department(db, first, "DERM"), _department(db, second, "LASR")
    created = _create(
        client,
        admin,
        _user_body(
            world,
            role_ids=[world.roles["front_desk"].id, world.roles["admin"].id],
            branch_ids=[first.id, second.id],
            department_ids=[d1.id, d2.id],
        ),
    ).json()
    uid = created["id"]

    r = client.patch(
        f"{API}/users/{uid}",
        headers=admin,
        json={
            "version": created["version"],
            "full_name": "Asha Renamed",
            "role_ids": [world.roles["front_desk"].id],
            "branch_ids": [first.id],
            "department_ids": [d1.id],
        },
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["full_name"] == "Asha Renamed" and out["version"] == created["version"] + 1
    assert out["role_ids"] == [world.roles["front_desk"].id]
    assert out["branch_ids"] == [first.id] and out["default_branch_id"] == first.id
    assert out["department_ids"] == [d1.id]

    # Links are deactivated, never deleted (inv#5).
    removed = db.scalar(
        select(UserRole).where(UserRole.user_id == uid, UserRole.role_id == world.roles["admin"].id)
    )
    assert removed is not None and removed.is_active is False
    assert db.scalar(select(UserBranch).where(UserBranch.user_id == uid, UserBranch.branch_id == second.id))
    assert db.scalar(
        select(UserDepartment).where(UserDepartment.user_id == uid, UserDepartment.department_id == d2.id)
    )

    # A change of links alone still moves the version, so an outdated form is refused.
    r = client.patch(
        f"{API}/users/{uid}", headers=admin, json={"version": out["version"], "role_ids": body_roles(world)}
    )
    assert r.status_code == 200 and r.json()["version"] == out["version"] + 1
    r = client.patch(f"{API}/users/{uid}", headers=admin, json={"version": out["version"], "full_name": "X"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_record"
    r = client.patch(f"{API}/users/{uid}", headers=admin, json={"full_name": "X"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "version_required"

    # Re-adding a removed role reactivates the same link row.
    r = client.patch(
        f"{API}/users/{uid}",
        headers=admin,
        json={"version": out["version"] + 1, "role_ids": [world.roles["admin"].id]},
    )
    assert r.status_code == 200, r.text
    rows = db.scalars(
        select(UserRole).where(UserRole.user_id == uid, UserRole.role_id == world.roles["admin"].id)
    ).all()
    assert len(rows) == 1 and rows[0].is_active is True


def body_roles(world):
    return [world.roles["front_desk"].id, world.roles["admin"].id]


def test_department_outside_the_users_branches_is_refused(client, admin, world, db):
    first, second = world.branches
    other = _department(db, second, "LASR")
    r = _create(client, admin, _user_body(world, branch_ids=[first.id], department_ids=[other.id]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "department_outside_branches"

    inside = _department(db, first, "DERM")
    created = _create(client, admin, _user_body(world, branch_ids=[first.id], department_ids=[inside.id]))
    assert created.status_code == 201, created.text
    uid, version = created.json()["id"], created.json()["version"]
    r = client.patch(
        f"{API}/users/{uid}", headers=admin, json={"version": version, "department_ids": [other.id]}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "department_outside_branches"
    # Moving the user off the department's branch without changing departments is refused too.
    r = client.patch(
        f"{API}/users/{uid}", headers=admin, json={"version": version, "branch_ids": [second.id]}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "department_outside_branches"


def test_duplicate_username_and_mobile_are_refused(client, admin, world, other_world):
    taken = world.users["admin"]
    r = _create(client, admin, _user_body(world, username=taken.username.upper()))
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_username"
    r = _create(client, admin, _user_body(world, mobile=taken.mobile))
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_mobile"
    # Unique across the system: another organisation's sign-in names count too.
    foreign = other_world.users["admin"]
    r = _create(client, admin, _user_body(world, username=foreign.username))
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_username"
    r = _create(client, admin, _user_body(world, mobile=foreign.mobile))
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_mobile"

    desk = world.users[f"desk_{world.branches[0].code}"]
    r = client.patch(
        f"{API}/users/{desk.id}", headers=admin, json={"version": desk.version, "username": taken.username}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_username"
    r = client.patch(
        f"{API}/users/{desk.id}", headers=admin, json={"version": desk.version, "mobile": foreign.mobile}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_mobile"


def test_branches_and_default_branch_rules(client, admin, world):
    first, second = world.branches
    r = _create(client, admin, _user_body(world, branch_ids=[]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "branches_required"
    r = _create(client, admin, _user_body(world, branch_ids=[first.id], default_branch_id=second.id))
    assert r.status_code == 422 and r.json()["error"]["code"] == "default_branch_not_assigned"
    r = _create(client, admin, _user_body(world, role_ids=[]))
    assert r.status_code == 422

    # "All branches": no branch list needed.
    r = _create(client, admin, _user_body(world, branch_ids=[], all_branches=True))
    assert r.status_code == 201, r.text
    assert r.json()["all_branches"] is True


def test_repeated_create_with_the_same_key_creates_one_user(client, admin, world, db):
    key = {"Idempotency-Key": uuid.uuid4().hex}
    body = _user_body(world, username="orga.once", mobile="9000077002")
    first = client.post(f"{API}/users", headers={**admin, **key}, json=body)
    again = client.post(f"{API}/users", headers={**admin, **key}, json=body)
    assert first.status_code == 201 and again.status_code == 201, first.text
    assert again.json() == first.json() and again.headers.get("idempotent-replay") == "true"
    assert len(db.scalars(select(AppUser).where(AppUser.username == "orga.once")).all()) == 1
    r = client.post(f"{API}/users", headers=admin, json=body)
    assert r.status_code == 400 and r.json()["error"]["code"] == "idempotency_key_required"


def test_list_filters_by_search_role_and_blocked(client, admin, world, db):
    desk = world.users[f"desk_{world.branches[0].code}"]
    desk.is_blocked = True
    db.flush()
    names = {u["username"] for u in client.get(f"{API}/users", headers=admin, params={"q": "orga1"}).json()}
    assert names == {desk.username}
    by_role = client.get(f"{API}/users", headers=admin, params={"role_id": world.roles["admin"].id}).json()
    assert {u["id"] for u in by_role} == {world.users["admin"].id}
    blocked = client.get(f"{API}/users", headers=admin, params={"blocked": True}).json()
    assert {u["id"] for u in blocked} == {desk.id}


# --- AC2: block and unblock (AC-ACC-02) -------------------------------------------------------


def test_block_cuts_off_token_refresh_and_sign_in_and_unblock_restores(app, client, admin, world, db):
    gen = Synthetic(db, seed=5)
    role = gen.role(world.organisation, "dept_keeper", ["admin.branches.view", "admin.branches.manage"])
    target = gen.user(world.organisation, "orga.keeper", PASSWORD, roles=[role], branches=[world.branches[0]])

    with _own_client(app) as other:
        r = other.post(f"{AUTH}/login", json={"login": "orga.keeper", "password": PASSWORD})
        assert r.status_code == 200
        headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
        made = other.post(
            f"{API}/branches/{world.branches[0].id}/departments",
            headers={**headers, **_key()},
            json={"code": "KEEP", "name": "Keeper Suite"},
        )
        assert made.status_code == 201, made.text

        r = client.post(f"{API}/users/{target.id}/block", headers=admin)
        assert r.status_code == 200, r.text
        assert r.json()["is_blocked"] is True

        assert other.get(f"{AUTH}/me", headers=headers).status_code == 401
        assert other.post(f"{AUTH}/refresh").status_code == 401
        refused = other.post(f"{AUTH}/login", json={"login": "orga.keeper", "password": PASSWORD})
        assert refused.status_code == 401 and refused.json()["error"]["code"] == "account_disabled"

    sessions = db.scalars(select(AuthSession).where(AuthSession.user_id == target.id)).all()
    assert sessions and all(s.revoked_at is not None for s in sessions)

    # Past records still name the user: the row is kept and the record points at them.
    dept = db.get(Department, made.json()["id"])
    assert dept.created_by == target.id
    assert db.scalar(select(AuditLog).where(AuditLog.user_id == target.id, AuditLog.action == "insert"))
    shown = client.get(f"{API}/users/{target.id}", headers=admin).json()
    assert shown["full_name"] == target.full_name and shown["is_blocked"] is True
    change = [a for a in _audit(db, "app_user", target.id) if a.after and "is_blocked" in a.after]
    assert change[-1].before == {"is_blocked": False} and change[-1].after == {"is_blocked": True}

    r = client.post(f"{API}/users/{target.id}/unblock", headers=admin)
    assert r.status_code == 200 and r.json()["is_blocked"] is False
    with _own_client(app) as other:
        assert (
            other.post(f"{AUTH}/login", json={"login": "orga.keeper", "password": PASSWORD}).status_code
            == 200
        )


# --- AC3: no self-block -----------------------------------------------------------------------


def test_administrator_cannot_block_themselves(client, admin, world, db):
    me = world.users["admin"]
    r = client.post(f"{API}/users/{me.id}/block", headers=admin)
    assert r.status_code == 422 and r.json()["error"]["code"] == "cannot_block_self"
    db.refresh(me)
    assert me.is_blocked is False
    assert client.get(f"{AUTH}/me", headers=admin).status_code == 200


# --- AC4: password reset and forced change ----------------------------------------------------


def _pending_routes(app):
    """Every signed-in route except the three a user with a temporary password may call."""
    allowed = {f"{AUTH}/me", f"{AUTH}/logout", f"{AUTH}/change-password"}
    out = []
    # Included routers are nested in FastAPI 0.166; iter_route_contexts gives the full paths.
    for ctx in iter_route_contexts(app.routes):
        route = ctx.original_route
        if not isinstance(route, APIRoute) or ctx.path in allowed:
            continue
        rules = [getattr(d.call, ACCESS_ATTR, None) for d in route.dependant.dependencies]
        if ("public", None) in rules:
            continue
        path = re.sub(r"\{[^}]+\}", "1", ctx.path)
        out.extend((method, path) for method in route.methods)
    return out


def test_reset_password_forces_a_change_before_anything_else(app, client, admin, world, db):
    gen = Synthetic(db, seed=6)
    target = gen.user(
        world.organisation, "orga.second", PASSWORD, roles=[world.roles["admin"]], branches=world.branches,
        all_branches=True,
    )  # fmt: skip
    with _own_client(app) as other:
        old = other.post(f"{AUTH}/login", json={"login": "orga.second", "password": PASSWORD})
        old_headers = {"Authorization": f"Bearer {old.json()['access_token']}"}

        r = client.post(
            f"{API}/users/{target.id}/reset-password",
            headers=admin,
            json={"temporary_password": TEMP_PASSWORD},
        )
        assert r.status_code == 200, r.text
        assert r.json()["must_change_password"] is True

        # The reset ends every session the user held.
        assert other.get(f"{AUTH}/me", headers=old_headers).status_code == 401
        assert (
            other.post(f"{AUTH}/login", json={"login": "orga.second", "password": PASSWORD}).status_code
            == 401
        )

        signed = other.post(f"{AUTH}/login", json={"login": "orga.second", "password": TEMP_PASSWORD})
        assert signed.status_code == 200 and signed.json()["user"]["must_change_password"] is True
        headers = {"Authorization": f"Bearer {signed.json()['access_token']}"}

        assert other.get(f"{AUTH}/me", headers=headers).status_code == 200
        routes = _pending_routes(app)
        assert (("GET", f"{API}/users") in routes) and len(routes) > 10
        for method, path in routes:
            r = other.request(method, path, headers={**headers, **_key()}, json={})
            assert r.status_code == 403, (method, path, r.status_code, r.text)
            assert r.json()["error"]["code"] == "password_change_required", (method, path)

        wrong = other.post(
            f"{AUTH}/change-password", headers=headers, json={"current": "Not-the-one-1", "new": NEW_PASSWORD}
        )
        assert wrong.status_code == 422 and wrong.json()["error"]["code"] == "current_password_incorrect"
        weak = other.post(
            f"{AUTH}/change-password", headers=headers, json={"current": TEMP_PASSWORD, "new": "short"}
        )
        assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password"
        weak = other.post(
            f"{AUTH}/change-password",
            headers=headers,
            json={"current": TEMP_PASSWORD, "new": "onlyletterslong"},
        )
        assert weak.status_code == 422 and weak.json()["error"]["code"] == "weak_password"

        ok = other.post(
            f"{AUTH}/change-password", headers=headers, json={"current": TEMP_PASSWORD, "new": NEW_PASSWORD}
        )
        assert ok.status_code == 204, ok.text
        me = other.get(f"{AUTH}/me", headers=headers)
        assert me.status_code == 200 and me.json()["must_change_password"] is False
        assert other.get(f"{API}/users", headers=headers).status_code == 200

    assert (
        client.post(f"{AUTH}/login", json={"login": "orga.second", "password": TEMP_PASSWORD}).status_code
        == 401
    )
    assert (
        client.post(f"{AUTH}/login", json={"login": "orga.second", "password": NEW_PASSWORD}).status_code
        == 200
    )
    actions = {a.action for a in db.scalars(select(AuditLog).where(AuditLog.record_id == str(target.id)))}
    assert {"password_reset", "password_changed"} <= actions


def test_reset_password_refuses_a_weak_temporary_password(client, admin, world, db):
    desk = world.users[f"desk_{world.branches[0].code}"]
    r = client.post(
        f"{API}/users/{desk.id}/reset-password", headers=admin, json={"temporary_password": "abc"}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "weak_password"
    db.refresh(desk)
    assert desk.must_change_password is False


def test_wrong_current_passwords_lock_the_account_like_sign_in(client, world, db):
    """F-01's lock-out (REQ-ACC-010) also counts wrong current passwords on change-password."""
    attempts = int(get_setting("security.lockout_attempts", organisation_id=world.organisation.id, db=db))
    desk = world.users[f"desk_{world.branches[0].code}"]
    headers = sign_in(client, desk.username)
    url = f"{AUTH}/change-password"
    wrong = {"current": "Not-the-one-1", "new": NEW_PASSWORD}

    # A correct current password before the limit resets the counter, as a successful sign-in does.
    assert client.post(url, headers=headers, json=wrong).status_code == 422
    db.refresh(desk)
    assert desk.failed_sign_ins == 1
    r = client.post(url, headers=headers, json={"current": PASSWORD, "new": "weak"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "weak_password"
    db.refresh(desk)
    assert desk.failed_sign_ins == 0 and desk.locked_until is None

    for _ in range(attempts - 1):
        r = client.post(url, headers=headers, json=wrong)
        assert r.status_code == 422 and r.json()["error"]["code"] == "current_password_incorrect"
    db.refresh(desk)
    assert desk.failed_sign_ins == attempts - 1 and desk.locked_until is None

    r = client.post(url, headers=headers, json=wrong)
    assert r.status_code == 401 and r.json()["error"]["code"] == "account_locked"
    db.refresh(desk)
    assert desk.locked_until is not None

    # Locked: the next call is refused without checking the password, the token no longer works,
    # every session is ended, and sign-in is refused as locked.
    r = client.post(url, headers=headers, json={"current": PASSWORD, "new": NEW_PASSWORD})
    assert r.status_code == 401
    assert client.get(f"{AUTH}/me", headers=headers).status_code == 401
    sessions = db.scalars(select(AuthSession).where(AuthSession.user_id == desk.id)).all()
    assert sessions and all(s.revoked_at is not None for s in sessions)
    r = client.post(f"{AUTH}/login", json={"login": desk.username, "password": PASSWORD})
    assert r.status_code == 401 and r.json()["error"]["code"] == "account_locked"
    actions = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.user_id == desk.id))]
    assert actions.count("password_change_failed") == attempts + 1 and "account_locked" in actions


def test_signed_in_user_changes_their_own_password(app, client, world):
    desk = world.users[f"desk_{world.branches[0].code}"]
    headers = sign_in(client, desk.username)
    r = client.post(
        f"{AUTH}/change-password", headers=headers, json={"current": PASSWORD, "new": NEW_PASSWORD}
    )
    assert r.status_code == 204, r.text
    assert client.get(f"{AUTH}/me", headers=headers).status_code == 200  # this session continues
    assert (
        client.post(f"{AUTH}/login", json={"login": desk.username, "password": PASSWORD}).status_code == 401
    )
    assert (
        client.post(f"{AUTH}/login", json={"login": desk.username, "password": NEW_PASSWORD}).status_code
        == 200
    )
    r = client.post(
        f"{AUTH}/change-password", headers=headers, json={"current": NEW_PASSWORD, "new": NEW_PASSWORD}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "password_unchanged"
    assert (
        client.post(f"{AUTH}/change-password", json={"current": PASSWORD, "new": NEW_PASSWORD}).status_code
        == 401
    )


# --- AC5: no password in clear anywhere -------------------------------------------------------


def test_no_response_log_or_audit_row_holds_a_password(app, client, admin, world, db, caplog):
    caplog.set_level(logging.DEBUG)
    texts = []
    created = _create(client, admin, _user_body(world, temporary_password=TEMP_PASSWORD))
    texts.append(created.text)
    uid = created.json()["id"]
    texts.append(
        client.post(
            f"{API}/users/{uid}/reset-password", headers=admin, json={"temporary_password": TEMP_PASSWORD}
        ).text
    )
    texts.append(
        client.post(
            f"{API}/users/{uid}/reset-password", headers=admin, json={"temporary_password": "weak"}
        ).text
    )
    with _own_client(app) as other:
        signed = other.post(f"{AUTH}/login", json={"login": "orga.newuser", "password": TEMP_PASSWORD})
        texts.append(signed.text)
        headers = {"Authorization": f"Bearer {signed.json()['access_token']}"}
        for body in (
            {"current": "Wrong-guess-123", "new": NEW_PASSWORD},
            {"current": TEMP_PASSWORD, "new": "weakone"},
            {"current": TEMP_PASSWORD, "new": NEW_PASSWORD},
        ):
            texts.append(other.post(f"{AUTH}/change-password", headers=headers, json=body).text)
        texts.append(other.get(f"{AUTH}/me", headers=headers).text)
    texts.append(client.get(f"{API}/users/{uid}", headers=admin).text)
    texts.append(client.get(f"{API}/users", headers=admin).text)

    rows = db.scalars(select(AuditLog)).all()
    texts += [repr((a.before, a.after, a.description, a.reason)) for a in rows]
    texts += [repr(i.response_body) for i in db.scalars(select(IdempotencyRequest)).all()]
    texts += [rec.getMessage() for rec in caplog.records]
    for secret in (TEMP_PASSWORD, NEW_PASSWORD, "Wrong-guess-123", "weakone"):
        leaks = [t for t in texts if secret in t]
        assert not leaks, (secret, leaks[:2])

    hashes = [a for a in _audit(db, "app_user", uid) if a.after and "password_hash" in a.after]
    assert len(hashes) >= 3 and all(a.after["password_hash"] == "***" for a in hashes)
    assert all(a.before is None or a.before.get("password_hash", "***") == "***" for a in hashes)


# --- AC6: isolation and held branches ---------------------------------------------------------


def test_other_organisation_ids_answer_404_on_every_user_route(client, admin, world, other_world, db):
    foreign_user = other_world.users["admin"]
    foreign_role = other_world.roles["front_desk"]
    foreign_branch = other_world.branches[0]
    foreign_dept = _department(db, foreign_branch, "FAR")
    calls = [
        ("get", f"{API}/users/{foreign_user.id}", None),
        ("patch", f"{API}/users/{foreign_user.id}", {"version": 1, "full_name": "Taken Over"}),
        ("post", f"{API}/users/{foreign_user.id}/block", None),
        ("post", f"{API}/users/{foreign_user.id}/unblock", None),
        ("post", f"{API}/users/{foreign_user.id}/reset-password", {"temporary_password": TEMP_PASSWORD}),
        ("post", f"{API}/users", _user_body(world, role_ids=[foreign_role.id])),
        ("post", f"{API}/users", _user_body(world, branch_ids=[foreign_branch.id])),
        ("post", f"{API}/users", _user_body(world, department_ids=[foreign_dept.id])),
    ]
    desk = world.users[f"desk_{world.branches[0].code}"]
    for field, value in (
        ("role_ids", [foreign_role.id]),
        ("branch_ids", [foreign_branch.id]),
        ("department_ids", [foreign_dept.id]),
    ):
        calls.append(("patch", f"{API}/users/{desk.id}", {"version": desk.version, field: value}))
    for method, url, body in calls:
        r = client.request(method, url, headers={**admin, **_key()}, json=body)
        assert r.status_code == 404, (method, url, body, r.status_code, r.text)

    listed = {u["id"] for u in client.get(f"{API}/users", headers=admin).json()}
    assert not listed & {u.id for u in other_world.users.values()}
    db.refresh(foreign_user)
    assert foreign_user.full_name != "Taken Over" and foreign_user.is_blocked is False
    assert foreign_user.must_change_password is False
    assert db.scalar(select(AppUser).where(AppUser.username == "orga.newuser")) is None


def test_administrator_without_all_branches_stays_within_their_branches(client, world, db):
    held, not_held = world.branches
    gen = Synthetic(db, seed=7)
    role = gen.role(world.organisation, "branch_admin", ["admin.users.view", "admin.users.manage"])
    gen.user(world.organisation, "orga.branchadmin", PASSWORD, roles=[role], branches=[held])
    headers = sign_in(client, "orga.branchadmin")
    hidden_dept = _department(db, not_held, "HID")

    r = _create(client, headers, _user_body(world, branch_ids=[held.id, not_held.id]))
    assert r.status_code == 404, r.text
    r = _create(client, headers, _user_body(world, branch_ids=[held.id], department_ids=[hidden_dept.id]))
    assert r.status_code == 404, r.text
    r = _create(client, headers, _user_body(world, branch_ids=[], all_branches=True))
    assert r.status_code == 403 and r.json()["error"]["code"] == "all_branches_not_held"

    other_desk = world.users[f"desk_{not_held.code}"]
    for method, url, body in (
        ("get", f"{API}/users/{other_desk.id}", None),
        ("patch", f"{API}/users/{other_desk.id}", {"version": 1, "full_name": "Changed"}),
        ("post", f"{API}/users/{other_desk.id}/block", None),
        ("post", f"{API}/users/{world.users['admin'].id}/block", None),  # holds every branch
    ):
        r = client.request(method, url, headers=headers, json=body)
        assert r.status_code == 404, (method, url, r.status_code)

    own_desk = world.users[f"desk_{held.code}"]
    listed = {u["id"] for u in client.get(f"{API}/users", headers=headers).json()}
    assert own_desk.id in listed and other_desk.id not in listed and world.users["admin"].id not in listed
    r = client.patch(
        f"{API}/users/{own_desk.id}",
        headers=headers,
        json={"version": own_desk.version, "branch_ids": [not_held.id]},
    )
    assert r.status_code == 404
    r = client.patch(
        f"{API}/users/{own_desk.id}",
        headers=headers,
        json={"version": own_desk.version, "all_branches": True},
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "all_branches_not_held"
    r = _create(client, headers, _user_body(world, branch_ids=[held.id]))
    assert r.status_code == 201, r.text


def test_user_routes_refuse_users_without_the_permission(client, world, db):
    desk = world.users[f"desk_{world.branches[0].code}"]
    view = [("get", f"{API}/users", None), ("get", f"{API}/users/{desk.id}", None)]
    manage = [
        ("post", f"{API}/users", _user_body(world)),
        ("patch", f"{API}/users/{desk.id}", {"version": 1, "full_name": "No"}),
        ("post", f"{API}/users/{desk.id}/block", None),
        ("post", f"{API}/users/{desk.id}/unblock", None),
        ("post", f"{API}/users/{desk.id}/reset-password", {"temporary_password": TEMP_PASSWORD}),
    ]
    desk_headers = sign_in(client, desk.username)
    for method, url, body in view + manage:
        r = client.request(method, url, headers={**desk_headers, **_key()}, json=body)
        assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden", (method, url)

    gen = Synthetic(db, seed=8)
    viewer_role = gen.role(world.organisation, "user_viewer", ["admin.users.view"])
    gen.user(world.organisation, "orga.viewer", PASSWORD, roles=[viewer_role], branches=[], all_branches=True)
    viewer = sign_in(client, "orga.viewer")
    for method, url, _ in view:
        assert client.request(method, url, headers=viewer).status_code == 200, url
    for method, url, body in manage:
        r = client.request(method, url, headers={**viewer, **_key()}, json=body)
        assert r.status_code == 403, (method, url, r.status_code)
    assert client.get(f"{API}/users").status_code == 401
