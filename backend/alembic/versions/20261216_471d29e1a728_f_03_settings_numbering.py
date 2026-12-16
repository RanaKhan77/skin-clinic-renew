"""F-03 settings and numbering: setting values, number series and their counters

Every F-03 schema change (tech spec #19, Contracts): setting_value (a value per organisation,
branch, role or user), number_series and number_series_counter. No data: F-05 loads the current
application's values and last numbers.

Revision ID: 471d29e1a728
Revises: b3f1c2a9d0e4
Create Date: 2026-12-16 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "471d29e1a728"
down_revision: str | None = "b3f1c2a9d0e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TARGET_MATCHES_SCOPE = (
    "(scope = 'organisation' AND branch_id IS NULL AND role_id IS NULL AND user_id IS NULL)"
    " OR (scope = 'branch' AND role_id IS NULL AND user_id IS NULL)"
    " OR (scope = 'role' AND role_id IS NOT NULL AND branch_id IS NULL AND user_id IS NULL)"
    " OR (scope = 'user' AND user_id IS NOT NULL AND branch_id IS NULL AND role_id IS NULL)"
)


def _core_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("organisation_id", sa.BigInteger(), nullable=False),
    ]


def _legacy_columns() -> list[sa.Column]:
    return [
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
    ]


def _core_constraints(table: str) -> list[sa.Constraint]:
    return [
        sa.ForeignKeyConstraint(
            ["created_by"], ["app_user.id"], name=op.f(f"fk_{table}_created_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["app_user.id"], name=op.f(f"fk_{table}_updated_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f(f"fk_{table}_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def upgrade() -> None:
    # setting_value: the clinic's value of one setting for the organisation or a branch, role, user.
    op.create_table(
        "setting_value",
        *_core_columns(),
        sa.Column(
            "key",
            sa.String(length=100),
            nullable=False,
            comment="Registry key, e.g. security.lockout_attempts",
        ),
        sa.Column(
            "scope", sa.String(length=12), nullable=False, comment="organisation, branch, role or user"
        ),
        sa.Column("branch_id", sa.BigInteger(), nullable=True),
        sa.Column("role_id", sa.BigInteger(), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "value", postgresql.JSONB(astext_type=sa.Text()), nullable=False, comment="The value as JSON"
        ),
        *_legacy_columns(),
        *_core_constraints("setting_value"),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_setting_value_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["role_id"], ["role.id"], name=op.f("fk_setting_value_role_id_role"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name=op.f("fk_setting_value_user_id_app_user"), ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "scope IN ('organisation', 'branch', 'role', 'user')", name=op.f("ck_setting_value_scope")
        ),
        sa.CheckConstraint(_TARGET_MATCHES_SCOPE, name=op.f("ck_setting_value_scope_target")),
        sa.UniqueConstraint(
            "organisation_id",
            "key",
            "branch_id",
            "role_id",
            "user_id",
            name=op.f("uq_setting_value_organisation_id_key_branch_id_role_id_user_id"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(
        op.f("ix_setting_value_organisation_id"), "setting_value", ["organisation_id"], unique=False
    )
    op.create_index("ix_setting_value_organisation_id_key", "setting_value", ["organisation_id", "key"])
    op.create_index(
        "uq_setting_value_legacy",
        "setting_value",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )

    # number_series: one series per organisation, branch (null = organisation-wide) and key.
    op.create_table(
        "number_series",
        *_core_columns(),
        sa.Column(
            "branch_id", sa.BigInteger(), nullable=True, comment="Empty for an organisation-wide series"
        ),
        sa.Column(
            "key", sa.String(length=60), nullable=False, comment="e.g. patient, receipt, bill.<category>"
        ),
        sa.Column(
            "pattern", sa.String(length=60), nullable=False, comment="Tokens {branch}, {fy} and {number}"
        ),
        sa.Column("padding", sa.SmallInteger(), nullable=False, comment="Digits of the running number"),
        sa.Column("reset_rule", sa.String(length=20), nullable=False, comment="never or financial_year"),
        *_legacy_columns(),
        *_core_constraints("number_series"),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_number_series_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "reset_rule IN ('never', 'financial_year')", name=op.f("ck_number_series_reset_rule")
        ),
        sa.CheckConstraint("padding BETWEEN 0 AND 12", name=op.f("ck_number_series_padding")),
        sa.UniqueConstraint(
            "organisation_id",
            "branch_id",
            "key",
            name=op.f("uq_number_series_organisation_id_branch_id_key"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index(
        op.f("ix_number_series_organisation_id"), "number_series", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_number_series_legacy",
        "number_series",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )

    # number_series_counter: the last number issued per series and period ("" = never reset).
    op.create_table(
        "number_series_counter",
        *_core_columns(),
        sa.Column("series_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "period",
            sa.String(length=10),
            server_default="",
            nullable=False,
            comment="Financial year such as 2026-27; empty for never",
        ),
        sa.Column("last_number", sa.BigInteger(), server_default="0", nullable=False),
        *_core_constraints("number_series_counter"),
        sa.ForeignKeyConstraint(
            ["series_id"],
            ["number_series.id"],
            name=op.f("fk_number_series_counter_series_id_number_series"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("last_number >= 0", name=op.f("ck_number_series_counter_last_number")),
        sa.UniqueConstraint("series_id", "period", name=op.f("uq_number_series_counter_series_id_period")),
    )
    op.create_index(
        op.f("ix_number_series_counter_organisation_id"),
        "number_series_counter",
        ["organisation_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_number_series_counter_organisation_id"), table_name="number_series_counter")
    op.drop_table("number_series_counter")
    op.drop_index("uq_number_series_legacy", table_name="number_series")
    op.drop_index(op.f("ix_number_series_organisation_id"), table_name="number_series")
    op.drop_table("number_series")
    op.drop_index("uq_setting_value_legacy", table_name="setting_value")
    op.drop_index("ix_setting_value_organisation_id_key", table_name="setting_value")
    op.drop_index(op.f("ix_setting_value_organisation_id"), table_name="setting_value")
    op.drop_table("setting_value")
