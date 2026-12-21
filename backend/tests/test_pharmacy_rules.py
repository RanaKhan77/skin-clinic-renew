"""Pharmacy stock rules without a database (F-14-T1; PRD #86 req. 1, 3; REQ-PHA-008, BR-PHA-039,
BR-PHA-040, BR-PHA-068, D-17; tech spec #86 §Testing T1; inv#9).

``quantity_from`` (a batch's quantity from its movements, historical ones excluded), ``is_expired`` and
``near_expiry`` (the boundaries: expiry today, yesterday, today + alert days), ``sale_order`` (earliest
expiry first) and the sign each movement kind may carry. All values are invented.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.modules.pharmacy import rules

TODAY = date(2026, 12, 20)


@dataclass
class Move:
    quantity: Decimal
    historical: bool = False


@dataclass
class Batch:
    id: int
    expiry: date


def test_quantity_from_sums_the_signed_movements():
    moves = [Move(Decimal("10")), Move(Decimal("5.5")), Move(Decimal("-3.25")), Move(Decimal("-2"))]
    assert rules.quantity_from(moves) == Decimal("10.25")


def test_quantity_from_excludes_historical_movements():
    moves = [Move(Decimal("10")), Move(Decimal("40"), historical=True), Move(Decimal("-4"))]
    assert rules.quantity_from(moves) == Decimal("6")


def test_quantity_from_of_no_movements_is_zero():
    assert rules.quantity_from([]) == Decimal(0)


def test_a_batch_expiring_today_is_not_expired_and_one_that_expired_yesterday_is():
    assert rules.is_expired(TODAY, TODAY) is False
    assert rules.is_expired(TODAY - timedelta(days=1), TODAY) is True
    assert rules.is_expired(TODAY + timedelta(days=1), TODAY) is False


@pytest.mark.parametrize(
    ("offset", "near"),
    [
        (-1, False),  # expired: not "near" expiry, expired
        (0, True),  # expires today
        (1, True),
        (30, True),  # today + alert days: within
        (31, False),  # one day beyond the window
    ],
)
def test_near_expiry_boundaries(offset, near):
    assert rules.near_expiry(TODAY + timedelta(days=offset), TODAY, 30) is near


def test_near_expiry_follows_the_alert_days_given():
    expiry = TODAY + timedelta(days=60)
    assert rules.near_expiry(expiry, TODAY, 90) is True
    assert rules.near_expiry(expiry, TODAY, 59) is False


def test_sale_order_is_earliest_expiry_first_then_the_oldest_batch():
    late = Batch(1, TODAY + timedelta(days=200))
    early_b = Batch(7, TODAY + timedelta(days=10))
    early_a = Batch(3, TODAY + timedelta(days=10))
    middle = Batch(2, TODAY + timedelta(days=50))
    assert [b.id for b in rules.sale_order([late, early_b, middle, early_a])] == [3, 7, 2, 1]


def test_sale_order_of_nothing_is_empty():
    assert rules.sale_order([]) == []


@pytest.mark.parametrize(
    ("kind", "quantity", "allowed"),
    [
        ("purchase", Decimal("5"), True),
        ("purchase", Decimal("-5"), False),
        ("purchase_cancel", Decimal("-5"), True),
        ("purchase_return", Decimal("5"), False),
        ("adjustment", Decimal("5"), True),
        ("adjustment", Decimal("-5"), True),
        ("adjustment", Decimal("0"), False),
        ("sale", Decimal("-1"), True),
        ("sale", Decimal("1"), False),
        ("sale_return", Decimal("1"), True),
        ("opening", Decimal("3"), True),
        ("transfer", Decimal("3"), False),
    ],
)
def test_each_movement_kind_carries_its_sign_and_never_zero(kind, quantity, allowed):
    assert rules.sign_allowed(kind, quantity) is allowed


def test_every_movement_kind_with_a_source_column_is_a_declared_kind():
    for kinds in rules.SOURCE_COLUMNS.values():
        assert set(kinds) <= set(rules.MOVEMENT_KINDS)
    assert set(rules.KIND_SIGNS) == set(rules.MOVEMENT_KINDS)
