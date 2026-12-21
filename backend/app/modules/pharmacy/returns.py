"""Purchase returns to the supplier (F-14-T3; Master PRD F-14-T03; PRD #86 req. 5, 12; REQ-PHA-008; tech
spec #86 §Architecture purchase return, decision 11, lock order).

- A return sends a quantity of an invoice line's batch back to the supplier of that invoice, with a
  reason, at the actor's active clinic branch. The invoice must be saved (409 ``invoice_cancelled``).
- Lock order (inv#11): the invoice row, then the batch row. Two returns of one line or batch run one
  after the other, so neither the line nor the stock can be over-returned.
- The quantity is at most the line's quantity + free quantity less what was already returned from it
  (422 ``return_exceeds_line``) and at most the batch's stock on hand (409 ``stock_insufficient``); the
  batch's ``version`` must be the one the user saw (409 ``stale_record``).
- Value (decision 11; Product Owner decision 7892553583 on #86): each unit at the line's average cost,
  bought and free (quantity x the net rate x quantity bought / (bought + free)), GST at the line's rate
  and the invoice's mode, the total = taxable + GST exactly to the paisa with no round-off (Product Owner
  decision 7900908941 on #86: a debit note, not a bill; ``billing.rounding`` is not applied;
  ``rules.return_amounts``). The returns of a line never credit more than the line's taxable + GST: each
  is capped at what is left of it and the last of the line takes the paisa remainder. The rate stored is
  that average net rate per unit (shown only). The credit is applied to its own invoice up to that
  invoice's outstanding (``applied_amount``); the rest stays on the supplier's account. The invoice keeps
  its rupee total, so after a full return its own round-off is what remains: owed in paise when it was
  rounded up, on the supplier's account when rounded down. The ledger credit is the same exact amount,
  so the ledger balance and the outstanding agree.
- The return takes the next ``purchase_return`` number, moves the stock out through
  ``stock.apply_movement`` (the one stock writer) and posts the ledger credit (the debit note) through
  ``ledger.post`` (the one ledger writer). Returns are not cancelled in F-14.
- Writes run in the caller's transaction; the route (``run_once``) commits. Every refusal comes before
  the first write. Refusals name the field, never a typed value (inv#21).
"""

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.masters.models.pharmacy import Supplier
from app.modules.patients import service as patients
from app.modules.pharmacy import ledger, rules, stock
from app.modules.pharmacy.models import MedicineBatch, PurchaseReturn, SupplierInvoice, SupplierInvoiceLine
from app.modules.pharmacy.purchases import (
    _QUANTITY_LIMIT,
    _QUANTITY_PLACES,
    _clinic_branch,
    _decimal,
    _required,
    _text,
    _thousandths,
)
from app.modules.pharmacy.return_schemas import ReturnIn
from app.modules.settings.numbering import next_number

SERIES = "purchase_return"


def return_out(db: Session, row: PurchaseReturn) -> dict[str, Any]:
    """A return with its value, amounts and quantity as decimal strings."""
    invoice_number, entry_number = db.execute(
        select(SupplierInvoice.invoice_number, SupplierInvoice.entry_number).where(
            SupplierInvoice.id == row.supplier_invoice_id
        )
    ).one()
    item_name = db.scalar(
        select(SupplierInvoiceLine.item_name).where(SupplierInvoiceLine.id == row.supplier_invoice_line_id)
    )
    batch_number, expiry = db.execute(
        select(MedicineBatch.batch_number, MedicineBatch.expiry).where(
            MedicineBatch.id == row.medicine_batch_id
        )
    ).one()
    supplier_name = db.scalar(select(Supplier.name).where(Supplier.id == row.supplier_id))
    return {
        "id": row.id,
        "version": row.version,
        "return_number": row.return_number,
        "branch_id": row.branch_id,
        "supplier_id": row.supplier_id,
        "supplier_name": supplier_name,
        "supplier_invoice_id": row.supplier_invoice_id,
        "entry_number": entry_number,
        "invoice_number": invoice_number,
        "supplier_invoice_line_id": row.supplier_invoice_line_id,
        "medicine_batch_id": row.medicine_batch_id,
        "item_name": item_name,
        "batch_number": batch_number,
        "expiry": expiry.isoformat(),
        "quantity": _thousandths(row.quantity),
        "rate": ledger.money(row.rate),
        "taxable": ledger.money(row.taxable),
        "cgst": ledger.money(row.cgst),
        "sgst": ledger.money(row.sgst),
        "igst": ledger.money(row.igst),
        "round_off": ledger.money(row.round_off),
        "total": ledger.money(row.total),
        "applied_amount": ledger.money(row.applied_amount),
        "on_account": ledger.money(Decimal(row.total) - Decimal(row.applied_amount)),
        "reason": row.reason,
        "returned_on": row.returned_on.isoformat(),
    }


def record(db: Session, actor: Actor, body: ReturnIn) -> dict[str, Any]:
    """Return a quantity of an invoice line's batch to its supplier (a debit note)."""
    branch = _clinic_branch(db, actor)
    if body.invoice_line_id is None:
        raise _required("invoice_line_id", "The invoice line")
    reason = _text(body.reason)
    if reason is None:
        raise _required("reason", "The reason")
    quantity = _decimal(
        body.quantity,
        "quantity",
        "The quantity",
        places=_QUANTITY_PLACES,
        limit=_QUANTITY_LIMIT,
        positive=True,
    )
    line = db.scalar(
        scoped(select(SupplierInvoiceLine), SupplierInvoiceLine, actor, branch_id=branch.id).where(
            SupplierInvoiceLine.id == body.invoice_line_id
        )
    )
    if line is None:
        raise NotFound("Record not found.")
    # Lock order: the invoice, then the batch.
    invoice = db.scalar(
        scoped(select(SupplierInvoice), SupplierInvoice, actor, branch_id=branch.id)
        .where(SupplierInvoice.id == line.supplier_invoice_id)
        .with_for_update(of=SupplierInvoice)
        .execution_options(populate_existing=True)
    )
    if invoice is None:  # pragma: no cover - a line's invoice is at the line's branch
        raise NotFound("Record not found.")
    if invoice.status != rules.SAVED:
        raise Conflict("This invoice is cancelled.", code="invoice_cancelled")
    if invoice.gst_mode is None:  # only a migrated invoice may lack it; no guess is made (inv#9)
        raise Conflict(
            "This invoice has no GST split recorded, so the return cannot be valued.", code="gst_mode_missing"
        )
    mode = invoice.gst_mode
    batch = stock.lock_batches(db, actor, [line.medicine_batch_id], branch_id=branch.id)[0]
    check_version(batch, body.batch_version)

    sums = db.execute(
        select(
            *(
                func.coalesce(func.sum(column), 0)
                for column in (
                    PurchaseReturn.quantity,
                    PurchaseReturn.taxable,
                    PurchaseReturn.cgst,
                    PurchaseReturn.sgst,
                    PurchaseReturn.igst,
                )
            )
        ).where(PurchaseReturn.supplier_invoice_line_id == line.id, PurchaseReturn.is_active.is_(True))
    ).one()
    already, taxable_done, cgst_done, sgst_done, igst_done = (Decimal(v) for v in sums)
    left = Decimal(line.quantity) + Decimal(line.free_quantity) - already
    if quantity > left:
        raise AppError(
            "This is more than is left of the invoice line to return.",
            code="return_exceeds_line",
            status_code=422,
            field="quantity",
            details={"returnable": _thousandths(max(left, Decimal(0)))},
        )
    if quantity > Decimal(batch.quantity):
        raise Conflict(
            "Not enough stock in this batch.",
            code="stock_insufficient",
            field="quantity",
            details={"available": str(batch.quantity)},
        )

    value_left = rules.ReturnLeft(
        quantity=left,
        taxable=Decimal(line.taxable) - taxable_done,
        cgst=Decimal(line.cgst) - cgst_done,
        sgst=Decimal(line.sgst) - sgst_done,
        igst=Decimal(line.igst) - igst_done,
    )
    amounts = rules.return_amounts(
        quantity, line.rate, line.discount_pct, line.gst_pct, mode,
        bought=line.quantity, free=line.free_quantity, left=value_left,
    )  # fmt: skip
    applied = rules.applied_credit(amounts.total, ledger.outstanding_by_invoice(db, [invoice])[invoice.id])
    today = patients.branch_today(db, actor.organisation_id, branch.id)
    row = PurchaseReturn(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        return_number=next_number(db, organisation_id=actor.organisation_id, branch_id=branch.id, key=SERIES),
        supplier_id=invoice.supplier_id,
        supplier_invoice_id=invoice.id,
        supplier_invoice_line_id=line.id,
        medicine_batch_id=batch.id,
        quantity=quantity,
        rate=amounts.rate,
        taxable=amounts.taxable,
        cgst=amounts.cgst,
        sgst=amounts.sgst,
        igst=amounts.igst,
        round_off=amounts.round_off,
        total=amounts.total,
        applied_amount=applied,
        reason=reason,
        returned_on=today,
    )
    db.add(row)
    db.flush()
    stock.apply_movement(
        db, actor, batch, rules.PURCHASE_RETURN, -quantity, source={"purchase_return_id": row.id}
    )
    if amounts.total > 0:
        ledger.post(
            db, actor, branch_id=branch.id, supplier_id=invoice.supplier_id, entry_date=today,
            entry_type="return", credit=amounts.total, supplier_invoice_id=invoice.id,
            purchase_return_id=row.id,
        )  # fmt: skip
    db.flush()
    return {"return": return_out(db, row)}


def listing(
    db: Session,
    actor: Actor,
    *,
    page: int,
    supplier_id: int | None = None,
    invoice_id: int | None = None,
) -> dict[str, Any]:
    """Returns at the user's branches, newest first; filters by supplier and invoice; paged."""
    query = scoped(select(PurchaseReturn), PurchaseReturn, actor).where(PurchaseReturn.is_active.is_(True))
    if supplier_id is not None:
        query = query.where(PurchaseReturn.supplier_id == supplier_id)
    if invoice_id is not None:
        query = query.where(PurchaseReturn.supplier_invoice_id == invoice_id)
    total = int(db.scalar(select(func.count()).select_from(query.subquery())) or 0)
    size = patients.page_size(db, actor)
    rows = db.scalars(
        query.order_by(PurchaseReturn.returned_on.desc(), PurchaseReturn.id.desc())
        .limit(size)
        .offset((page - 1) * size)
    )
    return {"items": [return_out(db, r) for r in rows], "total": total, "page": page, "page_size": size}
