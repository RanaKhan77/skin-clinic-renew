"""Pharmacy masters, suppliers and places (A.1 9.13.10 and 9.13.11; F-05-T04; PRD #36 req. 5; tech
spec #36 §Architecture, masters table).

- ``Tbl_TradingCategory``, ``Tbl_Brand``, ``Tbl_Uom``: item categories, brands and units (code and
  name); ``Tbl_Shelf`` and ``Tbl_Drug``: shelves and generic names.
- ``tbl_Category`` is merged: its key is mapped in ``migration_map`` to the item category of the
  same name (A.1: the one value duplicates a trading category); one with no such category is loaded
  as a category of its own.
- ``Tbl_Item``: medicines, the code kept as the item code. Category, brand and units are linked by
  their codes (a missing one becomes an inactive legacy master); the GST rate by its percentage
  (a percentage with no GST rate becomes an inactive legacy rate); the generic name and the shelf
  by name (an unmatched generic name is kept as text; an unmatched shelf becomes an inactive legacy
  shelf). Hidden items are inactive. A pack size or duration of 0 means "not set".
- ``Tbl_ItemRate`` is derived: each rate is compared with its item's purchase rate and a difference
  is listed (``derived_difference``).
- ``tbl_Material``: a 2016 consumables list, loaded as inactive medicines of kind consumable with
  item codes ``MAT-<id>`` (their own key space, apart from the item codes).
- ``Tbl_Place``, ``Tbl_State``, ``Tbl_Country``, ``Tbl_City`` (code and name) and
  ``Tbl_TradingSupplier``: suppliers with their place, state and country linked by code;
  ``outstandingamt`` is archived (compared in F-22).
"""

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from app.models.base import NAME_LEN
from app.modules.masters.models.billing import GstRate
from app.modules.masters.models.pharmacy import (
    City,
    Country,
    GenericName,
    ItemBrand,
    ItemCategory,
    Medicine,
    Place,
    Shelf,
    State,
    Supplier,
    Unit,
)
from app.modules.migration import convert
from app.modules.migration.engine import (
    RunContext,
    Section,
    adopt,
    ensure_legacy_master,
    resolve,
    upsert_by_legacy,
)
from app.modules.migration.loaders.billing import GST, percent_label
from app.modules.migration.loaders.clinical import load_simple
from app.modules.migration.loaders.common import (
    active_values,
    converted,
    created_at,
    current_of,
    linked,
    read_rows,
    time_zone,
    validated,
)

CATEGORY = "Tbl_TradingCategory"
OLD_CATEGORY = "tbl_Category"
BRAND = "Tbl_Brand"
UOM = "Tbl_Uom"
SHELF = "Tbl_Shelf"
DRUG = "Tbl_Drug"
ITEM = "Tbl_Item"
ITEM_RATE = "Tbl_ItemRate"
MATERIAL = "tbl_Material"
SUPPLIER = "Tbl_TradingSupplier"
PLACE = "Tbl_Place"
STATE = "Tbl_State"
COUNTRY = "Tbl_Country"
CITY = "Tbl_City"
MATERIAL_CODE = "MAT-{key}"
GST_KEY = "pct:{label}"  # the legacy key of a GST rate built from an item's percentage
_ZERO = Decimal(0)


def _code(value: Any) -> str:
    return str(value).strip()


def _by_name(ctx: RunContext, model: Any, name: str | None) -> Any:
    if name is None:
        return None
    return ctx.db.scalar(
        select(model).where(
            model.organisation_id == ctx.organisation_id,
            func.lower(model.name) == " ".join(name.split()).lower(),
        )
    )


def _not_zero(value: Decimal | int | None) -> Any:
    """0 in the source means "not set" for a pack size (the new rule asks for more than 0)."""
    return None if value is not None and value == 0 else value


def load_lists(ctx: RunContext) -> None:
    zone, text = time_zone(ctx), convert.text
    for table, master, model, name_col in (
        (CATEGORY, "item-categories", ItemCategory, "Ruby_TradingCategoryName"),
        (BRAND, "item-brands", ItemBrand, "Ruby_BrandName"),
        (UOM, "units", Unit, "Ruby_UomName"),
    ):
        code_col = colname(table)
        load_simple(
            ctx, table, master, model, {"name": (name_col, text), "code": (code_col, text)},
            stamp="Ruby_TimeStamp", zone=zone,
        )  # fmt: skip
    load_simple(
        ctx, SHELF, "shelves", Shelf, {"name": ("shelfno", text)}, status="status", stamp="addedon", zone=zone
    )
    load_simple(ctx, DRUG, "generic-names", GenericName, {"name": ("dname", text)}, status="status")
    _merge_old_categories(ctx)


def colname(table: str) -> str:
    return {CATEGORY: "Ruby_TradingCategoryCode", BRAND: "Ruby_BrandCode", UOM: "Ruby_UomCode"}[table]


def _merge_old_categories(ctx: RunContext) -> None:
    for key, row in read_rows(ctx, OLD_CATEGORY):
        if resolve(ctx, OLD_CATEGORY, key, "item_category") is not None:
            ctx.count(OLD_CATEGORY, "merged")
            continue
        same = _by_name(ctx, ItemCategory, convert.text(row.get("catname")))
        if same is not None:
            adopt(ctx, same, OLD_CATEGORY, key)
            ctx.count(OLD_CATEGORY, "merged")
            continue
        values, ok = validated(
            ctx,
            "item-categories",
            {"name": convert.text(row.get("catname"))},
            current=None,
            table=OLD_CATEGORY,
            key=key,
        )
        upsert_by_legacy(ctx, ItemCategory, OLD_CATEGORY, key, {**values, **active_values(None, ok)})


def _gst_rate(ctx: RunContext, key: str, value: Any) -> int | None:
    percent = converted(ctx, ITEM, key, "gst_rate_id", convert.decimal, value)
    if percent is None:
        return None
    found = ctx.db.scalar(
        select(GstRate.id).where(GstRate.organisation_id == ctx.organisation_id, GstRate.percent == percent)
    )
    if found is not None:
        return int(found)
    label = percent_label(percent)
    record = ensure_legacy_master(
        ctx, GstRate, GST, GST_KEY.format(label=label), {"name": label, "percent": percent}
    )
    return int(record.id)


def _shelf(ctx: RunContext, key: str, value: Any) -> int | None:
    name = convert.text(value)
    if name is None:
        return None
    same = _by_name(ctx, Shelf, name)
    if same is not None:
        return int(same.id)
    return linked(ctx, ITEM, key, "shelf_id", Shelf, SHELF, f"name:{name}"[:64], {"name": name[:NAME_LEN]})


def _item_values(ctx: RunContext, key: str, row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """The medicine fields of a Tbl_Item row and whether it is active (not hidden)."""
    decimal, text = convert.decimal, convert.text
    generic_text = text(row.get("drugname"))
    generic = _by_name(ctx, GenericName, generic_text)
    data = {
        "item_code": _code(key),
        "name": text(row.get("ruby_itemname")),
        "kind": "medicine",
        "item_category_id": linked(
            ctx, ITEM, key, "item_category_id", ItemCategory, CATEGORY, row.get("ruby_categorycode")
        ),
        "item_brand_id": linked(ctx, ITEM, key, "item_brand_id", ItemBrand, BRAND, row.get("ruby_brandcode")),
        "sale_unit_id": linked(ctx, ITEM, key, "sale_unit_id", Unit, UOM, row.get("ruby_uomcode")),
        "purchase_unit_id": linked(ctx, ITEM, key, "purchase_unit_id", Unit, UOM, row.get("purchaseuom")),
        "units_per_pack": _not_zero(
            converted(ctx, ITEM, key, "units_per_pack", decimal, row.get("noinstrips"))
        ),
        "reorder_level": converted(ctx, ITEM, key, "reorder_level", decimal, row.get("ruby_reorderquantity")),
        "sales_margin_pct": converted(
            ctx, ITEM, key, "sales_margin_pct", decimal, row.get("ruby_salesmargin")
        ),
        "last_purchase_rate": converted(
            ctx, ITEM, key, "last_purchase_rate", decimal, row.get("ruby_purchaserate")
        ),
        "hsn_code": text(row.get("ruby_hsncode")),
        "gst_rate_id": _gst_rate(ctx, key, row.get("ruby_gstper")),
        "barcode": text(row.get("ruby_barcode")),
        "generic_name_id": generic.id if generic is not None else None,
        "generic_name_text": None if generic is not None else generic_text,
        "default_dosage": text(row.get("pattern")),
        "default_days": converted(ctx, ITEM, key, "default_days", convert.whole, row.get("noofdays")),
        "notes": text(row.get("notes")),
        "shelf_id": _shelf(ctx, key, row.get("shelfno")),
    }
    hidden = converted(ctx, ITEM, key, "is_active", convert.flag, row.get("ruby_hiddenstatus"))
    return data, hidden is not True


def load_items(ctx: RunContext) -> None:
    zone = time_zone(ctx)
    purchase_rates: dict[str, Decimal | None] = {}
    for key, row in read_rows(ctx, ITEM):
        data, visible = _item_values(ctx, key, row)
        purchase_rates[key] = data["last_purchase_rate"]
        current = current_of(ctx, Medicine, ITEM, key)
        if current is not None:
            del data["kind"]  # an added field: the clinic may have changed it
        values, ok = validated(ctx, "medicines", data, current=current, table=ITEM, key=key)
        upsert_by_legacy(
            ctx,
            Medicine,
            ITEM,
            key,
            {
                **values,
                **created_at(ctx, ITEM, key, row.get("ruby_timestamp"), zone),
                **active_values(current, ok and visible),
            },
        )
    for key, row in read_rows(ctx, ITEM_RATE):
        item = convert.text(row.get("ruby_itemid"))
        rate = converted(ctx, ITEM_RATE, key, "last_purchase_rate", convert.decimal, row.get("ruby_rate"))
        if item not in purchase_rates:
            ctx.issue(ITEM_RATE, key, "unknown_reference", field="medicine_id", target_table="medicine")
        elif rate != purchase_rates[item]:
            ctx.issue(
                ITEM_RATE, key, "derived_difference", field="last_purchase_rate", target_table="medicine"
            )
        else:
            ctx.count(ITEM_RATE, "compared")


def load_materials(ctx: RunContext) -> None:
    for key, row in read_rows(ctx, MATERIAL):
        data = {
            "item_code": MATERIAL_CODE.format(key=key),
            "name": convert.text(row.get("matname")),
            "kind": "consumable",
            "sale_unit_id": linked(ctx, MATERIAL, key, "sale_unit_id", Unit, UOM, row.get("matuom")),
            "item_brand_id": linked(
                ctx, MATERIAL, key, "item_brand_id", ItemBrand, BRAND, row.get("matbrand")
            ),
            "last_purchase_rate": converted(
                ctx, MATERIAL, key, "last_purchase_rate", convert.decimal, row.get("matrate")
            ),
        }
        current = current_of(ctx, Medicine, MATERIAL, key)
        if current is not None:
            del data["kind"]
        values, ok = validated(ctx, "medicines", data, current=current, table=MATERIAL, key=key)
        # Not linked to any sale or purchase (A.1): created inactive, so nothing is lost. A later
        # run deactivates it only for a broken rule, so an administrator's reactivation is kept
        # (review #40 F3; ``active_values(current, False)`` would deactivate it on every run).
        active = {"is_active": False} if current is None else active_values(current, ok)
        upsert_by_legacy(ctx, Medicine, MATERIAL, key, {**values, **active})


def load_places(ctx: RunContext) -> None:
    zone, text = time_zone(ctx), convert.text
    for table, master, model, code_col, name_col in (
        (COUNTRY, "countries", Country, "Ruby_CountryCode", "Ruby_CountryName"),
        (STATE, "states", State, "Ruby_StateCode", "Ruby_StateName"),
        (PLACE, "places", Place, "Ruby_PlaceCode", "Ruby_PlaceName"),
        (CITY, "cities", City, "Ruby_CityCode", "Ruby_CityName"),
    ):
        load_simple(
            ctx, table, master, model, {"name": (name_col, text), "code": (code_col, text)},
            stamp="Ruby_TimeStamp", zone=zone,
        )  # fmt: skip


def load_suppliers(ctx: RunContext) -> None:
    zone, text = time_zone(ctx), convert.text
    for key, row in read_rows(ctx, SUPPLIER):
        old_numbers = [
            f"{label} {value}"
            for label, value in (("CST", text(row.get("ruby_cstno"))), ("TIN", text(row.get("ruby_tinno"))))
            if value is not None
        ]
        data = {
            "code": _code(key),
            "name": text(row.get("ruby_suppliername")),
            "supplier_type": text(row.get("ruby_type")),
            "ledger_name": text(row.get("ruby_ledgername")),
            "address": text(row.get("ruby_address")),
            "place_id": linked(ctx, SUPPLIER, key, "place_id", Place, PLACE, row.get("ruby_placecode")),
            "state_id": linked(ctx, SUPPLIER, key, "state_id", State, STATE, row.get("ruby_statecode")),
            "country_id": linked(
                ctx, SUPPLIER, key, "country_id", Country, COUNTRY, row.get("ruby_countrycode")
            ),
            "phone": text(row.get("ruby_phone")),
            "email": text(row.get("ruby_emailid")),
            "contact_person": text(row.get("ruby_contactperson")),
            "contact_mobile": text(row.get("ruby_contactpersonmobno")),
            "credit_days": converted(
                ctx, SUPPLIER, key, "credit_days", convert.whole, row.get("ruby_creditperiod")
            ),
            "gstin": text(row.get("ruby_gstinno")),
            "pan": text(row.get("ruby_panno")),
            "old_tax_numbers": "\n".join(old_numbers) or None,
            "is_also_customer": bool(
                converted(
                    ctx, SUPPLIER, key, "is_also_customer", convert.flag, row.get("ruby_customerstatus")
                )
            ),
            "customer_code": text(row.get("ruby_customercode")),
        }
        current = current_of(ctx, Supplier, SUPPLIER, key)
        values, ok = validated(ctx, "suppliers", data, current=current, table=SUPPLIER, key=key)
        upsert_by_legacy(
            ctx,
            Supplier,
            SUPPLIER,
            key,
            {
                **values,
                **created_at(ctx, SUPPLIER, key, row.get("ruby_timestamp"), zone),
                **active_values(current, ok),
            },
        )


def load_pharmacy(ctx: RunContext) -> None:
    load_lists(ctx)
    load_items(ctx)
    load_materials(ctx)


def load_suppliers_and_places(ctx: RunContext) -> None:
    load_places(ctx)
    load_suppliers(ctx)


SECTIONS = (
    Section("pharmacy masters", load_pharmacy),
    Section("suppliers and places", load_suppliers_and_places),
)
