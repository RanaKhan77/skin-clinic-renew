"""F-14 pharmacy stock: batches, stock movements, the daily snapshot, supplier invoices and lines,
purchase returns, supplier payments and their allocations, the supplier ledger, stock adjustments and
the Stock adjustment reasons master

Migration of F-14-T1 on F-07's 17952f8a08c1 (tech spec #86 §Contracts, migration
``f_14_pharmacy_stock``; task #87). It is the only migration of F-14; F-14-T2 to T6 add none.

- ``stock_adjustment_reason``: a simple list of the F-04 masters framework (organisation,
  case-insensitive unique name and code) with the ``direction`` it allows (in, out or both).
- ``medicine_batch``: one per branch, item, batch number (any case) and expiry; ``quantity >= 0``.
- ``stock_movement``: append-only; kinds purchase, purchase_cancel, purchase_return, adjustment and,
  ahead of F-15 and F-22, sale, sale_return and opening; exactly one source by kind; ``historical``
  rows (F-22) need a legacy id and never count in the quantity.
- ``stock_adjustment``, ``stock_snapshot``, ``supplier_invoice`` (one saved invoice per supplier and
  number, any case), ``supplier_invoice_line``, ``purchase_return``, ``supplier_payment``,
  ``supplier_payment_allocation`` and ``supplier_ledger`` (exactly one of debit and credit).

Every table has the shared columns, ``version`` and the legacy trace (inv#14); money numeric(12,2),
rates numeric(7,3), quantities numeric(12,3) (inv#10); every foreign key is ``ON DELETE RESTRICT``. No
data is written: invented values come from ``seed-synthetic`` (inv#8), past purchases, batches and the
supplier ledger only through F-22. The downgrade drops the tables and removes the migration-map rows
that point at them (development and test only; after real use F-14 is fixed forward, inv#5).

Revision ID: 332107916db9
Revises: 5b2e9c7d4a1f
Create Date: 2026-12-20 20:19:55.498110
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "332107916db9"
down_revision: str | None = "5b2e9c7d4a1f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "stock_adjustment_reason", "medicine_batch", "stock_movement", "stock_adjustment", "stock_snapshot",
    "supplier_invoice", "supplier_invoice_line", "purchase_return", "supplier_payment",
    "supplier_payment_allocation", "supplier_ledger",
)  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "stock_adjustment_reason",
        sa.Column(
            "direction",
            sa.String(length=4),
            server_default="both",
            nullable=False,
            comment="in, out or both: the direction of an adjustment this reason allows",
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
        sa.CheckConstraint(
            "direction IN ('in', 'out', 'both')", name=op.f("ck_stock_adjustment_reason_direction")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_stock_adjustment_reason_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_stock_adjustment_reason_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_stock_adjustment_reason_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_adjustment_reason")),
        comment="Added (F-14); the clinic enters its reasons (EXT-86-2)",
    )
    op.create_index(
        op.f("ix_stock_adjustment_reason_organisation_id"),
        "stock_adjustment_reason",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_stock_adjustment_reason_code",
        "stock_adjustment_reason",
        ["organisation_id", sa.literal_column("lower(code)")],
        unique=True,
        postgresql_where=sa.text("code IS NOT NULL"),
    )
    op.create_index(
        "uq_stock_adjustment_reason_legacy",
        "stock_adjustment_reason",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_stock_adjustment_reason_name",
        "stock_adjustment_reason",
        ["organisation_id", sa.literal_column("lower(name)")],
        unique=True,
    )
    op.create_index(
        "uq_stock_adjustment_reason_system_code",
        "stock_adjustment_reason",
        ["organisation_id", "system_code"],
        unique=True,
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.create_table(
        "medicine_batch",
        sa.Column("medicine_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "batch_number",
            sa.String(length=40),
            nullable=False,
            comment="Unique per branch, item and expiry, any case",
        ),
        sa.Column("expiry", sa.Date(), nullable=False),
        sa.Column(
            "purchase_rate",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            comment="Of the latest invoice line that raised it; each line keeps its own",
        ),
        sa.Column(
            "mrp", sa.Numeric(precision=12, scale=2), nullable=False, comment="Of the latest invoice line"
        ),
        sa.Column(
            "quantity",
            sa.Numeric(precision=12, scale=3),
            server_default="0",
            nullable=False,
            comment="On hand, in the sale unit; always the sum of the non-historical movements",
        ),
        sa.Column(
            "first_received_on",
            sa.Date(),
            nullable=True,
            comment="The branch date of the first inward movement (dead-stock age)",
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
        sa.CheckConstraint("mrp >= 0", name=op.f("ck_medicine_batch_mrp_range")),
        sa.CheckConstraint("purchase_rate >= 0", name=op.f("ck_medicine_batch_purchase_rate_range")),
        sa.CheckConstraint("quantity >= 0", name=op.f("ck_medicine_batch_quantity_not_negative")),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_medicine_batch_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_medicine_batch_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_id"],
            ["medicine.id"],
            name=op.f("fk_medicine_batch_medicine_id_medicine"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_medicine_batch_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_medicine_batch_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_medicine_batch")),
        comment="Source: Tbl_Godown (A.2 9.14.10; F-22; opening quantity = the physical count, D-37)",
    )
    op.create_index(op.f("ix_medicine_batch_branch_id"), "medicine_batch", ["branch_id"], unique=False)
    op.create_index(
        "ix_medicine_batch_branch_medicine_expiry",
        "medicine_batch",
        ["branch_id", "medicine_id", "expiry"],
        unique=False,
    )
    op.create_index("ix_medicine_batch_medicine_id", "medicine_batch", ["medicine_id"], unique=False)
    op.create_index(
        op.f("ix_medicine_batch_organisation_id"), "medicine_batch", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_medicine_batch",
        "medicine_batch",
        ["branch_id", "medicine_id", sa.literal_column("lower(batch_number)"), "expiry"],
        unique=True,
    )
    op.create_index(
        "uq_medicine_batch_legacy",
        "medicine_batch",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "stock_adjustment",
        sa.Column("medicine_batch_id", sa.BigInteger(), nullable=False),
        sa.Column("reason_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "quantity", sa.Numeric(precision=12, scale=3), nullable=False, comment="Signed: in > 0, out < 0"
        ),
        sa.Column("note", sa.String(length=500), nullable=True),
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
        sa.CheckConstraint("quantity <> 0", name=op.f("ck_stock_adjustment_quantity_not_zero")),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_stock_adjustment_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_stock_adjustment_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_batch_id"],
            ["medicine_batch.id"],
            name=op.f("fk_stock_adjustment_medicine_batch_id_medicine_batch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_stock_adjustment_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reason_id"],
            ["stock_adjustment_reason.id"],
            name=op.f("fk_stock_adjustment_reason_id_stock_adjustment_reason"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_stock_adjustment_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_adjustment")),
        comment="Added (F-14)",
    )
    op.create_index("ix_stock_adjustment_batch", "stock_adjustment", ["medicine_batch_id"], unique=False)
    op.create_index(op.f("ix_stock_adjustment_branch_id"), "stock_adjustment", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_stock_adjustment_organisation_id"), "stock_adjustment", ["organisation_id"], unique=False
    )
    op.create_index("ix_stock_adjustment_reason_id", "stock_adjustment", ["reason_id"], unique=False)
    op.create_index(
        "uq_stock_adjustment_legacy",
        "stock_adjustment",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "stock_snapshot",
        sa.Column("snapshot_date", sa.Date(), nullable=False, comment="A branch date"),
        sa.Column("medicine_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "medicine_batch_id",
            sa.BigInteger(),
            nullable=True,
            comment="Empty only on a migrated item-level row",
        ),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column(
            "value",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            comment="Quantity x the batch's purchase rate",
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
            "medicine_batch_id IS NOT NULL OR legacy_id IS NOT NULL",
            name=op.f("ck_stock_snapshot_batch_unless_legacy"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_stock_snapshot_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_stock_snapshot_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_batch_id"],
            ["medicine_batch.id"],
            name=op.f("fk_stock_snapshot_medicine_batch_id_medicine_batch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_id"],
            ["medicine.id"],
            name=op.f("fk_stock_snapshot_medicine_id_medicine"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_stock_snapshot_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_stock_snapshot_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_snapshot")),
        comment="Added (F-14); past days from Tbl_StockHistory (A.2 9.14.10) by F-22",
    )
    op.create_index(
        "ix_stock_snapshot_branch_date", "stock_snapshot", ["branch_id", "snapshot_date"], unique=False
    )
    op.create_index(op.f("ix_stock_snapshot_branch_id"), "stock_snapshot", ["branch_id"], unique=False)
    op.create_index("ix_stock_snapshot_medicine_id", "stock_snapshot", ["medicine_id"], unique=False)
    op.create_index(
        op.f("ix_stock_snapshot_organisation_id"), "stock_snapshot", ["organisation_id"], unique=False
    )
    op.create_index(
        "uq_stock_snapshot_batch_date", "stock_snapshot", ["medicine_batch_id", "snapshot_date"], unique=True
    )
    op.create_index(
        "uq_stock_snapshot_legacy",
        "stock_snapshot",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "supplier_invoice",
        sa.Column(
            "entry_number", sa.String(length=30), nullable=False, comment="From the purchase number series"
        ),
        sa.Column("supplier_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "invoice_number", sa.String(length=40), nullable=False, comment="The supplier's bill number"
        ),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("delivery_number", sa.String(length=40), nullable=True),
        sa.Column("delivery_date", sa.Date(), nullable=True),
        sa.Column("purchase_type_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "gst_mode",
            sa.String(length=5),
            nullable=True,
            comment="intra (CGST + SGST) or inter (IGST): supplier's state against the branch's",
        ),
        sa.Column("gross_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("discount_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("taxable_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("cgst_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("sgst_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("igst_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "freight",
            sa.Numeric(precision=12, scale=2),
            server_default="0",
            nullable=False,
            comment="F-14 entry offers none; F-22 loads it",
        ),
        sa.Column("round_off", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("grand_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "due_date",
            sa.Date(),
            nullable=True,
            comment="Invoice date + the supplier's credit days; empty without a credit period",
        ),
        sa.Column(
            "status",
            sa.String(length=10),
            server_default="saved",
            nullable=False,
            comment="saved or cancelled",
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.BigInteger(), nullable=True),
        sa.Column("cancelled_reason", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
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
                "(status = 'cancelled') = (cancelled_at IS NOT NULL) AND "
                "(cancelled_at IS NULL) = (cancelled_by IS NULL) AND "
                "(cancelled_at IS NULL) = (cancelled_reason IS NULL)"
            ),
            name=op.f("ck_supplier_invoice_cancelled_together"),
        ),
        sa.CheckConstraint("gst_mode IN ('intra', 'inter')", name=op.f("ck_supplier_invoice_gst_mode")),
        sa.CheckConstraint("status IN ('saved', 'cancelled')", name=op.f("ck_supplier_invoice_status")),
        sa.CheckConstraint(
            (
                "gross_total >= 0 AND discount_total >= 0 AND taxable_total >= 0 AND cgst_total >= 0 AND "
                "sgst_total >= 0 AND igst_total >= 0 AND freight >= 0 AND grand_total >= 0"
            ),
            name=op.f("ck_supplier_invoice_totals_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_supplier_invoice_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_invoice_cancelled_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_invoice_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_supplier_invoice_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["purchase_type_id"],
            ["purchase_type.id"],
            name=op.f("fk_supplier_invoice_purchase_type_id_purchase_type"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["supplier.id"],
            name=op.f("fk_supplier_invoice_supplier_id_supplier"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_invoice_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_invoice")),
        comment="Source: Tbl_Purchase (A.2 9.14.9; loaded by F-22)",
    )
    op.create_index(op.f("ix_supplier_invoice_branch_id"), "supplier_invoice", ["branch_id"], unique=False)
    op.create_index(
        "ix_supplier_invoice_branch_supplier_date",
        "supplier_invoice",
        ["branch_id", "supplier_id", "invoice_date"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_invoice_organisation_id"), "supplier_invoice", ["organisation_id"], unique=False
    )
    op.create_index("ix_supplier_invoice_supplier_id", "supplier_invoice", ["supplier_id"], unique=False)
    op.create_index(
        "uq_supplier_invoice_entry_number",
        "supplier_invoice",
        ["organisation_id", "entry_number"],
        unique=True,
    )
    op.create_index(
        "uq_supplier_invoice_legacy",
        "supplier_invoice",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_supplier_invoice_number",
        "supplier_invoice",
        ["organisation_id", "supplier_id", sa.literal_column("lower(invoice_number)")],
        unique=True,
        postgresql_where=sa.text("status = 'saved'"),
    )
    op.create_table(
        "supplier_payment",
        sa.Column(
            "payment_number",
            sa.String(length=30),
            nullable=False,
            comment="From the supplier_payment number series",
        ),
        sa.Column("supplier_id", sa.BigInteger(), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("payment_mode_id", sa.BigInteger(), nullable=False),
        sa.Column("reference", sa.String(length=60), nullable=True),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "status",
            sa.String(length=10),
            server_default="saved",
            nullable=False,
            comment="saved or cancelled",
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.BigInteger(), nullable=True),
        sa.Column("cancelled_reason", sa.String(length=500), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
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
                "(status = 'cancelled') = (cancelled_at IS NOT NULL) AND "
                "(cancelled_at IS NULL) = (cancelled_by IS NULL) AND "
                "(cancelled_at IS NULL) = (cancelled_reason IS NULL)"
            ),
            name=op.f("ck_supplier_payment_cancelled_together"),
        ),
        sa.CheckConstraint("status IN ('saved', 'cancelled')", name=op.f("ck_supplier_payment_status")),
        sa.CheckConstraint("amount > 0", name=op.f("ck_supplier_payment_amount_range")),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_supplier_payment_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_payment_cancelled_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_payment_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_supplier_payment_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["payment_mode_id"],
            ["payment_mode.id"],
            name=op.f("fk_supplier_payment_payment_mode_id_payment_mode"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["supplier.id"],
            name=op.f("fk_supplier_payment_supplier_id_supplier"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_payment_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_payment")),
        comment="Source: Tbl_PaymentDetails, supplier rows (A.2 9.14.8; loaded by F-22)",
    )
    op.create_index(op.f("ix_supplier_payment_branch_id"), "supplier_payment", ["branch_id"], unique=False)
    op.create_index(
        "ix_supplier_payment_branch_supplier_paid",
        "supplier_payment",
        ["branch_id", "supplier_id", "paid_on"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_payment_organisation_id"), "supplier_payment", ["organisation_id"], unique=False
    )
    op.create_index("ix_supplier_payment_supplier_id", "supplier_payment", ["supplier_id"], unique=False)
    op.create_index(
        "uq_supplier_payment_legacy",
        "supplier_payment",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_supplier_payment_number", "supplier_payment", ["organisation_id", "payment_number"], unique=True
    )
    op.create_table(
        "supplier_invoice_line",
        sa.Column("supplier_invoice_id", sa.BigInteger(), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("medicine_id", sa.BigInteger(), nullable=False),
        sa.Column("medicine_batch_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "item_name", sa.String(length=150), nullable=False, comment="The item's name at entry (snapshot)"
        ),
        sa.Column("hsn_code", sa.String(length=20), nullable=True, comment="At entry (snapshot)"),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=False, comment="In the sale unit"),
        sa.Column("free_quantity", sa.Numeric(precision=12, scale=3), server_default="0", nullable=False),
        sa.Column(
            "rate",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            comment="Purchase rate (PTR) per sale unit",
        ),
        sa.Column("mrp", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("discount_pct", sa.Numeric(precision=7, scale=3), server_default="0", nullable=False),
        sa.Column("discount_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("taxable", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "gst_pct",
            sa.Numeric(precision=7, scale=3),
            nullable=False,
            comment="The item's GST rate at entry",
        ),
        sa.Column("cgst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("sgst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("igst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False, comment="Taxable + tax"),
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
            "discount_amount >= 0 AND taxable >= 0 AND cgst >= 0 AND sgst >= 0 AND igst >= 0 AND amount >= 0",
            name=op.f("ck_supplier_invoice_line_amounts_not_negative"),
        ),
        sa.CheckConstraint(
            "discount_pct BETWEEN 0 AND 100", name=op.f("ck_supplier_invoice_line_discount_pct_range")
        ),
        sa.CheckConstraint("free_quantity >= 0", name=op.f("ck_supplier_invoice_line_free_quantity_range")),
        sa.CheckConstraint("gst_pct >= 0", name=op.f("ck_supplier_invoice_line_gst_pct_range")),
        sa.CheckConstraint("line_no >= 1", name=op.f("ck_supplier_invoice_line_line_no_range")),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_supplier_invoice_line_quantity_range")),
        sa.CheckConstraint(
            "rate >= 0 AND mrp >= 0", name=op.f("ck_supplier_invoice_line_rates_not_negative")
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_supplier_invoice_line_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_invoice_line_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_batch_id"],
            ["medicine_batch.id"],
            name=op.f("fk_supplier_invoice_line_medicine_batch_id_medicine_batch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_id"],
            ["medicine.id"],
            name=op.f("fk_supplier_invoice_line_medicine_id_medicine"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_supplier_invoice_line_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_invoice_id"],
            ["supplier_invoice.id"],
            name=op.f("fk_supplier_invoice_line_supplier_invoice_id_supplier_invoice"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_invoice_line_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_invoice_line")),
        comment="Source: Tbl_PurchaseDetails (A.2 9.14.9; loaded by F-22)",
    )
    op.create_index(
        "ix_supplier_invoice_line_batch", "supplier_invoice_line", ["medicine_batch_id"], unique=False
    )
    op.create_index(
        op.f("ix_supplier_invoice_line_branch_id"), "supplier_invoice_line", ["branch_id"], unique=False
    )
    op.create_index(
        "ix_supplier_invoice_line_medicine_id", "supplier_invoice_line", ["medicine_id"], unique=False
    )
    op.create_index(
        op.f("ix_supplier_invoice_line_organisation_id"),
        "supplier_invoice_line",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_supplier_invoice_line_legacy",
        "supplier_invoice_line",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_supplier_invoice_line_no",
        "supplier_invoice_line",
        ["supplier_invoice_id", "line_no"],
        unique=True,
    )
    op.create_table(
        "supplier_payment_allocation",
        sa.Column("supplier_payment_id", sa.BigInteger(), nullable=False),
        sa.Column("supplier_invoice_id", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_supplier_payment_allocation_amount_range")),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_supplier_payment_allocation_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_payment_allocation_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_supplier_payment_allocation_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_invoice_id"],
            ["supplier_invoice.id"],
            name=op.f("fk_supplier_payment_allocation_supplier_invoice_id_supplier_invoice"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_payment_id"],
            ["supplier_payment.id"],
            name=op.f("fk_supplier_payment_allocation_supplier_payment_id_supplier_payment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_payment_allocation_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_payment_allocation")),
        comment="Source: Tbl_PaymentDetails.invoicenos (A.2 9.14.8; loaded by F-22)",
    )
    op.create_index(
        op.f("ix_supplier_payment_allocation_branch_id"),
        "supplier_payment_allocation",
        ["branch_id"],
        unique=False,
    )
    op.create_index(
        "ix_supplier_payment_allocation_invoice",
        "supplier_payment_allocation",
        ["supplier_invoice_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_supplier_payment_allocation_organisation_id"),
        "supplier_payment_allocation",
        ["organisation_id"],
        unique=False,
    )
    op.create_index(
        "uq_supplier_payment_allocation",
        "supplier_payment_allocation",
        ["supplier_payment_id", "supplier_invoice_id"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "uq_supplier_payment_allocation_legacy",
        "supplier_payment_allocation",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "purchase_return",
        sa.Column(
            "return_number",
            sa.String(length=30),
            nullable=False,
            comment="From the purchase_return number series",
        ),
        sa.Column("supplier_id", sa.BigInteger(), nullable=False),
        sa.Column("supplier_invoice_id", sa.BigInteger(), nullable=False),
        sa.Column("supplier_invoice_line_id", sa.BigInteger(), nullable=False),
        sa.Column("medicine_batch_id", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column(
            "rate",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
            comment="Average net rate per unit, bought and free (after discount)",
        ),
        sa.Column("taxable", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("cgst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("sgst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("igst", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("round_off", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "total", sa.Numeric(precision=12, scale=2), nullable=False, comment="The credit to the supplier"
        ),
        sa.Column(
            "applied_amount",
            sa.Numeric(precision=12, scale=2),
            server_default="0",
            nullable=False,
            comment="Credit applied to its own invoice; the rest on account",
        ),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("returned_on", sa.Date(), nullable=False),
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
            "applied_amount >= 0 AND applied_amount <= total",
            name=op.f("ck_purchase_return_applied_amount_range"),
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_purchase_return_quantity_range")),
        sa.CheckConstraint(
            "rate >= 0 AND taxable >= 0 AND cgst >= 0 AND sgst >= 0 AND igst >= 0 AND total >= 0",
            name=op.f("ck_purchase_return_amounts_not_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_purchase_return_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_purchase_return_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_batch_id"],
            ["medicine_batch.id"],
            name=op.f("fk_purchase_return_medicine_batch_id_medicine_batch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_purchase_return_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["supplier.id"],
            name=op.f("fk_purchase_return_supplier_id_supplier"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_invoice_id"],
            ["supplier_invoice.id"],
            name=op.f("fk_purchase_return_supplier_invoice_id_supplier_invoice"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_invoice_line_id"],
            ["supplier_invoice_line.id"],
            name=op.f("fk_purchase_return_supplier_invoice_line_id_supplier_invoice_line"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_purchase_return_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_purchase_return")),
        comment="Added (F-14)",
    )
    op.create_index("ix_purchase_return_batch", "purchase_return", ["medicine_batch_id"], unique=False)
    op.create_index(op.f("ix_purchase_return_branch_id"), "purchase_return", ["branch_id"], unique=False)
    op.create_index("ix_purchase_return_line", "purchase_return", ["supplier_invoice_line_id"], unique=False)
    op.create_index(
        op.f("ix_purchase_return_organisation_id"), "purchase_return", ["organisation_id"], unique=False
    )
    op.create_index("ix_purchase_return_supplier_id", "purchase_return", ["supplier_id"], unique=False)
    op.create_index(
        "ix_purchase_return_supplier_invoice_id", "purchase_return", ["supplier_invoice_id"], unique=False
    )
    op.create_index(
        "uq_purchase_return_legacy",
        "purchase_return",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_index(
        "uq_purchase_return_number", "purchase_return", ["organisation_id", "return_number"], unique=True
    )
    op.create_table(
        "stock_movement",
        sa.Column("medicine_batch_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "kind",
            sa.String(length=20),
            nullable=False,
            comment="purchase, purchase_cancel, purchase_return, adjustment, sale, sale_return or opening",
        ),
        sa.Column(
            "quantity", sa.Numeric(precision=12, scale=3), nullable=False, comment="Signed: inward > 0"
        ),
        sa.Column(
            "quantity_after",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            comment="The batch's quantity after",
        ),
        sa.Column("moved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("supplier_invoice_line_id", sa.BigInteger(), nullable=True),
        sa.Column("purchase_return_id", sa.BigInteger(), nullable=True),
        sa.Column("stock_adjustment_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "historical",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="F-22's migrated edit history: never changes today's quantity, excluded from the sum",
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
            (
                "historical OR ((kind IN ('purchase', 'purchase_cancel')) = "
                "(supplier_invoice_line_id IS NOT NULL) AND "
                "(kind IN ('purchase_return')) = (purchase_return_id IS NOT NULL) AND "
                "(kind IN ('adjustment')) = (stock_adjustment_id IS NOT NULL))"
            ),
            name=op.f("ck_stock_movement_source_of_kind"),
        ),
        sa.CheckConstraint(
            (
                "kind IN ('purchase', 'purchase_cancel', 'purchase_return', 'adjustment', 'sale', "
                "'sale_return', 'opening')"
            ),
            name=op.f("ck_stock_movement_kind"),
        ),
        sa.CheckConstraint(
            "NOT historical OR legacy_id IS NOT NULL", name=op.f("ck_stock_movement_historical_is_legacy")
        ),
        sa.CheckConstraint("quantity <> 0", name=op.f("ck_stock_movement_quantity_not_zero")),
        sa.CheckConstraint("quantity_after >= 0", name=op.f("ck_stock_movement_quantity_after_not_negative")),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name=op.f("fk_stock_movement_branch_id_branch"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_stock_movement_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["medicine_batch_id"],
            ["medicine_batch.id"],
            name=op.f("fk_stock_movement_medicine_batch_id_medicine_batch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_stock_movement_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["purchase_return_id"],
            ["purchase_return.id"],
            name=op.f("fk_stock_movement_purchase_return_id_purchase_return"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["stock_adjustment_id"],
            ["stock_adjustment.id"],
            name=op.f("fk_stock_movement_stock_adjustment_id_stock_adjustment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_invoice_line_id"],
            ["supplier_invoice_line.id"],
            name=op.f("fk_stock_movement_supplier_invoice_line_id_supplier_invoice_line"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_stock_movement_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_movement")),
        comment="Added (F-14); F-22 history: Tbl_EditStockHistory, sales, returns (A.2 9.14.7, 9.14.10)",
    )
    op.create_index(
        "ix_stock_movement_batch_moved", "stock_movement", ["medicine_batch_id", "moved_at"], unique=False
    )
    op.create_index(op.f("ix_stock_movement_branch_id"), "stock_movement", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_stock_movement_organisation_id"), "stock_movement", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_stock_movement_purchase_return_id", "stock_movement", ["purchase_return_id"], unique=False
    )
    op.create_index(
        "ix_stock_movement_stock_adjustment_id", "stock_movement", ["stock_adjustment_id"], unique=False
    )
    op.create_index(
        "ix_stock_movement_supplier_invoice_line_id",
        "stock_movement",
        ["supplier_invoice_line_id"],
        unique=False,
    )
    op.create_index(
        "uq_stock_movement_legacy",
        "stock_movement",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )
    op.create_table(
        "supplier_ledger",
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("supplier_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "entry_type",
            sa.String(length=20),
            nullable=False,
            comment="invoice, invoice_cancel, payment, payment_cancel, return or opening",
        ),
        sa.Column("debit", sa.Numeric(precision=12, scale=2), server_default="0", nullable=False),
        sa.Column("credit", sa.Numeric(precision=12, scale=2), server_default="0", nullable=False),
        sa.Column("supplier_invoice_id", sa.BigInteger(), nullable=True),
        sa.Column("supplier_payment_id", sa.BigInteger(), nullable=True),
        sa.Column("purchase_return_id", sa.BigInteger(), nullable=True),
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
            "entry_type IN ('invoice', 'invoice_cancel', 'payment', 'payment_cancel', 'return', 'opening')",
            name=op.f("ck_supplier_ledger_entry_type"),
        ),
        sa.CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)",
            name=op.f("ck_supplier_ledger_one_side"),
        ),
        sa.ForeignKeyConstraint(
            ["branch_id"],
            ["branch.id"],
            name=op.f("fk_supplier_ledger_branch_id_branch"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_ledger_created_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f("fk_supplier_ledger_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["purchase_return_id"],
            ["purchase_return.id"],
            name=op.f("fk_supplier_ledger_purchase_return_id_purchase_return"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["supplier.id"],
            name=op.f("fk_supplier_ledger_supplier_id_supplier"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_invoice_id"],
            ["supplier_invoice.id"],
            name=op.f("fk_supplier_ledger_supplier_invoice_id_supplier_invoice"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_payment_id"],
            ["supplier_payment.id"],
            name=op.f("fk_supplier_ledger_supplier_payment_id_supplier_payment"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_user.id"],
            name=op.f("fk_supplier_ledger_updated_by_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_supplier_ledger")),
        comment="Source: Tbl_SupplierCreditDetails (A.2 9.14.11; F-22; opening = the cutover balance)",
    )
    op.create_index(op.f("ix_supplier_ledger_branch_id"), "supplier_ledger", ["branch_id"], unique=False)
    op.create_index(
        op.f("ix_supplier_ledger_organisation_id"), "supplier_ledger", ["organisation_id"], unique=False
    )
    op.create_index(
        "ix_supplier_ledger_purchase_return_id", "supplier_ledger", ["purchase_return_id"], unique=False
    )
    op.create_index(
        "ix_supplier_ledger_supplier_date",
        "supplier_ledger",
        ["supplier_id", "entry_date", "id"],
        unique=False,
    )
    op.create_index(
        "ix_supplier_ledger_supplier_invoice_id", "supplier_ledger", ["supplier_invoice_id"], unique=False
    )
    op.create_index(
        "ix_supplier_ledger_supplier_payment_id", "supplier_ledger", ["supplier_payment_id"], unique=False
    )
    op.create_index(
        "uq_supplier_ledger_legacy",
        "supplier_ledger",
        ["legacy_source", "legacy_table", "legacy_id"],
        unique=True,
    )


def downgrade() -> None:
    # F-22's map rows of the pharmacy loads point at the tables dropped below.
    op.execute(
        sa.text("DELETE FROM migration_map WHERE target_table IN :tables").bindparams(
            sa.bindparam("tables", value=list(TABLES), expanding=True)
        )
    )
    op.drop_index("uq_supplier_ledger_legacy", table_name="supplier_ledger")
    op.drop_index("ix_supplier_ledger_supplier_payment_id", table_name="supplier_ledger")
    op.drop_index("ix_supplier_ledger_supplier_invoice_id", table_name="supplier_ledger")
    op.drop_index("ix_supplier_ledger_supplier_date", table_name="supplier_ledger")
    op.drop_index("ix_supplier_ledger_purchase_return_id", table_name="supplier_ledger")
    op.drop_index(op.f("ix_supplier_ledger_organisation_id"), table_name="supplier_ledger")
    op.drop_index(op.f("ix_supplier_ledger_branch_id"), table_name="supplier_ledger")
    op.drop_table("supplier_ledger")
    op.drop_index("uq_stock_movement_legacy", table_name="stock_movement")
    op.drop_index("ix_stock_movement_supplier_invoice_line_id", table_name="stock_movement")
    op.drop_index("ix_stock_movement_stock_adjustment_id", table_name="stock_movement")
    op.drop_index("ix_stock_movement_purchase_return_id", table_name="stock_movement")
    op.drop_index(op.f("ix_stock_movement_organisation_id"), table_name="stock_movement")
    op.drop_index(op.f("ix_stock_movement_branch_id"), table_name="stock_movement")
    op.drop_index("ix_stock_movement_batch_moved", table_name="stock_movement")
    op.drop_table("stock_movement")
    op.drop_index("uq_purchase_return_number", table_name="purchase_return")
    op.drop_index("uq_purchase_return_legacy", table_name="purchase_return")
    op.drop_index("ix_purchase_return_supplier_invoice_id", table_name="purchase_return")
    op.drop_index("ix_purchase_return_supplier_id", table_name="purchase_return")
    op.drop_index(op.f("ix_purchase_return_organisation_id"), table_name="purchase_return")
    op.drop_index("ix_purchase_return_line", table_name="purchase_return")
    op.drop_index(op.f("ix_purchase_return_branch_id"), table_name="purchase_return")
    op.drop_index("ix_purchase_return_batch", table_name="purchase_return")
    op.drop_table("purchase_return")
    op.drop_index("uq_supplier_payment_allocation_legacy", table_name="supplier_payment_allocation")
    op.drop_index(
        "uq_supplier_payment_allocation",
        table_name="supplier_payment_allocation",
        postgresql_where=sa.text("is_active"),
    )
    op.drop_index(
        op.f("ix_supplier_payment_allocation_organisation_id"), table_name="supplier_payment_allocation"
    )
    op.drop_index("ix_supplier_payment_allocation_invoice", table_name="supplier_payment_allocation")
    op.drop_index(op.f("ix_supplier_payment_allocation_branch_id"), table_name="supplier_payment_allocation")
    op.drop_table("supplier_payment_allocation")
    op.drop_index("uq_supplier_invoice_line_no", table_name="supplier_invoice_line")
    op.drop_index("uq_supplier_invoice_line_legacy", table_name="supplier_invoice_line")
    op.drop_index(op.f("ix_supplier_invoice_line_organisation_id"), table_name="supplier_invoice_line")
    op.drop_index("ix_supplier_invoice_line_medicine_id", table_name="supplier_invoice_line")
    op.drop_index(op.f("ix_supplier_invoice_line_branch_id"), table_name="supplier_invoice_line")
    op.drop_index("ix_supplier_invoice_line_batch", table_name="supplier_invoice_line")
    op.drop_table("supplier_invoice_line")
    op.drop_index("uq_supplier_payment_number", table_name="supplier_payment")
    op.drop_index("uq_supplier_payment_legacy", table_name="supplier_payment")
    op.drop_index("ix_supplier_payment_supplier_id", table_name="supplier_payment")
    op.drop_index(op.f("ix_supplier_payment_organisation_id"), table_name="supplier_payment")
    op.drop_index("ix_supplier_payment_branch_supplier_paid", table_name="supplier_payment")
    op.drop_index(op.f("ix_supplier_payment_branch_id"), table_name="supplier_payment")
    op.drop_table("supplier_payment")
    op.drop_index(
        "uq_supplier_invoice_number",
        table_name="supplier_invoice",
        postgresql_where=sa.text("status = 'saved'"),
    )
    op.drop_index("uq_supplier_invoice_legacy", table_name="supplier_invoice")
    op.drop_index("uq_supplier_invoice_entry_number", table_name="supplier_invoice")
    op.drop_index("ix_supplier_invoice_supplier_id", table_name="supplier_invoice")
    op.drop_index(op.f("ix_supplier_invoice_organisation_id"), table_name="supplier_invoice")
    op.drop_index("ix_supplier_invoice_branch_supplier_date", table_name="supplier_invoice")
    op.drop_index(op.f("ix_supplier_invoice_branch_id"), table_name="supplier_invoice")
    op.drop_table("supplier_invoice")
    op.drop_index("uq_stock_snapshot_legacy", table_name="stock_snapshot")
    op.drop_index("uq_stock_snapshot_batch_date", table_name="stock_snapshot")
    op.drop_index(op.f("ix_stock_snapshot_organisation_id"), table_name="stock_snapshot")
    op.drop_index("ix_stock_snapshot_medicine_id", table_name="stock_snapshot")
    op.drop_index(op.f("ix_stock_snapshot_branch_id"), table_name="stock_snapshot")
    op.drop_index("ix_stock_snapshot_branch_date", table_name="stock_snapshot")
    op.drop_table("stock_snapshot")
    op.drop_index("uq_stock_adjustment_legacy", table_name="stock_adjustment")
    op.drop_index("ix_stock_adjustment_reason_id", table_name="stock_adjustment")
    op.drop_index(op.f("ix_stock_adjustment_organisation_id"), table_name="stock_adjustment")
    op.drop_index(op.f("ix_stock_adjustment_branch_id"), table_name="stock_adjustment")
    op.drop_index("ix_stock_adjustment_batch", table_name="stock_adjustment")
    op.drop_table("stock_adjustment")
    op.drop_index("uq_medicine_batch_legacy", table_name="medicine_batch")
    op.drop_index("uq_medicine_batch", table_name="medicine_batch")
    op.drop_index(op.f("ix_medicine_batch_organisation_id"), table_name="medicine_batch")
    op.drop_index("ix_medicine_batch_medicine_id", table_name="medicine_batch")
    op.drop_index("ix_medicine_batch_branch_medicine_expiry", table_name="medicine_batch")
    op.drop_index(op.f("ix_medicine_batch_branch_id"), table_name="medicine_batch")
    op.drop_table("medicine_batch")
    op.drop_index(
        "uq_stock_adjustment_reason_system_code",
        table_name="stock_adjustment_reason",
        postgresql_where=sa.text("system_code IS NOT NULL"),
    )
    op.drop_index("uq_stock_adjustment_reason_name", table_name="stock_adjustment_reason")
    op.drop_index("uq_stock_adjustment_reason_legacy", table_name="stock_adjustment_reason")
    op.drop_index(
        "uq_stock_adjustment_reason_code",
        table_name="stock_adjustment_reason",
        postgresql_where=sa.text("code IS NOT NULL"),
    )
    op.drop_index(op.f("ix_stock_adjustment_reason_organisation_id"), table_name="stock_adjustment_reason")
    op.drop_table("stock_adjustment_reason")
