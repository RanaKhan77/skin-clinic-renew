"""F-06 a closed patient records who closed it and why

Migration of F-06-T3 on F-06-T1's 3c9e4b7a1d52 (task #47; review #45 F2; REQ-REG-009): the check
``ck_patient_closed_together`` now requires all four close columns (``closed_into_id``,
``closed_at``, ``closed_by``, ``closed_reason``) to be set together or empty together. Schema only;
no data is changed (the table holds only invented rows before F-22, inv#8).

Revision ID: 8e2d5c1f7a43
Revises: 3c9e4b7a1d52
Create Date: 2026-12-17 18:10:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "8e2d5c1f7a43"
down_revision: str | None = "3c9e4b7a1d52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_patient_closed_together"
ALL_EMPTY = "(closed_into_id IS NULL AND closed_at IS NULL AND closed_by IS NULL AND closed_reason IS NULL)"
ALL_SET = (
    "(closed_into_id IS NOT NULL AND closed_at IS NOT NULL AND closed_by IS NOT NULL"
    " AND closed_reason IS NOT NULL)"
)
EARLIER_SET = "(closed_into_id IS NOT NULL AND closed_at IS NOT NULL)"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), "patient", type_="check")
    op.create_check_constraint(op.f(NAME), "patient", f"{ALL_EMPTY} OR {ALL_SET}")


def downgrade() -> None:
    op.drop_constraint(op.f(NAME), "patient", type_="check")
    op.create_check_constraint(op.f(NAME), "patient", f"{ALL_EMPTY} OR {EARLIER_SET}")
