"""Seeded roles and default grants (F-02-T03; REQ-ACC-003, Master PRD §3.1 and §3.2).

Every organisation gets the six roles of §3.1. Which role gets which permission by default is
declared beside each code in ``app.core.permissions.DEFAULT_ROLES``.

Defaults never overwrite an administrator's choices:
- a seeded role is created (with all of its defaults) only when the organisation has no role with
  its code, so a renamed or deactivated role is left as it is;
- an existing role gets a code's default grant only in the run that first inserts that code into
  the ``permission`` table, so a grant the administrator removed is never restored;
- a role's starting setting value (``ROLE_SETTINGS``) is stored once per organisation, only while the
  role never had a value of its own, so a value the clinic changed or cleared stays as it is.
"""

from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import DEFAULT_ROLES, PERMISSIONS
from app.modules.access.models import Permission, Role, RolePermission
from app.modules.org.models import Organisation
from app.modules.settings.service import Target, add_setting_value


@dataclass(frozen=True)
class SeededRole:
    code: str
    name: str
    description: str


SEEDED_ROLES: tuple[SeededRole, ...] = (
    SeededRole("admin", "Organisation admin", "Manages branches, users, roles and settings"),
    SeededRole("manager", "Manager / Owner", "Views the whole organisation and approves"),
    SeededRole("reception", "Receptionist", "Front desk: registration, appointments and billing"),
    SeededRole("doctor", "Doctor", "Consultations, prescriptions and procedures"),
    SeededRole("procedure_staff", "Junior doctor / procedure staff", "Procedures and sessions as assigned"),
    SeededRole("pharmacist", "Pharmacist", "Pharmacy sales and stock"),
)


# Role-scoped setting -> the starting value of each seeded role, stored as an ordinary setting value the
# clinic edits (F-11-T2; tech spec #95 Open architecture decision 7, EXT-95-2). A role left out keeps the
# setting's default (a discount limit of 0). Nothing reads this table but ``seed_roles``.
ROLE_SETTINGS: dict[str, dict[str, str]] = {
    "procedures.discount_limit_percent": {"admin": "100", "manager": "100"},
}


def default_codes(role_code: str) -> list[str]:
    """The permission codes a seeded role holds by default."""
    return [code for code, roles in DEFAULT_ROLES.items() if role_code in roles and code in PERMISSIONS]


def seed_roles(db: Session, organisation_id: int, *, new_codes: Collection[str] = ()) -> dict[str, Role]:
    """Create the organisation's missing seeded roles with their defaults, give existing seeded roles
    the default grants of ``new_codes`` (codes inserted in this run) and store the starting role
    settings that were never set. Returns the seeded roles by code."""
    perm_ids = {p.code: p.id for p in db.scalars(select(Permission).where(Permission.is_active.is_(True)))}
    roles = {
        r.code: r
        for r in db.scalars(
            select(Role).where(
                Role.organisation_id == organisation_id,
                Role.code.in_([s.code for s in SEEDED_ROLES]),
            )
        )
    }
    for seeded in SEEDED_ROLES:
        role = roles.get(seeded.code)
        if role is None:
            role = Role(
                organisation_id=organisation_id,
                code=seeded.code,
                name=seeded.name,
                description=seeded.description,
            )
            db.add(role)
            db.flush()
            roles[seeded.code] = role
            codes = default_codes(seeded.code)
        else:
            codes = [c for c in default_codes(seeded.code) if c in new_codes]
        if not codes:
            continue
        granted = set(
            db.scalars(select(RolePermission.permission_id).where(RolePermission.role_id == role.id))
        )
        for code in codes:
            permission_id = perm_ids.get(code)
            if permission_id is not None and permission_id not in granted:
                db.add(
                    RolePermission(
                        organisation_id=organisation_id, role_id=role.id, permission_id=permission_id
                    )
                )
    for key, values in ROLE_SETTINGS.items():
        for code, value in values.items():
            target = Target(role_id=roles[code].id)
            add_setting_value(db, organisation_id=organisation_id, key=key, value=value, target=target)
    db.flush()
    return roles


def sync_permissions(db: Session) -> int:
    """Sync the ``permission`` table from the code list (insert new, update, deactivate removed),
    then seed every organisation's roles and the default grants of newly inserted codes."""
    existing = {p.code: p for p in db.scalars(select(Permission))}
    inserted: set[str] = set()
    for code, (module, description) in PERMISSIONS.items():
        row = existing.pop(code, None)
        if row is None:
            db.add(Permission(code=code, module=module, description=description))
            inserted.add(code)
        else:
            row.module, row.description, row.is_active = module, description, True
    for row in existing.values():
        row.is_active = False
    db.flush()
    for organisation_id in db.scalars(select(Organisation.id).order_by(Organisation.id)):
        seed_roles(db, organisation_id, new_codes=inserted)
    return len(PERMISSIONS)
