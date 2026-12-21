"""Stock adjustments with a reason (F-14-T4; PRD #86 req. 4, 7, 12; REQ-PHA-008, BR-PHA-041; tech spec #86
§Architecture "Stock adjustment", lock order).

An adjustment adds or removes stock on one batch with a reason from the Stock adjustment reasons master
(the reason's direction must allow it), an optional note and the batch ``version`` the user saw. The
batch is locked and read afresh before the version is checked; the stock itself changes only through
``stock.apply_movement``, which refuses a removal beyond what is on hand (409 ``stock_insufficient``).
Expired batches and consumables are adjustable: this is how they are cleared and used up. Nothing is
edited or deleted afterwards (inv#5); the session hook audits the adjustment, the movement and the batch.
"""

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.models.base import Quantity
from app.modules.access.models import AppUser
from app.modules.masters.models.pharmacy import Medicine, StockAdjustmentReason
from app.modules.patients.service import active_clinic_branch
from app.modules.pharmacy import rules, stock
from app.modules.pharmacy.adjustment_schemas import AdjustmentIn
from app.modules.pharmacy.models import MedicineBatch, StockAdjustment, StockMovement

MAX_PAGE_SIZE = 200


def _text(value: Decimal) -> str:
    """A quantity as the decimal string the list shows (3 places); never a float in JSON (inv#10)."""
    return format(Decimal(value).quantize(Decimal(1).scaleb(-(Quantity.scale or 0))), "f")


def _reason_for(db: Session, actor: Actor, body: AdjustmentIn) -> StockAdjustmentReason:
    reason = db.scalar(
        scoped(select(StockAdjustmentReason), StockAdjustmentReason, actor).where(
            StockAdjustmentReason.id == body.reason_id
        )
    )
    if reason is None:
        raise NotFound("Record not found.")
    if not reason.is_active:
        raise AppError("Choose an active reason.", code="invalid_value", status_code=422, field="reason_id")
    if reason.direction != rules.BOTH and reason.direction != body.direction:
        raise AppError(
            "This reason does not allow adding stock."
            if body.direction == rules.IN
            else "This reason does not allow removing stock.",
            code="reason_direction",
            status_code=422,
            field="reason_id",
        )
    return reason


def adjust(db: Session, actor: Actor, body: AdjustmentIn) -> dict[str, Any]:
    """Apply one adjustment at the actor's active clinic branch. The caller runs it inside the
    idempotent request transaction."""
    branch = active_clinic_branch(db, actor)
    reason = _reason_for(db, actor, body)
    # The batch row is locked and read afresh, then the version the user saw is compared with it.
    batch = stock.lock_batches(db, actor, [body.batch_id], branch_id=branch.id)[0]
    check_version(batch, body.version)
    signed = body.quantity if body.direction == rules.IN else -body.quantity
    with db.begin_nested():  # a refused removal leaves no adjustment row behind
        row = StockAdjustment(
            organisation_id=batch.organisation_id,
            branch_id=batch.branch_id,
            medicine_batch_id=batch.id,
            reason_id=reason.id,
            quantity=signed,
            note=body.note.strip() or None if body.note else None,
        )
        db.add(row)
        db.flush()
        movement = stock.apply_movement(
            db, actor, batch, rules.ADJUSTMENT, signed, source={"stock_adjustment_id": row.id}
        )
    return {
        "id": row.id,
        "batch_id": batch.id,
        "reason_id": reason.id,
        "direction": body.direction,
        "quantity": _text(signed),
        "quantity_after": _text(movement.quantity_after),
        "note": row.note,
        "movement_id": movement.id,
        "batch_version": batch.version,
    }


def list_adjustments(
    db: Session,
    actor: Actor,
    *,
    batch_id: int | None = None,
    medicine_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """The adjustment history at the actor's active branch, newest first."""
    page = max(page, 1)
    page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
    query = (
        scoped(
            select(StockAdjustment, MedicineBatch, Medicine, StockAdjustmentReason, AppUser.full_name),
            StockAdjustment,
            actor,
            branch_id=actor.active_branch_id,
        )
        .join(MedicineBatch, MedicineBatch.id == StockAdjustment.medicine_batch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .join(StockAdjustmentReason, StockAdjustmentReason.id == StockAdjustment.reason_id)
        .outerjoin(AppUser, AppUser.id == StockAdjustment.created_by)
    )
    if batch_id is not None:
        query = query.where(StockAdjustment.medicine_batch_id == batch_id)
    if medicine_id is not None:
        query = query.where(MedicineBatch.medicine_id == medicine_id)
    total = int(db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)
    rows = db.execute(
        query.order_by(StockAdjustment.created_at.desc(), StockAdjustment.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    after = _quantity_after(db, [r[0].id for r in rows])
    items = [
        {
            "id": adj.id,
            "created_at": adj.created_at,
            "created_by": who,
            "batch_id": batch.id,
            "batch_number": batch.batch_number,
            "expiry": batch.expiry,
            "medicine_id": item.id,
            "item_name": item.name,
            "item_kind": item.kind,
            "direction": rules.IN if adj.quantity > 0 else rules.OUT,
            "quantity": adj.quantity,
            "quantity_after": after.get(adj.id),
            "reason_id": reason.id,
            "reason": reason.name,
            "note": adj.note,
        }
        for adj, batch, item, reason, who in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def _quantity_after(db: Session, adjustment_ids: list[int]) -> dict[int, Decimal]:
    if not adjustment_ids:
        return {}
    return {
        adj_id: Decimal(after)
        for adj_id, after in db.execute(
            select(StockMovement.stock_adjustment_id, StockMovement.quantity_after).where(
                StockMovement.stock_adjustment_id.in_(adjustment_ids)
            )
        )
        if adj_id is not None
    }
