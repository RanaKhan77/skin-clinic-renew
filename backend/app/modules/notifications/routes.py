"""Top bar › Bell (F-21-T01; REQ-NTF-001). Every signed-in user reads and marks only their own
notifications; nothing here creates one (later features call ``service.notify``)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import signed_in
from app.core.request_context import Actor
from app.modules.notifications import service
from app.modules.notifications.models import Notification
from app.modules.notifications.schemas import MarkedOut, NotificationOut, NotificationPage, UnreadOut
from app.modules.settings.service import get_setting

router = APIRouter(prefix="/notifications", tags=["notifications"])
MAX_PAGE_SIZE = 100


@router.get("", response_model=NotificationPage)
def my_notifications(
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_PAGE_SIZE),
    actor: Actor = signed_in(),
    db: Session = Depends(get_db),
) -> NotificationPage:
    size = page_size or int(
        get_setting("notifications.page_size", organisation_id=actor.organisation_id, db=db)
    )
    found = service.list_mine(db, actor, page=page, page_size=size)
    return NotificationPage(
        items=[NotificationOut.model_validate(n) for n in found.items],
        total=found.total,
        unread=found.unread,
        page=found.page,
        page_size=found.page_size,
    )


@router.get("/unread-count", response_model=UnreadOut)
def unread_count(actor: Actor = signed_in(), db: Session = Depends(get_db)) -> UnreadOut:
    poll = int(get_setting("notifications.poll_seconds", organisation_id=actor.organisation_id, db=db))
    return UnreadOut(
        unread=service.unread_count(db, actor),
        poll_seconds=poll,
        enabled=service.enabled(actor.organisation_id, db),
    )


@router.post("/read-all", response_model=MarkedOut)
def mark_all_read(actor: Actor = signed_in(), db: Session = Depends(get_db)) -> MarkedOut:
    marked = service.mark_all_read(db, actor)
    db.commit()
    return MarkedOut(marked=marked, unread=service.unread_count(db, actor))


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(
    notification_id: int, actor: Actor = signed_in(), db: Session = Depends(get_db)
) -> Notification:
    row = service.mark_read(db, actor, notification_id)
    db.commit()
    db.refresh(row)
    return row
