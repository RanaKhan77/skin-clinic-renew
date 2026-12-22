"""F-11 bills, lines, versions, payments, allocations, refunds, expense heads, expenses, day closes and prints

Migration of F-11-T1 (tech spec #95 §Contracts, migration ``f_11_billing``; task #96) on F-14's
332107916db9: re-pointed at Verify, because F-14 was released first. It is the only migration of F-11;
F-11-T2 to T8 add none.

- ``bill`` (one active consultation bill per visit: ``uq_bill_consultation_visit``; ``total = net +
  round_off``, ``refunded <= allocated``, ``allocated - refunded <= total``; the cancel columns set
  together), ``bill_line`` (amounts that add up, the discount within the gross), ``bill_version``
  (append-only), ``payment`` (``allocated <= amount``), ``payment_mode_line``, ``payment_allocation``,
  ``refund``, ``expense_head`` (an organisation-wide master), ``expense``, ``day_close`` (one active close
  per branch and day: ``uq_day_close_branch_date``; the reopen columns set together) and
  ``document_print`` (one row per copy).
- ``patient_ledger``: the entry kinds widened to the bill, edit, cancel, payment and refund postings, with
  ``bill_id``, ``payment_id`` and ``refund_id`` and a check that each kind links exactly its record.
- ``payment_mode.needs_reference``.

Every table has the shared columns, ``version`` and the legacy trace (inv#14); every foreign key is
``ON DELETE RESTRICT``. No data is written (inv#4, inv#8): the locked bill categories and their series
come from ``ensure_system_values``. The downgrade drops the eleven tables and the new columns and
restores the ledger's kind check (development and test only; after real use F-11 is fixed forward,
inv#5).

Revision ID: 45f05bdadd35
Revises: 332107916db9
Create Date: 2026-12-21 08:27:48.369465
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "45f05bdadd35"
down_revision: str | None = "332107916db9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "entry_kind IN ('opening_balance')"
NEW_KINDS = "entry_kind IN ('opening_balance', 'bill', 'bill_adjust', 'bill_cancel', 'payment', 'refund')"
REFERENCE = (
    "(entry_kind = 'opening_balance' AND bill_id IS NULL AND payment_id IS NULL AND refund_id IS NULL)"
    " OR (entry_kind IN ('bill', 'bill_adjust', 'bill_cancel') AND bill_id IS NOT NULL"
    " AND payment_id IS NULL AND refund_id IS NULL)"
    " OR (entry_kind = 'payment' AND payment_id IS NOT NULL AND bill_id IS NULL AND refund_id IS NULL)"
    " OR (entry_kind = 'refund' AND refund_id IS NOT NULL AND bill_id IS NULL AND payment_id IS NULL)"
)


def upgrade() -> None:
    op.create_table(
        "expense_head",
        sa.Column("type", sa.String(length=60), nullable=True, comment="Kind of expense"),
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
            name=op.f("fk_expense_head_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_expense_head_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_expense_head_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense_head")),
        comment=(
            "Source: tbl_ExpenseHead (A.1 9.13.12); legacy_id <- id; branchid archived: heads are "
            "organisation-wide"
        ),
    )
    op.create_index(
        op.f("ix_expense_head_organisation_id"), "expense_head", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_expense_head_code",
        "expense_head",
        ["organisation_id", sa.literal_column("lower(code)")],
        unique=True,
        postgresql_where=sa.text("code IS NOT NULL"),
    )
    op.create_index(
        "uq_expense_head_legacy", "expense_head", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_index(
        "uq_expense_head_name",
        "expense_head",
        ["organisation_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_index(
        "uq_expense_head_system_code",
        "expense_head",
        ["organisation_id", "system_code"],
        unique=True,
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.create_table(
        "document_print",
        sa.Column("document_kind", sa.String(length=30), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("copy_number", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(length=10), nullable=False, comment="print or download"),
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
            (
                "document_kind IN ('consultation_bill', 'procedure_bill', 'consolidated_bill', "
                "'receipt', 'refund_note', 'day_close')"
            ),
            name=op.f("ck_document_print_document_kind"),
        ),
        sa.CheckConstraint("purpose IN ('print', 'download')", name=op.f("ck_document_print_purpose")),
        sa.CheckConstraint("copy_number >= 1", name=op.f("ck_document_print_copy_number_range")),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_document_print_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_document_print_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_document_print_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_document_print_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_print")),
        comment="Added (F-11; REQ-PRT-008)",
    )
    op.create_index(op.f("ix_document_print_branch_id"), "document_print", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_document_print_organisation_id"), "document_print", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_document_print_copy",
        "document_print",
        ["organisation_id", "document_kind", "document_id", "copy_number"],
        unique=True,
    )
    op.create_index(
        "uq_document_print_legacy",
        "document_print",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "expense",
        sa.Column("expense_head_id", sa.BigInteger(), nullable=False),
        sa.Column("spent_on", sa.Date(), nullable=False, comment="The branch's date"),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("payment_mode_id", sa.BigInteger(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("deactivate_reason", sa.String(length=500), nullable=True, comment="Set when removed"),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_expense_amount_range")),
        sa.CheckConstraint(
            "is_active OR deactivate_reason IS NOT NULL", name=op.f("ck_expense_removed_with_reason")
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_expense_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_expense_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["expense_head_id"],
            ["expense_head.id"],
            name=op.f("fk_expense_expense_head_id_expense_head"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_expense_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_mode_id"],
            ["payment_mode.id"],
            name=op.f("fk_expense_payment_mode_id_payment_mode"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_expense_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expense")),
        comment="Added (F-11; Master PRD §12 4.13)",
    )
    op.create_index(op.f("ix_expense_branch_id"), "expense", ["branch_id"], unique=False)
    op.create_index("ix_expense_branch_spent_on", "expense", ["branch_id", "spent_on"], unique=False)
    op.create_index(op.f("ix_expense_organisation_id"), "expense", ["organisation_id"], unique=False)
    op.create_index(
        "uq_expense_legacy", "expense", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "day_close",
        sa.Column("business_date", sa.Date(), nullable=False, comment="The branch's date closed"),
        sa.Column("status", sa.String(length=20), server_default="closed", nullable=False),
        sa.Column("opening_cash", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("opening_source", sa.String(length=10), nullable=False, comment="entered or carried"),
        sa.Column("collected", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("refunded", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("expenses", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("expected_cash", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("counted_cash", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "difference", sa.Numeric(precision=12, scale=2), nullable=False, comment="counted - expected"
        ),
        sa.Column(
            "by_mode",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="Collections, refunds and expenses by mode, as decimal strings",
        ),
        sa.Column("difference_reason", sa.String(length=500), nullable=True),
        sa.Column("reopen_reason", sa.String(length=500), nullable=True),
        sa.Column("reopened_by", sa.BigInteger(), nullable=True),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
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
            (
                "(status = 'reopened') = (reopen_reason IS NOT NULL) AND (status = 'reopened') = "
                "(reopened_by IS NOT NULL) AND (status = 'reopened') = (reopened_at IS NOT NULL)"
            ),
            name=op.f("ck_day_close_reopened_together"),
        ),
        sa.CheckConstraint(
            "opening_source IN ('entered', 'carried')", name=op.f("ck_day_close_opening_source")
        ),
        sa.CheckConstraint("status IN ('closed', 'reopened')", name=op.f("ck_day_close_status")),
        sa.CheckConstraint(
            "difference = 0 OR difference_reason IS NOT NULL", name=op.f("ck_day_close_difference_reason")
        ),
        sa.CheckConstraint(
            "opening_cash >= 0 AND collected >= 0 AND refunded >= 0 AND expenses >= 0 AND counted_cash >= 0",
            name=op.f("ck_day_close_amounts_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_day_close_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_day_close_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_day_close_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reopened_by"],
            ["app_user.id"],
            name=op.f("fk_day_close_reopened_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_day_close_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_day_close")),
        comment="Added (F-11; Master PRD §12 4.13)",
    )
    op.create_index("ix_day_close_branch_date", "day_close", ["branch_id", "business_date"], unique=False)
    op.create_index(op.f("ix_day_close_branch_id"), "day_close", ["branch_id"], unique=False)
    op.create_index(op.f("ix_day_close_organisation_id"), "day_close", ["organisation_id"], unique=False)
    op.create_index(
        "uq_day_close_branch_date",
        "day_close",
        ["branch_id", "business_date"],
        unique=True,
        postgresql_where=sa.text("status = 'closed'"),
    )
    op.create_index(
        "uq_day_close_legacy", "day_close", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "payment",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("receipt_number", sa.String(length=100), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False, comment="The branch's date"),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "allocated_amount",
            sa.Numeric(precision=12, scale=2),
            server_default="0",
            nullable=False,
            comment="Applied to bills; the rest is on account",
        ),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("origin", sa.String(length=20), server_default="clinic", nullable=False),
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
        sa.CheckConstraint("origin IN ('clinic', 'migration')", name=op.f("ck_payment_origin")),
        sa.CheckConstraint("allocated_amount <= amount", name=op.f("ck_payment_allocated_within_amount")),
        sa.CheckConstraint("allocated_amount >= 0", name=op.f("ck_payment_allocated_range")),
        sa.CheckConstraint("amount > 0", name=op.f("ck_payment_amount_range")),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_payment_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_payment_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_payment_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.id"], name=op.f("fk_payment_patient_id_patient"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_payment_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment")),
        sa.UniqueConstraint("branch_id", "receipt_number", name=op.f("uq_payment_branch_id_receipt_number")),
        comment="Source: Tbl_PaymentDetails BillSettle and PaymentEntry rows (A.2 9.14.8); legacy_id <- id",
    )
    op.create_index(op.f("ix_payment_branch_id"), "payment", ["branch_id"], unique=False)
    op.create_index("ix_payment_branch_paid_on", "payment", ["branch_id", "paid_on"], unique=False)
    op.create_index(op.f("ix_payment_organisation_id"), "payment", ["organisation_id"], unique=False)
    op.create_index("ix_payment_patient_id", "payment", ["patient_id"], unique=False)
    op.create_index(
        "uq_payment_legacy", "payment", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "bill",
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "visit_id",
            sa.BigInteger(),
            nullable=True,
            comment="Empty only for a bill loaded by the migration",
        ),
        sa.Column("bill_category_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "kind", sa.String(length=20), nullable=False, comment="The category's locked code copied at save"
        ),
        sa.Column("bill_number", sa.String(length=100), nullable=False),
        sa.Column("bill_date", sa.Date(), nullable=False, comment="The branch's date at save"),
        sa.Column("billed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("doctor_id", sa.BigInteger(), nullable=True),
        sa.Column("department_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "payment_head_id", sa.BigInteger(), nullable=True, comment="A department marked as a payment head"
        ),
        sa.Column("gross", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("discount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("taxable", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("cgst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("sgst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("igst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("cess", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "net", sa.Numeric(precision=12, scale=2), nullable=False, comment="The sum of the line amounts"
        ),
        sa.Column("round_off", sa.Numeric(precision=12, scale=2), nullable=False, comment="total - net"),
        sa.Column(
            "total",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            comment="To the rupee by billing.rounding",
        ),
        sa.Column("allocated_amount", sa.Numeric(precision=12, scale=2), server_default="0", nullable=False),
        sa.Column("refunded_amount", sa.Numeric(precision=12, scale=2), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="unpaid", nullable=False),
        sa.Column("settled_by", sa.BigInteger(), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("edited_by", sa.BigInteger(), nullable=True),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("edit_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cancel_reason", sa.String(length=500), nullable=True),
        sa.Column("cancelled_by", sa.BigInteger(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "origin",
            sa.String(length=20),
            server_default="clinic",
            nullable=False,
            comment="clinic or migration",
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
            "kind IN ('consultation', 'procedure', 'pharmacy', 'package', 'other')", name=op.f("ck_bill_kind")
        ),
        sa.CheckConstraint(
            (
                "origin = 'migration' OR ((status = 'cancelled') = (cancel_reason IS NOT NULL) AND "
                "(status = 'cancelled') = (cancelled_by IS NOT NULL) AND (status = 'cancelled') = "
                "(cancelled_at IS NOT NULL))"
            ),
            name=op.f("ck_bill_cancelled_together"),
        ),
        sa.CheckConstraint(
            "origin = 'migration' OR total = net + round_off",
            name=op.f("ck_bill_total_is_net_plus_round_off"),
        ),
        sa.CheckConstraint(
            "origin = 'migration' OR visit_id IS NOT NULL", name=op.f("ck_bill_visit_unless_migration")
        ),
        sa.CheckConstraint("origin IN ('clinic', 'migration')", name=op.f("ck_bill_origin")),
        sa.CheckConstraint(
            "status IN ('unpaid', 'part_paid', 'paid', 'cancelled')", name=op.f("ck_bill_status")
        ),
        sa.CheckConstraint(
            "allocated_amount - refunded_amount <= total", name=op.f("ck_bill_received_within_total")
        ),
        sa.CheckConstraint("edit_count >= 0", name=op.f("ck_bill_edit_count_range")),
        sa.CheckConstraint(
            (
                "gross >= 0 AND discount >= 0 AND taxable >= 0 AND cgst >= 0 AND sgst >= 0 AND igst >= "
                "0 AND cess >= 0 AND net >= 0 AND total >= 0 AND allocated_amount >= 0 AND "
                "refunded_amount >= 0"
            ),
            name=op.f("ck_bill_amounts_not_negative"),
        ),
        sa.CheckConstraint(
            "refunded_amount <= allocated_amount", name=op.f("ck_bill_refunded_within_allocated")
        ),
        sa.ForeignKeyConstraint(
            ["bill_category_id"],
            ["bill_category.id"],
            name=op.f("fk_bill_bill_category_id_bill_category"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_bill_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by"], ["app_user.id"], name=op.f("fk_bill_cancelled_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_bill_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["department_id"],
            ["department.id"],
            name=op.f("fk_bill_department_id_department"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"], ["doctor.id"], name=op.f("fk_bill_doctor_id_doctor"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["edited_by"], ["app_user.id"], name=op.f("fk_bill_edited_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_bill_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.id"], name=op.f("fk_bill_patient_id_patient"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["payment_head_id"],
            ["department.id"],
            name=op.f("fk_bill_payment_head_id_department"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["settled_by"], ["app_user.id"], name=op.f("fk_bill_settled_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_bill_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["visit_id"], ["visit.id"], name=op.f("fk_bill_visit_id_visit"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bill")),
        sa.UniqueConstraint("branch_id", "bill_number", name=op.f("uq_bill_branch_id_bill_number")),
        comment=(
            "Source: Tbl_PatientBills (A.2 9.14.6); legacy_id <- autoid; addedby, addedon -> "
            "created_by, created_at"
        ),
    )
    op.create_index("ix_bill_branch_date", "bill", ["branch_id", "bill_date"], unique=False)
    op.create_index(op.f("ix_bill_branch_id"), "bill", ["branch_id"], unique=False)
    op.create_index(
        "ix_bill_open",
        "bill",
        ["branch_id", "bill_date"],
        unique=False,
        postgresql_where=sa.text("status IN ('unpaid', 'part_paid')"),
    )
    op.create_index(op.f("ix_bill_organisation_id"), "bill", ["organisation_id"], unique=False)
    op.create_index("ix_bill_patient_date", "bill", ["patient_id", "bill_date"], unique=False)
    op.create_index("ix_bill_visit_id", "bill", ["visit_id"], unique=False)
    op.create_index(
        "uq_bill_consultation_visit",
        "bill",
        ["visit_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'consultation' AND status <> 'cancelled' AND is_active"),
    )
    op.create_index("uq_bill_legacy", "bill", ["legacy_source", "legacy_table", "legacy_id"], unique=True)
    op.create_table(
        "payment_mode_line",
        sa.Column("payment_id", sa.BigInteger(), nullable=False),
        sa.Column("payment_mode_id", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("reference", sa.String(length=60), nullable=True, comment="Card: last four digits"),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_payment_mode_line_amount_range")),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_payment_mode_line_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_payment_mode_line_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_payment_mode_line_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payment.id"],
            name=op.f("fk_payment_mode_line_payment_id_payment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_mode_id"],
            ["payment_mode.id"],
            name=op.f("fk_payment_mode_line_payment_mode_id_payment_mode"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_payment_mode_line_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_mode_line")),
        comment="Source: Tbl_PaymentDetails.mode, cardno (A.2 9.14.8)",
    )
    op.create_index(op.f("ix_payment_mode_line_branch_id"), "payment_mode_line", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_payment_mode_line_organisation_id"), "payment_mode_line", ["organisation_id"], unique=False
    )
    op.create_index(
        op.f("ix_payment_mode_line_payment_id"), "payment_mode_line", ["payment_id"], unique=False
    )
    op.create_index(
        op.f("ix_payment_mode_line_payment_mode_id"), "payment_mode_line", ["payment_mode_id"], unique=False
    )
    op.create_index(
        "uq_payment_mode_line_legacy",
        "payment_mode_line",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "bill_line",
        sa.Column("bill_id", sa.BigInteger(), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False, comment="1, 2, 3 ... within the bill"),
        sa.Column("item_kind", sa.String(length=20), nullable=False),
        sa.Column("procedure_master_id", sa.BigInteger(), nullable=True),
        sa.Column("doctor_id", sa.BigInteger(), nullable=True, comment="Fee lines: the doctor"),
        sa.Column("item_name", sa.String(length=150), nullable=False, comment="Name at save"),
        sa.Column("hsn_sac", sa.String(length=20), nullable=True, comment="HSN/SAC at save"),
        sa.Column("clinical_type", sa.String(length=20), nullable=True, comment="Medical or Cosmetic"),
        sa.Column("tax_rate_id", sa.BigInteger(), nullable=True),
        sa.Column("cgst_pct", sa.Numeric(precision=7, scale=3), server_default="0", nullable=False),
        sa.Column("sgst_pct", sa.Numeric(precision=7, scale=3), server_default="0", nullable=False),
        sa.Column("igst_pct", sa.Numeric(precision=7, scale=3), server_default="0", nullable=False),
        sa.Column("cess_pct", sa.Numeric(precision=7, scale=3), server_default="0", nullable=False),
        sa.Column("entry_mode", sa.String(length=10), server_default="exclusive", nullable=False),
        sa.Column("rate", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), server_default="1", nullable=False),
        sa.Column("gross", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("discount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "discount_pct",
            sa.Numeric(precision=7, scale=3),
            nullable=True,
            comment="A manual or corporate percent",
        ),
        sa.Column("corporate_discount_id", sa.BigInteger(), nullable=True),
        sa.Column("corporate_discount_name", sa.String(length=150), nullable=True, comment="Name at save"),
        sa.Column("taxable", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("cgst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("sgst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("igst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("cess", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("comment", sa.String(length=500), nullable=True),
        sa.Column("journey_id", sa.BigInteger(), nullable=True),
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
        sa.CheckConstraint("entry_mode IN ('exclusive', 'inclusive')", name=op.f("ck_bill_line_entry_mode")),
        sa.CheckConstraint(
            "item_kind IN ('registration', 'consultation', 'procedure', 'package', 'medicine')",
            name=op.f("ck_bill_line_item_kind"),
        ),
        sa.CheckConstraint(
            "amount = taxable + cgst + sgst + igst + cess", name=op.f("ck_bill_line_amount_adds_up")
        ),
        sa.CheckConstraint(
            (
                "cgst_pct BETWEEN 0 AND 100 AND sgst_pct BETWEEN 0 AND 100 AND igst_pct BETWEEN 0 AND "
                "100 AND cess_pct BETWEEN 0 AND 100 AND (discount_pct IS NULL OR discount_pct BETWEEN "
                "0 AND 100)"
            ),
            name=op.f("ck_bill_line_percent_range"),
        ),
        sa.CheckConstraint("discount <= gross", name=op.f("ck_bill_line_discount_within_gross")),
        sa.CheckConstraint(
            (
                "gross >= 0 AND discount >= 0 AND taxable >= 0 AND cgst >= 0 AND sgst >= 0 AND igst >= "
                "0 AND cess >= 0 AND amount >= 0 AND (rate IS NULL OR rate >= 0)"
            ),
            name=op.f("ck_bill_line_amounts_not_negative"),
        ),
        sa.CheckConstraint("line_no >= 1", name=op.f("ck_bill_line_line_no_range")),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_bill_line_quantity_range")),
        sa.ForeignKeyConstraint(
            ["bill_id"], ["bill.id"], name=op.f("fk_bill_line_bill_id_bill"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_bill_line_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["corporate_discount_id"],
            ["corporate_discount.id"],
            name=op.f("fk_bill_line_corporate_discount_id_corporate_discount"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_bill_line_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"], ["doctor.id"], name=op.f("fk_bill_line_doctor_id_doctor"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["journey_id"],
            ["treatment_journey.id"],
            name=op.f("fk_bill_line_journey_id_treatment_journey"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_bill_line_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["procedure_master_id"],
            ["procedure_master.id"],
            name=op.f("fk_bill_line_procedure_master_id_procedure_master"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tax_rate_id"],
            ["tax_rate.id"],
            name=op.f("fk_bill_line_tax_rate_id_tax_rate"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_bill_line_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bill_line")),
        comment=(
            "Source: Tbl_OPTreatment (A.2 9.14.5) and the tax fields of Tbl_PatientBills (9.14.6); "
            "legacy_id <- id"
        ),
    )
    op.create_index("ix_bill_line_bill_id", "bill_line", ["bill_id"], unique=False)
    op.create_index(op.f("ix_bill_line_branch_id"), "bill_line", ["branch_id"], unique=False)
    op.create_index("ix_bill_line_journey_id", "bill_line", ["journey_id"], unique=False)
    op.create_index(op.f("ix_bill_line_organisation_id"), "bill_line", ["organisation_id"], unique=False)
    op.create_index("ix_bill_line_procedure_master_id", "bill_line", ["procedure_master_id"], unique=False)
    op.create_index(
        "uq_bill_line_legacy", "bill_line", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "bill_version",
        sa.Column("bill_id", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False, comment="1, 2, 3 ... within the bill"),
        sa.Column(
            "snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            comment="The bill and its lines before the edit; amounts as decimal strings",
        ),
        sa.Column("reason", sa.String(length=500), nullable=False),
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
        sa.CheckConstraint("number >= 1", name=op.f("ck_bill_version_number_range")),
        sa.ForeignKeyConstraint(
            ["bill_id"], ["bill.id"], name=op.f("fk_bill_version_bill_id_bill"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_bill_version_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_bill_version_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_bill_version_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_bill_version_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bill_version")),
        sa.UniqueConstraint("bill_id", "number", name=op.f("uq_bill_version_bill_id_number")),
        comment="Added (F-11); append-only",
    )
    op.create_index(op.f("ix_bill_version_branch_id"), "bill_version", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_bill_version_organisation_id"), "bill_version", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_bill_version_legacy", "bill_version", ["legacy_source", "legacy_table", "legacy_id"], unique=True
    )
    op.create_table(
        "payment_allocation",
        sa.Column("payment_id", sa.BigInteger(), nullable=False),
        sa.Column("bill_id", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("allocated_on", sa.Date(), nullable=False, comment="The branch's date"),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_payment_allocation_amount_range")),
        sa.ForeignKeyConstraint(
            ["bill_id"], ["bill.id"], name=op.f("fk_payment_allocation_bill_id_bill"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_payment_allocation_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_payment_allocation_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_payment_allocation_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payment.id"],
            name=op.f("fk_payment_allocation_payment_id_payment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_payment_allocation_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_allocation")),
        comment="Source: Tbl_PaymentDetails.billno (A.2 9.14.8)",
    )
    op.create_index(op.f("ix_payment_allocation_bill_id"), "payment_allocation", ["bill_id"], unique=False)
    op.create_index(
        op.f("ix_payment_allocation_branch_id"), "payment_allocation", ["branch_id"], unique=False
    )
    op.create_index(
        op.f("ix_payment_allocation_organisation_id"), "payment_allocation", ["organisation_id"], unique=False
    )
    op.create_index(
        op.f("ix_payment_allocation_payment_id"), "payment_allocation", ["payment_id"], unique=False
    )
    op.create_index(
        "uq_payment_allocation_legacy",
        "payment_allocation",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "refund",
        sa.Column("bill_id", sa.BigInteger(), nullable=False),
        sa.Column("patient_id", sa.BigInteger(), nullable=False),
        sa.Column("refund_number", sa.String(length=100), nullable=False),
        sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refunded_on", sa.Date(), nullable=False, comment="The branch's date"),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("payment_mode_id", sa.BigInteger(), nullable=False),
        sa.Column("reference", sa.String(length=60), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("approved_by", sa.BigInteger(), nullable=False),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_refund_amount_range")),
        sa.ForeignKeyConstraint(
            ["approved_by"], ["app_user.id"], name=op.f("fk_refund_approved_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["bill_id"], ["bill.id"], name=op.f("fk_refund_bill_id_bill"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_refund_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_refund_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_refund_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"], ["patient.id"], name=op.f("fk_refund_patient_id_patient"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["payment_mode_id"],
            ["payment_mode.id"],
            name=op.f("fk_refund_payment_mode_id_payment_mode"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_refund_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refund")),
        sa.UniqueConstraint("branch_id", "refund_number", name=op.f("uq_refund_branch_id_refund_number")),
        comment="Added (F-11; Master PRD §12 4.13)",
    )
    op.create_index(op.f("ix_refund_bill_id"), "refund", ["bill_id"], unique=False)
    op.create_index(op.f("ix_refund_branch_id"), "refund", ["branch_id"], unique=False)
    op.create_index("ix_refund_branch_refunded_on", "refund", ["branch_id", "refunded_on"], unique=False)
    op.create_index(op.f("ix_refund_organisation_id"), "refund", ["organisation_id"], unique=False)
    op.create_index("uq_refund_legacy", "refund", ["legacy_source", "legacy_table", "legacy_id"], unique=True)
    op.add_column(
        "patient_ledger", sa.Column("bill_id", sa.BigInteger(), nullable=True, comment="F-11 bill kinds")
    )
    op.add_column(
        "patient_ledger",
        sa.Column("payment_id", sa.BigInteger(), nullable=True, comment="F-11 payment entries"),
    )
    op.add_column(
        "patient_ledger", sa.Column("refund_id", sa.BigInteger(), nullable=True, comment="F-11 refunds")
    )
    op.create_index(op.f("ix_patient_ledger_bill_id"), "patient_ledger", ["bill_id"], unique=False)
    op.create_index(op.f("ix_patient_ledger_payment_id"), "patient_ledger", ["payment_id"], unique=False)
    op.create_index(op.f("ix_patient_ledger_refund_id"), "patient_ledger", ["refund_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_patient_ledger_bill_id_bill"),
        "patient_ledger",
        "bill",
        ["bill_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_patient_ledger_payment_id_payment"),
        "patient_ledger",
        "payment",
        ["payment_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        op.f("fk_patient_ledger_refund_id_refund"),
        "patient_ledger",
        "refund",
        ["refund_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(op.f("ck_patient_ledger_entry_kind"), "patient_ledger", type_="check")
    op.create_check_constraint(op.f("ck_patient_ledger_entry_kind"), "patient_ledger", NEW_KINDS)
    op.create_check_constraint(op.f("ck_patient_ledger_entry_reference"), "patient_ledger", REFERENCE)
    op.create_table_comment(
        "patient_ledger",
        (
            "Source: Tbl_Patient.outstandingamt (D-36), one opening balance per patient; F-11 "
            "posts its bills, edits, cancels, payments and refunds"
        ),
        existing_comment="Source: Tbl_Patient.outstandingamt (D-36), one opening balance per patient",
        schema=None,
    )
    op.add_column(
        "payment_mode",
        sa.Column(
            "needs_reference",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="A payment by this mode needs a reference (F-11)",
        ),
    )


def downgrade() -> None:
    op.drop_column("payment_mode", "needs_reference")
    op.create_table_comment(
        "patient_ledger",
        "Source: Tbl_Patient.outstandingamt (D-36), one opening balance per patient",
        existing_comment=(
            "Source: Tbl_Patient.outstandingamt (D-36), one opening balance per patient; F-11 "
            "posts its bills, edits, cancels, payments and refunds"
        ),
        schema=None,
    )
    op.drop_constraint(op.f("ck_patient_ledger_entry_reference"), "patient_ledger", type_="check")
    op.drop_constraint(op.f("ck_patient_ledger_entry_kind"), "patient_ledger", type_="check")
    op.create_check_constraint(op.f("ck_patient_ledger_entry_kind"), "patient_ledger", OLD_KINDS)
    op.drop_constraint(op.f("fk_patient_ledger_refund_id_refund"), "patient_ledger", type_="foreignkey")
    op.drop_constraint(op.f("fk_patient_ledger_payment_id_payment"), "patient_ledger", type_="foreignkey")
    op.drop_constraint(op.f("fk_patient_ledger_bill_id_bill"), "patient_ledger", type_="foreignkey")
    op.drop_index(op.f("ix_patient_ledger_refund_id"), table_name="patient_ledger")
    op.drop_index(op.f("ix_patient_ledger_payment_id"), table_name="patient_ledger")
    op.drop_index(op.f("ix_patient_ledger_bill_id"), table_name="patient_ledger")
    op.drop_column("patient_ledger", "refund_id")
    op.drop_column("patient_ledger", "payment_id")
    op.drop_column("patient_ledger", "bill_id")
    op.drop_index("uq_refund_legacy", table_name="refund")
    op.drop_index(op.f("ix_refund_organisation_id"), table_name="refund")
    op.drop_index("ix_refund_branch_refunded_on", table_name="refund")
    op.drop_index(op.f("ix_refund_branch_id"), table_name="refund")
    op.drop_index(op.f("ix_refund_bill_id"), table_name="refund")
    op.drop_table("refund")
    op.drop_index("uq_payment_allocation_legacy", table_name="payment_allocation")
    op.drop_index(op.f("ix_payment_allocation_payment_id"), table_name="payment_allocation")
    op.drop_index(op.f("ix_payment_allocation_organisation_id"), table_name="payment_allocation")
    op.drop_index(op.f("ix_payment_allocation_branch_id"), table_name="payment_allocation")
    op.drop_index(op.f("ix_payment_allocation_bill_id"), table_name="payment_allocation")
    op.drop_table("payment_allocation")
    op.drop_index("uq_bill_version_legacy", table_name="bill_version")
    op.drop_index(op.f("ix_bill_version_organisation_id"), table_name="bill_version")
    op.drop_index(op.f("ix_bill_version_branch_id"), table_name="bill_version")
    op.drop_table("bill_version")
    op.drop_index("uq_bill_line_legacy", table_name="bill_line")
    op.drop_index("ix_bill_line_procedure_master_id", table_name="bill_line")
    op.drop_index(op.f("ix_bill_line_organisation_id"), table_name="bill_line")
    op.drop_index("ix_bill_line_journey_id", table_name="bill_line")
    op.drop_index(op.f("ix_bill_line_branch_id"), table_name="bill_line")
    op.drop_index("ix_bill_line_bill_id", table_name="bill_line")
    op.drop_table("bill_line")
    op.drop_index("uq_payment_mode_line_legacy", table_name="payment_mode_line")
    op.drop_index(op.f("ix_payment_mode_line_payment_mode_id"), table_name="payment_mode_line")
    op.drop_index(op.f("ix_payment_mode_line_payment_id"), table_name="payment_mode_line")
    op.drop_index(op.f("ix_payment_mode_line_organisation_id"), table_name="payment_mode_line")
    op.drop_index(op.f("ix_payment_mode_line_branch_id"), table_name="payment_mode_line")
    op.drop_table("payment_mode_line")
    op.drop_index("uq_bill_legacy", table_name="bill")
    op.drop_index(
        "uq_bill_consultation_visit",
        table_name="bill",
        postgresql_where=sa.text("kind = 'consultation' AND status <> 'cancelled' AND is_active"),
    )
    op.drop_index("ix_bill_visit_id", table_name="bill")
    op.drop_index("ix_bill_patient_date", table_name="bill")
    op.drop_index(op.f("ix_bill_organisation_id"), table_name="bill")
    op.drop_index(
        "ix_bill_open", table_name="bill", postgresql_where=sa.text("status IN ('unpaid', 'part_paid')")
    )
    op.drop_index(op.f("ix_bill_branch_id"), table_name="bill")
    op.drop_index("ix_bill_branch_date", table_name="bill")
    op.drop_table("bill")
    op.drop_index("uq_payment_legacy", table_name="payment")
    op.drop_index("ix_payment_patient_id", table_name="payment")
    op.drop_index(op.f("ix_payment_organisation_id"), table_name="payment")
    op.drop_index("ix_payment_branch_paid_on", table_name="payment")
    op.drop_index(op.f("ix_payment_branch_id"), table_name="payment")
    op.drop_table("payment")
    op.drop_index("uq_day_close_legacy", table_name="day_close")
    op.drop_index(
        "uq_day_close_branch_date", table_name="day_close", postgresql_where=sa.text("status = 'closed'")
    )
    op.drop_index(op.f("ix_day_close_organisation_id"), table_name="day_close")
    op.drop_index(op.f("ix_day_close_branch_id"), table_name="day_close")
    op.drop_index("ix_day_close_branch_date", table_name="day_close")
    op.drop_table("day_close")
    op.drop_index("uq_expense_legacy", table_name="expense")
    op.drop_index(op.f("ix_expense_organisation_id"), table_name="expense")
    op.drop_index("ix_expense_branch_spent_on", table_name="expense")
    op.drop_index(op.f("ix_expense_branch_id"), table_name="expense")
    op.drop_table("expense")
    op.drop_index("uq_document_print_legacy", table_name="document_print")
    op.drop_index("uq_document_print_copy", table_name="document_print")
    op.drop_index(op.f("ix_document_print_organisation_id"), table_name="document_print")
    op.drop_index(op.f("ix_document_print_branch_id"), table_name="document_print")
    op.drop_table("document_print")
    op.drop_index(
        "uq_expense_head_system_code",
        table_name="expense_head",
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.drop_index("uq_expense_head_name", table_name="expense_head")
    op.drop_index("uq_expense_head_legacy", table_name="expense_head")
    op.drop_index(
        "uq_expense_head_code", table_name="expense_head", postgresql_where=sa.text("code IS NOT NULL")
    )
    op.drop_index(op.f("ix_expense_head_organisation_id"), table_name="expense_head")
    op.drop_table("expense_head")
