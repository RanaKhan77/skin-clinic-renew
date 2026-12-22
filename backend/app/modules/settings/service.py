"""Reading and changing settings (F-03-T01; REQ-SET-001, REQ-SET-003; tech spec #19 req. 3-5, 12).

``get_setting`` replaces F-01's stub with the same arguments (plus optional keywords) and is the only
reader of setting values. It reads the database on every call, so a saved change applies at the
next read (REQ-SET-003); records keep what they used, so a change never rewrites them.

Scope resolution (one scope per setting, PRD req. 3):
- organisation: the organisation's value, else the default;
- branch: the branch's value, else the organisation-wide value, else the default;
- role: the values of the user's roles combined by the entry's ``role_combine`` (``max`` = the most
  generous), else the default;
- user: the user's value, else the default.

Changes (``set_setting``, ``reset_setting``) check, in order: the key exists; the setting is not set
by the server installation (409 ``setting_installation_only``); the setting is built
(409 ``setting_later_stage``); the actor holds its permission or ``admin.settings.manage`` (403); the
target matches the scope (422 ``setting_invalid``) and is visible (404, inv#2); the value is valid
(422 ``setting_invalid``; for a ``master_ref`` setting, F-11, an active row of the organisation); the
version (inv#11). Every change is audited by the session hook with
old and new values, a reset also by a ``setting_reset`` event (inv#6).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import ensure_visible
from app.core.versioning import check_version
from app.modules.access.models import AppUser, Role, UserRole
from app.modules.audit.service import MASK, record_event
from app.modules.org.models import Branch
from app.modules.settings.catalogue import CATALOGUE
from app.modules.settings.models import SettingValue
from app.modules.settings.registry import (
    AREA_CODES,
    AREAS,
    MANAGE,
    InvalidValue,
    SettingDef,
    from_stored,
    to_json,
    validate_value,
)


def definition(key: str) -> SettingDef:
    """The registry entry of ``key``; ``KeyError`` for a key that is not declared."""
    try:
        return CATALOGUE[key]
    except KeyError:
        raise KeyError(f"Unknown setting {key!r}: add it to the settings registry") from None


def _default(defn: SettingDef) -> Any:
    return list(defn.default) if isinstance(defn.default, list) else defn.default


@dataclass(frozen=True)
class Target:
    branch_id: int | None = None
    role_id: int | None = None
    user_id: int | None = None


@dataclass
class Resolved:
    value: Any
    source: str  # "own" (the target's value), "organisation" (the fallback) or "default"
    row: SettingValue | None  # the row that supplied the value
    own: SettingValue | None  # the active row of exactly this target, if any


def _active_rows(db: Session, organisation_id: int, key: str) -> list[SettingValue]:
    return list(
        db.scalars(
            select(SettingValue).where(
                SettingValue.organisation_id == organisation_id,
                SettingValue.key == key,
                SettingValue.is_active.is_(True),
            )
        )
    )


def _user_role_ids(db: Session, user_id: int) -> list[int]:
    return list(
        db.scalars(
            select(UserRole.role_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id == user_id, UserRole.is_active.is_(True), Role.is_active.is_(True))
        )
    )


def _resolve_target(rows: Sequence[SettingValue], defn: SettingDef, target: Target) -> Resolved:
    """The value for one target as the settings screen shows it (one branch, role or user)."""

    def find(**ids: int | None) -> SettingValue | None:
        want = {"branch_id": None, "role_id": None, "user_id": None, **ids}
        return next((r for r in rows if all(getattr(r, k) == v for k, v in want.items())), None)

    own = find(branch_id=target.branch_id, role_id=target.role_id, user_id=target.user_id)
    if defn.scope in ("role", "user") and target.role_id is None and target.user_id is None:
        own = None  # no role or user chosen: only the default applies
    if own is not None:
        return Resolved(from_stored(defn, own.value), "own", own, own)
    if defn.scope == "branch" and target.branch_id is not None:
        fallback = find()
        if fallback is not None:
            return Resolved(from_stored(defn, fallback.value), "organisation", fallback, None)
    return Resolved(_default(defn), "default", None, None)


def _combine(defn: SettingDef, values: list[Any]) -> Any:
    return max(values) if defn.role_combine == "max" else min(values)


def _resolve(
    db: Session,
    defn: SettingDef,
    organisation_id: int,
    branch_id: int | None,
    role_ids: Iterable[int] | None,
    user_id: int | None,
) -> Any:
    rows = _active_rows(db, organisation_id, defn.key)
    if defn.scope == "organisation":
        return _resolve_target(rows, defn, Target()).value
    if defn.scope == "branch":
        return _resolve_target(rows, defn, Target(branch_id=branch_id)).value
    if defn.scope == "user":
        return _resolve_target(rows, defn, Target(user_id=user_id)).value if user_id else _default(defn)
    roles = set(role_ids) if role_ids is not None else set(_user_role_ids(db, user_id) if user_id else [])
    values = [
        from_stored(defn, r.value)
        for r in rows
        if r.role_id in roles and r.branch_id is None and r.user_id is None
    ]
    return _combine(defn, values) if values else _default(defn)


def get_setting(
    key: str,
    *,
    organisation_id: int | None = None,
    branch_id: int | None = None,
    db: Session | None = None,
    role_ids: Iterable[int] | None = None,
    user_id: int | None = None,
) -> Any:
    """The value of ``key`` for the organisation, branch, role(s) or user in scope.

    Without ``organisation_id`` the registry default is returned (installation-wide reads such as
    the backup job). Without ``db`` (command line, background jobs) a short-lived session reads the
    committed values. An unknown key raises ``KeyError``.
    """
    defn = definition(key)
    if organisation_id is None:
        return _default(defn)
    if db is None:
        from app.core.db import get_sessionmaker

        with get_sessionmaker()() as session:
            return _resolve(session, defn, organisation_id, branch_id, role_ids, user_id)
    return _resolve(db, defn, organisation_id, branch_id, role_ids, user_id)


# --- Changing a setting ---------------------------------------------------------------------------


def _invalid(message: str, field: str | None = None) -> AppError:
    return AppError(message, code="setting_invalid", status_code=422, field=field)


def may_change(actor: Actor, defn: SettingDef) -> bool:
    return (
        defn.stage == "built"
        and not defn.secret
        and not defn.installation_only
        and (actor.can(defn.permission) or actor.can(MANAGE))
    )


def _check_target_shape(defn: SettingDef, target: Target) -> None:
    allowed = {"organisation": (), "branch": ("branch_id",), "role": ("role_id",), "user": ("user_id",)}
    for name in ("branch_id", "role_id", "user_id"):
        if getattr(target, name) is not None and name not in allowed[defn.scope]:
            raise _invalid(f"This setting is not set per {name.removesuffix('_id')}.", name)
    if defn.scope == "role" and target.role_id is None:
        raise _invalid("Choose the role this value is for.", "role_id")
    if defn.scope == "user" and target.user_id is None:
        raise _invalid("Choose the user this value is for.", "user_id")


def check_targets_visible(db: Session, actor: Actor, target: Target) -> None:
    """Branch, role and user ids of another organisation (or a branch the actor cannot see) answer
    404, so they cannot be probed (inv#2)."""
    if target.branch_id is not None:
        ensure_visible(db.get(Branch, target.branch_id), actor)
        if not actor.can_see_branch(target.branch_id):  # a branch row has no branch_id of its own
            raise NotFound("Record not found.")
    if target.role_id is not None:
        ensure_visible(db.get(Role, target.role_id), actor)
    if target.user_id is not None:
        ensure_visible(db.get(AppUser, target.user_id), actor)


def _changeable(db: Session, actor: Actor, key: str, target: Target) -> SettingDef:
    defn = CATALOGUE.get(key)
    if defn is None:
        raise NotFound("This setting does not exist.", code="setting_unknown")
    if defn.installation_only:
        raise Conflict(
            "This setting is set by the server installation and cannot be changed here.",
            code="setting_installation_only",
        )
    if defn.stage != "built" or defn.secret:
        feature = f" ({defn.feature})" if defn.feature else ""
        raise Conflict(
            f"This setting can be changed once its feature is built{feature}.", code="setting_later_stage"
        )
    if not (actor.can(defn.permission) or actor.can(MANAGE)):
        raise Forbidden("You do not have permission to change this setting.")
    _check_target_shape(defn, target)
    check_targets_visible(db, actor, target)
    return defn


def _row_for(db: Session, organisation_id: int, key: str, target: Target) -> SettingValue | None:
    """The row of exactly this target, active or not (one per natural key)."""
    query = select(SettingValue).where(
        SettingValue.organisation_id == organisation_id, SettingValue.key == key
    )
    for column, value in (
        (SettingValue.branch_id, target.branch_id),
        (SettingValue.role_id, target.role_id),
        (SettingValue.user_id, target.user_id),
    ):
        query = query.where(column.is_(None) if value is None else column == value)
    return db.scalar(query.with_for_update())


def _stale() -> Conflict:
    return Conflict("This setting was changed by someone else. Reload it and try again.", code="stale_record")


def _master_model(defn: SettingDef) -> Any:
    # Imported here: the masters catalogue reads settings, so it loads after this module.
    from app.modules.masters.catalogue import MASTERS

    return MASTERS[defn.master or ""]


def check_master_row(db: Session, organisation_id: int, defn: SettingDef, stored: Any) -> None:
    """A ``master_ref`` value names an active row of its master in the same organisation (F-11);
    otherwise 422 ``setting_invalid`` on the value, the same answer for another organisation's row and
    a missing one (inv#2)."""
    if defn.type != "master_ref" or stored is None:
        return
    row = db.get(_master_model(defn).model, stored)
    if row is None or row.organisation_id != organisation_id or not row.is_active:
        raise _invalid("Choose an active value from the list.", "value")


def set_setting(
    db: Session, actor: Actor, key: str, *, value: Any, version: int | None, target: Target
) -> None:
    """Store a value for the target. ``version`` is the copy the screen loaded: null for a first
    value. Repeating a first value that is already stored changes nothing (inv#11). The caller
    commits."""
    defn = _changeable(db, actor, key, target)
    try:
        stored = validate_value(defn, value)
    except InvalidValue as exc:
        raise _invalid(str(exc), "value") from None
    check_master_row(db, actor.organisation_id, defn, stored)

    row = _row_for(db, actor.organisation_id, key, target)
    if row is None:
        if version is not None:
            raise _stale()
        row = SettingValue(
            organisation_id=actor.organisation_id,
            key=key,
            scope=defn.scope,
            branch_id=target.branch_id,
            role_id=target.role_id,
            user_id=target.user_id,
            value=stored,
        )
        try:
            with db.begin_nested():
                db.add(row)
        except IntegrityError:  # a parallel first save won: treat this one as a repeat
            row = _row_for(db, actor.organisation_id, key, target)
            if row is None or row.value != stored:
                raise _stale() from None
        return
    if not row.is_active:
        if version is not None and version != row.version:
            raise _stale()
        row.value, row.is_active = stored, True
        db.flush()
        return
    if version is None:
        if row.value != stored:
            raise _stale()  # a "first value" over another user's value
        return
    check_version(row, version)
    if row.value != stored:
        row.value = stored
        db.flush()


def reset_setting(db: Session, actor: Actor, key: str, *, version: int | None, target: Target) -> None:
    """Remove the target's own value (deactivate, inv#5) so the fallback or the default applies
    again. Audited with the old and the new value. The caller commits."""
    defn = _changeable(db, actor, key, target)
    row = _row_for(db, actor.organisation_id, key, target)
    if row is None or not row.is_active:
        return  # nothing set: already the fallback
    check_version(row, version)
    old = from_stored(defn, row.value)
    row.is_active = False
    db.flush()
    new = _resolve_target(_active_rows(db, actor.organisation_id, key), defn, target).value
    record_event(
        db,
        "setting_reset",
        organisation_id=actor.organisation_id,
        user_id=actor.user_id,
        branch_id=target.branch_id,
        table_name="setting_value",
        record_id=row.id,
        ip_address=actor.ip_address,
        after={
            "key": key,
            "branch_id": target.branch_id,
            "role_id": target.role_id,
            "user_id": target.user_id,
            "old_value": to_json(defn, old),
            "new_value": to_json(defn, new),
        },
    )
    db.flush()


# --- Loading a value from the migration (F-05) ----------------------------------------------------


def load_setting_value(db: Session, *, organisation_id: int, key: str, value: Any, target: Target) -> str:
    """Store a value loaded by the migration (F-05-T2; tech spec #36 §Architecture). The same key,
    scope and value checks as ``set_setting``; allowed for Later-stage entries (the value is kept
    until its feature reads it); refused for a secret (inv#7) and for a setting of the server
    installation. No permission or version check: there is no route, only the ``migrate`` command,
    whose operator was checked. Audited by the session hook. Returns ``added``, ``updated`` or
    ``unchanged``."""
    defn = CATALOGUE.get(key)
    if defn is None:
        raise NotFound("This setting does not exist.", code="setting_unknown")
    if defn.secret:
        raise Conflict("A secret setting is never loaded by the migration.", code="setting_secret")
    if defn.installation_only:
        raise Conflict(
            "This setting is set by the server installation and cannot be loaded.",
            code="setting_installation_only",
        )
    _check_target_shape(defn, target)
    found_orgs = [
        found.organisation_id if found is not None else None
        for found in (
            db.get(Branch, target.branch_id) if target.branch_id is not None else None,
            db.get(Role, target.role_id) if target.role_id is not None else None,
            db.get(AppUser, target.user_id) if target.user_id is not None else None,
        )
    ]
    for target_id, found_org in zip(
        (target.branch_id, target.role_id, target.user_id), found_orgs, strict=True
    ):
        if target_id is not None and found_org != organisation_id:
            raise NotFound("Record not found.")
    try:
        stored = validate_value(defn, value)
    except InvalidValue as exc:
        raise _invalid(str(exc), "value") from None
    check_master_row(db, organisation_id, defn, stored)
    row = _row_for(db, organisation_id, key, target)
    if row is None:
        db.add(
            SettingValue(
                organisation_id=organisation_id,
                key=key,
                scope=defn.scope,
                branch_id=target.branch_id,
                role_id=target.role_id,
                user_id=target.user_id,
                value=stored,
            )
        )
        db.flush()
        return "added"
    if row.is_active and row.value == stored:
        return "unchanged"
    row.value, row.is_active = stored, True
    db.flush()
    return "updated"


def add_setting_value(db: Session, *, organisation_id: int, key: str, value: Any, target: Target) -> bool:
    """Store a starting value once (F-11-T2: the role discount limits of tech spec #95 decision 7): only
    while the target never had a value of its own. A value the clinic changed is kept, and so is one it
    cleared (its row stays, inactive). Returns whether it was added."""
    if _row_for(db, organisation_id, key, target) is not None:
        return False
    load_setting_value(db, organisation_id=organisation_id, key=key, value=value, target=target)
    return True


# --- Listing for the screen -----------------------------------------------------------------------


def list_areas(actor: Actor) -> list[dict[str, Any]]:
    return [
        {
            "code": code,
            "title": title,
            "can_change": any(may_change(actor, d) for d in CATALOGUE.values() if d.area == code),
        }
        for code, title in AREAS
    ]


def _user_names(db: Session, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    return {
        row.id: row.full_name
        for row in db.execute(select(AppUser.id, AppUser.full_name).where(AppUser.id.in_(ids)))
    }


def master_options(db: Session, actor: Actor, defn: SettingDef, value: Any) -> list[dict[str, Any]] | None:
    """The select of a ``master_ref`` setting (F-11): the master's rows offered for a new record (active,
    of the organisation, meeting the master's own rule), and the stored row if it is no longer offered,
    marked so. None for any other type."""
    if defn.type != "master_ref":
        return None
    from app.modules.masters.service import active_options

    mdef = _master_model(defn)
    options = [
        {"id": row.id, "label": getattr(row, mdef.display), "offered": True}
        for row in active_options(db, actor, mdef.key)
    ]
    if value is not None and value not in {o["id"] for o in options}:
        row = db.get(mdef.model, value)
        if row is not None and row.organisation_id == actor.organisation_id:
            options.append({"id": row.id, "label": getattr(row, mdef.display), "offered": False})
    return options


def _entry(
    defn: SettingDef,
    actor: Actor,
    resolved: Resolved,
    names: dict[int, str],
    options: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    row = resolved.row
    value = resolved.value
    if defn.secret:
        value = MASK if row is not None else None
    updated_by = row.updated_by if row is not None else None
    updated_at: datetime | None = row.updated_at if row is not None else None
    return {
        "key": defn.key,
        "area": defn.area,
        "label": defn.label,
        "help": defn.help,
        "scope": defn.scope,
        "type": defn.type,
        "default": None if defn.secret else to_json(defn, defn.default),
        "minimum": to_json(defn, defn.minimum),
        "maximum": to_json(defn, defn.maximum),
        "choices": list(defn.choices) if defn.choices is not None else None,
        "nullable": defn.nullable,
        "stage": defn.stage,
        "feature": defn.feature,
        "secret": defn.secret,
        "installation_only": defn.installation_only,
        "can_change": may_change(actor, defn),
        "value": to_json(defn, value),
        "source": resolved.source,
        "version": resolved.own.version if resolved.own is not None else None,
        "updated_by": updated_by,
        "updated_by_name": names.get(updated_by) if updated_by is not None else None,
        "updated_at": updated_at,
        "master": defn.master,
        "options": options,
    }


def list_settings(db: Session, actor: Actor, *, area: str | None, target: Target) -> list[dict[str, Any]]:
    """The settings of ``area`` (all areas when empty) with their value for ``target``."""
    if area is not None and area not in AREA_CODES:
        raise _invalid("Unknown settings area.", "area")
    check_targets_visible(db, actor, target)
    entries = [d for d in CATALOGUE.values() if area is None or d.area == area]
    rows = list(
        db.scalars(
            select(SettingValue).where(
                SettingValue.organisation_id == actor.organisation_id,
                SettingValue.key.in_([d.key for d in entries]),
                SettingValue.is_active.is_(True),
            )
        )
    )
    by_key: dict[str, list[SettingValue]] = {}
    for row in rows:
        by_key.setdefault(row.key, []).append(row)
    resolved = [(d, _resolve_for_screen(by_key.get(d.key, []), d, target)) for d in entries]
    names = _user_names(db, {r.row.updated_by for _, r in resolved if r.row is not None and r.row.updated_by})
    return [_entry(d, actor, r, names, master_options(db, actor, d, r.value)) for d, r in resolved]


def _target_for(defn: SettingDef, target: Target) -> Target:
    """The part of the screen's target that applies to this setting's scope."""
    if defn.scope == "branch":
        return Target(branch_id=target.branch_id)
    if defn.scope == "role":
        return Target(role_id=target.role_id)
    if defn.scope == "user":
        return Target(user_id=target.user_id)
    return Target()


def _resolve_for_screen(rows: Sequence[SettingValue], defn: SettingDef, target: Target) -> Resolved:
    """The value the screen shows. An installation setting shows its effective value: the registry
    default its server-wide readers use (decision 7760574233), never an organisation row."""
    if defn.installation_only:
        return Resolved(_default(defn), "default", None, None)
    return _resolve_target(rows, defn, _target_for(defn, target))


def setting_entry(db: Session, actor: Actor, key: str, target: Target) -> dict[str, Any]:
    """One setting as the listing shows it, for the answer to a change."""
    defn = definition(key)
    resolved = _resolve_for_screen(_active_rows(db, actor.organisation_id, key), defn, target)
    updated_by = resolved.row.updated_by if resolved.row is not None else None
    names = _user_names(db, {updated_by} if updated_by else set())
    return _entry(defn, actor, resolved, names, master_options(db, actor, defn, resolved.value))
