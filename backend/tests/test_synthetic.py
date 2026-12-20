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
