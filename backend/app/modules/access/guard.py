"""Lock-out guard (F-02-T03; PRD req. 9).

No change to roles, grants, a user's roles or blocking may leave an organisation without an
active, unblocked, non-system user who holds, through active roles and active grants, every code
in ``ADMIN_CODES``. Changes run inside ``admin_must_remain``: a savepoint that is flushed, checked
and undone with 409 ``last_administrator`` when the check fails, so the database is unchanged.
The organisation row is locked first (``SELECT ... FOR NO KEY UPDATE``), so concurrent guarded changes in
one organisation are serialised and each check sees the changes committed before it.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.modules.access.models import AppUser, Permission, Role, RolePermission, UserRole
from app.modules.org.models import Organisation

ADMIN_CODES = ("admin.users.manage", "admin.roles.manage")


def administrator_ids(db: Session, organisation_id: int) -> set[int]:
    """Users of the organisation who can still manage users and roles."""
    rows = db.scalars(
        select(AppUser.id)
        .join(UserRole, UserRole.user_id == AppUser.id)
        .join(Role, Role.id == UserRole.role_id)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(
            AppUser.organisation_id == organisation_id,
            AppUser.is_active.is_(True),
            AppUser.is_blocked.is_(False),
            AppUser.is_system.is_(False),
            UserRole.is_active.is_(True),
            Role.is_active.is_(True),
            Role.organisation_id == organisation_id,
            RolePermission.is_active.is_(True),
            Permission.is_active.is_(True),
            Permission.code.in_(ADMIN_CODES),
        )
        .group_by(AppUser.id)
        .having(func.count(func.distinct(Permission.code)) == len(ADMIN_CODES))
    )
    return set(rows)


def lock_organisation(db: Session, organisation_id: int) -> None:
    """Hold the organisation row's lock for the rest of the transaction. Guarded changes in one
    organisation then run one after another, so two of them cannot each count the other's
    administrator and both commit (write-skew under READ COMMITTED; Verify repair R2).

    FOR NO KEY UPDATE conflicts with itself but not with the FOR KEY SHARE lock that every insert
    of a row referring to the organisation takes (sessions, audit rows), so ordinary requests
    never deadlock with a guarded change."""
    db.execute(
        select(Organisation.id).where(Organisation.id == organisation_id).with_for_update(key_share=True)
    )


def assert_admin_remains(db: Session, organisation_id: int) -> None:
    lock_organisation(db, organisation_id)
    db.flush()
    if not administrator_ids(db, organisation_id):
        raise Conflict(
            "This change would leave no one able to manage users and roles.", code="last_administrator"
        )


@contextmanager
def admin_must_remain(db: Session, organisation_id: int) -> Iterator[None]:
    """Run a change in a savepoint; refuse it and undo it if no administrator remains. The
    organisation lock is taken before the change, so every guarded change locks in one order."""
    lock_organisation(db, organisation_id)
    with db.begin_nested():
        yield
        assert_admin_remains(db, organisation_id)
