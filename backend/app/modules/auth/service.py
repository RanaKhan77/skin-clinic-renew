"""Sign-in, refresh and sign-out (REQ-ACC-010 under TR-SEC-02 to TR-SEC-04).

- Sign in by username or mobile and password (Argon2id).
- Repeated failures lock the account for a set time; limits come from the settings registry (F-03).
- Every sign-in, failure and lock-out is written to the audit log.
- Refresh tokens are random, stored only as a digest, and rotated on every refresh.
- A signed-in user changes their own password (F-02-T02); a new password meets the strength
  rule and is stored only as a hash; the change ends the user's other sessions.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotSignedIn, TooManyRequests
from app.core.ratelimit import sign_in_limiter
from app.core.request_context import Actor
from app.core.security import (
    check_password_strength,
    create_access_token,
    hash_password,
    needs_rehash,
    new_refresh_token,
    token_digest,
    verify_password,
)
from app.modules.access.models import AppUser
from app.modules.audit.service import record_event
from app.modules.auth.deps import user_can_sign_in
from app.modules.auth.models import AuthSession
from app.modules.settings.service import get_setting

GENERIC_FAILURE = "Username or password is incorrect."
LOCKED_MESSAGE = (
    "This account is locked after repeated failed sign-ins. Try again later or ask an administrator."
)


@dataclass
class IssuedTokens:
    access_token: str
    access_minutes: int
    refresh_token: str
    refresh_expires_at: datetime
    user: AppUser
    session: AuthSession


def _find_user(db: Session, login: str) -> AppUser | None:
    value = login.strip()
    return db.scalar(
        select(AppUser).where(
            or_(func.lower(AppUser.username) == value.lower(), AppUser.mobile == value),
        )
    )


def _issue(db: Session, user: AppUser, *, ip: str | None, user_agent: str | None) -> IssuedTokens:
    now = datetime.now(UTC)
    refresh = new_refresh_token()
    hours = int(get_setting("security.refresh_token_hours", organisation_id=user.organisation_id, db=db))
    session = AuthSession(
        organisation_id=user.organisation_id,
        user_id=user.id,
        refresh_token_hash=token_digest(refresh),
        expires_at=now + timedelta(hours=hours),
        ip_address=ip,
        user_agent=(user_agent or "")[:300] or None,
    )
    db.add(session)
    db.flush()
    minutes = int(get_setting("security.access_token_minutes", organisation_id=user.organisation_id, db=db))
    access = create_access_token(
        user_id=user.id, session_id=session.id, organisation_id=user.organisation_id, minutes=minutes
    )
    return IssuedTokens(access, minutes, refresh, session.expires_at, user, session)


def _user_event(
    db: Session, user: AppUser, action: str, *, ip: str | None, after: dict[str, str] | None = None
) -> None:
    record_event(
        db,
        action,
        organisation_id=user.organisation_id,
        user_id=user.id,
        ip_address=ip,
        table_name="app_user",
        record_id=user.id,
        after=after,
    )


def _refuse_if_locked(db: Session, user: AppUser, now: datetime, *, ip: str | None, action: str) -> None:
    """A locked account is refused before any password is checked (REQ-ACC-010)."""
    if user.locked_until is not None and user.locked_until > now:
        _user_event(db, user, action, ip=ip)
        db.commit()
        raise NotSignedIn(LOCKED_MESSAGE, code="account_locked")


def _count_failed_password(db: Session, user: AppUser, now: datetime, *, ip: str | None, action: str) -> bool:
    """One wrong password (sign-in or change-password): counts toward the lock-out and locks the
    account on reaching the set number of attempts. Returns True when this attempt locked it.
    The caller commits."""
    org = user.organisation_id
    attempts = int(get_setting("security.lockout_attempts", organisation_id=org, db=db))
    user.failed_sign_ins += 1
    _user_event(db, user, action, ip=ip)
    if user.failed_sign_ins < attempts:
        return False
    minutes = int(get_setting("security.lockout_minutes", organisation_id=org, db=db))
    user.locked_until = now + timedelta(minutes=minutes)
    user.failed_sign_ins = 0
    _user_event(db, user, "account_locked", ip=ip, after={"locked_until": user.locked_until.isoformat()})
    return True


def sign_in(
    db: Session, login: str, password: str, *, ip: str | None, user_agent: str | None
) -> IssuedTokens:
    per_minute = int(get_setting("security.sign_in_attempts_per_minute"))
    if not sign_in_limiter.allow(f"ip:{ip}", per_minute):
        raise TooManyRequests("Too many sign-in attempts. Please wait a minute and try again.")

    now = datetime.now(UTC)
    user = _find_user(db, login)
    password_ok = verify_password(password, user.password_hash if user else None)

    if user is None:
        # Nothing to lock; the attempt is still recorded without the typed login (no personal data).
        record_event(db, "sign_in_failed", organisation_id=None, ip_address=ip, description="unknown login")
        db.commit()
        raise NotSignedIn(GENERIC_FAILURE, code="sign_in_failed")

    # Re-read the row under a lock so concurrent sign-ins to one account take turns: neither is
    # refused as an edit conflict and no failed attempt is lost from the lock-out count.
    db.refresh(user, with_for_update=True)
    org = user.organisation_id
    db.info["audit_disabled"] = True  # counters below are recorded as explicit events, not row diffs
    try:
        _refuse_if_locked(db, user, now, ip=ip, action="sign_in_refused_locked")

        if not password_ok:
            _count_failed_password(db, user, now, ip=ip, action="sign_in_failed")
            db.commit()
            raise NotSignedIn(GENERIC_FAILURE, code="sign_in_failed")

        if not user_can_sign_in(user, now):
            record_event(
                db,
                "sign_in_refused_inactive",
                organisation_id=org,
                user_id=user.id,
                ip_address=ip,
                table_name="app_user",
                record_id=user.id,
            )
            db.commit()
            raise NotSignedIn(
                "This account cannot sign in. Please contact an administrator.", code="account_disabled"
            )

        user.failed_sign_ins = 0
        user.locked_until = None
        user.last_sign_in_at = now
        if user.password_hash and needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        issued = _issue(db, user, ip=ip, user_agent=user_agent)
        record_event(
            db,
            "sign_in",
            organisation_id=org,
            user_id=user.id,
            ip_address=ip,
            table_name="app_user",
            record_id=user.id,
        )
        db.commit()
        return issued
    finally:
        db.info.pop("audit_disabled", None)


def refresh(
    db: Session, refresh_token: str | None, *, ip: str | None, user_agent: str | None
) -> IssuedTokens:
    if not refresh_token:
        raise NotSignedIn("Please sign in.")
    now = datetime.now(UTC)
    session = db.scalar(
        select(AuthSession).where(AuthSession.refresh_token_hash == token_digest(refresh_token))
    )
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        raise NotSignedIn("Your session has ended. Please sign in again.")
    user = db.get(AppUser, session.user_id)
    if user is None or not user_can_sign_in(user, now):
        session.revoked_at = now
        session.revoked_reason = "user_disabled"
        db.commit()
        raise NotSignedIn("Your session has ended. Please sign in again.")
    # Rotate: the old refresh token stops working; the session keeps its absolute expiry.
    new_token = new_refresh_token()
    session.refresh_token_hash = token_digest(new_token)
    session.last_used_at = now
    minutes = int(get_setting("security.access_token_minutes", organisation_id=user.organisation_id, db=db))
    access = create_access_token(
        user_id=user.id, session_id=session.id, organisation_id=user.organisation_id, minutes=minutes
    )
    db.commit()
    return IssuedTokens(access, minutes, new_token, session.expires_at, user, session)


def sign_out(db: Session, session_id: int, *, user_id: int, organisation_id: int, ip: str | None) -> None:
    session = db.get(AuthSession, session_id)
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        session.revoked_reason = "signed_out"
    record_event(
        db,
        "sign_out",
        organisation_id=organisation_id,
        user_id=user_id,
        ip_address=ip,
        table_name="app_user",
        record_id=user_id,
    )
    db.commit()


def revoke_all_sessions(db: Session, user_id: int, reason: str, *, keep_session_id: int | None = None) -> int:
    """Used when a user is blocked or their password changes (F-02): every device loses access at
    once, except ``keep_session_id`` (the session that changed its own password)."""
    now = datetime.now(UTC)
    query = select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if keep_session_id is not None:
        query = query.where(AuthSession.id != keep_session_id)
    sessions = db.scalars(query).all()
    for s in sessions:
        s.revoked_at = now
        s.revoked_reason = reason
    return len(sessions)


def check_new_password(password: str, organisation_id: int, *, field: str, db: Session | None = None) -> None:
    """TR-SEC-02 strength rule for a new or temporary password; the minimum length is a setting."""
    min_length = int(get_setting("security.password_min_length", organisation_id=organisation_id, db=db))
    problem = check_password_strength(password, min_length=min_length)
    if problem:
        raise AppError(problem, code="weak_password", status_code=422, field=field)


def change_password(db: Session, actor: Actor, current: str, new: str) -> None:
    """The signed-in user changes their own password; clears a pending forced change.

    A wrong current password counts toward F-01's lock-out exactly as a failed sign-in does; the
    attempt that locks the account also ends every session. A locked account is refused without
    checking the password; a correct current password resets the counter.
    """
    assert actor.user_id is not None
    user = db.get(AppUser, actor.user_id)
    assert user is not None
    ip = actor.ip_address
    now = datetime.now(UTC)
    # Same row lock as sign-in, so concurrent attempts are all counted.
    db.refresh(user, with_for_update=True)
    db.info["audit_disabled"] = True  # counters are recorded as explicit events, not row diffs
    try:
        _refuse_if_locked(db, user, now, ip=ip, action="password_change_refused_locked")
        if not verify_password(current, user.password_hash):
            locked = _count_failed_password(db, user, now, ip=ip, action="password_change_failed")
            if locked:
                revoke_all_sessions(db, user.id, "account_locked")
            db.commit()
            if locked:
                raise NotSignedIn(LOCKED_MESSAGE, code="account_locked")
            raise AppError(
                "The current password is incorrect.",
                code="current_password_incorrect",
                status_code=422,
                field="current",
            )
        if user.failed_sign_ins:
            user.failed_sign_ins = 0
            db.commit()
    finally:
        db.info.pop("audit_disabled", None)

    check_new_password(new, user.organisation_id, field="new", db=db)
    if verify_password(new, user.password_hash):
        raise AppError(
            "Choose a password different from the current one.",
            code="password_unchanged",
            status_code=422,
            field="new",
        )
    user.password_hash = hash_password(new)
    user.must_change_password = False
    revoke_all_sessions(db, user.id, "password_changed", keep_session_id=actor.session_id)
    _user_event(db, user, "password_changed", ip=ip)
    db.commit()
