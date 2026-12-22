"""Expenses, the day's figures, close and reopen, the day lock across the money writes and the day close print
(F-11-T6; task #101; Master PRD F-11-T05, F-11-T06 part; PRD #95 req. 17, 18; REQ-BIL-006; PO decision 6;
Open architecture decisions 11, 15, 17; tech spec #95 §Architecture, Day close and the day lock, §Contracts,
§Testing T6).

AC1 expenses added, edited and removed (deactivated), the figures by mode and head, the expected cash with an
entered and a carried opening cash, a zero day, the reason for a difference, one close per day and days closed
in order; AC2 a closed day refuses every money write dated to it, and with two real sessions a money write and
a close either count the money or refuse it, and two closes make one; AC3 the reopen, its history and its
refusals; AC4 the print data of a close and of a reopened close from stored values. Every name, number and
amount is invented (inv#8).
"""

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from app.modules.auth.models import IdempotencyRequest
from app.modules.billing import access, dayclose, daylock, payments
from app.modules.billing.models import Bill, DayClose, DocumentPrint, Expense, Payment
from app.modules.masters.models.billing import ExpenseHead
from app.modules.patients.service import branch_zone
from tests.appointments_support import error, ok
from tests.billing_factory import (
    BillingScene,
    make_bill,
    make_expense,
    make_payment,
    make_refund,
    make_scene,
)
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session
from tests.test_billing_interleaved import PATIENT_HELD, REASON, Desk, interleave
from tests.test_billing_interleaved import desk as billing_desk  # noqa: F401

D = Decimal
API = "/api/v1/billing"
EXPENSES = f"{API}/expenses"
DAY = f"{API}/day-close"
PRINTS = f"{API}/prints"
SECRET = "Invented Brolvane till note 4471"  # free text: masked in the audit, never in a stored answer
_SEEDS = iter(range(710, 790))  # one seed per invented user, so their mobiles differ


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class T:
    """The billing scene with the routes and an administrator signed in."""

    client: Any
    scene: BillingScene
    admin: dict[str, str]

    @property
    def db(self) -> Session:
        return self.scene.db

    @property
    def today(self) -> date:
        return self.scene.today()

    @property
    def yesterday(self) -> date:
        return self.today - timedelta(days=1)

    def post(self, url: str, body: dict[str, Any], headers=None, idem=None) -> Any:
        return self.client.post(url, json=body, headers={**(headers or self.admin), **(idem or key())})

    def spend(self, amount: Any = "50.00", headers=None, idem=None, **over: Any) -> Any:
        body = {
            "expense_head_id": self.scene.expense_head.id,
            "amount": amount,
            "payment_mode_id": self.scene.cash.id,
            **over,
        }
        return self.post(EXPENSES, body, headers, idem)

    def edit(self, expense_id: int, headers=None, **body: Any) -> Any:
        return self.client.put(
            f"{EXPENSES}/{expense_id}", json=body, headers={**(headers or self.admin), **key()}
        )

    def remove(self, expense_id: int, headers=None, **body: Any) -> Any:
        return self.post(f"{EXPENSES}/{expense_id}/deactivate", body, headers)

    def day(self, on: date | None = None, headers=None) -> dict[str, Any]:
        params = {"date": on.isoformat()} if on else {}
        return ok(self.client.get(DAY, params=params, headers=headers or self.admin))

    def close(
        self,
        counted: Any,
        opening: Any = "0.00",
        *,
        on: date | None = None,
        headers=None,
        idem=None,
        **m: Any,
    ) -> Any:
        body = {"date": (on or self.today).isoformat(), "counted_cash": counted, **m}
        if opening is not None:
            body["opening_cash"] = opening
        return self.post(DAY, body, headers, idem)

    def reopen(self, close_id: int, headers=None, **body: Any) -> Any:
        return self.post(f"{DAY}/{close_id}/reopen", body, headers)

    def user(self, *roles: str) -> dict[str, str]:
        name = f"inv.{uuid.uuid4().hex[:10]}"
        world = self.scene.world
        Synthetic(self.db, seed=next(_SEEDS)).user(
            world.organisation,
            name,
            PASSWORD,
            roles=[world.roles[r] for r in roles],
            branches=[self.scene.branch],
        )
        return sign_in(self.client, name)

    def elsewhere(self) -> dict[str, str]:
        return {**self.admin, "X-Branch-Id": str(self.scene.other_branch.id)}

    def expense_on(self, day: date, amount: str = "40.00") -> Expense:
        row = make_expense(self.scene, D(amount))
        row.spent_on = day
        self.db.flush()
        return row


@pytest.fixture
def t(client, db, world) -> T:
    return T(client, make_scene(db, world), sign_in(client, world.users["admin"].username))


def _modes(rows: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(row["mode"], row["amount"]) for row in rows]


# --- AC1: expenses ------------------------------------------------------------------------------------


def test_an_expense_is_added_today_edited_and_removed_but_never_deleted(t):
    made = ok(t.spend("50.10", note=SECRET), 201)
    assert (made["amount"], made["spent_on"], made["is_active"]) == ("50.10", t.today.isoformat(), True)
    edited = ok(t.edit(made["id"], version=made["version"], amount="75.25", payment_mode_id=t.scene.card.id))
    assert (edited["amount"], edited["payment_mode_id"]) == ("75.25", t.scene.card.id)
    assert edited["version"] > made["version"]
    row = t.db.get(Expense, made["id"])
    assert (row.amount, row.note, row.expense_head_id) == (D("75.25"), SECRET, t.scene.expense_head.id)
    listed = t.day()["expense_rows"]
    assert [(r["id"], r["amount"], r["expense_head"], r["note"]) for r in listed] == [
        (made["id"], "75.25", "Invented Tea", SECRET)
    ]
    error(t.remove(made["id"], version=edited["version"]), 422, "required")
    error(t.remove(made["id"], version=edited["version"], reason="  "), 422, "required")
    gone = ok(t.remove(made["id"], version=edited["version"], reason="Invented wrong head"))
    assert gone["is_active"] is False
    t.db.expire_all()
    row = t.db.get(Expense, made["id"])
    assert (row.is_active, row.deactivate_reason, row.amount) == (False, "Invented wrong head", D("75.25"))
    view = t.day()
    assert (view["expenses"], view["expense_rows"], view["transactions"]) == ("0.00", [], [])
    error(t.edit(made["id"], version=gone["version"], amount="1.00"), 404, "not_found")
    error(t.remove(made["id"], version=gone["version"], reason="Invented"), 404, "not_found")
    # No route deletes one.
    assert t.client.delete(f"{EXPENSES}/{made['id']}", headers=t.admin).status_code == 405


def test_an_expense_needs_a_head_a_mode_and_an_exact_positive_amount(t):
    for over, field in (
        ({"expense_head_id": None}, "expense_head_id"),
        ({"payment_mode_id": None}, "payment_mode_id"),
        ({"amount": None}, "amount"),
    ):
        assert error(t.spend(**{"amount": "50.00", **over}), 422, "required")["field"] == field
    for amount in ("0.00", 50.5, 50, "1.234", "-5.00", "1e3"):
        assert error(t.spend(amount), 422, "invalid_value")["field"] == "amount"
    retired = ExpenseHead(organisation_id=t.scene.org, name="Invented Retired", is_active=False)
    t.db.add(retired)
    t.db.flush()
    for head in (retired.id, 999_999_999):
        assert error(t.spend(expense_head_id=head), 422, "invalid_value")["field"] == "expense_head_id"
    assert error(t.spend(payment_mode_id=999_999_999), 422, "invalid_value")["field"] == "payment_mode_id"
    assert t.spend(spent_on="2026-01-01").status_code == 422  # never back-dated
    assert t.db.scalar(select(func.count()).select_from(Expense)) == 0


def test_an_expense_edit_checks_the_version_and_keeps_a_head_retired_since(t):
    made = ok(t.spend(), 201)
    error(t.edit(made["id"], version=made["version"] + 1, amount="60.00"), 409, "stale_record")
    error(t.remove(made["id"], version=made["version"] + 1, reason="Invented"), 409, "stale_record")
    assert t.edit(made["id"], amount="60.00").status_code == 422
    t.scene.expense_head.is_active = False
    t.db.flush()
    kept = {"expense_head_id": t.scene.expense_head.id, "amount": "60.00"}
    edited = ok(t.edit(made["id"], version=made["version"], **kept))
    assert edited["amount"] == "60.00"
    error(t.edit(made["id"], version=edited["version"], amount=None), 422, "required")
    error(t.edit(made["id"], version=edited["version"], amount="0.00"), 422, "invalid_value")


def test_a_repeated_click_makes_one_expense_and_one_close_and_stores_no_free_text_or_float(t):
    once = key()
    first, second = t.spend(note=SECRET, idem=once), t.spend(note=SECRET, idem=once)
    assert ok(first, 201) == ok(second, 201)
    assert t.db.scalar(select(func.count()).select_from(Expense)) == 1
    again = key()
    body = {"difference_reason": SECRET, "idem": again}
    assert ok(t.close("10.00", **body), 201) == ok(t.close("10.00", **body), 201)
    assert t.db.scalar(select(func.count()).select_from(DayClose)) == 1
    for stored in t.db.scalars(select(IdempotencyRequest)):
        text = json.dumps(stored.response_body)
        assert SECRET not in text

        def floats(value: Any) -> bool:
            if isinstance(value, dict):
                return any(floats(v) for v in value.values())
            if isinstance(value, list):
                return any(floats(v) for v in value)
            return isinstance(value, float)

        assert not floats(stored.response_body)
    logged = t.db.scalars(
        select(AuditLog).where(AuditLog.table_name.in_(("expense", "day_close"))).order_by(AuditLog.id)
    ).all()
    assert {row.table_name for row in logged} == {"expense", "day_close"}
    assert all(SECRET not in json.dumps([row.before, row.after], default=str) for row in logged)


# --- AC1: the day's figures ---------------------------------------------------------------------------


def _busy_day(t: T) -> tuple[Bill, Any]:
    """Cash 500.10 and 0.20, card 300.00; a cash refund of 100.05 and a card refund of 20.00; 50.00 of tea in
    cash and 25.00 by card."""
    bill = make_bill(t.scene)
    make_payment(t.scene, D("500.10"), bill=bill)
    make_payment(t.scene, D("300.00"), bill=bill, mode=t.scene.card, reference="4321")
    make_payment(t.scene, D("0.20"))
    make_refund(t.scene, bill, D("100.05"))
    by_card = make_refund(t.scene, bill, D("20.00"))
    by_card.payment_mode_id = t.scene.card.id
    ok(t.spend("50.00"), 201)
    head = ExpenseHead(organisation_id=t.scene.org, name="Invented Courier")
    t.db.add(head)
    t.db.flush()
    ok(t.spend("25.00", payment_mode_id=t.scene.card.id, expense_head_id=head.id), 201)
    return bill, by_card


def test_the_figures_by_mode_and_head_with_an_entered_opening_cash(t):
    _busy_day(t)
    view = t.day()
    assert (view["status"], view["opening_cash"], view["opening_source"]) == ("open", "0.00", "carried")
    assert view["opening_cash_entry"] is True
    assert (view["collected"], view["refunded"], view["expenses"]) == ("800.30", "120.05", "75.00")
    modes = view["by_mode"]
    assert _modes(modes["collections"]) == [("Cash", "500.30"), ("Invented Card", "300.00")]
    assert _modes(modes["refunds"]) == [("Cash", "100.05"), ("Invented Card", "20.00")]
    assert _modes(modes["expenses"]) == [("Cash", "50.00"), ("Invented Card", "25.00")]
    assert [(h["head"], h["amount"]) for h in modes["expenses_by_head"]] == [
        ("Invented Courier", "25.00"), ("Invented Tea", "50.00"),
    ]  # fmt: skip
    assert view["expected_cash"] == "350.25"  # 500.30 - 100.05 - 50.00
    closed = ok(t.close("1350.25", "1000.00"), 201)
    assert (closed["opening_cash"], closed["opening_source"]) == ("1000.00", "entered")
    assert (closed["expected_cash"], closed["counted_cash"], closed["difference"]) == (
        "1350.25", "1350.25", "0.00",
    )  # fmt: skip
    assert (closed["collected"], closed["refunded"], closed["expenses"]) == ("800.30", "120.05", "75.00")
    row = t.db.get(DayClose, closed["id"])
    assert row.by_mode == modes and row.difference_reason is None
    after = t.day()
    assert (after["status"], after["opening_cash"], after["expected_cash"]) == (
        "closed", "1000.00", "1350.25",
    )  # fmt: skip
    assert after["close"]["id"] == closed["id"] and after["history"] == []
    assert after["close"]["closed_by"] == t.db.get(AppUser, t.scene.actor.user_id).full_name


def test_the_opening_cash_is_carried_from_the_latest_active_close_when_it_is_not_entered(t, set_setting):
    three_days_ago = t.today - timedelta(days=3)
    ok(t.close("100.00", "100.00", on=three_days_ago), 201)
    second = ok(t.close("800.00", "800.00", on=t.yesterday), 201)
    set_setting("billing.opening_cash_entry", False, organisation_id=t.scene.org)
    make_payment(t.scene, D("50.00"))
    view = t.day()
    assert (view["opening_cash"], view["carried_from"], view["expected_cash"]) == (
        "800.00", t.yesterday.isoformat(), "850.00",
    )  # fmt: skip
    # A reopened close is history: its counted cash is not carried.
    ok(t.reopen(second["id"], version=second["version"], reason="Invented recount"))
    assert t.day()["opening_cash"] == "100.00"
    assert error(t.close("150.00", "100.00"), 422, "invalid_value")["field"] == "opening_cash"
    closed = ok(t.close("150.00", None), 201)
    assert (closed["opening_cash"], closed["opening_source"], closed["difference"]) == (
        "100.00", "carried", "0.00",
    )  # fmt: skip


def test_the_first_carried_opening_is_zero_and_an_entered_one_is_required(t, set_setting):
    assert error(t.close("0.00", None), 422, "required")["field"] == "opening_cash"
    set_setting("billing.opening_cash_entry", False, organisation_id=t.scene.org)
    closed = ok(t.close("0.00", None), 201)
    assert (closed["opening_cash"], closed["opening_source"]) == ("0.00", "carried")


def test_a_zero_day_closes(t):
    closed = ok(t.close("0.00"), 201)
    assert (closed["collected"], closed["refunded"], closed["expenses"], closed["expected_cash"]) == (
        "0.00", "0.00", "0.00", "0.00",
    )  # fmt: skip
    empty: dict[str, Any] = {"collections": [], "refunds": [], "expenses": [], "expenses_by_head": []}
    assert t.db.get(DayClose, closed["id"]).by_mode == empty


def test_a_difference_needs_a_reason_and_says_what_was_expected(t):
    make_payment(t.scene, D("200.00"))
    found = error(t.close("199.50"), 422, "required")
    assert found["field"] == "difference_reason"
    assert found["details"] == {"expected_cash": "200.00", "difference": "-0.50"}
    error(t.close("199.50", difference_reason="   "), 422, "required")
    assert t.db.scalar(select(func.count()).select_from(DayClose)) == 0
    closed = ok(t.close("199.50", difference_reason="Invented coin lost"), 201)
    assert closed["difference"] == "-0.50"
    assert t.day()["close"]["difference_reason"] == "Invented coin lost"


def test_the_dates_of_the_money_decide_its_day_not_when_a_row_was_written(t):
    """A row written today and dated yesterday is yesterday's; applying on-account money is no collection."""
    late = make_payment(t.scene, D("300.00"))
    late.paid_on = t.yesterday
    t.expense_on(t.yesterday)
    ok(t.close("260.00", on=t.yesterday), 201)
    bill = make_bill(t.scene)
    body = {"version": late.version, "allocations": [{"bill_id": bill.id, "amount": "300.00"}]}
    ok(t.post(f"{API}/payments/{late.id}/allocations", body))
    view = t.day()
    assert (view["collected"], view["expenses"], view["transactions"]) == ("0.00", "0.00", [])
    assert t.day(t.yesterday)["collected"] == "300.00"


def test_the_days_transactions_with_their_numbers_and_amounts(t):
    bill, _ = _busy_day(t)
    wrong = make_bill(t.scene)
    ok(t.post(f"{API}/bills/{wrong.id}/cancel", {"version": wrong.version, "reason": "Invented"}))
    rows = t.day()["transactions"]
    assert sorted((r["kind"], r["amount"]) for r in rows) == [
        ("cancel", "1770.00"),
        ("expense", "25.00"), ("expense", "50.00"),
        ("payment", "0.20"), ("payment", "300.00"), ("payment", "500.10"),
        ("refund", "100.05"), ("refund", "20.00"),
    ]  # fmt: skip
    assert [r["at"] for r in rows] == sorted(r["at"] for r in rows)
    card = next(r for r in rows if r["amount"] == "300.00")
    assert card["number"] and card["modes"] == ["Invented Card"]
    assert card["patient"]["full_name"] == t.scene.patient.full_name
    refund = next(r for r in rows if r["kind"] == "refund")
    assert refund["bill_number"] == bill.bill_number and refund["number"]
    assert next(r for r in rows if r["kind"] == "cancel")["bill_number"] == wrong.bill_number
    assert next(r for r in rows if r["amount"] == "50.00")["expense_head"] == "Invented Tea"


def test_a_cancel_is_listed_on_the_branchs_calendar_day(t):
    bill = make_bill(t.scene)
    ok(t.post(f"{API}/bills/{bill.id}/cancel", {"version": bill.version, "reason": "Invented"}))
    zone = ZoneInfo(branch_zone(t.db, t.scene.org, t.scene.branch.id))
    just_after_midnight = datetime.combine(t.yesterday, time(0, 30), zone).astimezone(UTC)
    t.db.expire_all()
    t.db.get(Bill, bill.id).cancelled_at = just_after_midnight
    t.db.flush()
    assert [r["kind"] for r in t.day(t.yesterday)["transactions"]] == ["cancel"]
    assert t.day()["transactions"] == [] and t.day(t.yesterday - timedelta(days=1))["transactions"] == []


def test_any_date_can_be_read(t):
    for edge in (date.min, date(9999, 12, 31), t.today + timedelta(days=1)):
        view = t.day(edge)
        assert (view["collected"], view["transactions"]) == ("0.00", [])
        assert view["can"]["add_expense"] is False
    assert t.day(t.today + timedelta(days=1))["can"]["close"] is False
    assert t.client.get(DAY, params={"date": "nonsense"}, headers=t.admin).status_code == 422


# --- AC1: one close per day, days closed in order -----------------------------------------------------


def test_one_close_per_branch_and_day(t):
    ok(t.close("0.00"), 201)
    error(t.close("0.00"), 409, "day_already_closed")
    assert t.db.scalar(select(func.count()).select_from(DayClose)) == 1
    # The other branch's day is its own.
    ok(t.close("0.00", headers=t.elsewhere()), 201)


def test_a_close_needs_a_day_that_has_come_and_the_counted_cash(t):
    tomorrow = t.today + timedelta(days=1)
    assert error(t.close("0.00", on=tomorrow), 422, "invalid_value")["field"] == "date"
    body: dict[str, Any] = {"opening_cash": "0.00", "counted_cash": "0.00"}
    assert error(t.post(DAY, body), 422, "required")["field"] == "date"
    assert error(t.close(None), 422, "required")["field"] == "counted_cash"
    for bad in (100, 0.5, "1.001"):
        assert error(t.close(bad), 422, "invalid_value")["field"] == "counted_cash"
    assert t.close("0.00", expected_cash="5.00").status_code == 422  # the server works the figures out
    huge = "9999999999.99"
    make_payment(t.scene, D("1.00"))
    error(t.close("0.00", huge, difference_reason="Invented"), 422, "out_of_range")
    assert t.db.scalar(select(func.count()).select_from(DayClose)) == 0


@pytest.mark.parametrize("kind", ["payment", "refund", "expense"])
def test_a_close_with_an_earlier_day_open_is_refused_and_names_it(t, kind):
    two_days_ago = t.today - timedelta(days=2)
    amount = {"payment": "300.00", "refund": "0.00", "expense": "0.00"}[kind]
    if kind == "expense":
        t.expense_on(two_days_ago)
    elif kind == "payment":
        make_payment(t.scene, D("300.00")).paid_on = two_days_ago
    else:
        bill = make_bill(t.scene)
        make_payment(t.scene, D("40.00"), bill=bill)
        make_refund(t.scene, bill, D("40.00")).refunded_on = two_days_ago
    t.db.flush()
    t.expense_on(t.yesterday, "1.00")
    found = error(t.close("0.00"), 409, "earlier_day_open")
    assert found["details"] == {"date": two_days_ago.isoformat()}
    assert f"{two_days_ago.day} {two_days_ago:%b %Y}" in found["message"]
    opening = "0.00" if kind == "payment" else "40.00"
    ok(t.close(amount, opening, on=two_days_ago), 201)
    assert error(t.close("0.00"), 409, "earlier_day_open")["details"] == {"date": t.yesterday.isoformat()}
    ok(t.close("0.00", "1.00", on=t.yesterday), 201)
    ok(t.close(t.day()["expected_cash"]), 201)


def test_days_with_no_money_another_branch_removed_expenses_and_loaded_rows_keep_no_day_open(t):
    removed = t.expense_on(t.yesterday)
    removed.is_active, removed.deactivate_reason = False, "Invented"
    other = make_payment(t.scene, D("70.00"))
    other.branch_id, other.paid_on = t.scene.other_branch.id, t.yesterday
    loaded = make_payment(t.scene, D("80.00"))
    loaded.origin, loaded.paid_on = "migration", t.yesterday - timedelta(days=400)
    old = t.expense_on(t.yesterday - timedelta(days=400))
    old.legacy_source, old.legacy_table, old.legacy_id = "invented", "invented", "1"
    t.db.flush()
    ok(t.close("0.00"), 201)
    error(t.close("0.00", headers=t.elsewhere()), 409, "earlier_day_open")


# --- AC2: a closed day takes no money -----------------------------------------------------------------


def test_a_closed_day_refuses_every_money_write_until_it_is_reopened(t):
    bill, unpaid = make_bill(t.scene), make_bill(t.scene)
    paid = make_payment(t.scene, D("500.00"), bill=bill, allocate=D("200.00"))
    spent = ok(t.spend("50.00"), 201)
    closed = ok(t.close("450.00"), 201)
    cash = {"payment_mode_id": t.scene.cash.id, "amount": "10.00"}

    def writes() -> list[Any]:
        t.db.expire_all()
        version = t.db.get(Payment, paid.id).version
        return [
            t.post(f"{API}/payments", {"patient_id": t.scene.patient.id, "modes": [cash]}),
            t.post(f"{API}/payments/{paid.id}/allocations",
                   {"version": version, "allocations": [{"bill_id": bill.id, "amount": "10.00"}]}),
            t.post(f"{API}/bills/{bill.id}/refunds", {**cash, "reason": "Invented"}),
            t.spend("5.00"),
            t.edit(spent["id"], version=spent["version"], amount="60.00"),
            t.remove(ok(t.spend("1.00"), 201)["id"] if reopened else spent["id"], version=spent["version"],
                     reason="Invented"),
            t.post(f"{API}/bills/{unpaid.id}/cancel", {"version": unpaid.version, "reason": "Invented"}),
        ]  # fmt: skip

    reopened = False
    before = t.day()
    for answer in writes():
        error(answer, 409, "day_closed")
    after = t.day()
    assert after == before
    assert after["can"] == {"add_expense": False, "edit_expenses": False, "close": False, "reopen": True}
    ok(t.reopen(closed["id"], version=closed["version"], reason="Invented late payment"))
    reopened = True
    assert [answer.status_code for answer in writes()] == [201, 200, 201, 201, 200, 200, 200]


def test_an_expense_of_an_earlier_day_follows_that_days_close(t):
    old = t.expense_on(t.yesterday)
    ok(t.edit(old.id, version=old.version, amount="45.00"))
    closed = ok(t.close("5.00", "50.00", on=t.yesterday), 201)
    t.db.expire_all()
    version = t.db.get(Expense, old.id).version
    error(t.edit(old.id, version=version, amount="46.00"), 409, "day_closed")
    ok(t.reopen(closed["id"], version=closed["version"], reason="Invented"))
    ok(t.edit(old.id, version=version, amount="46.00"))
    ok(t.close("4.00", "50.00", on=t.yesterday), 201)


@pytest.fixture
def till(billing_desk: Desk) -> Iterator[Desk]:  # noqa: F811
    """The committed desk; its expenses and closes name the committed user, so they go before it does."""
    yield billing_desk
    with own_session(billing_desk.engine) as s:
        for model in (Expense, DayClose):
            s.execute(delete(model).where(model.organisation_id == billing_desk.actor.organisation_id))
        s.commit()


def _closing(desk: Desk, counted: str) -> Any:
    with own_session(desk.engine) as s:
        payer = s.scalar(select(Bill.branch_id).where(Bill.id == desk.bill_id))
        assert payer is not None
        today = payments.patients.branch_today(s, desk.actor.organisation_id, payer)
    body = dayclose.CloseIn.model_validate(
        {"date": today.isoformat(), "opening_cash": "0.00", "counted_cash": counted}
    )
    return lambda s: dayclose.close_day(s, desk.actor, body)


def _rows(desk: Desk, model: Any) -> list[Any]:
    with own_session(desk.engine) as s:
        found = list(
            s.scalars(
                select(model).where(model.organisation_id == desk.actor.organisation_id).order_by(model.id)
            )
        )
        s.expunge_all()
        return found


FIGURES_READ = (dayclose, "day_figures")
DAY_OPEN = (daylock, "ensure_open")


@pytest.mark.parametrize("where", [DAY_OPEN, PATIENT_HELD])
def test_a_close_waits_for_a_payment_in_flight_and_counts_it(till, monkeypatch, where):
    assert interleave(till, monkeypatch, where, till.pay("200.00"), _closing(till, "200.00")) == ("ok", "ok")
    [closed] = _rows(till, DayClose)
    assert (closed.collected, closed.expected_cash, closed.difference) == (D("200.00"), D("200.00"), D("0"))
    [paid] = _rows(till, Payment)
    assert paid.paid_at <= closed.created_at


def _spending(desk: Desk) -> Any:
    with own_session(desk.engine) as s:
        head = ExpenseHead(organisation_id=desk.actor.organisation_id, name="Invented Race Tea")
        s.add(head)
        s.commit()
        body = dayclose.ExpenseIn(expense_head_id=head.id, amount=D("30.00"), payment_mode_id=desk.cash)
    return lambda s: dayclose.create_expense(s, desk.actor, body)


def test_a_close_waits_for_a_refund_and_an_expense_in_flight(till, monkeypatch):
    till.run(till.pay("500.00"))
    refund_first = interleave(
        till, monkeypatch, (access, "bills_for_write"), till.refund("100.00"), _closing(till, "400.00")
    )
    assert refund_first == ("ok", "ok")
    [closed] = _rows(till, DayClose)
    body = dayclose.ReopenIn(version=closed.version, reason=REASON)
    till.run(lambda s: dayclose.reopen_day(s, till.actor, closed.id, body))
    found = interleave(till, monkeypatch, DAY_OPEN, _spending(till), _closing(till, "370.00"))
    assert found == ("ok", "ok")
    again = _rows(till, DayClose)[-1]
    assert (again.refunded, again.expenses, again.difference) == (D("100.00"), D("30.00"), D("0"))


@pytest.mark.parametrize("write", ["payment", "apply", "refund", "expense", "cancel"])
def test_money_that_waited_for_a_close_is_refused(till, monkeypatch, write):
    counted = "0.00"
    if write in ("apply", "refund"):
        paid = till.run(till.pay("500.00", "200.00"))
        counted = "500.00"
        second = till.apply(paid, "100.00") if write == "apply" else till.refund("100.00")
    elif write == "payment":
        second = till.pay("200.00")
    else:
        second = _spending(till) if write == "expense" else till.cancel()
    found = interleave(till, monkeypatch, FIGURES_READ, _closing(till, counted), second)
    assert found == ("ok", "day_closed")
    [closed] = _rows(till, DayClose)
    assert (closed.collected, closed.refunded, closed.expenses) == (D(counted), D("0"), D("0"))
    assert sum((p.amount for p in _rows(till, Payment)), D("0")) == D(counted)
    assert _rows(till, Expense) == [] and till.bill().status != "cancelled"


def test_two_simultaneous_closes_make_one_close(till, monkeypatch):
    found = interleave(till, monkeypatch, FIGURES_READ, _closing(till, "0.00"), _closing(till, "0.00"))
    assert found == ("ok", "day_already_closed")
    assert len(_rows(till, DayClose)) == 1


def test_two_simultaneous_reopens_make_one_and_a_payment_that_waited_goes_through(till, monkeypatch):
    first = till.run(_closing(till, "0.00"))
    body = dayclose.ReopenIn(version=first["version"], reason=REASON)

    def reopen(s: Session) -> Any:
        return dayclose.reopen_day(s, till.actor, first["id"], body)

    where = (daylock, "hold")
    assert interleave(till, monkeypatch, where, reopen, reopen) == ("ok", "stale_record")
    second = till.run(_closing(till, "0.00"))
    body = dayclose.ReopenIn(version=second["version"], reason=REASON)
    first = second
    assert interleave(till, monkeypatch, where, reopen, till.pay("200.00")) == ("ok", "ok")
    assert [c.status for c in _rows(till, DayClose)] == ["reopened", "reopened"]


# --- AC3: reopen --------------------------------------------------------------------------------------


def test_a_reopened_close_is_kept_and_the_day_is_closed_again(t):
    make_payment(t.scene, D("200.00"))
    first = ok(t.close("200.00"), 201)
    error(t.reopen(first["id"], version=first["version"]), 422, "required")
    error(t.reopen(first["id"], version=first["version"], reason=" "), 422, "required")
    error(t.reopen(first["id"], version=first["version"] + 1, reason="Invented"), 409, "stale_record")
    assert t.day()["status"] == "closed"
    reopened = ok(t.reopen(first["id"], version=first["version"], reason=SECRET))
    assert (reopened["status"], reopened["counted_cash"]) == ("reopened", "200.00")
    assert SECRET not in json.dumps(reopened)
    error(t.reopen(first["id"], version=reopened["version"], reason="Invented"), 409, "day_not_closed")
    error(t.reopen(999_999_999, version=1, reason="Invented"), 404, "not_found")
    ok(t.spend("20.00"), 201)
    second = ok(t.close("180.00"), 201)
    assert second["id"] != first["id"]
    view = t.day()
    assert (view["close"]["id"], view["close"]["expected_cash"]) == (second["id"], "180.00")
    [kept] = view["history"]
    assert (kept["id"], kept["expected_cash"], kept["reopen_reason"]) == (first["id"], "200.00", SECRET)
    assert kept["reopened_by"] == t.db.get(AppUser, t.scene.actor.user_id).full_name and kept["reopened_at"]
    logged = t.db.scalars(select(AuditLog).where(AuditLog.table_name == "day_close")).all()
    assert [row.action for row in logged].count("insert") == 2 and len(logged) == 3
    assert all(SECRET not in json.dumps([row.before, row.after], default=str) for row in logged)


def test_a_reopened_day_with_money_blocks_the_next_close(t):
    t.expense_on(t.yesterday)
    first = ok(t.close("10.00", "50.00", on=t.yesterday), 201)
    ok(t.reopen(first["id"], version=first["version"], reason="Invented"))
    error(t.close("0.00"), 409, "earlier_day_open")


def test_only_the_administrator_reopens_and_each_action_needs_its_right(t):
    reception, manager, doctor = t.user("reception"), t.user("manager"), t.user("doctor")
    made = ok(t.spend(headers=reception), 201)
    ok(t.edit(made["id"], headers=manager, version=made["version"], amount="60.00"))
    closed = ok(t.close("0.00", "60.00", headers=reception), 201)
    body = {"version": closed["version"], "reason": "Invented"}
    for who in (reception, manager, doctor):
        error(t.reopen(closed["id"], headers=who, **body), 403, "forbidden")
    assert t.day(headers=reception)["can"]["reopen"] is False
    error(t.spend(headers=doctor), 403, "forbidden")
    error(t.edit(made["id"], headers=doctor, version=2, amount="1.00"), 403, "forbidden")
    error(t.remove(made["id"], headers=doctor, version=2, reason="Invented"), 403, "forbidden")
    error(t.close("0.00", headers=doctor), 403, "forbidden")
    assert t.client.get(DAY, headers=doctor).status_code == 403
    ok(t.reopen(closed["id"], **body))


def test_another_organisations_or_branchs_records_answer_not_found(t, client, other_world):
    make_payment(t.scene, D("60.00"))
    made = ok(t.spend("60.00"), 201)
    closed = ok(t.close("0.00"), 201)
    stranger = sign_in(client, other_world.users["admin"].username)
    for who in (stranger, t.elsewhere()):
        error(t.edit(made["id"], headers=who, version=1, amount="1.00"), 404, "not_found")
        error(t.remove(made["id"], headers=who, version=1, reason="Invented"), 404, "not_found")
        error(t.reopen(closed["id"], headers=who, version=1, reason="Invented"), 404, "not_found")
        view = t.day(headers=who)
        assert (view["collected"], view["expenses"], view["close"], view["transactions"]) == (
            "0.00", "0.00", None, [],
        )  # fmt: skip
    assert error(t.spend(headers=stranger), 422, "invalid_value")["field"] == "expense_head_id"


# --- AC4: the day close print -------------------------------------------------------------------------


def _print(t: T, close_id: int, headers=None, expect: int = 200) -> dict[str, Any]:
    body = {"kind": "day_close", "id": close_id, "purpose": "print"}
    return ok(t.client.post(PRINTS, json=body, headers=headers or t.admin), expect)


def test_the_day_close_print_shows_the_stored_figures(t, set_setting):
    _busy_day(t)
    closed = ok(t.close("1350.00", "1000.00", difference_reason="Invented coin lost"), 201)
    set_setting("print.paper.day_close", "A5", organisation_id=t.scene.org)
    # Stored values only: a later change of a master or a row never reaches the print.
    t.scene.card.name = "Invented Card Renamed"
    t.scene.expense_head.name = "Invented Tea Renamed"
    make_payment(t.scene, D("999.00"))
    t.db.flush()
    data = _print(t, closed["id"])
    assert (data["kind"], data["title"], data["paper_size"]) == ("day_close", "DAY CLOSE", "A5")
    assert (data["document_id"], data["copy_number"], data["duplicate"]) == (closed["id"], 1, False)
    assert data["day"] == {"date": t.today.isoformat(), "status": "closed"}
    assert (data["opening_cash"], data["opening_source"]) == ("1000.00", "entered")
    assert _modes(data["collections"]) == [("Cash", "500.30"), ("Invented Card", "300.00")]
    assert _modes(data["refunds"]) == [("Cash", "100.05"), ("Invented Card", "20.00")]
    assert _modes(data["expenses_by_mode"]) == [("Cash", "50.00"), ("Invented Card", "25.00")]
    assert [(h["head"], h["amount"]) for h in data["expenses_by_head"]] == [
        ("Invented Courier", "25.00"), ("Invented Tea", "50.00"),
    ]  # fmt: skip
    assert (data["collected"], data["refunded"], data["expenses"]) == ("800.30", "120.05", "75.00")
    assert (data["expected_cash"], data["counted_cash"], data["difference"]) == (
        "1350.25", "1350.00", "-0.25",
    )  # fmt: skip
    assert data["difference_reason"] == "Invented coin lost"
    admin = t.db.get(AppUser, t.scene.actor.user_id).full_name
    assert data["closed_by"]["name"] == admin and data["closed_by"]["date"] == t.today.isoformat()
    assert data["marks"] == {"duplicate": False, "cancelled": None, "edited_on": None, "reopened": None}
    assert data["footer"]["computer_generated"] and data["header"]["name"]
    keys = list(data)
    blocks = ["opening_cash", "collections", "refunds", "expenses_by_head", "expected_cash", "counted_cash",
              "difference", "difference_reason", "closed_by"]  # fmt: skip
    assert [keys.index(b) for b in blocks] == sorted(keys.index(b) for b in blocks)


def test_a_reopened_close_prints_reopened_with_its_reason_and_a_reprint_is_a_duplicate(t):
    closed = ok(t.close("0.00"), 201)
    assert _print(t, closed["id"])["marks"]["reopened"] is None
    ok(t.reopen(closed["id"], version=closed["version"], reason="Invented late payment"))
    data = _print(t, closed["id"])
    assert (data["day"]["status"], data["copy_number"], data["duplicate"]) == ("reopened", 2, True)
    assert data["marks"]["reopened"] == {"reason": "Invented late payment", "date": t.today.isoformat()}
    again = ok(t.close("0.00"), 201)
    fresh = _print(t, again["id"])
    assert (fresh["copy_number"], fresh["marks"]["reopened"]) == (1, None)


def test_a_day_close_print_needs_its_right_and_the_branch(t, client, other_world):
    closed = ok(t.close("0.00"), 201)
    _print(t, closed["id"], sign_in(client, other_world.users["admin"].username), expect=404)
    _print(t, 999_999_999, expect=404)
    _print(t, closed["id"], t.user("doctor"), expect=403)
    assert t.db.scalar(select(func.count()).select_from(DocumentPrint)) == 0
