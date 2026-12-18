"""F-05 Verify: one active master-review sign-off per organisation (review #41 F2)

A unique partial index on master_review_signoff(organisation_id) WHERE is_active, so two concurrent
sign-offs can never both stay active. Any active duplicates left before it (none are expected) are
cleared first, keeping the latest. On T2's 5b2e9c41d7a3.

Revision ID: c7e1a9d4b2f6
Revises: 5b2e9c41d7a3
Create Date: 2026-12-18 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c7e1a9d4b2f6"
down_revision: str | None = "5b2e9c41d7a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE master_review_signoff s SET is_active = false, cleared_at = now()"
        " WHERE s.is_active AND EXISTS (SELECT 1 FROM master_review_signoff t"
        " WHERE t.organisation_id = s.organisation_id AND t.is_active AND t.id > s.id)"
    )
    op.create_index(
        "uq_master_review_signoff_active",
        "master_review_signoff",
        ["organisation_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )


def downgrade() -> None:
    op.drop_index("uq_master_review_signoff_active", table_name="master_review_signoff")
