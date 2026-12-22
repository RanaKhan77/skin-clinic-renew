"""Payments with mode lines, allocations and on-account money, statuses, the outstanding list, the patient's
history and the receipt print (F-11-T4; task #99; Master PRD F-11-T03, F-11-T06 part; PRD #95 req. 10 to 12,
16; REQ-BIL-002 to REQ-BIL-004; AC-BIL-02; D-20; tech spec #95 §Architecture, Payments, §Contracts routes,
§Testing T4).

AC1 several modes with references, a part payment, a payment across two bills and on account, applying
on-account money later, the refusals, the statuses and who settled, a part-paid bill listed outstanding and
settled on a later day, the patient's history and the ledger; AC2 two simultaneous payments to one bill (two
real sessions) never over-apply it, a repeated click gives one payment and one receipt number, money answers
are strings; AC4 the receipt's print data in the §10.1.5 order from stored values, its number from the
receipt series in the same transaction, and another organisation's or branch's records answer 404. Every
name, number and amount is invented (inv#8).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic
from app.modules.auth.models import IdempotencyRequest
from app.modules.billing import bills, ledger, payments, rules
from app.modules.billing.models import Bill, DocumentPrint, Payment, PaymentAllocation, PaymentModeLine
from app.modules.billing.schemas import ProcedureBillIn, ProcedureLineIn
from app.modules.masters.models.lists import PaymentMode
from app.modules.patients.models import Patient, PatientLedger, Visit
from app.modules.settings.numbering import ensure_series
from tests.appointments_support import close_patient, counters, error, ok
from tests.billing_factory import BillingScene, Line, make_bill, make_close, make_payment, make_scene
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session, race
from tests.test_billing_bills import _committed

D = Decimal
API = "/api/v1/billing"
PAYMENTS = f"{API}/payments"
OUTSTANDING = f"{API}/outstanding"
PRINTS = f"{API}/prints"
SECRET = "Invented Quorvane payment note 4471"  # free text: never in an answer stored by run_once
_SEEDS = iter(range(700, 800))


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class P:
    client: Any
    scene: BillingScene
    admin: dict[str, str]

    @property
    def db(self) -> Session:
        return self.scene.db

    def cash(self, amount: str) -> dict[str, Any]:
        return {"payment_mode_id": self.scene.cash.id, "amount": amount}

    def card(self, amount: str, reference: str | None = "4321") -> dict[str, Any]:
        return {"payment_mode_id": self.scene.card.id, "amount": amount, "reference": reference}

    def pay(
        self,
        modes: list[dict[str, Any]],
        allocations: list[tuple[Bill, str]] = (),  # type: ignore[assignment]
        *,
        patient: Patient | None = None,
        headers: dict[str, str] | None = None,
        idem: dict[str, str] | None = None,
        **more: Any,
    ) -> Any:
        body = {
            "patient_id": (patient or self.scene.patient).id,
            "modes": modes,
            "allocations": [{"bill_id": bill.id, "amount": amount} for bill, amount in allocations],
            **more,
        }
        return self.client.post(PAYMENTS, json=body, headers={**(headers or self.admin), **(idem or key())})

    def apply(self, payment_id: int, version: int, allocations: list[tuple[Bill, str]], headers=None) -> Any:
        body = {"version": version, "allocations": [{"bill_id": b.id, "amount": a} for b, a in allocations]}
        return self.client.post(
            f"{PAYMENTS}/{payment_id}/allocations", json=body, headers={**(headers or self.admin), **key()}
        )

    def get(self, url: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
        return self.client.get(url, params=params, headers=headers or self.admin)

    def bill(self, rate: str = "1500.00", *, untaxed: bool = False, **kw: Any) -> Bill:
        """A procedure bill of the scene's patient: 1,500.00 at 18% is 1,770.00; untaxed, the rate."""
        line = Line(rate=D(rate), tax=rules.Tax() if untaxed else None)
        return make_bill(self.scene, [line], **kw)

    def fresh(self, bill: Bill) -> Bill:
        self.db.expire_all()
        found = self.db.get(Bill, bill.id)
        assert found is not None
        return found

    def user(self, *roles: str) -> dict[str, str]:
        name = f"inv.{uuid.uuid4().hex[:10]}"
        Synthetic(self.db, seed=next(_SEEDS)).user(
            self.scene.world.organisation,
            name,
            PASSWORD,
            roles=[self.scene.world.roles[r] for r in roles],
            branches=[self.scene.branch],
        )
        return sign_in(self.client, name)

    def count(self, model: Any) -> int:
        """The rows of ``model`` in the scene's organisation."""
        query = select(func.count()).select_from(model).where(model.organisation_id == self.scene.org)
        return int(self.db.scalar(query) or 0)


@pytest.fixture
def p(client, db, world) -> P:
    scene = make_scene(db, world)
    return P(client, scene, sign_in(client, world.users["admin"].username))


# --- AC1: modes, part payments, allocations and on account ------------------------------------------------


def test_a_payment_in_two_modes_with_a_reference_settles_a_bill(p):
    bill = p.bill()
    made = ok(p.pay([p.cash("1000.00"), p.card("770.00")], [(bill, "1770.00")]), 201)
    assert (made["amount"], made["allocated"], made["on_account"]) == ("1770.00", "1770.00", "0.00")
    assert "/RC/" in made["receipt_number"]
    assert made["patient_id"] == p.scene.patient.id
    assert made["paid_on"] == p.scene.today().isoformat()
    (settled,) = made["bills"]
    assert (settled["id"], settled["status"], settled["balance"]) == (bill.id, "paid", "0.00")
    row = p.fresh(bill)
    assert (row.allocated_amount, row.status) == (D("1770.00"), "paid")
    assert row.settled_by == p.scene.actor.user_id and row.settled_at is not None
    assert settled["version"] == row.version
    modes = p.db.execute(
        select(PaymentModeLine.payment_mode_id, PaymentModeLine.amount, PaymentModeLine.reference)
        .where(PaymentModeLine.payment_id == made["id"])
        .order_by(PaymentModeLine.id)
    ).all()
    assert modes == [(p.scene.cash.id, D("1000.00"), None), (p.scene.card.id, D("770.00"), "4321")]
    posted = p.db.scalars(select(PatientLedger).where(PatientLedger.payment_id == made["id"])).all()
    assert [(e.entry_kind, e.amount) for e in posted] == [("payment", D("-1770.00"))]


def test_a_mode_that_needs_a_reference_refuses_a_payment_without_one(p):
    bill = p.bill()
    before = counters(p.db)
    for reference in (None, "   "):
        body = error(p.pay([p.card("100.00", reference)], [(bill, "100.00")]), 422, "required")
        assert body["field"] == "modes.0.reference"
    assert p.count(Payment) == 0 and counters(p.db) == before
    assert p.fresh(bill).allocated_amount == 0


def test_a_part_payment_leaves_the_bill_part_paid_with_its_balance(p):
    bill = p.bill()
    made = ok(p.pay([p.cash("500.00")], [(bill, "500.00")]), 201)
    assert made["bills"][0]["status"] == "part_paid" and made["bills"][0]["balance"] == "1270.00"
    row = p.fresh(bill)
    assert (row.status, row.settled_by, row.settled_at) == ("part_paid", None, None)


def test_one_payment_across_two_bills_with_the_rest_on_account_applied_later(p):
    first, second = p.bill(), p.bill("1000.00", untaxed=True)
    made = ok(p.pay([p.cash("3000.00")], [(first, "1770.00"), (second, "1000.00")]), 201)
    assert (made["allocated"], made["on_account"]) == ("2770.00", "230.00")
    assert {b["id"]: b["status"] for b in made["bills"]} == {first.id: "paid", second.id: "paid"}
    later = p.bill("500.00", untaxed=True)
    applied = ok(p.apply(made["id"], made["version"], [(later, "230.00")]))
    assert (applied["id"], applied["receipt_number"]) == (made["id"], made["receipt_number"])
    assert (applied["allocated"], applied["on_account"]) == ("3000.00", "0.00")
    assert applied["bills"] == [
        {"id": later.id, "status": "part_paid", "balance": "270.00", "version": p.fresh(later).version}
    ]
    rows = p.db.scalars(select(PaymentAllocation).where(PaymentAllocation.payment_id == made["id"])).all()
    assert sorted(r.amount for r in rows) == [D("230.00"), D("1000.00"), D("1770.00")]
    # The payment is posted to the ledger once; applying its money later posts nothing.
    posted = p.db.scalars(select(PatientLedger).where(PatientLedger.payment_id == made["id"])).all()
    assert [e.amount for e in posted] == [D("-3000.00")]
    detail = ok(p.get(f"{PAYMENTS}/{made['id']}"))
    assert (detail["amount"], detail["allocated"], detail["on_account"]) == ("3000.00", "3000.00", "0.00")
    assert [a["bill_id"] for a in detail["allocations"]] == [first.id, second.id, later.id]
    assert detail["can"]["apply"] is False


def test_a_payment_wholly_on_account_and_applied_in_two_steps_to_one_bill(p):
    made = ok(p.pay([p.cash("1000.00")]), 201)
    assert (made["allocated"], made["on_account"], made["bills"]) == ("0.00", "1000.00", [])
    bill = p.bill()
    one = ok(p.apply(made["id"], made["version"], [(bill, "400.00")]))
    two = ok(p.apply(made["id"], one["version"], [(bill, "600.00")]))
    assert two["on_account"] == "0.00" and two["bills"][0]["balance"] == "770.00"
    # The bill's print lists each allocation of the payment once, keyed by the allocation (review F1 of T3).
    data = ok(p.client.post(PRINTS, json={"kind": "procedure_bill", "id": bill.id, "purpose": "print"},
                            headers=p.admin))  # fmt: skip
    rows = data["payment"]["payments"]
    assert [r["applied"] for r in rows] == ["400.00", "600.00"]
    assert len({r["allocation_id"] for r in rows}) == 2


def test_allocations_over_a_balance_or_over_the_payment_are_refused_and_nothing_is_written(p):
    bill = p.bill()
    before = counters(p.db)
    error(p.pay([p.cash("2000.00")], [(bill, "1770.01")]), 409, "allocation_over_balance")
    error(p.pay([p.cash("2000.00")], [(bill, "1000.00"), (bill, "800.00")]), 409, "allocation_over_balance")
    error(p.pay([p.cash("100.00")], [(bill, "200.00")]), 409, "allocation_over_payment")
    error(p.pay([p.cash("100.00")], [(bill, "0.00")]), 422, "invalid_value")
    assert p.count(Payment) == 0 and counters(p.db) == before
    made = ok(p.pay([p.cash("100.00")]), 201)
    error(p.apply(made["id"], made["version"], [(bill, "100.01")]), 409, "allocation_over_payment")
    error(p.apply(made["id"], made["version"] + 1, [(bill, "50.00")]), 409, "stale_record")
    error(p.apply(made["id"], made["version"], []), 422, "required")
    assert p.fresh(bill).allocated_amount == 0


def test_a_cancelled_bill_and_another_patients_or_branchs_bill_are_refused(p):
    cancelled = p.bill()
    cancelled.status, cancelled.cancel_reason = "cancelled", "Invented slip"
    cancelled.cancelled_by, cancelled.cancelled_at = p.scene.actor.user_id, datetime.now(UTC)
    p.db.flush()
    error(p.pay([p.cash("100.00")], [(cancelled, "100.00")]), 409, "bill_cancelled")
    someone = p.scene.new_patient("Invented Other Payer")
    theirs = make_bill(p.scene, visit=p.scene.new_visit(someone))
    error(p.pay([p.cash("100.00")], [(theirs, "100.00")]), 404, "not_found")
    elsewhere = make_bill(p.scene, visit=p.scene.new_visit(branch=p.scene.other_branch))
    error(p.pay([p.cash("100.00")], [(elsewhere, "100.00")]), 404, "not_found")
    assert p.count(Payment) == 0


def test_the_payment_body_is_checked_before_anything_is_written(p):
    bill = p.bill()
    before = counters(p.db)
    assert error(p.pay([]), 422, "required")["field"] == "modes"
    assert error(p.pay([p.cash("1.00")] * 7), 422, "too_many")["field"] == "modes"
    assert error(p.pay([p.cash("0.00")]), 422, "invalid_value")["field"] == "modes.0.amount"
    assert error(p.pay([{"payment_mode_id": p.scene.cash.id}]), 422, "required")["field"] == "modes.0.amount"
    # A JSON number is never taken for money (inv#10).
    number = {"payment_mode_id": p.scene.cash.id, "amount": 100}
    assert error(p.pay([number]), 422, "invalid_value")["field"] == "amount"
    p.scene.card.is_active = False
    p.db.flush()
    assert error(p.pay([p.card("100.00")]), 422, "invalid_value")["field"] == "modes.0.payment_mode_id"
    error(p.pay([p.cash("1.00")], [(bill, "1.00")] * 51), 422, "too_many")
    assert p.count(Payment) == 0 and counters(p.db) == before


def test_a_closed_patient_an_unknown_patient_and_a_closed_day_are_refused(p):
    error(p.pay([p.cash("10.00")], patient=Patient(id=999999999)), 404, "not_found")
    survivor = p.scene.new_patient("Invented Survivor")
    gone = p.scene.new_patient("Invented Duplicate")
    close_patient(p.db, gone, survivor, p.scene.actor.user_id)
    error(p.pay([p.cash("10.00")], patient=gone), 409, "patient_closed")
    made = ok(p.pay([p.cash("10.00")]), 201)
    make_close(p.scene)
    error(p.pay([p.cash("10.00")]), 409, "day_closed")
    error(p.apply(made["id"], made["version"], [(p.bill(), "10.00")]), 409, "day_closed")


def test_taking_a_payment_needs_the_collect_right(p):
    manager = p.user("manager")  # views and refunds, but takes no payment by default
    assert p.pay([p.cash("10.00")], headers=manager).status_code == 403
    reception = p.user("reception")
    ok(p.pay([p.cash("10.00")], headers=reception), 201)


# --- AC1: statuses, outstanding, a later day and the history ----------------------------------------------


def test_a_part_paid_bill_is_listed_outstanding_and_settled_on_a_later_day(p):
    """AC-BIL-02: a bill of an earlier day, part paid, is on the outstanding list until it is settled."""
    earlier = p.scene.today() - timedelta(days=3)
    bill = p.bill(bill_date=earlier)
    paid = p.bill("200.00", untaxed=True)
    ok(p.pay([p.cash("200.00")], [(paid, "200.00")]), 201)
    ok(p.pay([p.cash("700.00")], [(bill, "700.00")]), 201)
    listed = ok(p.get(OUTSTANDING))
    assert [(i["id"], i["status"], i["balance"]) for i in listed["items"]] == [
        (bill.id, "part_paid", "1070.00")
    ]
    item = listed["items"][0]
    assert (item["bill_date"], item["total"], item["received"]) == (earlier.isoformat(), "1770.00", "700.00")
    assert item["patient"]["id"] == p.scene.patient.id
    ok(p.pay([p.cash("1070.00")], [(bill, "1070.00")]), 201)
    assert ok(p.get(OUTSTANDING))["items"] == []
    assert p.fresh(bill).status == "paid"


def test_the_outstanding_list_filters_and_shows_the_on_account_balance(p):
    mine = p.bill()
    other = p.scene.new_patient("Invented Second Payer")
    theirs = make_bill(
        p.scene, visit=p.scene.new_visit(other), bill_date=p.scene.today() - timedelta(days=10)
    )
    ok(p.pay([p.cash("100.00")]), 201)  # wholly on account
    everyone = ok(p.get(OUTSTANDING))
    assert {i["id"] for i in everyone["items"]} == {mine.id, theirs.id}
    assert everyone["items"][0]["id"] == theirs.id  # the oldest first
    on_account = {row["patient_id"]: row["amount"] for row in everyone["on_account"]}
    assert on_account == {p.scene.patient.id: "100.00"}
    assert [i["id"] for i in ok(p.get(OUTSTANDING, patient_id=other.id))["items"]] == [theirs.id]
    recent = ok(p.get(OUTSTANDING, **{"from": (p.scene.today() - timedelta(days=1)).isoformat()}))
    assert [i["id"] for i in recent["items"]] == [mine.id]
    old = ok(p.get(OUTSTANDING, to=(p.scene.today() - timedelta(days=5)).isoformat()))
    assert [i["id"] for i in old["items"]] == [theirs.id]
    assert {i["id"] for i in ok(p.get(OUTSTANDING, doctor_id=p.scene.doctor_id))["items"]} == {
        mine.id,
        theirs.id,
    }
    assert ok(p.get(OUTSTANDING, doctor_id=999999999))["items"] == []
    assert everyone["total"] == 2 and everyone["page"] == 1


def test_the_patient_history_lists_bills_payments_and_refunds_and_the_ledger_reconciles(p):
    first, second = p.bill(), p.bill("1000.00", untaxed=True)
    for bill in (first, second):
        ledger.post(p.db, p.scene.actor, "bill", patient_id=bill.patient_id, branch_id=bill.branch_id,
                    entry_date=bill.bill_date, amount=bill.total, bill_id=bill.id)  # fmt: skip
    made = ok(p.pay([p.cash("2000.00")], [(first, "1770.00"), (second, "100.00")]), 201)
    refund = {"amount": "70.00", "payment_mode_id": p.scene.cash.id, "reason": "Invented refund reason"}
    ok(p.client.post(f"{API}/bills/{first.id}/refunds", json=refund, headers={**p.admin, **key()}), 201)
    history = ok(p.get(f"{API}/patients/{p.scene.patient.id}/history"))
    assert history["patient"]["id"] == p.scene.patient.id
    found = {b["id"]: (b["status"], b["total"], b["received"], b["balance"]) for b in history["bills"]}
    assert found == {
        first.id: ("part_paid", "1770.00", "1700.00", "70.00"),
        second.id: ("part_paid", "1000.00", "100.00", "900.00"),
    }
    assert [(x["id"], x["amount"], x["on_account"]) for x in history["payments"]] == [
        (made["id"], "2000.00", "130.00")
    ]
    (refunded,) = history["refunds"]
    assert (refunded["bill_id"], refunded["amount"], refunded["mode"]) == (first.id, "70.00", "Cash")
    assert (history["outstanding"], history["on_account"]) == ("970.00", "130.00")
    # The ledger is a posting of the bills, payments and refunds: it reconciles with the balances.
    posted = p.db.scalar(
        select(func.sum(PatientLedger.amount)).where(PatientLedger.patient_id == p.scene.patient.id)
    )
    assert posted == D(history["outstanding"]) - D(history["on_account"])


def test_the_payment_list_and_one_payment(p):
    bill = p.bill()
    made = ok(p.pay([p.cash("100.00"), p.card("50.00", "9876")], [(bill, "120.00")]), 201)
    listed = ok(p.get(PAYMENTS, date=p.scene.today().isoformat()))
    assert [(i["id"], i["amount"], i["on_account"]) for i in listed["items"]] == [
        (made["id"], "150.00", "30.00")
    ]
    assert ok(p.get(PAYMENTS, patient_id=p.scene.new_patient().id))["items"] == []
    detail = ok(p.get(f"{PAYMENTS}/{made['id']}"))
    assert [(m["mode"], m["amount"], m["reference"]) for m in detail["modes"]] == [
        ("Cash", "100.00", None),
        ("Invented Card", "50.00", "9876"),
    ]
    assert [(a["bill_id"], a["bill_number"], a["amount"]) for a in detail["allocations"]] == [
        (bill.id, bill.bill_number, "120.00")
    ]
    assert detail["received_by"] == p.scene.world.users["admin"].full_name
    assert detail["can"]["apply"] is True


# --- AC2: one payment per click, strings, and two real sessions --------------------------------------------


def test_a_repeated_click_gives_one_payment_and_one_receipt_number(p):
    bill = p.bill()
    idem = key()
    first = p.pay([p.cash("500.00")], [(bill, "500.00")], idem=idem, note=SECRET)
    again = p.pay([p.cash("500.00")], [(bill, "500.00")], idem=idem, note=SECRET)
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json() == again.json() and again.headers.get("Idempotent-Replay") == "true"
    assert p.count(Payment) == 1 and p.fresh(bill).allocated_amount == D("500.00")
    stored = p.db.scalar(
        select(IdempotencyRequest).where(IdempotencyRequest.endpoint == "POST /billing/payments")
    )
    assert stored is not None
    body = stored.response_body
    assert isinstance(body["amount"], str) and isinstance(body["bills"][0]["balance"], str)
    assert SECRET not in str(body)
    assert (
        ok(p.pay([p.cash("500.00")], [(bill, "500.00")]), 201)["receipt_number"]
        != first.json()["receipt_number"]
    )


def _committed_bill(engine, cm) -> tuple[int, int, int]:
    """A procedure bill of 1,180.00 (1,000.00 at 18%) of the committed visit; its id, the patient and Cash."""
    with own_session(engine) as s:
        # The receipt series is made here, without an actor, so the setup's cleanup can remove it (a series
        # made lazily by a payment would name the committed user as its creator).
        visit = s.get(Visit, cm.visit_id)
        assert visit is not None
        ensure_series(s, organisation_id=cm.actor.organisation_id, branch_id=visit.branch_id, key="receipt")
        s.info["actor"] = cm.actor
        line = ProcedureLineIn(procedure_master_id=cm.procedure_id)
        made = bills.create_procedure(s, cm.actor, ProcedureBillIn(visit_id=cm.visit_id, lines=[line]))
        cash = s.scalar(
            select(PaymentMode.id).where(
                PaymentMode.organisation_id == cm.actor.organisation_id, PaymentMode.system_code == "cash"
            )
        )
        assert cash is not None
        s.commit()
        return int(made["id"]), visit.patient_id, int(cash)


def test_two_simultaneous_payments_to_one_bill_never_over_apply_it(engine):
    with _committed(engine) as cm:
        bill_id, patient_id, cash = _committed_bill(engine, cm)
        body = payments.PaymentIn.model_validate(
            {
                "patient_id": patient_id,
                "modes": [{"payment_mode_id": cash, "amount": "800.00"}],
                "allocations": [{"bill_id": bill_id, "amount": "800.00"}],
            }
        )

        def take(session: Session) -> dict[str, Any]:
            return payments.create_payment(session, cm.actor, body)

        first, second, waited, _ = race(engine, cm, take, take)
        assert (first, second, waited) == ("ok", "allocation_over_balance", True)
        with own_session(engine) as check:
            bill = check.get(Bill, bill_id)
            assert bill is not None
            assert (bill.allocated_amount, bill.status) == (D("800.00"), "part_paid")
            assert check.scalar(select(func.count()).select_from(Payment).where(
                Payment.organisation_id == cm.actor.organisation_id)) == 1  # fmt: skip


def test_two_simultaneous_payments_that_fit_both_apply_in_turn(engine):
    with _committed(engine) as cm:
        bill_id, patient_id, cash = _committed_bill(engine, cm)
        body = payments.PaymentIn.model_validate(
            {
                "patient_id": patient_id,
                "modes": [{"payment_mode_id": cash, "amount": "590.00"}],
                "allocations": [{"bill_id": bill_id, "amount": "590.00"}],
            }
        )

        def take(session: Session) -> dict[str, Any]:
            return payments.create_payment(session, cm.actor, body)

        first, second, waited, answer = race(engine, cm, take, take)
        assert (first, second, waited) == ("ok", "ok", True)
        assert answer["bills"][0]["status"] == "paid"
        with own_session(engine) as check:
            bill = check.get(Bill, bill_id)
            assert bill is not None and (bill.allocated_amount, bill.status) == (D("1180.00"), "paid")
            numbers = check.scalars(
                select(Payment.receipt_number).where(Payment.organisation_id == cm.actor.organisation_id)
            ).all()
            assert len(set(numbers)) == 2


# --- AC4: the receipt print and isolation -------------------------------------------------------------------


def _print(p: P, kind: str, document_id: int, headers=None, expect: int = 200) -> Any:
    r = p.client.post(PRINTS, json={"kind": kind, "id": document_id, "purpose": "print"},
                      headers=headers or p.admin)  # fmt: skip
    assert r.status_code == expect, r.text
    return r.json()


def test_the_receipt_prints_the_bills_settled_modes_and_on_account_in_order(p, set_setting):
    set_setting("print.declaration_text", "Invented declaration text.", organisation_id=p.scene.org)
    p.scene.patient.address = "7 Invented Street"
    first, second = p.bill(), p.bill("1000.00", untaxed=True)
    made = ok(
        p.pay([p.cash("2000.00"), p.card("1000.00", "4321")], [(first, "1770.00"), (second, "1000.00")]), 201
    )
    data = _print(p, "receipt", made["id"])
    assert (data["kind"], data["title"], data["copy_number"], data["duplicate"]) == (
        "receipt", "PAYMENT RECEIPT", 1, False
    )  # fmt: skip
    assert data["document_id"] == made["id"]
    assert data["receipt"]["receipt_number"] == made["receipt_number"]
    assert data["receipt"]["date"] == p.scene.today().isoformat()
    assert data["received_with_thanks"] == "Received with thanks the sum of Rupees Three Thousand Only"
    assert data["total_in_words"] == "Rupees Three Thousand Only"
    assert data["amount"] == "3000.00"
    patient = data["patient"]
    assert (patient["full_name"], patient["address"], patient["mobile"]) == (
        "Invented Patient Zero", "7 Invented Street", p.scene.patient.mobile
    )  # fmt: skip
    assert [(b["bill_number"], b["applied"], b["balance_after"]) for b in data["bills"]] == [
        (first.bill_number, "1770.00", "0.00"),
        (second.bill_number, "1000.00", "0.00"),
    ]
    assert first.bill_number in data["description"] and second.bill_number in data["description"]
    assert [(m["mode"], m["amount"], m["reference"]) for m in data["modes"]] == [
        ("Cash", "2000.00", None),
        ("Invented Card", "1000.00", "4321"),
    ]
    assert (data["balance_after"], data["on_account"]) == ("0.00", "230.00")
    assert data["received_by"]["name"] == p.scene.world.users["admin"].full_name
    assert data["footer"]["declaration"] == "Invented declaration text."
    assert data["footer"]["computer_generated"] == "This is a computer-generated document."
    assert data["paper_size"] in ("A4", "A5")
    assert data["marks"] == {"duplicate": False, "cancelled": None, "edited_on": None}
    again = _print(p, "receipt", made["id"])
    assert (again["copy_number"], again["duplicate"], again["marks"]["duplicate"]) == (2, True, True)
    copies = p.db.scalars(
        select(DocumentPrint.copy_number).where(DocumentPrint.document_kind == "receipt")
    ).all()
    assert sorted(copies) == [1, 2]


def test_a_receipt_reprint_keeps_the_balance_after_that_payment(p):
    bill = p.bill()
    made = ok(p.pay([p.cash("500.00")], [(bill, "500.00")]), 201)
    assert [b["balance_after"] for b in _print(p, "receipt", made["id"])["bills"]] == ["1270.00"]
    ok(p.pay([p.cash("1270.00")], [(bill, "1270.00")]), 201)
    reprint = _print(p, "receipt", made["id"])
    assert [b["balance_after"] for b in reprint["bills"]] == ["1270.00"]
    assert reprint["balance_after"] == "1270.00" and reprint["description"]


def test_a_receipt_wholly_on_account_says_so(p):
    made = ok(p.pay([p.cash("250.00")]), 201)
    data = _print(p, "receipt", made["id"])
    assert data["bills"] == [] and data["on_account"] == "250.00"
    assert data["description"] == "On account"


def test_another_organisations_or_branchs_payment_answers_not_found(p, other_world):
    made = ok(p.pay([p.cash("100.00")]), 201)
    outsider = sign_in(p.client, other_world.users["admin"].username)
    error(p.get(f"{PAYMENTS}/{made['id']}", headers=outsider), 404, "not_found")
    error(p.apply(made["id"], made["version"], [(p.bill(), "10.00")], headers=outsider), 404, "not_found")
    _print(p, "receipt", made["id"], headers=outsider, expect=404)
    error(p.get(f"{API}/patients/{p.scene.patient.id}/history", headers=outsider), 404, "not_found")
    assert ok(p.get(PAYMENTS, headers=outsider))["items"] == []
    assert ok(p.get(OUTSTANDING, headers=outsider))["items"] == []
    # A payment of another branch of the organisation is seen there but not applied from here.
    row = make_payment(p.scene, D("80.00"))
    row.branch_id = p.scene.other_branch.id
    p.db.flush()
    error(p.apply(row.id, row.version, [(p.bill(), "10.00")]), 404, "not_found")
