"""Pharmacy rules without a database (F-14; tech spec #86 §Architecture ``pharmacy/rules.py``; inv#9).

F-14-T1 declares the values the schema checks (movement kinds and their signs, statuses, ledger entry
types, adjustment directions, text lengths) and the pure stock rules: ``quantity_from`` (a batch's
quantity from its movements), ``is_expired`` and ``near_expiry`` (BR-PHA-039, BR-PHA-068, D-17) and
``sale_order`` (earliest expiry first, BR-PHA-040). F-14-T2 and T3 add the money rules; F-14-T5 the
daily snapshot's days, the reorder rule and the dead-stock age.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Protocol
from zoneinfo import ZoneInfo

# --- Stock movements (PRD #86 req. 1; tech spec #86 table 3) ----------------------------------------
PURCHASE = "purchase"
PURCHASE_CANCEL = "purchase_cancel"
PURCHASE_RETURN = "purchase_return"
ADJUSTMENT = "adjustment"
# Allowed ahead of their features so F-15 and F-22 need no schema change for the kind; F-14 writes none.
SALE = "sale"
SALE_RETURN = "sale_return"
OPENING = "opening"
MOVEMENT_KINDS = (PURCHASE, PURCHASE_CANCEL, PURCHASE_RETURN, ADJUSTMENT, SALE, SALE_RETURN, OPENING)
KIND_LEN = 20

# The sign each kind's quantity must have: +1 inward, -1 outward, 0 either (an adjustment).
KIND_SIGNS: dict[str, int] = {
    PURCHASE: 1,
    PURCHASE_CANCEL: -1,
    PURCHASE_RETURN: -1,
    ADJUSTMENT: 0,
    SALE: -1,
    SALE_RETURN: 1,
    OPENING: 1,
}

# The source column each kind names on its movement (exactly one; F-15 adds its own for sales).
SOURCE_COLUMNS: dict[str, tuple[str, ...]] = {
    "supplier_invoice_line_id": (PURCHASE, PURCHASE_CANCEL),
    "purchase_return_id": (PURCHASE_RETURN,),
    "stock_adjustment_id": (ADJUSTMENT,),
}

# --- Item kinds (F-04 ``Medicine.kind``): a consumable is never offered for sale (PRD #86 req. 7) ---
NOT_FOR_SALE_KINDS = ("consumable",)

# --- Supplier invoices and payments ----------------------------------------------------------------
SAVED = "saved"
CANCELLED = "cancelled"
STATUSES = (SAVED, CANCELLED)
STATUS_LEN = 10
INTRA = "intra"
INTER = "inter"
GST_MODES = (INTRA, INTER)

# --- Supplier ledger entry types (tech spec #86 table 11) --------------------------------------------
LEDGER_TYPES = ("invoice", "invoice_cancel", "payment", "payment_cancel", "return", "opening")
LEDGER_TYPE_LEN = 20

# --- Stock adjustment reasons: the directions a reason allows (decision 3) --------------------------
IN = "in"
OUT = "out"
BOTH = "both"
DIRECTIONS = (IN, OUT, BOTH)

# --- Text lengths (technical caps) -------------------------------------------------------------------
BATCH_NUMBER_LEN = 40
INVOICE_NUMBER_LEN = 40
NOTE_LEN = 500
RETURN_REASON_LEN = 200
REFERENCE_LEN = 60
HSN_LEN = 20


class _Movement(Protocol):
    quantity: Decimal
    historical: bool


class _Dated(Protocol):
    id: int
    expiry: date


def quantity_from(movements: Iterable[_Movement]) -> Decimal:
    """A batch's quantity: the sum of its movements, without the historical ones (F-22's migrated
    edit history, which never changes today's quantity)."""
    return sum((Decimal(m.quantity) for m in movements if not m.historical), Decimal(0))


def is_expired(expiry: date, today: date) -> bool:
    """Expired: the expiry date is before today on the branch clock (BR-PHA-039, D-17)."""
    return expiry < today


def near_expiry(expiry: date, today: date, alert_days: int) -> bool:
    """Near expiry: not expired, and expiring within ``alert_days`` days of today
    (``pharmacy.expiry_alert_days``; BR-PHA-068)."""
    return not is_expired(expiry, today) and expiry <= today + timedelta(days=alert_days)


def sale_order[B: _Dated](batches: Iterable[B]) -> list[B]:
    """Earliest expiry first, then the oldest batch (BR-PHA-040)."""
    return sorted(batches, key=lambda b: (b.expiry, b.id))


def sign_allowed(kind: str, quantity: Decimal) -> bool:
    """Whether a movement of ``kind`` may carry ``quantity`` (never zero; inward or outward by kind)."""
    if kind not in KIND_SIGNS or quantity == 0:
        return False
    sign = KIND_SIGNS[kind]
    return sign == 0 or (quantity > 0) == (sign > 0)


# --- Supplier invoice money (F-14-T2; PRD #86 req. 2; VR-042, D-19; tech spec #86 decisions 9, 10) ---
# The rounding rules ``billing.rounding`` may name (F-03 setting); an unknown one is refused, never
# guessed (inv#9).
RUPEE_HALF_EVEN = "nearest_rupee_half_even"
ROUNDING_RULES = (RUPEE_HALF_EVEN,)
PAISA = Decimal("0.01")
RUPEE = Decimal("1")
# Technical cap: lines on one supplier invoice.
MAX_INVOICE_LINES = 200


class _Moved(Protocol):
    id: int
    quantity: Decimal
    historical: bool


@dataclass(frozen=True)
class LineAmounts:
    """The money of one invoice line, each to the paisa: gross - discount = taxable; amount =
    taxable + CGST + SGST + IGST."""

    gross: Decimal
    discount: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    amount: Decimal


@dataclass(frozen=True)
class InvoiceTotals:
    """The sums of the lines, and the grand total rounded by the rule with its round-off."""

    gross: Decimal
    discount: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    freight: Decimal
    round_off: Decimal
    grand_total: Decimal


def paise(value: Decimal) -> Decimal:
    """``value`` to the paisa, an exact half to the even paisa (inv#10)."""
    return Decimal(value).quantize(PAISA, rounding=ROUND_HALF_EVEN)


def gst_mode(supplier_state_id: int, branch_state_id: int) -> str:
    """``intra`` (CGST + SGST) when the supplier's state is the branch's, ``inter`` (IGST) otherwise
    (tech spec #86 decision 9). The caller refuses a missing state; nothing is guessed."""
    return INTRA if supplier_state_id == branch_state_id else INTER


def line_amounts(
    quantity: Decimal, rate: Decimal, discount_pct: Decimal, gst_pct: Decimal, mode: str
) -> LineAmounts:
    """The amounts of a line (free quantity carries none; decision 10). Gross = quantity x rate;
    taxable = gross less the discount percent, to the paisa half to even; the discount shown is what
    the gross loses, so gross - discount = taxable. GST on the taxable: inside the state CGST and SGST
    at half the item's rate each (the structure of GST, not a business value), outside IGST at the
    full rate, each part to the paisa half to even."""
    if mode not in GST_MODES:
        raise ValueError(f"Unknown GST mode {mode!r}")
    exact_gross = Decimal(quantity) * Decimal(rate)
    gross = paise(exact_gross)
    taxable = paise(exact_gross - exact_gross * Decimal(discount_pct) / 100)
    zero = paise(Decimal(0))
    if mode == INTRA:
        half = paise(taxable * Decimal(gst_pct) / 2 / 100)
        cgst, sgst, igst = half, half, zero
    else:
        cgst, sgst, igst = zero, zero, paise(taxable * Decimal(gst_pct) / 100)
    return LineAmounts(
        gross=gross,
        discount=gross - taxable,
        taxable=taxable,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        amount=taxable + cgst + sgst + igst,
    )


def round_total(amount: Decimal, rule: str) -> Decimal:
    """A bill total rounded by the rule ``billing.rounding`` names: the nearest rupee, an exact half to
    the even rupee (BR-BIL-065). An unknown rule raises ``ValueError``."""
    if rule != RUPEE_HALF_EVEN:
        raise ValueError(f"Unknown rounding rule {rule!r}")
    return Decimal(amount).quantize(RUPEE, rounding=ROUND_HALF_EVEN)


def invoice_totals(lines: Iterable[LineAmounts], rule: str, freight: Decimal = Decimal(0)) -> InvoiceTotals:
    """The invoice's totals: the line sums (and freight), then the grand total by the rounding rule
    with the round-off that reaches it."""
    rows = list(lines)

    def total(part: str) -> Decimal:
        return paise(sum((getattr(row, part) for row in rows), Decimal(0)))

    taxable, cgst, sgst, igst = total("taxable"), total("cgst"), total("sgst"), total("igst")
    net = taxable + cgst + sgst + igst + paise(freight)
    grand = paise(round_total(net, rule))
    return InvoiceTotals(
        gross=total("gross"),
        discount=total("discount"),
        taxable=taxable,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        freight=paise(freight),
        round_off=grand - net,
        grand_total=grand,
    )


def due_date(invoice_date: date, credit_days: int | None) -> date | None:
    """The invoice date plus the supplier's credit period; none without a credit period (decision
    15: shown as "No credit period", never overdue)."""
    if credit_days is None:
        return None
    return invoice_date + timedelta(days=credit_days)


def stock_used_since(own_movement_id: int, movements: Iterable[_Moved]) -> bool:
    """Whether any outward (negative), non-historical movement of a batch came after the movement
    ``own_movement_id`` (movements of one batch are written under its row lock, so ids are in order).
    An invoice whose batch had one cannot prove its own stock untouched (planning review S1)."""
    return any(m.id > own_movement_id and m.quantity < 0 and not m.historical for m in movements)


# --- Purchase returns, supplier payments and the ledger (F-14-T3; PRD #86 req. 5, 6; REQ-PHA-008,
# REQ-PHA-009; tech spec #86 decision 11, returns, payments, ledger) -----------------------------------
# Invoice statuses shown on screen, computed on read (never stored).
DUE = "due"
OVERDUE = "overdue"
PART_PAID = "part_paid"
PAID = "paid"


@dataclass(frozen=True)
class ReturnAmounts:
    """The value of a purchase return (the debit note), exact to the paisa: the line's average net rate
    per unit (bought and free; shown, not used to add up), the taxable value and GST, and the total
    (taxable + GST). A return is never rounded to the rupee, so its round-off is always zero (Product
    Owner decision 7900908941 on #86); the field stays for the debit note's layout."""

    rate: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    round_off: Decimal
    total: Decimal


@dataclass(frozen=True)
class ReturnLeft:
    """What of an invoice line is not yet returned: its quantity (bought + free) and its taxable value and
    GST parts, to the paisa, less those of its active returns."""

    quantity: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal


def return_amounts(
    quantity: Decimal,
    rate: Decimal,
    discount_pct: Decimal,
    gst_pct: Decimal,
    mode: str,
    *,
    bought: Decimal | None = None,
    free: Decimal = Decimal(0),
    left: ReturnLeft | None = None,
) -> ReturnAmounts:
    """The value of a return of ``quantity`` from an invoice line of ``bought`` + ``free`` units
    (decision 11; Product Owner decision 7892553583 on #86: returned free units at average cost; Product
    Owner decision 7900908941 on #86: a return is valued exactly to the paisa, never to the rupee).

    Each unit is valued at the line's cost over all its units: the taxable value is quantity x the net
    rate (the rate less the discount percent) x bought / (bought + free), to the paisa half to even, and
    GST on it at the line's rate and mode as on the invoice (``line_amounts``). The total is taxable +
    GST, with no round-off; ``billing.rounding`` applies to invoices and bills, not to returns. A line
    with no free quantity is valued at its net rate (``bought`` defaults to ``quantity``).

    With ``left`` (what of the line is not yet returned) a return never credits more than the line: each
    part is at most what is left of it, and the return of the last of the line takes the paisa remainder
    of each part, so the returns of a line add up exactly to its taxable + GST. An unknown mode raises
    ``ValueError``."""
    if mode not in GST_MODES:
        raise ValueError(f"Unknown GST mode {mode!r}")
    units_bought = Decimal(quantity) if bought is None else Decimal(bought)
    units = units_bought + Decimal(free)
    net = Decimal(rate) - Decimal(rate) * Decimal(discount_pct) / 100
    share = units_bought / units if units > 0 else Decimal(1)
    taxable = paise(Decimal(quantity) * net * share)
    zero = paise(Decimal(0))
    if mode == INTRA:
        half = paise(taxable * Decimal(gst_pct) / 2 / 100)
        cgst, sgst, igst = half, half, zero
    else:
        cgst, sgst, igst = zero, zero, paise(taxable * Decimal(gst_pct) / 100)
    if left is not None:
        rest = (paise(left.taxable), paise(left.cgst), paise(left.sgst), paise(left.igst))
        if Decimal(quantity) >= Decimal(left.quantity):  # the last of the line: the remainder
            taxable, cgst, sgst, igst = rest
        else:
            taxable, cgst, sgst, igst = (
                min(v, r) for v, r in zip((taxable, cgst, sgst, igst), rest, strict=True)
            )
    return ReturnAmounts(
        rate=paise(net * share),
        taxable=taxable,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        round_off=zero,
        total=taxable + cgst + sgst + igst,
    )


def outstanding(grand_total: Decimal, allocated: Decimal, returned: Decimal) -> Decimal:
    """What is still owed on an invoice: its grand total less its active payment allocations and the
    return credit applied to it, to the paisa (computed on read, never stored)."""
    return paise(Decimal(grand_total) - Decimal(allocated) - Decimal(returned))


def applied_credit(total: Decimal, invoice_outstanding: Decimal) -> Decimal:
    """The part of a return's credit applied to its own invoice: up to the invoice's outstanding; the
    rest stays on the supplier's account."""
    return paise(max(Decimal(0), min(Decimal(total), Decimal(invoice_outstanding))))


def allocate_check(
    payment_amount: Decimal,
    allocations: Sequence[tuple[int, Decimal]],
    outstanding_by_invoice: Mapping[int, Decimal],
) -> tuple[str, int | None] | None:
    """Whether ``allocations`` (invoice id, amount) may be applied from ``payment_amount`` (the payment,
    or what is left of it on account). Returns ``None`` when they may, else the refusal code and the
    index of the allocation it names (``None`` for the whole list):

    - ``invalid_value``: an amount not above zero, an invoice not offered, or one listed twice;
    - ``allocation_exceeds_outstanding``: more than the invoice's outstanding;
    - ``allocation_exceeds_payment``: together more than the payment.
    """
    seen: set[int] = set()
    total = Decimal(0)
    for i, (invoice_id, amount) in enumerate(allocations):
        if Decimal(amount) <= 0 or invoice_id not in outstanding_by_invoice or invoice_id in seen:
            return "invalid_value", i
        seen.add(invoice_id)
        if Decimal(amount) > Decimal(outstanding_by_invoice[invoice_id]):
            return "allocation_exceeds_outstanding", i
        total += Decimal(amount)
    if total > Decimal(payment_amount):
        return "allocation_exceeds_payment", None
    return None


def invoice_status(
    status: str, grand_total: Decimal, invoice_outstanding: Decimal, due: date | None, today: date
) -> str:
    """The status an invoice shows (computed on read): Cancelled; Paid once nothing is outstanding;
    Overdue after its due date (never without a credit period, decision 15); Part paid once something
    was paid or credited; Due otherwise."""
    if status == CANCELLED:
        return CANCELLED
    if Decimal(invoice_outstanding) <= 0:
        return PAID
    if due is not None and today > due:
        return OVERDUE
    if Decimal(invoice_outstanding) < Decimal(grand_total):
        return PART_PAID
    return DUE


def in_list(column: str, values: Sequence[str]) -> str:
    """SQL text of ``column IN (...)`` for a check constraint."""
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


# --- Daily snapshot, reorder and dead stock (F-14-T5; PRD #86 req. 8; REQ-PHA-008, BR-PHA-042; tech
# spec #86 decisions 5, 6, 12; planning review S1) ---------------------------------------------------
# Technical cap: how many days a late snapshot run goes back.
SNAPSHOT_CATCH_UP_DAYS = 31


def day_end(day: date, zone: str) -> datetime:
    """The end of a branch date: midnight after it on the branch's clock, in UTC. A movement counts
    towards the day's closing stock when it was made before this moment."""
    return datetime.combine(day + timedelta(days=1), time(0), ZoneInfo(zone)).astimezone(UTC)


def catch_up_days(last_recorded: date | None, yesterday: date, cap: int) -> list[date]:
    """The days a snapshot run records: each day after the last one recorded up to yesterday, at most
    ``cap`` days back; only yesterday when nothing was recorded yet (decision 5)."""
    first = yesterday if last_recorded is None else last_recorded + timedelta(days=1)
    first = max(first, yesterday - timedelta(days=cap - 1))
    return [first + timedelta(days=n) for n in range((yesterday - first).days + 1)]


def at_or_below(available: Mapping[int, Decimal], levels: Mapping[int, Decimal | None]) -> set[int]:
    """The items whose available stock is at or below their reorder level (an item with no stock has
    none available); an item without a level is never listed (decision 5)."""
    return {
        item
        for item, level in levels.items()
        if level is not None and Decimal(available.get(item, 0)) <= Decimal(level)
    }


def is_outward(kind: str, quantity: Decimal, item_kind: str) -> bool:
    """Whether a movement ends an item's dead-stock age: a sale, and for a consumable (never sold) an
    out adjustment (decision 12). A purchase, return, cancel or another adjustment does not."""
    if kind == SALE:
        return True
    return kind == ADJUSTMENT and Decimal(quantity) < 0 and item_kind in NOT_FOR_SALE_KINDS


def dead_since(last_outward: date | None, first_received: date | None) -> date | None:
    """The date an item's dead-stock age counts from: its last outward movement, or its first receipt
    at the branch when it never moved out (a later purchase does not reset it, planning review S1)."""
    return last_outward if last_outward is not None else first_received


def is_dead(since: date | None, today: date, days: int) -> bool:
    """Dead stock: no outward movement for at least ``days`` days (``pharmacy.dead_stock_days``)."""
    return since is not None and (today - since).days >= days
