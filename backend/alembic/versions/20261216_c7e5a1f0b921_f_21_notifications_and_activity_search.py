"""F-21 notifications and the activity history search

The ``notification`` table (organisation- and branch-scoped, one row per recipient) and an index
on ``audit_log`` for the search by user. No change to how audit rows are written.

Revision ID: c7e5a1f0b921
Revises: 471d29e1a728
Create Date: 2026-12-16 11:58:41.230554
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c7e5a1f0b921"
down_revision: str | None = "471d29e1a728"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification",
        sa.Column("recipient_user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "kind",
            sa.String(length=40),
            nullable=False,
            comment="A code of app.modules.notifications.kinds.KINDS",
        ),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column(
            "record_table", sa.String(length=60), nullable=True, comment="Table of the record it is about"
        ),
        sa.Column("record_id", sa.String(length=64), nullable=True),
        sa.Column(
            "link",
            sa.String(length=300),
            nullable=True,
            comment="Screen path inside the application that opens the record",
        ),
        sa.Column(
            "read_at", sa.DateTime(timezone=True), nullable=True, comment="When the recipient marked it read"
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
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_notification_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_notification_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_notification_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recipient_user_id"],
            ["app_user.id"],
            name=op.f("fk_notification_recipient_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_notification_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notification")),
    )
    op.create_index(op.f("ix_notification_branch_id"), "notification", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_notification_organisation_id"), "notification", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_notification_recipient",
        "notification",
        ["recipient_user_id", "read_at", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_log_org_user_time", "audit_log", ["organisation_id", "user_id", "occurred_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_audit_log_org_user_time", table_name="audit_log")
    op.drop_index("ix_notification_recipient", table_name="notification")
    op.drop_index(op.f("ix_notification_organisation_id"), table_name="notification")
    op.drop_index(op.f("ix_notification_branch_id"), table_name="notification")
    op.drop_table("notification")
