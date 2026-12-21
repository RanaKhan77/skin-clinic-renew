"""Supplier invoice money rules without a database (F-14-T2; task #88; PRD #86 req. 2; REQ-PHA-007,
VR-042, D-19; tech spec #86 decisions 9, 10, 15, §Testing T2; inv#9, inv#10).

The GST mode (CGST + SGST inside the branch's state, IGST outside), line amounts with the discount and
paise rounding half to even, the invoice grand total to the rupee half to even (x.50 to the even rupee
both ways) with the round-off, the due date from the credit period, and the "stock used since" rule of
an invoice cancel (planning review S1). All values are invented.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest

from app.modules.pharmacy import rules

D = Decimal
RULE = rules.RUPEE_HALF_EVEN


def test_paise_rounds_half_to_even():
    assert rules.paise(D("9.225")) == D("9.22")
    assert rules.paise(D("9.235")) == D("9.24")
    assert rules.paise(D("9.2251")) == D("9.23")
    assert rules.paise(D("3")) == D("3.00")


def test_gst_mode_by_state():
    assert rules.gst_mode(7, 7) == rules.INTRA
    assert rules.gst_mode(7, 8) == rules.INTER


def test_line_amounts_intra_split_in_halves():
    line = rules.line_amounts(D("10"), D("25.00"), D("0"), D("12"), rules.INTRA)
    assert line == rules.LineAmounts(
        gross=D("250.00"), discount=D("0.00"), taxable=D("250.00"), cgst=D("15.00"), sgst=D("15.00"),
        igst=D("0.00"), amount=D("280.00"),
    )  # fmt: skip


def test_line_amounts_inter_is_igst_at_the_full_rate():
    line = rules.line_amounts(D("10"), D("25.00"), D("0"), D("12"), rules.INTER)
    assert (line.cgst, line.sgst, line.igst, line.amount) == (D("0.00"), D("0.00"), D("30.00"), D("280.00"))


def test_line_discount_then_taxable_to_the_paisa_half_even():
    # gross 10.25, discount 10 % = 1.025, taxable 9.225 -> 9.22 (even); the discount is what is left.
    line = rules.line_amounts(D("1"), D("10.25"), D("10"), D("0"), rules.INTRA)
    assert (line.gross, line.discount, line.taxable, line.amount) == (
        D("10.25"), D("1.03"), D("9.22"), D("9.22"),
    )  # fmt: skip
    # 10.35 - 1.035 = 9.315 -> 9.32 (even, upwards).
    up = rules.line_amounts(D("1"), D("10.35"), D("10"), D("0"), rules.INTRA)
    assert up.taxable == D("9.32")
    assert up.gross - up.discount == up.taxable


def test_line_tax_each_part_to_the_paisa_half_even():
    # taxable 10.50: IGST 5 % = 0.525 -> 0.52; CGST and SGST 2.5 % = 0.2625 -> 0.26 each.
    inter = rules.line_amounts(D("1"), D("10.50"), D("0"), D("5"), rules.INTER)
    assert inter.igst == D("0.52")
    intra = rules.line_amounts(D("1"), D("10.50"), D("0"), D("5"), rules.INTRA)
    assert (intra.cgst, intra.sgst, intra.amount) == (D("0.26"), D("0.26"), D("11.02"))
    # taxable 10.70 at 5 %: 0.535 -> 0.54 (even, upwards).
    assert rules.line_amounts(D("1"), D("10.70"), D("0"), D("5"), rules.INTER).igst == D("0.54")


def test_line_fractional_quantity_and_full_discount():
    line = rules.line_amounts(D("2.5"), D("3.33"), D("0"), D("0"), rules.INTRA)
    assert line.gross == D("8.32")  # 8.325 -> 8.32
    free = rules.line_amounts(D("4"), D("12.00"), D("100"), D("18"), rules.INTRA)
    assert (free.taxable, free.cgst, free.amount) == (D("0.00"), D("0.00"), D("0.00"))


def test_round_total_to_the_rupee_half_even_both_ways():
    assert rules.round_total(D("100.50"), RULE) == D("100")
    assert rules.round_total(D("101.50"), RULE) == D("102")
    assert rules.round_total(D("100.49"), RULE) == D("100")
    assert rules.round_total(D("100.51"), RULE) == D("101")


def test_round_total_refuses_an_unknown_rule():
    with pytest.raises(ValueError):
        rules.round_total(D("10.40"), "nearest_ten_rupees")


def test_invoice_totals_sum_lines_and_round_off():
    a = rules.line_amounts(D("10"), D("25.00"), D("0"), D("12"), rules.INTRA)  # 280.00
    b = rules.line_amounts(D("1"), D("20.50"), D("0"), D("0"), rules.INTRA)  # 20.50
    t = rules.invoice_totals([a, b], RULE)
    assert (t.gross, t.discount, t.taxable) == (D("270.50"), D("0.00"), D("270.50"))
    assert (t.cgst, t.sgst, t.igst, t.freight) == (D("15.00"), D("15.00"), D("0.00"), D("0.00"))
    # 300.50 -> 300 (even), round-off -0.50.
    assert (t.grand_total, t.round_off) == (D("300.00"), D("-0.50"))


def test_invoice_totals_half_rounds_up_to_the_even_rupee():
    line = rules.line_amounts(D("1"), D("101.50"), D("0"), D("0"), rules.INTER)
    t = rules.invoice_totals([line], RULE)
    assert (t.grand_total, t.round_off) == (D("102.00"), D("0.50"))


def test_invoice_totals_refuse_an_unknown_rule():
    line = rules.line_amounts(D("1"), D("1.00"), D("0"), D("0"), rules.INTER)
    with pytest.raises(ValueError):
        rules.invoice_totals([line], "nearest_ten_rupees")


def test_due_date_from_the_credit_period():
    assert rules.due_date(date(2026, 12, 1), 30) == date(2026, 12, 31)
    assert rules.due_date(date(2026, 12, 1), 0) == date(2026, 12, 1)
    assert rules.due_date(date(2026, 12, 1), None) is None


@dataclass
class Move:
    id: int
    quantity: Decimal
    historical: bool = False


def test_stock_used_since_any_later_outward_movement():
    own = Move(5, D("10"))
    assert rules.stock_used_since(own.id, [Move(3, D("-2")), own, Move(6, D("4"))]) is False
    assert rules.stock_used_since(own.id, [own, Move(7, D("-1"))]) is True
    # A historical row never counts (F-22's migrated edit history).
    assert rules.stock_used_since(own.id, [own, Move(8, D("-1"), historical=True)]) is False


# --- F-14-T3: returns, allocations, outstanding, status (task #89; decision 11) --------------------


def test_return_amounts_from_the_net_rate_and_line_gst_intra_exact_to_the_paisa():
    # 3 x 25.00 less 10 % = 67.50 taxable; GST 12 % in halves 4.05 + 4.05; 75.60 exactly (a debit note is
    # valued to the paisa, never rounded to the rupee: Product Owner decision 7900908941 on #86).
    got = rules.return_amounts(D("3"), D("25.00"), D("10"), D("12"), rules.INTRA)
    assert got == rules.ReturnAmounts(
        rate=D("22.50"), taxable=D("67.50"), cgst=D("4.05"), sgst=D("4.05"), igst=D("0.00"),
        round_off=D("0.00"), total=D("75.60"),
    )  # fmt: skip


def test_return_amounts_inter_are_not_rounded_to_the_rupee():
    # 1 x 10.00, IGST 5 % = 10.50 and IGST 15 % = 11.50: kept to the paisa, no round-off.
    down = rules.return_amounts(D("1"), D("10.00"), D("0"), D("5"), rules.INTER)
    assert (down.igst, down.cgst, down.total, down.round_off) == (D("0.50"), D("0.00"), D("10.50"), D("0.00"))
    up = rules.return_amounts(D("1"), D("10.00"), D("0"), D("15"), rules.INTER)
    assert (up.total, up.round_off) == (D("11.50"), D("0.00"))


def test_return_amounts_paise_half_even_and_unknown_mode():
    # 0.5 x 4.45 = 2.225 -> 2.22 (half to even), 0 % GST.
    got = rules.return_amounts(D("0.5"), D("4.45"), D("0"), D("0"), rules.INTER)
    assert got.taxable == D("2.22") and got.total == D("2.22")
    with pytest.raises(ValueError):
        rules.return_amounts(D("1"), D("1"), D("0"), D("0"), "outside")


def test_outstanding_is_total_less_allocations_less_applied_returns():
    assert rules.outstanding(D("280.00"), D("100.00"), D("28.00")) == D("152.00")
    assert rules.outstanding(D("280.00"), D("280.00"), D("0")) == D("0.00")


def test_applied_credit_up_to_the_outstanding_rest_on_account():
    assert rules.applied_credit(D("28.00"), D("152.00")) == D("28.00")
    assert rules.applied_credit(D("28.00"), D("10.00")) == D("10.00")
    assert rules.applied_credit(D("28.00"), D("0.00")) == D("0.00")


def test_allocate_check_accepts_part_and_full_within_the_payment():
    owed = {1: D("280.00"), 2: D("100.00")}
    assert rules.allocate_check(D("400.00"), [(1, D("280.00")), (2, D("50.00"))], owed) is None
    assert rules.allocate_check(D("380.00"), [(1, D("280.00")), (2, D("100.00"))], owed) is None
    assert rules.allocate_check(D("10.00"), [], owed) is None


def test_allocate_check_refusals_name_the_allocation():
    owed = {1: D("280.00"), 2: D("100.00")}
    assert rules.allocate_check(D("500.00"), [(1, D("10.00")), (2, D("100.01"))], owed) == (
        "allocation_exceeds_outstanding", 1,
    )  # fmt: skip
    assert rules.allocate_check(D("300.00"), [(1, D("280.00")), (2, D("20.01"))], owed) == (
        "allocation_exceeds_payment", None,
    )  # fmt: skip
    assert rules.allocate_check(D("300.00"), [(1, D("0"))], owed) == ("invalid_value", 0)
    assert rules.allocate_check(D("300.00"), [(1, D("1")), (1, D("1"))], owed) == ("invalid_value", 1)
    assert rules.allocate_check(D("300.00"), [(3, D("1"))], owed) == ("invalid_value", 0)


def test_invoice_status_on_read():
    today = date(2026, 12, 20)
    due = date(2026, 12, 19)
    assert rules.invoice_status(rules.CANCELLED, D("280"), D("280"), due, today) == rules.CANCELLED
    assert rules.invoice_status(rules.SAVED, D("280"), D("0"), due, today) == rules.PAID
    assert rules.invoice_status(rules.SAVED, D("280"), D("10"), due, today) == rules.OVERDUE
    assert rules.invoice_status(rules.SAVED, D("280"), D("10"), today, today) == rules.PART_PAID
    assert rules.invoice_status(rules.SAVED, D("280"), D("280"), today, today) == rules.DUE
    # No credit period: never overdue (decision 15).
    assert rules.invoice_status(rules.SAVED, D("280"), D("280"), None, today) == rules.DUE


# --- F-14-V R2/R4: returned free units at average cost (Product Owner decision 7892553583 on #86),
# every return exact to the paisa (Product Owner decision 7900908941 on #86) -----------------------------


def _left(quantity: str, taxable: str, cgst: str, sgst: str, igst: str) -> "rules.ReturnLeft":
    return rules.ReturnLeft(
        quantity=D(quantity), taxable=D(taxable), cgst=D(cgst), sgst=D(sgst), igst=D(igst)
    )


def test_returned_free_units_are_valued_at_the_lines_average_cost():
    # 10 bought + 10 free at 10.00, GST 12 % inside the state: the line costs 100.00 + 6.00 + 6.00 = 112.00.
    whole = _left("20", "100.00", "6.00", "6.00", "0.00")
    every = rules.return_amounts(
        D("20"), D("10.00"), D("0"), D("12"), rules.INTRA, bought=D("10"), free=D("10"), left=whole
    )
    assert every == rules.ReturnAmounts(
        rate=D("5.00"), taxable=D("100.00"), cgst=D("6.00"), sgst=D("6.00"), igst=D("0.00"),
        round_off=D("0.00"), total=D("112.00"),
    )  # fmt: skip
    half = rules.return_amounts(
        D("10"), D("10.00"), D("0"), D("12"), rules.INTRA, bought=D("10"), free=D("10"), left=whole
    )
    assert (half.rate, half.taxable, half.cgst, half.sgst, half.round_off, half.total) == (
        D("5.00"), D("50.00"), D("3.00"), D("3.00"), D("0.00"), D("56.00"),
    )  # fmt: skip


def test_a_line_with_no_free_quantity_is_valued_at_its_net_rate():
    before = rules.return_amounts(D("3"), D("25.00"), D("10"), D("12"), rules.INTRA)
    left = _left("10", "225.00", "13.50", "13.50", "0.00")
    now = rules.return_amounts(
        D("3"), D("25.00"), D("10"), D("12"), rules.INTRA, bought=D("10"), free=D("0"), left=left
    )
    assert now == before
    assert now.total == D("75.60") and now.rate == D("22.50") and now.round_off == D("0.00")


def test_the_last_return_of_a_no_free_line_is_exact_to_the_paisa():
    # 3 at 10.00, GST 12 %: the line is 30.00 + 1.80 + 1.80 = 33.60; one at a time 11.20 + 11.20 + 11.20.
    args = (D("10.00"), D("0"), D("12"), rules.INTRA)
    got = [
        rules.return_amounts(D("1"), *args, bought=D("3"), left=_left(q, t, g, g, "0"))
        for q, t, g in (("3", "30.00", "1.80"), ("2", "20.00", "1.20"), ("1", "10.00", "0.60"))
    ]
    assert [r.total for r in got] == [D("11.20")] * 3
    assert all(r.round_off == D("0.00") for r in got)
    assert sum((r.total for r in got), D(0)) == D("33.60")


def test_partial_returns_never_credit_more_than_the_line_the_last_takes_the_remainder():
    # 2 bought + 1 free at 10.00, no GST: the line costs 20.00; one unit is 6.67 (6.666... to the paisa).
    args = (D("10.00"), D("0"), D("0"), rules.INTER)
    one = rules.return_amounts(
        D("1"), *args, bought=D("2"), free=D("1"), left=_left("3", "20.00", "0", "0", "0")
    )
    two = rules.return_amounts(
        D("1"), *args, bought=D("2"), free=D("1"), left=_left("2", "13.33", "0", "0", "0")
    )
    last = rules.return_amounts(
        D("1"), *args, bought=D("2"), free=D("1"), left=_left("1", "6.66", "0", "0", "0")
    )
    assert [r.taxable for r in (one, two, last)] == [D("6.67"), D("6.67"), D("6.66")]
    assert [r.total for r in (one, two, last)] == [D("6.67"), D("6.67"), D("6.66")]
    assert sum(r.total for r in (one, two, last)) == D("20.00")
    assert all(r.round_off == D("0.00") for r in (one, two, last))


def test_partial_returns_that_fall_short_are_made_up_by_the_last():
    # 1 bought + 2 free at 10.00, no GST: 10.00 for the line; 3.33 a unit, the last unit the 3.34 left.
    args = (D("10.00"), D("0"), D("0"), rules.INTER)
    last = rules.return_amounts(
        D("1"), *args, bought=D("1"), free=D("2"), left=_left("1", "3.34", "0", "0", "0")
    )
    assert (last.taxable, last.total, last.round_off) == (D("3.34"), D("3.34"), D("0.00"))


def test_a_return_is_capped_at_what_is_left_of_the_line():
    # Not the last unit, but its share (6.67) is more than the value left (6.66): capped.
    got = rules.return_amounts(
        D("1"), D("10.00"), D("0"), D("12"), rules.INTRA, bought=D("2"), free=D("1"),
        left=_left("2", "6.66", "0.40", "0.40", "0.00"),
    )  # fmt: skip
    assert (got.taxable, got.cgst, got.sgst, got.total, got.round_off) == (
        D("6.66"), D("0.40"), D("0.40"), D("7.46"), D("0.00"),
    )  # fmt: skip
