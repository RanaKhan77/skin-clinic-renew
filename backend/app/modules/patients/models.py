"""Patients, visits, the patient ledger and patient documents (F-06-T1; Master PRD F-06-T01; PRD #44
req. 3, 7, 9, 10; tech spec #44 §Contracts; Appendix A.2 9.14.1 and 9.14.2).

Every table belongs to the organisation and the branch (inv#2: ``scoped``), has the shared columns
and the legacy trace (inv#14) and is audited (inv#6). Money is ``numeric(12,2)`` (inv#10). Nothing
is deleted: a duplicate is closed into the kept patient (``closed_into_id``), never removed (inv#5).
The visit table was planned for F-09-T01 and is built here, because the visit opens at reception.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import NAME_LEN, NUMBER_LEN, Base, BranchScoped, CoreColumns, LegacyTrace, Money
from app.modules.masters.models.lists import sources, table_args

MOBILE_LEN = 20
TITLE_LEN = 20
NOTE_LEN = 30
REASON_LEN = 200
# The ledger entry kinds: F-06's opening balance and the money events F-11 posts (tech spec #95 Patient
# ledger). Each F-11 kind links exactly the one record it posts.
OPENING_BALANCE = "opening_balance"
BILL_KINDS = ("bill", "bill_adjust", "bill_cancel")
LEDGER_KINDS = (OPENING_BALANCE, *BILL_KINDS, "payment", "refund")
LEDGER_REFERENCE = (
    "(entry_kind = 'opening_balance' AND bill_id IS NULL AND payment_id IS NULL AND refund_id IS NULL)"
    " OR (entry_kind IN ('bill', 'bill_adjust', 'bill_cancel') AND bill_id IS NOT NULL"
    " AND payment_id IS NULL AND refund_id IS NULL)"
    " OR (entry_kind = 'payment' AND payment_id IS NOT NULL AND bill_id IS NULL AND refund_id IS NULL)"
    " OR (entry_kind = 'refund' AND refund_id IS NOT NULL AND bill_id IS NULL AND payment_id IS NULL)"
)
# The four close columns are set and cleared together (F-06-T3, REQ-REG-009).
CLOSED_TOGETHER = (
    "(closed_into_id IS NULL AND closed_at IS NULL AND closed_by IS NULL AND closed_reason IS NULL)"
    " OR (closed_into_id IS NOT NULL AND closed_at IS NOT NULL AND closed_by IS NOT NULL"
    " AND closed_reason IS NOT NULL)"
)


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


class Patient(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A patient of a clinic branch (the registering branch). Closed duplicates keep their row."""

    __tablename__ = "patient"

    patient_number: Mapped[str] = mapped_column(
        String(NUMBER_LEN), nullable=False, comment="Unique per organisation; migrated numbers kept (D-04)"
    )
    title: Mapped[str | None] = mapped_column(String(TITLE_LEN), comment="Mr, Mrs, Ms, Dr, ...")
    full_name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    mobile: Mapped[str | None] = mapped_column(
        String(MOBILE_LEN), comment="Normalised (+91 and 10 digits); required for new patients"
    )
    alternate_phone: Mapped[str | None] = mapped_column(String(MOBILE_LEN), comment="Alternate or emergency")
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    dob_is_estimated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="Worked out from an age"
    )
    gender_id: Mapped[int | None] = mapped_column(BigInteger, _fk("gender"))
    email: Mapped[str | None] = mapped_column(String(NAME_LEN))
    address: Mapped[str | None] = mapped_column(Text)
    country_id: Mapped[int | None] = mapped_column(BigInteger, _fk("country"))
    notes: Mapped[str | None] = mapped_column(Text, comment="Comments")
    enquiry_source_id: Mapped[int | None] = mapped_column(BigInteger, _fk("enquiry_source"))
    referral_agent_id: Mapped[int | None] = mapped_column(BigInteger, _fk("referral_agent"))
    referred_by: Mapped[str | None] = mapped_column(String(NAME_LEN), comment="Referring person as text")
    first_visit_date: Mapped[date | None] = mapped_column(Date)
    registered_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    closed_into_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("patient"), comment="Closed as a duplicate of this patient (REQ-REG-009)"
    )
    closed_at: Mapped[datetime | None] = mapped_column()
    closed_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    closed_reason: Mapped[str | None] = mapped_column(String(REASON_LEN))

    __table_args__ = table_args(
        "patient",
        "Source: Tbl_Patient (A.2 9.14.1); legacy_id <- id; addedby -> created_by; status -> is_active",
        CheckConstraint("closed_into_id <> id", name="not_closed_into_itself"),
        # A closed patient always records into whom, when, who closed it and why (review #45 F2).
        CheckConstraint(CLOSED_TOGETHER, name="closed_together"),
    )


class Visit(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A visit (OP) of a patient with a doctor, with the charges due at opening (billed by F-11)."""

    __tablename__ = "visit"

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    visit_number: Mapped[str] = mapped_column(String(NUMBER_LEN), nullable=False, comment="OP number")
    visited_at: Mapped[datetime] = mapped_column(nullable=False)
    doctor_id: Mapped[int] = mapped_column(BigInteger, _fk("doctor"), nullable=False)
    department_id: Mapped[int | None] = mapped_column(BigInteger, _fk("department"))
    appointment_type_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("appointment_type"), comment="Visit type; empty on migrated visits"
    )
    kind: Mapped[str | None] = mapped_column(String(20), comment="Medical or Cosmetic (migrated visits)")
    reason: Mapped[str | None] = mapped_column(Text)
    consultation_fee_due: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    registration_fee_due: Mapped[Decimal] = mapped_column(Money, nullable=False, server_default="0")
    consultation_fee_note: Mapped[str | None] = mapped_column(String(NOTE_LEN), comment="free_revisit")
    registration_fee_note: Mapped[str | None] = mapped_column(String(NOTE_LEN), comment="registration_valid")

    __table_args__ = table_args(
        "visit",
        "Source: Tbl_Consultation (A.2 9.14.2); legacy_id <- cid; consaddedby -> created_by; the "
        "charges are amounts due, billed by F-11 (the current application keeps them on the bill)",
        CheckConstraint("consultation_fee_due >= 0", name="consultation_fee_due_range"),
        CheckConstraint("registration_fee_due >= 0", name="registration_fee_due_range"),
    )


class PatientLedger(CoreColumns, BranchScoped, LegacyTrace, Base):
    """The patient's ledger: the opening balance the migration loads (D-36, F-06) and, from F-11, a posting
    of each bill, edit, cancel, payment and refund in the same transaction (never their authority)."""

    __tablename__ = "patient_ledger"

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False, index=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    entry_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False, comment="Positive: the patient owes")
    note: Mapped[str | None] = mapped_column(Text)
    bill_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("bill"), index=True, comment="F-11 bill kinds"
    )
    payment_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("payment"), index=True, comment="F-11 payment entries"
    )
    refund_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("refund"), index=True, comment="F-11 refunds"
    )

    __table_args__ = table_args(
        "patient_ledger",
        "Source: Tbl_Patient.outstandingamt (D-36), one opening balance per patient; F-11 posts its "
        "bills, edits, cancels, payments and refunds",
        CheckConstraint(
            "entry_kind IN (" + ", ".join(f"'{k}'" for k in LEDGER_KINDS) + ")", name="entry_kind"
        ),
        CheckConstraint(LEDGER_REFERENCE, name="entry_reference"),
    )


class PatientDocument(CoreColumns, BranchScoped, LegacyTrace, Base):
    """A document of a patient; the file itself is a private ``stored_file`` (inv#12)."""

    __tablename__ = "patient_document"

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False, index=True)
    stored_file_id: Mapped[int] = mapped_column(BigInteger, _fk("stored_file"), nullable=False)
    document_type_id: Mapped[int | None] = mapped_column(BigInteger, _fk("document_type"))
    title: Mapped[str | None] = mapped_column(String(NAME_LEN))
    document_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)

    __table_args__ = table_args(
        "patient_document",
        "Source: Tbl_PatientDocument (A.2 9.14.12; the file part is stored_file)",
    )


Index("uq_patient_number", Patient.organisation_id, Patient.patient_number, unique=True)
Index("ix_patient_mobile", Patient.organisation_id, Patient.mobile)
Index("ix_patient_date_of_birth", Patient.organisation_id, Patient.date_of_birth)
Index("ix_patient_closed_into_id", Patient.closed_into_id)
Index("uq_visit_number", Visit.branch_id, Visit.visit_number, unique=True)
Index("ix_visit_patient_visited_at", Visit.patient_id, Visit.visited_at)
Index("ix_visit_branch_visited_at", Visit.branch_id, Visit.visited_at)
Index("ix_visit_doctor_patient", Visit.doctor_id, Visit.patient_id)
Index(
    "uq_patient_ledger_opening_balance",
    PatientLedger.patient_id,
    unique=True,
    postgresql_where=text("entry_kind = 'opening_balance'"),
)

# Columns with no field in the current application are marked "(added)", as F-04's are (Verify R6).
ADDED = "(added)"

sources(
    Patient,
    patient_number="Tbl_Patient.pid",
    title="Tbl_Patient.pname (leading title)",
    full_name="Tbl_Patient.pname",
    mobile="Tbl_Patient.mobile",
    alternate_phone="Tbl_Patient.phone",
    date_of_birth="Tbl_Patient.dob",
    dob_is_estimated="Tbl_Patient.dobvalidstatus",
    gender_id="Tbl_Patient.gender",
    email="Tbl_Patient.email",
    address="Tbl_Patient.address",
    country_id="Tbl_Patient.country",
    notes="Tbl_Patient.comments",
    enquiry_source_id="Tbl_Patient.reference (reviewed mapping, A.1 9.13.8)",
    referral_agent_id="Tbl_Patient.reference (reviewed mapping, A.1 9.13.8)",
    referred_by="Tbl_Patient.reference (not mapped to a source or an agent)",
    first_visit_date="Tbl_Patient.initialvisit",
    registered_at="Tbl_Patient.addedon",
    branch_id="Tbl_Patient.branchid",
    closed_into_id=ADDED,
    closed_at=ADDED,
    closed_by=ADDED,
    closed_reason=ADDED,
)
sources(
    Visit,
    patient_id="Tbl_Consultation.pid",
    visit_number="Tbl_Consultation.opno",
    visited_at="Tbl_Consultation.consaddedon",
    doctor_id="Tbl_Consultation.docid",
    department_id="Tbl_Consultation.department",
    kind="Tbl_Consultation.constype",
    reason="Tbl_Consultation.reason",
    consultation_fee_due="Tbl_Consultation.consultationcharge (the amount on the consultation bill)",
    registration_fee_due="Tbl_Consultation.regfees (the amount on the consultation bill)",
    branch_id="Tbl_Consultation.branchid",
    appointment_type_id=ADDED,
    consultation_fee_note=ADDED,
    registration_fee_note=ADDED,
)
sources(
    PatientLedger,
    amount="Tbl_Patient.outstandingamt",
    patient_id="Tbl_Patient.id",
    entry_date=ADDED,
    entry_kind=ADDED,
    note=ADDED,
    bill_id=ADDED,
    payment_id=ADDED,
    refund_id=ADDED,
)
# Appendix A.2 9.14.12 maps Tbl_PatientDocument to patient_document without naming its fields; F-22
# names them when it builds the load.
_DOCUMENT_FIELDS = "Tbl_PatientDocument (document fields, mapped by F-22)"
sources(
    PatientDocument,
    patient_id=_DOCUMENT_FIELDS,
    document_type_id=_DOCUMENT_FIELDS,
    title=_DOCUMENT_FIELDS,
    document_date=_DOCUMENT_FIELDS,
    notes=_DOCUMENT_FIELDS,
    stored_file_id="Tbl_PatientDocument (the file part: stored_file)",
)
