"""F-05-T3 (task #40): the masters of A.1 9.13.2 and 9.13.6 to 9.13.11 (PRD #36 req. 5, 9, 11; Master
PRD F-05-T04; tech spec #36 §Testing T3; AC1, AC2, AC4).

Every source is the invented ``sqlite3`` copy of the old table structure (tests/migration/fake_source);
no test connects to SQL Server or to any copy of the current application's data.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select

from app.core.request_context import Actor
from app.modules.masters.catalogue import MASTERS
from app.modules.masters.framework import validate_row
from app.modules.masters.models.billing import CorporateDiscount, GstRate, ReferralAgent, TaxRate
from app.modules.masters.models.clinical import (
    ClinicalField,
    DiagnosisKeyword,
    DocumentType,
    Investigation,
    InvestigationCategory,
)
from app.modules.masters.models.lists import BillCategory, EnquirySource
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
from app.modules.masters.models.treatments import ProcedureMaster, ProcedureRate, TreatmentCategory
from app.modules.migration import engine
from app.modules.migration.models import MigrationValueMap
from app.modules.org.models import Branch
from app.modules.settings.models import NumberSeries, NumberSeriesCounter
from app.modules.settings.numbering import load_last_number
from tests.migration import fake_source

# The masters of 9.13.4 to 9.13.11 this task loads, by model.
MASTER_MODELS = (
    TaxRate,
    GstRate,
    ReferralAgent,
    CorporateDiscount,
    EnquirySource,
    ClinicalField,
    DiagnosisKeyword,
    DocumentType,
    InvestigationCategory,
    Investigation,
    ItemCategory,
    ItemBrand,
    Unit,
    Shelf,
    GenericName,
    Medicine,
    Supplier,
    Place,
    State,
    Country,
    City,
    ProcedureMaster,
    ProcedureRate,
)


@pytest.fixture
def source(tmp_path):
    return fake_source.build(tmp_path / "source.db")


def _run(db, world, path, *, kind="trial"):
    readers: list[Any] = []

    def factory():
        r = fake_source.reader(path)
        readers.append(r)
        return r

    run = engine.run_migration(
        db,
        organisation_id=world.organisation.id,
        operator_id=world.users["admin"].id,
        kind=kind,
        reader_factory=factory,
    )
    assert run.status == "succeeded", run.stop_reason
    return run, readers


def _one(rows):
    assert len(rows) == 1, rows
    return rows[0]


def _by_legacy(db, world, model, table, key):
    return _one(
        db.scalars(
            select(model).where(
                model.organisation_id == world.organisation.id,
                model.legacy_table == table,
                model.legacy_id == str(key),
            )
        ).all()
    )


def _issues(run, rule, table=None) -> list[dict[str, Any]]:
    return [i for i in run.issues if i["rule"] == rule and (table is None or i["table"] == table)]


def _count(db, world, model) -> int:
    return int(
        db.scalar(
            select(func.count()).select_from(model).where(model.organisation_id == world.organisation.id)
        )
    )


def _branch(db, world) -> Branch:
    return _one(
        db.scalars(
            select(Branch).where(Branch.organisation_id == world.organisation.id, Branch.code == "INV")
        ).all()
    )


# --- AC1: every master, exact decimals, repeat runs ----------------------------------------------


def test_every_master_loads_with_exact_decimals(db, world, source):
    _run(db, world, source)
    cosmetic = _by_legacy(db, world, TaxRate, "Tbl_Tax", 2)
    assert (cosmetic.name, cosmetic.cgst_pct, cosmetic.sgst_pct) == ("Cosmetic", Decimal("9"), Decimal("9"))
    assert cosmetic.is_active and not cosmetic.is_cess
    assert _by_legacy(db, world, GstRate, "Tbl_GSTper", 1).percent == Decimal("12.000")
    agent = _by_legacy(db, world, ReferralAgent, "tbl_Agent", 1)
    assert (agent.commission_type, agent.commission_pct, agent.commission_amount) == (
        "percent",
        Decimal("10"),
        None,
    )
    assert (agent.phone, agent.contact_person) == ("0000000001", "Invented Contact")
    agent_two = _by_legacy(db, world, ReferralAgent, "tbl_Agent", 2)
    assert (agent_two.commission_type, agent_two.commission_amount) == ("amount", Decimal("500.00"))
    assert _by_legacy(db, world, CorporateDiscount, "tbl_CorporateDiscount", 1).percent == Decimal("12.5")
    assert _by_legacy(db, world, EnquirySource, "tbl_Enqsource", 1).name == "Invented Newspaper"
    vital = _by_legacy(db, world, ClinicalField, "Tbl_VitalMaster", 1)
    assert (vital.label, vital.unit) == ("Invented Weight", "kg")
    assert _by_legacy(db, world, DiagnosisKeyword, "Tbl_Diagnosis", 1).name == "Invented Acne"
    assert _by_legacy(db, world, DocumentType, "Tbl_DocumentType", 1).applies_to == "Patient"
    category = _by_legacy(db, world, InvestigationCategory, "tbl_LabCategory", 1)
    test = _by_legacy(db, world, Investigation, "tbl_Labtest", 1)
    assert (test.cost, test.rate, test.investigation_category_id) == (
        Decimal("150.25"),
        Decimal("300.00"),
        category.id,
    )
    cream = _by_legacy(db, world, Medicine, "Tbl_Item", "IT001")
    assert (cream.item_code, cream.name, cream.kind) == ("IT001", "Invented Cream 1", "medicine")
    assert (cream.last_purchase_rate, cream.sales_margin_pct, cream.units_per_pack, cream.reorder_level) == (
        Decimal("12.35"),
        Decimal("20.5"),
        Decimal("1"),
        Decimal("5"),
    )
    assert cream.item_category_id == _by_legacy(db, world, ItemCategory, "Tbl_TradingCategory", 1).id
    assert cream.item_brand_id == _by_legacy(db, world, ItemBrand, "Tbl_Brand", 1).id
    assert cream.sale_unit_id == _by_legacy(db, world, Unit, "Tbl_Uom", 1).id
    assert cream.purchase_unit_id == cream.sale_unit_id
    assert cream.shelf_id == _by_legacy(db, world, Shelf, "Tbl_Shelf", 1).id
    assert cream.generic_name_id == _by_legacy(db, world, GenericName, "Tbl_Drug", 1).id
    gst18 = _by_legacy(db, world, GstRate, "Tbl_GSTper", 2)
    assert cream.gst_rate_id == gst18.id
    assert (cream.hsn_code, cream.barcode, cream.default_dosage, cream.default_days) == (
        "3304",
        "INV0001",
        "1-0-1",
        5,
    )
    supplier = _by_legacy(db, world, Supplier, "Tbl_TradingSupplier", 1)
    assert (supplier.code, supplier.name, supplier.gstin, supplier.pan, supplier.credit_days) == (
        "1",
        "Invented Supplier One",
        "32ABCDE1234F1Z5",
        "ABCDE1234F",
        30,
    )
    assert supplier.place_id == _by_legacy(db, world, Place, "Tbl_Place", 1).id
    assert supplier.state_id == _by_legacy(db, world, State, "Tbl_State", 1).id
    assert supplier.country_id == _by_legacy(db, world, Country, "Tbl_Country", 1).id
    assert "CST-INV-1" in (supplier.old_tax_numbers or "")
    assert supplier.is_active
    assert _by_legacy(db, world, City, "Tbl_City", 1).name == "Invented City"
    laser = _by_legacy(db, world, ProcedureMaster, "tbl_Treatment", 1)
    assert (laser.code, laser.name, laser.clinical_type, laser.hsn_sac, laser.duration_minutes) == (
        "1",
        "Invented Upper Lip Laser",
        "cosmetic",
        "999722",
        30,
    )
    assert laser.tax_rate_id == cosmetic.id
    assert _by_legacy(db, world, ProcedureMaster, "tbl_Treatment", 3).clinical_type == "medical"
    rate = _one(db.scalars(select(ProcedureRate).where(ProcedureRate.procedure_master_id == laser.id)).all())
    assert rate.amount == Decimal("1250.50") and rate.is_active


def test_a_second_run_adds_nothing_and_keeps_added_fields(db, world, source):
    _run(db, world, source)
    before = {m.__tablename__: _count(db, world, m) for m in MASTER_MODELS}
    laser = _by_legacy(db, world, ProcedureMaster, "tbl_Treatment", 1)
    laser.room, laser.consent_required = "Invented Room 2", True
    peels = _one(db.scalars(select(TreatmentCategory).where(TreatmentCategory.name == "Peels")).all())
    laser.treatment_category_id = peels.id  # the clinic moved it on Admin › Masters
    state = _by_legacy(db, world, State, "Tbl_State", 1)
    state.gst_state_code = "32"
    cream = _by_legacy(db, world, Medicine, "Tbl_Item", "IT001")
    cream.schedule, cream.prescription_required = "H", True
    db.flush()

    second, _ = _run(db, world, source)
    added = {table: c["added"] for table, c in second.counts["tables"].items() if c.get("added")}
    assert added == {}
    assert {m.__tablename__: _count(db, world, m) for m in MASTER_MODELS} == before
    db.refresh(laser)
    db.refresh(state)
    db.refresh(cream)
    assert (laser.room, laser.consent_required, laser.treatment_category_id) == (
        "Invented Room 2",
        True,
        peels.id,
    )
    assert state.gst_state_code == "32"
    assert (cream.schedule, cream.prescription_required) == ("H", True)


def test_a_changed_source_value_is_updated(db, world, tmp_path):
    first = fake_source.build(tmp_path / "a.db")
    _run(db, world, first)
    rows = [dict(r) for r in fake_source.ROWS["tbl_Treatment"]]
    rows[0]["tname"] = "Invented Upper Lip Laser Renamed"
    rows[0]["tcost"] = "1300.00"
    second, _ = _run(db, world, fake_source.build(tmp_path / "b.db", rows={"tbl_Treatment": rows}))
    assert second.counts["tables"]["tbl_Treatment"].get("updated", 0) >= 1
    laser = _by_legacy(db, world, ProcedureMaster, "tbl_Treatment", 1)
    assert laser.name == "Invented Upper Lip Laser Renamed"
    # Rates are added, never edited: the rate in force today is the source's.
    from app.modules.masters.billing import local_today
    from app.modules.masters.treatments import rate_on

    in_force = rate_on(db, laser.id, local_today(db, world.organisation.id))
    assert in_force is not None and in_force.amount == Decimal("1300.00")


# --- AC2: inactive, rule-breaking, missing name, legacy masters, dates ----------------------------


def test_inactive_source_values_load_inactive(db, world, source):
    _run(db, world, source)
    assert not _by_legacy(db, world, DiagnosisKeyword, "Tbl_Diagnosis", 2).is_active
    assert not _by_legacy(db, world, ClinicalField, "Tbl_VitalMaster", 2).is_active
    assert not _by_legacy(db, world, ReferralAgent, "tbl_Agent", 2).is_active
    assert not _by_legacy(db, world, GstRate, "Tbl_GSTper", 4).is_active
    assert not _by_legacy(db, world, Medicine, "Tbl_Item", "IT002").is_active  # hidden
    cess = _by_legacy(db, world, TaxRate, "Tbl_Tax", 3)
    assert cess.is_cess and not cess.is_active


def test_a_gst_rate_outside_the_valid_rates_is_loaded_inactive_and_listed(db, world, source):
    run, _ = _run(db, world, source)
    odd = _by_legacy(db, world, GstRate, "Tbl_GSTper", 3)
    assert odd.percent == Decimal("7.5") and not odd.is_active
    assert [(i["legacy_id"], i["field"]) for i in _issues(run, "invalid_gst_rate", "Tbl_GSTper")] == [
        ("3", "percent")
    ]
    assert _by_legacy(db, world, GstRate, "Tbl_GSTper", 1).is_active


def test_the_valid_gst_rates_come_from_the_setting(db, world, source, set_setting):
    set_setting("masters.valid_gst_rates", ["18"], organisation_id=world.organisation.id)
    run, _ = _run(db, world, source)
    assert not _by_legacy(db, world, GstRate, "Tbl_GSTper", 1).is_active  # 12 is no longer valid
    assert _by_legacy(db, world, GstRate, "Tbl_GSTper", 2).is_active
    assert {i["legacy_id"] for i in _issues(run, "invalid_gst_rate", "Tbl_GSTper")} == {"1", "3", "4"}


def test_an_empty_required_name_is_loaded_as_missing_inactive_and_listed(db, world, source):
    run, _ = _run(db, world, source)
    brand = _by_legacy(db, world, ItemBrand, "Tbl_Brand", 2)
    assert brand.name == "(missing name)" and not brand.is_active
    assert [(i["legacy_id"], i["field"]) for i in _issues(run, "required", "Tbl_Brand")] == [("2", "name")]


def test_a_missing_linked_master_becomes_an_inactive_legacy_master(db, world, source):
    run, _ = _run(db, world, source)
    tablet = _by_legacy(db, world, Medicine, "Tbl_Item", "IT002")
    brand = db.get(ItemBrand, tablet.item_brand_id)
    assert brand is not None and not brand.is_active
    assert (brand.legacy_table, brand.legacy_id) == ("Tbl_Brand", "99")
    created = _issues(run, "legacy_master_created", "Tbl_Brand")
    assert [(i["legacy_id"], i["target_table"]) for i in created] == [("99", "item_brand")]
    lab = _by_legacy(db, world, Investigation, "tbl_Labtest", 2)
    legacy_category = db.get(InvestigationCategory, lab.investigation_category_id)
    assert legacy_category is not None and not legacy_category.is_active
    assert lab.is_active  # a reference to an inactive legacy master is allowed
    supplier = _by_legacy(db, world, Supplier, "Tbl_TradingSupplier", 2)
    place = db.get(Place, supplier.place_id)
    assert place is not None and not place.is_active
    # A text with no master stays as text (the generic name), never a new master.
    assert (tablet.generic_name_id, tablet.generic_name_text) == (None, "Invented Unlisted Generic")


def test_a_rule_breaking_value_is_emptied_and_the_row_loaded_inactive(db, world, source):
    run, _ = _run(db, world, source)
    supplier = _by_legacy(db, world, Supplier, "Tbl_TradingSupplier", 2)
    assert supplier.gstin is None and not supplier.is_active
    assert [i["field"] for i in _issues(run, "invalid_value", "Tbl_TradingSupplier")] == ["gstin"]


def test_deleted_treatments_are_built_inactive_from_distinct_lines_only(db, world, source):
    run, readers = _run(db, world, source)
    old_peel = _by_legacy(db, world, ProcedureMaster, "tbl_Treatment", 901)
    assert (old_peel.name, old_peel.clinical_type, old_peel.hsn_sac, old_peel.is_active) == (
        "Invented Old Peel",
        "cosmetic",
        "999722",
        False,
    )
    rate = _one(
        db.scalars(select(ProcedureRate).where(ProcedureRate.procedure_master_id == old_peel.id)).all()
    )
    assert rate.amount == Decimal("800.00")  # the most frequent line
    assert not _by_legacy(db, world, ProcedureMaster, "tbl_Treatment", 902).is_active
    assert {i["legacy_id"] for i in _issues(run, "legacy_master_created", "tbl_Treatment")} == {"901", "902"}
    reads = [cols for table, cols in readers[0].selects if table == "Tbl_OPTreatment"]
    assert reads, "the deleted treatments are read from Tbl_OPTreatment"
    for cols in reads:
        assert all(c.startswith("DISTINCT ") for c in cols)
        assert {c.removeprefix("DISTINCT ") for c in cols} <= {"tid", "tname", "type", "hsncode", "rate"}


def test_placeholder_date_is_empty_and_an_unparseable_text_date_is_listed(db, world, source):
    run, _ = _run(db, world, source)
    corporate = _by_legacy(db, world, CorporateDiscount, "tbl_CorporateDiscount", 1)
    assert corporate.created_at == datetime(2024, 3, 1, 4, 30, tzinfo=UTC)  # 10:00 in Asia/Kolkata
    placeholder = _by_legacy(db, world, Investigation, "tbl_Labtest", 1)
    assert placeholder.created_at.year >= 2026  # 1 January 1900 is empty: the load time is kept
    assert [(i["legacy_id"], i["field"]) for i in _issues(run, "unparsed_date", "tbl_Labtest")] == [
        ("2", "created_at")
    ]


def test_tbl_category_is_merged_and_mapped(db, world, source):
    run, _ = _run(db, world, source)
    cream = _by_legacy(db, world, ItemCategory, "Tbl_TradingCategory", 1)
    assert engine.resolve_in(db, world.organisation.id, "tbl_Category", 1, "item_category") == cream.id
    assert _count(db, world, ItemCategory) == 2


def test_tbl_material_loads_as_inactive_consumables(db, world, source):
    _run(db, world, source)
    gauze = _by_legacy(db, world, Medicine, "tbl_Material", 1)
    assert (gauze.name, gauze.kind, gauze.is_active, gauze.last_purchase_rate) == (
        "Invented Gauze",
        "consumable",
        False,
        Decimal("2.50"),
    )
    assert gauze.sale_unit_id == _by_legacy(db, world, Unit, "Tbl_Uom", 1).id
    assert gauze.item_code != "IT001"


def test_an_item_rate_difference_is_listed(db, world, source):
    run, _ = _run(db, world, source)
    assert [(i["legacy_id"], i["field"]) for i in _issues(run, "derived_difference", "Tbl_ItemRate")] == [
        ("IT002", "last_purchase_rate")
    ]


# --- AC4: last numbers ----------------------------------------------------------------------------


def _last(db, world, key, *, branch_id, period) -> int | None:
    series = db.scalar(
        select(NumberSeries).where(
            NumberSeries.organisation_id == world.organisation.id,
            NumberSeries.key == key,
            NumberSeries.branch_id.is_(None) if branch_id is None else NumberSeries.branch_id == branch_id,
        )
    )
    if series is None:
        return None
    return db.scalar(
        select(NumberSeriesCounter.last_number).where(
            NumberSeriesCounter.series_id == series.id, NumberSeriesCounter.period == period
        )
    )


def test_last_numbers_load_including_the_bill_series(db, world, source):
    run, _ = _run(db, world, source)
    branch = _branch(db, world)
    assert _last(db, world, "patient", branch_id=branch.id, period="") == 1520
    assert _last(db, world, "receipt", branch_id=branch.id, period="2026-27") == 900
    assert _last(db, world, "purchase", branch_id=branch.id, period="2026-27") == 77
    assert _last(db, world, "item_code", branch_id=None, period="") == 300
    assert _last(db, world, "employee_code", branch_id=None, period="") == 15
    pharmacy = _one(db.scalars(select(BillCategory).where(BillCategory.name == "Pharmacy")).all())
    assert _last(db, world, f"bill.{pharmacy.code}", branch_id=branch.id, period="2026-27") == 210
    # BillNo matches no category by rule: listed until the clinic maps it.
    unmapped = {i["legacy_id"] for i in _issues(run, "bill_series_unmapped", "Tbl_Codes")}
    assert "BillNo|1" in unmapped

    consultation = _one(db.scalars(select(BillCategory).where(BillCategory.name == "Consultation")).all())
    row = _one(
        db.scalars(
            select(MigrationValueMap).where(
                MigrationValueMap.kind == "bill_series", MigrationValueMap.old_value_key == "billno"
            )
        ).all()
    )
    row.target_id, row.reviewed_at, row.reviewed_by = (
        consultation.id,
        datetime.now(UTC),
        world.users["admin"].id,
    )
    db.flush()
    _run(db, world, source)
    assert _last(db, world, f"bill.{consultation.code}", branch_id=branch.id, period="2026-27") == 340


def test_last_numbers_are_never_lowered(db, world, source):
    _run(db, world, source)
    branch = _branch(db, world)
    assert (
        load_last_number(
            db,
            organisation_id=world.organisation.id,
            branch_id=branch.id,
            key="patient",
            period="",
            last_number=2000,
        )
        == "raised"
    )
    second, _ = _run(db, world, source)
    assert _last(db, world, "patient", branch_id=branch.id, period="") == 2000
    assert (
        load_last_number(
            db,
            organisation_id=world.organisation.id,
            branch_id=branch.id,
            key="patient",
            period="",
            last_number=10,
        )
        == "kept"
    )
    assert _last(db, world, "patient", branch_id=branch.id, period="") == 2000


def test_load_last_number_creates_the_series_and_counter(db, world):
    branch_id = world.branches[0].id
    outcome = load_last_number(
        db, organisation_id=world.organisation.id, branch_id=branch_id, key="receipt", period="2026-27",
        last_number=41,
    )  # fmt: skip
    assert outcome == "raised"
    assert _last(db, world, "receipt", branch_id=branch_id, period="2026-27") == 41
    # A series that never restarts keeps one counter, whatever period is given.
    load_last_number(
        db, organisation_id=world.organisation.id, branch_id=None, key="item_code", period="2026-27",
        last_number=9,
    )  # fmt: skip
    assert _last(db, world, "item_code", branch_id=None, period="") == 9


def test_legacy_branches_not_in_use_are_listed_and_not_loaded(db, world, source):
    run, _ = _run(db, world, source)
    listed = {i["legacy_id"] for i in _issues(run, "legacy_branch_not_loaded", "Tbl_Codes")}
    assert listed == {"TransId|2", "TransId|3"}
    counters = db.scalars(
        select(NumberSeriesCounter.last_number)
        .join(NumberSeries, NumberSeries.id == NumberSeriesCounter.series_id)
        .where(NumberSeries.organisation_id == world.organisation.id, NumberSeries.key == "receipt")
    ).all()
    assert 5 not in counters and 7 not in counters
    assert "BrandCode|1" not in {i["legacy_id"] for i in run.issues}  # a master-code counter: archived
    assert run.counts["tables"]["Tbl_Codes"].get("counter_archived") == 1


# --- validate_row ---------------------------------------------------------------------------------


def test_validate_row_allows_inactive_references_only_when_asked(db, world):
    org = world.organisation.id
    brand = ItemBrand(organisation_id=org, name="Invented Inactive Brand", is_active=False)
    db.add(brand)
    db.flush()
    actor = Actor(user_id=world.users["admin"].id, organisation_id=org, all_branches=True)
    data = {"item_code": "INV-X1", "name": "Invented Item X", "item_brand_id": brand.id}
    _, errors = validate_row(db, actor, MASTERS["medicines"], data, masters=MASTERS)
    assert [e.code for e in errors] == ["inactive_reference"]
    _, errors = validate_row(db, actor, MASTERS["medicines"], data, masters=MASTERS, allow_inactive_refs=True)
    assert errors == []


def test_an_administrators_reactivation_of_a_material_is_kept(db, world, source):
    _run(db, world, source)
    gauze = _by_legacy(db, world, Medicine, "tbl_Material", 1)
    assert not gauze.is_active
    gauze.is_active = True  # an administrator brought it back into use
    db.flush()
    _run(db, world, source)
    db.refresh(gauze)
    assert gauze.is_active


# --- Verify R15: the same-day rate correction applies only to a rate the migration created --------------


def _laser_rates(db, world) -> tuple[ProcedureMaster, list[ProcedureRate]]:
    laser = _by_legacy(db, world, ProcedureMaster, "tbl_Treatment", 1)
    rates = db.scalars(
        select(ProcedureRate).where(ProcedureRate.procedure_master_id == laser.id).order_by(ProcedureRate.id)
    ).all()
    return laser, list(rates)


def _cost(tmp_path, name, cost):
    rows = [dict(r) for r in fake_source.ROWS["tbl_Treatment"]]
    rows[0]["tcost"] = cost
    return fake_source.build(tmp_path / name, rows={"tbl_Treatment": rows})


def test_a_rate_the_clinic_added_today_is_never_edited_by_a_run(db, world, source):
    from datetime import timedelta

    from app.modules.masters.billing import local_today

    today = local_today(db, world.organisation.id)
    _run(db, world, source)
    laser, [migrated] = _laser_rates(db, world)
    migrated.effective_from = today - timedelta(days=1)  # loaded by an earlier day's run
    clinic = ProcedureRate(
        organisation_id=world.organisation.id,
        procedure_master_id=laser.id,
        amount=Decimal("1400.00"),
        effective_from=today,
        is_active=True,
    )
    db.add(clinic)
    db.flush()
    run, _ = _run(db, world, source)  # the source still says 1250.50
    db.refresh(clinic)
    assert clinic.amount == Decimal("1400.00")
    conflicts = _issues(run, "rate_conflict", "tbl_Treatment")
    assert [(i["legacy_id"], i["target_table"], i["target_id"]) for i in conflicts] == [
        ("1", "procedure_rate", clinic.id)
    ]
    assert len(_laser_rates(db, world)[1]) == 2


def test_a_rate_a_run_added_today_is_corrected_by_a_later_run_the_same_day(db, world, source, tmp_path):
    from datetime import timedelta

    from app.modules.masters.billing import local_today

    today = local_today(db, world.organisation.id)
    _run(db, world, source)
    _, [migrated] = _laser_rates(db, world)
    migrated.effective_from = today - timedelta(days=1)
    db.flush()
    _run(db, world, _cost(tmp_path, "a.db", "1300.00"))
    _, rates = _laser_rates(db, world)
    assert [r.amount for r in rates] == [Decimal("1250.50"), Decimal("1300.00")]
    run, _ = _run(db, world, _cost(tmp_path, "b.db", "1350.00"))
    _, again = _laser_rates(db, world)
    assert [r.amount for r in again] == [Decimal("1250.50"), Decimal("1350.00")]
    assert run.counts["tables"]["tbl_Treatment"].get("rate_corrected") == 1
    assert _issues(run, "rate_conflict") == []


# --- Verify R16: an existing material is still deactivated by a broken rule ----------------------------


def test_an_existing_material_is_deactivated_when_its_row_breaks_a_rule(db, world, source, tmp_path):
    _run(db, world, source)
    gauze = _by_legacy(db, world, Medicine, "tbl_Material", 1)
    gauze.is_active = True  # an administrator's reactivation
    db.flush()
    rows = [{**fake_source.ROWS["tbl_Material"][0], "matname": ""}]
    run, _ = _run(db, world, fake_source.build(tmp_path / "broken.db", rows={"tbl_Material": rows}))
    db.refresh(gauze)
    assert gauze.is_active is False
    assert ("1", "name") in {(i["legacy_id"], i["field"]) for i in _issues(run, "required", "tbl_Material")}
