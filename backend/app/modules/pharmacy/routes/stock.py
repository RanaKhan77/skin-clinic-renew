"""Pharmacy routes: Options, stock by item and batch, expiry, reorder and dead-stock lists (F-14-T5; tech
spec #86 §Contracts, stock routes).

Registered in F-14-T1 so the later task fills only this file. Every route declares one access rule
(inv#3): ``pharmacy.view``. Read only: expiry, near expiry, the reorder and dead-stock lists are computed
on read. There is no write or delete route here (inv#5).
"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.patients.schemas import MAX_SEARCH_LEN
from app.modules.pharmacy import reads

router = APIRouter()
VIEW = "pharmacy.view"
# The window the expiry screen may choose, as the setting's own range (1 to 3650 days).
MAX_DAYS = 3650


@router.get("/options")
def options(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.options(db, actor)


@router.get("/stock")
def stock(
    q: str = Query(default="", max_length=MAX_SEARCH_LEN),
    kind: Literal["medicine", "consumable", "retail"] | None = None,
    hide_empty: bool = False,
    page: int = Query(default=1, ge=1, le=100_000),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.stock(db, actor, q=q, kind=kind, hide_empty=hide_empty, page=page)


@router.get("/stock/batches/{batch_id}")
def batch(
    batch_id: int,
    page: int = Query(default=1, ge=1, le=100_000),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.batch_detail(db, actor, batch_id, page)


@router.get("/stock/expiry")
def expiry(
    days: int | None = Query(default=None, ge=1, le=MAX_DAYS),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return reads.expiry(db, actor, days)


@router.get("/stock/reorder")
def reorder(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.reorder(db, actor)


@router.get("/stock/dead")
def dead(actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return reads.dead(db, actor)
