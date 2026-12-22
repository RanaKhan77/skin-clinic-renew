"""Consultations, their versions, journey links, vitals, diagnoses, procedure recommendations,
prescriptions, investigations, follow-ups and typed notes with versions (F-09-T1 schema; Master PRD
F-09-T01; PRD #78 req. 3 to 11; tech spec #78 §Contracts, migration ``f_09_consultation``; Master PRD
§12 4.5, 4.6, 4.10, 4.11).

Every table belongs to the organisation and a branch (inv#2: ``scoped``; the visit's branch), has the
shared columns, ``version`` and the legacy trace (inv#14), and is audited by the session hook (inv#6).
Nothing is deleted (inv#5): an item left out of a save is deactivated, versions and note texts are
append-only. Every free-text column is clinical text, masked in the audit row (``__audit_masked__``;
inv#21). Times are stored in UTC; ``consulted_on``, planned and due dates are the branch's calendar dates.
F-09 writes these tables; F-22 loads the clinic's past case sheets into them (``origin = migration``;
Master PRD §9.14.3, §9.14.4). Models import nothing but ``models.base``, the masters' helpers and the
rules, so F-10's timeline can read them without an import loop.
"""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BranchScoped, CoreColumns, LegacyTrace
from app.modules.consultations import rules
from app.modules.followups import statuses as fstatus
from app.modules.masters.models.lists import sources, table_args

ADDED = "(added)"
HISTORY = "Tbl_TreatmentHistory"  # Master PRD §9.14.3, loaded by F-22
LINES = "Tbl_TreatmentPrescription"  # Master PRD §9.14.4, loaded by F-22


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def _both_or_neither(*columns: str) -> str:
    return " OR ".join(
        (" AND ".join(f"{c} IS NOT NULL" for c in columns), " AND ".join(f"{c} IS NULL" for c in columns))
    )


class Consultation(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A doctor's consultation (case sheet) of one visit of a patient, at the visit's branch: a draft until
    submitted, locked on submit, reopened with a reason (PRD #78 req. 3, 10)."""

    __tablename__ = "consultation"
    __audit_masked__ = ("billing_comment", "allergies", "reopen_reason")

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    visit_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("visit"), comment="Empty only for a case sheet loaded by the migration"
    )
    doctor_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("doctor"), comment="The visit's doctor; empty only for an unmatched migrated name"
    )
    consulted_on: Mapped[date] = mapped_column(Date, nullable=False, comment="The branch's calendar date")
    status: Mapped[str] = mapped_column(String(rules.STATUS_LEN), nullable=False, server_default=rules.DRAFT)
    origin: Mapped[str] = mapped_column(
        String(rules.STATUS_LEN), nullable=False, server_default=rules.CLINIC, comment="clinic or migration"
    )
    submitted_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", comment="The number of the last submitted version"
    )
    billing_comment: Mapped[str | None] = mapped_column(String(rules.TEXT_MAX), comment="Note for the desk")
    allergies: Mapped[str | None] = mapped_column(String(rules.TEXT_MAX))
    reopen_reason: Mapped[str | None] = mapped_column(String(rules.TEXT_MAX), comment="Set while reopened")
    reopened_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    reopened_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = table_args(
        "consultation",
        f"Added (Master PRD §12 4.5); past case sheets from {HISTORY} (A.2 9.14.3) by F-22",
        CheckConstraint(_in("status", rules.STATUSES), name="status"),
        CheckConstraint(_in("origin", rules.ORIGINS), name="origin"),
        CheckConstraint(
            f"origin = '{rules.MIGRATION}' OR visit_id IS NOT NULL", name="visit_unless_migration"
        ),
        CheckConstraint(
            f"origin = '{rules.MIGRATION}' OR doctor_id IS NOT NULL", name="doctor_unless_migration"
        ),
        CheckConstraint("submitted_version >= 0", name="submitted_version_range"),
        CheckConstraint(
            f"(status = '{rules.REOPENED}') = (reopen_reason IS NOT NULL) AND "
            f"(status = '{rules.REOPENED}') = (reopened_by IS NOT NULL) AND "
            f"(status = '{rules.REOPENED}') = (reopened_at IS NOT NULL)",
            name="reopened_together",
        ),
    )


class ConsultationVersion(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One submitted version of a consultation: the full content as a snapshot, with who submitted it and
    when, and for a resubmit the reopen's reason, who and when (append-only)."""

    __tablename__ = "consultation_version"
    __audit_masked__ = ("snapshot", "reopen_reason")

    consultation_id: Mapped[int] = mapped_column(BigInteger, _fk("consultation"), nullable=False)
    number: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="1, 2, 3 ... within the consultation"
    )
    submitted_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    submitted_at: Mapped[datetime] = mapped_column(nullable=False)
    reopen_reason: Mapped[str | None] = mapped_column(String(rules.TEXT_MAX), comment="Empty for number 1")
    reopened_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    reopened_at: Mapped[datetime | None] = mapped_column()
    snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, comment="The full content at that submit (schema version 1)"
    )

    __table_args__ = table_args(
        "consultation_version",
        "Added (F-09); one migrated version 1 per past case sheet by F-22; append-only",
        CheckConstraint("number >= 1", name="number_range"),
    )


class ConsultationJourney(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A treatment journey the consultation covers (REQ-CON-004, D-33)."""

    __tablename__ = "consultation_journey"

    consultation_id: Mapped[int] = mapped_column(BigInteger, _fk("consultation"), nullable=False)
    journey_id: Mapped[int] = mapped_column(BigInteger, _fk("treatment_journey"), nullable=False)
    started_here: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="false",
        comment="The journey was started from this consultation",
    )

    __table_args__ = table_args(
        "consultation_journey",
        "Added (Master PRD §12 4.5); links of migrated case sheets by F-22 (REQ-MIG-113)",
    )


class ConsultationVital(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One clinical field (vital) recorded on the consultation: a number or a short text (VR-024)."""

    __tablename__ = "consultation_vital"
    __audit_masked__ = ("value_text",)

    consultation_id: Mapped[int] = mapped_column(BigInteger, _fk("consultation"), nullable=False)
    clinical_field_id: Mapped[int] = mapped_column(BigInteger, _fk("clinical_field"), nullable=False)
    value_number: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), comment="For a number field")
    value_text: Mapped[str | None] = mapped_column(String(rules.VITAL_TEXT_MAX), comment="For a text field")

    __table_args__ = table_args(
        "consultation_vital",
        "Added (Master PRD §12 4.5)",
        CheckConstraint("(value_number IS NULL) <> (value_text IS NULL)", name="one_value"),
    )


class ConsultationDiagnosis(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A diagnosis: a keyword of the master with an optional qualifier, or free text alone (VR-025, D-09),
    tagged to a journey."""

    __tablename__ = "consultation_diagnosis"
    __audit_masked__ = ("text",)

    consultation_id: Mapped[int] = mapped_column(BigInteger, _fk("consultation"), nullable=False)
    diagnosis_keyword_id: Mapped[int | None] = mapped_column(BigInteger, _fk("diagnosis_keyword"))
    text: Mapped[str | None] = mapped_column(String(rules.TEXT_MAX), comment="Free text or a qualifier")
    journey_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("treatment_journey"), comment="Empty only where journeys are switched off"
    )
    sort_order: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = table_args(
        "consultation_diagnosis",
        f"Added (Master PRD §12 4.5); {HISTORY}.diagnosis as text rows by F-22",
        CheckConstraint("diagnosis_keyword_id IS NOT NULL OR text IS NOT NULL", name="keyword_or_text"),
    )


class ConsultationProcedure(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A procedure recommendation (REQ-CON-005, VR-027), tagged to a journey; F-12 confirms it and sets the
    acted-on mark."""

    __tablename__ = "consultation_procedure"
    __audit_masked__ = ("instructions",)

    consultation_id: Mapped[int] = mapped_column(BigInteger, _fk("consultation"), nullable=False)
    procedure_master_id: Mapped[int] = mapped_column(BigInteger, _fk("procedure_master"), nullable=False)
    journey_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("treatment_journey"), comment="Empty only where journeys are switched off"
    )
    instructions: Mapped[str | None] = mapped_column(String(rules.TEXT_MAX))
    planned_sessions: Mapped[int | None] = mapped_column(Integer)
    planned_on: Mapped[date | None] = mapped_column(Date, comment="The branch's calendar date")
    planned_time: Mapped[time | None] = mapped_column(Time)
    acted_on_at: Mapped[datetime | None] = mapped_column(comment="Set by F-12 when confirmed")
    acted_on_kind: Mapped[str | None] = mapped_column(String(rules.ACTED_ON_KIND_LEN))
    sort_order: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = table_args(
        "consultation_procedure",
        "Added (F-09); procedure recommendations, confirmed by F-12",
        CheckConstraint(
            f"planned_sessions IS NULL OR planned_sessions BETWEEN 1 AND {rules.PLANNED_MAX}",
            name="planned_sessions_range",
        ),
        CheckConstraint(_both_or_neither("acted_on_at", "acted_on_kind"), name="acted_on_together"),
    )


class Prescription(CoreColumns, BranchScoped, LegacyTrace, Base):
    """The prescription of a consultation: its optional free text and its lines (REQ-CON-006)."""

    __tablename__ = "prescription"
    __audit_masked__ = ("text",)

    consultation_id: Mapped[int] = mapped_column(BigInteger, _fk("consultation"), nullable=False)
    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    text: Mapped[str | None] = mapped_column(String(rules.PRESCRIPTION_TEXT_MAX), comment="Prescription text")

    __table_args__ = table_args(
        "prescription", f"Added (Master PRD §12 4.11); {HISTORY}.prescription (free text) by F-22"
    )


class PrescriptionLine(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A medicine line of a prescription (VR-028), tagged to a journey; F-15 dispenses it and sets the
    acted-on mark."""

    __tablename__ = "prescription_line"
    __audit_masked__ = ("dosage", "remarks")

    prescription_id: Mapped[int] = mapped_column(BigInteger, _fk("prescription"), nullable=False)
    medicine_id: Mapped[int] = mapped_column(BigInteger, _fk("medicine"), nullable=False)
    journey_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("treatment_journey"), comment="Empty only where journeys are switched off"
    )
    unit_id: Mapped[int | None] = mapped_column(BigInteger, _fk("unit"))
    dosage: Mapped[str | None] = mapped_column(String(rules.DOSAGE_MAX))
    days: Mapped[int | None] = mapped_column(Integer)
    remarks: Mapped[str | None] = mapped_column(String(rules.TEXT_MAX))
    acted_on_at: Mapped[datetime | None] = mapped_column(comment="Set by F-15 when dispensed")
    acted_on_kind: Mapped[str | None] = mapped_column(String(rules.ACTED_ON_KIND_LEN))
    sort_order: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = table_args(
        "prescription_line",
        f"Added (Master PRD §12 4.11); {LINES} (A.2 9.14.4) by F-22",
        CheckConstraint(f"days IS NULL OR days BETWEEN 1 AND {rules.DAYS_MAX}", name="days_range"),
        CheckConstraint(_both_or_neither("acted_on_at", "acted_on_kind"), name="acted_on_together"),
    )


class InvestigationOrder(CoreColumns, BranchScoped, LegacyTrace, Base):
    """An investigation advised on the consultation (VR-029), tagged to a journey."""

    __tablename__ = "investigation_order"
    __audit_masked__ = ("remarks",)

    consultation_id: Mapped[int] = mapped_column(BigInteger, _fk("consultation"), nullable=False)
    investigation_id: Mapped[int] = mapped_column(BigInteger, _fk("investigation"), nullable=False)
    journey_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("treatment_journey"), comment="Empty only where journeys are switched off"
    )
    remarks: Mapped[str | None] = mapped_column(String(rules.TEXT_MAX))

    __table_args__ = table_args("investigation_order", "Added (Master PRD §12 4.5)")


class FollowUp(CoreColumns, BranchScoped, LegacyTrace, Base):
    """The follow-up decision of a consultation (VR-030): a date, an interval (converted to a date) or not
    required; a date or an interval is tagged to a journey.

    F-16 (decision 7910169204 on #106, scope 1) adds its own facts. F-09 keeps writing ``kind``,
    ``due_on`` and ``journey_id`` on each draft save; the lists read only F-16's columns, which a
    submit copies over (``followups.hooks.on_submitted``): ``list_due_on`` and ``list_journey_id`` are
    the date and treatment of the last submitted version, so a reopened consultation changes nothing
    on the lists until it is submitted again. The row a consultation's first submit puts on the list
    (``state`` set) keeps that role for good, with its calls and any booking, even when F-09 later
    replaces its active row. A follow-up added by hand (``source`` manual) has no consultation and sets
    both at once."""

    __tablename__ = "follow_up"
    __audit_masked__ = ("purpose", "note", "close_reason", "reopen_reason")

    consultation_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("consultation"), comment="Empty for a follow-up added by hand or from a session"
    )
    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    journey_id: Mapped[int | None] = mapped_column(BigInteger, _fk("treatment_journey"))
    kind: Mapped[str] = mapped_column(String(rules.STATUS_LEN), nullable=False)
    due_on: Mapped[date | None] = mapped_column(Date, comment="The branch's calendar date")
    interval_count: Mapped[int | None] = mapped_column(Integer)
    interval_unit: Mapped[str | None] = mapped_column(String(10))
    # --- F-16 -------------------------------------------------------------------------------------
    source: Mapped[str] = mapped_column(
        String(fstatus.STATE_LEN), nullable=False, server_default=fstatus.CONSULTATION,
        comment="consultation, manual or session",
    )  # fmt: skip
    purpose: Mapped[str | None] = mapped_column(
        String(fstatus.PURPOSE_LEN), comment="What it is for; required when added by hand"
    )
    note: Mapped[str | None] = mapped_column(String(fstatus.NOTE_LEN))
    state: Mapped[str | None] = mapped_column(
        String(fstatus.STATE_LEN), comment="open, booked, done or closed; empty until put on the list"
    )
    list_due_on: Mapped[date | None] = mapped_column(
        Date, comment="The due date the lists use (the last submitted one); empty: not on the lists"
    )
    list_journey_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("treatment_journey"), comment="The treatment the lists use (the last submitted one)"
    )
    appointment_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("appointment"), comment="The appointment booked from it"
    )
    booked_at: Mapped[datetime | None] = mapped_column()
    booked_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    done_at: Mapped[datetime | None] = mapped_column(comment="When the patient arrived for the booking")
    closed_at: Mapped[datetime | None] = mapped_column()
    closed_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    close_reason: Mapped[str | None] = mapped_column(String(fstatus.REASON_LEN))
    reopened_at: Mapped[datetime | None] = mapped_column(comment="The last reopen after a close")
    reopened_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    reopen_reason: Mapped[str | None] = mapped_column(String(fstatus.REASON_LEN))

    __table_args__ = table_args(
        "follow_up",
        f"Added (Master PRD §12 4.10); {HISTORY}.nextfollowupdate by F-22",
        CheckConstraint(_in("source", fstatus.SOURCES), name="source"),
        CheckConstraint(
            f"(source = '{fstatus.CONSULTATION}') = (consultation_id IS NOT NULL)",
            name="consultation_by_source",
        ),
        CheckConstraint(f"source <> '{fstatus.MANUAL}' OR purpose IS NOT NULL", name="manual_has_purpose"),
        CheckConstraint(f"state IS NULL OR {_in('state', fstatus.STATES)}", name="state"),
        CheckConstraint("list_due_on IS NULL OR state IS NOT NULL", name="listed_has_state"),
        CheckConstraint(
            f"state IS NULL OR state <> '{fstatus.BOOKED}' OR appointment_id IS NOT NULL",
            name="booked_has_appointment",
        ),
        CheckConstraint(
            f"state IS NULL OR state NOT IN ('{fstatus.OPEN}', '{fstatus.CLOSED}') OR appointment_id IS NULL",
            name="open_has_no_appointment",
        ),
        CheckConstraint(
            f"(state IS NOT NULL AND state = '{fstatus.CLOSED}') = (closed_at IS NOT NULL) "
            "AND (closed_at IS NULL) = (close_reason IS NULL)",
            name="closed_together",
        ),
        CheckConstraint("(reopened_at IS NULL) = (reopen_reason IS NULL)", name="reopened_together"),
        CheckConstraint(_in("kind", rules.FOLLOW_UP_KINDS), name="kind"),
        CheckConstraint(
            f"interval_count IS NULL OR interval_count BETWEEN 1 AND {rules.INTERVAL_MAX}",
            name="interval_count_range",
        ),
        CheckConstraint(
            f"interval_unit IS NULL OR {_in('interval_unit', rules.INTERVAL_UNITS)}", name="interval_unit"
        ),
        CheckConstraint(
            f"kind <> '{rules.FOLLOW_UP_NOT_REQUIRED}' OR (due_on IS NULL AND journey_id IS NULL "
            "AND interval_count IS NULL AND interval_unit IS NULL)",
            name="not_required_is_empty",
        ),
        CheckConstraint(
            f"kind <> '{rules.FOLLOW_UP_DATE}' OR (due_on IS NOT NULL AND interval_count IS NULL "
            "AND interval_unit IS NULL)",
            name="date_has_due_on",
        ),
        CheckConstraint(
            f"kind <> '{rules.FOLLOW_UP_INTERVAL}' OR (due_on IS NOT NULL AND interval_count IS NOT NULL "
            "AND interval_unit IS NOT NULL)",
            name="interval_has_all",
        ),
    )


class VoiceNote(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A clinical notes field of a consultation (complaints, findings, treatment advised); its texts are
    the versions in ``voice_note_text`` (REQ-VOI-001 to REQ-VOI-004)."""

    __tablename__ = "voice_note"

    consultation_id: Mapped[int] = mapped_column(BigInteger, _fk("consultation"), nullable=False)
    field: Mapped[str] = mapped_column(String(30), nullable=False)

    __table_args__ = table_args(
        "voice_note",
        "Added (Master PRD §12 4.6); F-13 adds its procedure notes",
        CheckConstraint(_in("field", rules.NOTE_FIELDS), name="field"),
    )


class VoiceNoteText(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One version of a notes field: its text, its source (typed until the voice pilot), who saved it and
    when, and the doctor's reviewed mark (append-only; BR-VOI-019 to BR-VOI-022)."""

    __tablename__ = "voice_note_text"
    __audit_masked__ = ("text",)

    voice_note_id: Mapped[int] = mapped_column(BigInteger, _fk("voice_note"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False, comment="1, 2, 3 ... within the field")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(rules.STATUS_LEN), nullable=False, server_default=rules.TYPED)
    saved_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    saved_at: Mapped[datetime] = mapped_column(nullable=False)
    reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    reviewed_at: Mapped[datetime | None] = mapped_column()

    __table_args__ = table_args(
        "voice_note_text",
        f"Added (Master PRD §12 4.6); {HISTORY}.findings and .treatment as version 1 (migrated) by F-22",
        CheckConstraint("number >= 1", name="number_range"),
        CheckConstraint(_in("source", rules.NOTE_SOURCES), name="source"),
        CheckConstraint(
            "reviewed = (reviewed_by IS NOT NULL) AND reviewed = (reviewed_at IS NOT NULL)",
            name="reviewed_together",
        ),
    )


# A visit has at most one active consultation (the backstop of the one-per-visit rule).
Index(
    "uq_consultation_visit",
    Consultation.visit_id,
    unique=True,
    postgresql_where=text("is_active AND visit_id IS NOT NULL"),
)
Index("ix_consultation_patient_consulted_on", Consultation.patient_id, Consultation.consulted_on)
Index("ix_consultation_doctor_consulted_on", Consultation.doctor_id, Consultation.consulted_on)
Index(
    "uq_consultation_version_number",
    ConsultationVersion.consultation_id,
    ConsultationVersion.number,
    unique=True,
)
Index(
    "uq_consultation_journey_link",
    ConsultationJourney.consultation_id,
    ConsultationJourney.journey_id,
    unique=True,
    postgresql_where=text("is_active"),
)
Index("ix_consultation_journey_journey_id", ConsultationJourney.journey_id)
Index(
    "uq_consultation_vital_field",
    ConsultationVital.consultation_id,
    ConsultationVital.clinical_field_id,
    unique=True,
    postgresql_where=text("is_active"),
)
Index("ix_consultation_vital_clinical_field_id", ConsultationVital.clinical_field_id)
Index("ix_consultation_diagnosis_consultation_id", ConsultationDiagnosis.consultation_id)
Index("ix_consultation_diagnosis_diagnosis_keyword_id", ConsultationDiagnosis.diagnosis_keyword_id)
Index("ix_consultation_diagnosis_journey_id", ConsultationDiagnosis.journey_id)
Index("ix_consultation_procedure_consultation_id", ConsultationProcedure.consultation_id)
Index("ix_consultation_procedure_procedure_master_id", ConsultationProcedure.procedure_master_id)
Index("ix_consultation_procedure_journey_id", ConsultationProcedure.journey_id)
Index(
    "uq_prescription_consultation",
    Prescription.consultation_id,
    unique=True,
    postgresql_where=text("is_active"),
)
Index("ix_prescription_patient_id", Prescription.patient_id)
Index("ix_prescription_line_prescription_id", PrescriptionLine.prescription_id)
Index("ix_prescription_line_medicine_id", PrescriptionLine.medicine_id)
Index("ix_prescription_line_journey_id", PrescriptionLine.journey_id)
Index("ix_investigation_order_consultation_id", InvestigationOrder.consultation_id)
Index("ix_investigation_order_investigation_id", InvestigationOrder.investigation_id)
Index("ix_investigation_order_journey_id", InvestigationOrder.journey_id)
Index(
    "uq_follow_up_consultation",
    FollowUp.consultation_id,
    unique=True,
    postgresql_where=text("is_active"),
)
Index("ix_follow_up_patient_due_on", FollowUp.patient_id, FollowUp.due_on)
Index("ix_follow_up_journey_id", FollowUp.journey_id)
# F-16: the lists read a branch's listed follow-ups by state and date; one follow-up per appointment.
Index(
    "ix_follow_up_branch_state_list_due_on",
    FollowUp.branch_id,
    FollowUp.state,
    FollowUp.list_due_on,
    postgresql_where=text("list_due_on IS NOT NULL"),
)
Index("ix_follow_up_list_journey_id", FollowUp.list_journey_id)
Index(
    "uq_follow_up_appointment_id",
    FollowUp.appointment_id,
    unique=True,
    postgresql_where=text("appointment_id IS NOT NULL"),
)
Index("uq_voice_note_field", VoiceNote.consultation_id, VoiceNote.field, unique=True)
Index("uq_voice_note_text_number", VoiceNoteText.voice_note_id, VoiceNoteText.number, unique=True)

# Every column names the field of the current application that fills it (REQ-DM-008), or "(added)".
sources(
    Consultation,
    patient_id=f"{HISTORY}.pid",
    visit_id=f"{HISTORY}.treatmentdate (the patient's visit of that date, where one exists)",
    doctor_id=f"{HISTORY}.doctor (matched by name)",
    consulted_on=f"{HISTORY}.treatmentdate",
    status=ADDED,
    origin=ADDED,
    submitted_version=ADDED,
    billing_comment=ADDED,
    allergies=ADDED,
    reopen_reason=ADDED,
    reopened_by=ADDED,
    reopened_at=ADDED,
    branch_id=f"{HISTORY}.branchid",
)
sources(
    ConsultationVersion,
    **{c: ADDED for c in ("consultation_id", "number", "submitted_by", "reopen_reason", "reopened_by",
                          "reopened_at", "snapshot", "branch_id")},
    submitted_at=f"{HISTORY}.addedon",
)  # fmt: skip
sources(ConsultationJourney, consultation_id=ADDED, journey_id=ADDED, started_here=ADDED, branch_id=ADDED)
sources(
    ConsultationVital,
    consultation_id=ADDED,
    clinical_field_id=ADDED,
    value_number=ADDED,
    value_text=ADDED,
    branch_id=ADDED,
)
sources(
    ConsultationDiagnosis,
    consultation_id=f"{HISTORY}.id",
    diagnosis_keyword_id=f"{HISTORY}.diagnosis (linked where the text matches the master)",
    text=f"{HISTORY}.diagnosis",
    journey_id=ADDED,
    sort_order=ADDED,
    branch_id=f"{HISTORY}.branchid",
)
sources(
    ConsultationProcedure,
    **{c: ADDED for c in ("consultation_id", "procedure_master_id", "journey_id", "instructions",
                          "planned_sessions", "planned_on", "planned_time", "acted_on_at", "acted_on_kind",
                          "sort_order", "branch_id")},
)  # fmt: skip
sources(
    Prescription,
    consultation_id=f"{HISTORY}.id",
    patient_id=f"{HISTORY}.pid",
    text=f"{HISTORY}.prescription",
    branch_id=f"{HISTORY}.branchid",
)
sources(
    PrescriptionLine,
    prescription_id=f"{LINES}.trhistoryid",
    medicine_id=f"{LINES}.itemcode",
    journey_id=ADDED,
    unit_id=f"{LINES}.unit",
    dosage=f"{LINES}.dosage",
    days=f"{LINES}.days",
    remarks=f"{LINES}.remarks",
    acted_on_at=ADDED,
    acted_on_kind=ADDED,
    sort_order=ADDED,
    branch_id=ADDED,
)
sources(
    InvestigationOrder,
    consultation_id=ADDED,
    investigation_id=ADDED,
    journey_id=ADDED,
    remarks=ADDED,
    branch_id=ADDED,
)
sources(
    FollowUp,
    consultation_id=f"{HISTORY}.id",
    patient_id=f"{HISTORY}.pid",
    journey_id=ADDED,
    kind=f"{HISTORY}.nextfollowupdate (1 Jan 1900: none)",
    due_on=f"{HISTORY}.nextfollowupdate",
    interval_count=ADDED,
    interval_unit=ADDED,
    branch_id=f"{HISTORY}.branchid",
    **{c: ADDED for c in ("source", "purpose", "note", "state", "list_due_on", "list_journey_id",
                          "appointment_id", "booked_at", "booked_by", "done_at", "closed_at", "closed_by",
                          "close_reason", "reopened_at", "reopened_by", "reopen_reason")},
)  # fmt: skip
sources(VoiceNote, consultation_id=f"{HISTORY}.id", field=ADDED, branch_id=f"{HISTORY}.branchid")
sources(
    VoiceNoteText,
    voice_note_id=ADDED,
    number=ADDED,
    text=f"{HISTORY}.findings, {HISTORY}.treatment",
    source=ADDED,
    saved_by=f"{HISTORY}.addedby",
    saved_at=f"{HISTORY}.addedon",
    reviewed=ADDED,
    reviewed_by=ADDED,
    reviewed_at=ADDED,
    branch_id=f"{HISTORY}.branchid",
)
