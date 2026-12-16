"""Users, blocking and password reset (F-02-T02; REQ-ACC-002, REQ-ACC-006; PRD req. 4-6, 15).

- Users are read through ``scoped`` to the actor's organisation; system accounts are not managed
  here. An administrator without "all branches" sees and manages only users who hold at least one
  of their branches and none outside them, and assigns only branches they hold: anything else
  answers 404 (inv#2).
- Roles, branches and departments sent for a user are looked up in the actor's organisation and
  branches (404 otherwise); departments must belong to one of the user's branches.
- Link rows (roles, branches, departments) are deactivated, never deleted (inv#5); a change of
  links moves the user's ``version`` so an outdated form is refused (inv#11).
- Blocking and a password reset end every session at once; temporary passwords are checked
  against the strength rule and stored only as a hash (inv#7). Audit rows come from the session
  hook (``password_hash`` masked) plus explicit ``password_reset`` events (inv#6).
- A change of a user's roles and a block run under the lock-out guard (``guard.py``, F-02-T03).
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import ensure_visible, scoped
from app.core.security import hash_password
from app.core.versioning import check_version
from app.modules.access.guard import admin_must_remain
from app.modules.access.models import AppUser, Role, UserBranch, UserDepartment, UserRole
from app.modules.access.schemas import UserCreate, UserOut, UserUpdate
from app.modules.audit.service import record_event
from app.modules.auth.service import check_new_password, revoke_all_sessions
from app.modules.org import service as org_service
from app.modules.org.models import Branch

USER_FIELDS = ("username", "full_name", "mobile", "email", "all_branches")


def _invalid(message: str, code: str, field: str) -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


# --- Reading ------------------------------------------------------------------------------------


def _user_query(actor: Actor) -> Select[AppUser]:
    query = scoped(select(AppUser), AppUser, actor).where(AppUser.is_system.is_(False))
    if not actor.all_branches:
        # A branch-limited administrator sees a user only when the user holds at least one of the
        # administrator's branches and none outside them. A user with no active link to an active
        # branch belongs to no administrator's branches: only an all-branches administrator sees
        # them (inv#2; T2 review finding F2).
        def held_link(*conditions: Any) -> Any:
            return (
                select(UserBranch.id)
                .join(Branch, Branch.id == UserBranch.branch_id)
                .where(
                    UserBranch.user_id == AppUser.id,
                    UserBranch.is_active.is_(True),
                    Branch.is_active.is_(True),
                    *conditions,
                )
                .exists()
            )

        query = query.where(
            AppUser.all_branches.is_(False),
            held_link(UserBranch.branch_id.in_(actor.branch_ids)),
            ~held_link(UserBranch.branch_id.not_in(actor.branch_ids)),
        )
    return query


def get_user(db: Session, actor: Actor, user_id: int) -> AppUser:
    user = db.scalar(_user_query(actor).where(AppUser.id == user_id))
    if user is None:
        raise NotFound("Record not found.")
    ensure_visible(user, actor)
    return user


def list_users(
    db: Session,
    actor: Actor,
    *,
    q: str | None = None,
    role_id: int | None = None,
    blocked: bool | None = None,
) -> list[UserOut]:
    query = _user_query(actor)
    if q:
        query = query.where(
            AppUser.username.icontains(q, autoescape=True)
            | AppUser.full_name.icontains(q, autoescape=True)
            | AppUser.mobile.icontains(q, autoescape=True)
        )
    if role_id is not None:
        query = query.where(
            select(UserRole.id)
            .where(UserRole.user_id == AppUser.id, UserRole.role_id == role_id, UserRole.is_active.is_(True))
            .exists()
        )
    if blocked is not None:
        query = query.where(AppUser.is_blocked.is_(blocked))
    users = db.scalars(query.order_by(AppUser.full_name, AppUser.id)).all()
    return to_out(db, users)


def to_out(db: Session, users: Sequence[AppUser]) -> list[UserOut]:
    ids = [u.id for u in users]
    roles: dict[int, list[int]] = defaultdict(list)
    branches: dict[int, list[int]] = defaultdict(list)
    defaults: dict[int, int] = {}
    departments: dict[int, list[int]] = defaultdict(list)
    if ids:
        for uid, rid in db.execute(
            select(UserRole.user_id, UserRole.role_id).where(
                UserRole.user_id.in_(ids), UserRole.is_active.is_(True)
            )
        ):
            roles[uid].append(rid)
        for uid, bid, is_default in db.execute(
            select(UserBranch.user_id, UserBranch.branch_id, UserBranch.is_default).where(
                UserBranch.user_id.in_(ids), UserBranch.is_active.is_(True)
            )
        ):
            branches[uid].append(bid)
            if is_default:
                defaults[uid] = bid
        for uid, did in db.execute(
            select(UserDepartment.user_id, UserDepartment.department_id).where(
                UserDepartment.user_id.in_(ids), UserDepartment.is_active.is_(True)
            )
        ):
            departments[uid].append(did)
    return [
        UserOut(
            id=u.id,
            username=u.username,
            full_name=u.full_name,
            mobile=u.mobile,
            email=u.email,
            all_branches=u.all_branches,
            role_ids=sorted(roles[u.id]),
            branch_ids=sorted(branches[u.id]),
            default_branch_id=defaults.get(u.id),
            department_ids=sorted(departments[u.id]),
            is_blocked=u.is_blocked,
            must_change_password=u.must_change_password,
            is_active=u.is_active,
            last_sign_in_at=u.last_sign_in_at,
            version=u.version,
        )
        for u in users
    ]


def user_out(db: Session, user: AppUser) -> UserOut:
    return to_out(db, [user])[0]


# --- Checks -------------------------------------------------------------------------------------


def _unique(ids: Iterable[int]) -> list[int]:
    return list(dict.fromkeys(ids))


def _check_roles(db: Session, actor: Actor, ids: list[int]) -> None:
    roles = db.scalars(scoped(select(Role).where(Role.id.in_(ids)), Role, actor)).all()
    if len(roles) != len(ids):
        raise NotFound("Record not found.")
    if any(not r.is_active for r in roles):
        raise _invalid("An inactive role cannot be given.", "role_inactive", "role_ids")


def _check_branches(db: Session, actor: Actor, ids: list[int]) -> None:
    for branch_id in ids:
        branch = org_service.get_branch(db, actor, branch_id)  # 404 for branches the actor cannot see
        if not branch.is_active:
            raise _invalid("An inactive branch cannot be assigned.", "branch_inactive", "branch_ids")


def _check_departments(
    db: Session, actor: Actor, ids: list[int], *, all_branches: bool, branch_ids: list[int]
) -> None:
    if all_branches:
        allowed = set(
            db.scalars(
                select(Branch.id).where(
                    Branch.organisation_id == actor.organisation_id, Branch.is_active.is_(True)
                )
            )
        )
    else:
        allowed = set(branch_ids)
    for department_id in ids:
        department = org_service.get_department(db, actor, department_id)  # 404 outside the actor's reach
        if not department.is_active:
            raise _invalid(
                "An inactive department cannot be assigned.", "department_inactive", "department_ids"
            )
        if department.branch_id not in allowed:
            raise _invalid(
                "A department must belong to one of the user's branches.",
                "department_outside_branches",
                "department_ids",
            )


def _check_all_branches(actor: Actor, value: bool) -> None:
    if value and not actor.all_branches:
        raise Forbidden(
            "Only an administrator with every branch can give every branch.", code="all_branches_not_held"
        )


def _check_branch_set(all_branches: bool, branch_ids: list[int], default_branch_id: int | None) -> None:
    if not all_branches and not branch_ids:
        raise _invalid("Give the user at least one branch.", "branches_required", "branch_ids")
    if default_branch_id is not None and default_branch_id not in branch_ids:
        raise _invalid(
            "The default branch must be one of the user's branches.",
            "default_branch_not_assigned",
            "default_branch_id",
        )


def _check_unique(
    db: Session, *, username: str | None, mobile: str | None, exclude_id: int | None = None
) -> None:
    # Sign-in names no organisation, so username and mobile are unique across the system (F-01).
    def taken(condition: Any) -> bool:
        query = select(AppUser.id).where(condition)
        if exclude_id is not None:
            query = query.where(AppUser.id != exclude_id)
        return db.scalar(query.limit(1)) is not None

    if username is not None and taken(func.lower(AppUser.username) == username.lower()):
        raise Conflict("This username is already in use.", code="duplicate_username", field="username")
    if mobile is not None and taken(AppUser.mobile == mobile):
        raise Conflict("This mobile number is already in use.", code="duplicate_mobile", field="mobile")


# --- Links --------------------------------------------------------------------------------------


def _sync_links(db: Session, user: AppUser, model: Any, column: str, wanted: list[int]) -> bool:
    """Make exactly ``wanted`` active: reactivate, deactivate (never delete) or add rows."""
    rows = {getattr(r, column): r for r in db.scalars(select(model).where(model.user_id == user.id))}
    changed = False
    for key, row in rows.items():
        active = key in wanted
        if row.is_active != active:
            row.is_active = active
            changed = True
    for key in wanted:
        if key not in rows:
            db.add(model(organisation_id=user.organisation_id, user_id=user.id, **{column: key}))
            changed = True
    db.flush()
    return changed


def _sync_default_branch(db: Session, user: AppUser, default_branch_id: int | None) -> bool:
    changed = False
    for row in db.scalars(select(UserBranch).where(UserBranch.user_id == user.id)):
        want = row.is_active and row.branch_id == default_branch_id
        if row.is_default != want:
            row.is_default = want
            changed = True
    return changed


def _current(db: Session, model: Any, column: str, user_id: int) -> list[int]:
    return list(
        db.scalars(
            select(getattr(model, column))
            .where(model.user_id == user_id, model.is_active.is_(True))
            .order_by(model.id)
        )
    )


def _current_default(db: Session, user_id: int) -> int | None:
    return db.scalar(
        select(UserBranch.branch_id).where(
            UserBranch.user_id == user_id, UserBranch.is_active.is_(True), UserBranch.is_default.is_(True)
        )
    )


# --- Create and edit ----------------------------------------------------------------------------


def create_user(db: Session, actor: Actor, data: UserCreate) -> UserOut:
    role_ids, branch_ids = _unique(data.role_ids), _unique(data.branch_ids)
    department_ids = _unique(data.department_ids)
    _check_all_branches(actor, data.all_branches)
    _check_branch_set(data.all_branches, branch_ids, data.default_branch_id)
    _check_roles(db, actor, role_ids)
    _check_branches(db, actor, branch_ids)
    _check_departments(db, actor, department_ids, all_branches=data.all_branches, branch_ids=branch_ids)
    _check_unique(db, username=data.username, mobile=data.mobile)
    if data.temporary_password is not None:
        check_new_password(data.temporary_password, actor.organisation_id, field="temporary_password", db=db)

    user = AppUser(
        organisation_id=actor.organisation_id,
        is_active=True,
        password_hash=hash_password(data.temporary_password) if data.temporary_password else None,
        must_change_password=data.temporary_password is not None,
        **data.model_dump(include=set(USER_FIELDS)),
    )
    db.add(user)
    db.flush()
    _sync_links(db, user, UserRole, "role_id", role_ids)
    _sync_links(db, user, UserBranch, "branch_id", branch_ids)
    default = data.default_branch_id if data.default_branch_id is not None else next(iter(branch_ids), None)
    _sync_default_branch(db, user, default)
    _sync_links(db, user, UserDepartment, "department_id", department_ids)
    db.flush()
    db.refresh(user)
    return user_out(db, user)


def update_user(db: Session, actor: Actor, user_id: int, data: UserUpdate) -> UserOut:
    # A change of roles may remove the last administrator: refused and undone (F-02-T03).
    with admin_must_remain(db, actor.organisation_id):
        return _update_user(db, actor, user_id, data)


def _update_user(db: Session, actor: Actor, user_id: int, data: UserUpdate) -> UserOut:
    user = get_user(db, actor, user_id)
    check_version(user, data.version)
    sent = data.model_fields_set

    all_branches = data.all_branches if data.all_branches is not None else user.all_branches
    if data.all_branches is not None and data.all_branches != user.all_branches:
        _check_all_branches(actor, data.all_branches)
    branch_ids = (
        _unique(data.branch_ids)
        if data.branch_ids is not None
        else _current(db, UserBranch, "branch_id", user.id)
    )
    department_ids = (
        _unique(data.department_ids)
        if data.department_ids is not None
        else _current(db, UserDepartment, "department_id", user.id)
    )
    if "default_branch_id" in sent and data.default_branch_id is not None:
        default: int | None = data.default_branch_id
    else:
        current = _current_default(db, user.id)
        default = current if current in branch_ids else next(iter(branch_ids), None)

    _check_branch_set(all_branches, branch_ids, default)
    if data.role_ids is not None:
        _check_roles(db, actor, _unique(data.role_ids))
    if data.branch_ids is not None:
        _check_branches(db, actor, branch_ids)
    if data.department_ids is not None:
        _check_departments(db, actor, department_ids, all_branches=all_branches, branch_ids=branch_ids)
    elif data.branch_ids is not None or data.all_branches is not None:
        # Departments kept from before must still sit in the user's (new) branches.
        _check_departments(db, actor, department_ids, all_branches=all_branches, branch_ids=branch_ids)
    changes = data.model_dump(include=set(USER_FIELDS) & sent)
    _check_unique(db, username=changes.get("username"), mobile=changes.get("mobile"), exclude_id=user.id)

    # Links first (they flush), then the user's own columns: one UPDATE, one version step.
    links_changed = False
    if data.role_ids is not None:
        links_changed |= _sync_links(db, user, UserRole, "role_id", _unique(data.role_ids))
    if data.branch_ids is not None:
        links_changed |= _sync_links(db, user, UserBranch, "branch_id", branch_ids)
    links_changed |= _sync_default_branch(db, user, default)
    if data.department_ids is not None:
        links_changed |= _sync_links(db, user, UserDepartment, "department_id", department_ids)
    for name, value in changes.items():
        setattr(user, name, value)
    if links_changed:
        user.updated_at = datetime.now(UTC)  # moves the version: the form's copy is now outdated
    db.flush()
    db.refresh(user)
    return user_out(db, user)


# --- Block, unblock, password reset -------------------------------------------------------------


def block_user(db: Session, actor: Actor, user_id: int) -> UserOut:
    user = get_user(db, actor, user_id)
    if user.id == actor.user_id:
        raise _invalid("You cannot block your own account.", "cannot_block_self", "id")
    # Blocking the last administrator is refused and undone, sessions included (F-02-T03).
    with admin_must_remain(db, actor.organisation_id):
        if not user.is_blocked:
            user.is_blocked = True
            db.flush()
        revoke_all_sessions(db, user.id, "blocked")
        db.flush()
    db.refresh(user)
    return user_out(db, user)


def unblock_user(db: Session, actor: Actor, user_id: int) -> UserOut:
    user = get_user(db, actor, user_id)
    if user.is_blocked:
        user.is_blocked = False
        db.flush()
        db.refresh(user)
    return user_out(db, user)


def reset_password(db: Session, actor: Actor, user_id: int, temporary_password: str) -> UserOut:
    user = get_user(db, actor, user_id)
    check_new_password(temporary_password, actor.organisation_id, field="temporary_password", db=db)
    user.password_hash = hash_password(temporary_password)
    user.must_change_password = True
    revoke_all_sessions(db, user.id, "password_reset")
    record_event(
        db,
        "password_reset",
        organisation_id=user.organisation_id,
        user_id=actor.user_id,
        ip_address=actor.ip_address,
        table_name="app_user",
        record_id=user.id,
    )
    db.flush()
    db.refresh(user)
    return user_out(db, user)
