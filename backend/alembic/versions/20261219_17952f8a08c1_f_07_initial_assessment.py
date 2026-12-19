"""F-07 checklist templates, initial assessments and the Concerns and Areas of concern masters

Migration of F-07-T1 on F-10's a3f7c9e1d5b8 (tech spec #70 §Contracts, migration
``f_07_initial_assessment``; task #71). It is the only migration of F-07; F-07-T2 to T4 add none.

- ``concern`` and ``area_of_concern``: simple lists of the F-04 masters framework (organisation,
  case-insensitive unique name and code).
- ``checklist_template`` (one active per organisation and use), ``checklist_template_version``
  (numbered; the highest is current), ``checklist_question`` and ``checklist_option``, all
  organisation-owned. ``question_key`` and ``option_key`` come from their own sequences and stay the same
  across versions.
- ``assessment`` (one active per visit), ``assessment_version`` (full snapshots, append-only),
  ``assessment_selection``, ``assessment_answer`` and ``assessment_answer_option``, all branch-owned.

Every table has the shared columns, ``version`` and the legacy trace (inv#14); every foreign key is
``ON DELETE RESTRICT``. No data is written: invented values come from ``seed-synthetic`` (inv#8), the
clinic's questionnaire only through the migration (F-07-T3) and its past answers through F-22. The
downgrade drops the tables and the sequences and removes the migration-map rows that point at them, so
a later run starts clean (development and test only; after real use F-07 is fixed forward, inv#5).

Revision ID: 17952f8a08c1
Revises: a3f7c9e1d5b8
Create Date: 2026-12-19 21:44:12.774746
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "17952f8a08c1"
down_revision: str | None = "a3f7c9e1d5b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


KEY_SEQUENCES = ("checklist_question_key_seq", "checklist_option_key_seq")
TABLES = (
    "concern", "area_of_concern", "checklist_template", "checklist_template_version", "checklist_question",
    "checklist_option", "assessment", "assessment_version", "assessment_selection", "assessment_answer",
    "assessment_answer_option",
)  # fmt: skip


def upgrade() -> None:
    for name in KEY_SEQUENCES:
        op.execute(sa.schema.CreateSequence(sa.Sequence(name)))
    op.create_table(
        "area_of_concern",
        sa.Column("code", sa.String(length=30), nullable=True, comment="Optional short code"),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=True, comment="Order in pickers; empty sorts last"),
        sa.Column(
            "system_code",
            sa.String(length=30),
            nullable=True,
            comment="Set on a value the system needs: locked",
        ),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_area_of_concern_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_area_of_concern_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_area_of_concern_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_area_of_concern")),
        comment="No source table: added by F-07; the clinic enters its own (EXT-70-2)",
    )
    op.create_index(
        op.f("ix_area_of_concern_organisation_id"), "area_of_concern", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_area_of_concern_code",
        "area_of_concern",
        ["organisation_id", sa.literal_column("lower(code)")],
        unique=True,
        postgresql_where=sa.text("code IS NOT NULL"),
    )
    op.create_index(
        "uq_area_of_concern_legacy",
        "area_of_concern",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_area_of_concern_name",
        "area_of_concern",
        ["organisation_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_index(
        "uq_area_of_concern_system_code",
        "area_of_concern",
        ["organisation_id", "system_code"],
        unique=True,
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.create_table(
        "checklist_template",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "use",
            sa.String(length=30),
            nullable=False,
            comment="reception_intake (F-07) or consultation (F-09)",
        ),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "use IN ('reception_intake', 'consultation')", name=op.f("ck_checklist_template_use")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_checklist_template_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_checklist_template_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_checklist_template_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checklist_template")),
        comment="Added (Master PRD §12 4.3); the reception-intake template is created by the migration "
        "from Tbl_Questionnaire (A.1 9.13.9) or by the administrator",
    )
    op.create_index(
        op.f("ix_checklist_template_organisation_id"), "checklist_template", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_checklist_template_legacy",
        "checklist_template",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_checklist_template_use",
        "checklist_template",
        ["organisation_id", "use"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_table(
        "concern",
        sa.Column("code", sa.String(length=30), nullable=True, comment="Optional short code"),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=True, comment="Order in pickers; empty sorts last"),
        sa.Column(
            "system_code",
            sa.String(length=30),
            nullable=True,
            comment="Set on a value the system needs: locked",
        ),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_concern_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_concern_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_concern_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_concern")),
        comment="No source table: concerns are new (A.1 9.13.13); the clinic enters its own (EXT-70-2)",
    )
    op.create_index(op.f("ix_concern_organisation_id"), "concern", ["organisation_id"], unique=False)
    op.create_index(
        "uq_concern_code",
        "concern",
        ["organisation_id", sa.literal_column("lower(code)")],
        unique=True,
        postgresql_where=sa.text("code IS NOT NULL"),
    )
    op.create_index(
        "uq_concern_legacy", "concern", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_index(
        "uq_concern_name", "concern", ["organisation_id", sa.literal_column("lower(name)")], unique=True
    )
    op.create_index(
        "uq_concern_system_code",
        "concern",
        ["organisation_id", "system_code"],
        unique=True,
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.create_table(
        "checklist_template_version",
        sa.Column("template_id", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False, comment="1, 2, 3 ...; the highest is current"),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint("number >= 1", name=op.f("ck_checklist_template_version_number_range")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_checklist_template_version_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_checklist_template_version_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["template_id"],
            ["checklist_template.id"],
            name=op.f("fk_checklist_template_version_template_id_checklist_template"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_checklist_template_version_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checklist_template_version")),
        sa.UniqueConstraint(
            "template_id", "number", name=op.f("uq_checklist_template_version_template_id_number")
        ),
        comment="Added (Master PRD §12 4.3); version 1 of the reception intake from Tbl_Questionnaire "
        "(A.1 9.13.9)",
    )
    op.create_index(
        op.f("ix_checklist_template_version_organisation_id"),
        "checklist_template_version",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_checklist_template_version_legacy",
        "checklist_template_version",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "checklist_question",
        sa.Column("template_version_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "question_key",
            sa.BigInteger(),
            nullable=False,
            comment="The same in every version of the template; a new question gets a new key",
        ),
        sa.Column("text", sa.String(length=500), nullable=False),
        sa.Column(
            "kind",
            sa.String(length=20),
            nullable=False,
            comment="single_choice, multiple_choice, free_text or yes_no",
        ),
        sa.Column("required", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.CheckConstraint(
            "kind IN ('single_choice', 'multiple_choice', 'free_text', 'yes_no')",
            name=op.f("ck_checklist_question_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_checklist_question_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_checklist_question_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["template_version_id"],
            ["checklist_template_version.id"],
            name=op.f("fk_checklist_question_template_version_id_checklist_template_version"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_checklist_question_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checklist_question")),
        sa.UniqueConstraint(
            "template_version_id",
            "question_key",
            name=op.f("uq_checklist_question_template_version_id_question_key"),
        ),
        comment="Source: Tbl_Questionnaire (A.1 9.13.9) for version 1; legacy_id <- qid; copies in "
        "later versions carry no legacy trace",
    )
    op.create_index(
        op.f("ix_checklist_question_organisation_id"), "checklist_question", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_checklist_question_version_order",
        "checklist_question",
        ["template_version_id", "sort_order"],
        unique=False,
    )
    op.create_index(
        "uq_checklist_question_legacy",
        "checklist_question",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "checklist_option",
        sa.Column("question_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "option_key",
            sa.BigInteger(),
            nullable=False,
            comment="The same in every version of the template; a new option gets a new key",
        ),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_checklist_option_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_checklist_option_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["checklist_question.id"],
            name=op.f("fk_checklist_option_question_id_checklist_question"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_checklist_option_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checklist_option")),
        sa.UniqueConstraint(
            "question_id", "option_key", name=op.f("uq_checklist_option_question_id_option_key")
        ),
        comment="Source: the distinct answer values of the question in Tbl_QuestionnaireAnswers (A.2 "
        "9.14.12, loaded by F-07-T3), else entered by the clinic",
    )
    op.create_index(
        op.f("ix_checklist_option_organisation_id"), "checklist_option", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_checklist_option_question_order", "checklist_option", ["question_id", "sort_order"], unique=False
    )
    op.create_index(
        "uq_checklist_option_legacy",
        "checklist_option",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "assessment",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "visit_id",
            sa.BigInteger(),
            nullable=True,
            comment="Empty only for an assessment loaded by the migration",
        ),
        sa.Column("template_version_id", sa.BigInteger(), nullable=False, comment="Fixed for life"),
        sa.Column(
            "origin", sa.String(length=20), nullable=False, comment="new, update, carry_forward or migration"
        ),
        sa.Column(
            "carried_from_id",
            sa.BigInteger(),
            nullable=True,
            comment="The assessment an Update or a No change came from",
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
        sa.CheckConstraint(
            "(origin IN ('update', 'carry_forward')) = (carried_from_id IS NOT NULL)",
            name=op.f("ck_assessment_carried_from_when_linked"),
        ),
        sa.CheckConstraint(
            "origin = 'migration' OR visit_id IS NOT NULL", name=op.f("ck_assessment_visit_unless_migration")
        ),
        sa.CheckConstraint(
            "origin IN ('new', 'update', 'carry_forward', 'migration')", name=op.f("ck_assessment_origin")
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_assessment_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["carried_from_id"],
            ["assessment.id"],
            name=op.f("fk_assessment_carried_from_id_assessment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_assessment_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.id"], name=op.f("fk_assessment_patient_id_patient"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["template_version_id"],
            ["checklist_template_version.id"],
            name=op.f("fk_assessment_template_version_id_checklist_template_version"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"], ["visit.id"], name=op.f("fk_assessment_visit_id_visit"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assessment")),
        comment="Added (Master PRD §12 4.3); past answers from Tbl_QuestionnaireAnswers (A.2 9.14.12) "
        "by F-22",
    )
    op.create_index(op.f("ix_assessment_branch_id"), "assessment", ["branch_id"], unique=False)
    op.create_index(op.f("ix_assessment_organisation_id"), "assessment", ["organisation_id"], unique=False)
    op.create_index("ix_assessment_patient_created", "assessment", ["patient_id", "created_at"], unique=False)
    op.create_index("ix_assessment_template_version_id", "assessment", ["template_version_id"], unique=False)
    op.create_index(
        "uq_assessment_legacy", "assessment", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_index(
        "uq_assessment_visit",
        "assessment",
        ["visit_id"],
        unique=True,
        postgresql_where=sa.text("is_active AND visit_id IS NOT NULL"),
    )
    op.create_table(
        "assessment_version",
        sa.Column("assessment_id", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False, comment="1, 2, 3 ... within the assessment"),
        sa.Column(
            "kind",
            sa.String(length=20),
            nullable=False,
            comment="filled, carried_forward, updated or migrated",
        ),
        sa.Column(
            "primary_concern_id",
            sa.BigInteger(),
            nullable=True,
            comment="The primary reason; empty only on a migrated version",
        ),
        sa.Column("observations", sa.Text(), nullable=True, comment="Reception observations (clinical text)"),
        sa.Column("filled_by", sa.BigInteger(), nullable=True),
        sa.Column("filled_at", sa.DateTime(timezone=True), nullable=False),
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
            "kind = 'migrated' OR primary_concern_id IS NOT NULL",
            name=op.f("ck_assessment_version_primary_concern_unless_migrated"),
        ),
        sa.CheckConstraint(
            "kind IN ('filled', 'carried_forward', 'updated', 'migrated')",
            name=op.f("ck_assessment_version_kind"),
        ),
        sa.CheckConstraint("number >= 1", name=op.f("ck_assessment_version_number_range")),
        sa.ForeignKeyConstraint(
            ["assessment_id"],
            ["assessment.id"],
            name=op.f("fk_assessment_version_assessment_id_assessment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_assessment_version_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_version_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["filled_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_version_filled_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_assessment_version_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["primary_concern_id"],
            ["concern.id"],
            name=op.f("fk_assessment_version_primary_concern_id_concern"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_version_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assessment_version")),
        comment="Added (F-07); one migrated version per past assessment by F-22",
    )
    op.create_index(
        op.f("ix_assessment_version_branch_id"), "assessment_version", ["branch_id"], unique=False
    )
    op.create_index(
        op.f("ix_assessment_version_organisation_id"), "assessment_version", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_assessment_version_legacy",
        "assessment_version",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_assessment_version_number", "assessment_version", ["assessment_id", "number"], unique=True
    )
    op.create_table(
        "assessment_answer",
        sa.Column("assessment_version_id", sa.BigInteger(), nullable=False),
        sa.Column("question_id", sa.BigInteger(), nullable=False),
        sa.Column("text_value", sa.Text(), nullable=True, comment="A free-text answer (clinical text)"),
        sa.Column("yes_no", sa.Boolean(), nullable=True, comment="A yes/no answer"),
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
            ["assessment_version_id"],
            ["assessment_version.id"],
            name=op.f("fk_assessment_answer_assessment_version_id_assessment_version"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_assessment_answer_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_answer_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_assessment_answer_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["checklist_question.id"],
            name=op.f("fk_assessment_answer_question_id_checklist_question"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_answer_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assessment_answer")),
        comment="Added (Master PRD §12 4.3); past answers from Tbl_QuestionnaireAnswers by F-22",
    )
    op.create_index(op.f("ix_assessment_answer_branch_id"), "assessment_answer", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_assessment_answer_organisation_id"), "assessment_answer", ["organisation_id"], unique=False
    )
    op.create_index("ix_assessment_answer_question_id", "assessment_answer", ["question_id"], unique=False)
    op.create_index(
        "uq_assessment_answer_legacy",
        "assessment_answer",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_assessment_answer_question",
        "assessment_answer",
        ["assessment_version_id", "question_id"],
        unique=True,
    )
    op.create_table(
        "assessment_selection",
        sa.Column("assessment_version_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "kind",
            sa.String(length=20),
            nullable=False,
            comment="secondary_concern, treatment_interest or area",
        ),
        sa.Column("concern_id", sa.BigInteger(), nullable=True),
        sa.Column("treatment_category_id", sa.BigInteger(), nullable=True),
        sa.Column("area_id", sa.BigInteger(), nullable=True),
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
            "(kind = 'secondary_concern') = (concern_id IS NOT NULL) AND (kind = 'treatment_interest') "
            "= (treatment_category_id IS NOT NULL) AND (kind = 'area') = (area_id IS NOT NULL)",
            name=op.f("ck_assessment_selection_column_of_kind"),
        ),
        sa.CheckConstraint(
            "kind IN ('secondary_concern', 'treatment_interest', 'area')",
            name=op.f("ck_assessment_selection_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["area_id"],
            ["area_of_concern.id"],
            name=op.f("fk_assessment_selection_area_id_area_of_concern"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["assessment_version_id"],
            ["assessment_version.id"],
            name=op.f("fk_assessment_selection_assessment_version_id_assessment_version"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_assessment_selection_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["concern_id"],
            ["concern.id"],
            name=op.f("fk_assessment_selection_concern_id_concern"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_selection_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_assessment_selection_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["treatment_category_id"],
            ["treatment_category.id"],
            name=op.f("fk_assessment_selection_treatment_category_id_treatment_category"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_selection_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assessment_selection")),
        comment="Added (F-07)",
    )
    op.create_index("ix_assessment_selection_area_id", "assessment_selection", ["area_id"], unique=False)
    op.create_index(
        op.f("ix_assessment_selection_branch_id"), "assessment_selection", ["branch_id"], unique=False
    )
    op.create_index(
        "ix_assessment_selection_concern_id", "assessment_selection", ["concern_id"], unique=False
    )
    op.create_index(
        op.f("ix_assessment_selection_organisation_id"),
        "assessment_selection",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_assessment_selection_legacy",
        "assessment_selection",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_assessment_selection_value",
        "assessment_selection",
        ["assessment_version_id", "kind", "concern_id", "treatment_category_id", "area_id"],
        unique=True,
        postgresql_nulls_not_distinct=True,
    )
    op.create_table(
        "assessment_answer_option",
        sa.Column("answer_id", sa.BigInteger(), nullable=False),
        sa.Column("option_id", sa.BigInteger(), nullable=False),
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
            ["answer_id"],
            ["assessment_answer.id"],
            name=op.f("fk_assessment_answer_option_answer_id_assessment_answer"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_assessment_answer_option_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_answer_option_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["option_id"],
            ["checklist_option.id"],
            name=op.f("fk_assessment_answer_option_option_id_checklist_option"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_assessment_answer_option_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_assessment_answer_option_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assessment_answer_option")),
        comment="Added (F-07)",
    )
    op.create_index(
        op.f("ix_assessment_answer_option_branch_id"), "assessment_answer_option", ["branch_id"], unique=False
    )
    op.create_index(
        "ix_assessment_answer_option_option_id", "assessment_answer_option", ["option_id"], unique=False
    )
    op.create_index(
        op.f("ix_assessment_answer_option_organisation_id"),
        "assessment_answer_option",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_assessment_answer_option", "assessment_answer_option", ["answer_id", "option_id"], unique=True
    )
    op.create_index(
        "uq_assessment_answer_option_legacy",
        "assessment_answer_option",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )


def downgrade() -> None:
    # The migration's map rows of the questionnaire loader (F-07-T3) point at the tables dropped below.
    op.execute(
        sa.text("DELETE FROM migration_map WHERE target_table IN :tables").bindparams(
            sa.bindparam("tables", value=list(TABLES), expanding=True)
        )
    )
    op.drop_index("uq_assessment_answer_option_legacy", table_name="assessment_answer_option")
    op.drop_index("uq_assessment_answer_option", table_name="assessment_answer_option")
    op.drop_index(op.f("ix_assessment_answer_option_organisation_id"), table_name="assessment_answer_option")
    op.drop_index("ix_assessment_answer_option_option_id", table_name="assessment_answer_option")
    op.drop_index(op.f("ix_assessment_answer_option_branch_id"), table_name="assessment_answer_option")
    op.drop_table("assessment_answer_option")
    op.drop_index(
        "uq_assessment_selection_value", table_name="assessment_selection", postgresql_nulls_not_distinct=True
    )
    op.drop_index("uq_assessment_selection_legacy", table_name="assessment_selection")
    op.drop_index(op.f("ix_assessment_selection_organisation_id"), table_name="assessment_selection")
    op.drop_index("ix_assessment_selection_concern_id", table_name="assessment_selection")
    op.drop_index(op.f("ix_assessment_selection_branch_id"), table_name="assessment_selection")
    op.drop_index("ix_assessment_selection_area_id", table_name="assessment_selection")
    op.drop_table("assessment_selection")
    op.drop_index("uq_assessment_answer_question", table_name="assessment_answer")
    op.drop_index("uq_assessment_answer_legacy", table_name="assessment_answer")
    op.drop_index("ix_assessment_answer_question_id", table_name="assessment_answer")
    op.drop_index(op.f("ix_assessment_answer_organisation_id"), table_name="assessment_answer")
    op.drop_index(op.f("ix_assessment_answer_branch_id"), table_name="assessment_answer")
    op.drop_table("assessment_answer")
    op.drop_index("uq_assessment_version_number", table_name="assessment_version")
    op.drop_index("uq_assessment_version_legacy", table_name="assessment_version")
    op.drop_index(op.f("ix_assessment_version_organisation_id"), table_name="assessment_version")
    op.drop_index(op.f("ix_assessment_version_branch_id"), table_name="assessment_version")
    op.drop_table("assessment_version")
    op.drop_index(
        "uq_assessment_visit",
        table_name="assessment",
        postgresql_where=sa.text("is_active AND visit_id IS NOT NULL"),
    )
    op.drop_index("uq_assessment_legacy", table_name="assessment")
    op.drop_index("ix_assessment_template_version_id", table_name="assessment")
    op.drop_index("ix_assessment_patient_created", table_name="assessment")
    op.drop_index(op.f("ix_assessment_organisation_id"), table_name="assessment")
    op.drop_index(op.f("ix_assessment_branch_id"), table_name="assessment")
    op.drop_table("assessment")
    op.drop_index("uq_checklist_option_legacy", table_name="checklist_option")
    op.drop_index("ix_checklist_option_question_order", table_name="checklist_option")
    op.drop_index(op.f("ix_checklist_option_organisation_id"), table_name="checklist_option")
    op.drop_table("checklist_option")
    op.drop_index("uq_checklist_question_legacy", table_name="checklist_question")
    op.drop_index("ix_checklist_question_version_order", table_name="checklist_question")
    op.drop_index(op.f("ix_checklist_question_organisation_id"), table_name="checklist_question")
    op.drop_table("checklist_question")
    op.drop_index("uq_checklist_template_version_legacy", table_name="checklist_template_version")
    op.drop_index(
        op.f("ix_checklist_template_version_organisation_id"), table_name="checklist_template_version"
    )
    op.drop_table("checklist_template_version")
    op.drop_index(
        "uq_concern_system_code", table_name="concern", postgresql_where=sa.text("system_code IS NOT NULL")
    )
    op.drop_index("uq_concern_name", table_name="concern")
    op.drop_index("uq_concern_legacy", table_name="concern")
    op.drop_index("uq_concern_code", table_name="concern", postgresql_where=sa.text("code IS NOT NULL"))
    op.drop_index(op.f("ix_concern_organisation_id"), table_name="concern")
    op.drop_table("concern")
    op.drop_index(
        "uq_checklist_template_use", table_name="checklist_template", postgresql_where=sa.text("is_active")
    )
    op.drop_index("uq_checklist_template_legacy", table_name="checklist_template")
    op.drop_index(op.f("ix_checklist_template_organisation_id"), table_name="checklist_template")
    op.drop_table("checklist_template")
    op.drop_index(
        "uq_area_of_concern_system_code",
        table_name="area_of_concern",
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.drop_index("uq_area_of_concern_name", table_name="area_of_concern")
    op.drop_index("uq_area_of_concern_legacy", table_name="area_of_concern")
    op.drop_index(
        "uq_area_of_concern_code", table_name="area_of_concern", postgresql_where=sa.text("code IS NOT NULL")
    )
    op.drop_index(op.f("ix_area_of_concern_organisation_id"), table_name="area_of_concern")
    op.drop_table("area_of_concern")
    for name in KEY_SEQUENCES:
        op.execute(sa.schema.DropSequence(sa.Sequence(name)))
