"""Notification service (F-21-T01; REQ-NTF-001, Master PRD §9).

``notify`` is what later features call when their event happens; F-21 itself raises no event.
It addresses named users, or a role within a branch (by default the kind's own role), and writes
one row per recipient. Only active, unblocked, non-system users of the organisation who can see
the branch receive one, so a notification never lands where its recipient cannot read it.

The bell reads go through ``scoped`` and the recipient: a user sees only their own notifications,
in their organisation and branches (inv#2). Marking read is safe to repeat.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Select, exists, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser, Role, UserBranch, UserRole
from app.modules.notifications.kinds import KINDS
from app.modules.notifications.models import LINK_LEN, TITLE_LEN, Notification
from app.modules.org.models import Branch
from app.modules.settings.service import get_setting

SWITCH = "notifications.in_app_enabled"


def enabled(organisation_id: int, db: Session | None = None) -> bool:
    """The organisation's switch for the in-app bell (a feature the current application lacks)."""
    return bool(get_setting(SWITCH, organisation_id=organisation_id, db=db))


# One leading "/" (not "//"), then only the printable ASCII characters of a URL path, query and
# fragment. No whitespace or control character: browsers drop tab, CR and LF before resolving a URL,
# so "/\t/x.example" would open another site. No backslash, which browsers read as "/".
_IN_APP_PATH = re.compile(r"/(?!/)[A-Za-z0-9\-._~!$&'()*+,;=:@%/?#]*")


def _check_link(link: str | None) -> str | None:
    """A screen path inside the application: starts with one '/', never another site."""
    if link is None:
        return None
    if len(link) > LINK_LEN or not _IN_APP_PATH.fullmatch(link):
        raise ValueError("A notification link must be a path inside the application, such as /admin/users")
    return link


def _recipients(
    db: Session, organisation_id: int, branch_id: int, user_ids: Iterable[int], role: str | None
) -> list[int]:
    can_see_branch = or_(
        AppUser.all_branches.is_(True),
        exists(
            select(UserBranch.id).where(
                UserBranch.user_id == AppUser.id,
                UserBranch.branch_id == branch_id,
                UserBranch.is_active.is_(True),
            )
        ),
    )
    eligible = select(AppUser.id).where(
        AppUser.organisation_id == organisation_id,
        AppUser.is_active.is_(True),
        AppUser.is_blocked.is_(False),
        AppUser.is_system.is_(False),
        can_see_branch,
    )
    found: set[int] = set()
    ids = set(user_ids)
    if ids:
        found.update(db.scalars(eligible.where(AppUser.id.in_(ids))))
    if role is not None:
        found.update(
            db.scalars(
                eligible.join(UserRole, UserRole.user_id == AppUser.id)
                .join(Role, Role.id == UserRole.role_id)
                .where(
                    Role.organisation_id == organisation_id,
                    Role.code == role,
                    Role.is_active.is_(True),
                    UserRole.is_active.is_(True),
                )
            )
        )
    return sorted(found)


def notify(
    db: Session,
    *,
    organisation_id: int,
    branch_id: int,
    kind: str,
    title: str,
    user_ids: Iterable[int] = (),
    role: str | None = None,
    record_table: str | None = None,
    record_id: str | int | None = None,
    link: str | None = None,
) -> list[Notification]:
    """Write one notification per recipient and return them (not committed; the caller's
    transaction commits them with the event that raised them).

    Recipients: ``user_ids`` and the users holding ``role`` in the branch. With neither, the kind's
    own role. Raises ValueError for an unknown kind or role, an empty title, a link outside the
    application, a branch of another organisation or an inactive branch. With the organisation's
    switch off, it checks the same and stores nothing.
    """
    spec = KINDS.get(kind)
    if spec is None:
        raise ValueError(f"Unknown notification kind {kind!r}: declare it in notifications/kinds.py")
    title = (title or "").strip()
    if not title or len(title) > TITLE_LEN:
        raise ValueError(f"A notification needs a title of 1 to {TITLE_LEN} characters")
    link = _check_link(link)
    branch = db.get(Branch, branch_id)
    if branch is None or branch.organisation_id != organisation_id:
        raise ValueError("The branch does not belong to this organisation")
    if not branch.is_active:
        raise ValueError("The branch is inactive")
    ids = list(user_ids)
    if role is None and not ids:
        role = spec.role
    if role is not None:
        known = db.scalar(
            select(Role.id).where(Role.organisation_id == organisation_id, Role.code == role).limit(1)
        )
        if known is None:
            raise ValueError(f"Unknown role {role!r} in this organisation")

    if not enabled(organisation_id, db):
        return []
    rows = [
        Notification(
            organisation_id=organisation_id,
            branch_id=branch_id,
            recipient_user_id=user_id,
            kind=kind,
            title=title,
            record_table=record_table,
            record_id=str(record_id) if record_id is not None else None,
            link=link,
        )
        for user_id in _recipients(db, organisation_id, branch_id, ids, role)
    ]
    db.add_all(rows)
    db.flush()
    return rows


# --- The bell --------------------------------------------------------------------------------------


def _mine(actor: Actor) -> Select[Notification]:
    return scoped(select(Notification), Notification, actor).where(
        Notification.recipient_user_id == actor.user_id, Notification.is_active.is_(True)
    )


def _unread_ids(actor: Actor) -> Select[int]:
    return scoped(select(Notification.id), Notification, actor).where(
        Notification.recipient_user_id == actor.user_id,
        Notification.is_active.is_(True),
        Notification.read_at.is_(None),
    )


@dataclass
class Page:
    items: Sequence[Notification]
    total: int
    unread: int
    page: int
    page_size: int


def unread_count(db: Session, actor: Actor) -> int:
    if not enabled(actor.organisation_id, db):
        return 0
    return db.scalar(select(func.count()).select_from(_unread_ids(actor).subquery())) or 0


def list_mine(db: Session, actor: Actor, *, page: int, page_size: int) -> Page:
    """Unread first, then newest first. Empty while the switch is off."""
    if not enabled(actor.organisation_id, db):
        return Page([], 0, 0, page, page_size)
    query = _mine(actor)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = db.scalars(
        query.order_by(
            Notification.read_at.is_not(None), Notification.created_at.desc(), Notification.id.desc()
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page(items, total, unread_count(db, actor), page, page_size)


def mark_read(db: Session, actor: Actor, notification_id: int) -> Notification:
    """Mark one of the user's own notifications read. Another user's or organisation's answers 404.
    While the switch is off it changes nothing, as the list and the count show nothing."""
    row = db.scalar(_mine(actor).where(Notification.id == notification_id))
    if row is None:
        raise NotFound("Notification not found.")
    if row.read_at is None and enabled(actor.organisation_id, db):
        row.read_at = datetime.now(UTC)
        db.flush()
    return row


def mark_all_read(db: Session, actor: Actor) -> int:
    """Mark every unread notification of the user read; returns how many changed."""
    if not enabled(actor.organisation_id, db):
        return 0
    result = db.execute(
        update(Notification)
        .where(Notification.id.in_(_unread_ids(actor).scalar_subquery()))
        .values(read_at=func.now(), updated_at=func.now(), version=Notification.version + 1)
        .execution_options(synchronize_session=False)
    )
    db.flush()
    return int(getattr(result, "rowcount", 0) or 0)
