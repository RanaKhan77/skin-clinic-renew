"""Resolve the signed-in actor for a request (TR-BE-05, TR-SEC-03, REQ-ACC-004)."""

from datetime import UTC, datetime

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import Forbidden, NotSignedIn
from app.core.request_context import Actor
from app.core.security import decode_access_token
from app.modules.access.models import AppUser, Permission, Role, RolePermission, UserBranch, UserRole
from app.modules.auth.models import AuthSession
from app.modules.org.models import Branch

BRANCH_HEADER = "x-branch-id"


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def load_permissions(db: Session, user_id: int) -> frozenset[str]:
    rows = db.scalars(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(
            UserRole.user_id == user_id,
            UserRole.is_active.is_(True),
            Role.is_active.is_(True),
            RolePermission.is_active.is_(True),
            Permission.is_active.is_(True),
        )
    )
    return frozenset(rows)


def load_branches(db: Session, user: AppUser) -> tuple[frozenset[int], int | None]:
    """Branches the user may see, and their default branch."""
    query = select(Branch.id).where(
        Branch.organisation_id == user.organisation_id, Branch.is_active.is_(True)
    )
    if user.all_branches:
        ids = frozenset(db.scalars(query))
        default = db.scalar(
            select(UserBranch.branch_id).where(UserBranch.user_id == user.id, UserBranch.is_default.is_(True))
        )
        return ids, default if default in ids else (min(ids) if ids else None)
    rows = db.execute(
        select(UserBranch.branch_id, UserBranch.is_default)
        .join(Branch, Branch.id == UserBranch.branch_id)
        .where(UserBranch.user_id == user.id, UserBranch.is_active.is_(True), Branch.is_active.is_(True))
    ).all()
    ids = frozenset(r.branch_id for r in rows)
    default = next((r.branch_id for r in rows if r.is_default), min(ids) if ids else None)
    return ids, default


def user_can_sign_in(user: AppUser, now: datetime) -> bool:
    return (
        user.is_active
        and not user.is_blocked
        and not user.is_system
        and (user.locked_until is None or user.locked_until <= now)
    )


def get_actor(request: Request, db: Session = Depends(get_db)) -> Actor:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise NotSignedIn("Please sign in.")
    claims = decode_access_token(header[7:].strip())
    if claims is None:
        raise NotSignedIn("Your session has ended. Please sign in again.")

    now = datetime.now(UTC)
    session = db.get(AuthSession, int(claims["sid"]))
    user = db.get(AppUser, int(claims["sub"]))
    if (
        session is None
        or user is None
        or session.user_id != user.id
        or session.revoked_at is not None
        or session.expires_at <= now
        or not user_can_sign_in(user, now)
    ):
        raise NotSignedIn("Your session has ended. Please sign in again.")

    branch_ids, default_branch = load_branches(db, user)
    active_branch = default_branch
    requested = request.headers.get(BRANCH_HEADER)
    if requested:
        if not requested.isdigit() or int(requested) not in branch_ids:
            raise Forbidden("You do not have access to this branch.", code="branch_forbidden")
        active_branch = int(requested)

    actor = Actor(
        user_id=user.id,
        organisation_id=user.organisation_id,
        branch_ids=branch_ids,
        all_branches=user.all_branches,
        active_branch_id=active_branch,
        permissions=load_permissions(db, user.id),
        session_id=session.id,
        ip_address=client_ip(request),
        must_change_password=user.must_change_password,
    )
    db.info["actor"] = actor
    request.state.user_id = user.id
    return actor
