"""The generic master service (F-04-T1; PRD #25 req. 1 and 11; tech spec #25 §Architecture).

- Permissions (inv#3): the route accepts ``masters.view`` or ``masters.pharmacy.manage``; each call
  here then checks the master's own read or write rule (``MasterDef.view`` / ``manage``) and
  answers 403 otherwise.
- Scoping (inv#2): every read goes through ``scoped``; another organisation's ids answer 404 and its
  rows are refused as references exactly like missing ones.
- No deletion (inv#5): there is no delete here or in the routes. Deactivated values stay on the
  records that use them and are not offered for new ones; locked values (``system_code`` set) are
  never deactivated or renamed.
- Edits and status changes send the ``version`` they loaded (inv#11); creates are run once per
  ``Idempotency-Key`` by the route. Every write is audited by the session hook (inv#6).
"""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.masters import usage
from app.modules.masters.catalogue import MASTERS
from app.modules.masters.framework import (
    FieldError,
    MasterDef,
    option_clauses,
    output,
    reference_target,
    validate_row,
)

STATUSES = ("all", "active", "inactive")


def get_master(key: str) -> MasterDef:
    try:
        return MASTERS[key]
    except KeyError:
        raise NotFound("Unknown master.") from None


def can_view(actor: Actor, mdef: MasterDef) -> bool:
    return any(actor.can(code) for code in (*mdef.view, *mdef.manage))


def can_manage(actor: Actor, mdef: MasterDef) -> bool:
    return any(actor.can(code) for code in mdef.manage)


def _viewable(actor: Actor, key: str) -> MasterDef:
    mdef = get_master(key)
    if not can_view(actor, mdef):
        raise Forbidden("You do not have permission to view this master.")
    return mdef


def _manageable(actor: Actor, key: str) -> MasterDef:
    mdef = get_master(key)
    if not can_manage(actor, mdef):
        raise Forbidden("You do not have permission to change this master.")
    return mdef


def _raise(error: FieldError) -> None:
    raise AppError(error.message, code=error.code, status_code=error.status, field=error.field)


# --- Output ---------------------------------------------------------------------------------------


def _field_out(mdef: MasterDef) -> list[dict[str, Any]]:
    return [
        {
            "name": f.name,
            "label": f.label,
            "type": f.type,
            "required": f.required,
            "max_length": f.max_length,
            "minimum": output(f.minimum),
            "maximum": output(f.maximum),
            "choices": list(f.choices),
            "ref": f.ref,
            "unique": f.unique,
            "in_list": f.in_list,
            "importable": f.importable,
            "immutable": f.immutable,
        }
        for f in mdef.fields
    ]


def serialize(mdef: MasterDef, record: Any) -> dict[str, Any]:
    system_code = getattr(record, "system_code", None)
    return {
        "id": record.id,
        "version": record.version,
        "is_active": record.is_active,
        "locked": system_code is not None,
        "system_code": system_code,
        "values": {f.name: output(getattr(record, f.name)) for f in mdef.fields},
    }


def _references(db: Session, mdef: MasterDef, record: Any) -> dict[str, Any]:
    """The referenced rows' names, shown even when they are inactive."""
    refs: dict[str, Any] = {}
    for f in mdef.fields:
        value = getattr(record, f.name)
        if f.type != "ref" or value is None:
            continue
        target = reference_target(MASTERS, f.ref or "")
        row = db.get(target.model, value)
        refs[f.name] = (
            None
            if row is None
            else {"id": row.id, "name": getattr(row, target.display), "is_active": row.is_active}
        )
    return refs


# --- Reads ----------------------------------------------------------------------------------------


def list_masters(db: Session, actor: Actor) -> list[dict[str, Any]]:
    """The masters the actor may see, with their fields, active and inactive counts, and whether
    they may be imported from Excel (setting ``masters.excel_import``, F-04-T4)."""
    from app.modules.settings.service import get_setting

    import_enabled = bool(get_setting("masters.excel_import", organisation_id=actor.organisation_id, db=db))
    result = []
    for mdef in MASTERS.values():
        if not can_view(actor, mdef):
            continue
        model = mdef.model
        query = scoped(select(model.is_active, func.count()), model, actor).group_by(model.is_active)
        counts = {bool(active): n for active, n in db.execute(query)}
        result.append(
            {
                "key": mdef.key,
                "title": mdef.title,
                "group": mdef.group,
                "kind": mdef.kind,
                "fields": _field_out(mdef),
                "counts": {"active": counts.get(True, 0), "inactive": counts.get(False, 0)},
                "may_manage": can_manage(actor, mdef),
                "import_enabled": import_enabled,
            }
        )
    return result


def _ordered(mdef: MasterDef, query: Select[Any]) -> Select[Any]:
    model = mdef.model
    order: list[Any] = []
    if hasattr(model, "sort_order"):
        order.append(model.sort_order.asc().nulls_last())
    order.append(func.lower(getattr(model, mdef.display)))
    return query.order_by(*order, model.id)


def list_rows(
    db: Session, actor: Actor, key: str, *, q: str | None, status: str, limit: int, offset: int
) -> dict[str, Any]:
    mdef = _viewable(actor, key)
    if status not in STATUSES:
        raise AppError(
            "Choose all, active or inactive.", code="invalid_status", status_code=422, field="status"
        )
    model = mdef.model
    query = scoped(select(model), model, actor)
    if status != "all":
        query = query.where(model.is_active.is_(status == "active"))
    if q and q.strip():
        needle = q.strip().lower()
        query = query.where(
            or_(*(func.lower(getattr(model, name)).contains(needle, autoescape=True) for name in mdef.search))
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    records = db.scalars(_ordered(mdef, query).limit(limit).offset(offset)).all()
    used = usage.used_in(db, model.__tablename__, [r.id for r in records])
    items = []
    for record in records:
        row = serialize(mdef, record)
        row["used_in"] = used[record.id]
        row["used"] = sum(u["count"] for u in used[record.id])
        items.append(row)
    return {"items": items, "total": total}


def _fetch(db: Session, actor: Actor, mdef: MasterDef, record_id: int) -> Any:
    model = mdef.model
    record = db.scalar(scoped(select(model).where(model.id == record_id), model, actor))
    if record is None:
        raise NotFound("Record not found.")
    return record


def get_row(db: Session, actor: Actor, key: str, record_id: int) -> dict[str, Any]:
    mdef = _viewable(actor, key)
    record = _fetch(db, actor, mdef, record_id)
    return {**serialize(mdef, record), "refs": _references(db, mdef, record)}


def active_options(db: Session, actor: Actor, key: str) -> Sequence[Any]:
    """The rows offered for a new record (a picker of a later feature): active, of the actor's
    organisation, and meeting the master's own rule (for tax rates: valid today, cess only while
    the setting is on). No masters permission is needed: the record's own feature checks access."""
    mdef = get_master(key)
    query = scoped(select(mdef.model), mdef.model, actor).where(*option_clauses(db, actor, mdef))
    return db.scalars(_ordered(mdef, query)).all()


# --- Writes ---------------------------------------------------------------------------------------


UNIQUE_VIOLATION = "23505"


def _integrity_error(exc: IntegrityError, conflict: AppError) -> AppError:
    """A uniqueness violation (SQLSTATE 23505) answers ``conflict``; any other integrity error (a
    CHECK, foreign key or not-null rule the checks did not catch) answers 422 invalid_value. The
    message never repeats the database's text, which may carry the values."""
    if getattr(exc.orig, "sqlstate", None) == UNIQUE_VIOLATION:
        return conflict
    return AppError("A value is not valid for this record.", code="invalid_value", status_code=422)


def _flush(db: Session) -> None:
    """Flush; a uniqueness race the checks could not see answers 409 like a duplicate."""
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        duplicate = Conflict("This value is already in use.", code="duplicate_value")
        raise _integrity_error(exc, duplicate) from None


def _validated(
    db: Session, actor: Actor, mdef: MasterDef, data: Mapping[str, Any], current: Any = None
) -> dict[str, Any]:
    cleaned, errors = validate_row(db, actor, mdef, data, current=current, masters=MASTERS)
    if errors:
        _raise(errors[0])
    return cleaned


def create(db: Session, actor: Actor, key: str, data: Mapping[str, Any]) -> dict[str, Any]:
    mdef = _manageable(actor, key)
    if mdef.prepare is not None:
        data = dict(data)
        mdef.prepare(db, actor, data)
    values = _validated(db, actor, mdef, data)
    record = mdef.model(organisation_id=actor.organisation_id, is_active=True, **values)
    db.add(record)
    _flush(db)
    if mdef.on_activate is not None:
        mdef.on_activate(db, record)
    return serialize(mdef, record)


def _same_name(db: Session, actor: Actor, mdef: MasterDef, name: str) -> Any:
    """The row of the actor's organisation whose name equals ``name`` without regard to case, if any."""
    model = mdef.model
    return db.scalar(
        scoped(select(model), model, actor).where(func.lower(model.name) == name.strip().lower()).limit(1)
    )


def add_inline(db: Session, actor: Actor, key: str, data: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    """Add a value to a simple master from another feature's screen (F-09: a diagnosis keyword typed on
    the consultation, AC-CON-04). The calling route checked its own rule, so there is no
    ``masters.manage`` check here; the master's own validation and insert run unchanged. A name equal to
    an active value (case ignored) returns that value; equal to an inactive one answers 409
    ``value_inactive`` (inv#19: the administrator reactivates it). Answers ``(row, created)``. Nothing
    is renamed, deactivated or reactivated; the insert is audited like any master row."""
    mdef = get_master(key)
    name = data.get("name")
    if isinstance(name, str) and name.strip():
        existing = _same_name(db, actor, mdef, name)
        if existing is not None:
            return _existing_or_inactive(mdef, existing), False
    values = _validated(db, actor, mdef, data)
    record = mdef.model(organisation_id=actor.organisation_id, is_active=True, **values)
    try:
        # Added inside the savepoint: begin_nested() flushes pending objects before the SAVEPOINT, so a
        # unique violation of an object added outside it would abort the whole transaction (review F1).
        with db.begin_nested():
            db.add(record)
            db.flush()
    except IntegrityError as exc:
        # A parallel add of the same name committed first: answer with that value.
        existing = _same_name(db, actor, mdef, str(values.get("name", "")))
        if existing is None or getattr(exc.orig, "sqlstate", None) != UNIQUE_VIOLATION:
            raise _integrity_error(
                exc, Conflict("This value is already in use.", code="duplicate_value")
            ) from None
        return _existing_or_inactive(mdef, existing), False
    return serialize(mdef, record), True


def _existing_or_inactive(mdef: MasterDef, existing: Any) -> dict[str, Any]:
    if not existing.is_active:
        raise Conflict(
            "This value exists but is inactive. Ask an administrator to reactivate it.",
            code="value_inactive",
            field="name",
        )
    return serialize(mdef, existing)


def update(db: Session, actor: Actor, key: str, record_id: int, data: Mapping[str, Any]) -> dict[str, Any]:
    mdef = _manageable(actor, key)
    record = _fetch(db, actor, mdef, record_id)
    changes = dict(data)
    version = changes.pop("version", None)
    check_version(record, version if isinstance(version, int) and not isinstance(version, bool) else None)
    for name, value in _validated(db, actor, mdef, changes, current=record).items():
        setattr(record, name, value)
    _flush(db)
    return serialize(mdef, record)


def set_active(
    db: Session, actor: Actor, key: str, record_id: int, *, version: int | None, active: bool
) -> dict[str, Any]:
    mdef = _manageable(actor, key)
    record = _fetch(db, actor, mdef, record_id)
    check_version(record, version)
    if not active and getattr(record, "system_code", None) is not None:
        raise Conflict("The system needs this value: it cannot be deactivated.", code="locked_value")
    if record.is_active != active:
        record.is_active = active
        _flush(db)
        if active and mdef.on_activate is not None:
            mdef.on_activate(db, record)
    return serialize(mdef, record)


def fetch_for(db: Session, actor: Actor, key: str, record_id: int, *, write: bool) -> Any:
    """A record of master ``key`` for the dedicated child routes (doctor branches and timings,
    treatment rates and required details): the master's read or write rule first (403), then the
    record of the actor's organisation (404 otherwise)."""
    mdef = _manageable(actor, key) if write else _viewable(actor, key)
    return _fetch(db, actor, mdef, record_id)


def flush_unique(db: Session, message: str, code: str, field: str | None = None) -> None:
    """Flush; a uniqueness race the checks could not see answers 409 with ``code``."""
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        raise _integrity_error(exc, Conflict(message, code=code, field=field)) from None
