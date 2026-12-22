"""The money rules of billing, without a database (F-11-T1; Master PRD F-11-T01, F-11-T02; PRD #95 req. 5
to 9; BR-BIL-043 to 045, BR-BIL-063 to 066; AC-BIL-01; D-19, D-28; tech spec #95 §Architecture, GST and
rounding, Discounts, Payments, Refunds, Cancel, Day close; inv#9, inv#10). One authority each, unit-tested
directly (tests/test_billing_rules.py):

- ``paise``: to the paisa, an exact half to the even paisa; ``money_text``: the two-place decimal string
  every answer carries (never a float, never an exponent);
- ``line_amounts``: gross, discount, taxable, CGST, SGST, IGST, cess and amount of one line, entered
  exclusive or inclusive of GST, with the percentages of the tax rate master row copied onto the line
  (the halves come from the master's two percentages, never from "divide by two");
- ``round_total``: the rule named by ``billing.rounding`` (an unknown rule raises, never guessed);
  ``bill_totals``: the sums of the lines, the net, the round-off and the total;
- ``discount_check``: a manual discount within the user's limit; a corporate discount at its master
  percentage for anyone who may bill;
- ``status_of``: unpaid, part paid, paid or cancelled from what was received;
- ``allocation_check``, ``refund_check``, ``cancel_check``, ``edit_check``: the money refusals;
- ``expected_cash``: the day's expected cash;
- ``amount_in_words``: Indian numbering (thousand, lakh, crore), "Rupees ... Only";
- the technical caps of a bill, a payment and a reason.

Errors carry their field and never a patient's data.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal

from app.core.errors import AppError, Conflict, NotFound

# --- Caps, modes, statuses -------------------------------------------------------------------------

MAX_LINES = 100  # lines on one bill
MAX_MODES = 6  # payment mode lines on one payment
MAX_ALLOCATIONS = 50  # bills one payment is applied to at once
REASON_MAX = 500  # a reason or a note, in characters

EXCLUSIVE = "exclusive"
INCLUSIVE = "inclusive"
ENTRY_MODES = (EXCLUSIVE, INCLUSIVE)

UNPAID = "unpaid"
PART_PAID = "part_paid"
PAID = "paid"
CANCELLED = "cancelled"
STATUSES = (UNPAID, PART_PAID, PAID, CANCELLED)

CLINIC = "clinic"
MIGRATION = "migration"
ORIGINS = (CLINIC, MIGRATION)

# The bill kinds: the locked code of the bill category copied at save (consultation and procedure in
# F-11; pharmacy, package and other allowed ahead of F-12 and F-15).
BILL_KINDS = ("consultation", "procedure", "pharmacy", "package", "other")
LINE_KINDS = ("registration", "consultation", "procedure", "package", "medicine")

# The cancel windows of ``billing.cancel_window``.
SAME_DAY = "same_day"
CANCEL_WINDOWS = (SAME_DAY,)

PAISA = Decimal("0.01")
RUPEE = Decimal("1")
HUNDRED = Decimal(100)
ZERO = Decimal("0.00")


def _invalid(message: str, field: str | None = None, code: str = "invalid_value") -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


# --- Paise and text --------------------------------------------------------------------------------


def paise(amount: Decimal) -> Decimal:
    """``amount`` to the paisa, an exact half to the even paisa."""
    return Decimal(amount).quantize(PAISA, rounding=ROUND_HALF_EVEN)


def money_text(amount: Decimal | None) -> str | None:
    """The two-place decimal string of ``amount`` (inv#10): never a float, never an exponent."""
    if amount is None:
        return None
    return format(paise(amount), "f")


# --- Lines -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tax:
    """The percentages of a tax rate master row, copied onto the line at save."""

    cgst_pct: Decimal = Decimal(0)
    sgst_pct: Decimal = Decimal(0)
    igst_pct: Decimal = Decimal(0)
    cess_pct: Decimal = Decimal(0)

    @property
    def total_pct(self) -> Decimal:
        return self.cgst_pct + self.sgst_pct + self.igst_pct + self.cess_pct


@dataclass(frozen=True)
class LineAmounts:
    gross: Decimal
    discount: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    cess: Decimal
    amount: Decimal


def _percent(value: Decimal, field: str) -> None:
    if not Decimal(0) <= value <= HUNDRED:
        raise _invalid("Enter a percentage from 0 to 100.", field)


def line_amounts(
    rate: Decimal,
    quantity: Decimal,
    entry_mode: str,
    tax: Tax,
    *,
    discount_pct: Decimal | None = None,
    discount_amount: Decimal | None = None,
) -> LineAmounts:
    """The amounts of one line (BR-BIL-043 to 045, D-19).

    ``gross = rate × quantity`` to the paisa; the discount is a percent of the gross (to the paisa) or an
    amount, never both and never above the gross; ``net = gross − discount``. Exclusive entry: the net is
    the taxable amount and each tax its percentage of it. Inclusive entry (the rate includes GST):
    ``taxable = net × 100 / (100 + every percentage)``, the tax is ``net − taxable``, CGST, IGST and cess
    their percentages of the taxable amount and SGST what is left, so the line amount equals the
    inclusive price exactly. ``amount = taxable + cgst + sgst + igst + cess``.
    """
    if entry_mode not in ENTRY_MODES:
        raise _invalid("Choose inclusive or exclusive entry.", "entry_mode")
    if rate < 0:
        raise _invalid("The rate cannot be negative.", "rate")
    if quantity <= 0:
        raise _invalid("The quantity must be more than 0.", "quantity")
    for name, value in (("cgst_pct", tax.cgst_pct), ("sgst_pct", tax.sgst_pct),
                        ("igst_pct", tax.igst_pct), ("cess_pct", tax.cess_pct)):  # fmt: skip
        _percent(value, name)
    if discount_pct is not None and discount_amount is not None:
        raise _invalid("Give a discount as a percent or as an amount, not both.", "discount_amount")
    gross = paise(rate * quantity)
    discount = ZERO
    if discount_pct is not None:
        _percent(discount_pct, "discount_pct")
        discount = paise(gross * discount_pct / HUNDRED)
    elif discount_amount is not None:
        if discount_amount < 0:
            raise _invalid("The discount cannot be negative.", "discount_amount")
        discount = paise(discount_amount)
        if discount > gross:
            raise _invalid("The discount cannot be more than the line's amount.", "discount_amount")
    net = gross - discount

    def part(pct: Decimal, base: Decimal) -> Decimal:
        return paise(base * pct / HUNDRED)

    if entry_mode == EXCLUSIVE or tax.total_pct == 0:
        taxable = net
        cgst, sgst = part(tax.cgst_pct, taxable), part(tax.sgst_pct, taxable)
        igst, cess = part(tax.igst_pct, taxable), part(tax.cess_pct, taxable)
    else:
        taxable = paise(net * HUNDRED / (HUNDRED + tax.total_pct))
        tax_amount = net - taxable
        parts = {
            "cgst": part(tax.cgst_pct, taxable),
            "sgst": part(tax.sgst_pct, taxable),
            "igst": part(tax.igst_pct, taxable),
            "cess": part(tax.cess_pct, taxable),
        }
        # What is left after the others goes to SGST (else the first other part that has a rate), so
        # the parts always add up to the tax and the line to the inclusive price.
        pcts = {"sgst": tax.sgst_pct, "cgst": tax.cgst_pct, "igst": tax.igst_pct, "cess": tax.cess_pct}
        rest = next(name for name, pct in pcts.items() if pct > 0)
        parts[rest] = tax_amount - sum((v for k, v in parts.items() if k != rest), ZERO)
        cgst, sgst, igst, cess = parts["cgst"], parts["sgst"], parts["igst"], parts["cess"]
    amount = taxable + cgst + sgst + igst + cess
    return LineAmounts(gross, discount, taxable, cgst, sgst, igst, cess, amount)


# --- Bill totals and rounding ---------------------------------------------------------------------


def _nearest_rupee_half_even(amount: Decimal) -> Decimal:
    return paise(Decimal(amount).quantize(RUPEE, rounding=ROUND_HALF_EVEN))


# The rules ``billing.rounding`` may name.
ROUNDING_RULES: dict[str, Callable[[Decimal], Decimal]] = {
    "nearest_rupee_half_even": _nearest_rupee_half_even,
}


def round_total(amount: Decimal, rule: str) -> Decimal:
    """The bill total by the rounding rule of ``billing.rounding`` (BR-BIL-047; AC-BIL-01): 2,500.50 →
    2,500 and 2,501.50 → 2,502 for the nearest rupee with an exact half to the even rupee. An unknown
    rule raises ``ValueError``: it is never guessed."""
    try:
        rounder = ROUNDING_RULES[rule]
    except KeyError:
        raise ValueError(f"Unknown bill rounding rule {rule!r}") from None
    return rounder(amount)


@dataclass(frozen=True)
class BillTotals:
    gross: Decimal
    discount: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    cess: Decimal
    net: Decimal
    round_off: Decimal
    total: Decimal


def bill_totals(lines: Iterable[LineAmounts], rule: str) -> BillTotals:
    """The sums of the lines; ``net`` is the sum of the line amounts, ``total`` the net rounded by
    ``rule`` and ``round_off = total − net`` (printed when not zero)."""
    rows = list(lines)

    def total_of(name: str) -> Decimal:
        return paise(sum((getattr(r, name) for r in rows), ZERO))

    net = total_of("amount")
    total = round_total(net, rule)
    return BillTotals(
        gross=total_of("gross"),
        discount=total_of("discount"),
        taxable=total_of("taxable"),
        cgst=total_of("cgst"),
        sgst=total_of("sgst"),
        igst=total_of("igst"),
        cess=total_of("cess"),
        net=net,
        round_off=total - net,
        total=total,
    )


# --- Discounts ------------------------------------------------------------------------------------


def _percent_text(value: Decimal) -> str:
    return format(value.normalize(), "f")


def discount_check(
    gross: Decimal, discount: Decimal, limit_pct: Decimal | None, corporate_pct: Decimal | None = None
) -> None:
    """A line's discount against the user's limit (D-28, BR-BIL-066; the limit only).

    A corporate discount at its master percentage of the gross is allowed for anyone who may bill
    (``corporate_pct``); a manual discount must not exceed ``limit_pct`` of the gross, rounded to the paisa
    as ``line_amounts`` rounds it (``limit_pct``: the highest of the user's roles; no value means 0).
    Refused 422 ``discount_over_limit`` stating the limit."""
    if discount <= 0:
        return
    if corporate_pct is not None and discount <= paise(gross * corporate_pct / HUNDRED):
        return
    limit = limit_pct if limit_pct is not None else Decimal(0)
    # The limit's amount is rounded to the paisa as line_amounts rounds a percent discount, so a discount
    # entered at exactly the limit is never refused by the rounding (review F1).
    if gross <= 0 or discount > paise(gross * limit / HUNDRED):
        raise _invalid(
            f"Your discount limit is {_percent_text(limit)}%.", "discount", code="discount_over_limit"
        )


# --- Statuses and allocations ---------------------------------------------------------------------


def status_of(total: Decimal, allocated: Decimal, refunded: Decimal, cancelled: bool) -> str:
    """A bill's payment status, held on the bill under its lock: cancelled; else from what was received
    (``allocated − refunded``): nothing → unpaid, less than the total → part paid, else paid. A bill
    whose total is zero has nothing to pay and is paid."""
    if cancelled:
        return CANCELLED
    received = allocated - refunded
    if total <= 0:
        return PAID
    if received <= 0:
        return UNPAID
    if received < total:
        return PART_PAID
    return PAID


def allocation_check(
    payment_left: Decimal, balances: Mapping[int, Decimal], wanted: Sequence[tuple[int, Decimal]]
) -> Decimal:
    """Allocations of a payment's money to bills (REQ-BIL-002, D-20). Each positive (422
    ``invalid_value``), on a bill given in ``balances`` (404), not above the bill's balance, parts to one
    bill counted together (409 ``allocation_over_balance``), their sum not above ``payment_left`` (409
    ``allocation_over_payment``), at most ``MAX_ALLOCATIONS``. Returns what stays on account."""
    if len(wanted) > MAX_ALLOCATIONS:
        raise _invalid(f"A payment can be applied to at most {MAX_ALLOCATIONS} bills at once.",
                       "allocations", code="too_many")  # fmt: skip
    per_bill: dict[int, Decimal] = {}
    for bill_id, amount in wanted:
        if amount <= 0:
            raise _invalid("Each amount applied to a bill must be more than 0.", "allocations")
        if bill_id not in balances:
            raise NotFound("Record not found.", field="allocations")
        per_bill[bill_id] = per_bill.get(bill_id, ZERO) + amount
    for bill_id, amount in per_bill.items():
        if amount > balances[bill_id]:
            raise Conflict("More is applied to a bill than its balance.", code="allocation_over_balance",
                           field="allocations")  # fmt: skip
    applied = sum(per_bill.values(), ZERO)
    if applied > payment_left:
        raise Conflict("More is applied to bills than the payment holds.", code="allocation_over_payment",
                       field="allocations")  # fmt: skip
    return paise(payment_left - applied)


# --- Refunds, cancel and edit ---------------------------------------------------------------------


def refund_check(
    received: Decimal,
    already_refunded: Decimal,
    amount: Decimal,
    bill_date: date,
    today: date,
    limit_days: int | None,
) -> None:
    """A refund against a bill (REQ-BIL-005): positive (422 ``invalid_value``), not above what was
    received and not yet refunded (409 ``refund_over_received``), and the bill dated within
    ``billing.refund_limit_days`` of today (409 ``refund_window_passed``; empty: no limit)."""
    if amount <= 0:
        raise _invalid("The refund must be more than 0.", "amount")
    if amount > received - already_refunded:
        raise Conflict("The refund is more than was received on this bill.", code="refund_over_received",
                       field="amount")  # fmt: skip
    if limit_days is not None and (today - bill_date).days > limit_days:
        raise Conflict(f"Refunds are allowed within {limit_days} days of the bill.",
                       code="refund_window_passed")  # fmt: skip


def cancel_check(window: str, bill_date: date, today: date, received: Decimal) -> None:
    """A cancel (REQ-BIL-005, BR-BIL-046, AC-BIL-03): within ``billing.cancel_window`` (``same_day``: the
    bill's date is today on the branch's calendar; 409 ``cancel_window_passed``), with nothing received
    (409 ``bill_has_payments``: refund first). An unknown window raises ``ValueError``: never guessed."""
    if window not in CANCEL_WINDOWS:
        raise ValueError(f"Unknown bill cancellation window {window!r}")
    if bill_date != today:
        raise Conflict("A bill can be cancelled only on the day it was made.", code="cancel_window_passed")
    if received != 0:
        raise Conflict("Refund the money received on this bill before cancelling it.",
                       code="bill_has_payments")  # fmt: skip


def edit_check(allocated: Decimal) -> None:
    """A bill is edited only while nothing is applied to it (409 ``bill_not_editable``)."""
    if allocated > 0:
        raise Conflict("A bill with a payment cannot be edited.", code="bill_not_editable")


# --- Day close ------------------------------------------------------------------------------------


def expected_cash(
    opening: Decimal, cash_in: Decimal, cash_refunds: Decimal, cash_expenses: Decimal
) -> Decimal:
    """The day's expected cash: opening + cash collected − cash refunds − cash expenses."""
    return paise(opening + cash_in - cash_refunds - cash_expenses)


# --- Amount in words (Indian numbering) -----------------------------------------------------------

_ONES = (
    "Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven",
    "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen",
)  # fmt: skip
_TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def _below_hundred(n: int) -> list[str]:
    if n < 20:
        return [_ONES[n]]
    tens, ones = divmod(n, 10)
    return [_TENS[tens]] + ([_ONES[ones]] if ones else [])


def _below_thousand(n: int) -> list[str]:
    hundreds, rest = divmod(n, 100)
    words = [_ONES[hundreds], "Hundred"] if hundreds else []
    return words + (_below_hundred(rest) if rest else [])


def _indian(n: int) -> list[str]:
    """Words of a whole number in Indian numbering: crore, lakh, thousand, hundred (n > 0)."""
    crores, rest = divmod(n, 10_000_000)
    lakhs, rest = divmod(rest, 100_000)
    thousands, rest = divmod(rest, 1000)
    words: list[str] = []
    if crores:
        words += _indian(crores) + ["Crore"]
    if lakhs:
        words += _below_hundred(lakhs) + ["Lakh"]
    if thousands:
        words += _below_hundred(thousands) + ["Thousand"]
    if rest:
        words += _below_thousand(rest)
    return words


def amount_in_words(amount: Decimal) -> str:
    """``amount`` in words (REQ-PRT-004): "Rupees Two Thousand Five Hundred Only", with paise as
    "... and Fifty Paise Only". A negative amount raises ``ValueError``."""
    value = paise(amount)
    if value < 0:
        raise ValueError("An amount in words cannot be negative")
    rupees = int(value)
    paisa = int((value - rupees) * 100)
    words = ["Rupees", *(_indian(rupees) if rupees else ["Zero"])]
    if paisa:
        words += ["and", *_below_hundred(paisa), "Paise"]
    return " ".join([*words, "Only"])
