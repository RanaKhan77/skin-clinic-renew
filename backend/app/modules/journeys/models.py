"""Treatment journeys, their notes, sessions and events (F-10-T1; Master PRD F-10-T01; PRD #62 req. 1,
5, 10, 22; tech spec #62 §Contracts, migration ``f_10_treatment_journeys``; Master PRD §12 4.7).

Every table belongs to the organisation and a branch (inv#2: ``scoped``), has the shared columns,
``version`` and the legacy trace (inv#14), and is audited by the session hook (inv#6). Nothing is
deleted (inv#5): notes and events are append-only, a session is undone, never removed. The text of a
note never reaches the activity history (``__audit_masked__``; inv#21). Times are stored in UTC; the
start and session dates are the branch's calendar dates.
"""

from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BranchScoped, CoreColumns, LegacyTrace
from app.modules.journeys import rules
from app.modules.masters.models.lists import sources, table_args

STATUS_LEN = 20
FIELDS_LEN = 200
ADDED = "(added)"


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class TreatmentJourney(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A patient's course of treatment for one concern, at one branch, with a treating doctor."""

    __tablename__ = "treatment_journey"

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    treatment_category_id: Mapped[int] = mapped_column(BigInteger, _fk("treatment_category"), nullable=False)
    treatment_id: Mapped[int | None] = mapped_column(
        BigInteger,
        _fk("procedure_master"),
        comment="Empty only while journeys.require_treatment is off",
    )
    doctor_id: Mapped[int] = mapped_column(
        BigInteger, _fk("doctor"), nullable=False, comment="The treating doctor"
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's calendar date")
    planned_sessions: Mapped[int | None] = mapped_column(Integer, comment="Empty: no session plan")
    status: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False, server_default=rules.ACTIVE)
    origin: Mapped[str] = mapped_column(
        String(STATUS_LEN), nullable=False, server_default=rules.PATIENT, comment="patient or consultation"
    )
    closed_at: Mapped[datetime | None] = mapped_column(comment="Set when Completed or Discontinued")
    closed_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))

    __table_args__ = table_args(
        "treatment_journey",
        "Added (Master PRD §12 4.7); migrated journeys (D-35) come with F-22",
        CheckConstraint(
            f"planned_sessions IS NULL OR planned_sessions BETWEEN 1 AND {rules.PLANNED_MAX}",
            name="planned_sessions_range",
        ),
        CheckConstraint(_in("status", rules.STATUSES), name="status"),
        CheckConstraint(_in("origin", rules.ORIGINS), name="origin"),
        CheckConstraint(
            f"({_in('status', rules.CLOSED)}) = (closed_at IS NOT NULL)", name="closed_when_closed"
        ),
    )


class JourneyNote(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A note on a journey: a plain note, an outcome, a reopen reason or a session-undo reason
    (append-only; the text is masked in the activity history)."""

    __tablename__ = "journey_note"
    __audit_masked__ = ("text",)

    journey_id: Mapped[int] = mapped_column(BigInteger, _fk("treatment_journey"), nullable=False)
    kind: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    written_at: Mapped[datetime] = mapped_column(nullable=False)

    __table_args__ = table_args(
        "journey_note",
        "Added (Master PRD §12 4.7); append-only",
        CheckConstraint(_in("kind", rules.NOTE_KINDS), name="kind"),
    )


class JourneySession(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One session of a journey: attended (from an arrival), completed, or undone (never deleted)."""

    __tablename__ = "journey_session"

    journey_id: Mapped[int] = mapped_column(BigInteger, _fk("treatment_journey"), nullable=False)
    appointment_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("appointment"), comment="Empty for a session recorded without an appointment"
    )
    session_date: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's calendar date")
    status: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False)
    source: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False)
    attended_at: Mapped[datetime | None] = mapped_column(comment="Set when created by an arrival")
    completed_at: Mapped[datetime | None] = mapped_column()
    completed_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))

    __table_args__ = table_args(
        "journey_session",
        "Added (F-10); F-13 records completions from procedures here",
        CheckConstraint(_in("status", rules.SESSION_STATUSES), name="status"),
        CheckConstraint(_in("source", rules.SESSION_SOURCES), name="source"),
        CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)", name="completed_when_completed"
        ),
        CheckConstraint("(source = 'appointment') = (appointment_id IS NOT NULL)", name="appointment_source"),
        CheckConstraint(
            "status <> 'attended' OR appointment_id IS NOT NULL", name="attended_has_appointment"
        ),
        CheckConstraint("status <> 'undone' OR appointment_id IS NULL", name="undone_has_no_appointment"),
    )


class JourneyEvent(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One change of a journey, its notes or its sessions (append-only): the timeline's own items."""

    __tablename__ = "journey_event"

    journey_id: Mapped[int] = mapped_column(BigInteger, _fk("treatment_journey"), nullable=False)
    kind: Mapped[str] = mapped_column(String(STATUS_LEN), nullable=False)
    at: Mapped[datetime] = mapped_column(nullable=False)
    user_id: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    from_status: Mapped[str | None] = mapped_column(String(STATUS_LEN))
    to_status: Mapped[str | None] = mapped_column(String(STATUS_LEN))
    note_id: Mapped[int | None] = mapped_column(BigInteger, _fk("journey_note"))
    session_id: Mapped[int | None] = mapped_column(BigInteger, _fk("journey_session"))
    fields: Mapped[str | None] = mapped_column(
        String(FIELDS_LEN), comment="The names of the fields an edit changed, never their values"
    )

    __table_args__ = table_args(
        "journey_event",
        "Added (F-10); append-only",
        CheckConstraint(_in("kind", rules.EVENT_KINDS), name="kind"),
    )


Index("ix_treatment_journey_patient_status", TreatmentJourney.patient_id, TreatmentJourney.status)
Index(
    "ix_treatment_journey_branch_status_start",
    TreatmentJourney.branch_id,
    TreatmentJourney.status,
    TreatmentJourney.start_date,
)
Index("ix_treatment_journey_doctor_status", TreatmentJourney.doctor_id, TreatmentJourney.status)
Index("ix_treatment_journey_treatment_category_id", TreatmentJourney.treatment_category_id)
Index("ix_journey_note_journey_written_at", JourneyNote.journey_id, JourneyNote.written_at)
Index(
    "ix_journey_session_journey_status_date",
    JourneySession.journey_id,
    JourneySession.status,
    JourneySession.session_date,
)
# One session per appointment (PRD #62 req. 22): a repeated arrival cannot write a second one.
Index(
    "ux_journey_session_appointment_id",
    JourneySession.appointment_id,
    unique=True,
    postgresql_where=text("appointment_id IS NOT NULL"),
)
Index("ix_journey_event_journey_at", JourneyEvent.journey_id, JourneyEvent.at)

# No table of the current application holds journeys (D-35: F-22 forms them from migrated history),
# so every column is marked "(added)".
sources(
    TreatmentJourney,
    **{c: ADDED for c in ("patient_id", "treatment_category_id", "treatment_id", "doctor_id",
                          "start_date", "planned_sessions", "status", "origin", "closed_at",
                          "closed_by", "branch_id")},
)  # fmt: skip
sources(
    JourneyNote, **{c: ADDED for c in ("journey_id", "kind", "text", "author_id", "written_at", "branch_id")}
)
sources(
    JourneySession,
    **{c: ADDED for c in ("journey_id", "appointment_id", "session_date", "status", "source",
                          "attended_at", "completed_at", "completed_by", "branch_id")},
)  # fmt: skip
sources(
    JourneyEvent,
    **{c: ADDED for c in ("journey_id", "kind", "at", "user_id", "from_status", "to_status", "note_id",
                          "session_id", "fields", "branch_id")},
)  # fmt: skip
