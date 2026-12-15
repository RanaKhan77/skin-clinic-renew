"""Sign-in, refresh and sign-out (REQ-ACC-010 under TR-SEC-02 to TR-SEC-04).

- Sign in by username or mobile and password (Argon2id).
- Repeated failures lock the account for a set time; limits come from settings (STUB(F-03)).
- Every sign-in, failure and lock-out is written to the audit log.
- Refresh tokens are random, stored only as a digest, and rotated on every refresh.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotSignedIn, TooManyRequests
from app.core.ratelimit import sign_in_limiter
from app.core.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    new_refresh_token,
    token_digest,
    verify_password,
)
from app.core.settings_stub import get_setting
from app.modules.access.models import AppUser
from app.modules.audit.service import record_event
from app.modules.auth.deps import user_can_sign_in
from app.modules.auth.models import AuthSession

GENERIC_FAILURE = "Username or password is incorrect."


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
    hours = int(get_setting("security.refresh_token_hours", organisation_id=user.organisation_id))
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
    minutes = int(get_setting("security.access_token_minutes", organisation_id=user.organisation_id))
    access = create_access_token(
        user_id=user.id, session_id=session.id, organisation_id=user.organisation_id, minutes=minutes
    )
    return IssuedTokens(access, minutes, refresh, session.expires_at, user, session)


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
        if user.locked_until is not None and user.locked_until > now:
            record_event(
                db,
                "sign_in_refused_locked",
                organisation_id=org,
                user_id=user.id,
                ip_address=ip,
                table_name="app_user",
                record_id=user.id,
            )
            db.commit()
            raise NotSignedIn(
                "This account is locked after repeated failed sign-ins. "
                "Try again later or ask an administrator.",
                code="account_locked",
            )

        if not password_ok:
            attempts = int(get_setting("security.lockout_attempts", organisation_id=org))
            user.failed_sign_ins += 1
            record_event(
                db,
                "sign_in_failed",
                organisation_id=org,
                user_id=user.id,
                ip_address=ip,
                table_name="app_user",
                record_id=user.id,
            )
            if user.failed_sign_ins >= attempts:
                minutes = int(get_setting("security.lockout_minutes", organisation_id=org))
                user.locked_until = now + timedelta(minutes=minutes)
                user.failed_sign_ins = 0
                record_event(
                    db,
                    "account_locked",
                    organisation_id=org,
                    user_id=user.id,
                    ip_address=ip,
                    table_name="app_user",
                    record_id=user.id,
                    after={"locked_until": user.locked_until.isoformat()},
                )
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
    minutes = int(get_setting("security.access_token_minutes", organisation_id=user.organisation_id))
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


def revoke_all_sessions(db: Session, user_id: int, reason: str) -> int:
    """Used when a user is blocked (F-02): every device loses access at once."""
    now = datetime.now(UTC)
    sessions = db.scalars(
        select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    ).all()
    for s in sessions:
        s.revoked_at = now
        s.revoked_reason = reason
    return len(sessions)
