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
