"""Pharmacy routes: Supplier invoices: preview, save, previous purchase, cancel (F-14-T2), the list and
the detail (F-14-T5) (tech spec #86 §Contracts, purchase routes).

Registered in F-14-T1 so the later task fills only this file. Every route declares one access rule
(inv#3); every write takes an ``Idempotency-Key`` (inv#11); a cancel also carries the invoice's
``version``. There is no delete or edit route (inv#5; decision 1: cancel and re-enter). The fixed paths
(``/purchases/preview``, ``/purchases/previous``) come before any ``/purchases/{invoice_id}`` path.
"""

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.ids import MAX_ID, MIN_ID
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.patients.schemas import MAX_SEARCH_LEN
from app.modules.pharmacy import purchases, reads
from app.modules.pharmacy.purchase_schemas import PurchaseCancelIn, PurchaseIn

router = APIRouter()
VIEW = "pharmacy.view"
MANAGE = "pharmacy.purchases.manage"
CANCEL = "pharmacy.purchases.cancel"


@router.get("/purchases/previous")
def previous(
    medicine_id: int = Query(ge=MIN_ID, le=MAX_ID),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return purchases.previous(db, actor, medicine_id)


@router.post("/purchases/preview")
def preview(
    body: PurchaseIn, actor: Actor = require(MANAGE), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return purchases.preview(db, actor, body)


@router.post("/purchases", status_code=201)
def save(
    body: PurchaseIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /pharmacy/purchases", body.model_dump(mode="json"),
        lambda: purchases.save(db, actor, body),
    )  # fmt: skip


@router.post("/purchases/{invoice_id}/cancel")
def cancel(
    invoice_id: int,
    body: PurchaseCancelIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(CANCEL),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /pharmacy/purchases/{invoice_id}/cancel",
        body.model_dump(mode="json"), lambda: purchases.cancel(db, actor, invoice_id, body), status_code=200,
    )  # fmt: skip


@router.get("/purchases")
def listing(
    status: Literal["saved", "cancelled", "due", "overdue", "part_paid", "paid"] | None = None,
    supplier_id: int | None = Query(default=None, ge=MIN_ID, le=MAX_ID),
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
    q: str = Query(default="", max_length=MAX_SEARCH_LEN),
    page: int = Query(default=1, ge=1, le=100_000),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.purchases(
        db, actor, status=status, supplier_id=supplier_id, start=start, end=end, q=q, page=page
    )


@router.get("/purchases/{invoice_id}")
def detail(invoice_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.purchase(db, actor, invoice_id)
