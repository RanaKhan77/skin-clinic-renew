"""Treatment categories, treatments (the procedure master), their dated rates and required details
(F-04-T3; Master PRD F-04-T02; PRD #25 req. 3; Appendix A.1 9.13.6; tech spec #25 §Contracts tables
30 to 33, Open architecture decision 4).

- A category carries the defaults a new treatment of it takes (sessions, consent, photos).
- A treatment's rate is a row with an effective date: rates are added, never edited, and the rate on
  a date is the active row with the latest date on or before it. Bills (F-11) store the amount they
  used, so a later rate changes no saved bill (inv#10).
- Required details are the treatment's child rows (label, type, required, order); F-13 records their
  values against them.
- ``consent_form_id`` is reserved: STUB(F-13) - a plain id until the consent form exists (open item
  Q-04), then a foreign key to it.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import CODE_LEN, NAME_LEN, Base, CoreColumns, LegacyTrace, Money, OrgScoped
from app.modules.masters.models.lists import SimpleList, sources, table_args, unique_indexes

CLINICAL_TYPES = ("medical", "cosmetic")
DETAIL_TYPES = ("text", "number", "choice", "photo")


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


class TreatmentCategory(SimpleList, Base):
    """A group of treatments chosen, consented, reported and followed up in the same way."""

    __tablename__ = "treatment_category"

    default_sessions: Mapped[int | None] = mapped_column(Integer, comment="Copied to new treatments (added)")
    consent_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="Copied to new treatments (added)"
    )
    photos_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="Copied to new treatments (added)"
    )
    # STUB(F-13): becomes a foreign key to the consent form when F-13 builds it.
    consent_form_id: Mapped[int | None] = mapped_column(
        BigInteger, comment="Reserved for the consent form (F-13)"
    )

    __table_args__ = table_args(
        "treatment_category",
        "No source table: added (A.1 9.13.6); assigned to each treatment by the migration (DM-Q-04)",
        CheckConstraint("default_sessions > 0", name="default_sessions_range"),
    )


class ProcedureMaster(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A treatment (procedure) with its type, tax, duration, consent and procedure-flow options."""

    __tablename__ = "procedure_master"

    code: Mapped[str | None] = mapped_column(String(CODE_LEN))
    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    treatment_category_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("treatment_category"), comment="(added; DM-Q-04)"
    )
    clinical_type: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="medical or cosmetic; not the treatment category"
    )
    tax_rate_id: Mapped[int | None] = mapped_column(BigInteger, _fk("tax_rate"))
    is_clinical: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default="true",
        comment="Off for entries that record money, not treatment: no journeys (added)",
    )
    hsn_sac: Mapped[str | None] = mapped_column(String(20))
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    default_sessions: Mapped[int | None] = mapped_column(Integer, comment="(added)")
    consent_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="(added)"
    )
    # STUB(F-13): becomes a foreign key to the consent form when F-13 builds it.
    consent_form_id: Mapped[int | None] = mapped_column(
        BigInteger, comment="Reserved for the consent form (F-13)"
    )
    photos_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="(added)"
    )
    payment_before_queue: Mapped[bool | None] = mapped_column(
        Boolean, comment="Empty: the setting (REQ-PRC-007) (added)"
    )
    package_validity_months: Mapped[int | None] = mapped_column(Integer, comment="REQ-PRC-008 (added)")
    room: Mapped[str | None] = mapped_column(String(60), comment="(added)")
    machine: Mapped[str | None] = mapped_column(String(60), comment="(added)")

    __table_args__ = table_args(
        "procedure_master",
        "Source: tbl_Treatment; legacy_id <- tid; tcost -> procedure_rate; treatments deleted in the "
        "current application load inactive from their old procedure lines",
        CheckConstraint("clinical_type IN ('medical', 'cosmetic')", name="clinical_type"),
        CheckConstraint("duration_minutes > 0", name="duration_range"),
        CheckConstraint("default_sessions > 0", name="default_sessions_range"),
        CheckConstraint("package_validity_months > 0", name="package_validity_range"),
    )


class ProcedureRate(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A treatment's rate from a date. Added, never edited; one not yet in force may be withdrawn."""

    __tablename__ = "procedure_rate"

    procedure_master_id: Mapped[int] = mapped_column(
        BigInteger, _fk("procedure_master"), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    effective_from: Mapped[date] = mapped_column(nullable=False)

    __table_args__ = table_args(
        "procedure_rate",
        "Source: tbl_Treatment.tcost, the current rate, effective from the cutover date",
        CheckConstraint("amount >= 0", name="amount_range"),
    )


class ProcedureRequirement(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A detail recorded when the treatment is done (area, energy, an after photo)."""

    __tablename__ = "procedure_requirement"

    procedure_master_id: Mapped[int] = mapped_column(
        BigInteger, _fk("procedure_master"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    detail_type: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="text, number, choice or photo"
    )
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    sort_order: Mapped[int | None] = mapped_column(Integer)

    __table_args__ = table_args(
        "procedure_requirement",
        "No source table: added (A.1 9.13.6 required details; Open architecture decision 4)",
        CheckConstraint("detail_type IN ('text', 'number', 'choice', 'photo')", name="detail_type"),
    )


unique_indexes(TreatmentCategory)
Index(
    "uq_procedure_master_name", ProcedureMaster.organisation_id, func.lower(ProcedureMaster.name), unique=True
)
Index(
    "uq_procedure_master_code",
    ProcedureMaster.organisation_id,
    func.lower(ProcedureMaster.code),
    unique=True,
    postgresql_where=ProcedureMaster.code.isnot(None),
)
# One active rate per treatment and date: a withdrawn rate's date may be used again.
Index(
    "uq_procedure_rate_date",
    ProcedureRate.procedure_master_id,
    ProcedureRate.effective_from,
    unique=True,
    postgresql_where=ProcedureRate.is_active.is_(True),
)
Index(
    "uq_procedure_requirement_label",
    ProcedureRequirement.procedure_master_id,
    func.lower(ProcedureRequirement.label),
    unique=True,
    postgresql_where=ProcedureRequirement.is_active.is_(True),
)

sources(
    ProcedureMaster,
    code="tbl_Treatment.tid",
    name="tbl_Treatment.tname",
    description="tbl_Treatment.tdescription",
    clinical_type="tbl_Treatment.type",
    tax_rate_id="tbl_Treatment.type (the tax rate of that type)",
    hsn_sac="tbl_Treatment.hsncode",
    duration_minutes="tbl_Treatment.duration",
)
sources(ProcedureRate, amount="tbl_Treatment.tcost")
