"""F-09 consultations, their versions, journey links, items, follow-ups and typed notes

Migration of F-09-T1 on F-07's 17952f8a08c1 (tech spec #78 §Contracts, migration ``f_09_consultation``;
task #79). It is the only migration of F-09; F-09-T2 to T6 add none.

- ``consultation`` (one active per visit: ``uq_consultation_visit``; the visit and the doctor may be empty
  only for ``origin = migration``), ``consultation_version`` (full snapshots, append-only),
  ``consultation_journey`` (one active link per journey), ``consultation_vital``,
  ``consultation_diagnosis``, ``consultation_procedure`` and ``prescription_line`` (with the acted-on
  columns F-12 and F-15 set), ``prescription`` and ``follow_up`` (one active per consultation),
  ``investigation_order``, ``voice_note`` (one per consultation and field) and ``voice_note_text``
  (numbered versions, append-only). All branch-owned.

Every table has the shared columns, ``version`` and the legacy trace (inv#14); every foreign key is
``ON DELETE RESTRICT``. No data is written: invented consultations come from ``seed-synthetic`` (inv#8)
and the clinic's past case sheets (``Tbl_TreatmentHistory``, ``Tbl_TreatmentPrescription``) through F-22.
The downgrade drops the twelve tables (development and test only; after real use F-09 is fixed
forward, inv#5).

Revision ID: 5b2e9c7d4a1f
Revises: 17952f8a08c1
Create Date: 2026-12-20 08:29:17.915565
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "5b2e9c7d4a1f"
down_revision: str | None = "17952f8a08c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "consultation",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "visit_id",
            sa.BigInteger(),
            nullable=True,
            comment="Empty only for a case sheet loaded by the migration",
        ),
        sa.Column(
            "doctor_id",
            sa.BigInteger(),
            nullable=True,
            comment="The visit's doctor; empty only for an unmatched migrated name",
        ),
        sa.Column("consulted_on", sa.Date(), nullable=False, comment="The branch's calendar date"),
        sa.Column("status", sa.String(length=20), server_default="draft", nullable=False),
        sa.Column(
            "origin",
            sa.String(length=20),
            server_default="clinic",
            nullable=False,
            comment="clinic or migration",
        ),
        sa.Column(
            "submitted_version",
            sa.Integer(),
            server_default="0",
            nullable=False,
            comment="The number of the last submitted version",
        ),
        sa.Column("billing_comment", sa.String(length=500), nullable=True, comment="Note for the desk"),
        sa.Column("allergies", sa.String(length=500), nullable=True),
        sa.Column("reopen_reason", sa.String(length=500), nullable=True, comment="Set while reopened"),
        sa.Column("reopened_by", sa.BigInteger(), nullable=True),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "(status = 'reopened') = (reopen_reason IS NOT NULL) AND (status = 'reopened') = "
            "(reopened_by IS NOT NULL) AND (status = 'reopened') = (reopened_at IS NOT NULL)",
            name=op.f("ck_consultation_reopened_together"),
        ),
        sa.CheckConstraint(
            "origin = 'migration' OR doctor_id IS NOT NULL",
            name=op.f("ck_consultation_doctor_unless_migration"),
        ),
        sa.CheckConstraint(
            "origin = 'migration' OR visit_id IS NOT NULL",
            name=op.f("ck_consultation_visit_unless_migration"),
        ),
        sa.CheckConstraint("origin IN ('clinic', 'migration')", name=op.f("ck_consultation_origin")),
        sa.CheckConstraint(
            "status IN ('draft', 'submitted', 'reopened')", name=op.f("ck_consultation_status")
        ),
        sa.CheckConstraint("submitted_version >= 0", name=op.f("ck_consultation_submitted_version_range")),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_consultation_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"], ["doctor.id"], name=op.f("fk_consultation_doctor_id_doctor"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_consultation_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient.id"],
            name=op.f("fk_consultation_patient_id_patient"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reopened_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_reopened_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"], ["visit.id"], name=op.f("fk_consultation_visit_id_visit"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consultation")),
        comment="Added (Master PRD §12 4.5); past case sheets from Tbl_TreatmentHistory (A.2 9.14.3) by F-22",
    )
    op.create_index(op.f("ix_consultation_branch_id"), "consultation", ["branch_id"], unique=False)
    op.create_index(
        "ix_consultation_doctor_consulted_on", "consultation", ["doctor_id", "consulted_on"], unique=False
    )
    op.create_index(
        op.f("ix_consultation_organisation_id"), "consultation", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_consultation_patient_consulted_on", "consultation", ["patient_id", "consulted_on"], unique=False
    )
    op.create_index(
        "uq_consultation_legacy", "consultation", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_index(
        "uq_consultation_visit",
        "consultation",
        ["visit_id"],
        unique=True,
        postgresql_where=sa.text("is_active AND visit_id IS NOT NULL"),
    )
    op.create_table(
        "consultation_diagnosis",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("diagnosis_keyword_id", sa.BigInteger(), nullable=True),
        sa.Column("text", sa.String(length=500), nullable=True, comment="Free text or a qualifier"),
        sa.Column(
            "journey_id", sa.BigInteger(), nullable=True, comment="Empty only where journeys are switched off"
        ),
        sa.Column("sort_order", sa.Integer(), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "diagnosis_keyword_id IS NOT NULL OR text IS NOT NULL",
            name=op.f("ck_consultation_diagnosis_keyword_or_text"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_consultation_diagnosis_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_consultation_diagnosis_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_diagnosis_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["diagnosis_keyword_id"],
            ["diagnosis_keyword.id"],
            name=op.f("fk_consultation_diagnosis_diagnosis_keyword_id_diagnosis_keyword"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_consultation_diagnosis_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_consultation_diagnosis_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_diagnosis_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_diagnosis_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_diagnosis_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consultation_diagnosis")),
        comment="Added (Master PRD §12 4.5); Tbl_TreatmentHistory.diagnosis as text rows by F-22",
    )
    op.create_index(
        op.f("ix_consultation_diagnosis_branch_id"), "consultation_diagnosis", ["branch_id"], unique=False
    )
    op.create_index(
        "ix_consultation_diagnosis_consultation_id",
        "consultation_diagnosis",
        ["consultation_id"],
        unique=False,
    )
    op.create_index(
        "ix_consultation_diagnosis_diagnosis_keyword_id",
        "consultation_diagnosis",
        ["diagnosis_keyword_id"],
        unique=False,
    )
    op.create_index(
        "ix_consultation_diagnosis_journey_id", "consultation_diagnosis", ["journey_id"], unique=False
    )
    op.create_index(
        op.f("ix_consultation_diagnosis_organisation_id"),
        "consultation_diagnosis",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_consultation_diagnosis_legacy",
        "consultation_diagnosis",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "consultation_journey",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("journey_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "started_here",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="The journey was started from this consultation",
        ),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_consultation_journey_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_consultation_journey_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_journey_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_consultation_journey_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_consultation_journey_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_journey_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_journey_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_journey_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consultation_journey")),
        comment="Added (Master PRD §12 4.5); links of migrated case sheets by F-22 (REQ-MIG-113)",
    )
    op.create_index(
        op.f("ix_consultation_journey_branch_id"), "consultation_journey", ["branch_id"], unique=False
    )
    op.create_index(
        "ix_consultation_journey_journey_id", "consultation_journey", ["journey_id"], unique=False
    )
    op.create_index(
        op.f("ix_consultation_journey_organisation_id"),
        "consultation_journey",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_consultation_journey_legacy",
        "consultation_journey",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_consultation_journey_link",
        "consultation_journey",
        ["consultation_id", "journey_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_table(
        "consultation_procedure",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("procedure_master_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "journey_id", sa.BigInteger(), nullable=True, comment="Empty only where journeys are switched off"
        ),
        sa.Column("instructions", sa.String(length=500), nullable=True),
        sa.Column("planned_sessions", sa.Integer(), nullable=True),
        sa.Column("planned_on", sa.Date(), nullable=True, comment="The branch's calendar date"),
        sa.Column("planned_time", sa.Time(), nullable=True),
        sa.Column(
            "acted_on_at", sa.DateTime(timezone=True), nullable=True, comment="Set by F-12 when confirmed"
        ),
        sa.Column("acted_on_kind", sa.String(length=20), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "acted_on_at IS NOT NULL AND acted_on_kind IS NOT NULL OR acted_on_at IS NULL AND "
            "acted_on_kind IS NULL",
            name=op.f("ck_consultation_procedure_acted_on_together"),
        ),
        sa.CheckConstraint(
            "planned_sessions IS NULL OR planned_sessions BETWEEN 1 AND 999",
            name=op.f("ck_consultation_procedure_planned_sessions_range"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_consultation_procedure_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_consultation_procedure_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_procedure_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_consultation_procedure_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_consultation_procedure_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["procedure_master_id"],
            ["procedure_master.id"],
            name=op.f("fk_consultation_procedure_procedure_master_id_procedure_master"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_procedure_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_procedure_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_procedure_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consultation_procedure")),
        comment="Added (F-09); procedure recommendations, confirmed by F-12",
    )
    op.create_index(
        op.f("ix_consultation_procedure_branch_id"), "consultation_procedure", ["branch_id"], unique=False
    )
    op.create_index(
        "ix_consultation_procedure_consultation_id",
        "consultation_procedure",
        ["consultation_id"],
        unique=False,
    )
    op.create_index(
        "ix_consultation_procedure_journey_id", "consultation_procedure", ["journey_id"], unique=False
    )
    op.create_index(
        op.f("ix_consultation_procedure_organisation_id"),
        "consultation_procedure",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "ix_consultation_procedure_procedure_master_id",
        "consultation_procedure",
        ["procedure_master_id"],
        unique=False,
    )
    op.create_index(
        "uq_consultation_procedure_legacy",
        "consultation_procedure",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "consultation_version",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False, comment="1, 2, 3 ... within the consultation"),
        sa.Column("submitted_by", sa.BigInteger(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reopen_reason", sa.String(length=500), nullable=True, comment="Empty for number 1"),
        sa.Column("reopened_by", sa.BigInteger(), nullable=True),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The full content at that submit (schema version 1)",
        ),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint("number >= 1", name=op.f("ck_consultation_version_number_range")),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_consultation_version_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_consultation_version_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_version_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_consultation_version_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reopened_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_version_reopened_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["submitted_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_version_submitted_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_version_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_version_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_version_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consultation_version")),
        comment="Added (F-09); one migrated version 1 per past case sheet by F-22; append-only",
    )
    op.create_index(
        op.f("ix_consultation_version_branch_id"), "consultation_version", ["branch_id"], unique=False
    )
    op.create_index(
        op.f("ix_consultation_version_organisation_id"),
        "consultation_version",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_consultation_version_legacy",
        "consultation_version",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_consultation_version_number", "consultation_version", ["consultation_id", "number"], unique=True
    )
    op.create_table(
        "consultation_vital",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("clinical_field_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "value_number", sa.Numeric(precision=12, scale=3), nullable=True, comment="For a number field"
        ),
        sa.Column("value_text", sa.String(length=60), nullable=True, comment="For a text field"),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "(value_number IS NULL) <> (value_text IS NULL)", name=op.f("ck_consultation_vital_one_value")
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_consultation_vital_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["clinical_field_id"],
            ["clinical_field.id"],
            name=op.f("fk_consultation_vital_clinical_field_id_clinical_field"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_consultation_vital_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_vital_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_consultation_vital_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_vital_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_vital_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_consultation_vital_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consultation_vital")),
        comment="Added (Master PRD §12 4.5)",
    )
    op.create_index(
        op.f("ix_consultation_vital_branch_id"), "consultation_vital", ["branch_id"], unique=False
    )
    op.create_index(
        "ix_consultation_vital_clinical_field_id", "consultation_vital", ["clinical_field_id"], unique=False
    )
    op.create_index(
        op.f("ix_consultation_vital_organisation_id"), "consultation_vital", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_consultation_vital_field",
        "consultation_vital",
        ["consultation_id", "clinical_field_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "uq_consultation_vital_legacy",
        "consultation_vital",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "follow_up",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("journey_id", sa.BigInteger(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=True, comment="The branch's calendar date"),
        sa.Column("interval_count", sa.Integer(), nullable=True),
        sa.Column("interval_unit", sa.String(length=10), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "interval_unit IS NULL OR interval_unit IN ('days', 'weeks', 'months')",
            name=op.f("ck_follow_up_interval_unit"),
        ),
        sa.CheckConstraint(
            "kind <> 'date' OR (due_on IS NOT NULL AND interval_count IS NULL AND interval_unit IS NULL)",
            name=op.f("ck_follow_up_date_has_due_on"),
        ),
        sa.CheckConstraint(
            "kind <> 'interval' OR (due_on IS NOT NULL AND interval_count IS NOT NULL AND "
            "interval_unit IS NOT NULL)",
            name=op.f("ck_follow_up_interval_has_all"),
        ),
        sa.CheckConstraint(
            "kind <> 'not_required' OR (due_on IS NULL AND journey_id IS NULL AND interval_count IS "
            "NULL AND interval_unit IS NULL)",
            name=op.f("ck_follow_up_not_required_is_empty"),
        ),
        sa.CheckConstraint("kind IN ('date', 'interval', 'not_required')", name=op.f("ck_follow_up_kind")),
        sa.CheckConstraint(
            "interval_count IS NULL OR interval_count BETWEEN 1 AND 999",
            name=op.f("ck_follow_up_interval_count_range"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_follow_up_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_follow_up_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_follow_up_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_follow_up_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_follow_up_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.id"], name=op.f("fk_follow_up_patient_id_patient"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_follow_up_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_follow_up_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_follow_up_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_follow_up")),
        comment="Added (Master PRD §12 4.10); Tbl_TreatmentHistory.nextfollowupdate by F-22",
    )
    op.create_index(op.f("ix_follow_up_branch_id"), "follow_up", ["branch_id"], unique=False)
    op.create_index("ix_follow_up_journey_id", "follow_up", ["journey_id"], unique=False)
    op.create_index(op.f("ix_follow_up_organisation_id"), "follow_up", ["organisation_id"], unique=False)
    op.create_index("ix_follow_up_patient_due_on", "follow_up", ["patient_id", "due_on"], unique=False)
    op.create_index(
        "uq_follow_up_consultation",
        "follow_up",
        ["consultation_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "uq_follow_up_legacy", "follow_up", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "investigation_order",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("investigation_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "journey_id", sa.BigInteger(), nullable=True, comment="Empty only where journeys are switched off"
        ),
        sa.Column("remarks", sa.String(length=500), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_investigation_order_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_investigation_order_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_investigation_order_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigation.id"],
            name=op.f("fk_investigation_order_investigation_id_investigation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_investigation_order_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_investigation_order_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_investigation_order_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_investigation_order_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_investigation_order_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigation_order")),
        comment="Added (Master PRD §12 4.5)",
    )
    op.create_index(
        op.f("ix_investigation_order_branch_id"), "investigation_order", ["branch_id"], unique=False
    )
    op.create_index(
        "ix_investigation_order_consultation_id", "investigation_order", ["consultation_id"], unique=False
    )
    op.create_index(
        "ix_investigation_order_investigation_id", "investigation_order", ["investigation_id"], unique=False
    )
    op.create_index("ix_investigation_order_journey_id", "investigation_order", ["journey_id"], unique=False)
    op.create_index(
        op.f("ix_investigation_order_organisation_id"),
        "investigation_order",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_investigation_order_legacy",
        "investigation_order",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "prescription",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.String(length=2000), nullable=True, comment="Prescription text"),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_prescription_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_prescription_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_prescription_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_prescription_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient.id"],
            name=op.f("fk_prescription_patient_id_patient"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_prescription_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_prescription_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_prescription_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_prescription")),
        comment="Added (Master PRD §12 4.11); Tbl_TreatmentHistory.prescription (free text) by F-22",
    )
    op.create_index(op.f("ix_prescription_branch_id"), "prescription", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_prescription_organisation_id"), "prescription", ["organisation_id"], unique=False
    )
    op.create_index("ix_prescription_patient_id", "prescription", ["patient_id"], unique=False)
    op.create_index(
        "uq_prescription_consultation",
        "prescription",
        ["consultation_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "uq_prescription_legacy", "prescription", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "voice_note",
        sa.Column("consultation_id", sa.BigInteger(), nullable=False),
        sa.Column("field", sa.String(length=30), nullable=False),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "field IN ('complaints', 'findings', 'treatment_advised')", name=op.f("ck_voice_note_field")
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_voice_note_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["consultation_id"],
            ["consultation.id"],
            name=op.f("fk_voice_note_consultation_id_consultation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_voice_note_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voice_note")),
        comment="Added (Master PRD §12 4.6); F-13 adds its procedure notes",
    )
    op.create_index(op.f("ix_voice_note_branch_id"), "voice_note", ["branch_id"], unique=False)
    op.create_index(op.f("ix_voice_note_organisation_id"), "voice_note", ["organisation_id"], unique=False)
    op.create_index("uq_voice_note_field", "voice_note", ["consultation_id", "field"], unique=True)
    op.create_index(
        "uq_voice_note_legacy", "voice_note", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "prescription_line",
        sa.Column("prescription_id", sa.BigInteger(), nullable=False),
        sa.Column("medicine_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "journey_id", sa.BigInteger(), nullable=True, comment="Empty only where journeys are switched off"
        ),
        sa.Column("unit_id", sa.BigInteger(), nullable=True),
        sa.Column("dosage", sa.String(length=100), nullable=True),
        sa.Column("days", sa.Integer(), nullable=True),
        sa.Column("remarks", sa.String(length=500), nullable=True),
        sa.Column(
            "acted_on_at", sa.DateTime(timezone=True), nullable=True, comment="Set by F-15 when dispensed"
        ),
        sa.Column("acted_on_kind", sa.String(length=20), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "acted_on_at IS NOT NULL AND acted_on_kind IS NOT NULL OR acted_on_at IS NULL AND "
            "acted_on_kind IS NULL",
            name=op.f("ck_prescription_line_acted_on_together"),
        ),
        sa.CheckConstraint(
            "days IS NULL OR days BETWEEN 1 AND 999", name=op.f("ck_prescription_line_days_range")
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_prescription_line_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_prescription_line_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_prescription_line_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_id"],
            ["medicine.id"],
            name=op.f("fk_prescription_line_medicine_id_medicine"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_prescription_line_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["prescription_id"],
            ["prescription.id"],
            name=op.f("fk_prescription_line_prescription_id_prescription"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"], ["unit.id"], name=op.f("fk_prescription_line_unit_id_unit"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_prescription_line_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_prescription_line_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_prescription_line_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_prescription_line")),
        comment="Added (Master PRD §12 4.11); Tbl_TreatmentPrescription (A.2 9.14.4) by F-22",
    )
    op.create_index(op.f("ix_prescription_line_branch_id"), "prescription_line", ["branch_id"], unique=False)
    op.create_index("ix_prescription_line_journey_id", "prescription_line", ["journey_id"], unique=False)
    op.create_index("ix_prescription_line_medicine_id", "prescription_line", ["medicine_id"], unique=False)
    op.create_index(
        op.f("ix_prescription_line_organisation_id"), "prescription_line", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_prescription_line_prescription_id", "prescription_line", ["prescription_id"], unique=False
    )
    op.create_index(
        "uq_prescription_line_legacy",
        "prescription_line",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "voice_note_text",
        sa.Column("voice_note_id", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False, comment="1, 2, 3 ... within the field"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=20), server_default="typed", nullable=False),
        sa.Column("saved_by", sa.BigInteger(), nullable=True),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("reviewed_by", sa.BigInteger(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "source IN ('typed', 'speech', 'migrated')", name=op.f("ck_voice_note_text_source")
        ),
        sa.CheckConstraint("number >= 1", name=op.f("ck_voice_note_text_number_range")),
        sa.CheckConstraint(
            "reviewed = (reviewed_by IS NOT NULL) AND reviewed = (reviewed_at IS NOT NULL)",
            name=op.f("ck_voice_note_text_reviewed_together"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_voice_note_text_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_text_created_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_voice_note_text_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_text_reviewed_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["saved_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_text_saved_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_text_updated_by_app_user"),
            ondelete="RESTRICT",
            use_alter=True,
        ),
        sa.ForeignKeyConstraint(
            ["voice_note_id"],
            ["voice_note.id"],
            name=op.f("fk_voice_note_text_voice_note_id_voice_note"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_text_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_voice_note_text_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_voice_note_text")),
        comment=(
            "Added (Master PRD §12 4.6); Tbl_TreatmentHistory.findings and .treatment as version "
            "1 (migrated) by F-22"
        ),
    )
    op.create_index(op.f("ix_voice_note_text_branch_id"), "voice_note_text", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_voice_note_text_organisation_id"), "voice_note_text", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_voice_note_text_legacy",
        "voice_note_text",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index("uq_voice_note_text_number", "voice_note_text", ["voice_note_id", "number"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_voice_note_text_number", table_name="voice_note_text")
    op.drop_index("uq_voice_note_text_legacy", table_name="voice_note_text")
    op.drop_index(op.f("ix_voice_note_text_organisation_id"), table_name="voice_note_text")
    op.drop_index(op.f("ix_voice_note_text_branch_id"), table_name="voice_note_text")
    op.drop_table("voice_note_text")
    op.drop_index("uq_prescription_line_legacy", table_name="prescription_line")
    op.drop_index("ix_prescription_line_prescription_id", table_name="prescription_line")
    op.drop_index(op.f("ix_prescription_line_organisation_id"), table_name="prescription_line")
    op.drop_index("ix_prescription_line_medicine_id", table_name="prescription_line")
    op.drop_index("ix_prescription_line_journey_id", table_name="prescription_line")
    op.drop_index(op.f("ix_prescription_line_branch_id"), table_name="prescription_line")
    op.drop_table("prescription_line")
    op.drop_index("uq_voice_note_legacy", table_name="voice_note")
    op.drop_index("uq_voice_note_field", table_name="voice_note")
    op.drop_index(op.f("ix_voice_note_organisation_id"), table_name="voice_note")
    op.drop_index(op.f("ix_voice_note_branch_id"), table_name="voice_note")
    op.drop_table("voice_note")
    op.drop_index("uq_prescription_legacy", table_name="prescription")
    op.drop_index(
        "uq_prescription_consultation", table_name="prescription", postgresql_where=sa.text("is_active")
    )
    op.drop_index("ix_prescription_patient_id", table_name="prescription")
    op.drop_index(op.f("ix_prescription_organisation_id"), table_name="prescription")
    op.drop_index(op.f("ix_prescription_branch_id"), table_name="prescription")
    op.drop_table("prescription")
    op.drop_index("uq_investigation_order_legacy", table_name="investigation_order")
    op.drop_index(op.f("ix_investigation_order_organisation_id"), table_name="investigation_order")
    op.drop_index("ix_investigation_order_journey_id", table_name="investigation_order")
    op.drop_index("ix_investigation_order_investigation_id", table_name="investigation_order")
    op.drop_index("ix_investigation_order_consultation_id", table_name="investigation_order")
    op.drop_index(op.f("ix_investigation_order_branch_id"), table_name="investigation_order")
    op.drop_table("investigation_order")
    op.drop_index("uq_follow_up_legacy", table_name="follow_up")
    op.drop_index("uq_follow_up_consultation", table_name="follow_up", postgresql_where=sa.text("is_active"))
    op.drop_index("ix_follow_up_patient_due_on", table_name="follow_up")
    op.drop_index(op.f("ix_follow_up_organisation_id"), table_name="follow_up")
    op.drop_index("ix_follow_up_journey_id", table_name="follow_up")
    op.drop_index(op.f("ix_follow_up_branch_id"), table_name="follow_up")
    op.drop_table("follow_up")
    op.drop_index("uq_consultation_vital_legacy", table_name="consultation_vital")
    op.drop_index(
        "uq_consultation_vital_field", table_name="consultation_vital", postgresql_where=sa.text("is_active")
    )
    op.drop_index(op.f("ix_consultation_vital_organisation_id"), table_name="consultation_vital")
    op.drop_index("ix_consultation_vital_clinical_field_id", table_name="consultation_vital")
    op.drop_index(op.f("ix_consultation_vital_branch_id"), table_name="consultation_vital")
    op.drop_table("consultation_vital")
    op.drop_index("uq_consultation_version_number", table_name="consultation_version")
    op.drop_index("uq_consultation_version_legacy", table_name="consultation_version")
    op.drop_index(op.f("ix_consultation_version_organisation_id"), table_name="consultation_version")
    op.drop_index(op.f("ix_consultation_version_branch_id"), table_name="consultation_version")
    op.drop_table("consultation_version")
    op.drop_index("uq_consultation_procedure_legacy", table_name="consultation_procedure")
    op.drop_index("ix_consultation_procedure_procedure_master_id", table_name="consultation_procedure")
    op.drop_index(op.f("ix_consultation_procedure_organisation_id"), table_name="consultation_procedure")
    op.drop_index("ix_consultation_procedure_journey_id", table_name="consultation_procedure")
    op.drop_index("ix_consultation_procedure_consultation_id", table_name="consultation_procedure")
    op.drop_index(op.f("ix_consultation_procedure_branch_id"), table_name="consultation_procedure")
    op.drop_table("consultation_procedure")
    op.drop_index(
        "uq_consultation_journey_link",
        table_name="consultation_journey",
        postgresql_where=sa.text("is_active"),
    )
    op.drop_index("uq_consultation_journey_legacy", table_name="consultation_journey")
    op.drop_index(op.f("ix_consultation_journey_organisation_id"), table_name="consultation_journey")
    op.drop_index("ix_consultation_journey_journey_id", table_name="consultation_journey")
    op.drop_index(op.f("ix_consultation_journey_branch_id"), table_name="consultation_journey")
    op.drop_table("consultation_journey")
    op.drop_index("uq_consultation_diagnosis_legacy", table_name="consultation_diagnosis")
    op.drop_index(op.f("ix_consultation_diagnosis_organisation_id"), table_name="consultation_diagnosis")
    op.drop_index("ix_consultation_diagnosis_journey_id", table_name="consultation_diagnosis")
    op.drop_index("ix_consultation_diagnosis_diagnosis_keyword_id", table_name="consultation_diagnosis")
    op.drop_index("ix_consultation_diagnosis_consultation_id", table_name="consultation_diagnosis")
    op.drop_index(op.f("ix_consultation_diagnosis_branch_id"), table_name="consultation_diagnosis")
    op.drop_table("consultation_diagnosis")
    op.drop_index(
        "uq_consultation_visit",
        table_name="consultation",
        postgresql_where=sa.text("is_active AND visit_id IS NOT NULL"),
    )
    op.drop_index("uq_consultation_legacy", table_name="consultation")
    op.drop_index("ix_consultation_patient_consulted_on", table_name="consultation")
    op.drop_index(op.f("ix_consultation_organisation_id"), table_name="consultation")
    op.drop_index("ix_consultation_doctor_consulted_on", table_name="consultation")
    op.drop_index(op.f("ix_consultation_branch_id"), table_name="consultation")
    op.drop_table("consultation")
