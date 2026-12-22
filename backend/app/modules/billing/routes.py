"""Billing API: consultation and procedure bills, the preview, the bill reads, the options and the visits to
bill (F-11-T2; tech spec #95 §Contracts, routes).

Every route declares one access rule (inv#3): the reads need ``billing.view``, a bill and its preview
``billing.create``. Every write takes an ``Idempotency-Key`` (inv#11); the preview writes nothing and takes
none. There is no delete route (inv#5). Edit and cancel (F-11-T5), payments and refunds (F-11-T4), the day
close (F-11-T6) and the prints (F-11-T3) are on their own routers.
"""

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.billing import bills
from app.modules.billing.schemas import ConsultationBillIn, ProcedureBillIn
from app.modules.patients.schemas import MAX_PAGE, PlainText

router = APIRouter(tags=["billing"])
VIEW = "billing.view"
CREATE = "billing.create"
SEARCH_MAX = 60


@router.get("/billing/options")
def options(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return bills.options(db, actor)


@router.get("/billing/visits")
def visits(
    day: date | None = Query(default=None, alias="date"),
    q: PlainText = Query(default="", max_length=SEARCH_MAX, description="Patient number or OP number"),
    page: int = Query(default=1, ge=1, le=MAX_PAGE),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return bills.visits_to_bill(db, actor, day=day, q=q, page=page)


# --- Fixed paths of /billing/bills first ---------------------------------------------------------------


@router.post("/billing/bills/consultation", status_code=201)
def create_consultation_bill(
    body: ConsultationBillIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(CREATE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    found: dict[str, Any] = {}

    def action() -> dict[str, Any]:
        found.update(bills.create_consultation(db, actor, body))
        return found

    # Only the fields sent: a journey given empty is another request than a journey left out.
    payload = body.model_dump(mode="json", exclude_unset=True)
    return run_once(
        db, actor, idempotency_key, "POST /billing/bills/consultation", payload, action,
        status_code=lambda: 201 if found["created"] else 200,
    )  # fmt: skip


@router.post("/billing/bills/procedure", status_code=201)
def create_procedure_bill(
    body: ProcedureBillIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(CREATE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /billing/bills/procedure", body.model_dump(mode="json"),
        lambda: bills.create_procedure(db, actor, body),
    )  # fmt: skip


@router.post("/billing/bills/preview")
def preview_procedure_bill(
    body: ProcedureBillIn, actor: Actor = require(CREATE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return bills.preview(db, actor, body)


@router.get("/billing/bills")
def list_bills(
    tab: Literal["today", "all"] = "all",
    category: str | None = Query(default=None, max_length=20, description="The bill category's code"),
    status: Literal["unpaid", "part_paid", "paid", "cancelled"] | None = None,
    patient_id: int | None = None,
    doctor_id: int | None = None,
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1, le=MAX_PAGE),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wanted = bills.BillFilter(tab, category, status, patient_id, doctor_id, from_date, to_date)
    return bills.list_bills(db, actor, wanted, page=page)


@router.get("/billing/bills/{bill_id}")
def bill(bill_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return bills.bill_detail(db, actor, bill_id)
