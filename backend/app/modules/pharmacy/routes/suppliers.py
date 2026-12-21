"""Pharmacy routes: Suppliers with balances and the supplier ledger (F-14-T3; tech spec #86 §Contracts,
supplier routes).

Registered in F-14-T1 so the later task fills only this file. Every route declares one access rule
(inv#3). Read only: balances, running balances and outstanding are computed on read. Supplier master
details are edited in Admin > Masters (F-04), not here.
"""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.patients.schemas import MAX_SEARCH_LEN
from app.modules.pharmacy import ledger

router = APIRouter()
VIEW = "pharmacy.view"


@router.get("/suppliers")
def suppliers(
    q: str = Query(default="", max_length=MAX_SEARCH_LEN),
    page: int = Query(default=1, ge=1, le=100_000),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ledger.suppliers(db, actor, q, page)


@router.get("/suppliers/{supplier_id}/ledger")
def supplier_ledger(
    supplier_id: int,
    start: date | None = Query(default=None, alias="from"),
    end: date | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1, le=100_000),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return ledger.supplier_ledger(db, actor, supplier_id, start=start, end=end, page=page)
