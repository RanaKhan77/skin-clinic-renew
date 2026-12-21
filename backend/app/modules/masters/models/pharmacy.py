"""Pharmacy masters, suppliers and places (F-04-T2; Master PRD F-04-T06; PRD #25 req. 7; Appendix A.1
9.13.10 and 9.13.11; tech spec #25 §Contracts tables 16 to 26).

Item categories, brands, units, shelves, generic names, countries, states, places and cities are
simple lists; medicines and suppliers have their own columns. Money is ``numeric(12,2)``, rates and
percentages ``numeric(7,3)`` and quantities ``numeric(12,3)`` (inv#10). The source names of
``Tbl_TradingCategory``, ``Tbl_Brand``, ``Tbl_Uom``, ``Tbl_Place``, ``Tbl_State``, ``Tbl_Country`` and
``Tbl_City`` are given as A.1 gives them (code and name).
"""

from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import (
    CODE_LEN,
    NAME_LEN,
    Base,
    CoreColumns,
    LegacyTrace,
    Money,
    OrgScoped,
    Quantity,
    Rate,
)
from app.modules.masters.models.lists import SimpleList, sources, table_args, unique_indexes

MEDICINE_KINDS = ("medicine", "consumable", "retail")
# Drug schedules; a scheduled medicine is sold on prescription (A.1 9.13.10).
SCHEDULES = ("none", "H", "H1", "X")
GST_STATE_CODE_PATTERN = r"^[0-9]{2}$"


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


class ItemCategory(SimpleList, Base):
    """A category of pharmacy items."""

    __tablename__ = "item_category"
    __table_args__ = table_args(
        "item_category",
        "Source: Tbl_TradingCategory (code, name, done by, time); tbl_Category merged into it",
    )


class ItemBrand(SimpleList, Base):
    """A brand (manufacturer) of pharmacy items."""

    __tablename__ = "item_brand"
    __table_args__ = table_args("item_brand", "Source: Tbl_Brand (code, name, done by, time)")


class Unit(SimpleList, Base):
    """A unit items are sold or bought in (tube, strip, bottle)."""

    __tablename__ = "unit"
    __table_args__ = table_args("unit", "Source: Tbl_Uom (code, name, done by, time)")


class Shelf(SimpleList, Base):
    """A shelf where items are kept."""

    __tablename__ = "shelf"
    __table_args__ = table_args(
        "shelf", "Source: Tbl_Shelf; legacy_id <- id; addedby, addedon, status -> created_by, created_at, "
        "is_active"
    )  # fmt: skip


class GenericName(SimpleList, Base):
    """A generic (drug) name."""

    __tablename__ = "generic_name"
    __table_args__ = table_args("generic_name", "Source: Tbl_Drug; legacy_id <- id; status -> is_active")


class Country(SimpleList, Base):
    """A country."""

    __tablename__ = "country"
    __table_args__ = table_args("country", "Source: Tbl_Country (code, name, time)")


class State(SimpleList, Base):
    """A state with its GST state code; it decides CGST + SGST or IGST on purchases."""

    __tablename__ = "state"

    gst_state_code: Mapped[str | None] = mapped_column(String(2), comment="Two digits, for GST (added)")
    country_id: Mapped[int | None] = mapped_column(BigInteger, _fk("country"))

    __table_args__ = table_args(
        "state",
        "Source: Tbl_State (code, name, time)",
        CheckConstraint(f"gst_state_code ~ '{GST_STATE_CODE_PATTERN}'", name="gst_state_code_pattern"),
    )


class Place(SimpleList, Base):
    """A place (town or locality) of an address."""

    __tablename__ = "place"
    __table_args__ = table_args("place", "Source: Tbl_Place (code, name, time)")


class City(SimpleList, Base):
    """A city (the current application's lookup city)."""

    __tablename__ = "city"
    __table_args__ = table_args("city", "Source: Tbl_City (code, name, time)")


class Medicine(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A medicine or other pharmacy item with its units, rates, tax and prescription defaults."""

    __tablename__ = "medicine"

    item_code: Mapped[str] = mapped_column(
        String(CODE_LEN), nullable=False, comment="Empty on create: the next item_code number"
    )
    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="medicine",
        comment="medicine, consumable or retail (added)",
    )
    item_category_id: Mapped[int | None] = mapped_column(BigInteger, _fk("item_category"))
    item_brand_id: Mapped[int | None] = mapped_column(BigInteger, _fk("item_brand"))
    sale_unit_id: Mapped[int | None] = mapped_column(BigInteger, _fk("unit"))
    purchase_unit_id: Mapped[int | None] = mapped_column(BigInteger, _fk("unit"))
    units_per_pack: Mapped[Decimal | None] = mapped_column(Quantity, comment="For example 10 tablets a strip")
    reorder_level: Mapped[Decimal | None] = mapped_column(Quantity, comment="Low-stock alert")
    sales_margin_pct: Mapped[Decimal | None] = mapped_column(Rate, comment="Default selling price from cost")
    last_purchase_rate: Mapped[Decimal | None] = mapped_column(Money)
    hsn_code: Mapped[str | None] = mapped_column(String(20))
    gst_rate_id: Mapped[int | None] = mapped_column(BigInteger, _fk("gst_rate"))
    barcode: Mapped[str | None] = mapped_column(String(60))
    generic_name_id: Mapped[int | None] = mapped_column(BigInteger, _fk("generic_name"))
    generic_name_text: Mapped[str | None] = mapped_column(
        String(NAME_LEN), comment="Generic name text not matched to the master"
    )
    default_dosage: Mapped[str | None] = mapped_column(String(100), comment="Prescription default")
    default_days: Mapped[int | None] = mapped_column(Integer, comment="Prescription default")
    notes: Mapped[str | None] = mapped_column(Text)
    shelf_id: Mapped[int | None] = mapped_column(BigInteger, _fk("shelf"))
    schedule: Mapped[str] = mapped_column(
        String(4), nullable=False, server_default="none", comment="none, H, H1 or X (added)"
    )
    prescription_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false", comment="Sold on prescription only (added)"
    )
    min_stock: Mapped[Decimal | None] = mapped_column(Quantity, comment="(added)")
    max_discount_pct: Mapped[Decimal | None] = mapped_column(Rate, comment="(added)")

    __table_args__ = table_args(
        "medicine",
        "Source: Tbl_Item (and tbl_Material as kind consumable, inactive); legacy_id <- Ruby_ItemCode; "
        "Ruby_HiddenStatus, Ruby_DoneBy, Ruby_TimeStamp -> is_active, created_by, created_at",
        CheckConstraint("kind IN ('medicine', 'consumable', 'retail')", name="kind"),
        CheckConstraint("schedule IN ('none', 'H', 'H1', 'X')", name="schedule"),
        CheckConstraint("units_per_pack > 0", name="units_per_pack_range"),
        CheckConstraint("reorder_level >= 0", name="reorder_level_range"),
        CheckConstraint("sales_margin_pct >= 0", name="sales_margin_range"),
        CheckConstraint("last_purchase_rate >= 0", name="last_purchase_rate_range"),
        CheckConstraint("default_days >= 0", name="default_days_range"),
        CheckConstraint("min_stock >= 0", name="min_stock_range"),
        CheckConstraint("max_discount_pct BETWEEN 0 AND 100", name="max_discount_range"),
    )


class Supplier(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A supplier of pharmacy items with tax, contact, credit and bank details."""

    __tablename__ = "supplier"

    code: Mapped[str | None] = mapped_column(String(CODE_LEN))
    name: Mapped[str] = mapped_column(String(NAME_LEN), nullable=False)
    supplier_type: Mapped[str | None] = mapped_column(String(60))
    ledger_name: Mapped[str | None] = mapped_column(String(NAME_LEN), comment="Used in the accounts export")
    address: Mapped[str | None] = mapped_column(Text)
    place_id: Mapped[int | None] = mapped_column(BigInteger, _fk("place"))
    state_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("state"), comment="Decides CGST + SGST or IGST on purchases"
    )
    country_id: Mapped[int | None] = mapped_column(BigInteger, _fk("country"))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(NAME_LEN))
    contact_person: Mapped[str | None] = mapped_column(String(NAME_LEN))
    contact_mobile: Mapped[str | None] = mapped_column(String(30))
    credit_days: Mapped[int | None] = mapped_column(Integer)
    gstin: Mapped[str | None] = mapped_column(String(15))
    pan: Mapped[str | None] = mapped_column(String(10))
    old_tax_numbers: Mapped[str | None] = mapped_column(Text, comment="Pre-GST numbers, kept for reference")
    is_also_customer: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    customer_code: Mapped[str | None] = mapped_column(String(CODE_LEN))
    drug_licence_number: Mapped[str | None] = mapped_column(String(100), comment="(added)")
    bank_details: Mapped[str | None] = mapped_column(Text, comment="(added)")

    __table_args__ = table_args(
        "supplier",
        "Source: Tbl_TradingSupplier; legacy_id <- Ruby_TradingSupplierCode; Ruby_DoneBy, Ruby_TimeStamp "
        "-> created_by, created_at; outstandingamt is checked against the supplier ledger, not stored",
        CheckConstraint("credit_days >= 0", name="credit_days_range"),
    )


# F-14-T1 (tech spec #86 decision 3): the directions a stock adjustment reason allows.
ADJUSTMENT_DIRECTIONS = ("in", "out", "both")


class StockAdjustmentReason(SimpleList, Base):
    """A reason for a stock adjustment (damaged, count correction, used in clinic ...), with the
    direction it allows. The clinic maintains the list; none is seeded (F-14, decision 3)."""

    __tablename__ = "stock_adjustment_reason"

    direction: Mapped[str] = mapped_column(
        String(4),
        nullable=False,
        server_default="both",
        comment="in, out or both: the direction of an adjustment this reason allows",
    )

    __table_args__ = table_args(
        "stock_adjustment_reason",
        "Added (F-14); the clinic enters its reasons (EXT-86-2)",
        CheckConstraint("direction IN ('in', 'out', 'both')", name="direction"),
    )


for _model in (
    ItemCategory,
    ItemBrand,
    Unit,
    Shelf,
    GenericName,
    Country,
    State,
    Place,
    City,
    StockAdjustmentReason,
):
    unique_indexes(_model)
Index(
    "uq_state_gst_state_code",
    State.organisation_id,
    State.gst_state_code,
    unique=True,
    postgresql_where=State.gst_state_code.isnot(None),
)
Index("uq_medicine_item_code", Medicine.organisation_id, func.lower(Medicine.item_code), unique=True)
Index(
    "uq_supplier_code",
    Supplier.organisation_id,
    func.lower(Supplier.code),
    unique=True,
    postgresql_where=Supplier.code.isnot(None),
)

sources(ItemCategory, code="Tbl_TradingCategory.code", name="Tbl_TradingCategory.name")
sources(ItemBrand, code="Tbl_Brand.code", name="Tbl_Brand.name")
sources(Unit, code="Tbl_Uom.code", name="Tbl_Uom.name")
sources(Shelf, name="Tbl_Shelf.shelfno")
sources(GenericName, name="Tbl_Drug.dname")
sources(Country, code="Tbl_Country.code", name="Tbl_Country.name")
sources(State, code="Tbl_State.code", name="Tbl_State.name")
sources(Place, code="Tbl_Place.code", name="Tbl_Place.name")
sources(City, code="Tbl_City.code", name="Tbl_City.name")
sources(StockAdjustmentReason, direction="(added)")
sources(
    Medicine,
    item_code="Tbl_Item.Ruby_ItemCode",
    name="Tbl_Item.Ruby_ItemName",
    item_category_id="Tbl_Item.Ruby_CategoryCode",
    item_brand_id="Tbl_Item.Ruby_BrandCode",
    sale_unit_id="Tbl_Item.Ruby_UomCode",
    purchase_unit_id="Tbl_Item.purchaseuom",
    units_per_pack="Tbl_Item.noinstrips",
    reorder_level="Tbl_Item.Ruby_ReorderQuantity",
    sales_margin_pct="Tbl_Item.Ruby_SalesMargin",
    last_purchase_rate="Tbl_Item.Ruby_PurchaseRate (checked against Tbl_ItemRate.Ruby_Rate)",
    hsn_code="Tbl_Item.Ruby_Hsncode",
    gst_rate_id="Tbl_Item.Ruby_Gstper",
    barcode="Tbl_Item.Ruby_BarCode",
    generic_name_id="Tbl_Item.drugname (matched to the generic name master)",
    generic_name_text="Tbl_Item.drugname (when not matched)",
    default_dosage="Tbl_Item.pattern",
    default_days="Tbl_Item.noofdays",
    notes="Tbl_Item.notes",
    shelf_id="Tbl_Item.shelfno",
)
sources(
    Supplier,
    code="Tbl_TradingSupplier.Ruby_TradingSupplierCode",
    name="Tbl_TradingSupplier.Ruby_SupplierName",
    supplier_type="Tbl_TradingSupplier.Ruby_Type",
    ledger_name="Tbl_TradingSupplier.Ruby_LedgerName",
    address="Tbl_TradingSupplier.Ruby_Address",
    place_id="Tbl_TradingSupplier.Ruby_PlaceCode",
    state_id="Tbl_TradingSupplier.Ruby_StateCode",
    country_id="Tbl_TradingSupplier.Ruby_CountryCode",
    phone="Tbl_TradingSupplier.Ruby_Phone",
    email="Tbl_TradingSupplier.Ruby_EmailId",
    contact_person="Tbl_TradingSupplier.Ruby_ContactPerson",
    contact_mobile="Tbl_TradingSupplier.Ruby_ContactPersonMobNo",
    credit_days="Tbl_TradingSupplier.Ruby_CreditPeriod",
    gstin="Tbl_TradingSupplier.Ruby_Gstinno",
    pan="Tbl_TradingSupplier.Ruby_Panno",
    old_tax_numbers="Tbl_TradingSupplier.Ruby_Cstno, Ruby_Tinno",
    is_also_customer="Tbl_TradingSupplier.Ruby_CustomerStatus",
    customer_code="Tbl_TradingSupplier.Ruby_CustomerCode",
)
