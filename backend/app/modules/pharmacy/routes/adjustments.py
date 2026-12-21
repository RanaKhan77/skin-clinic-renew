"""Pharmacy routes: Stock adjustments with a reason (F-14-T4).

Registered in F-14-T1 so the later task fills only this file. Every route declares one access rule
(inv#3): ``pharmacy.view`` to read the history, ``pharmacy.stock.adjust`` to adjust. Every write takes
an ``Idempotency-Key`` (inv#11). There is no edit or delete route (inv#5).
"""

from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.idempotency import HEADER, run_once
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.pharmacy import adjustments
from app.modules.pharmacy.adjustment_schemas import AdjustmentIn

router = APIRouter()


@router.get("/adjustments")
def list_adjustments(
    batch_id: int | None = None,
    medicine_id: int | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=adjustments.MAX_PAGE_SIZE),
    actor: Actor = require("pharmacy.view"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return adjustments.list_adjustments(
        db, actor, batch_id=batch_id, medicine_id=medicine_id, page=page, page_size=page_size
    )


@router.post("/adjustments")
def adjust_stock(
    body: AdjustmentIn,
    key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require("pharmacy.stock.adjust"),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, key, "POST /pharmacy/adjustments", body.model_dump(mode="json"),
        lambda: adjustments.adjust(db, actor, body),
    )  # fmt: skip
