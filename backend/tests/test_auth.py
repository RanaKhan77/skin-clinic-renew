"""Sign-in, lock-out, refresh and sign-out (F-01-T03; REQ-ACC-010 under TR-SEC-02 to TR-SEC-04)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.core.errors import NotSignedIn
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from app.modules.auth import service
from app.modules.auth.routes import REFRESH_COOKIE
from app.modules.settings.service import get_setting
from tests.conftest import PASSWORD, sign_in

LOGIN = "/api/v1/auth/login"


def _actions(db, user_id):
    return [
        a.action
        for a in db.scalars(select(AuditLog).where(AuditLog.user_id == user_id).order_by(AuditLog.id))
    ]


def test_sign_in_returns_token_profile_and_httponly_cookie(client, world, db):
    admin = world.users["admin"]
    r = client.post(LOGIN, json={"login": admin.username, "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"] and body["token_type"] == "bearer"
    assert body["user"]["username"] == admin.username
    assert set(body["user"]["permissions"]) >= {"audit.view"}
    assert len(body["user"]["branches"]) == 2
    cookie = r.headers["set-cookie"]
    assert REFRESH_COOKIE in cookie and "HttpOnly" in cookie and "samesite=strict" in cookie.lower()
    assert "Path=/api/v1/auth" in cookie
    assert "sign_in" in _actions(db, admin.id)
    db.refresh(admin)
    assert admin.last_sign_in_at is not None


def test_password_is_stored_only_as_argon2_hash(world):
    h = world.users["admin"].password_hash
    assert h is not None and h.startswith("$argon2id$") and PASSWORD not in h


def test_sign_in_by_mobile(client, world):
    user = world.users["admin"]
    r = client.post(LOGIN, json={"login": user.mobile, "password": PASSWORD})
    assert r.status_code == 200


def test_username_is_case_insensitive(client, world):
    r = client.post(LOGIN, json={"login": world.users["admin"].username.upper(), "password": PASSWORD})
    assert r.status_code == 200


def test_wrong_password_and_unknown_user_get_the_same_answer(client, world):
    a = client.post(LOGIN, json={"login": world.users["admin"].username, "password": "wrong-pass-1"})
    b = client.post(LOGIN, json={"login": "nobody.here", "password": "wrong-pass-1"})
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["message"] == b.json()["error"]["message"]
    assert a.json()["error"]["code"] == "sign_in_failed"


def test_lockout_after_set_attempts_then_correct_password_refused(client, world, db):
    user = world.users["desk_ORGA1"]
    attempts = get_setting("security.lockout_attempts")
    for _ in range(attempts):
        r = client.post(LOGIN, json={"login": user.username, "password": "wrong-pass-1"})
        assert r.status_code == 401
    r = client.post(LOGIN, json={"login": user.username, "password": PASSWORD})
    assert r.status_code == 401 and r.json()["error"]["code"] == "account_locked"
    actions = _actions(db, user.id)
    assert actions.count("sign_in_failed") == attempts
    assert "account_locked" in actions and "sign_in_refused_locked" in actions


def test_lock_expires(client, world, db):
    user = world.users["desk_ORGA1"]
    user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
    db.flush()
    assert client.post(LOGIN, json={"login": user.username, "password": PASSWORD}).status_code == 200


def test_blocked_inactive_and_system_users_cannot_sign_in(client, world, db):
    user = world.users["desk_ORGA1"]
    for field, value in (("is_blocked", True), ("is_active", False), ("is_system", True)):
        setattr(user, field, value)
        db.flush()
        r = client.post(LOGIN, json={"login": user.username, "password": PASSWORD})
        assert r.status_code == 401 and r.json()["error"]["code"] == "account_disabled", field
        setattr(user, field, not value)
        db.flush()


def test_user_without_password_cannot_sign_in(client, world, db):
    user = world.users["desk_ORGA1"]
    user.password_hash = None
    db.flush()
    assert client.post(LOGIN, json={"login": user.username, "password": PASSWORD}).status_code == 401


def test_sign_in_is_rate_limited_per_address(client, world):
    limit = get_setting("security.sign_in_attempts_per_minute")
    codes = [
        client.post(LOGIN, json={"login": "nobody.here", "password": "x"}).status_code
        for _ in range(limit + 1)
    ]
    assert codes[-1] == 429 and set(codes[:-1]) == {401}


def test_me_requires_a_token(client, world):
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_signed_in"
    r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401


def test_refresh_rotates_the_cookie(client, world):
    sign_in(client, world.users["admin"].username)
    first = client.cookies.get(REFRESH_COOKIE)
    r = client.post("/api/v1/auth/refresh")
    assert r.status_code == 200 and r.json()["access_token"]
    second = client.cookies.get(REFRESH_COOKIE)
    assert second and second != first
    client.cookies.set(REFRESH_COOKIE, first, path="/api/v1/auth")
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_sign_out_ends_the_session_at_once(client, world, db):
    headers = sign_in(client, world.users["admin"].username)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert "sign_out" in _actions(db, world.users["admin"].id)


def test_blocking_a_user_cuts_off_an_existing_token(client, world, db):
    user = world.users["admin"]
    headers = sign_in(client, user.username)
    user.is_blocked = True
    db.flush()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_failed_sign_in_audit_never_stores_the_password(client, world, db):
    client.post(LOGIN, json={"login": world.users["admin"].username, "password": "Secret-typed-1"})
    for row in db.scalars(select(AuditLog)):
        assert "Secret-typed-1" not in str(row.after) + str(row.before) + str(row.description)
    assert db.scalar(select(AppUser).where(AppUser.id == world.users["admin"].id)).failed_sign_ins == 1


def _bump_behind_the_session(db, user, failed: int) -> None:
    """Change the row as another sign-in would, leaving this session's copy of the user stale."""
    db.execute(
        text("UPDATE app_user SET failed_sign_ins = :n, version = version + 1 WHERE id = :id"),
        {"n": failed, "id": user.id},
    )


def test_sign_in_after_another_sign_in_changed_the_row_is_not_a_conflict(db, world):
    user = world.users["admin"]
    _bump_behind_the_session(db, user, 0)
    issued = service.sign_in(db, user.username, PASSWORD, ip="198.51.100.7", user_agent="test")
    assert issued.user.id == user.id


def test_failed_attempts_from_concurrent_sign_ins_are_all_counted(db, world):
    user = world.users["admin"]
    _bump_behind_the_session(db, user, 2)
    with pytest.raises(NotSignedIn):
        service.sign_in(db, user.username, "wrong-pass-1", ip="198.51.100.7", user_agent="test")
    db.refresh(user)
    assert user.failed_sign_ins == 3
