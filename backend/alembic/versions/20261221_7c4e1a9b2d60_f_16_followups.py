"""F-16 follow-ups: F-16's columns on F-09's follow_up table, the follow_up_call table and the Call
outcomes master

The only migration of F-16 (Product Owner decision 7910169204 on #106, directed path A6; scope 1, 3), on
F-11's 45f05bdadd35: F-11 (#95) was released first, so this migration was re-pointed after it when
develop was merged into F-16.

- ``follow_up`` gains ``source`` (consultation, manual, session), ``purpose`` and ``note`` (a follow-up
  added by hand), ``state`` (open, booked, done, closed; empty until put on the list), ``list_due_on``
  and ``list_journey_id`` (the date and treatment the lists use: the last submitted ones), the booked
  ``appointment_id`` (one follow-up per appointment), who and when it was booked, done, closed (with
  the reason) and last reopened (with the reason). ``consultation_id`` becomes optional: a follow-up
  added by hand has none (``consultation_by_source``).
- ``follow_up_call``: append-only calls on a follow-up, a missed appointment or a journey (exactly one).
- ``call_outcome``: a simple list of the F-04 masters framework. Its five starting values are given by
  ``ensure_system_values`` (``bootstrap``, ``seed-synthetic``, ``sync-permissions``), not here.

Existing follow-ups of submitted consultations (development and test data only; the clinic's past case
sheets come with F-22) are put on the list with their own date and journey. The downgrade removes the
calls, the outcomes, the follow-ups added by hand and the migration-map rows that point at the two
tables (development and test only; after real use F-16 is fixed forward, inv#5).

Revision ID: 7c4e1a9b2d60
Revises: 45f05bdadd35
Create Date: 2026-12-21 18:31:19.418640
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7c4e1a9b2d60"
down_revision: str | None = "45f05bdadd35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECKS = (
    ("source", "source IN ('consultation', 'manual', 'session')"),
    ("consultation_by_source", "(source = 'consultation') = (consultation_id IS NOT NULL)"),
    ("manual_has_purpose", "source <> 'manual' OR purpose IS NOT NULL"),
    ("state", "state IS NULL OR state IN ('open', 'booked', 'done', 'closed')"),
    ("listed_has_state", "list_due_on IS NULL OR state IS NOT NULL"),
    ("booked_has_appointment", "state IS NULL OR state <> 'booked' OR appointment_id IS NOT NULL"),
    ("open_has_no_appointment", "state IS NULL OR state NOT IN ('open', 'closed') OR appointment_id IS NULL"),
    (
        "closed_together",
        "(state IS NOT NULL AND state = 'closed') = (closed_at IS NOT NULL) "
        "AND (closed_at IS NULL) = (close_reason IS NULL)",
    ),
    ("reopened_together", "(reopened_at IS NULL) = (reopen_reason IS NULL)"),
)
TABLES = ("follow_up_call", "call_outcome")


def upgrade() -> None:
    op.create_table(
        "call_outcome",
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
            name=op.f("fk_call_outcome_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_call_outcome_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_call_outcome_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_call_outcome")),
        comment="Added (F-16); the current application has no such list",
    )
    op.create_index(
        op.f("ix_call_outcome_organisation_id"), "call_outcome", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_call_outcome_code",
        "call_outcome",
        ["organisation_id", sa.literal_column("lower(code)")],
        unique=True,
        postgresql_where=sa.text("code IS NOT NULL"),
    )
    op.create_index(
        "uq_call_outcome_legacy", "call_outcome", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_index(
        "uq_call_outcome_name",
        "call_outcome",
        ["organisation_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_index(
        "uq_call_outcome_system_code",
        "call_outcome",
        ["organisation_id", "system_code"],
        unique=True,
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.create_table(
        "follow_up_call",
        sa.Column("follow_up_id", sa.BigInteger(), nullable=True),
        sa.Column("appointment_id", sa.BigInteger(), nullable=True, comment="A missed appointment"),
        sa.Column("journey_id", sa.BigInteger(), nullable=True, comment="A journey with sessions not booked"),
        sa.Column("outcome_id", sa.BigInteger(), nullable=False),
        sa.Column("next_call_on", sa.Date(), nullable=True, comment="The branch's calendar date"),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("called_by", sa.BigInteger(), nullable=True),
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
            "(follow_up_id IS NOT NULL)::int + (appointment_id IS NOT NULL)::int "
            "+ (journey_id IS NOT NULL)::int = 1",
            name=op.f("ck_follow_up_call_one_target"),
        ),
        sa.ForeignKeyConstraint(
            ["appointment_id"],
            ["appointment.id"],
            name=op.f("fk_follow_up_call_appointment_id_appointment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_follow_up_call_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["called_by"],
            ["app_user.id"],
            name=op.f("fk_follow_up_call_called_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_follow_up_call_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["follow_up_id"],
            ["follow_up.id"],
            name=op.f("fk_follow_up_call_follow_up_id_follow_up"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_follow_up_call_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_follow_up_call_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["outcome_id"],
            ["call_outcome.id"],
            name=op.f("fk_follow_up_call_outcome_id_call_outcome"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_follow_up_call_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_follow_up_call")),
        comment="Added (F-16); append-only",
    )
    op.create_index(
        "ix_follow_up_call_appointment_called_at",
        "follow_up_call",
        ["appointment_id", "called_at"],
        unique=False,
    )
    op.create_index(op.f("ix_follow_up_call_branch_id"), "follow_up_call", ["branch_id"], unique=False)
    op.create_index(
        "ix_follow_up_call_follow_up_called_at", "follow_up_call", ["follow_up_id", "called_at"], unique=False
    )
    op.create_index(
        "ix_follow_up_call_journey_called_at", "follow_up_call", ["journey_id", "called_at"], unique=False
    )
    op.create_index(
        op.f("ix_follow_up_call_organisation_id"), "follow_up_call", ["organisation_id"], unique=False
    )
    op.create_index("ix_follow_up_call_outcome_id", "follow_up_call", ["outcome_id"], unique=False)
    op.create_index(
        "uq_follow_up_call_legacy",
        "follow_up_call",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.add_column(
        "follow_up",
        sa.Column(
            "source",
            sa.String(length=20),
            server_default="consultation",
            nullable=False,
            comment="consultation, manual or session",
        ),
    )
    op.add_column(
        "follow_up",
        sa.Column(
            "purpose",
            sa.String(length=200),
            nullable=True,
            comment="What it is for; required when added by hand",
        ),
    )
    op.add_column("follow_up", sa.Column("note", sa.String(length=500), nullable=True))
    op.add_column(
        "follow_up",
        sa.Column(
            "state",
            sa.String(length=20),
            nullable=True,
            comment="open, booked, done or closed; empty until put on the list",
        ),
    )
    op.add_column(
        "follow_up",
        sa.Column(
            "list_due_on",
            sa.Date(),
            nullable=True,
            comment="The due date the lists use (the last submitted one); empty: not on the lists",
        ),
    )
    op.add_column(
        "follow_up",
        sa.Column(
            "list_journey_id",
            sa.BigInteger(),
            nullable=True,
            comment="The treatment the lists use (the last submitted one)",
        ),
    )
    op.add_column(
        "follow_up",
        sa.Column("appointment_id", sa.BigInteger(), nullable=True, comment="The appointment booked from it"),
    )
    op.add_column("follow_up", sa.Column("booked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("follow_up", sa.Column("booked_by", sa.BigInteger(), nullable=True))
    op.add_column(
        "follow_up",
        sa.Column(
            "done_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="When the patient arrived for the booking",
        ),
    )
    op.add_column("follow_up", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("follow_up", sa.Column("closed_by", sa.BigInteger(), nullable=True))
    op.add_column("follow_up", sa.Column("close_reason", sa.String(length=200), nullable=True))
    op.add_column(
        "follow_up",
        sa.Column(
            "reopened_at", sa.DateTime(timezone=True), nullable=True, comment="The last reopen after a close"
        ),
    )
    op.add_column("follow_up", sa.Column("reopened_by", sa.BigInteger(), nullable=True))
    op.add_column("follow_up", sa.Column("reopen_reason", sa.String(length=200), nullable=True))
    op.alter_column(
        "follow_up",
        "consultation_id",
        existing_type=sa.BIGINT(),
        nullable=True,
        comment="Empty for a follow-up added by hand or from a session",
    )
    op.create_index(
        "ix_follow_up_branch_state_list_due_on",
        "follow_up",
        ["branch_id", "state", "list_due_on"],
        unique=False,
        postgresql_where=sa.text("list_due_on IS NOT NULL"),
    )
    op.create_index("ix_follow_up_list_journey_id", "follow_up", ["list_journey_id"], unique=False)
    op.create_index(
        "uq_follow_up_appointment_id",
        "follow_up",
        ["appointment_id"],
        unique=True,
        postgresql_where=sa.text("appointment_id IS NOT NULL"),
    )
    op.create_foreign_key(
        op.f("fk_follow_up_list_journey_id_treatment_journey"),
        "follow_up",
        "treatment_journey",
        ["list_journey_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_follow_up_closed_by_app_user"),
        "follow_up",
        "app_user",
        ["closed_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_follow_up_reopened_by_app_user"),
        "follow_up",
        "app_user",
        ["reopened_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_follow_up_booked_by_app_user"),
        "follow_up",
        "app_user",
        ["booked_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_follow_up_appointment_id_appointment"),
        "follow_up",
        "appointment",
        ["appointment_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    for name, condition in CHECKS:
        op.create_check_constraint(op.f(f"ck_follow_up_{name}"), "follow_up", condition)
    # Development and test data only: the follow-ups of submitted consultations go on the list.
    op.execute(
        "UPDATE follow_up SET state = 'open', list_due_on = due_on, list_journey_id = journey_id "
        "FROM consultation WHERE consultation.id = follow_up.consultation_id "
        "AND consultation.status = 'submitted' AND follow_up.is_active AND follow_up.due_on IS NOT NULL"
    )


def downgrade() -> None:
    op.execute(
        sa.text("DELETE FROM migration_map WHERE target_table IN :tables").bindparams(
            sa.bindparam("tables", value=list(TABLES), expanding=True)
        )
    )
    op.execute("DELETE FROM follow_up_call")
    op.execute("DELETE FROM follow_up WHERE consultation_id IS NULL")
    for name, _ in reversed(CHECKS):
        op.drop_constraint(op.f(f"ck_follow_up_{name}"), "follow_up", type_="check")
    op.drop_constraint(op.f("fk_follow_up_appointment_id_appointment"), "follow_up", type_="foreignkey")
    op.drop_constraint(op.f("fk_follow_up_booked_by_app_user"), "follow_up", type_="foreignkey")
    op.drop_constraint(op.f("fk_follow_up_reopened_by_app_user"), "follow_up", type_="foreignkey")
    op.drop_constraint(op.f("fk_follow_up_closed_by_app_user"), "follow_up", type_="foreignkey")
    op.drop_constraint(
        op.f("fk_follow_up_list_journey_id_treatment_journey"), "follow_up", type_="foreignkey"
    )
    op.drop_index(
        "uq_follow_up_appointment_id",
        table_name="follow_up",
        postgresql_where=sa.text("appointment_id IS NOT NULL"),
    )
    op.drop_index("ix_follow_up_list_journey_id", table_name="follow_up")
    op.drop_index(
        "ix_follow_up_branch_state_list_due_on",
        table_name="follow_up",
        postgresql_where=sa.text("list_due_on IS NOT NULL"),
    )
    op.alter_column(
        "follow_up",
        "consultation_id",
        existing_type=sa.BIGINT(),
        nullable=False,
        comment=None,
        existing_comment="Empty for a follow-up added by hand or from a session",
    )
    op.drop_column("follow_up", "reopen_reason")
    op.drop_column("follow_up", "reopened_by")
    op.drop_column("follow_up", "reopened_at")
    op.drop_column("follow_up", "close_reason")
    op.drop_column("follow_up", "closed_by")
    op.drop_column("follow_up", "closed_at")
    op.drop_column("follow_up", "done_at")
    op.drop_column("follow_up", "booked_by")
    op.drop_column("follow_up", "booked_at")
    op.drop_column("follow_up", "appointment_id")
    op.drop_column("follow_up", "list_journey_id")
    op.drop_column("follow_up", "list_due_on")
    op.drop_column("follow_up", "state")
    op.drop_column("follow_up", "note")
    op.drop_column("follow_up", "purpose")
    op.drop_column("follow_up", "source")
    op.drop_index("uq_follow_up_call_legacy", table_name="follow_up_call")
    op.drop_index("ix_follow_up_call_outcome_id", table_name="follow_up_call")
    op.drop_index(op.f("ix_follow_up_call_organisation_id"), table_name="follow_up_call")
    op.drop_index("ix_follow_up_call_journey_called_at", table_name="follow_up_call")
    op.drop_index("ix_follow_up_call_follow_up_called_at", table_name="follow_up_call")
    op.drop_index(op.f("ix_follow_up_call_branch_id"), table_name="follow_up_call")
    op.drop_index("ix_follow_up_call_appointment_called_at", table_name="follow_up_call")
    op.drop_table("follow_up_call")
    op.drop_index(
        "uq_call_outcome_system_code",
        table_name="call_outcome",
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.drop_index("uq_call_outcome_name", table_name="call_outcome")
    op.drop_index("uq_call_outcome_legacy", table_name="call_outcome")
    op.drop_index(
        "uq_call_outcome_code", table_name="call_outcome", postgresql_where=sa.text("code IS NOT NULL")
    )
    op.drop_index(op.f("ix_call_outcome_organisation_id"), table_name="call_outcome")
    op.drop_table("call_outcome")
