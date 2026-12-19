"""Appointments, their status events, clinic holidays and doctors' leave (F-08-T1; Master PRD F-08-T01;
PRD #55 req. 1 to 4, 6, 7, 18; tech spec #55 §Contracts, migration ``f_08_appointments``; Master PRD
§12 table names; Appendix A.4).

Every table belongs to the organisation and a branch (inv#2: ``scoped``), has the shared columns and
the legacy trace (inv#14) and is audited by the session hook (inv#6). Times are stored in UTC; the
appointment also keeps the branch's calendar date (``local_date``). Nothing is deleted (inv#5): a
holiday or a leave is deactivated, an appointment is cancelled, and the status events are
append-only.
"""

from datetime import date, datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    String,
    Time,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import NAME_LEN, Base, BranchScoped, CoreColumns, LegacyTrace

# The statuses live in a plain module (inv#9: pure rule modules import them without the ORM); re-exported.
from app.modules.appointments.statuses import ARRIVED as ARRIVED
from app.modules.appointments.statuses import CANCELLED as CANCELLED
from app.modules.appointments.statuses import COMPLETED as COMPLETED
from app.modules.appointments.statuses import HOLDING as HOLDING
from app.modules.appointments.statuses import MISSED as MISSED
from app.modules.appointments.statuses import SCHEDULED as SCHEDULED
from app.modules.appointments.statuses import STATUSES as STATUSES
from app.modules.masters.models.lists import sources, table_args

# Where the booking came from (PRD req. 13): a plain fixed list, no integration.
SOURCES = ("walk_in", "phone", "website", "whatsapp", "other")
# Status event kinds (PRD req. 7, 15; REQ-APT-006, BR-APT-013).
EVENT_KINDS = ("booked", "rescheduled", "cancelled", "arrived", "missed", "missed_closed")

NOTE_LEN = 500
REASON_LEN = 200
STATUS_LEN = 20
ADDED = "(added)"


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class Appointment(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A patient booked with a doctor at a clinic branch for one slot."""

    __tablename__ = "appointment"

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    doctor_id: Mapped[int] = mapped_column(BigInteger, _fk("doctor"), nullable=False)
    appointment_type_id: Mapped[int] = mapped_column(BigInteger, _fk("appointment_type"), nullable=False)
    local_date: Mapped[date] = mapped_column(
        Date, nullable=False, comment="The branch's calendar date of starts_at"
    )
    starts_at: Mapped[datetime] = mapped_column(nullable=False, comment="UTC")
    ends_at: Mapped[datetime] = mapped_column(nullable=False, comment="UTC; starts_at + the slot length")
    status: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False, server_default=SCHEDULED)
    source: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False)
    note: Mapped[str | None] = mapped_column(String(NOTE_LEN))
    overbooked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="An extra patient in a taken slot"
    )
    arrived_at: Mapped[datetime | None] = mapped_column()
    visit_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("visit"), comment="The visit opened on arrival"
    )
    missed_at: Mapped[datetime | None] = mapped_column()
    rebooked_from_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("appointment"), comment="The missed appointment this one rebooks"
    )
    journey_id: Mapped[int | None] = mapped_column(
        BigInteger,
        _fk("treatment_journey"),
        comment="The treatment journey (F-10); required for a type that needs a journey",
    )

    __table_args__ = table_args(
        "appointment",
        "Source: Tbl_AppointmentEntry (A.4); legacy_id <- id",
        CheckConstraint("ends_at > starts_at", name="times"),
        CheckConstraint(_in("status", STATUSES), name="status"),
        CheckConstraint(_in("source", SOURCES), name="source"),
        CheckConstraint("visit_id IS NULL OR status IN ('arrived', 'completed')", name="visit_when_arrived"),
        CheckConstraint("rebooked_from_id <> id", name="not_rebooked_from_itself"),
    )


class AppointmentStatusEvent(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One booking, move, cancellation, arrival or missed-marking of an appointment (append-only)."""

    __tablename__ = "appointment_status_event"

    appointment_id: Mapped[int] = mapped_column(BigInteger, _fk("appointment"), nullable=False)
    kind: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False)
    at: Mapped[datetime] = mapped_column(nullable=False)
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("app_user"), comment="Empty for the missed job (a system action)"
    )
    from_starts_at: Mapped[datetime | None] = mapped_column()
    to_starts_at: Mapped[datetime | None] = mapped_column()
    from_doctor_id: Mapped[int | None] = mapped_column(BigInteger, _fk("doctor"))
    to_doctor_id: Mapped[int | None] = mapped_column(BigInteger, _fk("doctor"))
    overbooked: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    visit_id: Mapped[int | None] = mapped_column(BigInteger, _fk("visit"))
    cutoff_at: Mapped[datetime | None] = mapped_column()
    reason: Mapped[str | None] = mapped_column(String(REASON_LEN))

    __table_args__ = table_args(
        "appointment_status_event",
        "Source: Tbl_AppointmentRescheduledHistory (A.4); legacy_id <- id; append-only",
        CheckConstraint(_in("kind", EVENT_KINDS), name="kind"),
    )


class Holiday(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A clinic holiday of one branch on one date: no new bookings for any doctor there that day."""

    __tablename__ = "holiday"

    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)

    __table_args__ = table_args(
        "holiday", "Added; Tbl_Holiday of the current application holds no rows (Appendix A)"
    )


class DoctorLeave(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A doctor's leave at a branch: whole days, or part of one day (from and to times)."""

    __tablename__ = "doctor_leave"

    doctor_id: Mapped[int] = mapped_column(BigInteger, _fk("doctor"), nullable=False)
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    from_time: Mapped[time | None] = mapped_column(Time, comment="Part-day leave: both times set")
    to_time: Mapped[time | None] = mapped_column(Time)
    reason: Mapped[str | None] = mapped_column(String(REASON_LEN))

    __table_args__ = table_args(
        "doctor_leave",
        "Added; Tbl_Leave of the current application holds no rows (Appendix A)",
        CheckConstraint("date_to >= date_from", name="dates"),
        CheckConstraint(
            "(from_time IS NULL AND to_time IS NULL) OR (from_time IS NOT NULL AND to_time IS NOT NULL"
            " AND from_time < to_time AND date_from = date_to)",
            name="part_day",
        ),
    )


Index("ix_appointment_branch_local_date", Appointment.branch_id, Appointment.local_date)
Index("ix_appointment_doctor_local_date", Appointment.doctor_id, Appointment.local_date)
Index("ix_appointment_patient_starts_at", Appointment.patient_id, Appointment.starts_at)
Index(
    "ix_appointment_organisation_status_starts_at",
    Appointment.organisation_id,
    Appointment.status,
    Appointment.starts_at,
)
# The double-booking backstop (PRD req. 11, 23; inv#11): one non-overbooked holder per doctor and start.
Index(
    "uq_appointment_doctor_slot",
    Appointment.doctor_id,
    Appointment.starts_at,
    unique=True,
    postgresql_where=text("status IN ('scheduled', 'arrived') AND NOT overbooked"),
)
Index(
    "uq_appointment_visit_id",
    Appointment.visit_id,
    unique=True,
    postgresql_where=text("visit_id IS NOT NULL"),
)
Index("ix_appointment_rebooked_from_id", Appointment.rebooked_from_id)
Index("ix_appointment_journey_id", Appointment.journey_id, postgresql_where=text("journey_id IS NOT NULL"))
Index(
    "ix_appointment_status_event_appointment_at",
    AppointmentStatusEvent.appointment_id,
    AppointmentStatusEvent.at,
)
Index(
    "uq_holiday_branch_date_active",
    Holiday.branch_id,
    Holiday.holiday_date,
    unique=True,
    postgresql_where=text("is_active"),
)
Index(
    "ix_doctor_leave_doctor_branch_date_from",
    DoctorLeave.doctor_id,
    DoctorLeave.branch_id,
    DoctorLeave.date_from,
)

# Appendix A.4 maps the two appointment tables to these without naming their fields; F-22 names them
# when it builds the load (as F-06 did for patient documents). Tbl_Holiday and Tbl_Leave hold no rows
# (Appendix A), so holiday and leave columns are marked "(added)".
_ENTRY = "Tbl_AppointmentEntry ({}; field named by F-22)"
_HISTORY = "Tbl_AppointmentRescheduledHistory ({}; field named by F-22)"

sources(
    Appointment,
    patient_id=_ENTRY.format("patient"),
    doctor_id=_ENTRY.format("doctor"),
    branch_id=_ENTRY.format("branch"),
    appointment_type_id=_ENTRY.format("appointment type"),
    local_date=_ENTRY.format("date"),
    starts_at=_ENTRY.format("date and start time"),
    ends_at=_ENTRY.format("date and end time"),
    status=_ENTRY.format("status"),
    note=_ENTRY.format("remarks"),
    source=ADDED,
    overbooked=ADDED,
    arrived_at=ADDED,
    visit_id=ADDED,
    missed_at=ADDED,
    rebooked_from_id=ADDED,
    journey_id=ADDED,
)
sources(
    AppointmentStatusEvent,
    appointment_id=_HISTORY.format("appointment"),
    at=_HISTORY.format("when"),
    user_id=_HISTORY.format("who"),
    from_starts_at=_HISTORY.format("old date and time"),
    to_starts_at=_HISTORY.format("new date and time"),
    reason=_HISTORY.format("reason"),
    branch_id=_HISTORY.format("the appointment's branch"),
    kind=ADDED,
    from_doctor_id=ADDED,
    to_doctor_id=ADDED,
    overbooked=ADDED,
    visit_id=ADDED,
    cutoff_at=ADDED,
)
sources(Holiday, holiday_date=ADDED, name=ADDED, branch_id=ADDED)
sources(
    DoctorLeave,
    doctor_id=ADDED,
    date_from=ADDED,
    date_to=ADDED,
    branch_id=ADDED,
    from_time=ADDED,
    to_time=ADDED,
    reason=ADDED,
)
