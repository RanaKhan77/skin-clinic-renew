"""F-02 organisation access: licence and branding columns, branch kind check, departments

Every F-02 schema change (tech spec #11, Contracts): organisation licence and branding columns;
branch branding overrides and the CHECK on kind; department (branch-owned); user_department.

Revision ID: b3f1c2a9d0e4
Revises: d741c2399f22
Create Date: 2026-12-15 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b3f1c2a9d0e4"
down_revision: str | None = "d741c2399f22"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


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
    # organisation: branding and licence details.
    op.add_column(
        "organisation",
        sa.Column("display_name", sa.String(length=150), nullable=True, comment="Name shown in the shell"),
    )
    op.add_column(
        "organisation", sa.Column("accent_colour", sa.String(length=7), nullable=True, comment="#RRGGBB")
    )
    op.add_column(
        "organisation",
        sa.Column("bill_header_lines", sa.Text(), nullable=True, comment="Printed at the top of bills"),
    )
    op.add_column("organisation", sa.Column("licence_holder", sa.String(length=150), nullable=True))
    op.add_column("organisation", sa.Column("licence_users_allowed", sa.Integer(), nullable=True))
    op.add_column("organisation", sa.Column("licence_branches_allowed", sa.Integer(), nullable=True))
    op.add_column("organisation", sa.Column("support_ends_on", sa.Date(), nullable=True))

    # branch: branding overrides and the closed kind vocabulary.
    op.add_column(
        "branch",
        sa.Column(
            "display_name", sa.String(length=150), nullable=True, comment="Overrides the organisation's"
        ),
    )
    op.add_column(
        "branch",
        sa.Column("logo_file_id", sa.BigInteger(), nullable=True, comment="Overrides the organisation's"),
    )
    op.add_column(
        "branch", sa.Column("accent_colour", sa.String(length=7), nullable=True, comment="#RRGGBB; overrides")
    )
    op.add_column(
        "branch",
        sa.Column("bill_header_lines", sa.Text(), nullable=True, comment="Overrides the organisation's"),
    )
    op.create_foreign_key(
        op.f("fk_branch_logo_file_id_stored_file"),
        "branch",
        "stored_file",
        ["logo_file_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(op.f("ck_branch_kind"), "branch", "kind IN ('clinic', 'outside_location')")

    # department: branch-owned, code unique in the branch.
    op.create_table(
        "department",
        *_core_columns(),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False, comment="Unique in the branch"),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("legacy_source", sa.String(length=30), nullable=True),
        sa.Column("legacy_table", sa.String(length=60), nullable=True),
        sa.Column("legacy_id", sa.String(length=64), nullable=True),
        *_core_constraints("department"),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_department_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("branch_id", "code", name=op.f("uq_department_branch_id_code")),
    )
    op.create_index(op.f("ix_department_branch_id"), "department", ["branch_id"], unique=False)
    op.create_index(op.f("ix_department_organisation_id"), "department", ["organisation_id"], unique=False)
    op.create_index(
        "uq_department_legacy", "department", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )

    # user_department: the departments a user works in.
    op.create_table(
        "user_department",
        *_core_columns(),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("department_id", sa.BigInteger(), nullable=False),
        *_core_constraints("user_department"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name=op.f("fk_user_department_user_id_app_user")
        ),
        sa.ForeignKeyConstraint(
            ["department_id"], ["department.id"], name=op.f("fk_user_department_department_id_department")
        ),
        sa.UniqueConstraint(
            "user_id", "department_id", name=op.f("uq_user_department_user_id_department_id")
        ),
    )
    op.create_index(
        op.f("ix_user_department_organisation_id"), "user_department", ["organisation_id"], unique=False
    )
    op.create_index(op.f("ix_user_department_user_id"), "user_department", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_user_department_user_id"), table_name="user_department")
    op.drop_index(op.f("ix_user_department_organisation_id"), table_name="user_department")
    op.drop_table("user_department")
    op.drop_index("uq_department_legacy", table_name="department")
    op.drop_index(op.f("ix_department_organisation_id"), table_name="department")
    op.drop_index(op.f("ix_department_branch_id"), table_name="department")
    op.drop_table("department")

    op.drop_constraint(op.f("ck_branch_kind"), "branch", type_="check")
    op.drop_constraint(op.f("fk_branch_logo_file_id_stored_file"), "branch", type_="foreignkey")
    for column in ("bill_header_lines", "accent_colour", "logo_file_id", "display_name"):
        op.drop_column("branch", column)
    for column in (
        "support_ends_on",
        "licence_branches_allowed",
        "licence_users_allowed",
        "licence_holder",
        "bill_header_lines",
        "accent_colour",
        "display_name",
    ):
        op.drop_column("organisation", column)
