"""F-04 clinical and pharmacy masters, suppliers and places

Migration 2 of F-04, on T1's a4c7e2f91b35 (tech spec #25 §Contracts, tables 11 to 26; task #31):
diagnosis_keyword, document_type, investigation_category, item_category, item_brand, unit, shelf,
generic_name, country, state, place and city (the shared simple-list columns), investigation,
clinical_field, medicine and supplier. Each has the shared columns and the legacy trace (REQ-DM-002,
REQ-DM-005). ``branch.state_id`` (F-02, a plain column until now) becomes a foreign key to ``state``;
it holds only nulls today, and adding the key fails loudly if a value has no state. No data: the
current application's masters arrive with F-05 (inv#8).

Revision ID: 750b07c3d450
Revises: a4c7e2f91b35
Create Date: 2026-12-16 18:25:51.276508
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "750b07c3d450"
down_revision: str | None = "a4c7e2f91b35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RATE = sa.Numeric(precision=7, scale=3)
_MONEY = sa.Numeric(precision=12, scale=2)
_QUANTITY = sa.Numeric(precision=12, scale=3)

# Simple lists in creation order (a list another refers to comes first), with their table comments.
SIMPLE_LISTS = (
    ("diagnosis_keyword", "Source: Tbl_Diagnosis; legacy_id <- did; status -> is_active"),
    ("document_type", "Source: Tbl_DocumentType; legacy_id <- id"),
    ("investigation_category", "Source: tbl_LabCategory; legacy_id <- id"),
    ("item_category", "Source: Tbl_TradingCategory (code, name, done by, time); tbl_Category merged into it"),
    ("item_brand", "Source: Tbl_Brand (code, name, done by, time)"),
    ("unit", "Source: Tbl_Uom (code, name, done by, time)"),
    (
        "shelf",
        "Source: Tbl_Shelf; legacy_id <- id; addedby, addedon, status -> created_by, created_at, is_active",
    ),
    ("generic_name", "Source: Tbl_Drug; legacy_id <- id; status -> is_active"),
    ("country", "Source: Tbl_Country (code, name, time)"),
    ("state", "Source: Tbl_State (code, name, time)"),
    ("place", "Source: Tbl_Place (code, name, time)"),
    ("city", "Source: Tbl_City (code, name, time)"),
)
OTHER_TABLES = ("investigation", "clinical_field", "medicine", "supplier")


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


def _fk(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"), ondelete="RESTRICT"
    )


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _simple_list_columns() -> list[sa.Column]:
    return [
        sa.Column("code", sa.String(length=30), nullable=True, comment="Optional short code"),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=True, comment="Order in pickers; empty sorts last"),
        sa.Column(
            "system_code",
            sa.String(length=30),
            nullable=True,
            comment="Set on a value the system needs: locked",
        ),
    ]


def _lower_unique(table: str, column: str, *, partial: bool) -> None:
    op.create_index(
        f"uq_{table}_{column}",
        table,
        ["organisation_id", sa.literal_column(f"lower({column})")],
        unique=True,
        postgresql_where=sa.text(f"{column} IS NOT NULL") if partial else None,
    )


def _indexes(table: str) -> None:
    op.create_index(op.f(f"ix_{table}_organisation_id"), table, ["organisation_id"], unique=False)
    op.create_index(f"uq_{table}_legacy", table, ["legacy_source", "legacy_table", "legacy_id"], unique=True)


def upgrade() -> None:
    extra: dict[str, list[sa.SchemaItem]] = {
        "document_type": [
            sa.Column(
                "applies_to", sa.String(length=60), nullable=True, comment="What the document belongs to"
            )
        ],
        "state": [
            sa.Column(
                "gst_state_code", sa.String(length=2), nullable=True, comment="Two digits, for GST (added)"
            ),
            sa.Column("country_id", sa.BigInteger(), nullable=True),
            _check("state", "gst_state_code_pattern", "gst_state_code ~ '^[0-9]{2}$'"),
            _fk("state", "country_id", "country"),
        ],
    }
    for table, comment in SIMPLE_LISTS:
        op.create_table(
            table,
            *_simple_list_columns(),
            *_core_columns(),
            *extra.get(table, []),
            *_core_constraints(table),
            comment=comment,
        )
        _indexes(table)
        _lower_unique(table, "name", partial=False)
        _lower_unique(table, "code", partial=True)
        op.create_index(
            f"uq_{table}_system_code",
            table,
            ["organisation_id", "system_code"],
            unique=True,
            postgresql_where=sa.text("system_code IS NOT NULL"),
        )
    op.create_index(
        "uq_state_gst_state_code",
        "state",
        ["organisation_id", "gst_state_code"],
        unique=True,
        postgresql_where=sa.text("gst_state_code IS NOT NULL"),
    )

    op.create_table(
        "investigation",
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("investigation_category_id", sa.BigInteger(), nullable=True),
        sa.Column("cost", _MONEY, nullable=True, comment="What the clinic pays the laboratory"),
        sa.Column("rate", _MONEY, nullable=True, comment="What the patient is billed"),
        sa.Column("reference_range", sa.Text(), nullable=True),
        *_core_columns(),
        _check("investigation", "cost_range", "cost >= 0"),
        _check("investigation", "rate_range", "rate >= 0"),
        _fk("investigation", "investigation_category_id", "investigation_category"),
        *_core_constraints("investigation"),
        comment="Source: tbl_Labtest; legacy_id <- testid; doneby, doneon, status -> created_by, created_at, "
        "is_active",
    )
    _indexes("investigation")
    _lower_unique("investigation", "name", partial=False)

    op.create_table(
        "clinical_field",
        sa.Column("label", sa.String(length=150), nullable=False),
        sa.Column("unit", sa.String(length=30), nullable=True),
        sa.Column(
            "field_type",
            sa.String(length=10),
            server_default="number",
            nullable=False,
            comment="number or text (added)",
        ),
        sa.Column(
            "normal_range", sa.String(length=60), nullable=True, comment="Shown beside the value (added)"
        ),
        sa.Column("sort_order", sa.Integer(), nullable=True, comment="Order on the form (added)"),
        sa.Column(
            "required",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="Must be filled in (added)",
        ),
        *_core_columns(),
        _check("clinical_field", "field_type", "field_type IN ('number', 'text')"),
        *_core_constraints("clinical_field"),
        comment="Source: Tbl_VitalMaster; legacy_id <- id; status, addedby -> is_active, created_by",
    )
    _indexes("clinical_field")
    _lower_unique("clinical_field", "label", partial=False)

    op.create_table(
        "medicine",
        sa.Column(
            "item_code",
            sa.String(length=30),
            nullable=False,
            comment="Empty on create: the next item_code number",
        ),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column(
            "kind",
            sa.String(length=20),
            server_default="medicine",
            nullable=False,
            comment="medicine, consumable or retail (added)",
        ),
        sa.Column("item_category_id", sa.BigInteger(), nullable=True),
        sa.Column("item_brand_id", sa.BigInteger(), nullable=True),
        sa.Column("sale_unit_id", sa.BigInteger(), nullable=True),
        sa.Column("purchase_unit_id", sa.BigInteger(), nullable=True),
        sa.Column("units_per_pack", _QUANTITY, nullable=True, comment="For example 10 tablets a strip"),
        sa.Column("reorder_level", _QUANTITY, nullable=True, comment="Low-stock alert"),
        sa.Column("sales_margin_pct", _RATE, nullable=True, comment="Default selling price from cost"),
        sa.Column("last_purchase_rate", _MONEY, nullable=True),
        sa.Column("hsn_code", sa.String(length=20), nullable=True),
        sa.Column("gst_rate_id", sa.BigInteger(), nullable=True),
        sa.Column("barcode", sa.String(length=60), nullable=True),
        sa.Column("generic_name_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "generic_name_text",
            sa.String(length=150),
            nullable=True,
            comment="Generic name text not matched to the master",
        ),
        sa.Column("default_dosage", sa.String(length=100), nullable=True, comment="Prescription default"),
        sa.Column("default_days", sa.Integer(), nullable=True, comment="Prescription default"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("shelf_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "schedule",
            sa.String(length=4),
            server_default="none",
            nullable=False,
            comment="none, H, H1 or X (added)",
        ),
        sa.Column(
            "prescription_required",
            sa.Boolean(),
            server_default="false",
            nullable=False,
            comment="Sold on prescription only (added)",
        ),
        sa.Column("min_stock", _QUANTITY, nullable=True, comment="(added)"),
        sa.Column("max_discount_pct", _RATE, nullable=True, comment="(added)"),
        *_core_columns(),
        _check("medicine", "kind", "kind IN ('medicine', 'consumable', 'retail')"),
        _check("medicine", "schedule", "schedule IN ('none', 'H', 'H1', 'X')"),
        _check("medicine", "units_per_pack_range", "units_per_pack > 0"),
        _check("medicine", "reorder_level_range", "reorder_level >= 0"),
        _check("medicine", "sales_margin_range", "sales_margin_pct >= 0"),
        _check("medicine", "last_purchase_rate_range", "last_purchase_rate >= 0"),
        _check("medicine", "default_days_range", "default_days >= 0"),
        _check("medicine", "min_stock_range", "min_stock >= 0"),
        _check("medicine", "max_discount_range", "max_discount_pct BETWEEN 0 AND 100"),
        _fk("medicine", "item_category_id", "item_category"),
        _fk("medicine", "item_brand_id", "item_brand"),
        _fk("medicine", "sale_unit_id", "unit"),
        _fk("medicine", "purchase_unit_id", "unit"),
        _fk("medicine", "gst_rate_id", "gst_rate"),
        _fk("medicine", "generic_name_id", "generic_name"),
        _fk("medicine", "shelf_id", "shelf"),
        *_core_constraints("medicine"),
        comment="Source: Tbl_Item (and tbl_Material as kind consumable, inactive); "
        "legacy_id <- Ruby_ItemCode; Ruby_HiddenStatus, Ruby_DoneBy, Ruby_TimeStamp -> is_active, "
        "created_by, created_at",
    )
    _indexes("medicine")
    _lower_unique("medicine", "item_code", partial=False)

    op.create_table(
        "supplier",
        sa.Column("code", sa.String(length=30), nullable=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("supplier_type", sa.String(length=60), nullable=True),
        sa.Column("ledger_name", sa.String(length=150), nullable=True, comment="Used in the accounts export"),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("place_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "state_id", sa.BigInteger(), nullable=True, comment="Decides CGST + SGST or IGST on purchases"
        ),
        sa.Column("country_id", sa.BigInteger(), nullable=True),
        sa.Column("phone", sa.String(length=30), nullable=True),
        sa.Column("email", sa.String(length=150), nullable=True),
        sa.Column("contact_person", sa.String(length=150), nullable=True),
        sa.Column("contact_mobile", sa.String(length=30), nullable=True),
        sa.Column("credit_days", sa.Integer(), nullable=True),
        sa.Column("gstin", sa.String(length=15), nullable=True),
        sa.Column("pan", sa.String(length=10), nullable=True),
        sa.Column("old_tax_numbers", sa.Text(), nullable=True, comment="Pre-GST numbers, kept for reference"),
        sa.Column("is_also_customer", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("customer_code", sa.String(length=30), nullable=True),
        sa.Column("drug_licence_number", sa.String(length=100), nullable=True, comment="(added)"),
        sa.Column("bank_details", sa.Text(), nullable=True, comment="(added)"),
        *_core_columns(),
        _check("supplier", "credit_days_range", "credit_days >= 0"),
        _fk("supplier", "place_id", "place"),
        _fk("supplier", "state_id", "state"),
        _fk("supplier", "country_id", "country"),
        *_core_constraints("supplier"),
        comment="Source: Tbl_TradingSupplier; legacy_id <- Ruby_TradingSupplierCode; "
        "Ruby_DoneBy, Ruby_TimeStamp -> created_by, created_at; outstandingamt is checked against the "
        "supplier ledger, not stored",
    )
    _indexes("supplier")
    _lower_unique("supplier", "code", partial=True)

    # F-02's branch.state_id becomes a key to the state master; fails loudly on a value without a state.
    op.create_foreign_key(
        op.f("fk_branch_state_id_state"), "branch", "state", ["state_id"], ["id"], ondelete="RESTRICT"
    )


def downgrade() -> None:
    # The column stays, as F-02 had it; dropping a table drops its indexes and constraints.
    op.drop_constraint(op.f("fk_branch_state_id_state"), "branch", type_="foreignkey")
    for table in reversed((*(t for t, _ in SIMPLE_LISTS), *OTHER_TABLES)):
        op.drop_table(table)
