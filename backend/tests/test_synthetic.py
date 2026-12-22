"""Synthetic data only (F-01-T10, TR-SEC-10)."""


def test_generated_mobiles_use_the_test_prefix(world):
    for user in world.users.values():
        assert user.mobile.startswith("90000") and len(user.mobile) == 10


def test_world_has_isolated_branch_users(world):
    a1, a2 = world.branches
    assert world.users["admin"].all_branches
    assert not world.users[f"desk_{a1.code}"].all_branches


def test_the_synthetic_world_gets_invented_masters(db, world):
    """F-04 (tech spec #25 material scope; Verify R2): invented masters for development and tests."""
    from sqlalchemy import select

    from app.devdata.synthetic import Synthetic
    from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
    from app.modules.masters.models.lists import Gender
    from app.modules.masters.models.pharmacy import Medicine, Supplier
    from app.modules.masters.models.treatments import ProcedureMaster, ProcedureRate

    made = Synthetic(db, seed=1).masters(world)
    org = world.organisation.id
    for key in ("genders", "payment-modes", "gst-rates", "tax-rates", "units", "medicines", "suppliers"):
        assert made.get(key), key
    genders = db.scalars(
        select(Gender).where(Gender.organisation_id == org, Gender.system_code.is_(None))
    ).all()
    assert len(genders) >= 2 and all(g.name.startswith("Invented") for g in genders)
    medicine = db.scalars(select(Medicine).where(Medicine.organisation_id == org)).one()
    assert medicine.name.startswith("Invented") and medicine.item_code
    supplier = db.scalars(select(Supplier).where(Supplier.organisation_id == org)).one()
    assert supplier.name.startswith("Invented")
    doctor = db.scalars(select(Doctor).where(Doctor.organisation_id == org)).one()
    assert doctor.name.startswith("Dr Invented")
    link = db.scalars(select(DoctorBranch).where(DoctorBranch.doctor_id == doctor.id)).one()
    assert link.is_active and link.branch_id == world.branches[0].id
    timings = db.scalars(select(DoctorSchedule).where(DoctorSchedule.doctor_id == doctor.id)).all()
    assert timings and all(t.is_active and t.branch_id == link.branch_id for t in timings)
    treatment = db.scalars(select(ProcedureMaster).where(ProcedureMaster.organisation_id == org)).one()
    assert treatment.name.startswith("Invented")
    rate = db.scalars(select(ProcedureRate).where(ProcedureRate.procedure_master_id == treatment.id)).one()
    assert rate.is_active and rate.amount > 0
    # F-07-T1: invented concerns and areas of concern (no seeded list; the clinic enters its own).
    from app.modules.masters.models.clinical import AreaOfConcern, Concern

    for model, key in ((Concern, "concerns"), (AreaOfConcern, "areas-of-concern")):
        assert made.get(key), key
        rows = db.scalars(select(model).where(model.organisation_id == org)).all()
        assert len(rows) >= 2 and all(r.name.startswith("Invented") for r in rows), key


def test_the_synthetic_world_gets_an_invented_reception_intake_template(db, world):
    """F-07-T1 (task #71): an invented reception-intake template with options, ready to fill (inv#8)."""
    from sqlalchemy import select

    from app.devdata.synthetic import Synthetic
    from app.modules.checklists import rules, service
    from app.modules.checklists.models import ChecklistOption, ChecklistQuestion

    gen = Synthetic(db, seed=1)
    gen.masters(world)
    made = gen.checklists(world)
    version = service.current_version(db, world.organisation.id, rules.RECEPTION_INTAKE)
    assert version is not None and version.number == 1 and made["template"]["id"] == version.template_id
    questions = db.scalars(
        select(ChecklistQuestion).where(ChecklistQuestion.template_version_id == version.id)
    ).all()
    assert {q.kind for q in questions} == set(rules.KINDS)
    assert all(q.text.startswith("Invented") for q in questions)
    for q in questions:
        options = db.scalars(select(ChecklistOption).where(ChecklistOption.question_id == q.id)).all()
        assert bool(options) == (q.kind in rules.CHOICE_KINDS), q.kind
        assert all(o.label.startswith("Invented") for o in options)


def test_the_synthetic_world_gets_invented_assessments(db, world):
    """F-07-T2 (task #72): invented assessments on today's visits, one with a doctor's second version,
    written through the service (inv#8)."""
    from sqlalchemy import select

    from app.devdata.synthetic import Synthetic
    from app.modules.assessments.models import Assessment, AssessmentVersion

    gen = Synthetic(db, seed=1)
    gen.masters(world)
    gen.checklists(world)
    gen.patients(world, count=3)
    made = gen.assessments(world)
    assert len(made["assessments"]) == 2 and len(made["visits"]) == 2
    assert [a["number"] for a in made["assessments"]] == [2, 1]
    rows = db.scalars(select(Assessment).where(Assessment.organisation_id == world.organisation.id)).all()
    assert {r.visit_id for r in rows} == {v.id for v in made["visits"]}
    observations = db.scalars(
        select(AssessmentVersion.observations).where(
            AssessmentVersion.assessment_id.in_([r.id for r in rows])
        )
    ).all()
    assert len(observations) == 3 and all(o.startswith("Invented") for o in observations)


def test_the_synthetic_world_gets_invented_patients_and_visits(db, world):
    """F-06-T1 (task #45): invented patients with visits for development and tests (inv#8)."""
    from sqlalchemy import select

    from app.devdata.synthetic import Synthetic
    from app.modules.patients.models import Patient, Visit
    from app.modules.patients.rules import normalise_mobile

    gen = Synthetic(db, seed=1)
    made = gen.masters(world)
    patients = gen.patients(world, count=6)
    org = world.organisation.id
    rows = db.scalars(select(Patient).where(Patient.organisation_id == org)).all()
    assert len(rows) == len(patients) == 6
    branch = world.branches[0]
    for p in rows:
        assert p.branch_id == branch.id
        assert p.full_name.startswith("Invented ")
        assert p.mobile is not None and p.mobile.startswith("+9190000")
        assert normalise_mobile(p.mobile) == p.mobile
        assert p.patient_number.startswith(branch.code) and p.gender_id is not None
        assert p.date_of_birth is not None
    assert len({p.patient_number for p in rows}) == 6
    visits = db.scalars(select(Visit).where(Visit.organisation_id == org)).all()
    assert visits and {v.patient_id for v in visits} <= {p.id for p in rows}
    assert all(v.doctor_id == made["doctors"][0]["id"] and v.branch_id == branch.id for v in visits)


def test_the_synthetic_world_gets_invented_consultations(db, world):
    """F-09-T5 (task #83): invented consultations on today's visits, written through the consultation
    services by an invented doctor user linked to the doctor: one submitted with its journey, items and
    notes, one a draft in consultation (inv#8)."""
    from sqlalchemy import select

    from app.devdata.synthetic import Synthetic
    from app.modules.access.models import AppUser
    from app.modules.consultations.models import (
        Consultation,
        ConsultationDiagnosis,
        ConsultationJourney,
        ConsultationVersion,
        VoiceNote,
        VoiceNoteText,
    )
    from tests.conftest import PASSWORD

    gen = Synthetic(db, seed=3)  # its doctor user takes mobiles of its own seed (the world is seed 1)
    gen.masters(world)
    gen.checklists(world)
    gen.patients(world, count=3)
    gen.journeys(world)
    gen.assessments(world)
    made = gen.consultations(world, password=PASSWORD)
    assert len(made["consultations"]) == 2
    doctor_user = made["doctor_user"]
    assert isinstance(doctor_user, AppUser) and doctor_user.doctor_id is not None
    rows = db.scalars(
        select(Consultation)
        .where(Consultation.organisation_id == world.organisation.id)
        .order_by(Consultation.id)
    ).all()
    assert [(r.status, r.submitted_version) for r in rows] == [("submitted", 1), ("draft", 0)]
    assert all(r.doctor_id == doctor_user.doctor_id for r in rows)
    submitted = rows[0]
    assert db.scalars(
        select(ConsultationVersion).where(ConsultationVersion.consultation_id == submitted.id)
    ).one()
    assert db.scalars(
        select(ConsultationJourney).where(ConsultationJourney.consultation_id == submitted.id)
    ).all()
    diagnoses = db.scalars(
        select(ConsultationDiagnosis).where(ConsultationDiagnosis.consultation_id == submitted.id)
    ).all()
    assert diagnoses and all(d.journey_id is not None for d in diagnoses)
    texts = db.scalars(
        select(VoiceNoteText.text).join(VoiceNote).where(VoiceNote.consultation_id == submitted.id)
    ).all()
    assert texts and all(t.startswith("Invented") for t in texts)
    assert submitted.allergies is None or submitted.allergies.startswith("Invented")


def test_the_synthetic_world_gets_invented_billing(db, world):
    """F-11-T6 (task #101): invented bills, payments, refunds, expenses and day closes, written through the
    billing services so their amounts, numbers, statuses and ledger hold; today is left open (inv#8)."""
    from datetime import timedelta
    from decimal import Decimal

    from sqlalchemy import select

    from app.devdata.synthetic import Synthetic
    from app.modules.billing.models import (
        Bill,
        BillLine,
        DayClose,
        Expense,
        Payment,
        PaymentModeLine,
        Refund,
    )
    from app.modules.masters.models.billing import ExpenseHead
    from app.modules.patients.models import Patient, PatientLedger
    from app.modules.patients.service import branch_today
    from tests.conftest import PASSWORD

    gen = Synthetic(db, seed=3)  # its doctor user takes mobiles of its own seed (the world is seed 1)
    gen.masters(world)
    gen.checklists(world)
    gen.patients(world, count=4)
    gen.journeys(world)
    gen.assessments(world)
    gen.consultations(world, password=PASSWORD)
    made = gen.billing(world)
    assert set(made) == {"bills", "payments", "refunds", "expenses", "closes"} and all(made.values())
    org, branch = world.organisation.id, world.branches[0]
    today = branch_today(db, org, branch.id)

    def rows(model):
        return list(db.scalars(select(model).where(model.organisation_id == org).order_by(model.id)))

    bills = rows(Bill)
    assert {b.kind for b in bills} == {"consultation", "procedure"}
    assert {b.status for b in bills} == {"paid", "part_paid", "unpaid", "cancelled"}
    assert all(b.bill_number.startswith(branch.code) and b.total == b.net + b.round_off for b in bills)
    assert all(b.total == b.total.to_integral_value() for b in bills)
    lines = rows(BillLine)
    assert lines and all(ln.journey_id is not None for ln in lines if ln.item_kind == "procedure")
    payments, modes, refunds = rows(Payment), rows(PaymentModeLine), rows(Refund)
    assert len({m.payment_mode_id for m in modes}) >= 2
    assert sum(m.amount for m in modes) == sum(p.amount for p in payments)
    assert any(p.allocated_amount < p.amount for p in payments), "some money on account"
    assert refunds and all(r.reason.startswith("Invented") for r in refunds)
    expenses = rows(Expense)
    assert {e.spent_on for e in expenses} == {today, today - timedelta(days=1)}
    assert all(e.note is None or e.note.startswith("Invented") for e in expenses)
    assert all(h.name.startswith("Invented") for h in rows(ExpenseHead))
    closes = rows(DayClose)
    assert [(c.business_date, c.status) for c in closes] == [
        (today - timedelta(days=1), "reopened"), (today - timedelta(days=1), "closed"),
    ]  # fmt: skip
    assert closes[-1].expenses > 0 and closes[-1].difference == 0
    # The ledger is the posting of the same money: owed less on account.
    owed = sum(b.total - b.allocated_amount + b.refunded_amount for b in bills if b.status != "cancelled")
    left = sum(p.amount - p.allocated_amount for p in payments)
    entries = [e for e in rows(PatientLedger) if e.entry_kind != "opening_balance"]
    assert sum((e.amount for e in entries), Decimal(0)) == owed - left
    names = db.scalars(select(Patient.full_name).where(Patient.id.in_({b.patient_id for b in bills}))).all()
    assert names and all(name.startswith("Invented ") for name in names)


def test_the_synthetic_world_gets_invented_pharmacy_stock(db, world):
    """F-14-T5 (task #91; inv#8): invented adjustment reasons, supplier invoices with a near-expiry
    batch, an expired batch, a return, a payment and adjustments, written through the pharmacy
    services; every batch equals the sum of its movements."""
    from datetime import date, timedelta
    from decimal import Decimal

    from sqlalchemy import select

    from app.devdata.synthetic import Synthetic
    from app.modules.masters.models.pharmacy import Medicine, StockAdjustmentReason
    from app.modules.patients.service import branch_today
    from app.modules.pharmacy import rules
    from app.modules.pharmacy.models import (
        MedicineBatch,
        PurchaseReturn,
        StockAdjustment,
        StockMovement,
        SupplierInvoice,
        SupplierPayment,
        SupplierPaymentAllocation,
    )

    gen = Synthetic(db, seed=1)
    gen.masters(world)
    made = gen.pharmacy(world)
    org = world.organisation.id
    branch = world.branches[0]
    today = branch_today(db, org, branch.id)

    reasons = db.scalars(
        select(StockAdjustmentReason).where(StockAdjustmentReason.organisation_id == org)
    ).all()
    assert {r.direction for r in reasons} == {"in", "out", "both"}
    assert all(r.name.startswith("Invented") for r in reasons)
    invoices = db.scalars(select(SupplierInvoice).where(SupplierInvoice.organisation_id == org)).all()
    assert len(invoices) == len(made["invoices"]) >= 2
    assert all(i.status == rules.SAVED and i.branch_id == branch.id for i in invoices)
    assert {i.invoice_number for i in invoices} == {i["invoice_number"] for i in made["invoices"]}
    batches = db.scalars(select(MedicineBatch).where(MedicineBatch.organisation_id == org)).all()
    in_stock = [b for b in batches if b.quantity > 0]
    assert any(rules.is_expired(b.expiry, today) for b in in_stock), "an expired batch with stock"
    assert any(rules.near_expiry(b.expiry, today, 90) for b in in_stock), "a near-expiry batch"
    for b in batches:
        moves = db.scalars(select(StockMovement).where(StockMovement.medicine_batch_id == b.id)).all()
        assert b.quantity == rules.quantity_from(moves) and all(m.kind != rules.OPENING for m in moves)
    assert len(db.scalars(select(PurchaseReturn).where(PurchaseReturn.organisation_id == org)).all()) == 1
    payment = db.scalars(select(SupplierPayment).where(SupplierPayment.organisation_id == org)).one()
    allocations = db.scalars(
        select(SupplierPaymentAllocation).where(SupplierPaymentAllocation.supplier_payment_id == payment.id)
    ).all()
    assert allocations and sum((a.amount for a in allocations), Decimal(0)) <= payment.amount
    adjustments = db.scalars(select(StockAdjustment).where(StockAdjustment.organisation_id == org)).all()
    assert {a.quantity > 0 for a in adjustments} == {True, False}
    consumable = db.scalars(
        select(Medicine).where(Medicine.organisation_id == org, Medicine.kind == "consumable")
    ).one()
    assert consumable.name.startswith("Invented")
    used = [a for a in adjustments if a.quantity < 0]
    consumable_batches = {b.id for b in batches if b.medicine_id == consumable.id}
    assert any(a.medicine_batch_id in consumable_batches for a in used), "a consumable used up"
    levels = db.scalars(select(Medicine.reorder_level).where(Medicine.organisation_id == org)).all()
    assert any(level is not None for level in levels)
    assert date.today() - timedelta(days=2) <= today <= date.today() + timedelta(days=2)


def test_the_synthetic_world_gets_invented_follow_ups_on_both_lists(db, world):
    """F-16 (#106): a due and an overdue follow-up added by hand and one call, so the lists have data."""
    from sqlalchemy import select

    from app.devdata.synthetic import Synthetic
    from app.modules.consultations.models import FollowUp
    from app.modules.followups.models import FollowUpCall

    gen = Synthetic(db, seed=23)
    gen.masters(world)
    gen.patients(world)
    made = gen.followups(world)
    rows = db.scalars(select(FollowUp).where(FollowUp.organisation_id == world.organisation.id)).all()
    assert sorted(r.id for r in rows) == sorted(made) and len(rows) == 2
    assert all(r.state == "open" and r.purpose.startswith("Invented") for r in rows)
    calls = db.scalars(select(FollowUpCall).where(FollowUpCall.organisation_id == world.organisation.id))
    assert [c.follow_up_id in made for c in calls] == [True]
