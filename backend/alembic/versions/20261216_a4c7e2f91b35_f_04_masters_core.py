"""F-04 masters core: the simple lists and the billing-side masters

Migration 1 of F-04, on F-21's c7e5a1f0b921 (tech spec #25 §Contracts, tables 1 to 10; task #30):
payment_mode, bill_category, appointment_type, gender, purchase_type, enquiry_source and gst_rate (the shared
simple-list columns), tax_rate, referral_agent and corporate_discount. Each has the shared columns
and the legacy trace (REQ-DM-002, REQ-DM-005). No data: the locked values are created by
``ensure_system_values`` and the current application's masters arrive with F-05 (inv#8).

Revision ID: a4c7e2f91b35
Revises: c7e5a1f0b921
Create Date: 2026-12-16 16:47:04.074317
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a4c7e2f91b35"
down_revision: str | None = "c7e5a1f0b921"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RATE = sa.Numeric(precision=7, scale=3)
_MONEY = sa.Numeric(precision=12, scale=2)
_PCT = "BETWEEN 0 AND 100"
_NO_SOURCE = "No source table: distinct values in the transactions (A.1 9.13.13)"

SIMPLE_LISTS = (
    ("payment_mode", "Source: distinct Tbl_PaymentDetails.mode (A.1 9.13.13)"),
    ("bill_category", _NO_SOURCE + "; Tbl_Codes BillNo* counters become number series"),
    ("appointment_type", _NO_SOURCE),
    ("gender", _NO_SOURCE),
    ("purchase_type", _NO_SOURCE),
    ("enquiry_source", "Source: tbl_Enqsource; legacy_id <- enqsourceid"),
    ("gst_rate", "Source: Tbl_GSTper; status -> is_active"),
)
OTHER_TABLES = ("tax_rate", "referral_agent", "corporate_discount")


def _core_columns() -> list[sa.Column]:
    return [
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
    ]


def _core_constraints(table: str) -> list[sa.Constraint]:
    return [
        sa.ForeignKeyConstraint(
            ["created_by"], ["app_user.id"], name=op.f(f"fk_{table}_created_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["app_user.id"], name=op.f(f"fk_{table}_updated_by_app_user"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisation.id"],
            name=op.f(f"fk_{table}_organisation_id_organisation"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
    ]


def _simple_list_columns(table: str) -> list[sa.Column]:
    bill = table == "bill_category"
    return [
        sa.Column(
            "code",
            sa.String(length=30),
            nullable=not bill,
            comment="Bill series key bill.<code>; cannot change" if bill else "Optional short code",
        ),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=True, comment="Order in pickers; empty sorts last"),
        sa.Column(
            "system_code",
            sa.String(length=30),
            nullable=True,
            comment="Set on a value the system needs: locked",
        ),
    ]


def _indexes(table: str, *, simple: bool) -> None:
    op.create_index(op.f(f"ix_{table}_organisation_id"), table, ["organisation_id"], unique=False)
    op.create_index(f"uq_{table}_legacy", table, ["legacy_source", "legacy_table", "legacy_id"], unique=True)
    op.create_index(
        f"uq_{table}_name", table, ["organisation_id", sa.literal_column("lower(name)")], unique=True
    )
    if simple:
        op.create_index(
            f"uq_{table}_code",
            table,
            ["organisation_id", sa.literal_column("lower(code)")],
            unique=True,
            postgresql_where=sa.text("code IS NOT NULL"),
        )
        op.create_index(
            f"uq_{table}_system_code",
            table,
            ["organisation_id", "system_code"],
            unique=True,
            postgresql_where=sa.text("system_code IS NOT NULL"),
        )


def upgrade() -> None:
    extra: dict[str, list[sa.SchemaItem]] = {
        "bill_category": [
            sa.CheckConstraint("code ~ '^[A-Za-z0-9_-]{1,20}$'", name=op.f("ck_bill_category_code_pattern"))
        ],
        "gst_rate": [
            sa.Column("percent", _RATE, nullable=False),
            sa.CheckConstraint(f"percent {_PCT}", name=op.f("ck_gst_rate_percent_range")),
            sa.UniqueConstraint(
                "organisation_id", "percent", name=op.f("uq_gst_rate_organisation_id_percent")
            ),
        ],
    }
    for table, comment in SIMPLE_LISTS:
        op.create_table(
            table,
            *_simple_list_columns(table),
            *_core_columns(),
            *extra.get(table, []),
            *_core_constraints(table),
            comment=comment,
        )
        _indexes(table, simple=True)

    op.create_table(
        "tax_rate",
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("cgst_pct", _RATE, server_default="0", nullable=False),
        sa.Column("sgst_pct", _RATE, server_default="0", nullable=False),
        sa.Column(
            "igst_pct",
            _RATE,
            server_default="0",
            nullable=False,
            comment="Purchases from other states (added)",
        ),
        sa.Column(
            "is_cess",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="Cess type: kept on old records, offered only while billing.cess_on_new_bills is on",
        ),
        sa.Column("valid_from", sa.Date(), nullable=True, comment="Empty: from the start (added)"),
        sa.Column("valid_to", sa.Date(), nullable=True, comment="Empty: no end (added)"),
        *_core_columns(),
        sa.CheckConstraint(f"cgst_pct {_PCT}", name=op.f("ck_tax_rate_cgst_range")),
        sa.CheckConstraint(f"sgst_pct {_PCT}", name=op.f("ck_tax_rate_sgst_range")),
        sa.CheckConstraint(f"igst_pct {_PCT}", name=op.f("ck_tax_rate_igst_range")),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from",
            name=op.f("ck_tax_rate_validity"),
        ),
        *_core_constraints("tax_rate"),
        comment="Source: Tbl_Tax; status, addedby, addedon -> is_active, created_by, created_at",
    )
    _indexes("tax_rate", simple=False)

    op.create_table(
        "referral_agent",
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("agent_type", sa.String(length=60), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("phone", sa.String(length=30), nullable=True),
        sa.Column("contact_person", sa.String(length=150), nullable=True),
        sa.Column("email", sa.String(length=150), nullable=True),
        sa.Column("website", sa.String(length=150), nullable=True),
        sa.Column(
            "commission_type",
            sa.String(length=10),
            nullable=True,
            comment="percent or amount; empty: no commission",
        ),
        sa.Column("commission_pct", _RATE, nullable=True),
        sa.Column("commission_amount", _MONEY, nullable=True),
        *_core_columns(),
        sa.CheckConstraint(
            "commission_type IN ('percent', 'amount')", name=op.f("ck_referral_agent_commission_type")
        ),
        sa.CheckConstraint(
            "(commission_type IS NULL AND commission_pct IS NULL AND commission_amount IS NULL)"
            " OR (commission_type = 'percent' AND commission_pct IS NOT NULL AND commission_amount IS NULL)"
            " OR (commission_type = 'amount' AND commission_amount IS NOT NULL AND commission_pct IS NULL)",
            name=op.f("ck_referral_agent_commission_value"),
        ),
        sa.CheckConstraint(f"commission_pct {_PCT}", name=op.f("ck_referral_agent_commission_pct_range")),
        sa.CheckConstraint("commission_amount >= 0", name=op.f("ck_referral_agent_commission_amount_range")),
        *_core_constraints("referral_agent"),
        comment="Source: tbl_Agent; status -> is_active",
    )
    _indexes("referral_agent", simple=False)

    op.create_table(
        "corporate_discount",
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("percent", _RATE, nullable=False),
        *_core_columns(),
        sa.CheckConstraint(f"percent {_PCT}", name=op.f("ck_corporate_discount_percent_range")),
        *_core_constraints("corporate_discount"),
        comment="Source: tbl_CorporateDiscount; legacy_id <- corporateid; doneby, doneon, status -> "
        "created_by, created_at, is_active",
    )
    _indexes("corporate_discount", simple=False)


def downgrade() -> None:
    # Dropping a table drops its indexes and constraints.
    for table in reversed((*(t for t, _ in SIMPLE_LISTS), *OTHER_TABLES)):
        op.drop_table(table)
