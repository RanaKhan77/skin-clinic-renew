"""The billing ledger, access helpers, schema backstops and the test factory (F-11-T1; task #96; tech spec #95
§Architecture, Patient ledger, module layout (``access.py``, ``ledger.py``), §Contracts checks, Security
implications (money integrity)).

The checks of the schema are the backstop of the service rules: a total that is not ``net + round_off``,
more refunded than received, a cancel without its reason, a second consultation bill of a visit. Every
name, number and amount is invented (inv#8).
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.errors import NotFound
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic
from app.modules.billing import access, ledger, rules
from app.modules.billing.models import Bill
from app.modules.patients.models import PatientLedger
from app.modules.settings.models import SettingValue
from tests.billing_factory import Line, make_bill, make_payment, make_refund, make_scene
from tests.conftest import PASSWORD

D = Decimal


@pytest.fixture
def scene(db, world):
    return make_scene(db, world)


def _refused(db, change) -> None:
    with pytest.raises(IntegrityError), db.begin_nested():
        change()
        db.flush()


# --- The factory -------------------------------------------------------------------------------------


def test_the_factory_makes_a_numbered_bill_with_the_rules_amounts_and_statuses(scene):
    bill = make_bill(scene, [Line(rate=D("1000.00")), Line(rate=D("250.25"), tax=rules.Tax())])
    assert bill.bill_number.startswith(f"{scene.branch.code}/procedure/") and bill.bill_number.endswith("1")
    assert (bill.net, bill.total, bill.round_off) == (D("1430.25"), D("1430.00"), D("-0.25"))
    assert bill.status == "unpaid"
    second = make_bill(scene, kind="consultation", lines=[Line(rate=D("500.00"), item_kind="consultation")])
    assert "/consultation/" in second.bill_number
    make_payment(scene, D("1000.00"), bill=bill)
    assert (bill.allocated_amount, bill.status) == (D("1000.00"), "part_paid")
    make_payment(scene, D("1000.00"), bill=bill)
    assert (bill.allocated_amount, bill.status) == (D("1430.00"), "paid")
    assert bill.settled_by == scene.actor.user_id and bill.settled_at is not None
    refund = make_refund(scene, bill, D("430.00"))
    assert refund.refund_number.startswith(f"{scene.branch.code}/RC/")
    assert (bill.status, bill.settled_at) == ("part_paid", None)


def test_a_migrated_bill_keeps_stored_totals_the_rules_would_not_give(scene):
    bill = make_bill(
        scene,
        origin="migration",
        stored={"net": D("1770.00"), "round_off": D("0.00"), "total": D("1771.00"), "cess": D("17.70")},
    )
    assert (bill.total, bill.cess) == (D("1771.00"), D("17.70"))


# --- Schema backstops --------------------------------------------------------------------------------


def test_the_total_must_be_net_plus_round_off_unless_migrated(db, scene):
    bill = make_bill(scene)

    def wrong_total() -> None:
        bill.total = bill.total + 1

    _refused(db, wrong_total)


def test_more_refunded_than_received_or_received_above_the_total_is_refused(db, scene):
    bill = make_bill(scene)

    def over_refund() -> None:
        bill.refunded_amount = D("1.00")

    _refused(db, over_refund)

    def over_receive() -> None:
        bill.allocated_amount = bill.total + D("0.01")

    _refused(db, over_receive)


def test_a_cancel_needs_its_reason_who_and_when(db, scene):
    bill = make_bill(scene)

    def bare_cancel() -> None:
        bill.status = rules.CANCELLED

    _refused(db, bare_cancel)
    bill.status, bill.cancel_reason = rules.CANCELLED, "Invented mistake"
    bill.cancelled_by, bill.cancelled_at = scene.actor.user_id, datetime.now(UTC)
    db.flush()


def test_one_active_consultation_bill_per_visit_and_a_cancelled_one_frees_the_visit(db, scene):
    fee = [Line(rate=D("500.00"), item_kind="consultation")]
    first = make_bill(scene, fee, kind="consultation")
    with pytest.raises(IntegrityError), db.begin_nested():
        make_bill(scene, fee, kind="consultation")
    make_bill(scene)  # procedure bills of the same visit are not limited
    first.status, first.cancel_reason = rules.CANCELLED, "Invented wrong doctor"
    first.cancelled_by, first.cancelled_at = scene.actor.user_id, datetime.now(UTC)
    db.flush()
    again = make_bill(scene, fee, kind="consultation")
    assert again.id != first.id


def test_a_line_must_add_up(db, scene):
    bill = make_bill(scene)
    line = bill_line(db, bill.id)

    def wrong_amount() -> None:
        line.amount = line.amount + 1

    _refused(db, wrong_amount)


def bill_line(db, bill_id: int):
    from app.modules.billing.models import BillLine

    return db.scalars(select(BillLine).where(BillLine.bill_id == bill_id)).first()


# --- ledger.post -----------------------------------------------------------------------------------


def test_each_money_event_posts_with_its_sign_and_link(db, scene):
    bill = make_bill(scene)  # 1,770.00
    payment = make_payment(scene, D("2000.00"), bill=bill)  # 1,770.00 applied, 230.00 on account
    refund = make_refund(scene, bill, D("100.00"))
    common = {"patient_id": bill.patient_id, "branch_id": bill.branch_id, "entry_date": scene.today()}
    posted = [
        ledger.post(db, scene.actor, "bill", amount=bill.total, bill_id=bill.id, **common),
        ledger.post(db, scene.actor, "bill_adjust", amount=D("-70.00"), bill_id=bill.id, **common),
        ledger.post(db, scene.actor, "payment", amount=payment.amount, payment_id=payment.id, **common),
        ledger.post(db, scene.actor, "refund", amount=refund.amount, refund_id=refund.id, **common),
        ledger.post(db, scene.actor, "bill_cancel", amount=D("0.00"), bill_id=bill.id, **common),
    ]
    assert [p.amount for p in posted] == [D("1770.00"), D("-70.00"), D("-2000.00"), D("100.00"), D("0.00")]
    assert [(p.bill_id, p.payment_id, p.refund_id) for p in posted] == [
        (bill.id, None, None),
        (bill.id, None, None),
        (None, payment.id, None),
        (None, None, refund.id),
        (bill.id, None, None),
    ]
    rows = db.scalars(select(PatientLedger).where(PatientLedger.patient_id == bill.patient_id)).all()
    assert {r.organisation_id for r in rows} == {scene.org}
    # Reconciles with the stored rows: bill 1,700.00 after the edit, 2,000.00 paid, 100.00 refunded.
    balance = sum((r.amount for r in rows), D("0"))
    assert balance == D("1770.00") - 70 - 2000 + 100


@pytest.mark.parametrize(
    ("kind", "links", "amount"),
    [
        ("bill", {}, D("10")),
        ("bill", {"payment_id": 1}, D("10")),
        ("payment", {"bill_id": 1}, D("10")),
        ("refund", {"refund_id": 1, "bill_id": 1}, D("10")),
        ("bill", {"bill_id": 1}, D("-10")),
        ("opening_balance", {}, D("10")),
        ("charge", {"bill_id": 1}, D("10")),
    ],
)
def test_ledger_post_refuses_a_wrong_kind_link_or_sign(db, scene, kind, links, amount):
    with pytest.raises(ValueError):
        ledger.post(db, scene.actor, kind, patient_id=scene.patient.id, branch_id=scene.branch.id,
                    entry_date=scene.today(), amount=amount, **links)  # fmt: skip


def test_the_ledger_check_refuses_a_posting_without_its_link(db, scene):
    def bare() -> None:
        db.add(
            PatientLedger(
                organisation_id=scene.org,
                branch_id=scene.branch.id,
                patient_id=scene.patient.id,
                entry_date=scene.today(),
                entry_kind="payment",
                amount=D("-5.00"),
            )
        )

    _refused(db, bare)


# --- access -------------------------------------------------------------------------------------------


def test_the_discount_limit_is_the_highest_of_the_users_roles_and_none_means_zero(db, world, set_setting):
    gen = Synthetic(db, seed=97)
    org = world.organisation
    both = gen.user(org, "inv.both", PASSWORD, roles=[world.roles["reception"], world.roles["manager"]],
                    branches=world.branches)  # fmt: skip
    plain = gen.user(org, "inv.plain", PASSWORD, roles=[world.roles["doctor"]], branches=world.branches)

    def limit(user) -> Decimal:
        return access.discount_limit(db, Actor(user_id=user.id, organisation_id=org.id))

    # The manager's stored 100% (decision 7, F-11-T2); a role without a value gives 0.
    assert limit(both) == D("100") and limit(plain) == D("0")
    key = "procedures.discount_limit_percent"
    set_setting(key, "10", organisation_id=org.id, role_id=world.roles["reception"].id)
    of_manager = db.scalars(
        select(SettingValue).where(SettingValue.key == key, SettingValue.role_id == world.roles["manager"].id)
    ).one()
    of_manager.value = "4"
    db.flush()
    assert limit(both) == D("10") and limit(plain) == D("0")
    assert access.discount_limit(db, Actor(user_id=None, organisation_id=org.id)) == D("0")


def test_bills_are_locked_in_id_order_and_another_organisations_or_branchs_answer_404(db, scene, other_world):
    first, second = make_bill(scene), make_bill(scene)
    rows = access.bills_for_write(db, scene.actor, [second.id, first.id, second.id])
    assert [r.id for r in rows] == sorted([first.id, second.id])
    assert access.bill_for_write(db, scene.actor, first.id).id == first.id
    assert access.bills_for_write(db, scene.actor, []) == []
    stranger = Actor(user_id=None, organisation_id=other_world.organisation.id, all_branches=True)
    with pytest.raises(NotFound):
        access.bill_for_write(db, stranger, first.id)
    other_branch_only = Actor(
        user_id=None, organisation_id=scene.org, branch_ids=frozenset({scene.other_branch.id})
    )
    with pytest.raises(NotFound):
        access.bills_for_write(db, other_branch_only, [first.id])
    with pytest.raises(NotFound):
        access.bill_for_write(db, scene.actor, first.id, branch_id=scene.other_branch.id)
    assert db.get(Bill, first.id) is not None


def test_billing_happens_at_the_active_clinic_branch(db, scene):
    assert access.billing_branch(db, scene.actor).id == scene.branch.id
