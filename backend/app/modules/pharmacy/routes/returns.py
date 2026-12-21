"""Pharmacy routes: Purchase returns to the supplier (F-14-T3; tech spec #86 §Contracts, return routes).

Registered in F-14-T1 so the later task fills only this file. Every route declares one access rule
(inv#3); every write takes an ``Idempotency-Key`` (inv#11). There is no delete or edit route (inv#5;
returns are not cancelled in F-14).
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.ids import MAX_ID, MIN_ID
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.pharmacy import returns
from app.modules.pharmacy.return_schemas import ReturnIn

router = APIRouter()
VIEW = "pharmacy.view"
MANAGE = "pharmacy.purchases.manage"


@router.get("/returns")
def listing(
    page: int = Query(default=1, ge=1, le=100_000),
    supplier_id: int | None = Query(default=None, ge=MIN_ID, le=MAX_ID),
    invoice_id: int | None = Query(default=None, ge=MIN_ID, le=MAX_ID),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return returns.listing(db, actor, page=page, supplier_id=supplier_id, invoice_id=invoice_id)


@router.post("/returns", status_code=201)
def record(
    body: ReturnIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(MANAGE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /pharmacy/returns", body.model_dump(mode="json"),
        lambda: returns.record(db, actor, body),
    )  # fmt: skip
