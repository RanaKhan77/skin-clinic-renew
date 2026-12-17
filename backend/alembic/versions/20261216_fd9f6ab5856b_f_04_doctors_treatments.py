"""F-04 doctors, branches and weekly timings; treatment categories, treatments, dated rates and
required details

Migration 3 of F-04, on T2's 750b07c3d450 (tech spec #25 §Contracts, tables 27 to 33; task #32):
treatment_category (the shared simple-list columns and the defaults a new treatment takes),
procedure_master, procedure_rate (one active rate per treatment and date), procedure_requirement,
doctor (organisation-owned), doctor_branch and doctor_schedule (branch-owned, inv#2). Each has the
shared columns and the legacy trace (REQ-DM-002, REQ-DM-005). ``app_user.doctor_id`` (F-01, a plain
column until now) becomes a foreign key to ``doctor`` with a partial unique index (one user per
doctor); it holds only nulls today, and adding the key fails loudly if a value has no doctor.
``consent_form_id`` stays a plain column (STUB(F-13)). No data: the current application's doctors
and treatments arrive with F-05 (inv#8).

Revision ID: fd9f6ab5856b
Revises: 750b07c3d450
Create Date: 2026-12-16 19:02:30.941819
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fd9f6ab5856b"
down_revision: str | None = "750b07c3d450"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "treatment_category",
        sa.Column(
            "default_sessions", sa.Integer(), nullable=True, comment="Copied to new treatments (added)"
        ),
        sa.Column(
            "consent_required",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="Copied to new treatments (added)",
        ),
        sa.Column(
            "photos_required",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="Copied to new treatments (added)",
        ),
        sa.Column(
            "consent_form_id", sa.BigInteger(), nullable=True, comment="Reserved for the consent form (F-13)"
        ),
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
        sa.CheckConstraint("default_sessions > 0", name=op.f("ck_treatment_category_default_sessions_range")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_treatment_category_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_treatment_category_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_treatment_category_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_treatment_category")),
        comment="No source table: added (A.1 9.13.6); assigned to each treatment by the migration (DM-Q-04)",
    )
    op.create_index(
        op.f("ix_treatment_category_organisation_id"), "treatment_category", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_treatment_category_code",
        "treatment_category",
        ["organisation_id", sa.literal_column("lower(code)")],
        unique=True,
        postgresql_where=sa.text("code IS NOT NULL"),
    )
    op.create_index(
        "uq_treatment_category_legacy",
        "treatment_category",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_treatment_category_name",
        "treatment_category",
        ["organisation_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_index(
        "uq_treatment_category_system_code",
        "treatment_category",
        ["organisation_id", "system_code"],
        unique=True,
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.create_table(
        "procedure_master",
        sa.Column("code", sa.String(length=30), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("treatment_category_id", sa.BigInteger(), nullable=True, comment="(added; DM-Q-04)"),
        sa.Column(
            "clinical_type",
            sa.String(length=10),
            nullable=False,
            comment="medical or cosmetic; not the treatment category",
        ),
        sa.Column("tax_rate_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "is_clinical",
            sa.Boolean(),
            server_default="true",
            nullable=False,
            comment="Off for entries that record money, not treatment: no journeys (added)",
        ),
        sa.Column("hsn_sac", sa.String(length=20), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("default_sessions", sa.Integer(), nullable=True, comment="(added)"),
        sa.Column(
            "consent_required", sa.Boolean(), server_default="false", nullable=False, comment="(added)"
        ),
        sa.Column(
            "consent_form_id", sa.BigInteger(), nullable=True, comment="Reserved for the consent form (F-13)"
        ),
        sa.Column("photos_required", sa.Boolean(), server_default="false", nullable=False, comment="(added)"),
        sa.Column(
            "payment_before_queue",
            sa.Boolean(),
            nullable=True,
            comment="Empty: the setting (REQ-PRC-007) (added)",
        ),
        sa.Column("package_validity_months", sa.Integer(), nullable=True, comment="REQ-PRC-008 (added)"),
        sa.Column("room", sa.String(length=60), nullable=True, comment="(added)"),
        sa.Column("machine", sa.String(length=60), nullable=True, comment="(added)"),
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
        sa.CheckConstraint(
            "clinical_type IN ('medical', 'cosmetic')", name=op.f("ck_procedure_master_clinical_type")
        ),
        sa.CheckConstraint("default_sessions > 0", name=op.f("ck_procedure_master_default_sessions_range")),
        sa.CheckConstraint("duration_minutes > 0", name=op.f("ck_procedure_master_duration_range")),
        sa.CheckConstraint(
            "package_validity_months > 0", name=op.f("ck_procedure_master_package_validity_range")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_procedure_master_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_procedure_master_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tax_rate_id"],
            ["tax_rate.id"],
            name=op.f("fk_procedure_master_tax_rate_id_tax_rate"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["treatment_category_id"],
            ["treatment_category.id"],
            name=op.f("fk_procedure_master_treatment_category_id_treatment_category"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_procedure_master_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_procedure_master")),
        comment="Source: tbl_Treatment; legacy_id <- tid; tcost -> procedure_rate; treatments deleted in the "
        "current application load inactive from their old procedure lines",
    )
    op.create_index(
        op.f("ix_procedure_master_organisation_id"), "procedure_master", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_procedure_master_code",
        "procedure_master",
        ["organisation_id", sa.literal_column("lower(code)")],
        unique=True,
        postgresql_where=sa.text("code IS NOT NULL"),
    )
    op.create_index(
        "uq_procedure_master_legacy",
        "procedure_master",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_procedure_master_name",
        "procedure_master",
        ["organisation_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_table(
        "procedure_rate",
        sa.Column("procedure_master_id", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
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
        sa.CheckConstraint("amount >= 0", name=op.f("ck_procedure_rate_amount_range")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_procedure_rate_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_procedure_rate_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["procedure_master_id"],
            ["procedure_master.id"],
            name=op.f("fk_procedure_rate_procedure_master_id_procedure_master"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_procedure_rate_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_procedure_rate")),
        comment="Source: tbl_Treatment.tcost, the current rate, effective from the cutover date",
    )
    op.create_index(
        op.f("ix_procedure_rate_organisation_id"), "procedure_rate", ["organisation_id"], unique=False
    )
    op.create_index(
        op.f("ix_procedure_rate_procedure_master_id"), "procedure_rate", ["procedure_master_id"], unique=False
    )
    op.create_index(
        "uq_procedure_rate_date",
        "procedure_rate",
        ["procedure_master_id", "effective_from"],
        unique=True,
        postgresql_where=sa.text("is_active IS true"),
    )
    op.create_index(
        "uq_procedure_rate_legacy",
        "procedure_rate",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "procedure_requirement",
        sa.Column("procedure_master_id", sa.BigInteger(), nullable=False),
        sa.Column("label", sa.String(length=150), nullable=False),
        sa.Column(
            "detail_type", sa.String(length=10), nullable=False, comment="text, number, choice or photo"
        ),
        sa.Column("required", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=True),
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
        sa.CheckConstraint(
            "detail_type IN ('text', 'number', 'choice', 'photo')",
            name=op.f("ck_procedure_requirement_detail_type"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_procedure_requirement_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_procedure_requirement_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["procedure_master_id"],
            ["procedure_master.id"],
            name=op.f("fk_procedure_requirement_procedure_master_id_procedure_master"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_procedure_requirement_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_procedure_requirement")),
        comment="No source table: added (A.1 9.13.6 required details; Open architecture decision 4)",
    )
    op.create_index(
        op.f("ix_procedure_requirement_organisation_id"),
        "procedure_requirement",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_procedure_requirement_procedure_master_id"),
        "procedure_requirement",
        ["procedure_master_id"],
        unique=False,
    )
    op.create_index(
        "uq_procedure_requirement_label",
        "procedure_requirement",
        ["procedure_master_id", sa.literal_column("lower(label)")],
        unique=True,
        postgresql_where=sa.text("is_active IS true"),
    )
    op.create_index(
        "uq_procedure_requirement_legacy",
        "procedure_requirement",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "doctor",
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("designation", sa.String(length=150), nullable=True),
        sa.Column("department_id", sa.BigInteger(), nullable=True),
        sa.Column("consultation_fee", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("free_consultation_days", sa.Integer(), nullable=True, comment="Free revisit period"),
        sa.Column("registration_fee", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("registration_validity_days", sa.Integer(), nullable=True),
        sa.Column("consultation_commission_pct", sa.Numeric(precision=7, scale=3), nullable=True),
        sa.Column("procedure_commission_pct", sa.Numeric(precision=7, scale=3), nullable=True),
        sa.Column(
            "registration_number",
            sa.String(length=60),
            nullable=True,
            comment="Printed on prescriptions (added)",
        ),
        sa.Column(
            "qualification", sa.String(length=150), nullable=True, comment="Printed on prescriptions (added)"
        ),
        sa.Column("photo_file_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "signature_file_id", sa.BigInteger(), nullable=True, comment="Printed on prescriptions (added)"
        ),
        sa.Column(
            "slot_minutes",
            sa.Integer(),
            nullable=True,
            comment="Empty: the setting appointments.slot_minutes (added)",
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
        sa.CheckConstraint(
            "consultation_commission_pct BETWEEN 0 AND 100",
            name=op.f("ck_doctor_consultation_commission_range"),
        ),
        sa.CheckConstraint("consultation_fee >= 0", name=op.f("ck_doctor_consultation_fee_range")),
        sa.CheckConstraint(
            "free_consultation_days >= 0", name=op.f("ck_doctor_free_consultation_days_range")
        ),
        sa.CheckConstraint(
            "procedure_commission_pct BETWEEN 0 AND 100", name=op.f("ck_doctor_procedure_commission_range")
        ),
        sa.CheckConstraint("registration_fee >= 0", name=op.f("ck_doctor_registration_fee_range")),
        sa.CheckConstraint(
            "registration_validity_days >= 0", name=op.f("ck_doctor_registration_validity_days_range")
        ),
        sa.CheckConstraint("slot_minutes > 0", name=op.f("ck_doctor_slot_minutes_range")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["app_user.id"], name=op.f("fk_doctor_created_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["department.id"],
            name=op.f("fk_doctor_department_id_department"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_doctor_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["photo_file_id"],
            ["stored_file.id"],
            name=op.f("fk_doctor_photo_file_id_stored_file"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["signature_file_id"],
            ["stored_file.id"],
            name=op.f("fk_doctor_signature_file_id_stored_file"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["app_user.id"], name=op.f("fk_doctor_updated_by_app_user"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_doctor")),
        comment="Source: Tbl_Doctor; legacy_id <- id; addedby, addedon -> created_by, created_at; "
        "branchid -> doctor_branch; the user is linked by app_user.doctor_id (tbl_Login.docid)",
    )
    op.create_index(op.f("ix_doctor_organisation_id"), "doctor", ["organisation_id"], unique=False)
    op.create_index(
        "uq_doctor_name",
        "doctor",
        ["organisation_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_index("uq_doctor_legacy", "doctor", ["legacy_source", "legacy_table", "legacy_id"], unique=True)
    op.create_table(
        "doctor_branch",
        sa.Column("doctor_id", sa.BigInteger(), nullable=False),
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
            ["branch_id"], ["branch.id"], name=op.f("fk_doctor_branch_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_doctor_branch_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"], ["doctor.id"], name=op.f("fk_doctor_branch_doctor_id_doctor"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_doctor_branch_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_doctor_branch_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_doctor_branch")),
        sa.UniqueConstraint("doctor_id", "branch_id", name=op.f("uq_doctor_branch_doctor_id_branch_id")),
        comment="Source: Tbl_Doctor.branchid (one link per doctor in the current application)",
    )
    op.create_index(op.f("ix_doctor_branch_branch_id"), "doctor_branch", ["branch_id"], unique=False)
    op.create_index(op.f("ix_doctor_branch_doctor_id"), "doctor_branch", ["doctor_id"], unique=False)
    op.create_index(
        op.f("ix_doctor_branch_organisation_id"), "doctor_branch", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_doctor_branch_legacy",
        "doctor_branch",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "doctor_schedule",
        sa.Column("doctor_id", sa.BigInteger(), nullable=False),
        sa.Column("weekday", sa.SmallInteger(), nullable=False, comment="0 Monday to 6 Sunday"),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("slot_minutes", sa.Integer(), nullable=True, comment="Empty: the doctor's slot length"),
        sa.Column("break_start", sa.Time(), nullable=True, comment="(added)"),
        sa.Column("break_end", sa.Time(), nullable=True, comment="(added)"),
        sa.Column("valid_from", sa.Date(), nullable=True, comment="(added)"),
        sa.Column("valid_to", sa.Date(), nullable=True, comment="(added)"),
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
            "(break_start IS NULL AND break_end IS NULL) OR (break_start IS NOT NULL AND break_end IS NOT "
            "NULL AND start_time <= break_start AND break_start < break_end AND break_end <= end_time)",
            name=op.f("ck_doctor_schedule_break_inside"),
        ),
        sa.CheckConstraint("slot_minutes > 0", name=op.f("ck_doctor_schedule_slot_minutes_range")),
        sa.CheckConstraint("start_time < end_time", name=op.f("ck_doctor_schedule_times")),
        sa.CheckConstraint("valid_to >= valid_from", name=op.f("ck_doctor_schedule_valid_dates")),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name=op.f("ck_doctor_schedule_weekday_range")),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_doctor_schedule_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_doctor_schedule_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"],
            ["doctor.id"],
            name=op.f("fk_doctor_schedule_doctor_id_doctor"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_doctor_schedule_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_doctor_schedule_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_doctor_schedule")),
        comment="Source: Tbl_AppointmentSettings; legacy_id <- id; starttime, endtime: the time part only "
        "(the stored date is a placeholder)",
    )
    op.create_index(op.f("ix_doctor_schedule_branch_id"), "doctor_schedule", ["branch_id"], unique=False)
    op.create_index(op.f("ix_doctor_schedule_doctor_id"), "doctor_schedule", ["doctor_id"], unique=False)
    op.create_index(
        op.f("ix_doctor_schedule_organisation_id"), "doctor_schedule", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_doctor_schedule_legacy",
        "doctor_schedule",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_app_user_doctor_id",
        "app_user",
        ["doctor_id"],
        unique=True,
        postgresql_where=sa.text("doctor_id IS NOT NULL"),
    )
    op.create_foreign_key(
        op.f("fk_app_user_doctor_id_doctor"), "app_user", "doctor", ["doctor_id"], ["id"], ondelete="RESTRICT"
    )


T3_TABLES = (
    "treatment_category",
    "procedure_master",
    "procedure_rate",
    "procedure_requirement",
    "doctor",
    "doctor_branch",
    "doctor_schedule",
)


def downgrade() -> None:
    # The column stays, as F-01 had it; dropping a table drops its indexes and constraints.
    op.drop_constraint(op.f("fk_app_user_doctor_id_doctor"), "app_user", type_="foreignkey")
    op.drop_index("uq_app_user_doctor_id", table_name="app_user")
    for table in reversed(T3_TABLES):
        op.drop_table(table)
