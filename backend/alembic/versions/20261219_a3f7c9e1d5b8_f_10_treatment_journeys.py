"""F-10 treatment journeys, notes, sessions and events; the appointment-type flags; the journey key

Migration of F-10-T1 on F-08's e8a4d2c6f1b3 (tech spec #62 §Contracts, migration
``f_10_treatment_journeys``; task #63):

- ``appointment_type`` gains ``needs_journey`` and ``counts_as_session``, both false for every existing
  row (the clinic administrator ticks its own types after the master load, EXT-62-1; nothing is
  matched by name).
- ``treatment_journey``, ``journey_note`` (append-only; its text is masked in the audit row),
  ``journey_session`` (one per appointment) and ``journey_event`` (append-only). Each is branch-owned
  (inv#2) with the shared columns, ``version`` and the legacy trace (inv#14).
- ``appointment.journey_id`` (F-08's empty column) gets its foreign key and a partial index. A guard
  first counts the appointments that already name a journey: F-08 never writes it, so the count is 0;
  if any are found the migration stops and changes nothing.

No data is written apart from the flag defaults: invented journeys come from ``seed-synthetic``, real
ones only through the migration F-22 (inv#8). The downgrade empties ``appointment.journey_id``,
because development rows would otherwise point at dropped journeys.

Revision ID: a3f7c9e1d5b8
Revises: e8a4d2c6f1b3
Create Date: 2026-12-19 10:15:48.983635
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa

from alembic import op

revision: str = "a3f7c9e1d5b8"
down_revision: str | None = "e8a4d2c6f1b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def check_no_journey_links(bind: Any) -> None:
    """Stop before any change when an appointment already names a journey (F-08 never writes it)."""
    count = bind.execute(
        sa.text("SELECT count(*) FROM appointment WHERE journey_id IS NOT NULL")
    ).scalar_one()
    if count:
        raise RuntimeError(
            f"{count} appointment rows already have a journey_id; the treatment journeys they name do not "
            "exist yet. Nothing was changed: empty appointment.journey_id or load the journeys first."
        )


def upgrade() -> None:
    check_no_journey_links(op.get_bind())
    op.create_table(
        "treatment_journey",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("treatment_category_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "treatment_id",
            sa.BigInteger(),
            nullable=True,
            comment="Empty only while journeys.require_treatment is off",
        ),
        sa.Column("doctor_id", sa.BigInteger(), nullable=False, comment="The treating doctor"),
        sa.Column("start_date", sa.Date(), nullable=False, comment="The branch's calendar date"),
        sa.Column("planned_sessions", sa.Integer(), nullable=True, comment="Empty: no session plan"),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column(
            "origin",
            sa.String(length=20),
            server_default="patient",
            nullable=False,
            comment="patient or consultation",
        ),
        sa.Column(
            "closed_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Set when Completed or Discontinued",
        ),
        sa.Column("closed_by", sa.BigInteger(), nullable=True),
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
            "(status IN ('completed', 'discontinued')) = (closed_at IS NOT NULL)",
            name=op.f("ck_treatment_journey_closed_when_closed"),
        ),
        sa.CheckConstraint("origin IN ('patient', 'consultation')", name=op.f("ck_treatment_journey_origin")),
        sa.CheckConstraint(
            "status IN ('active', 'on_hold', 'completed', 'discontinued')",
            name=op.f("ck_treatment_journey_status"),
        ),
        sa.CheckConstraint(
            "planned_sessions IS NULL OR planned_sessions BETWEEN 1 AND 999",
            name=op.f("ck_treatment_journey_planned_sessions_range"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_treatment_journey_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["closed_by"],
            ["app_user.id"],
            name=op.f("fk_treatment_journey_closed_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_treatment_journey_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"],
            ["doctor.id"],
            name=op.f("fk_treatment_journey_doctor_id_doctor"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_treatment_journey_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient.id"],
            name=op.f("fk_treatment_journey_patient_id_patient"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["treatment_category_id"],
            ["treatment_category.id"],
            name=op.f("fk_treatment_journey_treatment_category_id_treatment_category"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["treatment_id"],
            ["procedure_master.id"],
            name=op.f("fk_treatment_journey_treatment_id_procedure_master"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_treatment_journey_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_treatment_journey")),
        comment="Added (Master PRD §12 4.7); migrated journeys (D-35) come with F-22",
    )
    op.create_index(op.f("ix_treatment_journey_branch_id"), "treatment_journey", ["branch_id"], unique=False)
    op.create_index(
        "ix_treatment_journey_branch_status_start",
        "treatment_journey",
        ["branch_id", "status", "start_date"],
        unique=False,
    )
    op.create_index(
        "ix_treatment_journey_doctor_status", "treatment_journey", ["doctor_id", "status"], unique=False
    )
    op.create_index(
        op.f("ix_treatment_journey_organisation_id"), "treatment_journey", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_treatment_journey_patient_status", "treatment_journey", ["patient_id", "status"], unique=False
    )
    op.create_index(
        "ix_treatment_journey_treatment_category_id",
        "treatment_journey",
        ["treatment_category_id"],
        unique=False,
    )
    op.create_index(
        "uq_treatment_journey_legacy",
        "treatment_journey",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "journey_note",
        sa.Column("journey_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("author_id", sa.BigInteger(), nullable=True),
        sa.Column("written_at", sa.DateTime(timezone=True), nullable=False),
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
            "kind IN ('note', 'outcome', 'reopen', 'session_undo')", name=op.f("ck_journey_note_kind")
        ),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["app_user.id"],
            name=op.f("fk_journey_note_author_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_journey_note_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_journey_note_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_journey_note_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_journey_note_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_journey_note_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journey_note")),
        comment="Added (Master PRD §12 4.7); append-only",
    )
    op.create_index(op.f("ix_journey_note_branch_id"), "journey_note", ["branch_id"], unique=False)
    op.create_index(
        "ix_journey_note_journey_written_at", "journey_note", ["journey_id", "written_at"], unique=False
    )
    op.create_index(
        op.f("ix_journey_note_organisation_id"), "journey_note", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_journey_note_legacy", "journey_note", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "journey_session",
        sa.Column("journey_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "appointment_id",
            sa.BigInteger(),
            nullable=True,
            comment="Empty for a session recorded without an appointment",
        ),
        sa.Column("session_date", sa.Date(), nullable=False, comment="The branch's calendar date"),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column(
            "attended_at", sa.DateTime(timezone=True), nullable=True, comment="Set when created by an arrival"
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_by", sa.BigInteger(), nullable=True),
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
            "(source = 'appointment') = (appointment_id IS NOT NULL)",
            name=op.f("ck_journey_session_appointment_source"),
        ),
        sa.CheckConstraint(
            "(status = 'completed') = (completed_at IS NOT NULL)",
            name=op.f("ck_journey_session_completed_when_completed"),
        ),
        sa.CheckConstraint("source IN ('appointment', 'manual')", name=op.f("ck_journey_session_source")),
        sa.CheckConstraint(
            "status <> 'attended' OR appointment_id IS NOT NULL",
            name=op.f("ck_journey_session_attended_has_appointment"),
        ),
        sa.CheckConstraint(
            "status <> 'undone' OR appointment_id IS NULL",
            name=op.f("ck_journey_session_undone_has_no_appointment"),
        ),
        sa.CheckConstraint(
            "status IN ('attended', 'completed', 'undone')", name=op.f("ck_journey_session_status")
        ),
        sa.ForeignKeyConstraint(
            ["appointment_id"],
            ["appointment.id"],
            name=op.f("fk_journey_session_appointment_id_appointment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_journey_session_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["completed_by"],
            ["app_user.id"],
            name=op.f("fk_journey_session_completed_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_journey_session_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_journey_session_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_journey_session_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_journey_session_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journey_session")),
        comment="Added (F-10); F-13 records completions from procedures here",
    )
    op.create_index(op.f("ix_journey_session_branch_id"), "journey_session", ["branch_id"], unique=False)
    op.create_index(
        "ix_journey_session_journey_status_date",
        "journey_session",
        ["journey_id", "status", "session_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_journey_session_organisation_id"), "journey_session", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_journey_session_legacy",
        "journey_session",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "ux_journey_session_appointment_id",
        "journey_session",
        ["appointment_id"],
        unique=True,
        postgresql_where=sa.text("appointment_id IS NOT NULL"),
    )
    op.create_table(
        "journey_event",
        sa.Column("journey_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("from_status", sa.String(length=20), nullable=True),
        sa.Column("to_status", sa.String(length=20), nullable=True),
        sa.Column("note_id", sa.BigInteger(), nullable=True),
        sa.Column("session_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "fields",
            sa.String(length=200),
            nullable=True,
            comment="The names of the fields an edit changed, never their values",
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
            "kind IN ('started', 'edited', 'held', 'resumed', 'completed', 'discontinued', 'reopened', "
            "'note_added', 'session_attended', 'session_completed', 'session_undone')",
            name=op.f("ck_journey_event_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_journey_event_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_journey_event_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_journey_event_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["note_id"],
            ["journey_note.id"],
            name=op.f("fk_journey_event_note_id_journey_note"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_journey_event_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["journey_session.id"],
            name=op.f("fk_journey_event_session_id_journey_session"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_journey_event_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name=op.f("fk_journey_event_user_id_app_user"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journey_event")),
        comment="Added (F-10); append-only",
    )
    op.create_index(op.f("ix_journey_event_branch_id"), "journey_event", ["branch_id"], unique=False)
    op.create_index("ix_journey_event_journey_at", "journey_event", ["journey_id", "at"], unique=False)
    op.create_index(
        op.f("ix_journey_event_organisation_id"), "journey_event", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_journey_event_legacy",
        "journey_event",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.alter_column(
        "appointment",
        "journey_id",
        existing_type=sa.BIGINT(),
        comment="The treatment journey (F-10); required for a type that needs a journey",
        existing_comment="STUB(F-10): the treatment journey; no foreign key until journeys exist",
        existing_nullable=True,
    )
    op.create_index(
        "ix_appointment_journey_id",
        "appointment",
        ["journey_id"],
        unique=False,
        postgresql_where=sa.text("journey_id IS NOT NULL"),
    )
    op.create_foreign_key(
        op.f("fk_appointment_journey_id_treatment_journey"),
        "appointment",
        "treatment_journey",
        ["journey_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.add_column(
        "appointment_type",
        sa.Column(
            "needs_journey",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="Appointments of this type must be linked to an Active treatment journey",
        ),
    )
    op.add_column(
        "appointment_type",
        sa.Column(
            "counts_as_session",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="An arrival of an appointment of this type, linked to a journey, creates an attended "
            "session on that journey",
        ),
    )


def downgrade() -> None:
    op.drop_column("appointment_type", "counts_as_session")
    op.drop_column("appointment_type", "needs_journey")
    op.drop_constraint(op.f("fk_appointment_journey_id_treatment_journey"), "appointment", type_="foreignkey")
    op.drop_index(
        "ix_appointment_journey_id",
        table_name="appointment",
        postgresql_where=sa.text("journey_id IS NOT NULL"),
    )
    op.alter_column(
        "appointment",
        "journey_id",
        existing_type=sa.BIGINT(),
        comment="STUB(F-10): the treatment journey; no foreign key until journeys exist",
        existing_comment="The treatment journey (F-10); required for a type that needs a journey",
        existing_nullable=True,
    )
    # Development and test rows would otherwise point at the journeys dropped below.
    op.execute("UPDATE appointment SET journey_id = NULL WHERE journey_id IS NOT NULL")
    op.drop_index("uq_journey_event_legacy", table_name="journey_event")
    op.drop_index(op.f("ix_journey_event_organisation_id"), table_name="journey_event")
    op.drop_index("ix_journey_event_journey_at", table_name="journey_event")
    op.drop_index(op.f("ix_journey_event_branch_id"), table_name="journey_event")
    op.drop_table("journey_event")
    op.drop_index(
        "ux_journey_session_appointment_id",
        table_name="journey_session",
        postgresql_where=sa.text("appointment_id IS NOT NULL"),
    )
    op.drop_index("uq_journey_session_legacy", table_name="journey_session")
    op.drop_index(op.f("ix_journey_session_organisation_id"), table_name="journey_session")
    op.drop_index("ix_journey_session_journey_status_date", table_name="journey_session")
    op.drop_index(op.f("ix_journey_session_branch_id"), table_name="journey_session")
    op.drop_table("journey_session")
    op.drop_index("uq_journey_note_legacy", table_name="journey_note")
    op.drop_index(op.f("ix_journey_note_organisation_id"), table_name="journey_note")
    op.drop_index("ix_journey_note_journey_written_at", table_name="journey_note")
    op.drop_index(op.f("ix_journey_note_branch_id"), table_name="journey_note")
    op.drop_table("journey_note")
    op.drop_index("uq_treatment_journey_legacy", table_name="treatment_journey")
    op.drop_index("ix_treatment_journey_treatment_category_id", table_name="treatment_journey")
    op.drop_index("ix_treatment_journey_patient_status", table_name="treatment_journey")
    op.drop_index(op.f("ix_treatment_journey_organisation_id"), table_name="treatment_journey")
    op.drop_index("ix_treatment_journey_doctor_status", table_name="treatment_journey")
    op.drop_index("ix_treatment_journey_branch_status_start", table_name="treatment_journey")
    op.drop_index(op.f("ix_treatment_journey_branch_id"), table_name="treatment_journey")
    op.drop_table("treatment_journey")
