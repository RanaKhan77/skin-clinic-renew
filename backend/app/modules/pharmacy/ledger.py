"""The supplier ledger's one writer and its reads (F-14; PRD #86 req. 2, 5, 6; REQ-PHA-009; tech spec
#86 §Architecture ``pharmacy/ledger.py``, supplier payments and the ledger).

``post`` inserts one append-only entry: an invoice is a debit; a payment or a return a credit; a cancel
reverses with the other side. It is called only by the writers of invoices (F-14-T2), returns and
payments (F-14-T3), in the caller's transaction.

The reads (F-14-T3) compute everything on read, never stored: an invoice's outstanding (grand total
less its active allocations and the return credit applied to it, ``rules.outstanding``) and status;
a supplier's balance (debits less credits at the user's branches), credit on account (payments and
return credits not applied) and overdue amount; the ledger in date order with its running balance (a
window function). Values are to the paisa (inv#10) and go out as decimal strings.
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.masters.models.pharmacy import Supplier
from app.modules.patients import service as patients
from app.modules.pharmacy import rules
from app.modules.pharmacy.models import (
    PurchaseReturn,
    SupplierInvoice,
    SupplierLedger,
    SupplierPayment,
    SupplierPaymentAllocation,
)

_ZERO = Decimal(0)


def post(
    db: Session,
    actor: Actor,
    *,
    branch_id: int,
    supplier_id: int,
    entry_date: date,
    entry_type: str,
    debit: Decimal = Decimal(0),
    credit: Decimal = Decimal(0),
    supplier_invoice_id: int | None = None,
    supplier_payment_id: int | None = None,
    purchase_return_id: int | None = None,
) -> SupplierLedger:
    """Add one ledger entry with exactly one positive side."""
    if entry_type not in rules.LEDGER_TYPES:
        raise ValueError(f"Unknown supplier ledger entry type {entry_type!r}")
    debit, credit = rules.paise(debit), rules.paise(credit)
    if (debit > 0) == (credit > 0) or debit < 0 or credit < 0:
        raise ValueError("A supplier ledger entry has exactly one positive side")
    entry = SupplierLedger(
        organisation_id=actor.organisation_id,
        branch_id=branch_id,
        supplier_id=supplier_id,
        entry_date=entry_date,
        entry_type=entry_type,
        debit=debit,
        credit=credit,
        supplier_invoice_id=supplier_invoice_id,
        supplier_payment_id=supplier_payment_id,
        purchase_return_id=purchase_return_id,
    )
    db.add(entry)
    db.flush()
    return entry


# --- Reads (F-14-T3) -------------------------------------------------------------------------------


def money(value: Decimal | None) -> str:
    """An amount as a decimal string with two places (never a JSON number; inv#10)."""
    return str(rules.paise(Decimal(value or 0)))


def _sums(db: Session, query: Select[int, Decimal]) -> dict[int, Decimal]:
    return {key: Decimal(total) for key, total in db.execute(query).all()}


def allocated_by_invoice(db: Session, invoice_ids: Iterable[int]) -> dict[int, Decimal]:
    """The active payment allocations of each invoice."""
    ids = set(invoice_ids)
    if not ids:
        return {}
    return _sums(
        db,
        select(SupplierPaymentAllocation.supplier_invoice_id, func.sum(SupplierPaymentAllocation.amount))
        .where(
            SupplierPaymentAllocation.supplier_invoice_id.in_(ids),
            SupplierPaymentAllocation.is_active.is_(True),
        )
        .group_by(SupplierPaymentAllocation.supplier_invoice_id),
    )


def returned_by_invoice(db: Session, invoice_ids: Iterable[int]) -> dict[int, Decimal]:
    """The return credit applied to each invoice."""
    ids = set(invoice_ids)
    if not ids:
        return {}
    return _sums(
        db,
        select(PurchaseReturn.supplier_invoice_id, func.sum(PurchaseReturn.applied_amount))
        .where(PurchaseReturn.supplier_invoice_id.in_(ids), PurchaseReturn.is_active.is_(True))
        .group_by(PurchaseReturn.supplier_invoice_id),
    )


def outstanding_by_invoice(db: Session, invoices: Iterable[SupplierInvoice]) -> dict[int, Decimal]:
    """What is still owed on each invoice; nothing on a cancelled one."""
    rows = list(invoices)
    ids = [i.id for i in rows]
    allocated, returned = allocated_by_invoice(db, ids), returned_by_invoice(db, ids)
    return {
        i.id: (
            rules.outstanding(i.grand_total, allocated.get(i.id, _ZERO), returned.get(i.id, _ZERO))
            if i.status == rules.SAVED
            else rules.paise(_ZERO)
        )
        for i in rows
    }


class _Today:
    """Today on each branch's clock, read once per branch."""

    def __init__(self, db: Session, organisation_id: int) -> None:
        self._db, self._org, self._seen = db, organisation_id, dict[int, date]()

    def __call__(self, branch_id: int) -> date:
        if branch_id not in self._seen:
            self._seen[branch_id] = patients.branch_today(self._db, self._org, branch_id)
        return self._seen[branch_id]


def invoice_view(invoice: SupplierInvoice, owed: Decimal, today: date) -> dict[str, Any]:
    """An invoice as a supplier page lists it, with its outstanding and status."""
    return {
        "id": invoice.id,
        "branch_id": invoice.branch_id,
        "entry_number": invoice.entry_number,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date.isoformat(),
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "grand_total": money(invoice.grand_total),
        "outstanding": money(owed),
        "status": rules.invoice_status(invoice.status, invoice.grand_total, owed, invoice.due_date, today),
    }


def _saved_invoices(db: Session, actor: Actor, supplier_ids: set[int]) -> list[SupplierInvoice]:
    return list(
        db.scalars(
            scoped(select(SupplierInvoice), SupplierInvoice, actor)
            .where(
                SupplierInvoice.supplier_id.in_(supplier_ids),
                SupplierInvoice.status == rules.SAVED,
                SupplierInvoice.is_active.is_(True),
            )
            .order_by(SupplierInvoice.invoice_date, SupplierInvoice.id)
        )
    )


def balances(db: Session, actor: Actor, supplier_ids: set[int]) -> dict[int, Decimal]:
    """Each supplier's balance: debits less credits of its ledger at the user's branches."""
    if not supplier_ids:
        return {}
    return _sums(
        db,
        scoped(
            select(SupplierLedger.supplier_id, func.sum(SupplierLedger.debit - SupplierLedger.credit)),
            SupplierLedger,
            actor,
        )
        .where(SupplierLedger.supplier_id.in_(supplier_ids))
        .group_by(SupplierLedger.supplier_id),
    )


def credit_on_account(db: Session, actor: Actor, supplier_ids: set[int]) -> dict[int, Decimal]:
    """Each supplier's credit not applied to an invoice: saved payments less their active allocations,
    and return credits less the part applied to their invoice, at the user's branches."""
    if not supplier_ids:
        return {}
    paid = _sums(
        db,
        scoped(select(SupplierPayment.supplier_id, func.sum(SupplierPayment.amount)), SupplierPayment, actor)
        .where(SupplierPayment.supplier_id.in_(supplier_ids), SupplierPayment.status == rules.SAVED)
        .group_by(SupplierPayment.supplier_id),
    )
    allocated = _sums(
        db,
        scoped(
            select(SupplierPayment.supplier_id, func.sum(SupplierPaymentAllocation.amount)),
            SupplierPayment,
            actor,
        )
        .join(SupplierPaymentAllocation, SupplierPaymentAllocation.supplier_payment_id == SupplierPayment.id)
        .where(
            SupplierPayment.supplier_id.in_(supplier_ids),
            SupplierPayment.status == rules.SAVED,
            SupplierPaymentAllocation.is_active.is_(True),
        )
        .group_by(SupplierPayment.supplier_id),
    )
    returned = _sums(
        db,
        scoped(
            select(
                PurchaseReturn.supplier_id, func.sum(PurchaseReturn.total - PurchaseReturn.applied_amount)
            ),
            PurchaseReturn,
            actor,
        )
        .where(PurchaseReturn.supplier_id.in_(supplier_ids), PurchaseReturn.is_active.is_(True))
        .group_by(PurchaseReturn.supplier_id),
    )
    return {
        sid: rules.paise(paid.get(sid, _ZERO) - allocated.get(sid, _ZERO) + returned.get(sid, _ZERO))
        for sid in supplier_ids
    }


def _open_and_overdue(
    db: Session, actor: Actor, supplier_ids: set[int]
) -> tuple[dict[int, list[dict[str, Any]]], dict[int, Decimal]]:
    """Each supplier's open invoices (outstanding above zero, oldest first) and overdue amount."""
    invoices = _saved_invoices(db, actor, supplier_ids)
    owed = outstanding_by_invoice(db, invoices)
    today = _Today(db, actor.organisation_id)
    open_: dict[int, list[dict[str, Any]]] = {sid: [] for sid in supplier_ids}
    overdue: dict[int, Decimal] = dict.fromkeys(supplier_ids, _ZERO)
    for invoice in invoices:
        if owed[invoice.id] <= 0:
            continue
        view = invoice_view(invoice, owed[invoice.id], today(invoice.branch_id))
        open_[invoice.supplier_id].append(view)
        if view["status"] == rules.OVERDUE:
            overdue[invoice.supplier_id] += owed[invoice.id]
    return open_, overdue


def _supplier(db: Session, actor: Actor, supplier_id: int) -> Supplier:
    row = db.scalar(scoped(select(Supplier), Supplier, actor).where(Supplier.id == supplier_id))
    if row is None:
        raise NotFound("Record not found.")
    return row


def _supplier_out(row: Supplier) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "is_active": row.is_active, "credit_days": row.credit_days}


def suppliers(db: Session, actor: Actor, q: str, page: int) -> dict[str, Any]:
    """Suppliers (active, or with ledger entries at the user's branches) with their balance, overdue
    amount and credit on account; ``q`` searches the name; paged."""
    has_entries = (
        scoped(select(SupplierLedger.id), SupplierLedger, actor)
        .where(SupplierLedger.supplier_id == Supplier.id)
        .exists()
    )
    query = scoped(select(Supplier), Supplier, actor).where(or_(Supplier.is_active.is_(True), has_entries))
    text = q.strip()
    if text:
        query = query.where(Supplier.name.ilike(f"%{text}%"))
    total = int(db.scalar(select(func.count()).select_from(query.subquery())) or 0)
    size = patients.page_size(db, actor)
    rows = list(
        db.scalars(
            query.order_by(func.lower(Supplier.name), Supplier.id).limit(size).offset((page - 1) * size)
        )
    )
    ids = {r.id for r in rows}
    balance, credit = balances(db, actor, ids), credit_on_account(db, actor, ids)
    _, overdue = _open_and_overdue(db, actor, ids)
    items = [
        {
            **_supplier_out(r),
            "balance": money(balance.get(r.id)),
            "overdue": money(overdue.get(r.id)),
            "credit_on_account": money(credit.get(r.id)),
        }
        for r in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": size}


def supplier_ledger(
    db: Session, actor: Actor, supplier_id: int, *, start: date | None, end: date | None, page: int
) -> dict[str, Any]:
    """The supplier's ledger at the user's branches in date order with the running balance computed on
    read (a window over the whole ledger, so a date range starts from its opening balance), the
    balance, credit on account, overdue amount and the open invoices oldest first."""
    supplier = _supplier(db, actor, supplier_id)
    ids = {supplier.id}
    order = (SupplierLedger.entry_date, SupplierLedger.id)
    running = func.sum(SupplierLedger.debit - SupplierLedger.credit).over(order_by=order)
    every = (
        scoped(select(SupplierLedger, running.label("running")), SupplierLedger, actor)
        .where(SupplierLedger.supplier_id == supplier.id)
        .subquery()
    )
    entry = every.c
    query = select(every)
    if start is not None:
        query = query.where(entry.entry_date >= start)
    if end is not None:
        query = query.where(entry.entry_date <= end)
    opening = _ZERO
    if start is not None:
        opening = Decimal(
            db.scalar(
                scoped(
                    select(func.sum(SupplierLedger.debit - SupplierLedger.credit)), SupplierLedger, actor
                ).where(SupplierLedger.supplier_id == supplier.id, SupplierLedger.entry_date < start)
            )
            or 0
        )
    total = int(db.scalar(select(func.count()).select_from(query.subquery())) or 0)
    size = patients.page_size(db, actor)
    rows = db.execute(query.order_by(entry.entry_date, entry.id).limit(size).offset((page - 1) * size)).all()
    references = _references(db, rows)
    items = [
        {
            "id": r.id,
            "branch_id": r.branch_id,
            "entry_date": r.entry_date.isoformat(),
            "entry_type": r.entry_type,
            "debit": money(r.debit),
            "credit": money(r.credit),
            "running_balance": money(r.running),
            "supplier_invoice_id": r.supplier_invoice_id,
            "supplier_payment_id": r.supplier_payment_id,
            "purchase_return_id": r.purchase_return_id,
            "reference": references.get(r.id),
        }
        for r in rows
    ]
    open_, overdue = _open_and_overdue(db, actor, ids)
    return {
        "supplier": _supplier_out(supplier),
        "opening_balance": money(opening),
        "balance": money(balances(db, actor, ids).get(supplier.id)),
        "credit_on_account": money(credit_on_account(db, actor, ids).get(supplier.id)),
        "overdue": money(overdue.get(supplier.id)),
        "items": items,
        "total": total,
        "page": page,
        "page_size": size,
        "open_invoices": open_[supplier.id],
    }


def _references(db: Session, rows: Iterable[Any]) -> dict[int, str]:
    """The number each entry refers to: the return's, the payment's or the invoice's entry number."""
    rows = list(rows)
    out: dict[int, str] = {}
    lookups = (
        ("purchase_return_id", PurchaseReturn, PurchaseReturn.return_number),
        ("supplier_payment_id", SupplierPayment, SupplierPayment.payment_number),
        ("supplier_invoice_id", SupplierInvoice, SupplierInvoice.entry_number),
    )
    for column, model, number in lookups:
        wanted = {getattr(r, column) for r in rows if getattr(r, column) and r.id not in out}
        if not wanted:
            continue
        found = dict(db.execute(select(model.id, number).where(model.id.in_(wanted))).all())
        for r in rows:
            if r.id not in out and getattr(r, column) in found:
                out[r.id] = found[getattr(r, column)]
    return out
