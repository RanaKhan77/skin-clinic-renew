"""Money writes at the same moment, with real sessions (F-11-T8; task #103; PRD #95 req. 9, 10, 15, 17, 21;
tech spec #95 §Security implications (money integrity, lock order), §Testing T8; inv#11, inv#17).

AC3 gathers the two-session cases. Already proved elsewhere and not repeated here: two consultation bill
creates give one bill and one number
(``test_billing_bills.py``, ``test_two_simultaneous_creates_give_one_consultation_bill_and_one_number``
and the index backstop after it), two bills of one series get two numbers
(``test_billing_bills.py::test_two_simultaneous_bills_of_one_category_get_two_numbers``), two payments
to one bill never over-apply it
(``test_billing_payments.py::test_two_simultaneous_payments_*``), two refunds never exceed what was received
(``test_billing_refunds.py::test_two_simultaneous_refunds_never_return_more_than_was_received``), two first
copies of a print (``test_billing_prints.py::test_two_simultaneous_first_copies_get_copies_one_and_two``), a
payment, refund, expense, allocation or cancel against a close and two closes (``test_billing_dayclose.py``),
and each step of the lock order held while another write waits (``test_billing_interleaved.py``).

Here: the same cases started **together** from a barrier and repeated (no deadlock, no over-application, no
over-refund, no repeated or skipped number), across two bills in opposite orders, on-account money applied
twice at once, a refund and a cancel at once, a burst of bills and payments on one series, and the cases
handed over by the T6 review (F5): an expense edit or removal racing a close, and money on both sides of the
branch's midnight. Every committed row is removed afterwards. Every name and amount is invented (inv#8).
"""

import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.modules.billing import bills, changes, dayclose, payments, refunds
from app.modules.billing.models import Bill, DayClose, Expense, Payment, Refund
from app.modules.billing.schemas import ProcedureBillIn, ProcedureLineIn
from app.modules.patients.service import branch_zone
from tests.appointments_support import error, ok
from tests.journeys_support import _attempt, own_session
from tests.test_billing_bills import _committed
from tests.test_billing_dayclose import API, DAY_OPEN, FIGURES_READ, _closing, _rows, _spending, t, till  # noqa: F401
from tests.test_billing_interleaved import desk as billing_desk  # noqa: F401
from tests.test_billing_interleaved import interleave
from tests.test_billing_payments import _committed_bill

D = Decimal
WAIT = 30.0
ROUNDS = 3
REASON = "Invented concurrency reason"
# What a write may answer when another got there first; never a deadlock, a lock timeout or a broken check.
DOCUMENTED = {
    "ok",
    "allocation_over_balance",
    "allocation_over_payment",
    "refund_over_received",
    "stale_record",
    "bill_has_payments",
    "bill_cancelled",
}
Action = Callable[[Session], Any]


@dataclass
class Counter:
    """A committed organisation with a patient and today's visit (journeys off), and its actions."""

    engine: Any
    actor: Actor
    visit_id: int
    procedure_id: int
    patient_id: int
    cash: int

    def new_bill(self) -> int:
        """A committed procedure bill of 1,180.00."""
        line = ProcedureLineIn(procedure_master_id=self.procedure_id)
        body = ProcedureBillIn(visit_id=self.visit_id, lines=[line])
        return int(self.run(lambda s: bills.create_procedure(s, self.actor, body))["id"])

    def pay(self, amount: str, allocations: list[tuple[int, str]] = ()) -> Action:  # type: ignore[assignment]
        body = payments.PaymentIn.model_validate(
            {
                "patient_id": self.patient_id,
                "modes": [{"payment_mode_id": self.cash, "amount": amount}],
                "allocations": [{"bill_id": b, "amount": a} for b, a in allocations],
            }
        )
        return lambda s: payments.create_payment(s, self.actor, body)

    def apply(self, payment: dict[str, Any], bill_id: int, amount: str) -> Action:
        body = payments.ApplyIn.model_validate(
            {"version": payment["version"], "allocations": [{"bill_id": bill_id, "amount": amount}]}
        )
        return lambda s: payments.apply_on_account(s, self.actor, payment["id"], body)

    def refund(self, bill_id: int, amount: str) -> Action:
        body = refunds.RefundIn.model_validate(
            {"amount": amount, "payment_mode_id": self.cash, "reason": REASON}
        )
        return lambda s: refunds.create_refund(s, self.actor, bill_id, body)

    def cancel(self, bill_id: int) -> Action:
        body = changes.BillCancelIn(version=self.bill(bill_id).version, reason=REASON)
        return lambda s: changes.cancel_bill(s, self.actor, bill_id, body)

    def run(self, action: Action) -> Any:
        with own_session(self.engine) as s:
            s.info["actor"] = self.actor
            made = action(s)
            s.commit()
            return made

    def bill(self, bill_id: int) -> Bill:
        with own_session(self.engine) as s:
            found = s.get(Bill, bill_id)
            assert found is not None
            s.expunge(found)
            return found

    def rows(self, model: Any) -> list[Any]:
        with own_session(self.engine) as s:
            found = list(s.scalars(select(model).where(model.organisation_id == self.actor.organisation_id)))
            s.expunge_all()
            return found


@pytest.fixture
def counter(engine, monkeypatch) -> Iterator[Counter]:
    # The cancel's own audit event is left out (append-only rows would keep the invented organisation);
    # tests/test_billing_changes.py checks it.
    monkeypatch.setattr(changes, "record_event", lambda *args, **kwargs: None)
    with _committed(engine) as cm:
        bill_id, patient_id, cash = _committed_bill(engine, cm)
        del bill_id  # each test makes its own bills
        yield Counter(engine, cm.actor, cm.visit_id, cm.procedure_id, patient_id, cash)


def together(counter: Counter, *actions: Action) -> list[str]:
    """Start every action at the same moment, each in its own session, committed when it succeeds. Returns the
    outcomes (``ok``, an error code, or the database error's name: ``DeadlockDetected``, ``LockNotAvailable``,
    ``CheckViolation`` ...)."""
    barrier = threading.Barrier(len(actions))
    out: list[str] = [""] * len(actions)

    def run(index: int, action: Action) -> None:
        with own_session(counter.engine) as s:
            s.info["actor"] = counter.actor
            barrier.wait(WAIT)
            outcome, _ = _attempt(lambda: action(s))
            if outcome == "ok":
                outcome, _ = _attempt(s.commit)
            s.rollback()
            out[index] = outcome

    threads = [threading.Thread(target=run, args=(i, a), daemon=True) for i, a in enumerate(actions)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
    assert not any(thread.is_alive() for thread in threads), "a write never finished"
    assert set(out) <= DOCUMENTED, out
    return out


def _numbers(values: list[str]) -> list[int]:
    return sorted(int(v.rsplit("/", 1)[-1]) for v in values)


# --- Payments ------------------------------------------------------------------------------------------


def test_two_payments_to_one_bill_started_together_never_over_apply_it(counter):
    for _ in range(ROUNDS):
        bill_id = counter.new_bill()
        found = together(
            counter,
            counter.pay("800.00", [(bill_id, "800.00")]),
            counter.pay("800.00", [(bill_id, "800.00")]),
        )
        assert sorted(found) == ["allocation_over_balance", "ok"]
        bill = counter.bill(bill_id)
        assert (bill.allocated_amount, bill.status) == (D("800.00"), "part_paid")


def test_two_payments_over_two_bills_in_opposite_orders_both_go_through(counter):
    for _ in range(ROUNDS):
        first, second = counter.new_bill(), counter.new_bill()
        found = together(
            counter,
            counter.pay("1000.00", [(second, "500.00"), (first, "500.00")]),
            counter.pay("1000.00", [(first, "500.00"), (second, "500.00")]),
        )
        assert found == ["ok", "ok"]
        assert [counter.bill(b).allocated_amount for b in (first, second)] == [D("1000.00"), D("1000.00")]


def test_on_account_money_applied_twice_at_once_is_applied_once(counter):
    for _ in range(ROUNDS):
        first, second = counter.new_bill(), counter.new_bill()
        paid = counter.run(counter.pay("600.00"))  # all on account
        found = together(counter, counter.apply(paid, first, "400.00"), counter.apply(paid, second, "400.00"))
        assert sorted(found) == ["ok", "stale_record"]
        [payment] = [p for p in counter.rows(Payment) if p.id == paid["id"]]
        assert payment.allocated_amount == D("400.00")
        assert counter.bill(first).allocated_amount + counter.bill(second).allocated_amount == D("400.00")


# --- Refunds and cancels -----------------------------------------------------------------------------


def test_two_refunds_started_together_never_return_more_than_was_received(counter):
    for _ in range(ROUNDS):
        bill_id = counter.new_bill()
        counter.run(counter.pay("1000.00", [(bill_id, "1000.00")]))
        found = together(counter, counter.refund(bill_id, "600.00"), counter.refund(bill_id, "600.00"))
        assert sorted(found) == ["ok", "refund_over_received"]
        bill = counter.bill(bill_id)
        assert (bill.allocated_amount, bill.refunded_amount, bill.status) == (
            D("1000.00"),
            D("600.00"),
            "part_paid",
        )


def test_a_refund_of_everything_and_a_cancel_at_once_never_cancel_a_bill_holding_money(counter):
    for _ in range(ROUNDS):
        bill_id = counter.new_bill()
        counter.run(counter.pay("300.00", [(bill_id, "300.00")]))
        refund, cancel = together(counter, counter.refund(bill_id, "300.00"), counter.cancel(bill_id))
        assert refund == "ok" and cancel in ("bill_has_payments", "stale_record")
        bill = counter.bill(bill_id)
        assert (bill.status, bill.refunded_amount) == ("unpaid", D("300.00"))


def test_a_payment_a_refund_and_an_apply_of_one_patient_together_never_deadlock(counter):
    for _ in range(ROUNDS):
        first, second = counter.new_bill(), counter.new_bill()
        counter.run(counter.pay("500.00", [(first, "500.00")]))
        spare = counter.run(counter.pay("200.00"))
        found = together(
            counter,
            counter.refund(first, "100.00"),
            counter.pay("300.00", [(second, "100.00"), (first, "200.00")]),
            counter.apply(spare, second, "200.00"),
        )
        assert found == ["ok", "ok", "ok"]
        one, two = counter.bill(first), counter.bill(second)
        assert (one.allocated_amount, one.refunded_amount, two.allocated_amount) == (
            D("700.00"),
            D("100.00"),
            D("300.00"),
        )


# --- Numbers -------------------------------------------------------------------------------------------


def test_a_burst_of_bills_payments_and_refunds_repeats_and_skips_no_number(counter):
    line = ProcedureLineIn(procedure_master_id=counter.procedure_id)
    body = ProcedureBillIn(visit_id=counter.visit_id, lines=[line])
    make = lambda s: bills.create_procedure(s, counter.actor, body)  # noqa: E731
    for done in range(1, ROUNDS + 1):
        paid_bill = counter.new_bill()
        counter.run(counter.pay("1180.00", [(paid_bill, "1180.00")]))
        refused = counter.pay("2000.00", [(paid_bill, "2000.00")])  # over the balance: takes no number
        found = together(
            counter,
            make,
            make,
            make,
            counter.pay("50.00"),
            counter.pay("60.00"),
            refused,
            counter.refund(paid_bill, "5.00"),
            counter.refund(paid_bill, "6.00"),
        )
        assert found.count("ok") == 7 and found[5] == "allocation_over_balance"
        bill_numbers = _numbers([b.bill_number for b in counter.rows(Bill)])
        # The fixture's bill, then four bills a round; five receipt numbers a round.
        assert bill_numbers == list(range(1, 1 + 4 * done + 1))
        receipts = [p.receipt_number for p in counter.rows(Payment)] + [
            r.refund_number for r in counter.rows(Refund)
        ]
        assert _numbers(receipts) == list(range(1, 5 * done + 1))


# --- T6 review F5: an expense change racing a close, and the branch's midnight ---------------------------


def _edit(desk: Any, made: dict[str, Any], amount: str) -> Action:
    body = dayclose.ExpenseEditIn(version=made["version"], amount=D(amount))
    return lambda s: dayclose.edit_expense(s, desk.actor, made["id"], body)


def _remove(desk: Any, made: dict[str, Any]) -> Action:
    body = dayclose.ExpenseRemoveIn(version=made["version"], reason=REASON)
    return lambda s: dayclose.remove_expense(s, desk.actor, made["id"], body)


@pytest.mark.parametrize("kind", ["edit", "remove"])
def test_an_expense_change_that_waited_for_a_close_is_refused(till, monkeypatch, kind):  # noqa: F811
    till.run(till.pay("500.00"))
    made = till.run(_spending(till))
    second = _edit(till, made, "45.00") if kind == "edit" else _remove(till, made)
    found = interleave(till, monkeypatch, FIGURES_READ, _closing(till, "470.00"), second)
    assert found == ("ok", "day_closed")
    [expense] = _rows(till, Expense)
    assert (expense.amount, expense.is_active) == (D("30.00"), True)
    [closed] = _rows(till, DayClose)
    assert (closed.expenses, closed.difference) == (D("30.00"), D("0"))


@pytest.mark.parametrize(("kind", "counted"), [("edit", "455.00"), ("remove", "500.00")])
def test_a_close_waits_for_an_expense_change_and_counts_it(till, monkeypatch, kind, counted):  # noqa: F811
    till.run(till.pay("500.00"))
    made = till.run(_spending(till))
    first = _edit(till, made, "45.00") if kind == "edit" else _remove(till, made)
    assert interleave(till, monkeypatch, DAY_OPEN, first, _closing(till, counted)) == ("ok", "ok")
    [closed] = _rows(till, DayClose)
    assert (closed.expected_cash, closed.difference) == (D(counted), D("0"))


def test_money_on_both_sides_of_the_branchs_midnight_belongs_to_its_own_day(t, monkeypatch):  # noqa: F811
    zone = ZoneInfo(branch_zone(t.db, t.scene.org, t.scene.branch.id))
    midnight = datetime.combine(t.today, time(0), zone)
    clock = {"now": midnight - timedelta(seconds=1)}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"].astimezone(tz)

    monkeypatch.setattr(payments, "datetime", Clock)
    monkeypatch.setattr(dayclose, "_now", lambda: clock["now"].astimezone(UTC))
    pay = {
        "patient_id": t.scene.patient.id,
        "modes": [{"payment_mode_id": t.scene.cash.id, "amount": "10.00"}],
    }
    before = ok(t.post(f"{API}/payments", pay), 201)
    spent = ok(t.spend("4.00"), 201)
    assert before["paid_on"] == spent["spent_on"] == t.yesterday.isoformat()
    assert error(t.close("0.00", on=t.today), 422, "invalid_value")["field"] == "date"  # today has not come
    clock["now"] = midnight
    after = ok(t.post(f"{API}/payments", pay), 201)
    assert after["paid_on"] == t.today.isoformat()
    assert error(t.close("10.00"), 409, "earlier_day_open")["details"] == {"date": t.yesterday.isoformat()}
    closed = ok(t.close("6.00", on=t.yesterday), 201)
    assert (closed["collected"], closed["expenses"], closed["difference"]) == ("10.00", "4.00", "0.00")
    ok(t.post(f"{API}/payments", pay), 201)  # today still takes money
    assert ok(t.close("20.00"), 201)["collected"] == "20.00"
