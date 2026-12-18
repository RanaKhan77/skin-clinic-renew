"""F-05-T2: department.is_payment_head (REQ-DM-004; source Tbl_Department.paymentheadstatus)

Task #39 of Feature #36, on T1's 2683f83be5f8. Existing departments are not payment heads.

Revision ID: 5b2e9c41d7a3
Revises: 2683f83be5f8
Create Date: 2026-12-17 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "5b2e9c41d7a3"
down_revision: str | None = "2683f83be5f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "department",
        sa.Column("is_payment_head", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("department", "is_payment_head")
