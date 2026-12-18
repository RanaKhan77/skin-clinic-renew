"""F-05 migration records: migration_run, migration_map, migration_value_map, legacy_record and
master_review_signoff

The one migration of F-05 (tech spec #36 §Contracts; task #38), on F-06's 8e2d5c1f7a43. Every table
has the shared columns and organisation_id; all foreign keys ON DELETE RESTRICT. No data (inv#8):
real masters arrive only through a migration run.

Revision ID: 2683f83be5f8
Revises: 8e2d5c1f7a43
Create Date: 2026-12-17 14:50:14.893235
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "2683f83be5f8"
down_revision: str | None = "8e2d5c1f7a43"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "migration_run",
        sa.Column("kind", sa.String(length=10), nullable=False, comment="trial, dry or final"),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("operator_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "source_label",
            sa.String(length=150),
            nullable=True,
            comment="The operator's label for the source copy; never the connection",
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stop_reason", sa.String(length=300), nullable=True, comment="Table and column names only"),
        sa.Column(
            "inventory",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Source table -> rows, class",
        ),
        sa.Column(
            "counts",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Per source table and value-map kind",
        ),
        sa.Column(
            "issues",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="table, legacy_id, target_table, target_id, rule, field",
        ),
        sa.Column("masters_changed", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("kind IN ('trial', 'dry', 'final')", name=op.f("ck_migration_run_kind")),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'stopped', 'failed', 'rolled_back')",
            name=op.f("ck_migration_run_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_migration_run_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["app_user.id"],
            name=op.f("fk_migration_run_operator_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_migration_run_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_migration_run_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_migration_run")),
    )
    op.create_index(
        op.f("ix_migration_run_organisation_id"), "migration_run", ["organisation_id"], unique=False
    )
    op.create_table(
        "migration_value_map",
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False, comment="table.column of the source"),
        sa.Column("old_value", sa.Text(), nullable=False),
        sa.Column("old_value_key", sa.Text(), nullable=False, comment="Trimmed and case-folded"),
        sa.Column("row_count", sa.Integer(), nullable=False, comment="Source rows carrying it"),
        sa.Column("target_table", sa.String(length=60), nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=True),
        sa.Column("not_a_value", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("proposed_by", sa.String(length=10), nullable=False),
        sa.Column("reviewed_by", sa.BigInteger(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('payment_mode', 'gender', 'bill_category', 'appointment_type', 'purchase_type', "
            "'referral_source', 'bill_series', 'role_template', 'treatment_category')",
            name=op.f("ck_migration_value_map_kind"),
        ),
        sa.CheckConstraint(
            "proposed_by IN ('rule', 'created', 'none')", name=op.f("ck_migration_value_map_proposed_by")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_migration_value_map_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_migration_value_map_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["app_user.id"],
            name=op.f("fk_migration_value_map_reviewed_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_migration_value_map_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_migration_value_map")),
    )
    op.create_index(
        op.f("ix_migration_value_map_organisation_id"),
        "migration_value_map",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_migration_value_map_key",
        "migration_value_map",
        ["organisation_id", "kind", "old_value_key"],
        unique=True,
    )
    op.create_table(
        "legacy_record",
        sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "patient_id",
            sa.BigInteger(),
            nullable=True,
            comment="STUB(F-06): the linked patient, filled by F-22",
        ),
        sa.Column(
            "data",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The source row without secret columns; decimals and dates as text",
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
            name=op.f("fk_legacy_record_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_legacy_record_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["migration_run.id"],
            name=op.f("fk_legacy_record_run_id_migration_run"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_legacy_record_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_legacy_record")),
    )
    op.create_index(
        op.f("ix_legacy_record_organisation_id"), "legacy_record", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_legacy_record_legacy",
        "legacy_record",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "master_review_signoff",
        sa.Column("run_id", sa.BigInteger(), nullable=False),
        sa.Column("signed_by", sa.BigInteger(), nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cleared_by_run_id", sa.BigInteger(), nullable=True),
        sa.Column("cleared_by_user_id", sa.BigInteger(), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["cleared_by_run_id"],
            ["migration_run.id"],
            name=op.f("fk_master_review_signoff_cleared_by_run_id_migration_run"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cleared_by_user_id"],
            ["app_user.id"],
            name=op.f("fk_master_review_signoff_cleared_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_master_review_signoff_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_master_review_signoff_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["migration_run.id"],
            name=op.f("fk_master_review_signoff_run_id_migration_run"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["signed_by"],
            ["app_user.id"],
            name=op.f("fk_master_review_signoff_signed_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_master_review_signoff_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_master_review_signoff")),
    )
    op.create_index(
        op.f("ix_master_review_signoff_organisation_id"),
        "master_review_signoff",
        ["organisation_id"],
        unique=False,
    )
    op.create_table(
        "migration_map",
        sa.Column("legacy_source", sa.String(length=30), nullable=False),
        sa.Column("legacy_table", sa.String(length=60), nullable=False),
        sa.Column("legacy_key", sa.String(length=64), nullable=False),
        sa.Column("target_table", sa.String(length=60), nullable=False),
        sa.Column("target_id", sa.BigInteger(), nullable=False),
        sa.Column("first_run_id", sa.BigInteger(), nullable=False),
        sa.Column("last_run_id", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_migration_map_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["first_run_id"],
            ["migration_run.id"],
            name=op.f("fk_migration_map_first_run_id_migration_run"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["last_run_id"],
            ["migration_run.id"],
            name=op.f("fk_migration_map_last_run_id_migration_run"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_migration_map_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_migration_map_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_migration_map")),
    )
    op.create_index(
        op.f("ix_migration_map_organisation_id"), "migration_map", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_migration_map_target",
        "migration_map",
        ["organisation_id", "target_table", "target_id"],
        unique=False,
    )
    op.create_index(
        "uq_migration_map_source_row",
        "migration_map",
        ["organisation_id", "legacy_source", "legacy_table", "legacy_key", "target_table"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_migration_map_source_row", table_name="migration_map")
    op.drop_index("ix_migration_map_target", table_name="migration_map")
    op.drop_index(op.f("ix_migration_map_organisation_id"), table_name="migration_map")
    op.drop_table("migration_map")
    op.drop_index(op.f("ix_master_review_signoff_organisation_id"), table_name="master_review_signoff")
    op.drop_table("master_review_signoff")
    op.drop_index("uq_legacy_record_legacy", table_name="legacy_record")
    op.drop_index(op.f("ix_legacy_record_organisation_id"), table_name="legacy_record")
    op.drop_table("legacy_record")
    op.drop_index("uq_migration_value_map_key", table_name="migration_value_map")
    op.drop_index(op.f("ix_migration_value_map_organisation_id"), table_name="migration_value_map")
    op.drop_table("migration_value_map")
    op.drop_index(op.f("ix_migration_run_organisation_id"), table_name="migration_run")
    op.drop_table("migration_run")
