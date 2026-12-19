"""Clinical masters (F-04-T2; Master PRD F-04-T05; PRD #25 req. 6; Appendix A.1 9.13.9; tech spec #25
§Contracts tables 11 to 15; F-07-T1: Concerns and Areas of concern, tech spec #70 §Contracts table 1).

Diagnosis keywords, document types, investigation categories, concerns and areas of concern are
simple lists; investigations and clinical fields (vitals) have their own columns. Money is
``numeric(12,2)`` (inv#10).
"""

from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import NAME_LEN, Base, CoreColumns, LegacyTrace, Money, OrgScoped
from app.modules.masters.models.lists import SimpleList, sources, table_args, unique_indexes

CLINICAL_FIELD_TYPES = ("number", "text")


class DiagnosisKeyword(SimpleList, Base):
    """A diagnosis keyword offered on the consultation."""

    __tablename__ = "diagnosis_keyword"
    __table_args__ = table_args(
        "diagnosis_keyword", "Source: Tbl_Diagnosis; legacy_id <- did; status -> is_active"
    )


class DocumentType(SimpleList, Base):
    """A kind of document attached to a record."""

    __tablename__ = "document_type"

    applies_to: Mapped[str | None] = mapped_column(String(60), comment="What the document belongs to")

    __table_args__ = table_args("document_type", "Source: Tbl_DocumentType; legacy_id <- id")


class InvestigationCategory(SimpleList, Base):
    """A group of investigations (laboratory tests)."""

    __tablename__ = "investigation_category"
    __table_args__ = table_args("investigation_category", "Source: tbl_LabCategory; legacy_id <- id")


class Investigation(CoreColumns, OrgScoped, LegacyTrace, Base):
    """An investigation (laboratory test) with its cost, billing rate and reference range."""

    __tablename__ = "investigation"

    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    investigation_category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("investigation_category.id", ondelete="RESTRICT")
    )
    cost: Mapped[Decimal | None] = mapped_column(Money, comment="What the clinic pays the laboratory")
    rate: Mapped[Decimal | None] = mapped_column(Money, comment="What the patient is billed")
    reference_range: Mapped[str | None] = mapped_column(Text)

    __table_args__ = table_args(
        "investigation",
        "Source: tbl_Labtest; legacy_id <- testid; doneby, doneon, status -> created_by, created_at, "
        "is_active",
        CheckConstraint("cost >= 0", name="cost_range"),
        CheckConstraint("rate >= 0", name="rate_range"),
    )


class ClinicalField(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A clinical field recorded on the consultation (a vital such as weight or pulse)."""

    __tablename__ = "clinical_field"

    label: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(30))
    field_type: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="number", comment="number or text (added)"
    )
    normal_range: Mapped[str | None] = mapped_column(String(60), comment="Shown beside the value (added)")
    sort_order: Mapped[int | None] = mapped_column(Integer, comment="Order on the form (added)")
    required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="Must be filled in (added)"
    )

    __table_args__ = table_args(
        "clinical_field",
        "Source: Tbl_VitalMaster; legacy_id <- id; status, addedby -> is_active, created_by",
        CheckConstraint("field_type IN ('number', 'text')", name="field_type"),
    )


class Concern(SimpleList, Base):
    """A concern a patient comes with (F-07-T1): the primary reason and the secondary concerns of an
    initial assessment."""

    __tablename__ = "concern"
    __table_args__ = table_args(
        "concern", "No source table: concerns are new (A.1 9.13.13); the clinic enters its own (EXT-70-2)"
    )


class AreaOfConcern(SimpleList, Base):
    """An area of the body a patient is concerned about (F-07-T1), chosen on an initial assessment."""

    __tablename__ = "area_of_concern"
    __table_args__ = table_args(
        "area_of_concern", "No source table: added by F-07; the clinic enters its own (EXT-70-2)"
    )


for _model in (DiagnosisKeyword, DocumentType, InvestigationCategory, Concern, AreaOfConcern):
    unique_indexes(_model)
unique_indexes(Investigation, code=False, system_code=False)
Index("uq_clinical_field_label", ClinicalField.organisation_id, func.lower(ClinicalField.label), unique=True)

sources(DiagnosisKeyword, name="Tbl_Diagnosis.dname")
sources(DocumentType, name="Tbl_DocumentType.doctype", applies_to="Tbl_DocumentType.typefor")
sources(InvestigationCategory, name="tbl_LabCategory.category")
sources(
    Investigation,
    name="tbl_Labtest.testname",
    description="tbl_Labtest.description",
    investigation_category_id="tbl_Labtest.category",
    cost="tbl_Labtest.labamount",
    rate="tbl_Labtest.billingamount",
    reference_range="tbl_Labtest.normalvalue",
)
sources(ClinicalField, label="Tbl_VitalMaster.vital", unit="Tbl_VitalMaster.uom")
for _model in (Concern, AreaOfConcern):
    sources(_model, name="(added)", code="(added)", sort_order="(added)", system_code="(added)")
