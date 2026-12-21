"""Pharmacy routes: Supplier payments, allocations and cancel (F-14-T3; tech spec #86 §Contracts,
payment routes).

Registered in F-14-T1 so the later task fills only this file. Every route declares one access rule
(inv#3); every write takes an ``Idempotency-Key`` (inv#11); an allocation or a cancel also carries the
payment's ``version``. There is no delete or edit route (inv#5).
"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.ids import MAX_ID, MIN_ID
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.pharmacy import payments
from app.modules.pharmacy.payment_schemas import AllocateIn, PaymentCancelIn, PaymentIn

router = APIRouter()
VIEW = "pharmacy.view"
PAY = "pharmacy.suppliers.pay"


@router.get("/supplier-payments")
def listing(
    page: int = Query(default=1, ge=1, le=100_000),
    supplier_id: int | None = Query(default=None, ge=MIN_ID, le=MAX_ID),
    status: Literal["saved", "cancelled"] | None = None,
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return payments.listing(db, actor, page=page, supplier_id=supplier_id, status=status)


@router.post("/supplier-payments", status_code=201)
def record(
    body: PaymentIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(PAY),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /pharmacy/supplier-payments", body.model_dump(mode="json"),
        lambda: payments.record(db, actor, body),
    )  # fmt: skip


@router.post("/supplier-payments/{payment_id}/allocations")
def allocate(
    payment_id: int,
    body: AllocateIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(PAY),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /pharmacy/supplier-payments/{payment_id}/allocations",
        body.model_dump(mode="json"), lambda: payments.allocate(db, actor, payment_id, body), status_code=200,
    )  # fmt: skip


@router.post("/supplier-payments/{payment_id}/cancel")
def cancel(
    payment_id: int,
    body: PaymentCancelIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(PAY),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /pharmacy/supplier-payments/{payment_id}/cancel",
        body.model_dump(mode="json"), lambda: payments.cancel(db, actor, payment_id, body), status_code=200,
    )  # fmt: skip
