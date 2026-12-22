"""The money rules of billing, without a database (F-11-T1; task #96 AC2; Master PRD F-11-T01, F-11-T02;
AC-BIL-01; BR-BIL-043 to 045, BR-BIL-063 to 065; D-19; tech spec #95 §Architecture, GST and rounding,
Discounts, Testing T1; inv#9, inv#10).

Adversarial: each rule is tried at its edges (odd paise, an exact half, a discount above the gross, an
unknown rule or window). Every amount is invented.
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.core.errors import AppError
from app.modules.billing import rules

D = Decimal
RULE = "nearest_rupee_half_even"
GST18 = rules.Tax(cgst_pct=D("9"), sgst_pct=D("9"))
DAY = date(2026, 12, 21)


def _code(exc: pytest.ExceptionInfo[AppError]) -> tuple[int, str]:
    return exc.value.status_code, exc.value.code


# --- paise and money_text --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [("2500.505", "2500.50"), ("2500.515", "2500.52"), ("0.005", "0.00"), ("0.015", "0.02"), ("7", "7.00")],
)
def test_paise_rounds_to_the_paisa_half_to_even(value, expected):
    assert rules.paise(D(value)) == D(expected)
    assert str(rules.paise(D(value))) == expected


def test_money_text_is_a_two_place_decimal_string_never_an_exponent_or_float():
    assert rules.money_text(D("2500.5")) == "2500.50"
    assert rules.money_text(D("1E+3")) == "1000.00"
    assert rules.money_text(D("0")) == "0.00"
    assert rules.money_text(D("-0.50")) == "-0.50"
    assert rules.money_text(None) is None


# --- line_amounts ------------------------------------------------------------------------------------


def test_exclusive_and_inclusive_entry_of_one_price_store_the_same_taxable_and_tax():
    exclusive = rules.line_amounts(D("1000.00"), D("1"), "exclusive", GST18)
    inclusive = rules.line_amounts(D("1180.00"), D("1"), "inclusive", GST18)
    for line in (exclusive, inclusive):
        assert (line.taxable, line.cgst, line.sgst, line.amount) == (D("1000.00"), D("90.00"), D("90.00"),
                                                                    D("1180.00"))  # fmt: skip
        assert (line.igst, line.cess) == (D("0.00"), D("0.00"))
    assert exclusive.gross == D("1000.00") and inclusive.gross == D("1180.00")


def test_inclusive_line_amount_equals_the_inclusive_price_exactly_for_odd_paise():
    line = rules.line_amounts(D("1000.01"), D("1"), "inclusive", GST18)
    assert line.taxable == D("847.47")
    assert line.cgst + line.sgst == line.amount - line.taxable == D("152.54")
    assert line.amount == D("1000.01")


@pytest.mark.parametrize("rate", ["100.01", "333.33", "0.01", "999.99", "1234.57"])
@pytest.mark.parametrize("mode", ["exclusive", "inclusive"])
def test_cgst_plus_sgst_equals_the_line_tax_and_the_amount_adds_up(rate, mode):
    line = rules.line_amounts(D(rate), D("3"), mode, GST18)
    assert line.amount == line.taxable + line.cgst + line.sgst + line.igst + line.cess
    assert line.cgst + line.sgst == line.amount - line.taxable
    for value in (line.gross, line.discount, line.taxable, line.cgst, line.sgst, line.amount):
        assert value == value.quantize(D("0.01")), value


def test_the_masters_two_percentages_are_used_and_never_a_halving():
    uneven = rules.Tax(cgst_pct=D("2.5"), sgst_pct=D("3.5"))
    line = rules.line_amounts(D("1000.00"), D("1"), "exclusive", uneven)
    assert (line.cgst, line.sgst, line.amount) == (D("25.00"), D("35.00"), D("1060.00"))
    only_cgst = rules.Tax(cgst_pct=D("5"), sgst_pct=D("0"))
    line = rules.line_amounts(D("200.00"), D("1"), "exclusive", only_cgst)
    assert (line.cgst, line.sgst) == (D("10.00"), D("0.00"))


def test_a_zero_rated_line_has_no_tax():
    for mode in ("exclusive", "inclusive"):
        line = rules.line_amounts(D("750.00"), D("2"), mode, rules.Tax())
        assert (line.taxable, line.cgst, line.sgst, line.amount) == (D("1500.00"), D("0.00"), D("0.00"),
                                                                    D("1500.00"))  # fmt: skip


def test_cess_and_igst_come_from_the_line_percentages():
    tax = rules.Tax(cgst_pct=D("9"), sgst_pct=D("9"), cess_pct=D("1"))
    line = rules.line_amounts(D("1000.00"), D("1"), "exclusive", tax)
    assert (line.cess, line.amount) == (D("10.00"), D("1190.00"))
    inclusive = rules.line_amounts(D("1190.00"), D("1"), "inclusive", tax)
    assert (inclusive.taxable, inclusive.cgst, inclusive.sgst, inclusive.cess) == (
        D("1000.00"), D("90.00"), D("90.00"), D("10.00"))  # fmt: skip


def test_discount_percent_and_amount():
    by_pct = rules.line_amounts(D("1500.00"), D("2"), "exclusive", GST18, discount_pct=D("10"))
    assert (by_pct.gross, by_pct.discount, by_pct.taxable) == (D("3000.00"), D("300.00"), D("2700.00"))
    assert by_pct.amount == D("3186.00")
    by_amount = rules.line_amounts(D("1500.00"), D("2"), "exclusive", GST18, discount_amount=D("250.50"))
    assert (by_amount.discount, by_amount.taxable) == (D("250.50"), D("2749.50"))
    odd = rules.line_amounts(D("333.33"), D("1"), "exclusive", rules.Tax(), discount_pct=D("12.5"))
    assert odd.discount == D("41.67")  # 41.66625 to the paisa
    whole = rules.line_amounts(D("400.00"), D("1"), "inclusive", GST18, discount_pct=D("100"))
    assert (whole.discount, whole.taxable, whole.amount) == (D("400.00"), D("0.00"), D("0.00"))


def test_a_discount_above_the_gross_is_refused():
    with pytest.raises(AppError) as exc:
        rules.line_amounts(D("100.00"), D("1"), "exclusive", GST18, discount_amount=D("100.01"))
    assert _code(exc) == (422, "invalid_value")
    with pytest.raises(AppError) as exc:
        rules.line_amounts(D("100.00"), D("1"), "exclusive", GST18, discount_pct=D("100.001"))
    assert _code(exc) == (422, "invalid_value")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"rate": D("-1"), "quantity": D("1")},
        {"rate": D("10"), "quantity": D("0")},
        {"rate": D("10"), "quantity": D("-2")},
        {"rate": D("10"), "quantity": D("1"), "discount_amount": D("-1")},
        {"rate": D("10"), "quantity": D("1"), "discount_pct": D("-1")},
        {"rate": D("10"), "quantity": D("1"), "discount_pct": D("5"), "discount_amount": D("1")},
    ],
)
def test_negative_or_double_values_are_refused(kwargs):
    with pytest.raises(AppError) as exc:
        rules.line_amounts(entry_mode="exclusive", tax=GST18, **kwargs)
    assert _code(exc) == (422, "invalid_value")


def test_an_unknown_entry_mode_is_refused():
    with pytest.raises(AppError) as exc:
        rules.line_amounts(D("10"), D("1"), "gross", GST18)
    assert _code(exc) == (422, "invalid_value")


# --- round_total and bill_totals (AC-BIL-01) -------------------------------------------------------


@pytest.mark.parametrize(
    ("net", "total"),
    [
        ("2500.50", "2500.00"),
        ("2501.50", "2502.00"),
        ("2500.49", "2500.00"),
        ("2500.51", "2501.00"),
        ("0.50", "0.00"),
        ("1.50", "2.00"),
        ("2500.00", "2500.00"),
    ],
)
def test_round_total_to_the_nearest_rupee_half_to_even(net, total):
    assert rules.round_total(D(net), RULE) == D(total)


def test_an_unknown_rounding_rule_is_refused_never_guessed():
    with pytest.raises(ValueError):
        rules.round_total(D("2500.50"), "nearest_rupee_half_up")


def test_bill_totals_with_the_round_off_line_ac_bil_01():
    half = rules.line_amounts(D("2500.50"), D("1"), "exclusive", rules.Tax())
    totals = rules.bill_totals([half], RULE)
    assert (totals.net, totals.total, totals.round_off) == (D("2500.50"), D("2500.00"), D("-0.50"))
    odd = rules.line_amounts(D("2501.50"), D("1"), "exclusive", rules.Tax())
    totals = rules.bill_totals([odd], RULE)
    assert (totals.net, totals.total, totals.round_off) == (D("2501.50"), D("2502.00"), D("0.50"))


def test_bill_totals_sum_the_lines():
    a = rules.line_amounts(D("1000.00"), D("1"), "exclusive", GST18, discount_pct=D("10"))
    b = rules.line_amounts(D("300.00"), D("1"), "exclusive", rules.Tax())
    totals = rules.bill_totals([a, b], RULE)
    assert totals.gross == D("1300.00") and totals.discount == D("100.00")
    assert totals.taxable == D("1200.00") and (totals.cgst, totals.sgst) == (D("81.00"), D("81.00"))
    assert totals.net == D("1362.00") == a.amount + b.amount
    assert totals.total == totals.net + totals.round_off == D("1362.00")
    empty = rules.bill_totals([], RULE)
    assert (empty.net, empty.total, empty.round_off) == (D("0.00"), D("0.00"), D("0.00"))
    with pytest.raises(ValueError):
        rules.bill_totals([a], "unknown")


# --- discount_check ----------------------------------------------------------------------------------


def test_a_discount_above_the_limit_is_refused_naming_the_limit():
    with pytest.raises(AppError) as exc:
        rules.discount_check(D("1000.00"), D("100.01"), D("10.000"))
    assert _code(exc) == (422, "discount_over_limit")
    assert exc.value.message == "Your discount limit is 10%."
    rules.discount_check(D("1000.00"), D("100.00"), D("10"))  # exactly the limit
    with pytest.raises(AppError) as exc:
        rules.discount_check(D("1000.00"), D("130.00"), D("12.5"))
    assert exc.value.message == "Your discount limit is 12.5%."


def test_no_limit_means_zero():
    rules.discount_check(D("1000.00"), D("0"), None)
    with pytest.raises(AppError) as exc:
        rules.discount_check(D("1000.00"), D("0.01"), None)
    assert _code(exc) == (422, "discount_over_limit")
    assert exc.value.message == "Your discount limit is 0%."


def test_a_corporate_discount_at_its_master_percent_is_allowed_whatever_the_limit():
    rules.discount_check(D("1000.00"), D("150.00"), D("0"), corporate_pct=D("15"))
    rules.discount_check(D("333.33"), D("50.00"), None, corporate_pct=D("15"))  # 49.9995 to the paisa
    with pytest.raises(AppError) as exc:
        rules.discount_check(D("1000.00"), D("150.01"), D("0"), corporate_pct=D("15"))
    assert _code(exc) == (422, "discount_over_limit")


def test_a_zero_gross_line_with_no_discount_passes():
    rules.discount_check(D("0"), D("0"), D("0"))


# --- status_of ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("total", "allocated", "refunded", "cancelled", "status"),
    [
        ("2500.00", "0", "0", False, "unpaid"),
        ("2500.00", "1000.00", "0", False, "part_paid"),
        ("2500.00", "2500.00", "0", False, "paid"),
        ("2500.00", "2500.00", "500.00", False, "part_paid"),
        ("2500.00", "2500.00", "2500.00", False, "unpaid"),
        ("2500.00", "1000.00", "0", True, "cancelled"),
        ("2500.00", "0", "0", True, "cancelled"),
        ("0.00", "0", "0", False, "paid"),
    ],
)
def test_status_of(total, allocated, refunded, cancelled, status):
    assert rules.status_of(D(total), D(allocated), D(refunded), cancelled) == status


# --- allocation_check ---------------------------------------------------------------------------------


def test_allocation_leaves_the_rest_on_account():
    balances = {1: D("1000.00"), 2: D("1500.00")}
    rest = rules.allocation_check(D("3000.00"), balances, [(1, D("1000.00")), (2, D("500.00"))])
    assert rest == D("1500.00")
    assert rules.allocation_check(D("500.00"), {}, []) == D("500.00")


def test_an_allocation_over_the_bills_balance_is_refused():
    with pytest.raises(AppError) as exc:
        rules.allocation_check(D("3000.00"), {1: D("1000.00")}, [(1, D("1000.01"))])
    assert _code(exc) == (409, "allocation_over_balance")
    with pytest.raises(AppError) as exc:  # two parts to one bill count together
        rules.allocation_check(D("3000.00"), {1: D("1000.00")}, [(1, D("600.00")), (1, D("400.01"))])
    assert _code(exc) == (409, "allocation_over_balance")


def test_allocations_over_the_payment_are_refused():
    with pytest.raises(AppError) as exc:
        rules.allocation_check(D("1000.00"), {1: D("800.00"), 2: D("800.00")}, [(1, D("800.00")),
                                                                               (2, D("200.01"))])  # fmt: skip
    assert _code(exc) == (409, "allocation_over_payment")


def test_an_allocation_must_be_positive_name_a_known_bill_and_stay_within_the_cap():
    for amount in (D("0"), D("-1.00")):
        with pytest.raises(AppError) as exc:
            rules.allocation_check(D("100.00"), {1: D("100.00")}, [(1, amount)])
        assert _code(exc) == (422, "invalid_value")
    with pytest.raises(AppError) as exc:
        rules.allocation_check(D("100.00"), {1: D("100.00")}, [(2, D("1.00"))])
    assert exc.value.status_code == 404
    many = {i: D("1.00") for i in range(rules.MAX_ALLOCATIONS + 1)}
    with pytest.raises(AppError) as exc:
        rules.allocation_check(D("1000.00"), many, [(i, D("1.00")) for i in many])
    assert _code(exc) == (422, "too_many")


# --- refund_check -------------------------------------------------------------------------------------


def test_a_refund_up_to_what_was_received_is_allowed():
    rules.refund_check(D("2500.00"), D("500.00"), D("2000.00"), DAY, DAY, None)


def test_a_refund_over_what_was_received_is_refused():
    with pytest.raises(AppError) as exc:
        rules.refund_check(D("2500.00"), D("500.00"), D("2000.01"), DAY, DAY, None)
    assert _code(exc) == (409, "refund_over_received")


def test_a_refund_outside_the_limit_days_is_refused_and_an_empty_limit_has_none():
    rules.refund_check(D("100.00"), D("0"), D("100.00"), DAY, DAY + timedelta(days=30), 30)
    with pytest.raises(AppError) as exc:
        rules.refund_check(D("100.00"), D("0"), D("100.00"), DAY, DAY + timedelta(days=31), 30)
    assert _code(exc) == (409, "refund_window_passed")
    rules.refund_check(D("100.00"), D("0"), D("100.00"), DAY, DAY + timedelta(days=3650), None)


def test_a_refund_must_be_positive():
    for amount in (D("0"), D("-5.00")):
        with pytest.raises(AppError) as exc:
            rules.refund_check(D("100.00"), D("0"), amount, DAY, DAY, None)
        assert _code(exc) == (422, "invalid_value")


# --- cancel_check and edit_check --------------------------------------------------------------------


def test_cancel_on_the_same_day_with_nothing_received():
    rules.cancel_check("same_day", DAY, DAY, D("0"))


def test_cancel_on_the_next_day_is_refused():
    with pytest.raises(AppError) as exc:
        rules.cancel_check("same_day", DAY, DAY + timedelta(days=1), D("0"))
    assert _code(exc) == (409, "cancel_window_passed")


def test_cancel_with_money_received_is_refused():
    with pytest.raises(AppError) as exc:
        rules.cancel_check("same_day", DAY, DAY, D("0.01"))
    assert _code(exc) == (409, "bill_has_payments")


def test_an_unknown_cancel_window_raises_never_guessed():
    with pytest.raises(ValueError):
        rules.cancel_check("same_week", DAY, DAY, D("0"))


def test_edit_only_while_nothing_is_allocated():
    rules.edit_check(D("0"))
    with pytest.raises(AppError) as exc:
        rules.edit_check(D("0.01"))
    assert _code(exc) == (409, "bill_not_editable")


# --- expected_cash ----------------------------------------------------------------------------------


def test_expected_cash():
    assert rules.expected_cash(D("2000.00"), D("5500.00"), D("500.00"), D("300.50")) == D("6699.50")
    assert rules.expected_cash(D("0"), D("0"), D("0"), D("0")) == D("0.00")


# --- amount_in_words (Indian numbering) --------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "words"),
    [
        ("0", "Rupees Zero Only"),
        ("1", "Rupees One Only"),
        ("15", "Rupees Fifteen Only"),
        ("100", "Rupees One Hundred Only"),
        ("1000", "Rupees One Thousand Only"),
        ("2500", "Rupees Two Thousand Five Hundred Only"),
        ("100000", "Rupees One Lakh Only"),
        ("1000000", "Rupees Ten Lakh Only"),
        ("10000000", "Rupees One Crore Only"),
        (
            "123456789.50",
            "Rupees Twelve Crore Thirty Four Lakh Fifty Six Thousand Seven Hundred Eighty Nine and Fifty "
            "Paise Only",
        ),
        ("2500.05", "Rupees Two Thousand Five Hundred and Five Paise Only"),
        ("0.50", "Rupees Zero and Fifty Paise Only"),
        ("9999999999.99", "Rupees Nine Hundred Ninety Nine Crore Ninety Nine Lakh Ninety Nine Thousand Nine "
                          "Hundred Ninety Nine and Ninety Nine Paise Only"),
    ],
)  # fmt: skip
def test_amount_in_words_in_indian_numbering(amount, words):
    assert rules.amount_in_words(D(amount)) == words


def test_amount_in_words_refuses_a_negative_amount():
    with pytest.raises(ValueError):
        rules.amount_in_words(D("-1"))


def test_the_technical_caps():
    assert (rules.MAX_LINES, rules.MAX_MODES, rules.MAX_ALLOCATIONS, rules.REASON_MAX) == (100, 6, 50, 500)


def test_a_percent_discount_at_exactly_the_limit_passes_after_rounding_to_the_paisa():
    """Review F1: the limit is compared with the discount rounded as line_amounts rounds it."""
    line = rules.line_amounts(D("335.00"), D("1"), "exclusive", rules.Tax(), discount_pct=D("12.5"))
    assert line.discount == D("41.88")  # 41.875 half to even
    rules.discount_check(line.gross, line.discount, D("12.5"))
    with pytest.raises(AppError) as exc:
        rules.discount_check(D("335.00"), D("41.89"), D("12.5"))
    assert _code(exc) == (422, "discount_over_limit")
    small = rules.line_amounts(D("1.35"), D("1"), "exclusive", rules.Tax(), discount_pct=D("12.5"))
    assert small.discount == D("0.17")
    rules.discount_check(small.gross, small.discount, D("12.5"))
