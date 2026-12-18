"""F-06 patients, visits, the patient ledger and patient documents

Migration of F-06-T1 on F-04's fd9f6ab5856b (tech spec #44 §Contracts, migration
``f_06_patients_visits``; task #45): patient (Tbl_Patient, A.2 9.14.1), visit (Tbl_Consultation,
A.2 9.14.2; moved from F-09-T01), patient_ledger (the opening balance, D-36) and patient_document
(Tbl_PatientDocument; the file is a private stored_file, inv#12). Each is branch-owned (inv#2) with
the shared columns and the legacy trace (inv#14). No data: invented patients come from
``seed-synthetic``, real ones only through the migration F-22 (inv#8).

Revision ID: 3c9e4b7a1d52
Revises: fd9f6ab5856b
Create Date: 2026-12-17 14:54:33.046878
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "3c9e4b7a1d52"
down_revision: str | None = "fd9f6ab5856b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "patient",
        sa.Column(
            "patient_number",
            sa.String(length=30),
            nullable=False,
            comment="Unique per organisation; migrated numbers kept (D-04)",
        ),
        sa.Column("title", sa.String(length=20), nullable=True, comment="Mr, Mrs, Ms, Dr, ..."),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column(
            "mobile",
            sa.String(length=20),
            nullable=True,
            comment="Normalised (+91 and 10 digits); required for new patients",
        ),
        sa.Column("alternate_phone", sa.String(length=20), nullable=True, comment="Alternate or emergency"),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column(
            "dob_is_estimated",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="Worked out from an age",
        ),
        sa.Column("gender_id", sa.BigInteger(), nullable=True),
        sa.Column("email", sa.String(length=150), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("country_id", sa.BigInteger(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True, comment="Comments"),
        sa.Column("enquiry_source_id", sa.BigInteger(), nullable=True),
        sa.Column("referral_agent_id", sa.BigInteger(), nullable=True),
        sa.Column("referred_by", sa.String(length=150), nullable=True, comment="Referring person as text"),
        sa.Column("first_visit_date", sa.Date(), nullable=True),
        sa.Column(
            "registered_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "closed_into_id",
            sa.BigInteger(),
            nullable=True,
            comment="Closed as a duplicate of this patient (REQ-REG-009)",
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.BigInteger(), nullable=True),
        sa.Column("closed_reason", sa.String(length=200), nullable=True),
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
            "(closed_into_id IS NULL AND closed_at IS NULL AND closed_by IS NULL AND closed_reason IS NULL)"
            " OR (closed_into_id IS NOT NULL AND closed_at IS NOT NULL)",
            name=op.f("ck_patient_closed_together"),
        ),
        sa.CheckConstraint("closed_into_id <> id", name=op.f("ck_patient_not_closed_into_itself")),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_patient_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["closed_by"], ["app_user.id"], name=op.f("fk_patient_closed_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["closed_into_id"],
            ["patient.id"],
            name=op.f("fk_patient_closed_into_id_patient"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["country_id"], ["country.id"], name=op.f("fk_patient_country_id_country"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_patient_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["enquiry_source_id"],
            ["enquiry_source.id"],
            name=op.f("fk_patient_enquiry_source_id_enquiry_source"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["gender_id"], ["gender.id"], name=op.f("fk_patient_gender_id_gender"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_patient_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["referral_agent_id"],
            ["referral_agent.id"],
            name=op.f("fk_patient_referral_agent_id_referral_agent"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_patient_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient")),
        comment=(
            "Source: Tbl_Patient (A.2 9.14.1); legacy_id <- id; addedby -> created_by; status -> is_active"
        ),
    )
    op.create_index(op.f("ix_patient_branch_id"), "patient", ["branch_id"], unique=False)
    op.create_index("ix_patient_closed_into_id", "patient", ["closed_into_id"], unique=False)
    op.create_index("ix_patient_date_of_birth", "patient", ["organisation_id", "date_of_birth"], unique=False)
    op.create_index("ix_patient_mobile", "patient", ["organisation_id", "mobile"], unique=False)
    op.create_index(op.f("ix_patient_organisation_id"), "patient", ["organisation_id"], unique=False)
    op.create_index(
        "uq_patient_legacy", "patient", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_index("uq_patient_number", "patient", ["organisation_id", "patient_number"], unique=True)
    op.create_table(
        "patient_document",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("stored_file_id", sa.BigInteger(), nullable=False),
        sa.Column("document_type_id", sa.BigInteger(), nullable=True),
        sa.Column("title", sa.String(length=150), nullable=True),
        sa.Column("document_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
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
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_patient_document_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_patient_document_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["document_type_id"],
            ["document_type.id"],
            name=op.f("fk_patient_document_document_type_id_document_type"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_patient_document_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient.id"],
            name=op.f("fk_patient_document_patient_id_patient"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["stored_file_id"],
            ["stored_file.id"],
            name=op.f("fk_patient_document_stored_file_id_stored_file"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_patient_document_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_document")),
        comment="Source: Tbl_PatientDocument (A.2 9.14.12; the file part is stored_file)",
    )
    op.create_index(op.f("ix_patient_document_branch_id"), "patient_document", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_patient_document_organisation_id"), "patient_document", ["organisation_id"], unique=False
    )
    op.create_index(op.f("ix_patient_document_patient_id"), "patient_document", ["patient_id"], unique=False)
    op.create_index(
        "uq_patient_document_legacy",
        "patient_document",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "patient_ledger",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("entry_kind", sa.String(length=20), nullable=False),
        sa.Column(
            "amount", sa.Numeric(precision=12, scale=2), nullable=False, comment="Positive: the patient owes"
        ),
        sa.Column("note", sa.Text(), nullable=True),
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
        sa.CheckConstraint("entry_kind IN ('opening_balance')", name=op.f("ck_patient_ledger_entry_kind")),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_patient_ledger_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_patient_ledger_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_patient_ledger_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patient.id"],
            name=op.f("fk_patient_ledger_patient_id_patient"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_patient_ledger_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_patient_ledger")),
        comment="Source: Tbl_Patient.outstandingamt (D-36), one opening balance per patient",
    )
    op.create_index(op.f("ix_patient_ledger_branch_id"), "patient_ledger", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_patient_ledger_organisation_id"), "patient_ledger", ["organisation_id"], unique=False
    )
    op.create_index(op.f("ix_patient_ledger_patient_id"), "patient_ledger", ["patient_id"], unique=False)
    op.create_index(
        "uq_patient_ledger_legacy",
        "patient_ledger",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_patient_ledger_opening_balance",
        "patient_ledger",
        ["patient_id"],
        unique=True,
        postgresql_where=sa.text("entry_kind = 'opening_balance'"),
    )
    op.create_table(
        "visit",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("visit_number", sa.String(length=30), nullable=False, comment="OP number"),
        sa.Column("visited_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("doctor_id", sa.BigInteger(), nullable=False),
        sa.Column("department_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "appointment_type_id",
            sa.BigInteger(),
            nullable=True,
            comment="Visit type; empty on migrated visits",
        ),
        sa.Column(
            "kind", sa.String(length=20), nullable=True, comment="Medical or Cosmetic (migrated visits)"
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "consultation_fee_due", sa.Numeric(precision=12, scale=2), server_default="0", nullable=False
        ),
        sa.Column(
            "registration_fee_due", sa.Numeric(precision=12, scale=2), server_default="0", nullable=False
        ),
        sa.Column("consultation_fee_note", sa.String(length=30), nullable=True, comment="free_revisit"),
        sa.Column("registration_fee_note", sa.String(length=30), nullable=True, comment="registration_valid"),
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
        sa.CheckConstraint("consultation_fee_due >= 0", name=op.f("ck_visit_consultation_fee_due_range")),
        sa.CheckConstraint("registration_fee_due >= 0", name=op.f("ck_visit_registration_fee_due_range")),
        sa.ForeignKeyConstraint(
            ["appointment_type_id"],
            ["appointment_type.id"],
            name=op.f("fk_visit_appointment_type_id_appointment_type"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_visit_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_visit_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["department.id"],
            name=op.f("fk_visit_department_id_department"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"], ["doctor.id"], name=op.f("fk_visit_doctor_id_doctor"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_visit_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.id"], name=op.f("fk_visit_patient_id_patient"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_visit_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visit")),
        comment=(
            "Source: Tbl_Consultation (A.2 9.14.2); legacy_id <- cid; consaddedby -> created_by; the "
            "charges are amounts due, billed by F-11 (the current application keeps them on the bill)"
        ),
    )
    op.create_index(op.f("ix_visit_branch_id"), "visit", ["branch_id"], unique=False)
    op.create_index("ix_visit_branch_visited_at", "visit", ["branch_id", "visited_at"], unique=False)
    op.create_index("ix_visit_doctor_patient", "visit", ["doctor_id", "patient_id"], unique=False)
    op.create_index(op.f("ix_visit_organisation_id"), "visit", ["organisation_id"], unique=False)
    op.create_index("ix_visit_patient_visited_at", "visit", ["patient_id", "visited_at"], unique=False)
    op.create_index("uq_visit_legacy", "visit", ["legacy_source", "legacy_table", "legacy_id"], unique=True)
    op.create_index("uq_visit_number", "visit", ["branch_id", "visit_number"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_visit_number", table_name="visit")
    op.drop_index("uq_visit_legacy", table_name="visit")
    op.drop_index("ix_visit_patient_visited_at", table_name="visit")
    op.drop_index(op.f("ix_visit_organisation_id"), table_name="visit")
    op.drop_index("ix_visit_doctor_patient", table_name="visit")
    op.drop_index("ix_visit_branch_visited_at", table_name="visit")
    op.drop_index(op.f("ix_visit_branch_id"), table_name="visit")
    op.drop_table("visit")
    op.drop_index(
        "uq_patient_ledger_opening_balance",
        table_name="patient_ledger",
        postgresql_where=sa.text("entry_kind = 'opening_balance'"),
    )
    op.drop_index("uq_patient_ledger_legacy", table_name="patient_ledger")
    op.drop_index(op.f("ix_patient_ledger_patient_id"), table_name="patient_ledger")
    op.drop_index(op.f("ix_patient_ledger_organisation_id"), table_name="patient_ledger")
    op.drop_index(op.f("ix_patient_ledger_branch_id"), table_name="patient_ledger")
    op.drop_table("patient_ledger")
    op.drop_index("uq_patient_document_legacy", table_name="patient_document")
    op.drop_index(op.f("ix_patient_document_patient_id"), table_name="patient_document")
    op.drop_index(op.f("ix_patient_document_organisation_id"), table_name="patient_document")
    op.drop_index(op.f("ix_patient_document_branch_id"), table_name="patient_document")
    op.drop_table("patient_document")
    op.drop_index("uq_patient_number", table_name="patient")
    op.drop_index("uq_patient_legacy", table_name="patient")
    op.drop_index(op.f("ix_patient_organisation_id"), table_name="patient")
    op.drop_index("ix_patient_mobile", table_name="patient")
    op.drop_index("ix_patient_date_of_birth", table_name="patient")
    op.drop_index("ix_patient_closed_into_id", table_name="patient")
    op.drop_index(op.f("ix_patient_branch_id"), table_name="patient")
    op.drop_table("patient")
