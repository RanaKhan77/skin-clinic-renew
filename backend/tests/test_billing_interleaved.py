"""Interleaved money writes of one patient, with two real sessions (F-11-T4; review of #99, F1 and F2; tech
spec #95 §Security implications, money integrity).

F1: a refund or a cancel takes the patient before the bill, as every billing write does, so it never
deadlocks with a payment: the first session is paused **inside** the service, holding what it holds there,
until the second one waits on a lock; then both run to the end and each succeeds or gets its documented
refusal. F2: a receipt's "balance after" is what the payment itself answered, whichever transaction began
first. Every committed row is removed by ``_committed``. All names and amounts are invented (inv#8).
"""

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic
from app.modules.billing import access, changes, payments, prints, refunds
from app.modules.billing.models import Bill, Payment, Refund
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from tests.appointments_support import close_patient, error, ok
from tests.billing_factory import make_bill, make_payment, make_scene
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import _attempt, own_session
from tests.test_billing_bills import _committed
from tests.test_billing_payments import _committed_bill

D = Decimal
REASON = "Invented interleaved reason"
WAIT = 15.0
Action = Callable[[Session], Any]


@dataclass
class Desk:
    """The committed bill of 1,180.00, its patient and the actions on it."""

    engine: Any
    actor: Any
    bill_id: int
    patient_id: int
    cash: int
    procedure_id: int

    def pay(self, amount: str, applied: str | None = None, *, bill: bool = True) -> Action:
        body = payments.PaymentIn.model_validate(
            {
                "patient_id": self.patient_id,
                "modes": [{"payment_mode_id": self.cash, "amount": amount}],
                "allocations": [{"bill_id": self.bill_id, "amount": applied or amount}] if bill else [],
            }
        )
        return lambda s: payments.create_payment(s, self.actor, body)

    def apply(self, payment: dict[str, Any], amount: str) -> Action:
        body = payments.ApplyIn.model_validate(
            {"version": payment["version"], "allocations": [{"bill_id": self.bill_id, "amount": amount}]}
        )
        return lambda s: payments.apply_on_account(s, self.actor, payment["id"], body)

    def refund(self, amount: str) -> Action:
        body = refunds.RefundIn.model_validate(
            {"amount": amount, "payment_mode_id": self.cash, "reason": REASON}
        )
        return lambda s: refunds.create_refund(s, self.actor, self.bill_id, body)

    def cancel(self) -> Action:
        body = changes.BillCancelIn(version=self.bill().version, reason=REASON)
        return lambda s: changes.cancel_bill(s, self.actor, self.bill_id, body)

    def edit(self) -> Action:
        line = {"procedure_master_id": self.procedure_id, "quantity": "2"}
        body = changes.BillEditIn(version=self.bill().version, reason=REASON, lines=[line])
        return lambda s: changes.edit_bill(s, self.actor, self.bill_id, body)

    def run(self, action: Action) -> Any:
        """``action`` in a transaction of its own, committed."""
        with own_session(self.engine) as s:
            s.info["actor"] = self.actor
            made = action(s)
            s.commit()
            return made

    def bill(self) -> Bill:
        with own_session(self.engine) as s:
            found = s.get(Bill, self.bill_id)
            assert found is not None
            s.expunge(found)
            return found

    def balances(self, payment_id: int) -> list[str]:
        """The balance after each allocation, as the payment's receipt prints it."""
        with own_session(self.engine) as s:
            payment, patient = s.get(Payment, payment_id), s.get(Patient, self.patient_id)
            assert payment is not None and patient is not None
            return [
                b["balance_after"] for b in prints._receipt_data(s, self.actor, payment, patient, 1)["bills"]
            ]


@pytest.fixture
def desk(engine, monkeypatch):
    # The cancel's own audit event is left out here (tests/test_billing_changes.py checks it): the audit log
    # is append-only, so a committed row would keep the invented organisation. It touches no patient or bill.
    monkeypatch.setattr(changes, "record_event", lambda *args, **kwargs: None)
    with _committed(engine) as cm:
        bill_id, patient_id, cash = _committed_bill(engine, cm)
        yield Desk(engine, cm.actor, bill_id, patient_id, cash, cm.procedure_id)


def interleave(
    desk: Desk, monkeypatch, where: tuple[Any, str], first: Action, second: Action
) -> tuple[str, str]:
    """Run ``first`` until it returns from the function ``where`` (holding the locks it has by then), start
    ``second`` and let it run until it waits on a lock, then let ``first`` go on. Each side commits as soon
    as it is done. Returns both outcomes (``ok``, an error code or the database's error)."""
    reached, go = threading.Event(), threading.Event()
    out: dict[str, str] = {}
    with own_session(desk.engine) as one, own_session(desk.engine) as two:
        one.info["actor"] = two.info["actor"] = desk.actor
        module, name = where
        real = getattr(module, name)

        def paused(db: Session, *args: Any, **kwargs: Any) -> Any:
            found = real(db, *args, **kwargs)
            if db is one and not reached.is_set():
                reached.set()
                assert go.wait(WAIT)
            return found

        monkeypatch.setattr(module, name, paused)
        pid = two.scalar(text("SELECT pg_backend_pid()"))
        two.rollback()

        def run(label: str, session: Session, action: Action) -> None:
            outcome, _ = _attempt(lambda: action(session))
            if outcome == "ok":
                outcome, _ = _attempt(session.commit)
            session.rollback()
            out[label] = outcome

        a = threading.Thread(target=run, args=("first", one, first), daemon=True)
        b = threading.Thread(target=run, args=("second", two, second), daemon=True)
        waited = False
        a.start()
        try:
            assert reached.wait(WAIT), f"the first request never reached {name}"
            b.start()
            deadline = time.monotonic() + WAIT
            with desk.engine.connect() as watcher:
                while not waited and b.is_alive() and time.monotonic() < deadline:
                    kind = watcher.scalar(
                        text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid}
                    )
                    watcher.rollback()
                    waited = kind == "Lock"
                    time.sleep(0.02)
        finally:
            go.set()
            a.join(WAIT)
            if b.ident is not None:
                b.join(WAIT)
        assert waited, "the two requests never met on a lock"
        assert not a.is_alive() and not b.is_alive(), "a request never finished"
    return out["first"], out["second"]


BILL_HELD = (access, "bills_for_write")
PATIENT_HELD = (patients, "lock_patients")
NUMBER_HELD = (refunds, "next_number")


# --- F1: one lock order, no deadlock -------------------------------------------------------------------


def test_a_refund_holding_the_bill_and_a_payment_to_it_both_go_through(desk, monkeypatch):
    desk.run(desk.pay("500.00"))
    assert interleave(desk, monkeypatch, BILL_HELD, desk.refund("100.00"), desk.pay("200.00")) == ("ok", "ok")
    bill = desk.bill()
    assert (bill.allocated_amount, bill.refunded_amount) == (D("700.00"), D("100.00"))


def test_a_payment_holding_the_patient_and_a_refund_of_its_bill_both_go_through(desk, monkeypatch):
    desk.run(desk.pay("500.00"))
    found = interleave(desk, monkeypatch, PATIENT_HELD, desk.pay("200.00"), desk.refund("100.00"))
    assert found == ("ok", "ok")
    bill = desk.bill()
    assert (bill.allocated_amount, bill.refunded_amount) == (D("700.00"), D("100.00"))


def test_a_refund_holding_the_receipt_counter_and_an_on_account_payment_both_go_through(desk, monkeypatch):
    desk.run(desk.pay("500.00"))
    second = desk.pay("50.00", bill=False)
    assert interleave(desk, monkeypatch, NUMBER_HELD, desk.refund("100.00"), second) == ("ok", "ok")
    with own_session(desk.engine) as s:
        org = desk.actor.organisation_id
        numbers = [
            *s.scalars(select(Payment.receipt_number).where(Payment.organisation_id == org)),
            *s.scalars(select(Refund.refund_number).where(Refund.organisation_id == org)),
        ]
    assert sorted(n.rsplit("/", 1)[-1] for n in numbers) == ["00001", "00002", "00003"]


def test_a_refund_holding_the_bill_and_on_account_money_applied_to_it_both_go_through(desk, monkeypatch):
    paid = desk.run(desk.pay("800.00", "500.00"))
    found = interleave(desk, monkeypatch, BILL_HELD, desk.refund("100.00"), desk.apply(paid, "300.00"))
    assert found == ("ok", "ok")
    bill = desk.bill()
    assert (bill.allocated_amount, bill.refunded_amount) == (D("800.00"), D("100.00"))


def test_a_cancel_holding_the_bill_wins_and_the_payment_is_refused(desk, monkeypatch):
    found = interleave(desk, monkeypatch, BILL_HELD, desk.cancel(), desk.pay("200.00"))
    assert found == ("ok", "bill_cancelled")
    assert (desk.bill().status, desk.bill().allocated_amount) == ("cancelled", D("0.00"))


def test_a_payment_holding_the_patient_wins_and_the_cancel_is_refused(desk, monkeypatch):
    found = interleave(desk, monkeypatch, PATIENT_HELD, desk.pay("200.00"), desk.cancel())
    assert found == ("ok", "stale_record")
    assert (desk.bill().status, desk.bill().allocated_amount) == ("part_paid", D("200.00"))


def test_a_cancel_holding_the_bill_wins_and_the_edit_is_refused(desk, monkeypatch):
    found = interleave(desk, monkeypatch, BILL_HELD, desk.cancel(), desk.edit())
    assert found == ("ok", "stale_record")
    assert (desk.bill().status, desk.bill().edit_count) == ("cancelled", 0)


# --- F1: the patient's state refuses no refund or cancel; the patient's branch does (Verify R2) ---


@pytest.fixture
def scene(db, world):
    return make_scene(db, world)


def _headers(who: dict[str, str]) -> dict[str, str]:
    return {**who, "Idempotency-Key": uuid.uuid4().hex}


def test_a_bill_of_a_patient_closed_as_a_duplicate_is_still_refunded_and_cancelled(client, scene, world):
    admin = sign_in(client, world.users["admin"].username)
    bill = make_bill(scene)
    make_payment(scene, D("500.00"), bill=bill)
    close_patient(scene.db, scene.patient, scene.new_patient(), scene.actor.user_id)
    body = {"amount": "500.00", "payment_mode_id": scene.cash.id, "reason": REASON}
    done = ok(
        client.post(f"/api/v1/billing/bills/{bill.id}/refunds", json=body, headers=_headers(admin)), 201
    )
    cancel = {"version": done["bill"]["version"], "reason": REASON}
    ok(client.post(f"/api/v1/billing/bills/{bill.id}/cancel", json=cancel, headers=_headers(admin)))


def test_a_bill_here_of_a_patient_registered_at_a_branch_the_user_does_not_hold_is_not_found(
    client, scene, world
):
    """The patient's branch decides who may refund or cancel (Product Owner decision 2026-12-21): the same
    user, once given the patient's branch too, does both."""
    scene.patient.branch_id = scene.other_branch.id
    paid, unpaid = make_bill(scene), make_bill(scene)
    make_payment(scene, D("500.00"), bill=paid)
    gen = Synthetic(scene.db, seed=911)
    manager = [world.roles["manager"]]
    gen.user(world.organisation, "inv.here.only", PASSWORD, roles=manager, branches=[scene.branch])
    gen.user(world.organisation, "inv.holds.both", PASSWORD, roles=manager, branches=world.branches)
    body = {"amount": "500.00", "payment_mode_id": scene.cash.id, "reason": REASON}
    cancel = {"version": unpaid.version, "reason": REASON}
    refund_url, cancel_url = (
        f"/api/v1/billing/bills/{paid.id}/refunds",
        f"/api/v1/billing/bills/{unpaid.id}/cancel",
    )
    who = sign_in(client, "inv.here.only")
    error(client.post(refund_url, json=body, headers=_headers(who)), 404, "not_found")
    error(client.post(cancel_url, json=cancel, headers=_headers(who)), 404, "not_found")
    scene.db.expire_all()
    assert (paid.refunded_amount, unpaid.status) == (D("0.00"), "unpaid")
    both = {**sign_in(client, "inv.holds.both"), "X-Branch-Id": str(scene.branch.id)}
    ok(client.post(refund_url, json=body, headers=_headers(both)), 201)
    ok(client.post(cancel_url, json=cancel, headers=_headers(both)))


# --- F2: the receipt's balance is the one the payment left ---------------------------------------------


def _begun_earlier(desk: Desk, early: Action, inside: Action) -> tuple[Any, Any]:
    """``early``'s transaction begins, ``inside`` runs and commits in another session, then ``early`` runs."""
    with own_session(desk.engine) as s:
        s.info["actor"] = desk.actor
        s.scalar(text("SELECT now()"))
        done = desk.run(inside)
        made = early(s)
        s.commit()
    return made, done


def test_a_refund_committed_inside_the_payments_transaction_is_in_its_balance(desk):
    desk.run(desk.pay("500.00"))
    made, _ = _begun_earlier(desk, desk.pay("200.00"), desk.refund("100.00"))
    assert made["bills"][0]["balance"] == "580.00"
    assert desk.balances(made["id"]) == ["580.00"]


def test_a_payment_committed_inside_the_refunds_transaction_keeps_its_own_balance(desk):
    desk.run(desk.pay("500.00"))
    refunded, made = _begun_earlier(desk, desk.refund("100.00"), desk.pay("200.00"))
    assert (made["bills"][0]["balance"], refunded["bill"]["balance"]) == ("480.00", "580.00")
    assert desk.balances(made["id"]) == ["480.00"]


def test_on_account_money_applied_later_and_two_payments_each_keep_their_own_balance(desk):
    first = desk.run(desk.pay("800.00", "500.00"))  # 300.00 stays on account
    applied, _ = _begun_earlier(desk, desk.apply(first, "300.00"), desk.refund("100.00"))
    assert applied["bills"][0]["balance"] == "480.00"
    late, early = _begun_earlier(desk, desk.pay("30.00"), desk.pay("50.00"))
    assert (early["bills"][0]["balance"], late["bills"][0]["balance"]) == ("430.00", "400.00")
    desk.run(desk.refund("10.00"))
    assert desk.balances(first["id"]) == ["680.00", "480.00"]
    assert desk.balances(early["id"]) == ["430.00"] and desk.balances(late["id"]) == ["400.00"]


def test_the_balance_holds_when_the_clock_has_not_moved_on_or_was_set_back(desk):
    """The refund before the payment carries a time later than the clock now reads: the payment still
    comes after it."""
    desk.run(desk.pay("500.00"))
    refunded = desk.run(desk.refund("100.00"))
    with own_session(desk.engine) as s:
        ahead = datetime.now(UTC) + timedelta(hours=1)
        s.execute(update(Refund).where(Refund.id == refunded["id"]).values(created_at=ahead))
        s.commit()
    made = desk.run(desk.pay("200.00"))
    again = desk.run(desk.refund("50.00"))
    assert (made["bills"][0]["balance"], again["bill"]["balance"]) == ("580.00", "630.00")
    assert desk.balances(made["id"]) == ["580.00"]
