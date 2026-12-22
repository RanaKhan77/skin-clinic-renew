"""Refunds against a bill and the refund note print (F-11-T4; task #99; Master PRD F-11-T03, F-11-T06 part;
PRD #95 req. 15, 16; REQ-BIL-005 (refund); PO decision 5; Open architecture decision 8; §10.1.7; tech spec #95
§Architecture, Refunds, §Contracts routes, §Testing T4).

AC3 a refund by the holder of the approve-refunds right with a reason; without the right 403, without a
reason 422, over what was received 409, outside ``billing.refund_limit_days`` 409 and an empty limit
allowed; a repeated click gives one refund; two simultaneous refunds (two real sessions) never exceed what
was received; a part refund leaves a balance due and a full refund leaves the bill Unpaid; the refund note
names the approver. AC4 the refund note's print data in the §10.1.7 order, its number from the receipt
series in the same transaction, and isolation. Every name, number and amount is invented (inv#8).
"""

import uuid
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic
from app.modules.billing import payments, refunds
from app.modules.billing.models import Bill, Refund
from app.modules.patients.models import PatientLedger
from tests.appointments_support import counters, error, ok
from tests.billing_factory import make_bill, make_close, make_payment, make_scene
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session, race
from tests.test_billing_bills import _committed
from tests.test_billing_payments import _committed_bill

D = Decimal
API = "/api/v1/billing"
PRINTS = f"{API}/prints"
REASON = "Invented refund reason"
_SEEDS = iter(range(800, 900))


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@pytest.fixture
def scene(db, world):
    return make_scene(db, world)


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def refund(client, headers, bill, amount="300.00", idem=None, **over: Any):
    body: dict[str, Any] = {"amount": amount, "payment_mode_id": over.pop("mode", None), "reason": REASON}
    body.update(over)
    return client.post(f"{API}/bills/{bill.id}/refunds", json=body, headers={**headers, **(idem or key())})


def paid_bill(scene, **kw) -> Bill:
    """A 1,770.00 bill paid in full in Cash."""
    bill = make_bill(scene, **kw)
    make_payment(scene, D("1770.00"), bill=bill)
    return bill


def fresh(scene, bill: Bill) -> Bill:
    scene.db.expire_all()
    found = scene.db.get(Bill, bill.id)
    assert found is not None
    return found


def user(client, scene, *roles: str) -> dict[str, str]:
    name = f"inv.{uuid.uuid4().hex[:10]}"
    Synthetic(scene.db, seed=next(_SEEDS)).user(
        scene.world.organisation,
        name,
        PASSWORD,
        roles=[scene.world.roles[r] for r in roles],
        branches=[scene.branch],
    )
    return sign_in(client, name)


def count(scene) -> int:
    """The refunds of the scene's organisation."""
    query = select(func.count()).select_from(Refund).where(Refund.organisation_id == scene.org)
    return int(scene.db.scalar(query) or 0)


# --- AC3: the right, the reason, the amount and the window -----------------------------------------------


def test_a_part_refund_by_the_right_holder_leaves_a_balance_due(client, admin, scene):
    bill = paid_bill(scene)
    made = ok(refund(client, admin, bill, mode=scene.cash.id), 201)
    assert made["amount"] == "300.00" and "/RC/" in made["refund_number"]
    assert made["bill"] == {"id": bill.id, "status": "part_paid", "balance": "300.00",
                            "version": fresh(scene, bill).version}  # fmt: skip
    row = scene.db.get(Refund, made["id"])
    assert row is not None
    assert (row.amount, row.reason, row.approved_by) == (D("300.00"), REASON, scene.actor.user_id)
    assert (row.payment_mode_id, row.refunded_on) == (scene.cash.id, scene.today())
    stored = fresh(scene, bill)
    assert (stored.refunded_amount, stored.status, stored.settled_by, stored.settled_at) == (
        D("300.00"), "part_paid", None, None
    )  # fmt: skip
    posted = scene.db.scalars(select(PatientLedger).where(PatientLedger.refund_id == made["id"])).all()
    assert [(e.entry_kind, e.amount) for e in posted] == [("refund", D("300.00"))]


def test_a_full_refund_leaves_the_bill_unpaid_for_a_cancel(client, admin, scene):
    bill = paid_bill(scene)
    made = ok(refund(client, admin, bill, "1770.00", mode=scene.cash.id), 201)
    assert (made["bill"]["status"], made["bill"]["balance"]) == ("unpaid", "1770.00")
    error(refund(client, admin, bill, "0.01", mode=scene.cash.id), 409, "refund_over_received")


def test_a_refund_needs_the_approve_refunds_right(client, scene):
    bill = paid_bill(scene)
    reception = user(client, scene, "reception")
    assert refund(client, reception, bill, mode=scene.cash.id).status_code == 403
    manager = user(client, scene, "manager")
    made = ok(refund(client, manager, bill, mode=scene.cash.id), 201)
    approved = scene.db.get(Refund, made["id"])
    assert approved is not None and approved.approved_by != scene.actor.user_id
    assert count(scene) == 1


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_a_refund_without_a_reason_is_refused_before_anything(client, admin, scene, reason):
    bill = paid_bill(scene)
    before = counters(scene.db)
    body = error(refund(client, admin, bill, mode=scene.cash.id, reason=reason), 422, "required")
    assert body["field"] == "reason"
    assert count(scene) == 0 and counters(scene.db) == before


def test_a_refund_over_what_was_received_is_refused(client, admin, scene):
    bill = make_bill(scene)
    make_payment(scene, D("500.00"), bill=bill)
    before = counters(scene.db)
    error(refund(client, admin, bill, "500.01", mode=scene.cash.id), 409, "refund_over_received")
    ok(refund(client, admin, bill, "200.00", mode=scene.cash.id), 201)
    error(refund(client, admin, bill, "300.01", mode=scene.cash.id), 409, "refund_over_received")
    unpaid = make_bill(scene)
    error(refund(client, admin, unpaid, "1.00", mode=scene.cash.id), 409, "refund_over_received")
    error(refund(client, admin, bill, "0.00", mode=scene.cash.id), 422, "invalid_value")
    error(refund(client, admin, bill, 10, mode=scene.cash.id), 422, "invalid_value")
    assert count(scene) == 1 and counters(scene.db) != before


def test_the_refund_limit_days_and_an_empty_limit(client, admin, scene, set_setting):
    old = paid_bill(scene, bill_date=scene.today() - timedelta(days=400))
    ok(refund(client, admin, old, "10.00", mode=scene.cash.id), 201)  # no limit set: allowed
    set_setting("billing.refund_limit_days", 30, organisation_id=scene.org)
    late = paid_bill(scene, bill_date=scene.today() - timedelta(days=31))
    body = error(refund(client, admin, late, "10.00", mode=scene.cash.id), 409, "refund_window_passed")
    assert "30 days" in body["message"]
    edge = paid_bill(scene, bill_date=scene.today() - timedelta(days=30))
    ok(refund(client, admin, edge, "10.00", mode=scene.cash.id), 201)


def test_a_refund_needs_a_usable_mode_and_its_reference(client, admin, scene):
    bill = paid_bill(scene)
    assert error(refund(client, admin, bill), 422, "required")["field"] == "payment_mode_id"
    needs = error(refund(client, admin, bill, mode=scene.card.id), 422, "required")
    assert needs["field"] == "reference"
    ok(refund(client, admin, bill, "100.00", mode=scene.card.id, reference="4321"), 201)
    scene.card.is_active = False
    scene.db.flush()
    off = error(refund(client, admin, bill, mode=scene.card.id, reference="4321"), 422, "invalid_value")
    assert off["field"] == "payment_mode_id"
    assert error(refund(client, admin, bill, None, mode=scene.cash.id), 422, "required")["field"] == "amount"


def test_a_cancelled_bill_a_closed_day_and_another_branch_are_refused(client, admin, scene):
    bill = paid_bill(scene)
    cancelled = make_bill(scene)
    cancelled.status, cancelled.cancel_reason = "cancelled", "Invented slip"
    cancelled.cancelled_by, cancelled.cancelled_at = scene.actor.user_id, bill.billed_at
    scene.db.flush()
    error(refund(client, admin, cancelled, "1.00", mode=scene.cash.id), 409, "bill_cancelled")
    elsewhere = make_bill(scene, visit=scene.new_visit(branch=scene.other_branch))
    error(refund(client, admin, elsewhere, "1.00", mode=scene.cash.id), 404, "not_found")
    make_close(scene)
    error(refund(client, admin, bill, "1.00", mode=scene.cash.id), 409, "day_closed")
    assert count(scene) == 0


def test_a_repeated_click_gives_one_refund(client, admin, scene):
    bill = paid_bill(scene)
    idem = key()
    first = refund(client, admin, bill, idem=idem, mode=scene.cash.id)
    again = refund(client, admin, bill, idem=idem, mode=scene.cash.id)
    assert (first.status_code, again.status_code) == (201, 201) and first.json() == again.json()
    assert count(scene) == 1 and fresh(scene, bill).refunded_amount == D("300.00")
    assert isinstance(first.json()["bill"]["balance"], str)


def test_two_simultaneous_refunds_never_return_more_than_was_received(engine):
    with _committed(engine) as cm:
        bill_id, patient_id, cash = _committed_bill(engine, cm)
        with own_session(engine) as s:
            s.info["actor"] = cm.actor
            body = payments.PaymentIn.model_validate(
                {
                    "patient_id": patient_id,
                    "modes": [{"payment_mode_id": cash, "amount": "1180.00"}],
                    "allocations": [{"bill_id": bill_id, "amount": "1180.00"}],
                }
            )
            payments.create_payment(s, cm.actor, body)
            s.commit()
        wanted = refunds.RefundIn.model_validate(
            {"amount": "700.00", "payment_mode_id": cash, "reason": REASON}
        )

        def take(session: Session) -> dict[str, Any]:
            return refunds.create_refund(session, cm.actor, bill_id, wanted)

        first, second, waited, _ = race(engine, cm, take, take)
        assert (first, second, waited) == ("ok", "refund_over_received", True)
        with own_session(engine) as check:
            bill = check.get(Bill, bill_id)
            assert bill is not None and (bill.refunded_amount, bill.status) == (D("700.00"), "part_paid")
            assert (
                check.scalar(select(func.count()).select_from(Refund).where(Refund.bill_id == bill_id)) == 1
            )


# --- AC4: the refund note print and isolation ------------------------------------------------------------


def _print(client, headers, document_id, expect=200):
    r = client.post(
        PRINTS, json={"kind": "refund_note", "id": document_id, "purpose": "print"}, headers=headers
    )
    assert r.status_code == expect, r.text
    return r.json()


def test_the_refund_note_names_the_bill_amount_reason_mode_and_approver(client, admin, scene):
    bill = paid_bill(scene)
    made = ok(refund(client, admin, bill, "300.00", mode=scene.card.id, reference="4321"), 201)
    data = _print(client, admin, made["id"])
    assert (data["kind"], data["title"], data["copy_number"], data["document_id"]) == (
        "refund_note", "REFUND NOTE", 1, made["id"]
    )  # fmt: skip
    assert data["refund"]["refund_number"] == made["refund_number"]
    assert data["refund"]["date"] == scene.today().isoformat()
    assert data["bill"] == {"bill_number": bill.bill_number, "bill_date": bill.bill_date.isoformat(),
                            "total": "1770.00"}  # fmt: skip
    assert (data["amount"], data["total_in_words"]) == ("300.00", "Rupees Three Hundred Only")
    assert (data["reason"], data["mode"], data["reference"]) == (REASON, "Invented Card", "4321")
    assert data["approved_by"]["name"] == scene.world.users["admin"].full_name
    assert data["patient"]["full_name"] == "Invented Patient Zero"
    assert data["footer"]["computer_generated"] == "This is a computer-generated document."
    assert _print(client, admin, made["id"])["duplicate"] is True


def test_another_organisations_refund_and_bill_answer_not_found(client, admin, scene, other_world):
    bill = paid_bill(scene)
    made = ok(refund(client, admin, bill, mode=scene.cash.id), 201)
    outsider = sign_in(client, other_world.users["admin"].username)
    _print(client, outsider, made["id"], expect=404)
    error(refund(client, outsider, bill, "1.00", mode=scene.cash.id), 404, "not_found")
    assert count(scene) == 1
