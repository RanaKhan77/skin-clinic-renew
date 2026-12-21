"""Supplier payments, allocations and cancel (F-14-T3; task #89; Master PRD F-14-T03; PRD #86 req. 6;
REQ-PHA-009; tech spec #86 §Architecture supplier payments and the ledger, §Contracts payment routes,
lock order, §Testing T3).

AC2 (adversarial, money): a payment across several invoices, part and full; the unapplied balance on
account and its later allocation; over-allocation (beyond an invoice's outstanding or beyond the
payment) refused, also under two simultaneous payments on one invoice; another supplier's, branch's or
organisation's invoice refused; cancel releases the allocations and reverses the ledger; number from
the ``supplier_payment`` series; idempotent; stale version 409. Every name, number and amount is
invented (inv#8).
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.masters.models.lists import PaymentMode
from app.modules.pharmacy import payments, rules
from app.modules.pharmacy.models import SupplierInvoice, SupplierPayment, SupplierPaymentAllocation
from app.modules.pharmacy.payment_schemas import AllocationIn, PaymentIn
from tests.appointments_support import error, ok
from tests.conftest import sign_in
from tests.journeys_support import own_session, race
from tests.supplier_support import BRANCH_HEADER, SP, SupplierScene, committed_invoice, key, make_scene

D = Decimal
PAYMENT_MONEY = ("amount", "allocated", "unapplied")


@pytest.fixture
def s(client, db, world) -> SupplierScene:
    return make_scene(client, db, world)


def _payments(s: SupplierScene) -> list[SupplierPayment]:
    s.db.expire_all()
    return list(s.db.scalars(select(SupplierPayment).order_by(SupplierPayment.id)))


def _allocations(s: SupplierScene, payment_id: int) -> list[SupplierPaymentAllocation]:
    s.db.expire_all()
    return list(
        s.db.scalars(
            select(SupplierPaymentAllocation)
            .where(SupplierPaymentAllocation.supplier_payment_id == payment_id)
            .order_by(SupplierPaymentAllocation.id)
        )
    )


def _active(s: SupplierScene, payment_id: int) -> dict[int, Decimal]:
    return {a.supplier_invoice_id: a.amount for a in _allocations(s, payment_id) if a.is_active}


# --- A payment across several invoices -------------------------------------------------------------


def test_a_payment_across_several_invoices_part_and_full_with_the_rest_on_account(s: SupplierScene):
    one, two = s.saved(), s.saved()  # 280.00 each
    pay = s.paid("500.00", (one, "280.00"), (two, "150.00"))
    assert (pay["amount"], pay["allocated"], pay["unapplied"]) == ("500.00", "430.00", "70.00")
    for name in PAYMENT_MONEY:
        assert isinstance(pay[name], str), name
    assert all(isinstance(a["amount"], str) for a in pay["allocations"])
    assert pay["payment_number"].startswith(f"{s.a1.code}/SP/")
    assert pay["status"] == rules.SAVED and pay["supplier_id"] == s.sup_in.id
    assert _active(s, pay["id"]) == {one["id"]: D("280.00"), two["id"]: D("150.00")}
    entries = [e for e in s.ledger_rows() if e.entry_type == "payment"]
    assert [(e.debit, e.credit, e.supplier_payment_id, e.entry_date) for e in entries] == [
        (D("0"), D("500.00"), pay["id"], s.today)
    ]
    body = ok(s.supplier_ledger())
    open_ids = {i["id"]: i for i in body["open_invoices"]}
    assert one["id"] not in open_ids  # paid in full
    assert (open_ids[two["id"]]["outstanding"], open_ids[two["id"]]["status"]) == ("130.00", rules.PART_PAID)
    assert body["credit_on_account"] == "70.00"
    assert body["balance"] == "60.00"  # 560.00 owed - 500.00 paid


def test_payment_numbers_follow_the_series(s: SupplierScene):
    first, second = s.paid("10.00"), s.paid("10.00")
    assert (
        int(second["payment_number"].rsplit("/", 1)[1]) == int(first["payment_number"].rsplit("/", 1)[1]) + 1
    )


def test_unapplied_balance_is_allocated_later(s: SupplierScene):
    invoice = s.saved()
    pay = s.paid("100.00")
    assert (pay["allocated"], pay["unapplied"], pay["allocations"]) == ("0.00", "100.00", [])
    later = ok(s.allocate(pay, (invoice, "60.00")))["payment"]
    assert (later["allocated"], later["unapplied"]) == ("60.00", "40.00")
    assert later["version"] > pay["version"]
    # A second allocation to the same invoice adds to it; the earlier row is kept, inactive.
    again = ok(s.allocate(later, (invoice, "40.00")))["payment"]
    assert (again["allocated"], again["unapplied"]) == ("100.00", "0.00")
    assert _active(s, pay["id"]) == {invoice["id"]: D("100.00")}
    assert len(_allocations(s, pay["id"])) == 2
    assert s.open_invoice(invoice["id"])["outstanding"] == "180.00"
    # Nothing left on the payment.
    e = error(s.allocate(again, (invoice, "0.01")), 422, "allocation_exceeds_payment")
    assert e["field"] == "allocations"
    # The ledger holds only the payment's own credit: an allocation moves no money.
    assert [e.entry_type for e in s.ledger_rows()] == ["invoice", "payment"]


def test_later_allocation_with_a_stale_version_is_refused(s: SupplierScene):
    invoice = s.saved()
    pay = s.paid("100.00")
    ok(s.allocate(pay, (invoice, "10.00")))
    error(s.allocate(pay, (invoice, "10.00")), 409, "stale_record")
    missing = s.client.post(
        f"{SP}/{pay['id']}/allocations", json={"allocations": []}, headers={**s.pharmacist, **key()}
    )
    error(missing, 422, "version_required")
    assert _active(s, pay["id"]) == {invoice["id"]: D("10.00")}


# --- Over-allocation and foreign invoices refused --------------------------------------------------


def test_over_allocation_is_refused_and_saves_nothing(s: SupplierScene):
    one, two = s.saved(), s.saved()
    e = error(s.pay(s.pay_body("500.00", (one, "280.01"))), 422, "allocation_exceeds_outstanding")
    assert e["field"] == "allocations[0].amount"
    e = error(
        s.pay(s.pay_body("300.00", (one, "200.00"), (two, "100.01"))), 422, "allocation_exceeds_payment"
    )
    assert e["field"] == "allocations"
    e = error(s.pay(s.pay_body("300.00", (one, "10.00"), (one, "10.00"))), 422, "invalid_value")
    assert e["field"] == "allocations[1].invoice_id"
    e = error(s.pay(s.pay_body("300.00", (one, "0"))), 422, "invalid_value")
    assert e["field"] == "allocations[0].amount"
    assert _payments(s) == []
    assert [e.entry_type for e in s.ledger_rows()] == ["invoice", "invoice"]
    # A part payment leaves less to allocate: the rest of the outstanding only.
    s.paid("200.00", (one, "200.00"))
    e = error(s.pay(s.pay_body("100.00", (one, "80.01"))), 422, "allocation_exceeds_outstanding")
    assert e["field"] == "allocations[0].amount"
    s.paid("80.00", (one, "80.00"))
    # A return's applied credit lowers the outstanding too.
    s.returned(two, "1")  # 23.33 applied (one of 12 units at average cost, to the paisa)
    error(s.pay(s.pay_body("300.00", (two, "256.68"))), 422, "allocation_exceeds_outstanding")
    s.paid("256.67", (two, "256.67"))


def test_another_suppliers_branchs_or_organisations_invoice_is_refused(s: SupplierScene, other_world):
    other_supplier = s.saved(supplier_id=s.sup_out.id)
    e = error(s.pay(s.pay_body("100.00", (other_supplier, "10.00"))), 422, "invalid_value")
    assert e["field"] == "allocations[0].invoice_id"
    other_branch = ok(s.save(s.body(), headers={**s.admin, BRANCH_HEADER: str(s.a2.id)}), 201)["invoice"]
    e = error(s.pay(s.pay_body("100.00", (other_branch, "10.00"))), 422, "invalid_value")
    assert e["field"] == "allocations[0].invoice_id"
    # The administrator at the first branch cannot apply a payment to the second branch's invoice either.
    e = error(
        s.pay(
            s.pay_body("100.00", (other_branch, "10.00")), headers={**s.admin, BRANCH_HEADER: str(s.a1.id)}
        ),
        422,
        "invalid_value",
    )  # fmt: skip
    outsider = sign_in(s.client, other_world.users["admin"].username)
    mine = s.saved()
    e = error(s.pay(s.pay_body("100.00", (mine, "10.00")), headers=outsider), 422, "invalid_value")
    assert e["field"] == "supplier_id"
    # Later allocation: the same refusals.
    pay = s.paid("100.00")
    e = error(s.allocate(pay, (other_supplier, "10.00")), 422, "invalid_value")
    assert e["field"] == "allocations[0].invoice_id"
    error(s.allocate(pay, (other_branch, "10.00")), 422, "invalid_value")
    assert _payments(s)[0].id == pay["id"] and len(_payments(s)) == 1


def test_a_cancelled_invoice_is_refused(s: SupplierScene):
    gone = s.saved()
    ok(s.cancel(gone), 200)
    error(s.pay(s.pay_body("100.00", (gone, "10.00"))), 409, "invoice_cancelled")
    pay = s.paid("100.00")
    error(s.allocate(pay, (gone, "10.00")), 409, "invoice_cancelled")


def test_payment_values_are_checked(s: SupplierScene):
    closed = PaymentMode(organisation_id=s.org, name="Invented Closed Mode", is_active=False)
    s.db.add(closed)
    s.db.flush()
    cases = [
        ({"paid_on": (s.today + timedelta(days=1)).isoformat()}, "invalid_value", "paid_on"),
        ({"payment_mode_id": closed.id}, "invalid_value", "payment_mode_id"),
        ({"amount": "0"}, "invalid_value", "amount"),
        ({"amount": "10.001"}, "invalid_value", "amount"),
        ({"amount": None}, "required", "amount"),
        ({"supplier_id": None}, "required", "supplier_id"),
        ({"payment_mode_id": None}, "required", "payment_mode_id"),
        ({"paid_on": None}, "required", "paid_on"),
    ]
    for over, code, field in cases:
        body = s.pay_body("100.00")
        body.update(over)
        e = error(s.pay(body), 422, code)
        assert e["field"] == field, (over, e)
    assert _payments(s) == []


def test_an_inactive_supplier_can_still_be_paid(s: SupplierScene):
    invoice = s.saved()
    s.sup_in.is_active = False
    s.db.flush()
    pay = s.paid("50.00", (invoice, "50.00"))
    assert pay["allocated"] == "50.00"


# --- Cancel ----------------------------------------------------------------------------------------


def test_cancel_releases_the_allocations_and_reverses_the_ledger(s: SupplierScene):
    invoice = s.saved()
    pay = s.paid("300.00", (invoice, "280.00"))
    error(s.cancel(invoice), 409, "invoice_has_payments")
    done = ok(s.cancel_payment(pay))["payment"]
    assert done["status"] == rules.CANCELLED
    assert done["cancelled_reason"] == "Invented: paid twice by mistake" and done["cancelled_at"]
    assert (done["allocated"], done["unapplied"]) == ("0.00", "0.00")
    assert _active(s, pay["id"]) == {}
    assert len(_allocations(s, pay["id"])) == 1  # kept, inactive (inv#5)
    entries = [(e.entry_type, e.debit, e.credit) for e in s.ledger_rows()]
    assert entries == [
        ("invoice", D("280.00"), D("0")),
        ("payment", D("0"), D("300.00")),
        ("payment_cancel", D("300.00"), D("0")),
    ]  # fmt: skip
    assert s.open_invoice(invoice["id"])["outstanding"] == "280.00"
    body = ok(s.supplier_ledger())
    assert (body["balance"], body["credit_on_account"]) == ("280.00", "0.00")
    # Released: the invoice may now be cancelled (T2's rule reads the real allocation rows).
    ok(s.cancel(invoice), 200)


def test_cancel_twice_stale_or_allocate_after_cancel_is_refused(s: SupplierScene):
    invoice = s.saved()
    pay = s.paid("100.00")
    e = error(s.cancel_payment(pay, reason=" "), 422, "required")
    assert e["field"] == "reason"
    moved = ok(s.allocate(pay, (invoice, "10.00")))["payment"]
    error(s.cancel_payment(pay), 409, "stale_record")
    done = ok(s.cancel_payment(moved))["payment"]
    error(s.cancel_payment(done), 409, "payment_cancelled")
    error(s.allocate(done, (invoice, "10.00")), 409, "payment_cancelled")
    assert [e.entry_type for e in s.ledger_rows()] == ["invoice", "payment", "payment_cancel"]


def test_one_idempotency_key_makes_one_payment_and_one_cancel(s: SupplierScene):
    invoice = s.saved()
    body = s.pay_body("100.00", (invoice, "100.00"))
    idem = key()
    first = ok(s.pay(body, idem=idem), 201)["payment"]
    replay = s.pay(body, idem=idem)
    assert replay.status_code == 201 and replay.headers.get("Idempotent-Replay") == "true"
    assert replay.json() == {"payment": first}
    assert all(isinstance(replay.json()["payment"][n], str) for n in PAYMENT_MONEY)
    assert len(_payments(s)) == 1
    cancel_key = key()
    ok(s.cancel_payment(first, idem=cancel_key))
    again = s.cancel_payment(first, idem=cancel_key)
    assert again.status_code == 200 and again.headers.get("Idempotent-Replay") == "true"
    assert [e.entry_type for e in s.ledger_rows()] == ["invoice", "payment", "payment_cancel"]


# --- Permissions, list and isolation ---------------------------------------------------------------


def test_permissions_and_list(s: SupplierScene):
    invoice = s.saved()
    body = s.pay_body("100.00", (invoice, "100.00"))
    error(s.pay(body, headers=s.manager), 403, "forbidden")
    error(s.pay(body, headers=s.desk), 403, "forbidden")
    pay = s.paid("100.00", (invoice, "100.00"))
    error(s.allocate(pay, (invoice, "1.00"), headers=s.manager), 403, "forbidden")
    error(s.cancel_payment(pay, headers=s.manager), 403, "forbidden")
    listed = ok(s.client.get(SP, headers=s.manager))  # pharmacy.view
    assert [p["id"] for p in listed["items"]] == [pay["id"]] and listed["total"] == 1
    assert listed["items"][0]["allocations"][0]["invoice_id"] == invoice["id"]
    assert listed["items"][0]["allocations"][0]["entry_number"] == invoice["entry_number"]
    error(s.client.get(SP, headers=s.desk), 403, "forbidden")


def test_another_branch_or_organisation_answers_not_found(s: SupplierScene, other_world):
    theirs = ok(s.pay(s.pay_body("50.00"), headers={**s.admin, BRANCH_HEADER: str(s.a2.id)}), 201)["payment"]
    error(s.cancel_payment(theirs), 404, "not_found")
    error(s.allocate(theirs), 404, "not_found")
    outsider = sign_in(s.client, other_world.users["admin"].username)
    mine = s.paid("50.00")
    error(s.cancel_payment(mine, headers=outsider), 404, "not_found")
    assert ok(s.client.get(SP, headers=outsider))["items"] == []
    # The pharmacist of the first branch does not see the second branch's payment.
    assert [p["id"] for p in ok(s.client.get(SP, headers=s.pharmacist))["items"]] == [mine["id"]]


# --- Two simultaneous payments on one invoice (two real sessions) ----------------------------------


def test_two_simultaneous_payments_cannot_over_allocate_one_invoice(engine):
    with committed_invoice(engine) as c:  # the invoice is 56.00

        def pay_forty(session: Session) -> int:
            body = PaymentIn(
                supplier_id=c.supplier_id, paid_on=date.today() - timedelta(days=1),
                payment_mode_id=c.mode_id,
                amount=D("40.00"), allocations=[AllocationIn(invoice_id=c.invoice_id, amount=D("40.00"))],
            )  # fmt: skip
            return int(payments.record(session, c.actor, body)["payment"]["id"])

        first, second, waited, _ = race(engine, c, pay_forty, pay_forty)
        assert first == "ok"
        assert waited, "the second payment did not wait for the first one's invoice lock"
        assert second == "allocation_exceeds_outstanding"
        with own_session(engine) as check:
            allocated = check.scalar(
                select(func.coalesce(func.sum(SupplierPaymentAllocation.amount), 0)).where(
                    SupplierPaymentAllocation.supplier_invoice_id == c.invoice_id,
                    SupplierPaymentAllocation.is_active.is_(True),
                )
            )
            assert allocated == D("40.00")
            invoice = check.get(SupplierInvoice, c.invoice_id)
            assert invoice is not None and invoice.grand_total == D("56.00")
