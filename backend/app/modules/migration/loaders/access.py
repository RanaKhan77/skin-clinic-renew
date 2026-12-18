"""Roles and users (A.1 9.13.3; F-05-T04, F-05-T06; PRD #36 req. 5, 8; REQ-MD-006, D-34; tech spec
#36 §Architecture req. 7 and 8).

Roles (``tbl_Usertype``): one role per user type, code ``legacy_<id>``. Its permissions are copied
once, from the seeded role the ``role_template`` value map gives for the user type, by the first run
that finds a template for a role that has never held a grant (grants are deactivated, never deleted,
so a role the copy or an administrator has touched is never copied into again; review F3). The map
is proposed by name (a seeded role's code or name, or a part of a name such as "Owner" of
"Manager / Owner") and the clinic may change it on the review before a later run. A role whose user
type has no template (``role_template_unmatched``), or whose template holds no active grant
(``role_template_empty``), has no permissions and is listed on every run until its permissions are
applied.

Users (``tbl_Login``): username, full name, status, last sign-in (local time of the branch, stored
in UTC; a later sign-in in the new system is kept), employee flag and code, doctor link, the role of
the user type and the branch. A username already in use gets the legacy key appended (and a
counter, while that is taken too) and the user is loaded inactive and listed. A new user takes the
source's status; an existing user is only ever deactivated by the source or a broken rule, never
re-activated (review F2).

Passwords (``tbl_Login.password``, a ``secret`` column):
- a trial or dry run never selects the column; a new user has no usable password (null hash) and an
  existing hash is never touched;
- the final run selects it, and each value is handed straight from the row to ``_password`` that
  hashes it (Argon2id); the readable value is never kept in the run context, an issue, a count,
  ``legacy_record`` or a log. Only a user without a password gets one: a password held in the new
  system (from an earlier final run, the user's own change or an administrator) is never
  overwritten or cleared, and when it differs from the source the user is listed
  (``password_kept``; review F1). ``security.require_change_after_migration`` decides whether the
  user must change it at the first sign-in. An empty source password for a user without one leaves
  no usable password and is listed by legacy key;
- a final run against a source without the column stops.
"""

import functools
from typing import Any

from sqlalchemy import func, select

from app.core.security import hash_password, verify_password
from app.models.base import CODE_LEN
from app.modules.access.defaults import SEEDED_ROLES
from app.modules.access.models import AppUser, Role, RolePermission, UserBranch, UserRole
from app.modules.masters.models.doctors import Doctor
from app.modules.migration import convert
from app.modules.migration.engine import RunContext, RunStopped, Section, adopt, resolve, upsert_by_legacy
from app.modules.migration.loaders.common import (
    MISSING,
    active_values,
    branch_of,
    converted,
    main_branch,
    read_rows,
    source_columns,
    source_name,
)
from app.modules.migration.value_maps import ValueMapKind, build_value_map, normalise, resolve_value
from app.modules.org.models import Branch
from app.modules.settings.service import get_setting

USERTYPE = "tbl_Usertype"
LOGIN = "tbl_Login"
PASSWORD = "password"  # noqa: S105 the column name, not a value
USERNAME_LEN = 60
DEFAULT_TIME_ZONE_SETTING = "org.time_zone"


def _utc(value: Any, *, zone: str) -> Any:
    return convert.local_to_utc(value, zone)


def _seeded_role_names(ctx: RunContext) -> dict[str, int]:
    """Normalised names a user type may match -> the seeded role of the organisation."""
    codes = [s.code for s in SEEDED_ROLES]
    names: dict[str, int] = {}
    for role in ctx.db.scalars(
        select(Role).where(
            Role.organisation_id == ctx.organisation_id, Role.code.in_(codes), Role.is_active.is_(True)
        )
    ):
        keys = [role.code, role.code.replace("_", " "), role.name, *role.name.split("/")]
        for key in keys:
            if normalise(key):
                names.setdefault(normalise(key), role.id)
    return names


ROLE_TEMPLATE = ValueMapKind(
    code="role_template",
    sources=((USERTYPE, "utype"),),
    target_model=Role,
    candidates=_seeded_role_names,
    create_missing=False,
)


def load_roles(ctx: RunContext) -> None:
    if source_name(ctx, USERTYPE) is None:
        return
    build_value_map(ctx, ROLE_TEMPLATE)
    for key, row in read_rows(ctx, USERTYPE):
        code = f"legacy_{key}"
        if len(code) > CODE_LEN:
            ctx.issue(USERTYPE, key, "too_long", field="code", target_table="role")
            continue
        name = convert.text(row.get("utype"))
        values: dict[str, Any] = {"name": name or MISSING.format(field="name")}
        if name is None:
            ctx.issue(USERTYPE, key, "required", field="name", target_table="role")
        if resolve(ctx, USERTYPE, key, "role") is None:
            existing = ctx.db.scalar(
                select(Role).where(Role.organisation_id == ctx.organisation_id, Role.code == code)
            )
            if existing is not None:
                adopt(ctx, existing, USERTYPE, key)
            else:
                values["code"] = code
        role, _ = upsert_by_legacy(ctx, Role, USERTYPE, key, values)
        template_id = resolve_value(ctx, ROLE_TEMPLATE.code, row.get("utype"))
        never_granted = (
            ctx.db.scalar(select(RolePermission.id).where(RolePermission.role_id == role.id).limit(1)) is None
        )
        if not never_granted:
            continue
        if template_id is None:
            ctx.issue(USERTYPE, key, "role_template_unmatched", target_table="role", target_id=role.id)
        elif _copy_permissions(ctx, template_id, role.id) == 0:
            # The template holds no active grant: the role is still without permissions, so it is
            # listed until a run copies some (review #39 F1 of 7811605443).
            ctx.issue(USERTYPE, key, "role_template_empty", target_table="role", target_id=role.id)


def _copy_permissions(ctx: RunContext, template_id: int, role_id: int) -> int:
    """Copy the template's active grants to the role; returns how many were copied."""
    copied = 0
    for permission_id in ctx.db.scalars(
        select(RolePermission.permission_id).where(
            RolePermission.role_id == template_id, RolePermission.is_active.is_(True)
        )
    ):
        ctx.db.add(
            RolePermission(organisation_id=ctx.organisation_id, role_id=role_id, permission_id=permission_id)
        )
        copied += 1
    ctx.db.flush()
    return copied


def _password(plain: Any, current: AppUser | None, must_change: bool) -> tuple[dict[str, Any], str]:
    """The password fields for a source password, which is hashed here and never kept.

    The rule (review F1): the final run gives a password only to a user who has none. A user who
    already holds one (from an earlier final run, a change at sign-in or an administrator) keeps
    it: a repeat run never overwrites what was set in the new system. Returns the values and the
    outcome: ``set``, ``unchanged`` (the hash still matches the source), ``kept`` (a password set
    in the new system, listed) or ``empty`` (no password on either side, listed)."""
    empty = plain is None or str(plain) == ""
    if current is not None and current.password_hash:
        if empty or not verify_password(str(plain), current.password_hash):
            return {}, "unchanged" if empty else "kept"
        return {}, "unchanged"
    if empty:
        return {"password_hash": None, "must_change_password": False}, "empty"
    return {"password_hash": hash_password(str(plain)), "must_change_password": must_change}, "set"


def _username(ctx: RunContext, key: str, value: Any, current_id: int | None) -> tuple[str, bool]:
    """The username, and False when it had to be changed (empty, too long or already in use)."""
    name = convert.text(value)
    ok = name is not None and len(name) <= USERNAME_LEN
    if name is None:
        ctx.issue(LOGIN, key, "required", field="username", target_table="app_user")
        name = MISSING.format(field="username")
    elif len(name) > USERNAME_LEN:
        ctx.issue(LOGIN, key, "too_long", field="username", target_table="app_user")

    def taken(candidate: str) -> bool:
        clash = select(AppUser.id).where(func.lower(AppUser.username) == candidate.lower())
        if current_id is not None:
            clash = clash.where(AppUser.id != current_id)
        return ctx.db.scalar(clash.limit(1)) is not None

    if taken(name[:USERNAME_LEN]) or not ok:
        if ok:
            ctx.issue(LOGIN, key, "duplicate_value", field="username", target_table="app_user")
        # The legacy key appended, then a counter, until the name is free (review #39 F7).
        n, suffix = 1, f".{key}"
        while taken(candidate := name[: USERNAME_LEN - len(suffix)] + suffix):
            n += 1
            suffix = f".{key}.{n}"
        name, ok = candidate, False
    return name[:USERNAME_LEN], ok


def _doctor(ctx: RunContext, key: str, row: dict[str, Any], current_id: int | None) -> int | None:
    legacy = converted(ctx, LOGIN, key, "doctor_id", convert.whole, row.get("docid"))
    if not legacy:
        return None
    doctor_id = resolve(ctx, "Tbl_Doctor", legacy, "doctor")
    if doctor_id is None:
        ctx.issue(LOGIN, key, "unknown_reference", field="doctor_id", target_table="app_user")
        return None
    taken = select(AppUser.id).where(AppUser.doctor_id == doctor_id)
    if current_id is not None:
        taken = taken.where(AppUser.id != current_id)
    if ctx.db.scalar(taken.limit(1)) is not None:
        ctx.issue(LOGIN, key, "duplicate_value", field="doctor_id", target_table="app_user")
        return None
    doctor = ctx.db.get(Doctor, doctor_id)
    shown = convert.text(row.get("docname"))
    if doctor is not None and shown is not None and normalise(shown) != normalise(doctor.name):
        ctx.issue(LOGIN, key, "derived_difference", field="docname", target_table="app_user")
    return doctor_id


def load_users(ctx: RunContext) -> None:
    if source_name(ctx, LOGIN) is None:
        return
    final = ctx.include_secrets
    if final and PASSWORD not in source_columns(ctx, LOGIN):
        raise RunStopped(f"A final run reads {LOGIN}.{PASSWORD}, and the source has no such column.")
    must_change = bool(
        get_setting("security.require_change_after_migration", organisation_id=ctx.organisation_id, db=ctx.db)
    )
    fallback = main_branch(ctx)
    default_zone = str(get_setting(DEFAULT_TIME_ZONE_SETTING, organisation_id=ctx.organisation_id, db=ctx.db))
    for key, row in read_rows(ctx, LOGIN, include_secrets=final):
        current_id = resolve(ctx, LOGIN, key, "app_user")
        current = ctx.db.get(AppUser, current_id) if current_id is not None else None
        secret_values: dict[str, Any] = {}
        if final:
            secret_values, outcome = _password(row.pop(PASSWORD, None), current, must_change)
            if outcome == "empty":
                ctx.issue(LOGIN, key, "empty_password", field="password_hash", target_table="app_user")
            elif outcome == "kept":
                ctx.issue(LOGIN, key, "password_kept", field="password_hash", target_table="app_user")
        branch_id = branch_of(ctx, row.get("branchid"))
        branch = ctx.db.get(Branch, branch_id) if branch_id is not None else fallback
        zone = (branch.time_zone if branch is not None else None) or default_zone
        username, username_ok = _username(ctx, key, row.get("username"), current_id)
        full_name = convert.text(row.get("name"))
        if full_name is None:
            ctx.issue(LOGIN, key, "required", field="full_name", target_table="app_user")
        status = converted(ctx, LOGIN, key, "is_active", convert.flag, row.get("status"))
        employee_code = convert.text(row.get("empid"))
        if employee_code is not None and len(employee_code) > CODE_LEN:
            ctx.issue(LOGIN, key, "too_long", field="employee_code", target_table="app_user")
            employee_code = None
        values: dict[str, Any] = {
            "username": username,
            "full_name": full_name or MISSING.format(field="name"),
            # The source may deactivate a user, never re-activate one an administrator
            # deactivated (review F2; as the masters' ``active_values``).
            **active_values(current, bool(status) and username_ok and full_name is not None),
            "is_employee": bool(
                converted(ctx, LOGIN, key, "is_employee", convert.flag, row.get("employeestatus"))
            ),
            "employee_code": employee_code,
            "doctor_id": _doctor(ctx, key, row, current_id),
            **secret_values,
        }
        last = converted(
            ctx, LOGIN, key, "last_sign_in_at", functools.partial(_utc, zone=zone), row.get("lastlog")
        )
        # A later sign-in in the new system is kept.
        if current is None or (
            last is not None and (current.last_sign_in_at is None or last > current.last_sign_in_at)
        ):
            values["last_sign_in_at"] = last
        user, _ = upsert_by_legacy(ctx, AppUser, LOGIN, key, values)
        _link_role(ctx, key, row, user)
        _link_branch(ctx, key, row, user, branch_id)


def _link_role(ctx: RunContext, key: str, row: dict[str, Any], user: AppUser) -> None:
    legacy = convert.text(row.get("usertype"))
    role_id = resolve(ctx, USERTYPE, legacy, "role") if legacy is not None else None
    if role_id is None:
        ctx.issue(LOGIN, key, "unknown_reference", field="role", target_table="user_role")
        return
    found = ctx.db.scalar(select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == role_id))
    if found is None:
        ctx.db.add(UserRole(organisation_id=ctx.organisation_id, user_id=user.id, role_id=role_id))
        ctx.db.flush()
        ctx.count(LOGIN, "roles_linked")
        ctx.masters_changed = True


def _link_branch(
    ctx: RunContext, key: str, row: dict[str, Any], user: AppUser, branch_id: int | None
) -> None:
    if branch_id is None:
        ctx.issue(LOGIN, key, "unknown_reference", field="branch", target_table="user_branch")
        return
    links = list(ctx.db.scalars(select(UserBranch).where(UserBranch.user_id == user.id)))
    if any(link.branch_id == branch_id for link in links):
        return
    ctx.db.add(
        UserBranch(
            organisation_id=ctx.organisation_id,
            user_id=user.id,
            branch_id=branch_id,
            is_default=not any(link.is_default for link in links),
        )
    )
    ctx.db.flush()
    ctx.count(LOGIN, "branches_linked")
    ctx.masters_changed = True


SECTIONS = (Section("roles", load_roles),)
USERS = Section("users", load_users)
