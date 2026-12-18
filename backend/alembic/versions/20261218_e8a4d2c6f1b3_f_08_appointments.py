"""F-08 appointments, status events, clinic holidays and doctors' leave

Migration of F-08-T1 on F-05's c7e1a9d4b2f6 (tech spec #55 §Contracts, migration
``f_08_appointments``; task #56): appointment (Tbl_AppointmentEntry, A.4), appointment_status_event
(Tbl_AppointmentRescheduledHistory, A.4; append-only), holiday (one branch, one date) and
doctor_leave (whole days or part of one day). Each is branch-owned (inv#2) with the shared columns,
``version`` and the legacy trace (inv#14). The partial unique index ``uq_appointment_doctor_slot`` is
the double-booking backstop (PRD #55 req. 11, 23). No data: invented appointments come from
``seed-synthetic``, real ones only through the migration F-22 (inv#8).

Revision ID: e8a4d2c6f1b3
Revises: c7e1a9d4b2f6
Create Date: 2026-12-18 16:23:43.102952
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e8a4d2c6f1b3"
down_revision: str | None = "c7e1a9d4b2f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "holiday",
        sa.Column("holiday_date", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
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
            ["branch_id"], ["branch.id"], name=op.f("fk_holiday_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_holiday_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_holiday_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_holiday_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_holiday")),
        comment="Added; Tbl_Holiday of the current application holds no rows (Appendix A)",
    )
    op.create_index(op.f("ix_holiday_branch_id"), "holiday", ["branch_id"], unique=False)
    op.create_index(op.f("ix_holiday_organisation_id"), "holiday", ["organisation_id"], unique=False)
    op.create_index(
        "uq_holiday_branch_date_active",
        "holiday",
        ["branch_id", "holiday_date"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "uq_holiday_legacy", "holiday", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "doctor_leave",
        sa.Column("doctor_id", sa.BigInteger(), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("from_time", sa.Time(), nullable=True, comment="Part-day leave: both times set"),
        sa.Column("to_time", sa.Time(), nullable=True),
        sa.Column("reason", sa.String(length=200), nullable=True),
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
            "(from_time IS NULL AND to_time IS NULL) OR (from_time IS NOT NULL AND to_time IS NOT NULL"
            " AND from_time < to_time AND date_from = date_to)",
            name=op.f("ck_doctor_leave_part_day"),
        ),
        sa.CheckConstraint("date_to >= date_from", name=op.f("ck_doctor_leave_dates")),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_doctor_leave_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_doctor_leave_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"], ["doctor.id"], name=op.f("fk_doctor_leave_doctor_id_doctor"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_doctor_leave_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_doctor_leave_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_doctor_leave")),
        comment="Added; Tbl_Leave of the current application holds no rows (Appendix A)",
    )
    op.create_index(op.f("ix_doctor_leave_branch_id"), "doctor_leave", ["branch_id"], unique=False)
    op.create_index(
        "ix_doctor_leave_doctor_branch_date_from",
        "doctor_leave",
        ["doctor_id", "branch_id", "date_from"],
        unique=False,
    )
    op.create_index(
        op.f("ix_doctor_leave_organisation_id"), "doctor_leave", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_doctor_leave_legacy", "doctor_leave", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "appointment",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("doctor_id", sa.BigInteger(), nullable=False),
        sa.Column("appointment_type_id", sa.BigInteger(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False, comment="The branch's calendar date of starts_at"),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False, comment="UTC"),
        sa.Column(
            "ends_at", sa.DateTime(timezone=True), nullable=False, comment="UTC; starts_at + the slot length"
        ),
        sa.Column("status", sa.String(length=20), server_default="scheduled", nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column(
            "overbooked",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="An extra patient in a taken slot",
        ),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("visit_id", sa.BigInteger(), nullable=True, comment="The visit opened on arrival"),
        sa.Column("missed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "rebooked_from_id",
            sa.BigInteger(),
            nullable=True,
            comment="The missed appointment this one rebooks",
        ),
        sa.Column(
            "journey_id",
            sa.BigInteger(),
            nullable=True,
            comment="STUB(F-10): the treatment journey; no foreign key until journeys exist",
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
            "source IN ('walk_in', 'phone', 'website', 'whatsapp', 'other')",
            name=op.f("ck_appointment_source"),
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'arrived', 'cancelled', 'missed', 'completed')",
            name=op.f("ck_appointment_status"),
        ),
        sa.CheckConstraint(
            "visit_id IS NULL OR status IN ('arrived', 'completed')",
            name=op.f("ck_appointment_visit_when_arrived"),
        ),
        sa.CheckConstraint("ends_at > starts_at", name=op.f("ck_appointment_times")),
        sa.CheckConstraint("rebooked_from_id <> id", name=op.f("ck_appointment_not_rebooked_from_itself")),
        sa.ForeignKeyConstraint(
            ["appointment_type_id"],
            ["appointment_type.id"],
            name=op.f("fk_appointment_appointment_type_id_appointment_type"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_appointment_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_appointment_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"], ["doctor.id"], name=op.f("fk_appointment_doctor_id_doctor"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_appointment_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient.id"],
            name=op.f("fk_appointment_patient_id_patient"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["rebooked_from_id"],
            ["appointment.id"],
            name=op.f("fk_appointment_rebooked_from_id_appointment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_appointment_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"], ["visit.id"], name=op.f("fk_appointment_visit_id_visit"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_appointment")),
        comment="Source: Tbl_AppointmentEntry (A.4); legacy_id <- id",
    )
    op.create_index(op.f("ix_appointment_branch_id"), "appointment", ["branch_id"], unique=False)
    op.create_index(
        "ix_appointment_branch_local_date", "appointment", ["branch_id", "local_date"], unique=False
    )
    op.create_index(
        "ix_appointment_doctor_local_date", "appointment", ["doctor_id", "local_date"], unique=False
    )
    op.create_index(op.f("ix_appointment_organisation_id"), "appointment", ["organisation_id"], unique=False)
    op.create_index(
        "ix_appointment_organisation_status_starts_at",
        "appointment",
        ["organisation_id", "status", "starts_at"],
        unique=False,
    )
    op.create_index(
        "ix_appointment_patient_starts_at", "appointment", ["patient_id", "starts_at"], unique=False
    )
    op.create_index("ix_appointment_rebooked_from_id", "appointment", ["rebooked_from_id"], unique=False)
    op.create_index(
        "uq_appointment_doctor_slot",
        "appointment",
        ["doctor_id", "starts_at"],
        unique=True,
        postgresql_where=sa.text("status IN ('scheduled', 'arrived') AND NOT overbooked"),
    )
    op.create_index(
        "uq_appointment_legacy", "appointment", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_index(
        "uq_appointment_visit_id",
        "appointment",
        ["visit_id"],
        unique=True,
        postgresql_where=sa.text("visit_id IS NOT NULL"),
    )
    op.create_table(
        "appointment_status_event",
        sa.Column("appointment_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "user_id", sa.BigInteger(), nullable=True, comment="Empty for the missed job (a system action)"
        ),
        sa.Column("from_starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("to_starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("from_doctor_id", sa.BigInteger(), nullable=True),
        sa.Column("to_doctor_id", sa.BigInteger(), nullable=True),
        sa.Column("overbooked", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("visit_id", sa.BigInteger(), nullable=True),
        sa.Column("cutoff_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.String(length=200), nullable=True),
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
            "kind IN ('booked', 'rescheduled', 'cancelled', 'arrived', 'missed', 'missed_closed')",
            name=op.f("ck_appointment_status_event_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["appointment_id"],
            ["appointment.id"],
            name=op.f("fk_appointment_status_event_appointment_id_appointment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_appointment_status_event_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_appointment_status_event_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["from_doctor_id"],
            ["doctor.id"],
            name=op.f("fk_appointment_status_event_from_doctor_id_doctor"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_appointment_status_event_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["to_doctor_id"],
            ["doctor.id"],
            name=op.f("fk_appointment_status_event_to_doctor_id_doctor"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_appointment_status_event_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_appointment_status_event_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"],
            ["visit.id"],
            name=op.f("fk_appointment_status_event_visit_id_visit"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_appointment_status_event")),
        comment="Source: Tbl_AppointmentRescheduledHistory (A.4); legacy_id <- id; append-only",
    )
    op.create_index(
        "ix_appointment_status_event_appointment_at",
        "appointment_status_event",
        ["appointment_id", "at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_appointment_status_event_branch_id"), "appointment_status_event", ["branch_id"], unique=False
    )
    op.create_index(
        op.f("ix_appointment_status_event_organisation_id"),
        "appointment_status_event",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_appointment_status_event_legacy",
        "appointment_status_event",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_appointment_status_event_legacy", table_name="appointment_status_event")
    op.drop_index(op.f("ix_appointment_status_event_organisation_id"), table_name="appointment_status_event")
    op.drop_index(op.f("ix_appointment_status_event_branch_id"), table_name="appointment_status_event")
    op.drop_index("ix_appointment_status_event_appointment_at", table_name="appointment_status_event")
    op.drop_table("appointment_status_event")
    op.drop_index(
        "uq_appointment_visit_id", table_name="appointment", postgresql_where=sa.text("visit_id IS NOT NULL")
    )
    op.drop_index("uq_appointment_legacy", table_name="appointment")
    op.drop_index(
        "uq_appointment_doctor_slot",
        table_name="appointment",
        postgresql_where=sa.text("status IN ('scheduled', 'arrived') AND NOT overbooked"),
    )
    op.drop_index("ix_appointment_rebooked_from_id", table_name="appointment")
    op.drop_index("ix_appointment_patient_starts_at", table_name="appointment")
    op.drop_index("ix_appointment_organisation_status_starts_at", table_name="appointment")
    op.drop_index(op.f("ix_appointment_organisation_id"), table_name="appointment")
    op.drop_index("ix_appointment_doctor_local_date", table_name="appointment")
    op.drop_index("ix_appointment_branch_local_date", table_name="appointment")
    op.drop_index(op.f("ix_appointment_branch_id"), table_name="appointment")
    op.drop_table("appointment")
    op.drop_index("uq_doctor_leave_legacy", table_name="doctor_leave")
    op.drop_index(op.f("ix_doctor_leave_organisation_id"), table_name="doctor_leave")
    op.drop_index("ix_doctor_leave_doctor_branch_date_from", table_name="doctor_leave")
    op.drop_index(op.f("ix_doctor_leave_branch_id"), table_name="doctor_leave")
    op.drop_table("doctor_leave")
    op.drop_index("uq_holiday_legacy", table_name="holiday")
    op.drop_index(
        "uq_holiday_branch_date_active", table_name="holiday", postgresql_where=sa.text("is_active")
    )
    op.drop_index(op.f("ix_holiday_organisation_id"), table_name="holiday")
    op.drop_index(op.f("ix_holiday_branch_id"), table_name="holiday")
    op.drop_table("holiday")
