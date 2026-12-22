"""Follow-ups API (F-16; decision 7910169204 on #106, scope 1 to 4, 6).

Every route declares one access rule (inv#3): ``followups.view`` to read the lists, a follow-up and its
calls; ``followups.manage`` to book (with ``appointments.manage``, checked by the service), log calls,
close and reopen; ``followups.create`` to add one by hand. A journey's follow-ups and the options answer
either ``followups.view`` or ``followups.create`` (a doctor adds one from the journey page). Writes take
an ``Idempotency-Key`` (inv#11) and a ``version`` where they change a follow-up. There is no delete
route (inv#5). Only ids, dates, the tab and the search text travel in query strings.
"""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.ids import MAX_ID
from app.core.permissions import require, require_any
from app.core.request_context import Actor
from app.modules.followups import service
from app.modules.followups.schemas import AddIn, BookIn, CallIn, ReasonIn

router = APIRouter(tags=["followups"])
VIEW = "followups.view"
MANAGE = "followups.manage"
CREATE = "followups.create"


@router.get("/followups/options")
def options(actor: Actor = require_any(VIEW, CREATE), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.options(db, actor)


@router.get("/followups")
def lists(
    tab: str = "due",
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1, le=100_000),
    order: str = "due",
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.lists(db, actor, tab, q=q, page=page, order=order, day_from=date_from, day_to=date_to)


@router.post("/followups", status_code=201)
def add(
    body: AddIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(CREATE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /followups", body.model_dump(mode="json"),
        lambda: service.add(db, actor, body),
    )  # fmt: skip


@router.post("/followups/calls", status_code=201)
def log_call(
    body: CallIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Log a call on a follow-up, a missed appointment or a journey with sessions not booked."""
    return run_once(
        db, actor, idempotency_key, "POST /followups/calls", body.model_dump(mode="json"),
        lambda: service.log_call(db, actor, body),
    )  # fmt: skip


@router.get("/followups/calls")
def calls(
    follow_up_id: int | None = Query(default=None, ge=1, le=MAX_ID),
    appointment_id: int | None = Query(default=None, ge=1, le=MAX_ID),
    journey_id: int | None = Query(default=None, ge=1, le=MAX_ID),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """The calls of one target, newest first (calls are never edited or deleted)."""
    return service.calls(
        db, actor, follow_up_id=follow_up_id, appointment_id=appointment_id, journey_id=journey_id
    )


@router.get("/followups/journeys/{journey_id}")
def journey_follow_ups(
    journey_id: int, actor: Actor = require_any(VIEW, CREATE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return service.journey_follow_ups(db, actor, journey_id)


@router.get("/followups/patients/{patient_id}/coming")
def coming(patient_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    """The patient's coming appointments across all their active treatments (REQ-FUP-004, AC-FUP-03)."""
    return service.coming(db, actor, patient_id)


@router.post("/followups/{follow_up_id}/book", status_code=201)
def book(
    follow_up_id: int,
    body: BookIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Book an appointment from the follow-up (F-08's booking; also needs ``appointments.manage``)."""
    return run_once(
        db, actor, idempotency_key, f"POST /followups/{follow_up_id}/book", body.model_dump(mode="json"),
        lambda: service.book(db, actor, follow_up_id, body),
    )  # fmt: skip


@router.post("/followups/{follow_up_id}/close")
def close(
    follow_up_id: int,
    body: ReasonIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Close a follow-up without a booking, with a reason (decision 3)."""
    return run_once(
        db, actor, idempotency_key, f"POST /followups/{follow_up_id}/close", body.model_dump(mode="json"),
        lambda: service.close(db, actor, follow_up_id, body), status_code=200,
    )  # fmt: skip


@router.post("/followups/{follow_up_id}/reopen")
def reopen(
    follow_up_id: int,
    body: ReasonIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Reopen a closed follow-up, with a reason."""
    return run_once(
        db, actor, idempotency_key, f"POST /followups/{follow_up_id}/reopen", body.model_dump(mode="json"),
        lambda: service.reopen(db, actor, follow_up_id, body), status_code=200,
    )  # fmt: skip


# Last: the fixed paths above must match before this one.
@router.get("/followups/{follow_up_id}")
def details(follow_up_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.details(db, actor, follow_up_id)
