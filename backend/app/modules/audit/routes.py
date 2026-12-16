"""Admin › Activity history (F-21-T02; REQ-AUD-002, BR-NTF-060). Read-only: every route here is
a GET with ``audit.view`` (Master PRD §3.2: Admin full, Manager view). No route anywhere changes
or deletes an audit row; the database refuses it as well (inv#18)."""

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.audit import activity
from app.modules.audit.schemas import ActivityOptions, ActivityOut, ActivityPage
from app.modules.settings.service import get_setting

router = APIRouter(prefix="/admin/activity", tags=["admin"])
VIEW = "audit.view"
MAX_PAGE_SIZE = 200


def _invalid(message: str, field: str) -> AppError:
    return AppError(message, field=field, code="validation_error", status_code=422)


@router.get("", response_model=ActivityPage)
def search_activity(
    date_from: date | None = None,
    date_to: date | None = None,
    type: str | None = Query(default=None, max_length=40),
    user_id: int | None = None,
    table: str | None = Query(default=None, max_length=60),
    record_id: str | None = Query(default=None, max_length=64),
    branch_id: int | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> ActivityPage:
    if type is not None and type not in activity.TYPES:
        raise _invalid("Unknown activity type.", "type")
    if date_from and date_to and date_from > date_to:
        raise _invalid("The start date is after the end date.", "date_to")
    size = page_size or int(get_setting("activity.page_size", organisation_id=actor.organisation_id, db=db))
    filters = activity.Filters(
        date_from=date_from,
        date_to=date_to,
        type=type,
        user_id=user_id,
        table=table or None,
        record_id=record_id or None,
        branch_id=branch_id,
    )
    found = activity.search(db, actor, filters, page=page, page_size=size)
    return ActivityPage(
        items=[
            ActivityOut(
                id=r.log.id,
                occurred_at=r.log.occurred_at,
                user_id=r.log.user_id,
                user_name=r.user_name,
                branch_id=r.log.branch_id,
                branch_code=r.branch_code,
                branch_name=r.branch_name,
                action=r.log.action,
                type_label=activity.type_label(r.log.action),
                table_name=r.log.table_name,
                table_label=activity.table_label(r.log.table_name),
                record_id=r.log.record_id,
                record_label=activity.record_label(r.log),
                description=activity.describe(r.log),
                reason=r.log.reason,
                before=r.log.before,
                after=r.log.after,
            )
            for r in found.items
        ],
        total=found.total,
        page=found.page,
        page_size=found.page_size,
    )


@router.get("/options", response_model=ActivityOptions)
def activity_options(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> ActivityOptions:
    return ActivityOptions.model_validate(activity.options(db, actor))
