"""The pharmacy reads (F-14-T5; Master PRD F-14-T05; PRD #86 req. 1, 3, 8, 11; REQ-PHA-008, BR-PHA-039,
BR-PHA-042, BR-PHA-068; tech spec #86 §Architecture ``pharmacy/reads.py``, §Contracts read routes,
decisions 5 and 12; planning review S1).

- *Options*: the active branch, today on its clock, the two pharmacy settings, what the user may do,
  and the active suppliers, items, payment modes, adjustment reasons and purchase types.
- *Stock* at the active branch per item and batch: available = the stock of batches not expired on the
  branch clock; expired and near expiry computed on read (``rules``; nothing stored). A batch with its
  movements, newest first, at any of the user's branches.
- *Expiry list*: batches with stock that are expired or expire within ``pharmacy.expiry_alert_days`` (or
  the screen's window). *Reorder list*: active items whose available stock is at or below their
  reorder level, items with no stock included; items without a level are counted, not listed.
  *Dead stock*: batches with stock of items without an outward movement (``rules.is_outward``) for
  ``pharmacy.dead_stock_days``; the age counts from the last outward movement, or from the item's first
  receipt at the branch when it never moved out (a new purchase does not reset it).
- *Supplier invoices*: the list with the outstanding and the status shown (computed on read,
  ``ledger.outstanding_by_invoice`` and ``rules.invoice_status``) and the detail with lines, returns and
  payment allocations, at the user's branches.

Every query is scoped to the organisation and the user's branches (inv#2); another organisation's or
branch's record answers not found. Settings are read through ``get_setting`` (inv#16). Amounts and
quantities go out as decimal strings, never JSON numbers (inv#10).
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser
from app.modules.masters.models.billing import GstRate
from app.modules.masters.models.pharmacy import ItemCategory, Medicine, Shelf, Supplier
from app.modules.masters.service import active_options
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.pharmacy import ledger, rules
from app.modules.pharmacy.models import (
    MedicineBatch,
    PurchaseReturn,
    StockMovement,
    SupplierInvoice,
    SupplierInvoiceLine,
    SupplierPayment,
    SupplierPaymentAllocation,
)
from app.modules.pharmacy.purchases import invoice_out
from app.modules.pharmacy.returns import return_out
from app.modules.settings.service import get_setting

EXPIRY_SETTING = "pharmacy.expiry_alert_days"
DEAD_SETTING = "pharmacy.dead_stock_days"
# The codes the screens show actions for, by the name the options carry.
CAN = {
    "view": "pharmacy.view",
    "purchases_manage": "pharmacy.purchases.manage",
    "purchases_cancel": "pharmacy.purchases.cancel",
    "stock_adjust": "pharmacy.stock.adjust",
    "suppliers_pay": "pharmacy.suppliers.pay",
}
# Invoice statuses: stored (saved, cancelled) and shown, computed on read.
SHOWN_STATUSES = (rules.DUE, rules.OVERDUE, rules.PART_PAID, rules.PAID)
INVOICE_STATUSES = (rules.SAVED, rules.CANCELLED, *SHOWN_STATUSES)
OUT = "out"
LOW = "low"
OK = "ok"
EXPIRED = "expired"
NEAR_EXPIRY = "near_expiry"

_ZERO = Decimal(0)
_THOUSANDTH = Decimal("0.001")


def _qty(value: Decimal | None) -> str:
    return str(Decimal(value or 0).quantize(_THOUSANDTH))


def _pct(value: Decimal | None) -> str | None:
    return None if value is None else str(Decimal(value).quantize(_THOUSANDTH))


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _branch(db: Session, actor: Actor) -> Branch:
    """The actor's active branch (the stock reads are per branch)."""
    if actor.active_branch_id is None:
        raise AppError("Choose a branch first.", code="branch_required", status_code=422)
    branch = db.scalar(
        select(Branch).where(
            Branch.id == actor.active_branch_id, Branch.organisation_id == actor.organisation_id
        )
    )
    if branch is None or not actor.can_see_branch(branch.id):
        raise NotFound("Record not found.")
    return branch


def _setting(db: Session, actor: Actor, key: str) -> int:
    return int(get_setting(key, organisation_id=actor.organisation_id, db=db))


def _gst(db: Session, actor: Actor, rate_ids: Iterable[int | None]) -> dict[int, Decimal]:
    wanted = {i for i in rate_ids if i}
    if not wanted:
        return {}
    return dict(
        db.execute(
            select(GstRate.id, GstRate.percent).where(
                GstRate.organisation_id == actor.organisation_id, GstRate.id.in_(wanted)
            )
        ).all()
    )


def _page[*Ts](db: Session, actor: Actor, query: Select[*Ts], page: int) -> tuple[int, int, Select[*Ts]]:
    total = int(db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)
    size = patients.page_size(db, actor)
    return total, size, query.limit(size).offset((page - 1) * size)


# --- Options ---------------------------------------------------------------------------------------


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """What the pharmacy screens offer at the active branch."""
    branch = _branch(db, actor)
    medicines = list(active_options(db, actor, "medicines"))
    gst = _gst(db, actor, (m.gst_rate_id for m in medicines))
    return {
        "branch": {"id": branch.id, "name": branch.name, "kind": branch.kind, "state_id": branch.state_id},
        "today": patients.branch_today(db, actor.organisation_id, branch.id).isoformat(),
        "expiry_alert_days": _setting(db, actor, EXPIRY_SETTING),
        "dead_stock_days": _setting(db, actor, DEAD_SETTING),
        "can": {name: actor.can(code) for name, code in CAN.items()},
        "suppliers": [
            {"id": r.id, "name": r.name, "state_id": r.state_id, "credit_days": r.credit_days}
            for r in active_options(db, actor, "suppliers")
        ],
        "medicines": [
            {
                "id": m.id,
                "item_code": m.item_code,
                "name": m.name,
                "kind": m.kind,
                "gst_pct": _pct(gst.get(m.gst_rate_id) if m.gst_rate_id else None),
                "hsn_code": m.hsn_code,
                "reorder_level": None if m.reorder_level is None else _qty(m.reorder_level),
                "sale_unit_id": m.sale_unit_id,
                "units_per_pack": None if m.units_per_pack is None else _qty(m.units_per_pack),
            }  # fmt: skip
            for m in medicines
        ],
        "payment_modes": [{"id": r.id, "name": r.name} for r in active_options(db, actor, "payment-modes")],
        "reasons": [
            {"id": r.id, "name": r.name, "direction": r.direction}
            for r in active_options(db, actor, "stock-adjustment-reasons")
        ],
        "purchase_types": [{"id": r.id, "name": r.name} for r in active_options(db, actor, "purchase-types")],
    }


# --- Stock by item and batch -----------------------------------------------------------------------


def _batch_out(row: MedicineBatch, today: date, alert_days: int) -> dict[str, Any]:
    return {
        "id": row.id,
        "version": row.version,
        "batch_number": row.batch_number,
        "expiry": row.expiry.isoformat(),
        "quantity": _qty(row.quantity),
        "purchase_rate": ledger.money(row.purchase_rate),
        "mrp": ledger.money(row.mrp),
        "expired": rules.is_expired(row.expiry, today),
        "near_expiry": rules.near_expiry(row.expiry, today, alert_days),
    }


def stock(
    db: Session,
    actor: Actor,
    *,
    q: str = "",
    kind: str | None = None,
    hide_empty: bool = False,
    page: int = 1,
) -> dict[str, Any]:
    """Items at the active branch with their available, expired and total stock and their batches with
    stock (earliest expiry first). Active items are listed, and inactive ones that still hold stock."""
    branch = _branch(db, actor)
    today = patients.branch_today(db, actor.organisation_id, branch.id)
    alert = _setting(db, actor, EXPIRY_SETTING)
    has_stock = (
        select(MedicineBatch.id)
        .where(
            MedicineBatch.organisation_id == actor.organisation_id,
            MedicineBatch.branch_id == branch.id,
            MedicineBatch.medicine_id == Medicine.id,
            MedicineBatch.quantity > 0,
        )
        .exists()
    )
    query = (
        scoped(select(Medicine, ItemCategory.name, Shelf.name), Medicine, actor)
        .outerjoin(ItemCategory, ItemCategory.id == Medicine.item_category_id)
        .outerjoin(Shelf, Shelf.id == Medicine.shelf_id)
        .where(or_(Medicine.is_active.is_(True), has_stock))
    )
    text = q.strip()
    if text:
        query = query.where(or_(Medicine.name.ilike(f"%{text}%"), Medicine.item_code.ilike(f"%{text}%")))
    if kind is not None:
        query = query.where(Medicine.kind == kind)
    if hide_empty:
        query = query.where(has_stock)
    total, size, paged = _page(db, actor, query, page)
    rows = db.execute(paged.order_by(func.lower(Medicine.name), Medicine.id)).all()
    ids = [m.id for m, _, _ in rows]
    batches: dict[int, list[MedicineBatch]] = {i: [] for i in ids}
    if ids:
        for b in db.scalars(
            scoped(select(MedicineBatch), MedicineBatch, actor, branch_id=branch.id)
            .where(MedicineBatch.medicine_id.in_(ids), MedicineBatch.quantity > 0)
            .order_by(MedicineBatch.expiry, MedicineBatch.id)
        ):
            batches[b.medicine_id].append(b)
    gst = _gst(db, actor, (m.gst_rate_id for m, _, _ in rows))
    items = []
    for m, category, shelf in rows:
        held = batches[m.id]
        expired = sum((Decimal(b.quantity) for b in held if rules.is_expired(b.expiry, today)), _ZERO)
        on_hand = sum((Decimal(b.quantity) for b in held), _ZERO)
        available = on_hand - expired
        if available <= 0:
            status = OUT
        elif rules.at_or_below({m.id: available}, {m.id: m.reorder_level}):
            status = LOW
        else:
            status = OK
        items.append(
            {
                "medicine_id": m.id, "item_code": m.item_code, "name": m.name, "kind": m.kind,
                "is_active": m.is_active, "category": category, "shelf": shelf,
                "gst_pct": _pct(gst.get(m.gst_rate_id) if m.gst_rate_id else None),
                "reorder_level": None if m.reorder_level is None else _qty(m.reorder_level),
                "available": _qty(available), "expired": _qty(expired), "on_hand": _qty(on_hand),
                "status": status, "batches": [_batch_out(b, today, alert) for b in held],
            }
        )  # fmt: skip
    return {
        "branch_id": branch.id,
        "today": today.isoformat(),
        "expiry_alert_days": alert,
        "items": items,
        "total": total,
        "page": page,
        "page_size": size,
    }


def batch_detail(db: Session, actor: Actor, batch_id: int, page: int = 1) -> dict[str, Any]:
    """A batch at one of the user's branches with its movements, newest first, paged."""
    row = db.execute(
        scoped(select(MedicineBatch, Medicine), MedicineBatch, actor)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .where(MedicineBatch.id == batch_id)
    ).first()
    if row is None:
        raise NotFound("Record not found.")
    batch, item = row
    today = patients.branch_today(db, actor.organisation_id, batch.branch_id)
    query = (
        select(StockMovement, AppUser.full_name)
        .outerjoin(AppUser, AppUser.id == StockMovement.created_by)
        .where(StockMovement.medicine_batch_id == batch.id)
    )
    total, size, paged = _page(db, actor, query, page)
    moves = db.execute(paged.order_by(StockMovement.moved_at.desc(), StockMovement.id.desc())).all()
    return {
        "batch": {
            **_batch_out(batch, today, _setting(db, actor, EXPIRY_SETTING)),
            "branch_id": batch.branch_id,
            "medicine_id": item.id,
            "item_code": item.item_code,
            "item_name": item.name,
            "item_kind": item.kind,
            "first_received_on": _iso(batch.first_received_on),
        },  # fmt: skip
        "items": [
            {
                "id": m.id,
                "kind": m.kind,
                "quantity": _qty(m.quantity),
                "quantity_after": _qty(m.quantity_after),
                "moved_at": m.moved_at.isoformat(),
                "historical": m.historical,
                "created_by": who,
                "supplier_invoice_line_id": m.supplier_invoice_line_id,
                "purchase_return_id": m.purchase_return_id,
                "stock_adjustment_id": m.stock_adjustment_id,
            }  # fmt: skip
            for m, who in moves
        ],
        "total": total,
        "page": page,
        "page_size": size,
    }


def _stocked_batches(db: Session, actor: Actor, branch_id: int) -> Select[MedicineBatch, Medicine]:
    return (
        scoped(select(MedicineBatch, Medicine), MedicineBatch, actor, branch_id=branch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .where(MedicineBatch.quantity > 0)
    )


def _listed_batch(batch: MedicineBatch, item: Medicine) -> dict[str, Any]:
    return {
        "batch_id": batch.id,
        "medicine_id": item.id,
        "item_code": item.item_code,
        "item_name": item.name,
        "kind": item.kind,
        "batch_number": batch.batch_number,
        "expiry": batch.expiry.isoformat(),
        "quantity": _qty(batch.quantity),
        "value": ledger.money(Decimal(batch.quantity) * Decimal(batch.purchase_rate)),
    }


def expiry(db: Session, actor: Actor, days: int | None = None) -> dict[str, Any]:
    """Batches with stock at the active branch that are expired or near expiry within ``days`` (the
    setting by default; a window chosen on the screen is for the view only)."""
    branch = _branch(db, actor)
    today = patients.branch_today(db, actor.organisation_id, branch.id)
    window = days if days is not None else _setting(db, actor, EXPIRY_SETTING)
    rows = db.execute(
        _stocked_batches(db, actor, branch.id).order_by(MedicineBatch.expiry, MedicineBatch.id)
    ).all()
    items = []
    for batch, item in rows:
        if rules.is_expired(batch.expiry, today):
            status = EXPIRED
        elif rules.near_expiry(batch.expiry, today, window):
            status = NEAR_EXPIRY
        else:
            continue
        items.append(
            {**_listed_batch(batch, item), "status": status, "days_left": (batch.expiry - today).days}
        )
    return {"today": today.isoformat(), "days": window, "items": items}


def reorder(db: Session, actor: Actor) -> dict[str, Any]:
    """Active items whose available stock at the active branch is at or below their reorder level
    (items with no stock included), and how many active items have no level."""
    branch = _branch(db, actor)
    today = patients.branch_today(db, actor.organisation_id, branch.id)
    active = scoped(select(Medicine), Medicine, actor).where(Medicine.is_active.is_(True))
    items = {m.id: m for m in db.scalars(active.where(Medicine.reorder_level.is_not(None)))}
    without = int(
        db.scalar(select(func.count()).select_from(active.where(Medicine.reorder_level.is_(None)).subquery()))
        or 0
    )
    available: dict[int, Decimal] = {}
    for batch, _ in db.execute(_stocked_batches(db, actor, branch.id)).all():
        if batch.medicine_id in items and not rules.is_expired(batch.expiry, today):
            available[batch.medicine_id] = available.get(batch.medicine_id, _ZERO) + Decimal(batch.quantity)
    listed = rules.at_or_below(available, {i: m.reorder_level for i, m in items.items()})
    rows = sorted((items[i] for i in listed), key=lambda m: (m.name.lower(), m.id))
    return {
        "today": today.isoformat(),
        "items": [
            {
                "medicine_id": m.id,
                "item_code": m.item_code,
                "name": m.name,
                "kind": m.kind,
                "reorder_level": _qty(m.reorder_level),
                "available": _qty(available.get(m.id, _ZERO)),
            }  # fmt: skip
            for m in rows
        ],
        "without_level": without,
    }


def dead(db: Session, actor: Actor) -> dict[str, Any]:
    """Batches with stock at the active branch whose item had no outward movement for
    ``pharmacy.dead_stock_days``, with the value total."""
    branch = _branch(db, actor)
    zone = ZoneInfo(patients.branch_zone(db, actor.organisation_id, branch.id))
    today = patients.branch_today(db, actor.organisation_id, branch.id)
    days = _setting(db, actor, DEAD_SETTING)
    rows = db.execute(_stocked_batches(db, actor, branch.id)).all()
    ids = {item.id for _, item in rows}
    if not ids:
        return {"today": today.isoformat(), "days": days, "items": [], "value_total": ledger.money(_ZERO)}
    # Candidate outward movements (outward kinds, negative); ``rules.is_outward`` decides.
    last_outward: dict[int, date] = {}
    for medicine_id, kind, item_kind, moved in db.execute(
        scoped(
            select(
                MedicineBatch.medicine_id, StockMovement.kind, Medicine.kind, func.max(StockMovement.moved_at)
            ),
            StockMovement,
            actor,
            branch_id=branch.id,
        )
        .join(MedicineBatch, MedicineBatch.id == StockMovement.medicine_batch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .where(
            MedicineBatch.medicine_id.in_(ids),
            StockMovement.historical.is_(False),
            StockMovement.quantity < 0,
            StockMovement.kind.in_((rules.SALE, rules.ADJUSTMENT)),
        )
        .group_by(MedicineBatch.medicine_id, StockMovement.kind, Medicine.kind)
    ).all():
        if rules.is_outward(kind, Decimal(-1), item_kind):
            on = moved.astimezone(zone).date()
            last_outward[medicine_id] = max(on, last_outward.get(medicine_id, on))
    first: dict[int, date] = {}
    for medicine_id, received, created in db.execute(
        scoped(
            select(
                MedicineBatch.medicine_id,
                func.min(MedicineBatch.first_received_on),
                func.min(MedicineBatch.created_at),
            ),
            MedicineBatch,
            actor,
            branch_id=branch.id,
        )
        .where(MedicineBatch.medicine_id.in_(ids))
        .group_by(MedicineBatch.medicine_id)
    ).all():
        first[medicine_id] = received if received is not None else created.astimezone(zone).date()
    items = []
    total = _ZERO
    for batch, item in sorted(rows, key=lambda r: (r[1].name.lower(), r[1].id, r[0].expiry, r[0].id)):
        since = rules.dead_since(last_outward.get(item.id), first.get(item.id))
        if not rules.is_dead(since, today, days):
            continue
        total += rules.paise(Decimal(batch.quantity) * Decimal(batch.purchase_rate))
        items.append(
            {
                **_listed_batch(batch, item),
                "last_outward": _iso(last_outward.get(item.id)),
                "since": _iso(since),
            }
        )
    return {"today": today.isoformat(), "days": days, "items": items, "value_total": ledger.money(total)}


# --- Supplier invoices -----------------------------------------------------------------------------


class _Today:
    """Today on each branch's clock, read once per branch."""

    def __init__(self, db: Session, organisation_id: int) -> None:
        self._db, self._org, self._seen = db, organisation_id, dict[int, date]()

    def __call__(self, branch_id: int) -> date:
        if branch_id not in self._seen:
            self._seen[branch_id] = patients.branch_today(self._db, self._org, branch_id)
        return self._seen[branch_id]


def _line_counts(db: Session, ids: list[int]) -> dict[int, int]:
    if not ids:
        return {}
    return {
        invoice_id: int(n)
        for invoice_id, n in db.execute(
            select(SupplierInvoiceLine.supplier_invoice_id, func.count())
            .where(SupplierInvoiceLine.supplier_invoice_id.in_(ids))
            .group_by(SupplierInvoiceLine.supplier_invoice_id)
        ).all()
    }


def purchases(
    db: Session,
    actor: Actor,
    *,
    status: str | None = None,
    supplier_id: int | None = None,
    start: date | None = None,
    end: date | None = None,
    q: str = "",
    page: int = 1,
) -> dict[str, Any]:
    """Supplier invoices at the user's branches, newest first, with the outstanding and the status shown
    (Due, Overdue, Part paid, Paid or Cancelled); filters by status, supplier, invoice date and text
    (invoice number, entry number or supplier name); paged."""
    query = (
        scoped(select(SupplierInvoice, Supplier.name), SupplierInvoice, actor)
        .join(Supplier, Supplier.id == SupplierInvoice.supplier_id)
        .where(SupplierInvoice.is_active.is_(True))
    )
    if supplier_id is not None:
        query = query.where(SupplierInvoice.supplier_id == supplier_id)
    if start is not None:
        query = query.where(SupplierInvoice.invoice_date >= start)
    if end is not None:
        query = query.where(SupplierInvoice.invoice_date <= end)
    text = q.strip()
    if text:
        like = f"%{text}%"
        query = query.where(
            or_(
                SupplierInvoice.invoice_number.ilike(like),
                SupplierInvoice.entry_number.ilike(like),
                Supplier.name.ilike(like),
            )
        )
    if status in (rules.SAVED, rules.CANCELLED):
        query = query.where(SupplierInvoice.status == status)
    elif status is not None:  # a status shown is computed on read: worked out for every saved invoice
        query = query.where(SupplierInvoice.status == rules.SAVED)
    ordered = query.order_by(SupplierInvoice.invoice_date.desc(), SupplierInvoice.id.desc())
    today = _Today(db, actor.organisation_id)
    size = patients.page_size(db, actor)
    if status in SHOWN_STATUSES:
        every = db.execute(ordered).all()
        owed = ledger.outstanding_by_invoice(db, [i for i, _ in every])
        kept = [
            (i, name)
            for i, name in every
            if rules.invoice_status(i.status, i.grand_total, owed[i.id], i.due_date, today(i.branch_id))
            == status
        ]
        total, rows = len(kept), kept[(page - 1) * size : page * size]
    else:
        total, size, paged = _page(db, actor, ordered, page)
        rows = [(i, name) for i, name in db.execute(paged).all()]
        owed = ledger.outstanding_by_invoice(db, [i for i, _ in rows])
    lines = _line_counts(db, [i.id for i, _ in rows])
    items = [
        {
            **ledger.invoice_view(i, owed[i.id], today(i.branch_id)),
            "supplier_id": i.supplier_id,
            "supplier_name": name,
            "lines": lines.get(i.id, 0),
        }
        for i, name in rows
    ]
    return {"items": items, "total": total, "page": page, "page_size": size}


def purchase(db: Session, actor: Actor, invoice_id: int) -> dict[str, Any]:
    """A supplier invoice at one of the user's branches with its lines, its outstanding and status, the
    returns against it and the payment allocations applied to it."""
    invoice = db.scalar(
        scoped(select(SupplierInvoice), SupplierInvoice, actor).where(
            SupplierInvoice.id == invoice_id, SupplierInvoice.is_active.is_(True)
        )
    )
    if invoice is None:
        raise NotFound("Record not found.")
    owed = ledger.outstanding_by_invoice(db, [invoice])[invoice.id]
    today = patients.branch_today(db, actor.organisation_id, invoice.branch_id)
    returns = db.scalars(
        select(PurchaseReturn)
        .where(PurchaseReturn.supplier_invoice_id == invoice.id, PurchaseReturn.is_active.is_(True))
        .order_by(PurchaseReturn.id)
    )
    allocations = db.execute(
        select(SupplierPaymentAllocation, SupplierPayment.payment_number, SupplierPayment.paid_on)
        .join(SupplierPayment, SupplierPayment.id == SupplierPaymentAllocation.supplier_payment_id)
        .where(SupplierPaymentAllocation.supplier_invoice_id == invoice.id)
        .order_by(SupplierPaymentAllocation.id)
    ).all()
    return {
        "invoice": {
            **invoice_out(db, invoice),
            "outstanding": ledger.money(owed),
            "display_status": rules.invoice_status(
                invoice.status, invoice.grand_total, owed, invoice.due_date, today
            ),
        },
        "returns": [return_out(db, r) for r in returns],
        "allocations": [
            {
                "id": a.id,
                "payment_id": a.supplier_payment_id,
                "payment_number": number,
                "paid_on": paid_on.isoformat(),
                "amount": ledger.money(a.amount),
                "is_active": a.is_active,
            }  # fmt: skip
            for a, number, paid_on in allocations
        ],
    }
