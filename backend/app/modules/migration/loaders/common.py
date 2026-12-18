"""What every loader shares (F-05-T04; tech spec #36 §Architecture req. 5).

- ``read_rows``: the rows of an A.1 table with their legacy key, column names in lower case; a
  ``secret`` column only when the caller asks (the final run's users loader);
- ``validated``: a row checked by F-04's ``validate_row`` for its ``MasterDef``, the single authority
  for what a master allows, with references to inactive rows allowed (legacy masters are loaded
  inactive). A row that breaks a rule is never dropped: the offending value is left empty (it stays
  in ``legacy_record``), a required name that is empty becomes ``(missing name)``, a value that would
  break a unique index gets the legacy key appended, a required value that cannot be kept takes the
  loader's stated fallback, each is listed as an issue (rule code and field, never the value) and
  the row is loaded inactive (REQ-MD-003);
- ``main_branch``: the branch of the first ``tbl_Hospital`` row, home of the departments;
- ``source_active``, ``created_at`` and ``linked``: the status, the creation time (local time to
  UTC, 1 January 1900 empty, an unreadable date listed) and a code that points to another master
  (an inactive legacy master when it is missing, REQ-MIG-106).
"""

from collections.abc import Iterator
from typing import Any

from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.models.base import CODE_LEN, NAME_LEN
from app.modules.masters.catalogue import MASTERS
from app.modules.masters.framework import MasterDef, validate_row
from app.modules.migration import columns as colreg
from app.modules.migration import convert
from app.modules.migration.engine import RunContext, ensure_legacy_master, resolve
from app.modules.org.models import Branch
from app.modules.settings.service import get_setting

MISSING = "(missing {field})"
HOSPITAL = "tbl_Hospital"


def source_name(ctx: RunContext, table: str) -> str | None:
    """The source's own spelling of ``table`` when the run reads it (it holds rows), else None."""
    return next((t for t in ctx.tables if t.lower() == table.lower()), None)


def source_columns(ctx: RunContext, table: str) -> set[str]:
    name = source_name(ctx, table)
    return {c.lower() for c in ctx.reader.columns(name)} if name else set()


def read_rows(
    ctx: RunContext, table: str, *, include_secrets: bool = False
) -> Iterator[tuple[str, dict[str, Any]]]:
    """(legacy key, row) for each row of ``table`` that has a key; a row without one, or a repeat
    of a key, is left to ``archive_tables``, which lists it."""
    name = source_name(ctx, table)
    if name is None:
        return
    columns = colreg.selectable(name, ctx.reader.columns(name), include_secrets=include_secrets)
    key_columns = [k.lower() for k in colreg.key_columns(table)]
    seen: set[str] = set()
    for source_row in ctx.reader.rows(name, columns):
        row = {k.lower(): v for k, v in source_row.items()}
        del source_row
        parts = [row.get(k) for k in key_columns]
        if not key_columns or any(p is None or str(p).strip() == "" for p in parts):
            continue
        key = "|".join(str(p).strip() for p in parts)
        if key in seen:
            continue
        seen.add(key)
        yield key, row


def _order(key: str) -> tuple[int, str]:
    return (int(key), "") if key.isdigit() else (2**63, key)


def first_key(ctx: RunContext, table: str) -> str | None:
    keys = [key for key, _ in read_rows(ctx, table)]
    return min(keys, key=_order) if keys else None


def main_branch(ctx: RunContext) -> Branch | None:
    key = first_key(ctx, HOSPITAL)
    branch_id = resolve(ctx, HOSPITAL, key, "branch") if key is not None else None
    return ctx.db.get(Branch, branch_id) if branch_id is not None else None


def branch_of(ctx: RunContext, legacy_branch: Any) -> int | None:
    """The branch a source branch number (``branchid``) became: the ``tbl_Hospital`` row of that key."""
    key = convert.text(legacy_branch)
    return resolve(ctx, HOSPITAL, key, "branch") if key is not None else None


def actor(ctx: RunContext) -> Actor:
    """The operator as the actor of F-04's checks: every branch of the organisation."""
    return Actor(user_id=ctx.operator_id, organisation_id=ctx.organisation_id, all_branches=True)


def converted(ctx: RunContext, table: str, key: str, field: str, fn: Any, value: Any) -> Any:
    """``fn(value)``, or None with an issue when the value cannot be read."""
    try:
        return fn(value)
    except convert.Unparsed as exc:
        ctx.issue(table, key, str(exc), field=field)
        return None


def validated(
    ctx: RunContext,
    master: str,
    data: dict[str, Any],
    *,
    current: Any,
    table: str,
    key: str,
    fallbacks: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    """The values to store and whether the row meets every rule of the master. A new row first
    takes what the master derives (``prepare``, for example a treatment's category defaults).
    ``fallbacks`` gives a required field that cannot keep its value the value it is loaded with
    (inactive and listed)."""
    mdef: MasterDef = MASTERS[master]
    db: Session = ctx.db
    data = dict(data)
    if current is None and mdef.prepare is not None:
        mdef.prepare(db, actor(ctx), data)
    ok = True
    for _ in range(4):
        cleaned, errors = validate_row(
            db, actor(ctx), mdef, data, current=current, masters=MASTERS, allow_inactive_refs=True
        )
        if not errors:
            return cleaned, ok
        ok = False
        for error in errors:
            ctx.issue(table, key, error.code, field=error.field, target_table=mdef.model.__tablename__)
            name = error.field
            if name is None:
                continue
            fdef = mdef.field_map.get(name)
            if name == mdef.display and error.code == "required":
                data[name] = MISSING.format(field=name)
            elif error.code == "duplicate_value" and fdef is not None and isinstance(data.get(name), str):
                suffix = f" ({key})" if name == mdef.display else f"-{key}"
                limit = fdef.max_length or (CODE_LEN if fdef.type == "code" else NAME_LEN)
                data[name] = str(data[name])[: max(limit - len(suffix), 1)] + suffix
            elif fallbacks is not None and name in fallbacks:
                data[name] = fallbacks[name]
            else:
                data[name] = None
    raise ValueError(f"{table} row {key} could not be made valid for {master}.")


def current_of(ctx: RunContext, model: Any, table: str, key: str) -> Any:
    """The record a source row became in an earlier run, or None."""
    found = resolve(ctx, table, key, model.__tablename__)
    return ctx.db.get(model, found) if found is not None else None


def time_zone(ctx: RunContext) -> str:
    """The time zone of the source's local times: the main branch's, else the organisation's."""
    branch = main_branch(ctx)
    if branch is not None and branch.time_zone:
        return branch.time_zone
    return str(get_setting("org.time_zone", organisation_id=ctx.organisation_id, db=ctx.db))


def created_at(ctx: RunContext, table: str, key: str, value: Any, zone: str) -> dict[str, Any]:
    """``created_at`` from a source creation time; nothing when it is empty, the 1 January 1900
    placeholder or unreadable (listed), so the load time is kept."""
    found = converted(ctx, table, key, "created_at", lambda v: convert.local_to_utc(v, zone), value)
    return {} if found is None else {"created_at": found}


def source_active(ctx: RunContext, table: str, key: str, value: Any) -> bool:
    """A source status: empty is active; a status that cannot be read is listed and inactive."""
    if convert.text(value) is None:
        return True
    try:
        found = convert.flag(value)
    except convert.Unparsed as exc:
        ctx.issue(table, key, str(exc), field="is_active")
        return False
    return found is not False


def linked(
    ctx: RunContext,
    table: str,
    key: str,
    field: str,
    model: Any,
    legacy_table: str,
    code: Any,
    values: dict[str, Any] | None = None,
) -> int | None:
    """The record a source code points to (by its legacy key); when it is missing, an inactive
    legacy master built from what the referencing row holds (``values``, else a name made from the
    code), listed. Empty or 0 means no link."""
    found = convert.text(code)
    if found is None or found == "0":
        return None
    if len(found) > 64:
        ctx.issue(table, key, "too_long", field=field)
        return None
    target = resolve(ctx, legacy_table, found, model.__tablename__)
    if target is not None:
        return target
    snapshot = values if values is not None else {"name": f"(legacy {found})"[:NAME_LEN]}
    return int(ensure_legacy_master(ctx, model, legacy_table, found, snapshot).id)


def active_values(current: Any, ok: bool) -> dict[str, Any]:
    """A new record is active when ``ok``; an existing one is never re-activated by a run, only
    deactivated when ``ok`` is false. ``ok`` is false when the row breaks a rule or, where the
    loader passes the source status, when the source has the record inactive. So an
    administrator's own deactivation is kept, but an administrator's reactivation of a record the
    source has inactive (or that breaks a rule) does not survive the next run."""
    if current is None:
        return {"is_active": ok}
    return {} if ok else {"is_active": False}
