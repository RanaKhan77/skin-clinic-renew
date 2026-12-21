"""Supplier payments, later allocation and cancel (F-14-T3; Master PRD F-14-T03; PRD #86 req. 6, 12;
REQ-PHA-009; tech spec #86 §Architecture supplier payments and the ledger, lock order).

- *Record*: a payment to a supplier at the actor's active clinic branch: date (not after today on the
  branch clock), mode (an active payment mode), reference, amount, notes, and allocations to one or
  more of the supplier's saved invoices at the same branch, part or full. Each allocation is at most
  the invoice's outstanding (422 ``allocation_exceeds_outstanding``), together at most the amount (422
  ``allocation_exceeds_payment``) (``rules.allocate_check``); another supplier's or branch's invoice is
  refused (422 ``invalid_value``), a cancelled one 409 ``invoice_cancelled``. The rest stays on account.
  The payment takes the next ``supplier_payment`` number and posts one ledger credit for the amount.
- *Allocate*: apply what is left on account of a payment to invoices later, from its ``version``, with
  the same checks. A further allocation to an invoice the payment already pays is added to it: the
  earlier allocation row is kept, inactive, and a new one holds the sum (nothing edited in place).
  An allocation moves no money, so it posts nothing to the ledger.
- *Cancel*: from its ``version`` with a reason: the allocations are released (inactive), a reversing
  ledger debit is posted and the payment is marked cancelled with who, when and why (inv#5).
- A supplier no longer active may still be paid: what is owed to it does not end with the master.
- Lock order (inv#11): the payment row, then invoice rows in id order. Writes run in the caller's
  transaction; the route (``run_once``) commits. Every refusal comes before the first write. Refusals
  name the field, never a typed value (inv#21).
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.masters.models.lists import PaymentMode
from app.modules.masters.models.pharmacy import Supplier
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.pharmacy import ledger, rules
from app.modules.pharmacy.models import SupplierInvoice, SupplierPayment, SupplierPaymentAllocation
from app.modules.pharmacy.payment_schemas import AllocateIn, AllocationIn, PaymentCancelIn, PaymentIn
from app.modules.pharmacy.purchases import (
    _MONEY_LIMIT,
    _MONEY_PLACES,
    _clinic_branch,
    _decimal,
    _invalid,
    _required,
    _text,
)
from app.modules.settings.numbering import next_number

SERIES = "supplier_payment"


# --- Output ----------------------------------------------------------------------------------------


def payment_out(db: Session, payment: SupplierPayment) -> dict[str, Any]:
    """A payment with its allocations; amounts as decimal strings. ``allocated`` and ``unapplied`` count
    the active allocations only (none once cancelled)."""
    rows = db.execute(
        select(SupplierPaymentAllocation, SupplierInvoice.entry_number, SupplierInvoice.invoice_number)
        .join(SupplierInvoice, SupplierInvoice.id == SupplierPaymentAllocation.supplier_invoice_id)
        .where(SupplierPaymentAllocation.supplier_payment_id == payment.id)
        .order_by(SupplierPaymentAllocation.id)
    ).all()
    allocated = sum((Decimal(a.amount) for a, _, _ in rows if a.is_active), Decimal(0))
    unapplied = Decimal(payment.amount) - allocated if payment.status == rules.SAVED else Decimal(0)
    supplier_name = db.scalar(select(Supplier.name).where(Supplier.id == payment.supplier_id))
    mode_name = db.scalar(select(PaymentMode.name).where(PaymentMode.id == payment.payment_mode_id))
    return {
        "id": payment.id,
        "version": payment.version,
        "payment_number": payment.payment_number,
        "branch_id": payment.branch_id,
        "supplier_id": payment.supplier_id,
        "supplier_name": supplier_name,
        "paid_on": payment.paid_on.isoformat(),
        "payment_mode_id": payment.payment_mode_id,
        "payment_mode_name": mode_name,
        "reference": payment.reference,
        "amount": ledger.money(payment.amount),
        "allocated": ledger.money(allocated),
        "unapplied": ledger.money(unapplied),
        "status": payment.status,
        "notes": payment.notes,
        "cancelled_at": payment.cancelled_at.isoformat() if payment.cancelled_at else None,
        "cancelled_reason": payment.cancelled_reason,
        "allocations": [
            {
                "id": a.id,
                "invoice_id": a.supplier_invoice_id,
                "entry_number": entry_number,
                "invoice_number": invoice_number,
                "amount": ledger.money(a.amount),
                "is_active": a.is_active,
            }
            for a, entry_number, invoice_number in rows
        ],
    }


# --- Allocations -----------------------------------------------------------------------------------


def _parse(given: Sequence[AllocationIn]) -> list[tuple[int, Decimal]]:
    out: list[tuple[int, Decimal]] = []
    for i, a in enumerate(given):
        if a.invoice_id is None:
            raise _required(f"allocations[{i}].invoice_id", "The invoice")
        amount = _decimal(
            a.amount, f"allocations[{i}].amount", "The amount", places=_MONEY_PLACES, limit=_MONEY_LIMIT,
            positive=True,
        )  # fmt: skip
        out.append((a.invoice_id, amount))
    return out


def _lock_invoices(
    db: Session, actor: Actor, branch: Branch, supplier_id: int, wanted: list[tuple[int, Decimal]]
) -> list[SupplierInvoice]:
    """Lock the allocated invoices in id order; each must be this supplier's, at this branch, saved."""
    ids = sorted({invoice_id for invoice_id, _ in wanted})
    if not ids:
        return []
    found = {
        row.id: row
        for row in db.scalars(
            scoped(select(SupplierInvoice), SupplierInvoice, actor, branch_id=branch.id)
            .where(SupplierInvoice.id.in_(ids), SupplierInvoice.is_active.is_(True))
            .order_by(SupplierInvoice.id)
            .with_for_update(of=SupplierInvoice)
            .execution_options(populate_existing=True)
        )
    }
    for i, (invoice_id, _) in enumerate(wanted):
        invoice = found.get(invoice_id)
        if invoice is None or invoice.supplier_id != supplier_id:
            raise _invalid(
                "Choose an invoice of this supplier at this branch.", f"allocations[{i}].invoice_id"
            )
        if invoice.status != rules.SAVED:
            raise Conflict(
                "This invoice is cancelled.", code="invoice_cancelled", field=f"allocations[{i}].invoice_id"
            )
    return list(found.values())


def _check(available: Decimal, wanted: list[tuple[int, Decimal]], owed: dict[int, Decimal]) -> None:
    refusal = rules.allocate_check(available, wanted, owed)
    if refusal is None:
        return
    code, index = refusal
    if code == "allocation_exceeds_outstanding":
        raise AppError(
            "This is more than is outstanding on the invoice.", code=code, status_code=422,
            field=f"allocations[{index}].amount",
        )  # fmt: skip
    if code == "allocation_exceeds_payment":
        raise AppError(
            "The allocations add up to more than the payment has left.", code=code, status_code=422,
            field="allocations",
        )  # fmt: skip
    raise _invalid("This invoice is listed more than once.", f"allocations[{index}].invoice_id")


def _allocate(db: Session, actor: Actor, payment: SupplierPayment, wanted: list[tuple[int, Decimal]]) -> None:
    """Insert the allocations; one already active for an invoice is replaced by one holding the sum."""
    current = {
        a.supplier_invoice_id: a
        for a in db.scalars(
            select(SupplierPaymentAllocation).where(
                SupplierPaymentAllocation.supplier_payment_id == payment.id,
                SupplierPaymentAllocation.is_active.is_(True),
            )
        )
    }
    for invoice_id, amount in wanted:
        earlier = current.get(invoice_id)
        if earlier is not None:
            earlier.is_active = False
            db.flush()  # the partial unique index allows one active row per payment and invoice
            amount += Decimal(earlier.amount)
        db.add(
            SupplierPaymentAllocation(
                organisation_id=actor.organisation_id, branch_id=payment.branch_id,
                supplier_payment_id=payment.id, supplier_invoice_id=invoice_id, amount=amount,
            )
        )  # fmt: skip
    db.flush()


def _active_total(db: Session, payment_id: int) -> Decimal:
    return Decimal(
        db.scalar(
            select(func.coalesce(func.sum(SupplierPaymentAllocation.amount), 0)).where(
                SupplierPaymentAllocation.supplier_payment_id == payment_id,
                SupplierPaymentAllocation.is_active.is_(True),
            )
        )
        or 0
    )


def _locked_payment(db: Session, actor: Actor, branch: Branch, payment_id: int) -> SupplierPayment:
    payment = db.scalar(
        scoped(select(SupplierPayment), SupplierPayment, actor, branch_id=branch.id)
        .where(SupplierPayment.id == payment_id, SupplierPayment.is_active.is_(True))
        .with_for_update(of=SupplierPayment)
        .execution_options(populate_existing=True)
    )
    if payment is None:
        raise NotFound("Record not found.")
    return payment


def _not_cancelled(payment: SupplierPayment) -> None:
    if payment.status != rules.SAVED:
        raise Conflict("This payment is cancelled.", code="payment_cancelled")


# --- Record, allocate, cancel ----------------------------------------------------------------------


def record(db: Session, actor: Actor, body: PaymentIn) -> dict[str, Any]:
    """Record a payment to a supplier and apply it to invoices; the rest stays on account."""
    branch = _clinic_branch(db, actor)
    today = patients.branch_today(db, actor.organisation_id, branch.id)
    if body.supplier_id is None:
        raise _required("supplier_id", "The supplier")
    supplier = db.scalar(scoped(select(Supplier), Supplier, actor).where(Supplier.id == body.supplier_id))
    if supplier is None:
        raise _invalid("Choose a supplier.", "supplier_id")
    if body.paid_on is None:
        raise _required("paid_on", "The payment date")
    if body.paid_on > today:
        raise _invalid("The payment date cannot be after today.", "paid_on")
    if body.payment_mode_id is None:
        raise _required("payment_mode_id", "The payment mode")
    mode = db.scalar(
        scoped(select(PaymentMode.id), PaymentMode, actor).where(
            PaymentMode.id == body.payment_mode_id, PaymentMode.is_active.is_(True)
        )
    )
    if mode is None:
        raise _invalid("Choose an active payment mode.", "payment_mode_id")
    amount = _decimal(
        body.amount, "amount", "The amount", places=_MONEY_PLACES, limit=_MONEY_LIMIT, positive=True
    )
    wanted = _parse(body.allocations)
    invoices = _lock_invoices(db, actor, branch, supplier.id, wanted)
    _check(amount, wanted, ledger.outstanding_by_invoice(db, invoices))

    payment = SupplierPayment(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        payment_number=next_number(
            db, organisation_id=actor.organisation_id, branch_id=branch.id, key=SERIES
        ),
        supplier_id=supplier.id,
        paid_on=body.paid_on,
        payment_mode_id=mode,
        reference=_text(body.reference),
        amount=amount,
        status=rules.SAVED,
        notes=_text(body.notes),
    )
    db.add(payment)
    db.flush()
    _allocate(db, actor, payment, wanted)
    ledger.post(
        db, actor, branch_id=branch.id, supplier_id=supplier.id, entry_date=body.paid_on,
        entry_type="payment", credit=amount, supplier_payment_id=payment.id,
    )  # fmt: skip
    db.flush()
    return {"payment": payment_out(db, payment)}


def allocate(db: Session, actor: Actor, payment_id: int, body: AllocateIn) -> dict[str, Any]:
    """Apply what is left on account of a payment to invoices."""
    branch = _clinic_branch(db, actor)
    payment = _locked_payment(db, actor, branch, payment_id)
    check_version(payment, body.version)
    _not_cancelled(payment)
    if not body.allocations:
        raise _required("allocations", "At least one allocation")
    wanted = _parse(body.allocations)
    invoices = _lock_invoices(db, actor, branch, payment.supplier_id, wanted)
    left = Decimal(payment.amount) - _active_total(db, payment.id)
    _check(left, wanted, ledger.outstanding_by_invoice(db, invoices))
    _allocate(db, actor, payment, wanted)
    payment.updated_at = datetime.now(UTC)  # a change of the payment: its version moves on
    db.flush()
    return {"payment": payment_out(db, payment)}


def cancel(db: Session, actor: Actor, payment_id: int, body: PaymentCancelIn) -> dict[str, Any]:
    """Cancel a payment with a reason: release its allocations and reverse its ledger credit."""
    branch = _clinic_branch(db, actor)
    payment = _locked_payment(db, actor, branch, payment_id)
    check_version(payment, body.version)
    reason = _text(body.reason)
    if reason is None:
        raise _required("reason", "The reason")
    _not_cancelled(payment)
    active = list(
        db.scalars(
            select(SupplierPaymentAllocation).where(
                SupplierPaymentAllocation.supplier_payment_id == payment.id,
                SupplierPaymentAllocation.is_active.is_(True),
            )
        )
    )
    # Lock order: the payment, then its invoices in id order.
    ids = sorted({a.supplier_invoice_id for a in active})
    if ids:
        list(
            db.scalars(
                select(SupplierInvoice.id)
                .where(SupplierInvoice.id.in_(ids))
                .order_by(SupplierInvoice.id)
                .with_for_update(of=SupplierInvoice)
            )
        )
    for allocation in active:
        allocation.is_active = False
    ledger.post(
        db, actor, branch_id=payment.branch_id, supplier_id=payment.supplier_id,
        entry_date=patients.branch_today(db, actor.organisation_id, payment.branch_id),
        entry_type="payment_cancel", debit=payment.amount, supplier_payment_id=payment.id,
    )  # fmt: skip
    payment.status = rules.CANCELLED
    payment.cancelled_at = datetime.now(UTC)
    payment.cancelled_by = actor.user_id
    payment.cancelled_reason = reason
    db.flush()
    return {"payment": payment_out(db, payment)}


def listing(
    db: Session,
    actor: Actor,
    *,
    page: int,
    supplier_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """Payments at the user's branches with their allocations, newest first; filters by supplier and
    status; paged."""
    query = scoped(select(SupplierPayment), SupplierPayment, actor).where(SupplierPayment.is_active.is_(True))
    if supplier_id is not None:
        query = query.where(SupplierPayment.supplier_id == supplier_id)
    if status is not None:
        query = query.where(SupplierPayment.status == status)
    total = int(db.scalar(select(func.count()).select_from(query.subquery())) or 0)
    size = patients.page_size(db, actor)
    rows = db.scalars(
        query.order_by(SupplierPayment.paid_on.desc(), SupplierPayment.id.desc())
        .limit(size)
        .offset((page - 1) * size)
    )
    return {"items": [payment_out(db, p) for p in rows], "total": total, "page": page, "page_size": size}
