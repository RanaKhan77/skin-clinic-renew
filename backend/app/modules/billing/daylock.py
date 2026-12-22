"""The day lock (F-11-T1; PRD #95 req. 17; PO decision 6; tech spec #95 §Architecture, Day close and the day
lock; Open architecture decision 17).

A transaction-level PostgreSQL advisory lock on a 64-bit key built from the branch id and the day. Every
payment, allocation, refund, expense and cancel dated to a day takes it **shared** (``hold``) and then
checks that the day has no active close (``ensure_open``, 409 ``day_closed``); a close or a reopen takes
it **exclusive**. So a close waits for the writes in flight, and a write that waited sees the close.
Released at commit or rollback. The lock is the first of the billing lock order: day lock → patient row
→ payment row → bill rows in id order → the series counter.
"""

import hashlib
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.billing.models import CLOSED, DayClose

DAY_CLOSED = "This day is closed. An administrator can reopen it."


def lock_key(branch_id: int, day: date) -> int:
    """The signed 64-bit advisory key of a branch's day, worked out here so no value is sent to the
    database as text (as ``appointments.service._lock``)."""
    digest = hashlib.blake2b(f"billing.day:{branch_id}:{day.toordinal()}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big", signed=True)


def hold(db: Session, branch_id: int, day: date, *, exclusive: bool = False) -> None:
    """Take the day lock of ``branch_id`` and ``day`` in the caller's transaction: shared for a money
    write, exclusive for a close or a reopen."""
    take = func.pg_advisory_xact_lock if exclusive else func.pg_advisory_xact_lock_shared
    db.execute(select(take(lock_key(branch_id, day))))


def ensure_open(db: Session, actor: Actor, branch_id: int, day: date) -> None:
    """409 ``day_closed`` while the branch's day has an active close (call after ``hold``)."""
    closed = db.scalar(
        scoped(select(DayClose.id), DayClose, actor).where(
            DayClose.branch_id == branch_id,
            DayClose.business_date == day,
            DayClose.status == CLOSED,
            DayClose.is_active.is_(True),
        )
    )
    if closed is not None:
        raise Conflict(DAY_CLOSED, code="day_closed")
