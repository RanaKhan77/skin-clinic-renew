"""Appointments API (F-08-T1): the day view, the slots of a doctor, the Needs attention list, and clinic
holidays and doctors' leave; (F-08-T2) booking, reschedule, cancel, arrival, Arrived today and an
appointment with its events; (F-08-T3) the missed list and Close (tech spec #55 §Contracts, routes).

Every route declares one access rule (inv#3): ``appointments.view`` to read,
``appointments.manage`` to book, reschedule, cancel and mark arrival, and
``appointments.schedule.manage`` to add, edit, deactivate and reactivate holidays and leave. Creates
take an ``Idempotency-Key`` (inv#11); edits and (de)activations a ``version``. There is no delete
route (inv#5). Only ids and dates travel in query strings.
"""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.appointments import service
from app.modules.appointments.schemas import (
    AppointmentIn,
    ArriveIn,
    CancelIn,
    CloseMissedIn,
    HolidayEditIn,
    HolidayIn,
    LeaveEditIn,
    LeaveIn,
    RescheduleIn,
    VersionIn,
)

router = APIRouter(tags=["appointments"])
VIEW = "appointments.view"
SCHEDULE = "appointments.schedule.manage"
MANAGE = "appointments.manage"


@router.get("/appointments/day")
def day(
    day: date | None = Query(default=None, alias="date"),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.day_view(db, actor, day)


@router.get("/appointments/options")
def options(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.options(db, actor)


@router.get("/appointments/slots")
def slots(
    doctor_id: int,
    day: date = Query(alias="date"),
    branch_id: int | None = None,
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.slots(db, actor, doctor_id, day, branch_id)


@router.get("/appointments/attention")
def attention(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.attention(db, actor)


# --- Holidays -------------------------------------------------------------------------------------


@router.get("/appointments/holidays")
def holidays(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.list_holidays(db, actor, date_from, date_to)


@router.post("/appointments/holidays", status_code=201)
def add_holiday(
    body: HolidayIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(SCHEDULE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /appointments/holidays", body.model_dump(mode="json"),
        lambda: service.add_holiday(db, actor, body),
    )  # fmt: skip


@router.patch("/appointments/holidays/{holiday_id}")
def edit_holiday(
    holiday_id: int, body: HolidayEditIn, actor: Actor = require(SCHEDULE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.edit_holiday(db, actor, holiday_id, body)
    db.commit()
    return result


@router.post("/appointments/holidays/{holiday_id}/deactivate")
def deactivate_holiday(
    holiday_id: int, body: VersionIn, actor: Actor = require(SCHEDULE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.set_holiday_active(db, actor, holiday_id, body.version, active=False)
    db.commit()
    return result


@router.post("/appointments/holidays/{holiday_id}/reactivate")
def reactivate_holiday(
    holiday_id: int, body: VersionIn, actor: Actor = require(SCHEDULE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.set_holiday_active(db, actor, holiday_id, body.version, active=True)
    db.commit()
    return result


# --- Doctors' leave -------------------------------------------------------------------------------


@router.get("/appointments/leave")
def leave(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    doctor_id: int | None = None,
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.list_leave(db, actor, date_from, date_to, doctor_id)


@router.post("/appointments/leave", status_code=201)
def add_leave(
    body: LeaveIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(SCHEDULE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /appointments/leave", body.model_dump(mode="json"),
        lambda: service.add_leave(db, actor, body),
    )  # fmt: skip


@router.patch("/appointments/leave/{leave_id}")
def edit_leave(
    leave_id: int, body: LeaveEditIn, actor: Actor = require(SCHEDULE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.edit_leave(db, actor, leave_id, body)
    db.commit()
    return result


@router.post("/appointments/leave/{leave_id}/deactivate")
def deactivate_leave(
    leave_id: int, body: VersionIn, actor: Actor = require(SCHEDULE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.set_leave_active(db, actor, leave_id, body.version, active=False)
    db.commit()
    return result


@router.post("/appointments/leave/{leave_id}/reactivate")
def reactivate_leave(
    leave_id: int, body: VersionIn, actor: Actor = require(SCHEDULE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    result = service.set_leave_active(db, actor, leave_id, body.version, active=True)
    db.commit()
    return result


# --- Booking, reschedule, cancel and arrival (F-08-T2) --------------------------------------------


@router.post("/appointments", status_code=201)
def book(
    body: AppointmentIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /appointments", body.model_dump(mode="json"),
        lambda: service.book(db, actor, body),
    )  # fmt: skip


@router.get("/appointments/arrived")
def arrived(
    doctor_id: int | None = None, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return service.arrived_today(db, actor, doctor_id)


@router.get("/appointments/missed")
def missed_list(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return service.missed_list(db, actor, date_from, date_to)


@router.post("/appointments/{appointment_id}/close-missed")
def close_missed(
    appointment_id: int,
    body: CloseMissedIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Close a missed appointment without rebooking (decision 11); it stays Missed."""
    return run_once(
        db, actor, idempotency_key, f"POST /appointments/{appointment_id}/close-missed",
        body.model_dump(mode="json"), lambda: service.close_missed(db, actor, appointment_id, body),
        status_code=200,
    )  # fmt: skip


@router.post("/appointments/{appointment_id}/reschedule")
def reschedule(
    appointment_id: int,
    body: RescheduleIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /appointments/{appointment_id}/reschedule",
        body.model_dump(mode="json"), lambda: service.reschedule(db, actor, appointment_id, body),
        status_code=200,
    )  # fmt: skip


@router.post("/appointments/{appointment_id}/cancel")
def cancel(
    appointment_id: int,
    body: CancelIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /appointments/{appointment_id}/cancel",
        body.model_dump(mode="json"), lambda: service.cancel(db, actor, appointment_id, body),
        status_code=200,
    )  # fmt: skip


@router.post("/appointments/{appointment_id}/arrive", status_code=201)
def arrive(
    appointment_id: int,
    body: ArriveIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """201 when the visit is opened; 200 with the stored visit when the appointment had already
    arrived, also for a first click that lost a race to another (a repeated click opens one visit).
    Every answer goes through the request-id rule: a key is required and bound to its body and
    endpoint (Verify R2)."""
    opened: list[bool] = []

    def action() -> dict[str, Any]:
        result, created = service.arrival(db, actor, appointment_id, body)
        opened.append(created)
        return result

    return run_once(
        db, actor, idempotency_key, f"POST /appointments/{appointment_id}/arrive",
        body.model_dump(mode="json"), action, status_code=lambda: 201 if opened[-1] else 200,
    )  # fmt: skip


# Last: the fixed paths above must match before this one.
@router.get("/appointments/{appointment_id}")
def details(
    appointment_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return service.appointment_details(db, actor, appointment_id)
