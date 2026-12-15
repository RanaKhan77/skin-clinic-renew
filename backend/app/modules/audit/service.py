"""Audit trail (REQ-AUD-001, TR-BE-14).

1. Automatic: a session hook writes one audit row for every insert, update and delete of an audited
   model in the same transaction, with before and after values. Secret columns are masked.
2. Explicit: ``record_event`` for things that are not a row change (sign-in, failed sign-in,
   lock-out, viewing a clinical photo, approvals with a reason).

The actor comes from ``session.info["actor"]`` (set by the auth dependency) or a system actor.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import event, insert, inspect
from sqlalchemy.orm import Session, UOWTransaction

from app.core.request_context import Actor, current_request_id
from app.modules.audit.models import AuditLog

MASK = "***"
_IGNORED_COLUMNS = {"created_at", "updated_at", "created_by", "updated_by", "version"}


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (dict, list)):
        return value
    return str(value)


def _actor(session: Session) -> Actor | None:
    actor = session.info.get("actor")
    return actor if isinstance(actor, Actor) else None


def _row_values(obj: Any, *, which: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    state = inspect(obj)
    masked = set(getattr(obj, "__audit_masked__", ()))
    before: dict[str, Any] = {}
    after: dict[str, Any] = {}
    for attr in state.mapper.column_attrs:
        key = attr.key
        if key in _IGNORED_COLUMNS:
            continue
        # state.dict / history never trigger a database load inside the flush.
        if which == "insert":
            value = state.dict.get(key)
            if value is not None:
                after[key] = MASK if key in masked else _json_value(value)
            continue
        if which == "delete":
            if key in state.dict:
                before[key] = MASK if key in masked else _json_value(state.dict[key])
            continue
        hist = state.attrs[key].history
        if hist.has_changes():
            old = hist.deleted[0] if hist.deleted else None
            new = hist.added[0] if hist.added else None
            before[key] = MASK if key in masked else _json_value(old)
            after[key] = MASK if key in masked else _json_value(new)
    return (before or None), (after or None)


def _record_id(obj: Any) -> str | None:
    # The identity key is assigned only after the flush finishes; the primary key value is already
    # in the instance dict for inserts, updates and deletes.
    pk = inspect(obj).dict.get("id")
    return str(pk) if pk is not None else None


def _action_for_update(before: dict[str, Any] | None, after: dict[str, Any] | None) -> str:
    if after and "is_active" in after and len(after) == 1:
        return "deactivate" if after["is_active"] is False else "reactivate"
    return "update"


@event.listens_for(Session, "after_flush")
def _audit_after_flush(session: Session, flush_context: UOWTransaction) -> None:
    if session.info.get("audit_disabled"):
        return
    actor = _actor(session)
    rows: list[dict[str, Any]] = []
    for which, objects in (("insert", session.new), ("update", session.dirty), ("delete", session.deleted)):
        for obj in objects:
            if not getattr(type(obj), "__audited__", False):
                continue
            if which == "update" and not session.is_modified(obj, include_collections=False):
                continue
            before, after = _row_values(obj, which=which)
            if which == "update" and not (before or after):
                continue
            action = _action_for_update(before, after) if which == "update" else which
            org_id = getattr(obj, "organisation_id", None)
            if org_id is None and type(obj).__tablename__ == "organisation":
                org_id = obj.id
            rows.append(
                {
                    "organisation_id": org_id
                    if org_id is not None
                    else (actor.organisation_id if actor else None),
                    "branch_id": getattr(obj, "branch_id", None)
                    or (actor.active_branch_id if actor else None),
                    "user_id": actor.user_id if actor else None,
                    "action": action,
                    "table_name": type(obj).__tablename__,
                    "record_id": _record_id(obj),
                    "before": before,
                    "after": after,
                    "request_id": current_request_id(),
                    "ip_address": actor.ip_address if actor else None,
                }
            )
    if rows:
        session.connection().execute(insert(AuditLog), rows)


@event.listens_for(Session, "before_flush")
def _stamp_users(session: Session, flush_context: UOWTransaction, instances: Any) -> None:
    """Fill created_by / updated_by from the actor (REQ-DM-002)."""
    actor = _actor(session)
    if actor is None or actor.user_id is None:
        return
    for obj in session.new:
        if hasattr(obj, "created_by") and obj.created_by is None:
            obj.created_by = actor.user_id
            obj.updated_by = actor.user_id
    for obj in session.dirty:
        if hasattr(obj, "updated_by") and session.is_modified(obj, include_collections=False):
            obj.updated_by = actor.user_id


def record_event(
    session: Session,
    action: str,
    *,
    organisation_id: int | None,
    user_id: int | None = None,
    branch_id: int | None = None,
    table_name: str | None = None,
    record_id: str | int | None = None,
    description: str | None = None,
    reason: str | None = None,
    ip_address: str | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    """Write an audit row for an event that is not a row change (sign-in, viewing a photo, ...)."""
    session.add(
        AuditLog(
            organisation_id=organisation_id,
            branch_id=branch_id,
            user_id=user_id,
            action=action,
            table_name=table_name,
            record_id=str(record_id) if record_id is not None else None,
            description=description,
            reason=reason,
            after=after,
            request_id=current_request_id(),
            ip_address=ip_address,
        )
    )
