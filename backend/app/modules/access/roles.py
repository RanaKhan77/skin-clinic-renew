"""Roles and the permission matrix (F-02-T03; REQ-ACC-003, AC-ACC-03; PRD req. 7-9, 15).

- Roles are read through ``scoped`` to the actor's organisation; another organisation's role id
  answers 404 (inv#2). Permissions are the code catalogue (``app.core.permissions``); an unknown or
  retired code answers 404 as well.
- A matrix save checks every role's ``version`` before changing anything (inv#11). Grants are
  ``role_permission`` rows activated, deactivated or added, never deleted (inv#5); a role whose
  grants change moves its ``version`` and gets a ``permissions_change`` audit row with the codes
  before and after, beside the row-level audit of the session hook (inv#6).
- Deactivating a role and every matrix save run under the lock-out guard (``guard.py``).
- Permissions are read on every request (``auth.deps.load_permissions``), so a change applies at
  the user's next request with no new sign-in (AC-ACC-03).
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.permissions import MODULE_TITLES, PERMISSIONS
from app.core.request_context import Actor, current_request_id
from app.core.scoping import ensure_visible, scoped
from app.core.versioning import check_version
from app.modules.access.defaults import SEEDED_ROLES
from app.modules.access.guard import admin_must_remain
from app.modules.access.models import Permission, Role, RolePermission
from app.modules.access.schemas import (
    MatrixEntry,
    PermissionGroupOut,
    PermissionOut,
    RoleCreate,
    RoleOut,
    RoleUpdate,
)
from app.modules.audit.models import AuditLog

SEEDED_CODES = frozenset(r.code for r in SEEDED_ROLES)


# --- Reading ------------------------------------------------------------------------------------


def get_role(db: Session, actor: Actor, role_id: int) -> Role:
    role = db.scalar(scoped(select(Role), Role, actor).where(Role.id == role_id))
    if role is None:
        raise NotFound("Record not found.")
    ensure_visible(role, actor)
    return role


def _granted(db: Session, role_ids: Sequence[int]) -> dict[int, list[str]]:
    codes: dict[int, list[str]] = defaultdict(list)
    if role_ids:
        for role_id, code in db.execute(
            select(RolePermission.role_id, Permission.code)
            .join(Permission, Permission.id == RolePermission.permission_id)
            .where(
                RolePermission.role_id.in_(role_ids),
                RolePermission.is_active.is_(True),
                Permission.is_active.is_(True),
            )
            .order_by(Permission.code)
        ):
            codes[role_id].append(code)
    return codes


def roles_out(db: Session, roles: Sequence[Role]) -> list[RoleOut]:
    granted = _granted(db, [r.id for r in roles])
    return [
        RoleOut(
            id=r.id,
            code=r.code,
            name=r.name,
            description=r.description,
            is_active=r.is_active,
            is_seeded=r.code in SEEDED_CODES,
            permission_codes=granted[r.id],
            version=r.version,
        )
        for r in roles
    ]


def list_roles(db: Session, actor: Actor) -> list[RoleOut]:
    roles = db.scalars(scoped(select(Role), Role, actor).order_by(Role.id)).all()
    return roles_out(db, roles)


def permission_catalogue(db: Session) -> list[PermissionGroupOut]:
    """Active permissions grouped by module, in the order the catalogue declares them."""
    ids = {p.code: p.id for p in db.scalars(select(Permission).where(Permission.is_active.is_(True)))}
    groups: dict[str, PermissionGroupOut] = {}
    for code, (module, description) in PERMISSIONS.items():
        if code not in ids:
            continue  # not synced yet
        group = groups.setdefault(
            module, PermissionGroupOut(module=module, title=MODULE_TITLES.get(module, module), permissions=[])
        )
        group.permissions.append(PermissionOut(id=ids[code], code=code, description=description))
    return list(groups.values())


# --- Roles --------------------------------------------------------------------------------------


def create_role(db: Session, actor: Actor, data: RoleCreate) -> RoleOut:
    taken = db.scalar(
        select(Role.id).where(Role.organisation_id == actor.organisation_id, Role.code == data.code)
    )
    if taken is not None:
        raise Conflict("A role with this code already exists.", code="duplicate_role_code", field="code")
    role = Role(organisation_id=actor.organisation_id, **data.model_dump())
    db.add(role)
    db.flush()
    db.refresh(role)
    return roles_out(db, [role])[0]


def update_role(db: Session, actor: Actor, role_id: int, data: RoleUpdate) -> RoleOut:
    role = get_role(db, actor, role_id)
    check_version(role, data.version)
    # Deactivating a role may remove the last administrator: refused and undone.
    with admin_must_remain(db, actor.organisation_id):
        for name, value in data.model_dump(include={"name", "description", "is_active"}).items():
            if name in data.model_fields_set:
                setattr(role, name, value)
        db.flush()
    db.refresh(role)
    return roles_out(db, [role])[0]


# --- The matrix ---------------------------------------------------------------------------------


def save_matrix(db: Session, actor: Actor, entries: list[MatrixEntry]) -> list[RoleOut]:
    """Make each listed role hold exactly its listed codes. All or nothing."""
    role_ids = [e.role_id for e in entries]
    if len(set(role_ids)) != len(role_ids):
        raise AppError(
            "A role appears more than once.", code="duplicate_role", status_code=422, field="role_id"
        )
    roles = [get_role(db, actor, e.role_id) for e in entries]
    for role, entry in zip(roles, entries, strict=True):
        check_version(role, entry.version)
    perm_ids = {p.code: p.id for p in db.scalars(select(Permission).where(Permission.is_active.is_(True)))}
    for entry in entries:
        if any(code not in perm_ids for code in entry.permission_codes):
            raise NotFound("Record not found.")

    before = _granted(db, role_ids)
    now = datetime.now(UTC)
    with admin_must_remain(db, actor.organisation_id):
        for role, entry in zip(roles, entries, strict=True):
            wanted = {perm_ids[c] for c in entry.permission_codes}
            if _sync_grants(db, role, wanted):
                role.updated_at = now  # moves the version: the screen's copy is now outdated
                db.add(
                    AuditLog(
                        organisation_id=actor.organisation_id,
                        user_id=actor.user_id,
                        action="permissions_change",
                        table_name="role",
                        record_id=str(role.id),
                        before={"permission_codes": sorted(before[role.id])},
                        after={"permission_codes": sorted(set(entry.permission_codes))},
                        request_id=current_request_id(),
                        ip_address=actor.ip_address,
                    )
                )
        db.flush()
    return list_roles(db, actor)


def _sync_grants(db: Session, role: Role, wanted: set[int]) -> bool:
    """Make exactly ``wanted`` active for the role: reactivate, deactivate (never delete) or add.
    Grants of retired permissions are left as they are."""
    active_ids = set(db.scalars(select(Permission.id).where(Permission.is_active.is_(True))))
    rows = {
        r.permission_id: r
        for r in db.scalars(select(RolePermission).where(RolePermission.role_id == role.id))
        if r.permission_id in active_ids
    }
    changed = False
    for permission_id, row in rows.items():
        active = permission_id in wanted
        if row.is_active != active:
            row.is_active = active
            changed = True
    for permission_id in wanted - rows.keys():
        db.add(
            RolePermission(organisation_id=role.organisation_id, role_id=role.id, permission_id=permission_id)
        )
        changed = True
    db.flush()
    return changed
