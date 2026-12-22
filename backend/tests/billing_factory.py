"""The test factory of the billing tests (F-11-T1; task #96; tech spec #95 §Testing, Execution
recommendation).

Writes bills, payments, refunds, expenses and day closes directly, with the amounts of ``billing.rules``
and the numbers of ``settings.numbering``, so the print (T3), payment (T4), change (T5) and day-close (T6)
tests can start from a stored record without going through the bill service (T2). A migrated bill keeps
the amounts it is given, as F-22 stores them (REQ-PRT-007). Every name, number, mobile and amount is
invented (inv#8).
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.devdata.synthetic import SyntheticWorld
from app.modules.billing import rules
from app.modules.billing.models import (
    Bill,
    BillLine,
    DayClose,
    Expense,
    Payment,
    PaymentAllocation,
    PaymentModeLine,
    Refund,
)
from app.modules.masters.models.billing import ExpenseHead, TaxRate
from app.modules.masters.models.lists import BillCategory, PaymentMode
from app.modules.masters.models.treatments import ProcedureMaster
from app.modules.org.models import Branch
from app.modules.patients.models import Patient, Visit
from app.modules.patients.service import branch_today
from app.modules.settings.numbering import next_number
from tests.appointments_support import doctor, patient

D = Decimal
RULE = "nearest_rupee_half_even"


@dataclass(frozen=True)
class Line:
    """A line to bill: an invented procedure by default, at ``rate`` × ``quantity`` with the tax rate's
    percentages; ``item_kind`` registration or consultation for a fee line."""

    rate: Decimal
    quantity: Decimal = D("1")
    item_kind: str = "procedure"
    entry_mode: str = rules.EXCLUSIVE
    discount_pct: Decimal | None = None
    discount_amount: Decimal | None = None
    tax: rules.Tax | None = None  # default: the scene's tax rate
    name: str | None = None
    journey_id: int | None = None
    comment: str | None = None


@dataclass
class BillingScene:
    db: Session
    world: SyntheticWorld
    branch: Branch
    other_branch: Branch
    actor: Actor
    patient: Patient
    doctor_id: int
    visit: Visit
    tax: TaxRate  # 9% + 9%
    procedure: ProcedureMaster
    cash: PaymentMode
    card: PaymentMode  # needs a reference
    expense_head: ExpenseHead
    seq: list[int] = field(default_factory=lambda: [0])

    @property
    def org(self) -> int:
        return self.world.organisation.id

    def today(self) -> date:
        return branch_today(self.db, self.org, self.branch.id)

    def category(self, code: str) -> BillCategory:
        found = self.db.scalar(
            select(BillCategory).where(
                BillCategory.organisation_id == self.org, BillCategory.system_code == code
            )
        )
        assert found is not None, f"the locked bill category {code} is missing"
        return found

    def next_mobile(self) -> str:
        self.seq[0] += 1
        return f"+9197{self.seq[0]:08d}"

    def new_patient(self, name: str = "Invented Patient") -> Patient:
        self.seq[0] += 1
        return patient(self.db, self.branch, f"INVP{self.seq[0]:05d}", name, self.next_mobile())

    def new_visit(self, who: Patient | None = None, *, branch: Branch | None = None, **charges: Any) -> Visit:
        self.seq[0] += 1
        where = branch or self.branch
        row = Visit(
            organisation_id=self.org,
            branch_id=where.id,
            patient_id=(who or self.patient).id,
            visit_number=f"INVOP{self.seq[0]:05d}",
            visited_at=datetime.now(UTC),
            doctor_id=self.doctor_id,
            **charges,
        )
        self.db.add(row)
        self.db.flush()
        return row


def make_scene(db: Session, world: SyntheticWorld) -> BillingScene:
    """A clinic branch with an invented doctor, a patient with a visit, a 9% + 9% tax rate, a procedure,
    Cash (locked) and a card mode that needs a reference, and an expense head."""
    org = world.organisation
    branch, other = world.branches[0], world.branches[1]
    admin = world.users["admin"]
    actor = Actor(
        user_id=admin.id,
        organisation_id=org.id,
        branch_ids=frozenset(b.id for b in world.branches),
        all_branches=True,
        active_branch_id=branch.id,
        permissions=frozenset(PERMISSIONS),
    )
    doc = doctor(
        db, branch, "Dr Invented Billing", consultation_fee=D("500.00"), registration_fee=D("200.00")
    )
    who = patient(db, branch, "INVP00000", "Invented Patient Zero", "+919700000000")
    tax = TaxRate(organisation_id=org.id, name="Invented GST 18", cgst_pct=D("9"), sgst_pct=D("9"))
    db.add(tax)
    db.flush()
    procedure = ProcedureMaster(
        organisation_id=org.id,
        name="Invented Acne Peel",
        clinical_type="cosmetic",
        tax_rate_id=tax.id,
        hsn_sac="999722",
    )
    card = PaymentMode(organisation_id=org.id, name="Invented Card", needs_reference=True)
    head = ExpenseHead(organisation_id=org.id, name="Invented Tea", type="Petty")
    db.add_all([procedure, card, head])
    db.flush()
    cash = db.scalar(
        select(PaymentMode).where(PaymentMode.organisation_id == org.id, PaymentMode.system_code == "cash")
    )
    assert cash is not None
    first_visit = Visit(
        organisation_id=org.id,
        branch_id=branch.id,
        patient_id=who.id,
        visit_number="INVOP00000",
        visited_at=datetime.now(UTC),
        doctor_id=doc.id,
        consultation_fee_due=D("500.00"),
        registration_fee_due=D("200.00"),
    )
    db.add(first_visit)
    db.flush()
    return BillingScene(
        db=db,
        world=world,
        branch=branch,
        other_branch=other,
        actor=actor,
        patient=who,
        doctor_id=doc.id,
        visit=first_visit,
        tax=tax,
        procedure=procedure,
        cash=cash,
        card=card,
        expense_head=head,
    )


def _tax_of(scene: BillingScene, line: Line) -> rules.Tax:
    if line.tax is not None:
        return line.tax
    return rules.Tax(cgst_pct=scene.tax.cgst_pct, sgst_pct=scene.tax.sgst_pct)


def make_bill(
    scene: BillingScene,
    lines: list[Line] | None = None,
    *,
    kind: str = "procedure",
    visit: Visit | None = None,
    bill_date: date | None = None,
    origin: str = rules.CLINIC,
    stored: dict[str, Decimal] | None = None,
) -> Bill:
    """A bill of ``kind`` on ``visit`` (the scene's by default) with ``lines`` (one 1,500.00 procedure line
    by default), amounts from ``billing.rules`` and the number from the category's series. A migrated bill
    (``origin = migration``) may be given ``stored`` totals that the rules would not give, as F-22 loads
    them (REQ-PRT-007)."""
    db = scene.db
    on = visit or scene.visit
    wanted = lines or [Line(rate=D("1500.00"), name=scene.procedure.name)]
    amounts = [
        rules.line_amounts(
            line.rate,
            line.quantity,
            line.entry_mode,
            _tax_of(scene, line),
            discount_pct=line.discount_pct,
            discount_amount=line.discount_amount,
        )
        for line in wanted
    ]
    totals = rules.bill_totals(amounts, RULE)
    category = scene.category(kind)
    values = {
        "gross": totals.gross,
        "discount": totals.discount,
        "taxable": totals.taxable,
        "cgst": totals.cgst,
        "sgst": totals.sgst,
        "igst": totals.igst,
        "cess": totals.cess,
        "net": totals.net,
        "round_off": totals.round_off,
        "total": totals.total,
    }
    values.update(stored or {})
    bill = Bill(
        organisation_id=scene.org,
        branch_id=on.branch_id,
        patient_id=on.patient_id,
        visit_id=on.id,
        bill_category_id=category.id,
        kind=kind,
        bill_number=next_number(
            db, organisation_id=scene.org, branch_id=on.branch_id, key=f"bill.{category.code}"
        ),
        bill_date=bill_date or scene.today(),
        billed_at=datetime.now(UTC),
        doctor_id=on.doctor_id,
        department_id=on.department_id,
        status=rules.status_of(values["total"], D("0"), D("0"), False),
        origin=origin,
        created_by=scene.actor.user_id,
        **values,
    )
    db.add(bill)
    db.flush()
    for number, (line, money) in enumerate(zip(wanted, amounts, strict=True), start=1):
        tax = _tax_of(scene, line)
        procedure = line.item_kind == "procedure"
        db.add(
            BillLine(
                organisation_id=scene.org,
                branch_id=bill.branch_id,
                bill_id=bill.id,
                line_no=number,
                item_kind=line.item_kind,
                procedure_master_id=scene.procedure.id if procedure else None,
                doctor_id=None if procedure else on.doctor_id,
                item_name=line.name or (scene.procedure.name if procedure else line.item_kind.capitalize()),
                hsn_sac=scene.procedure.hsn_sac if procedure else None,
                clinical_type=scene.procedure.clinical_type if procedure else None,
                tax_rate_id=scene.tax.id if line.tax is None else None,
                cgst_pct=tax.cgst_pct,
                sgst_pct=tax.sgst_pct,
                igst_pct=tax.igst_pct,
                cess_pct=tax.cess_pct,
                entry_mode=line.entry_mode,
                rate=line.rate,
                quantity=line.quantity,
                gross=money.gross,
                discount=money.discount,
                discount_pct=line.discount_pct,
                taxable=money.taxable,
                cgst=money.cgst,
                sgst=money.sgst,
                igst=money.igst,
                cess=money.cess,
                amount=money.amount,
                comment=line.comment,
                journey_id=line.journey_id,
            )
        )
    db.flush()
    return bill


def make_payment(
    scene: BillingScene,
    amount: Decimal,
    *,
    bill: Bill | None = None,
    allocate: Decimal | None = None,
    mode: PaymentMode | None = None,
    reference: str | None = None,
) -> Payment:
    """A payment of ``amount`` by ``mode`` (Cash by default) from the scene's patient, with its receipt
    number; ``allocate`` of it (all, up to the bill's balance, by default) applied to ``bill`` and the
    bill's received amount and status updated; the rest stays on account."""
    db = scene.db
    patient_id = bill.patient_id if bill is not None else scene.patient.id
    branch_id = bill.branch_id if bill is not None else scene.branch.id
    applied = D("0")
    if bill is not None:
        balance = bill.total - (bill.allocated_amount - bill.refunded_amount)
        applied = min(amount, balance) if allocate is None else allocate
    row = Payment(
        organisation_id=scene.org,
        branch_id=branch_id,
        patient_id=patient_id,
        receipt_number=next_number(db, organisation_id=scene.org, branch_id=branch_id, key="receipt"),
        paid_at=datetime.now(UTC),
        paid_on=scene.today(),
        amount=amount,
        allocated_amount=applied,
        created_by=scene.actor.user_id,
    )
    db.add(row)
    db.flush()
    db.add(
        PaymentModeLine(
            organisation_id=scene.org,
            branch_id=branch_id,
            payment_id=row.id,
            payment_mode_id=(mode or scene.cash).id,
            amount=amount,
            reference=reference,
        )
    )
    if bill is not None and applied > 0:
        db.add(
            PaymentAllocation(
                organisation_id=scene.org,
                branch_id=branch_id,
                payment_id=row.id,
                bill_id=bill.id,
                amount=applied,
                allocated_on=scene.today(),
            )
        )
        bill.allocated_amount += applied
        _restatus(scene, bill)
    db.flush()
    return row


def make_refund(
    scene: BillingScene, bill: Bill, amount: Decimal, *, reason: str = "Invented refund reason"
) -> Refund:
    """A refund of ``amount`` against ``bill`` in Cash, approved by the scene's administrator."""
    db = scene.db
    row = Refund(
        organisation_id=scene.org,
        branch_id=bill.branch_id,
        bill_id=bill.id,
        patient_id=bill.patient_id,
        refund_number=next_number(db, organisation_id=scene.org, branch_id=bill.branch_id, key="receipt"),
        refunded_at=datetime.now(UTC),
        refunded_on=scene.today(),
        amount=amount,
        payment_mode_id=scene.cash.id,
        reason=reason,
        approved_by=scene.actor.user_id,
    )
    db.add(row)
    bill.refunded_amount += amount
    _restatus(scene, bill)
    db.flush()
    return row


def make_expense(scene: BillingScene, amount: Decimal, *, note: str | None = None) -> Expense:
    """A petty expense of today at the scene's branch, paid in Cash."""
    row = Expense(
        organisation_id=scene.org,
        branch_id=scene.branch.id,
        expense_head_id=scene.expense_head.id,
        spent_on=scene.today(),
        amount=amount,
        payment_mode_id=scene.cash.id,
        note=note,
    )
    scene.db.add(row)
    scene.db.flush()
    return row


def make_close(
    scene: BillingScene,
    *,
    day: date | None = None,
    counted: Decimal = D("0.00"),
    expected: Decimal = D("0.00"),
    reason: str | None = None,
) -> DayClose:
    """An active close of the scene's branch for ``day`` (today by default) with the given figures."""
    difference = counted - expected
    row = DayClose(
        organisation_id=scene.org,
        branch_id=scene.branch.id,
        business_date=day or scene.today(),
        status="closed",
        opening_cash=D("0.00"),
        opening_source="carried",
        collected=D("0.00"),
        refunded=D("0.00"),
        expenses=D("0.00"),
        expected_cash=expected,
        counted_cash=counted,
        difference=difference,
        by_mode={},
        difference_reason=reason if difference != 0 else None,
    )
    scene.db.add(row)
    scene.db.flush()
    return row


def _restatus(scene: BillingScene, bill: Bill) -> None:
    status = rules.status_of(
        bill.total, bill.allocated_amount, bill.refunded_amount, bill.status == rules.CANCELLED
    )
    if status == rules.PAID and bill.status != rules.PAID:
        bill.settled_by, bill.settled_at = scene.actor.user_id, datetime.now(UTC)
    elif status != rules.PAID:
        bill.settled_by, bill.settled_at = None, None
    bill.status = status
