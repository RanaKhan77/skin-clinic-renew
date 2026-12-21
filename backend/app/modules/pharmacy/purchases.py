"""Supplier invoices: preview, save, previous purchase and cancel (F-14-T2; Master PRD F-14-T02; PRD #86
req. 2, 7, 12; REQ-PHA-007, VR-042, D-19, AC-PHA-03; tech spec #86 §Architecture supplier invoice,
decisions 1, 4, 8, 9, 10, 15; planning review S1).

- *Preview* and *save* take the same body and run the same checks and ``rules``: the preview is the one
  authority for the totals the entry screen shows; nothing is saved by it. No draft (decision 4).
- The invoice is entered at the actor's active clinic branch: supplier active with a state; the branch
  with a state (the GST split, decision 9: CGST + SGST inside the state, IGST outside; nothing is
  guessed); each line's item active with a GST rate in the item master, snapshotted on the line with
  its name and HSN code; expiry not passed on the branch clock; quantities in the item's sale unit
  (decision 8). Lines round to the paisa and the grand total by ``billing.rounding`` (the nearest
  rupee, half to even), with the round-off stored (decision 10).
- *Save* takes the next ``purchase`` number, inserts the invoice and its lines, finds or makes each
  line's batch (same item, number in any case and expiry at the branch is topped up), locks the
  batches in id order and raises each by quantity + free quantity through ``stock.apply_movement``
  (AC-PHA-03), and posts the ledger debit; the due date is the invoice date + the supplier's credit
  days (none without a credit period). One saved invoice per supplier and number in the organisation
  (409 ``invoice_duplicate``; the partial unique index is the backstop).
- *Cancel* (decision 1) never edits in place: the invoice row is locked and its ``version`` checked;
  refused while an active payment allocation or a purchase return applies; then its batches are locked
  and the cancel is refused if any batch had any outward movement after this invoice's own purchase
  movement (``invoice_stock_used``: batches are topped up by several invoices, so a batch that still
  holds enough does not prove this invoice's stock untouched). Otherwise a ``purchase_cancel``
  movement reverses each line, a ledger credit reverses the debit, and the invoice is marked cancelled
  with who, when and why; its number may be entered again.
- Lock order (inv#11): invoice row, then batch rows in id order. Writes run in the caller's
  transaction; the route (``run_once``) commits. Refusals name the field, never a typed value (inv#21).
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.models.base import NAME_LEN
from app.modules.masters.models.billing import GstRate
from app.modules.masters.models.lists import PurchaseType
from app.modules.masters.models.pharmacy import Medicine, Supplier
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.pharmacy import ledger, rules, stock
from app.modules.pharmacy.models import (
    MedicineBatch,
    PurchaseReturn,
    StockMovement,
    SupplierInvoice,
    SupplierInvoiceLine,
    SupplierPaymentAllocation,
)
from app.modules.pharmacy.purchase_schemas import PurchaseCancelIn, PurchaseIn, PurchaseLineIn
from app.modules.settings.numbering import next_number
from app.modules.settings.service import get_setting

SERIES = "purchase"
ROUNDING_SETTING = "billing.rounding"
OUTSIDE_LOCATION = "Pharmacy stock is kept at clinic branches only."
DUPLICATE_CONSTRAINT = "uq_supplier_invoice_number"

# Column limits (numeric(12,2) money, numeric(12,3) quantities): a larger value is refused by name.
_MONEY_LIMIT = Decimal(10) ** 10
_QUANTITY_LIMIT = Decimal(10) ** 9
_QUANTITY_PLACES = 3
_MONEY_PLACES = 2
_PCT_PLACES = 3
_THOUSANDTH = Decimal("0.001")
_PCT_MAX = Decimal(100)


# --- Refusals --------------------------------------------------------------------------------------


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


def _invalid(message: str, field: str) -> AppError:
    return AppError(message, code="invalid_value", status_code=422, field=field)


def _duplicate() -> Conflict:
    return Conflict(
        "This supplier invoice number has already been entered for this supplier.",
        code="invoice_duplicate",
        field="invoice_number",
    )


# --- The plan: the checked invoice and its amounts -------------------------------------------------


@dataclass
class _Line:
    line_no: int
    medicine: Medicine
    batch_number: str
    expiry: date
    quantity: Decimal
    free_quantity: Decimal
    rate: Decimal
    mrp: Decimal
    discount_pct: Decimal
    gst_pct: Decimal
    amounts: rules.LineAmounts


@dataclass
class _Plan:
    branch: Branch
    supplier: Supplier
    invoice_number: str
    invoice_date: date
    delivery_number: str | None
    gst_mode: str
    lines: list[_Line]
    totals: rules.InvoiceTotals
    due_date: date | None


def _clinic_branch(db: Session, actor: Actor) -> Branch:
    try:
        return patients.active_clinic_branch(db, actor)
    except Conflict as exc:
        if exc.code == "outside_location":
            raise Conflict(OUTSIDE_LOCATION, code="outside_location") from None
        raise


def _text(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _decimal(
    value: Decimal | None,
    field: str,
    label: str,
    *,
    places: int,
    limit: Decimal,
    positive: bool = False,
    inclusive: bool = False,
    default: Decimal | None = None,
) -> Decimal:
    """An exact decimal with at most ``places`` places, at least zero (above zero with ``positive``)
    and below ``limit`` (at most ``limit`` with ``inclusive``)."""
    if value is None:
        if default is None:
            raise _required(field, label)
        return default
    try:
        exponent = value.normalize().as_tuple().exponent
    except InvalidOperation:  # pragma: no cover - a signalling NaN
        raise _invalid(f"{label} is not a number.", field) from None
    if not value.is_finite() or not isinstance(exponent, int):
        raise _invalid(f"{label} is not a number.", field)
    if exponent < -places:
        raise _invalid(f"{label} has at most {places} decimal places.", field)
    if value < 0 or (positive and value == 0) or value > limit or (value == limit and not inclusive):
        raise _invalid(f"{label} is out of range.", field)
    return value


def _active_rows[M](db: Session, actor: Actor, model: type[M], ids: set[int]) -> dict[int, M]:
    if not ids:
        return {}
    rows = db.scalars(
        scoped(select(model), model, actor).where(
            model.id.in_(ids),  # type: ignore[attr-defined]
            model.is_active.is_(True),  # type: ignore[attr-defined]
        )
    )
    return {row.id: row for row in rows}  # type: ignore[attr-defined]


def _rounding_rule(db: Session, actor: Actor) -> str:
    rule = str(get_setting(ROUNDING_SETTING, organisation_id=actor.organisation_id, db=db))
    if rule not in rules.ROUNDING_RULES:
        raise Conflict(
            "The bill rounding setting has a value this screen does not know. Ask the administrator.",
            code="rounding_rule_unknown",
        )
    return rule


def _lines(db: Session, actor: Actor, given: list[PurchaseLineIn], today: date, mode: str) -> list[_Line]:
    if not given:
        raise _required("lines", "At least one line")
    if len(given) > rules.MAX_INVOICE_LINES:
        raise AppError(
            f"An invoice has at most {rules.MAX_INVOICE_LINES} lines.",
            code="too_many",
            status_code=422,
            field="lines",
        )
    medicines = _active_rows(db, actor, Medicine, {ln.medicine_id for ln in given if ln.medicine_id})
    rates = {
        row.id: row.percent
        for row in db.scalars(
            select(GstRate).where(
                GstRate.organisation_id == actor.organisation_id,
                GstRate.id.in_({m.gst_rate_id for m in medicines.values() if m.gst_rate_id}),
            )
        )
    }
    out: list[_Line] = []
    for i, ln in enumerate(given):
        f = f"lines[{i}]"
        if ln.medicine_id is None:
            raise _required(f"{f}.medicine_id", "The item")
        medicine = medicines.get(ln.medicine_id)
        if medicine is None:
            raise _invalid("Choose an active item.", f"{f}.medicine_id")
        if medicine.gst_rate_id is None or medicine.gst_rate_id not in rates:
            raise AppError(
                "This item has no GST rate in the item master.",
                code="gst_rate_missing",
                status_code=422,
                field=f"{f}.medicine_id",
            )
        batch_number = _text(ln.batch_number)
        if batch_number is None:
            raise _required(f"{f}.batch_number", "The batch number")
        if ln.expiry is None:
            raise _required(f"{f}.expiry", "The expiry date")
        if rules.is_expired(ln.expiry, today):
            raise AppError(
                "This batch has already expired.", code="expiry_passed", status_code=422, field=f"{f}.expiry"
            )
        quantity = _decimal(
            ln.quantity, f"{f}.quantity", "The quantity", places=_QUANTITY_PLACES, limit=_QUANTITY_LIMIT,
            positive=True,
        )  # fmt: skip
        free = _decimal(
            ln.free_quantity, f"{f}.free_quantity", "The free quantity", places=_QUANTITY_PLACES,
            limit=_QUANTITY_LIMIT, default=Decimal(0),
        )  # fmt: skip
        if quantity + free >= _QUANTITY_LIMIT:
            raise _invalid("The quantity is out of range.", f"{f}.free_quantity")
        rate = _decimal(ln.rate, f"{f}.rate", "The rate", places=_MONEY_PLACES, limit=_MONEY_LIMIT)
        mrp = _decimal(ln.mrp, f"{f}.mrp", "The MRP", places=_MONEY_PLACES, limit=_MONEY_LIMIT)
        discount = _decimal(
            ln.discount_pct, f"{f}.discount_pct", "The discount", places=_PCT_PLACES, limit=_PCT_MAX,
            inclusive=True, default=Decimal(0),
        )  # fmt: skip
        gst_pct = Decimal(rates[medicine.gst_rate_id])
        amounts = rules.line_amounts(quantity, rate, discount, gst_pct, mode)
        if amounts.amount >= _MONEY_LIMIT:
            raise _invalid("The line amount is out of range.", f"{f}.quantity")
        out.append(
            _Line(
                line_no=i + 1, medicine=medicine, batch_number=batch_number, expiry=ln.expiry,
                quantity=quantity, free_quantity=free, rate=rate, mrp=mrp, discount_pct=discount,
                gst_pct=gst_pct, amounts=amounts,
            )
        )  # fmt: skip
    return out


def _check_unique(db: Session, actor: Actor, supplier_id: int, number: str) -> None:
    taken = db.scalar(
        select(SupplierInvoice.id).where(
            SupplierInvoice.organisation_id == actor.organisation_id,
            SupplierInvoice.supplier_id == supplier_id,
            func.lower(SupplierInvoice.invoice_number) == number.lower(),
            SupplierInvoice.status == rules.SAVED,
        )
    )
    if taken is not None:
        raise _duplicate()


def _plan(db: Session, actor: Actor, body: PurchaseIn) -> _Plan:
    branch = _clinic_branch(db, actor)
    today = patients.branch_today(db, actor.organisation_id, branch.id)
    if body.supplier_id is None:
        raise _required("supplier_id", "The supplier")
    supplier = _active_rows(db, actor, Supplier, {body.supplier_id}).get(body.supplier_id)
    if supplier is None:
        raise _invalid("Choose an active supplier.", "supplier_id")
    if supplier.state_id is None:
        raise AppError(
            "This supplier has no state in the supplier master, so the GST split cannot be decided.",
            code="supplier_state_missing",
            status_code=422,
            field="supplier_id",
        )
    if branch.state_id is None:
        raise Conflict(
            "This branch has no state, so the GST split cannot be decided. Set it in Branches.",
            code="branch_state_missing",
        )
    number = _text(body.invoice_number)
    if number is None:
        raise _required("invoice_number", "The supplier invoice number")
    if body.invoice_date is None:
        raise _required("invoice_date", "The invoice date")
    if body.invoice_date > today:
        raise _invalid("The invoice date cannot be after today.", "invoice_date")
    if body.purchase_type_id is not None and not _active_rows(
        db, actor, PurchaseType, {body.purchase_type_id}
    ):
        raise _invalid("Choose an active purchase type.", "purchase_type_id")
    rule = _rounding_rule(db, actor)
    mode = rules.gst_mode(supplier.state_id, branch.state_id)
    lines = _lines(db, actor, body.lines, today, mode)
    totals = rules.invoice_totals([ln.amounts for ln in lines], rule)
    if totals.grand_total >= _MONEY_LIMIT or totals.gross >= _MONEY_LIMIT:
        raise _invalid("The invoice total is out of range.", "lines")
    _check_unique(db, actor, supplier.id, number)
    return _Plan(
        branch=branch,
        supplier=supplier,
        invoice_number=number,
        invoice_date=body.invoice_date,
        delivery_number=_text(body.delivery_number),
        gst_mode=mode,
        lines=lines,
        totals=totals,
        due_date=rules.due_date(body.invoice_date, supplier.credit_days),
    )


# --- Output ----------------------------------------------------------------------------------------


def _money(value: Decimal) -> str:
    return str(rules.paise(Decimal(value)))


def _thousandths(value: Decimal) -> str:
    return str(Decimal(value).quantize(_THOUSANDTH))


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _amounts_out(a: rules.LineAmounts) -> dict[str, str]:
    return {
        "gross": _money(a.gross),
        "discount_amount": _money(a.discount),
        "taxable": _money(a.taxable),
        "cgst": _money(a.cgst),
        "sgst": _money(a.sgst),
        "igst": _money(a.igst),
        "amount": _money(a.amount),
    }


def _totals_out(t: rules.InvoiceTotals) -> dict[str, str]:
    return {
        "gross": _money(t.gross),
        "discount": _money(t.discount),
        "taxable": _money(t.taxable),
        "cgst": _money(t.cgst),
        "sgst": _money(t.sgst),
        "igst": _money(t.igst),
        "freight": _money(t.freight),
        "round_off": _money(t.round_off),
        "grand_total": _money(t.grand_total),
    }


def _plan_line_out(ln: _Line) -> dict[str, Any]:
    return {
        "line_no": ln.line_no,
        "medicine_id": ln.medicine.id,
        "item_name": ln.medicine.name,
        "hsn_code": ln.medicine.hsn_code,
        "batch_number": ln.batch_number,
        "expiry": ln.expiry.isoformat(),
        "quantity": _thousandths(ln.quantity),
        "free_quantity": _thousandths(ln.free_quantity),
        "rate": _money(ln.rate),
        "mrp": _money(ln.mrp),
        "discount_pct": _thousandths(ln.discount_pct),
        "gst_pct": _thousandths(ln.gst_pct),
        **_amounts_out(ln.amounts),
    }


def invoice_out(db: Session, invoice: SupplierInvoice) -> dict[str, Any]:
    """A saved invoice with its lines, amounts as decimal strings."""
    supplier_name = db.scalar(select(Supplier.name).where(Supplier.id == invoice.supplier_id))
    rows = db.execute(
        select(SupplierInvoiceLine, MedicineBatch.batch_number, MedicineBatch.expiry)
        .join(MedicineBatch, MedicineBatch.id == SupplierInvoiceLine.medicine_batch_id)
        .where(SupplierInvoiceLine.supplier_invoice_id == invoice.id)
        .order_by(SupplierInvoiceLine.line_no)
    ).all()
    lines = [
        {
            "id": ln.id,
            "line_no": ln.line_no,
            "medicine_id": ln.medicine_id,
            "medicine_batch_id": ln.medicine_batch_id,
            "item_name": ln.item_name,
            "hsn_code": ln.hsn_code,
            "batch_number": batch_number,
            "expiry": expiry.isoformat(),
            "quantity": _thousandths(ln.quantity),
            "free_quantity": _thousandths(ln.free_quantity),
            "rate": _money(ln.rate),
            "mrp": _money(ln.mrp),
            "discount_pct": _thousandths(ln.discount_pct),
            "gst_pct": _thousandths(ln.gst_pct),
            "gross": _money(Decimal(ln.taxable) + Decimal(ln.discount_amount)),
            "discount_amount": _money(ln.discount_amount),
            "taxable": _money(ln.taxable),
            "cgst": _money(ln.cgst),
            "sgst": _money(ln.sgst),
            "igst": _money(ln.igst),
            "amount": _money(ln.amount),
        }
        for ln, batch_number, expiry in rows
    ]
    return {
        "id": invoice.id,
        "version": invoice.version,
        "entry_number": invoice.entry_number,
        "branch_id": invoice.branch_id,
        "supplier_id": invoice.supplier_id,
        "supplier_name": supplier_name,
        "invoice_number": invoice.invoice_number,
        "invoice_date": invoice.invoice_date.isoformat(),
        "delivery_number": invoice.delivery_number,
        "delivery_date": _iso(invoice.delivery_date),
        "purchase_type_id": invoice.purchase_type_id,
        "gst_mode": invoice.gst_mode,
        "due_date": _iso(invoice.due_date),
        "status": invoice.status,
        "notes": invoice.notes,
        "cancelled_at": invoice.cancelled_at.isoformat() if invoice.cancelled_at else None,
        "cancelled_reason": invoice.cancelled_reason,
        "totals": {
            "gross": _money(invoice.gross_total),
            "discount": _money(invoice.discount_total),
            "taxable": _money(invoice.taxable_total),
            "cgst": _money(invoice.cgst_total),
            "sgst": _money(invoice.sgst_total),
            "igst": _money(invoice.igst_total),
            "freight": _money(invoice.freight),
            "round_off": _money(invoice.round_off),
            "grand_total": _money(invoice.grand_total),
        },
        "lines": lines,
    }


# --- Preview and save ------------------------------------------------------------------------------


def preview(db: Session, actor: Actor, body: PurchaseIn) -> dict[str, Any]:
    """The lines and totals the save would record; nothing is saved."""
    plan = _plan(db, actor, body)
    return {
        "supplier_id": plan.supplier.id,
        "gst_mode": plan.gst_mode,
        "due_date": _iso(plan.due_date),
        "totals": _totals_out(plan.totals),
        "lines": [_plan_line_out(ln) for ln in plan.lines],
    }


def save(db: Session, actor: Actor, body: PurchaseIn) -> dict[str, Any]:
    """Save a supplier invoice and raise its batches (AC-PHA-03)."""
    plan = _plan(db, actor, body)
    branch, t = plan.branch, plan.totals
    entry_number = next_number(db, organisation_id=actor.organisation_id, branch_id=branch.id, key=SERIES)
    invoice = SupplierInvoice(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        entry_number=entry_number,
        supplier_id=plan.supplier.id,
        invoice_number=plan.invoice_number,
        invoice_date=plan.invoice_date,
        delivery_number=plan.delivery_number,
        delivery_date=body.delivery_date,
        purchase_type_id=body.purchase_type_id,
        gst_mode=plan.gst_mode,
        gross_total=t.gross,
        discount_total=t.discount,
        taxable_total=t.taxable,
        cgst_total=t.cgst,
        sgst_total=t.sgst,
        igst_total=t.igst,
        freight=t.freight,
        round_off=t.round_off,
        grand_total=t.grand_total,
        due_date=plan.due_date,
        status=rules.SAVED,
        notes=_text(body.notes),
    )
    try:
        with db.begin_nested():
            db.add(invoice)
            db.flush()
    except IntegrityError as exc:
        if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) == DUPLICATE_CONSTRAINT:
            raise _duplicate() from None
        raise

    # Batches: found or made first, then locked together in id order (lock order, inv#11).
    batch_ids: list[int] = []
    for ln in plan.lines:
        batch = stock.find_or_create_batch(
            db, actor, branch_id=branch.id, medicine_id=ln.medicine.id, batch_number=ln.batch_number,
            expiry=ln.expiry, purchase_rate=ln.rate, mrp=ln.mrp, lock=False,
        )  # fmt: skip
        batch_ids.append(batch.id)
    locked = {b.id: b for b in stock.lock_batches(db, actor, batch_ids, branch_id=branch.id)}

    rows: list[SupplierInvoiceLine] = []
    for ln, batch_id in zip(plan.lines, batch_ids, strict=True):
        a = ln.amounts
        rows.append(
            SupplierInvoiceLine(
                organisation_id=actor.organisation_id, branch_id=branch.id, supplier_invoice_id=invoice.id,
                line_no=ln.line_no, medicine_id=ln.medicine.id, medicine_batch_id=batch_id,
                item_name=ln.medicine.name[:NAME_LEN], hsn_code=ln.medicine.hsn_code, quantity=ln.quantity,
                free_quantity=ln.free_quantity, rate=ln.rate, mrp=ln.mrp, discount_pct=ln.discount_pct,
                discount_amount=a.discount, taxable=a.taxable, gst_pct=ln.gst_pct, cgst=a.cgst, sgst=a.sgst,
                igst=a.igst, amount=a.amount,
            )
        )  # fmt: skip
    db.add_all(rows)
    db.flush()
    for ln, row in zip(plan.lines, rows, strict=True):
        batch = locked[row.medicine_batch_id]
        stock.apply_movement(
            db, actor, batch, rules.PURCHASE, ln.quantity + ln.free_quantity,
            source={"supplier_invoice_line_id": row.id},
        )  # fmt: skip
        # The batch carries the rates of the latest line that raised it; each line keeps its own.
        batch.purchase_rate = ln.rate
        batch.mrp = ln.mrp
    if t.grand_total > 0:
        ledger.post(
            db, actor, branch_id=branch.id, supplier_id=plan.supplier.id, entry_date=plan.invoice_date,
            entry_type="invoice", debit=t.grand_total, supplier_invoice_id=invoice.id,
        )  # fmt: skip
    db.flush()
    return {"invoice": invoice_out(db, invoice)}


# --- Previous purchase -----------------------------------------------------------------------------


def previous(db: Session, actor: Actor, medicine_id: int) -> dict[str, Any]:
    """The latest saved invoice line of the item at the active branch (supplier, date, rate, MRP,
    discount, batch), or none."""
    if actor.active_branch_id is None:
        raise AppError("Choose a branch first.", code="branch_required", status_code=422)
    found = db.scalar(scoped(select(Medicine.id), Medicine, actor).where(Medicine.id == medicine_id))
    if found is None:
        raise NotFound("Record not found.")
    row = db.execute(
        scoped(
            select(
                SupplierInvoiceLine,
                SupplierInvoice,
                Supplier.name,
                MedicineBatch.batch_number,
                MedicineBatch.expiry,
            ),
            SupplierInvoiceLine,
            actor,
            branch_id=actor.active_branch_id,
        )
        .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.supplier_invoice_id)
        .join(Supplier, Supplier.id == SupplierInvoice.supplier_id)
        .join(MedicineBatch, MedicineBatch.id == SupplierInvoiceLine.medicine_batch_id)
        .where(SupplierInvoiceLine.medicine_id == medicine_id, SupplierInvoice.status == rules.SAVED)
        .order_by(
            SupplierInvoice.invoice_date.desc(), SupplierInvoice.id.desc(), SupplierInvoiceLine.line_no.desc()
        )
        .limit(1)
    ).first()
    if row is None:
        return {"previous": None}
    line, invoice, supplier_name, batch_number, expiry = row
    return {
        "previous": {
            "invoice_id": invoice.id,
            "entry_number": invoice.entry_number,
            "invoice_date": invoice.invoice_date.isoformat(),
            "supplier_id": invoice.supplier_id,
            "supplier_name": supplier_name,
            "batch_number": batch_number,
            "expiry": expiry.isoformat(),
            "quantity": _thousandths(line.quantity),
            "free_quantity": _thousandths(line.free_quantity),
            "rate": _money(line.rate),
            "mrp": _money(line.mrp),
            "discount_pct": _thousandths(line.discount_pct),
            "gst_pct": _thousandths(line.gst_pct),
        }
    }


# --- Cancel ----------------------------------------------------------------------------------------


def cancel(db: Session, actor: Actor, invoice_id: int, body: PurchaseCancelIn) -> dict[str, Any]:
    """Cancel a saved invoice with a reason while its stock is provably untouched (decision 1,
    planning review S1)."""
    branch = _clinic_branch(db, actor)
    invoice = db.scalar(
        scoped(select(SupplierInvoice), SupplierInvoice, actor, branch_id=branch.id)
        .where(SupplierInvoice.id == invoice_id, SupplierInvoice.is_active.is_(True))
        .with_for_update(of=SupplierInvoice)
        .execution_options(populate_existing=True)
    )
    if invoice is None:
        raise NotFound("Record not found.")
    check_version(invoice, body.version)
    reason = _text(body.reason)
    if reason is None:
        raise _required("reason", "The reason")
    if invoice.status == rules.CANCELLED:
        raise Conflict("This invoice is already cancelled.", code="invoice_cancelled")
    paid = db.scalar(
        select(SupplierPaymentAllocation.id).where(
            SupplierPaymentAllocation.supplier_invoice_id == invoice.id,
            SupplierPaymentAllocation.is_active.is_(True),
        )
    )
    if paid is not None:
        raise Conflict(
            "A payment is applied to this invoice. Cancel the payment first.", code="invoice_has_payments"
        )
    returned = db.scalar(
        select(PurchaseReturn.id).where(
            PurchaseReturn.supplier_invoice_id == invoice.id, PurchaseReturn.is_active.is_(True)
        )
    )
    if returned is not None:
        raise Conflict("Stock of this invoice was returned to the supplier.", code="invoice_has_returns")

    lines = list(
        db.scalars(
            select(SupplierInvoiceLine)
            .where(SupplierInvoiceLine.supplier_invoice_id == invoice.id)
            .order_by(SupplierInvoiceLine.line_no)
        )
    )
    locked = {
        b.id: b
        for b in stock.lock_batches(
            db, actor, [ln.medicine_batch_id for ln in lines], branch_id=invoice.branch_id
        )
    }
    own = {
        m.supplier_invoice_line_id: m
        for m in db.scalars(
            select(StockMovement).where(
                StockMovement.supplier_invoice_line_id.in_([ln.id for ln in lines]),
                StockMovement.kind == rules.PURCHASE,
                StockMovement.historical.is_(False),
            )
        )
    }
    for ln in lines:
        mine = own.get(ln.id)
        later: list[StockMovement] = []
        if mine is not None:
            later = list(
                db.scalars(
                    select(StockMovement).where(
                        StockMovement.medicine_batch_id == ln.medicine_batch_id, StockMovement.id > mine.id
                    )
                )
            )
        # A line without its own purchase movement (a migrated invoice) cannot prove its stock untouched.
        if mine is None or rules.stock_used_since(mine.id, later):
            raise Conflict(
                "Stock of this invoice has already moved out of its batch, so it cannot be cancelled. "
                "Correct it with a return or an adjustment.",
                code="invoice_stock_used",
                field=f"lines[{ln.line_no - 1}]",
            )

    for ln in lines:
        stock.apply_movement(
            db, actor, locked[ln.medicine_batch_id], rules.PURCHASE_CANCEL,
            -(Decimal(ln.quantity) + Decimal(ln.free_quantity)), source={"supplier_invoice_line_id": ln.id},
        )  # fmt: skip
    if invoice.grand_total > 0:
        ledger.post(
            db, actor, branch_id=invoice.branch_id, supplier_id=invoice.supplier_id,
            entry_date=patients.branch_today(db, actor.organisation_id, invoice.branch_id),
            entry_type="invoice_cancel", credit=invoice.grand_total, supplier_invoice_id=invoice.id,
        )  # fmt: skip
    invoice.status = rules.CANCELLED
    invoice.cancelled_at = datetime.now(UTC)
    invoice.cancelled_by = actor.user_id
    invoice.cancelled_reason = reason
    db.flush()
    return {"invoice": invoice_out(db, invoice)}
