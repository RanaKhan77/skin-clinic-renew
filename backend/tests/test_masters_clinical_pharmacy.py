"""Clinical and pharmacy masters, suppliers and geography (F-04-T2; Master PRD F-04-T05, F-04-T06;
PRD #25 req. 6, 7, 11; tech spec #25 §Contracts tables 11 to 26 (migration 2), §Testing T2).

AC1 every T2 master created with every field and read back exactly; AC2 medicine item code from the
``item_code`` series, unique item and supplier codes, schedule choices, a state's GST code; AC3
``branch.state_id`` of another organisation refused, the Pharmacist's rights, another
organisation's rows answer 404; AC4 the migration round trip.

All names, codes and numbers are invented.
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import inspect

from app.devdata.synthetic import Synthetic
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin/masters"
BRANCHES = "/api/v1/admin/branches"

CLINICAL = (
    "diagnosis-keywords",
    "document-types",
    "investigation-categories",
    "investigations",
    "clinical-fields",
)
PHARMACY = ("item-categories", "item-brands", "units", "shelves", "generic-names", "medicines", "suppliers")
GEOGRAPHY = ("countries", "states", "places", "cities")
T2_MASTERS = (*CLINICAL, *PHARMACY, *GEOGRAPHY)
T2_TABLES = (
    "diagnosis_keyword",
    "document_type",
    "investigation_category",
    "investigation",
    "clinical_field",
    "item_category",
    "item_brand",
    "unit",
    "shelf",
    "generic_name",
    "country",
    "state",
    "place",
    "city",
    "medicine",
    "supplier",
)
T1_HEAD = "a4c7e2f91b35"


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _create(client, headers, master, body):
    return client.post(f"{API}/{master}", headers={**headers, **_key()}, json=body)


def _made(client, headers, master, body) -> dict:
    r = _create(client, headers, master, body)
    assert r.status_code == 201, (master, r.text)
    return r.json()


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _role_user(db, world, role_code, username, seed):
    return Synthetic(db, seed=seed).user(
        world.organisation, username, PASSWORD, roles=[world.roles[role_code]], branches=world.branches
    )


def _same(shown, value) -> bool:
    if isinstance(value, str) and isinstance(shown, str):
        try:
            return Decimal(shown) == Decimal(value) and shown == value
        except ArithmeticError:
            return shown == value
    return shown == value


# --- AC4: schema ---------------------------------------------------------------------------------


def test_migration_creates_the_t2_master_tables(engine):
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    for table in T2_TABLES:
        assert table in tables, table
        cols = {c["name"] for c in insp.get_columns(table)}
        assert {
            "id",
            "organisation_id",
            "is_active",
            "version",
            "created_by",
            "legacy_source",
            "legacy_id",
        } <= cols
        assert f"uq_{table}_legacy" in {ix["name"] for ix in insp.get_indexes(table)}, table
    cols = {c["name"]: c for c in insp.get_columns("medicine")}
    assert str(cols["last_purchase_rate"]["type"]) == "NUMERIC(12, 2)"
    assert str(cols["sales_margin_pct"]["type"]) == "NUMERIC(7, 3)"
    assert str(cols["units_per_pack"]["type"]) == "NUMERIC(12, 3)"
    assert cols["item_code"]["nullable"] is False
    cols = {c["name"]: c for c in insp.get_columns("investigation")}
    assert str(cols["rate"]["type"]) == "NUMERIC(12, 2)"
    fks = {(fk["constrained_columns"][0], fk["referred_table"]) for fk in insp.get_foreign_keys("branch")}
    assert ("state_id", "state") in fks


def test_t2_migration_round_trips(engine):
    """AC4: downgrade to T1's revision removes exactly the T2 tables and the branch.state_id key;
    upgrade restores them."""
    from alembic.config import Config

    from alembic import command
    from app.core.db import _normalise
    from tests.conftest import BACKEND, TEST_URI

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    try:
        command.downgrade(cfg, T1_HEAD)
        insp = inspect(engine)
        down = set(insp.get_table_names())
        branch_fks = {fk["referred_table"] for fk in insp.get_foreign_keys("branch")}
    finally:
        command.upgrade(cfg, "head")
    assert not down & set(T2_TABLES)
    assert {"payment_mode", "tax_rate", "branch"} <= down
    assert "state" not in branch_fks
    assert set(T2_TABLES) <= set(inspect(engine).get_table_names())


def test_catalogue_declares_every_t2_master_soundly():
    from app.modules.masters.catalogue import MASTERS, check_catalogue

    assert set(T2_MASTERS) <= set(MASTERS)
    assert check_catalogue(MASTERS.values()) == []
    for key in T2_MASTERS:
        assert MASTERS[key].model.__tablename__ in T2_TABLES


# --- AC1: each master with every field, exact values ----------------------------------------------


def _refs(client, admin) -> dict[str, int]:
    """One active row of every master the full samples refer to."""
    ids = {}
    for master, body in (
        ("item-categories", {"name": "Invented Creams", "code": "ICR"}),
        ("item-brands", {"name": "Invented Brand", "code": "IBR"}),
        ("units", {"name": "Invented Strip", "code": "STP"}),
        ("shelves", {"name": "Invented Shelf A"}),
        ("generic-names", {"name": "Invented Generic"}),
        ("gst-rates", {"name": "12%", "percent": "12"}),
        ("countries", {"name": "Invented Country", "code": "IC"}),
        ("investigation-categories", {"name": "Invented Lab Group"}),
    ):
        ids[master] = _made(client, admin, master, body)["id"]
    ids["states"] = _made(
        client, admin, "states",
        {"name": "Invented State", "code": "IST", "gst_state_code": "97", "country_id": ids["countries"]},
    )["id"]  # fmt: skip
    ids["places"] = _made(client, admin, "places", {"name": "Invented Town", "code": "ITW"})["id"]
    return ids


def _full_samples(ids: dict[str, int]) -> dict[str, dict]:
    return {
        "diagnosis-keywords": {"name": "Invented Keyword", "code": "IKW", "sort_order": 3},
        "document-types": {
            "name": "Invented Document",
            "code": "IDOC",
            "applies_to": "Patient",
            "sort_order": 1,
        },
        "investigation-categories": {"name": "Invented Panel", "code": "IPN", "sort_order": 2},
        "investigations": {
            "name": "Invented Test",
            "description": "An invented investigation.",
            "investigation_category_id": ids["investigation-categories"],
            "cost": "120.50",
            "rate": "350.25",
            "reference_range": "1.0 - 2.0 invented units",
        },
        "clinical-fields": {
            "label": "Invented Vital",
            "unit": "iu",
            "field_type": "number",
            "normal_range": "10 - 20",
            "sort_order": 4,
            "required": True,
        },
        "item-categories": {"name": "Invented Lotions", "code": "ILO", "sort_order": 5},
        "item-brands": {"name": "Invented Maker", "code": "IMK", "sort_order": 6},
        "units": {"name": "Invented Tube", "code": "ITB", "sort_order": 7},
        "shelves": {"name": "Invented Shelf B", "code": "SHB", "sort_order": 8},
        "generic-names": {"name": "Invented Molecule", "code": "IMO", "sort_order": 9},
        "countries": {"name": "Invented Land", "code": "IL", "sort_order": 1},
        "states": {
            "name": "Invented Province",
            "code": "IPR",
            "gst_state_code": "98",
            "country_id": ids["countries"],
            "sort_order": 2,
        },
        "places": {"name": "Invented Village", "code": "IVL", "sort_order": 3},
        "cities": {"name": "Invented City", "code": "ICT", "sort_order": 4},
        "medicines": {
            "item_code": "INV-001",
            "name": "Invented Cream 15 g",
            "kind": "medicine",
            "item_category_id": ids["item-categories"],
            "item_brand_id": ids["item-brands"],
            "sale_unit_id": ids["units"],
            "purchase_unit_id": ids["units"],
            "units_per_pack": "10.000",
            "reorder_level": "25.500",
            "sales_margin_pct": "12.345",
            "last_purchase_rate": "1234567.89",
            "hsn_code": "300490",
            "gst_rate_id": ids["gst-rates"],
            "barcode": "8900000000017",
            "generic_name_id": ids["generic-names"],
            "generic_name_text": "Invented generic text",
            "default_dosage": "Apply twice a day",
            "default_days": 14,
            "notes": "Invented note.",
            "shelf_id": ids["shelves"],
            "schedule": "H",
            "prescription_required": True,
            "min_stock": "5.000",
            "max_discount_pct": "7.500",
        },
        "suppliers": {
            "code": "SUP-01",
            "name": "Invented Distributors",
            "supplier_type": "Distributor",
            "ledger_name": "Invented Distributors Ledger",
            "address": "1 Invented Street",
            "place_id": ids["places"],
            "state_id": ids["states"],
            "country_id": ids["countries"],
            "phone": "0000000001",
            "email": "orders@invented.example",
            "contact_person": "Invented Contact",
            "contact_mobile": "0000000002",
            "credit_days": 30,
            "gstin": "97AAAAA0000A1Z5",
            "pan": "AAAAA0000A",
            "old_tax_numbers": "CST 000; TIN 000",
            "is_also_customer": True,
            "customer_code": "CUS-01",
            "drug_licence_number": "DL-INV-0001",
            "bank_details": "Invented Bank, account 000000",
        },
    }


@pytest.mark.parametrize("master", T2_MASTERS)
def test_each_t2_master_is_created_with_every_field_and_read_back_exactly(master, client, admin):
    from app.modules.masters.catalogue import MASTERS

    ids = _refs(client, admin)
    body = _full_samples(ids)[master]
    # The sample sets every field the master declares.
    assert set(body) == {f.name for f in MASTERS[master].fields}, master
    row = _made(client, admin, master, body)
    shown = client.get(f"{API}/{master}/{row['id']}", headers=admin)
    assert shown.status_code == 200, shown.text
    for values in (row["values"], shown.json()["values"]):
        for name, value in body.items():
            assert _same(values[name], value), (master, name, values[name], value)
    # Edit and deactivate as on every master; nothing is deleted.
    r = client.post(f"{API}/{master}/{row['id']}/deactivate", headers=admin, json={"version": row["version"]})
    assert r.status_code == 200 and r.json()["is_active"] is False


def test_money_margin_and_gst_are_exact_decimals(client, admin):
    ids = _refs(client, admin)
    med = _made(
        client, admin, "medicines",
        {"name": "Invented Exact Gel", "item_code": "EXA-1", "last_purchase_rate": "0.10",
         "sales_margin_pct": "33.333", "gst_rate_id": ids["gst-rates"]},
    )  # fmt: skip
    assert med["values"]["last_purchase_rate"] == "0.10"
    assert med["values"]["sales_margin_pct"] == "33.333"
    r = _create(
        client, admin, "medicines", {"name": "Too Fine", "item_code": "EXA-2", "last_purchase_rate": "1.001"}
    )
    assert r.status_code == 422 and r.json()["error"]["field"] == "last_purchase_rate"
    r = _create(
        client,
        admin,
        "medicines",
        {"name": "Too Much Off", "item_code": "EXA-3", "max_discount_pct": "100.5"},
    )
    assert r.status_code == 422 and r.json()["error"]["field"] == "max_discount_pct"


# --- AC2: item code series, unique codes, schedule, GST state code --------------------------------


def test_blank_item_code_takes_the_next_item_code_number(client, admin, db, world):
    from app.modules.settings.numbering import format_number

    first = _made(client, admin, "medicines", {"name": "Invented Auto One"})
    second = _made(client, admin, "medicines", {"name": "Invented Auto Two", "item_code": "  "})
    expected = [format_number("IT{number}", number=n, padding=5, branch_code="", fy="") for n in (1, 2)]
    assert [first["values"]["item_code"], second["values"]["item_code"]] == expected
    # A code typed by hand is kept and does not use the series.
    typed = _made(client, admin, "medicines", {"name": "Invented Typed", "item_code": "HAND-9"})
    assert typed["values"]["item_code"] == "HAND-9"
    third = _made(client, admin, "medicines", {"name": "Invented Auto Three"})
    assert third["values"]["item_code"] == format_number(
        "IT{number}", number=3, padding=5, branch_code="", fy=""
    )
    # An edit cannot clear the code.
    r = client.patch(
        f"{API}/medicines/{first['id']}", headers=admin, json={"version": first["version"], "item_code": ""}
    )
    assert r.status_code == 422 and r.json()["error"] == {
        **r.json()["error"],
        "field": "item_code",
        "code": "required",
    }


def test_the_series_skips_a_number_already_typed_by_hand(client, admin):
    from app.modules.settings.numbering import format_number

    taken = format_number("IT{number}", number=1, padding=5, branch_code="", fy="")
    _made(client, admin, "medicines", {"name": "Invented Hand Typed", "item_code": taken.lower()})
    auto = _made(client, admin, "medicines", {"name": "Invented Auto"})
    assert auto["values"]["item_code"].lower() != taken.lower()


def test_item_and_supplier_codes_are_unique_per_organisation(client, admin, other_world):
    _made(client, admin, "medicines", {"name": "Invented One", "item_code": "DUP-1"})
    r = _create(client, admin, "medicines", {"name": "Invented Two", "item_code": "dup-1"})
    assert r.status_code == 409 and r.json()["error"]["field"] == "item_code"
    _made(client, admin, "suppliers", {"name": "Invented Supplier", "code": "SDUP"})
    r = _create(client, admin, "suppliers", {"name": "Another Supplier", "code": "sdup"})
    assert r.status_code == 409 and r.json()["error"]["field"] == "code"
    # Another organisation may use the same codes.
    foreign = sign_in(client, other_world.users["admin"].username)
    _made(client, foreign, "medicines", {"name": "Invented One", "item_code": "DUP-1"})
    _made(client, foreign, "suppliers", {"name": "Invented Supplier", "code": "SDUP"})


def test_schedule_and_kind_accept_only_their_choices(client, admin):
    for field, value in (("schedule", "Z"), ("schedule", "h"), ("kind", "device")):
        r = _create(client, admin, "medicines", {"name": f"Invented {field} {value}", field: value})
        assert r.status_code == 422, (field, value, r.text)
        assert r.json()["error"]["field"] == field
    made = _made(client, admin, "medicines", {"name": "Invented Default Choices"})
    assert made["values"]["schedule"] == "none" and made["values"]["kind"] == "medicine"
    assert made["values"]["prescription_required"] is False
    for schedule in ("H1", "X"):
        assert _made(client, admin, "medicines", {"name": f"Invented {schedule}", "schedule": schedule})


def test_clinical_field_type_accepts_only_number_or_text(client, admin):
    r = _create(client, admin, "clinical-fields", {"label": "Invented Bad", "field_type": "photo"})
    assert r.status_code == 422 and r.json()["error"]["field"] == "field_type"
    assert _made(client, admin, "clinical-fields", {"label": "Invented Note", "field_type": "text"})


def test_a_state_carries_its_gst_state_code(client, admin):
    state = _made(client, admin, "states", {"name": "Invented Coast", "gst_state_code": "96"})
    assert client.get(f"{API}/states/{state['id']}", headers=admin).json()["values"]["gst_state_code"] == "96"
    for bad in ("9", "ABC", "9a"):
        r = _create(client, admin, "states", {"name": f"Invented Bad {bad}", "gst_state_code": bad})
        assert r.status_code == 422 and r.json()["error"]["field"] == "gst_state_code", bad
    r = _create(client, admin, "states", {"name": "Invented Same Code", "gst_state_code": "96"})
    assert r.status_code == 409 and r.json()["error"]["field"] == "gst_state_code"


def test_used_in_counts_the_medicines_of_a_category(client, admin):
    ids = _refs(client, admin)
    _made(client, admin, "medicines", {"name": "Invented Used", "item_category_id": ids["item-categories"]})
    items = client.get(f"{API}/item-categories?q=creams", headers=admin).json()["items"]
    assert items[0]["used_in"] == [{"table": "medicine", "count": 1}]


# --- AC3: branch.state_id, permissions, isolation -------------------------------------------------


def _branch(client, admin, world):
    branch = world.branches[0]
    r = client.get(f"{BRANCHES}/{branch.id}", headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def test_branch_state_must_be_a_state_of_the_organisation(client, admin, world, other_world):
    own = _made(client, admin, "states", {"name": "Invented Home State", "gst_state_code": "95"})
    foreign = sign_in(client, other_world.users["admin"].username)
    theirs = _made(client, foreign, "states", {"name": "Zeta Far State", "gst_state_code": "94"})

    branch = _branch(client, admin, world)
    for state_id in (theirs["id"], 987654321):
        r = client.patch(
            f"{BRANCHES}/{branch['id']}",
            headers=admin,
            json={"version": branch["version"], "state_id": state_id},
        )
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "unknown_reference" and r.json()["error"]["field"] == "state_id"
        assert "Zeta Far State" not in r.text
        body = {"code": f"S{state_id % 1000}", "name": "Invented Annex", "state_id": state_id}
        r = client.post(BRANCHES, headers={**admin, **_key()}, json=body)
        assert r.status_code == 422 and r.json()["error"]["field"] == "state_id"

    r = client.patch(
        f"{BRANCHES}/{branch['id']}",
        headers=admin,
        json={"version": branch["version"], "state_id": own["id"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["state_id"] == own["id"]
    r = client.post(
        BRANCHES,
        headers={**admin, **_key()},
        json={"code": "STNEW", "name": "Invented New", "state_id": own["id"]},
    )
    assert r.status_code == 201, r.text
    assert r.json()["state_id"] == own["id"]


def test_inactive_state_stays_on_its_branch_and_is_refused_for_another(client, admin, world):
    state = _made(client, admin, "states", {"name": "Invented Fading State"})
    branch = _branch(client, admin, world)
    branch = client.patch(
        f"{BRANCHES}/{branch['id']}",
        headers=admin,
        json={"version": branch["version"], "state_id": state["id"]},
    ).json()
    client.post(f"{API}/states/{state['id']}/deactivate", headers=admin, json={"version": state["version"]})
    r = client.patch(
        f"{BRANCHES}/{branch['id']}",
        headers=admin,
        json={"version": branch["version"], "name": "Invented Renamed", "state_id": state["id"]},
    )
    assert r.status_code == 200, r.text
    other = world.branches[1]
    other_row = client.get(f"{BRANCHES}/{other.id}", headers=admin).json()
    r = client.patch(
        f"{BRANCHES}/{other.id}",
        headers=admin,
        json={"version": other_row["version"], "state_id": state["id"]},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "inactive_reference"


def test_pharmacist_maintains_pharmacy_masters_and_only_reads_geography(client, admin, db, world):
    pharmacist = _role_user(db, world, "pharmacist", "orga.pharmacist2", 71)
    headers = sign_in(client, pharmacist.username)
    for master, body in (
        ("item-categories", {"name": "Invented Ointments"}),
        ("item-brands", {"name": "Invented Labs"}),
        ("units", {"name": "Invented Bottle"}),
        ("shelves", {"name": "Invented Shelf C"}),
        ("generic-names", {"name": "Invented Base"}),
        ("medicines", {"name": "Invented Pharmacist Gel"}),
        ("suppliers", {"name": "Invented Pharmacist Supplier", "code": "PSUP"}),
    ):
        row = _made(client, headers, master, body)
        r = client.patch(
            f"{API}/{master}/{row['id']}",
            headers=headers,
            json={"version": row["version"], "name": body["name"] + " 2"},
        )
        assert r.status_code == 200, (master, r.text)
        r = client.post(
            f"{API}/{master}/{row['id']}/deactivate", headers=headers, json={"version": r.json()["version"]}
        )
        assert r.status_code == 200, (master, r.text)
    for master in GEOGRAPHY:
        assert client.get(f"{API}/{master}", headers=headers).status_code == 200, master
        r = _create(client, headers, master, {"name": f"Invented {master} by pharmacist"})
        assert r.status_code == 403, (master, r.status_code)
    state = _made(client, admin, "states", {"name": "Invented Pharmacy State"})
    r = client.patch(
        f"{API}/states/{state['id']}", headers=headers, json={"version": state["version"], "name": "X"}
    )
    assert r.status_code == 403
    for master in CLINICAL:
        assert client.get(f"{API}/{master}", headers=headers).status_code == 403, master
    visible = {m["key"]: m for m in client.get(API, headers=headers).json()}
    assert visible["medicines"]["may_manage"] is True and visible["suppliers"]["may_manage"] is True
    assert visible["states"]["may_manage"] is False
    assert "investigations" not in visible


def test_manager_reads_t2_masters_but_cannot_write(client, admin, db, world):
    manager = _role_user(db, world, "manager", "orga.manager2", 72)
    headers = sign_in(client, manager.username)
    for master in T2_MASTERS:
        assert client.get(f"{API}/{master}", headers=headers).status_code == 200, master
    for master, body in (("medicines", {"name": "Invented"}), ("diagnosis-keywords", {"name": "Invented"})):
        assert _create(client, headers, master, body).status_code == 403


def test_another_organisations_rows_answer_not_found(client, admin, other_world):
    foreign = sign_in(client, other_world.users["admin"].username)
    category = _made(client, foreign, "item-categories", {"name": "Zeta Category"})
    medicine = _made(
        client, foreign, "medicines", {"name": "Zeta Medicine", "item_category_id": category["id"]}
    )
    supplier = _made(client, foreign, "suppliers", {"name": "Zeta Supplier"})
    for master, row in (("medicines", medicine), ("suppliers", supplier), ("item-categories", category)):
        assert client.get(f"{API}/{master}/{row['id']}", headers=admin).status_code == 404
        r = client.patch(
            f"{API}/{master}/{row['id']}", headers=admin, json={"version": row["version"], "name": "Taken"}
        )
        assert r.status_code == 404
    # A reference to another organisation's row is refused like a missing one.
    r = _create(client, admin, "medicines", {"name": "Invented Borrower", "item_category_id": category["id"]})
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_reference"
    assert "Zeta Category" not in r.text
    listed = client.get(f"{API}/medicines?status=all", headers=admin).json()
    assert "Zeta Medicine" not in str(listed)


def test_a_series_item_code_longer_than_the_field_answers_item_code_too_long(client, admin):
    """Verify R3: a custom item_code format can make numbers the item code field cannot hold."""
    long_pattern = "INVENTED-VERY-LONG-ITEM-PREFIX-{number}"
    body = {"key": "item_code", "pattern": long_pattern, "padding": 5, "reset_rule": "never", "version": None}
    r = client.put("/api/v1/admin/number-series", headers=admin, json=body)
    assert r.status_code == 200, r.text
    r = _create(client, admin, "medicines", {"name": "Invented Long Code"})
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["code"] == "item_code_too_long" and error["field"] == "item_code"
    assert "INVENTED" not in error["message"]
    # A code typed by hand still works.
    _made(client, admin, "medicines", {"name": "Invented Hand Code", "item_code": "HAND-LONG-1"})
