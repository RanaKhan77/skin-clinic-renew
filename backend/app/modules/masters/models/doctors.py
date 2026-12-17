"""Doctors, the branches they work at and their weekly timings (F-04-T3; Master PRD F-04-T01; PRD #25
req. 2 and 11; Appendix A.1 9.13.5; tech spec #25 §Contracts tables 27 to 29).

The doctor belongs to the organisation; the branch links and the weekly timings belong to a branch,
so a branch-limited user reads and changes only those of their own branches (inv#2). Money is
``numeric(12,2)`` and percentages ``numeric(7,3)`` (inv#10). The doctor's user is linked from the
user's side (``app_user.doctor_id``, source ``tbl_Login.docid``). Slots, holidays, leave and booking
are F-08's.
"""

from datetime import date, time
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import NAME_LEN, Base, BranchScoped, CoreColumns, LegacyTrace, Money, OrgScoped, Rate
from app.modules.masters.models.lists import sources, table_args


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


class Doctor(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A doctor's profile: fees, free revisit days, commissions, registration, photo and signature."""

    __tablename__ = "doctor"

    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    designation: Mapped[str | None] = mapped_column(String(NAME_LEN))
    department_id: Mapped[int | None] = mapped_column(BigInteger, _fk("department"))
    consultation_fee: Mapped[Decimal | None] = mapped_column(Money)
    free_consultation_days: Mapped[int | None] = mapped_column(Integer, comment="Free revisit period")
    registration_fee: Mapped[Decimal | None] = mapped_column(Money)
    registration_validity_days: Mapped[int | None] = mapped_column(Integer)
    consultation_commission_pct: Mapped[Decimal | None] = mapped_column(Rate)
    procedure_commission_pct: Mapped[Decimal | None] = mapped_column(Rate)
    registration_number: Mapped[str | None] = mapped_column(
        String(60), comment="Printed on prescriptions (added)"
    )
    qualification: Mapped[str | None] = mapped_column(
        String(NAME_LEN), comment="Printed on prescriptions (added)"
    )
    photo_file_id: Mapped[int | None] = mapped_column(BigInteger, _fk("stored_file"))
    signature_file_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("stored_file"), comment="Printed on prescriptions (added)"
    )
    slot_minutes: Mapped[int | None] = mapped_column(
        Integer, comment="Empty: the setting appointments.slot_minutes (added)"
    )

    __table_args__ = table_args(
        "doctor",
        "Source: Tbl_Doctor; legacy_id <- id; addedby, addedon -> created_by, created_at; branchid -> "
        "doctor_branch; the user is linked by app_user.doctor_id (tbl_Login.docid)",
        CheckConstraint("consultation_fee >= 0", name="consultation_fee_range"),
        CheckConstraint("registration_fee >= 0", name="registration_fee_range"),
        CheckConstraint("free_consultation_days >= 0", name="free_consultation_days_range"),
        CheckConstraint("registration_validity_days >= 0", name="registration_validity_days_range"),
        CheckConstraint(
            "consultation_commission_pct BETWEEN 0 AND 100", name="consultation_commission_range"
        ),
        CheckConstraint("procedure_commission_pct BETWEEN 0 AND 100", name="procedure_commission_range"),
        CheckConstraint("slot_minutes > 0", name="slot_minutes_range"),
    )


class DoctorBranch(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A branch the doctor works at. A removed link is deactivated, never deleted."""

    __tablename__ = "doctor_branch"

    doctor_id: Mapped[int] = mapped_column(BigInteger, _fk("doctor"), nullable=False, index=True)

    __table_args__ = table_args(
        "doctor_branch",
        "Source: Tbl_Doctor.branchid (one link per doctor in the current application)",
        UniqueConstraint("doctor_id", "branch_id"),
    )


class DoctorSchedule(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A weekly timing of a doctor at a branch (an outside location is a branch of that kind)."""

    __tablename__ = "doctor_schedule"

    doctor_id: Mapped[int] = mapped_column(BigInteger, _fk("doctor"), nullable=False, index=True)
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="0 Monday to 6 Sunday")
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    slot_minutes: Mapped[int | None] = mapped_column(Integer, comment="Empty: the doctor's slot length")
    break_start: Mapped[time | None] = mapped_column(Time, comment="(added)")
    break_end: Mapped[time | None] = mapped_column(Time, comment="(added)")
    valid_from: Mapped[date | None] = mapped_column(comment="(added)")
    valid_to: Mapped[date | None] = mapped_column(comment="(added)")

    __table_args__ = table_args(
        "doctor_schedule",
        "Source: Tbl_AppointmentSettings; legacy_id <- id; starttime, endtime: the time part only "
        "(the stored date is a placeholder)",
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_range"),
        CheckConstraint("start_time < end_time", name="times"),
        CheckConstraint("slot_minutes > 0", name="slot_minutes_range"),
        CheckConstraint(
            "(break_start IS NULL AND break_end IS NULL) OR (break_start IS NOT NULL AND break_end IS NOT "
            "NULL AND start_time <= break_start AND break_start < break_end AND break_end <= end_time)",
            name="break_inside",
        ),
        CheckConstraint("valid_to >= valid_from", name="valid_dates"),
    )


Index("uq_doctor_name", Doctor.organisation_id, func.lower(Doctor.name), unique=True)

sources(
    Doctor,
    name="Tbl_Doctor.docname",
    designation="Tbl_Doctor.designation",
    department_id="Tbl_Doctor.department",
    consultation_fee="Tbl_Doctor.consultationcharge",
    free_consultation_days="Tbl_Doctor.freeconsdays",
    registration_fee="Tbl_Doctor.regfees",
    registration_validity_days="Tbl_Doctor.regduration",
    consultation_commission_pct="Tbl_Doctor.conscomsn",
    procedure_commission_pct="Tbl_Doctor.procecomsn",
    photo_file_id="Tbl_Doctor.photopath",
)
sources(DoctorBranch, branch_id="Tbl_Doctor.branchid", doctor_id="Tbl_Doctor.id")
sources(
    DoctorSchedule,
    doctor_id="Tbl_AppointmentSettings.docid",
    branch_id="Tbl_AppointmentSettings.branchid",
    weekday="Tbl_AppointmentSettings.day",
    start_time="Tbl_AppointmentSettings.starttime (time part)",
    end_time="Tbl_AppointmentSettings.endtime (time part)",
    slot_minutes="Tbl_AppointmentSettings.duration",
)
