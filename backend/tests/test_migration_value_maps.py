"""F-05-T3 (task #40): value maps of the free-text lists, starting values, treatment category
proposals, archive-only sections and the API key (PRD #36 req. 7, 8, 9, 11; Master PRD F-05-T05;
REQ-MD-005, REQ-MD-006, REQ-MD-007; tech spec #36 §Testing T3; AC3, AC5).

Every source is the invented ``sqlite3`` copy of the old table structure (tests/migration/fake_source);
no test connects to SQL Server or to any copy of the current application's data.
"""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select

from app.modules.masters.models.lists import (
    AppointmentType,
    BillCategory,
    EnquirySource,
    Gender,
    PaymentMode,
    PurchaseType,
)
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.migration import engine
from app.modules.migration.models import LegacyRecord, MigrationMap, MigrationRun, MigrationValueMap
from app.modules.org.models import Branch
from app.modules.settings.models import NumberSeries
from app.modules.settings.service import get_setting
from tests.migration import fake_source

HISTORY = {
    "Tbl_PaymentDetails",
    "Tbl_PatientBills",
    "Tbl_PatientBillsConsumables",
    "Tbl_AppointmentEntry",
    "Tbl_Purchase",
    "Tbl_PurchaseDetails",
    "Tbl_WalkInPatient",
    "Tbl_Patient",
}
# The starting treatment categories of A.1 9.13.6.
CATEGORIES = {
    "Laser hair reduction",
    "Laser skin treatments",
    "Peels",
    "Facials",
    "Injectables",
    "Hair restoration",
    "Skin procedures",
    "Surgical procedures",
    "Weight management",
    "Tests",
    "Other services",
    "Not a treatment (money entries)",
}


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
    assert run.status in ("succeeded", "rolled_back"), run.stop_reason
    return run, readers


def _one(rows):
    assert len(rows) == 1, rows
    return rows[0]


class _Maps(dict):
    """Value maps by normalised old value; a missing one fails as an assertion."""

    def __missing__(self, key: str) -> MigrationValueMap:
        raise AssertionError(f"no value map for {key!r}; found {sorted(self)}")


def _maps(db, world, kind) -> dict[str, MigrationValueMap]:
    return _Maps(
        {
            m.old_value_key: m
            for m in db.scalars(
                select(MigrationValueMap).where(
                    MigrationValueMap.organisation_id == world.organisation.id, MigrationValueMap.kind == kind
                )
            )
        }
    )


def _named(db, world, model, name):
    return _one(
        db.scalars(
            select(model).where(model.organisation_id == world.organisation.id, model.name == name)
        ).all()
    )


# --- AC3: distinct values and counts only ---------------------------------------------------------


def test_value_maps_read_distinct_values_of_one_column_only(db, world, source):
    _, readers = _run(db, world, source)
    reads = [(t, cols) for t, cols in readers[0].selects if t in HISTORY]
    assert {t for t, _ in reads} >= HISTORY - {"Tbl_PatientBillsConsumables"}
    for table, cols in reads:
        assert len(cols) == 1 and cols[0].startswith("DISTINCT "), (table, cols)
    patient_columns = {cols[0] for t, cols in reads if t == "Tbl_Patient"}
    assert patient_columns == {"DISTINCT gender", "DISTINCT reference"}


def test_payment_modes_propose_the_locked_cash_and_nil_is_not_a_mode(db, world, source):
    run, _ = _run(db, world, source)
    maps = _maps(db, world, "payment_mode")
    cash = _one(
        db.scalars(
            select(PaymentMode).where(
                PaymentMode.organisation_id == world.organisation.id, PaymentMode.system_code == "cash"
            )
        ).all()
    )
    assert (maps["cash"].target_id, maps["cash"].proposed_by, maps["cash"].row_count) == (cash.id, "rule", 3)
    assert maps["nil"].not_a_value and maps["nil"].target_id is None and maps["nil"].row_count == 2
    card = _named(db, world, PaymentMode, "CARD")
    assert (maps["card"].target_id, maps["card"].proposed_by) == (card.id, "created")
    assert maps["upi"].target_id == _named(db, world, PaymentMode, "upi").id
    assert run.counts["value_maps"]["payment_mode"]["values"] == 4


def test_genders_and_the_empty_value_map_to_not_stated(db, world, source):
    _run(db, world, source)
    maps = _maps(db, world, "gender")
    assert maps["female"].row_count == 3  # two patients and one walk-in buyer
    assert maps[""].target_id == _named(db, world, Gender, "Not stated").id
    assert maps["male"].target_id == _named(db, world, Gender, "Male").id


def test_bill_categories_are_built_with_their_series(db, world, source):
    _run(db, world, source)
    maps = _maps(db, world, "bill_category")
    assert set(maps) == {"consultation", "procedure", "pharmacy", "consumables"}
    assert maps["consumables"].source == "Tbl_PatientBillsConsumables"
    branch = _one(
        db.scalars(
            select(Branch).where(Branch.organisation_id == world.organisation.id, Branch.code == "INV")
        ).all()
    )
    for key, row in maps.items():
        category = db.get(BillCategory, row.target_id)
        assert category is not None and category.is_active, key
        series = db.scalar(
            select(NumberSeries).where(
                NumberSeries.branch_id == branch.id, NumberSeries.key == f"bill.{category.code}"
            )
        )
        assert series is not None, key
    pharmacy = _maps(db, world, "bill_series")
    assert pharmacy["billnopharma"].target_id == maps["pharmacy"].target_id
    assert pharmacy["billno"].target_id is None and pharmacy["billno"].proposed_by == "none"
    assert "patientid" not in pharmacy  # only the bill counters


def test_appointment_and_purchase_types(db, world, source):
    _run(db, world, source)
    appointments = _maps(db, world, "appointment_type")
    consultation = _one(
        db.scalars(
            select(AppointmentType).where(
                AppointmentType.organisation_id == world.organisation.id,
                AppointmentType.system_code == "consultation",
            )
        ).all()
    )
    assert appointments["consultation"].target_id == consultation.id
    assert appointments["invented review"].proposed_by == "created"
    purchases = _maps(db, world, "purchase_type")
    assert purchases["invented for sale"].row_count == 2
    assert purchases["invented for sale"].target_id == _named(db, world, PurchaseType, "Invented For Sale").id


def test_referral_sources_map_to_enquiry_sources_or_other(db, world, source):
    _run(db, world, source)
    maps = _maps(db, world, "referral_source")
    phone = _named(db, world, EnquirySource, "Phone")
    assert (maps["phone"].target_id, maps["phone"].row_count) == (phone.id, 2)
    assert maps["invented friend"].target_id == _named(db, world, EnquirySource, "Other").id
    assert maps[""].not_a_value


def test_a_reviewed_map_is_not_re_proposed(db, world, source):
    _run(db, world, source)
    card = _named(db, world, PaymentMode, "CARD")
    row = _maps(db, world, "payment_mode")["cash"]
    row.target_id, row.reviewed_at, row.reviewed_by = card.id, datetime.now(UTC), world.users["admin"].id
    db.flush()
    second, _ = _run(db, world, source)
    db.refresh(row)
    assert row.target_id == card.id
    counts = second.counts["value_maps"]["payment_mode"]
    assert counts.get("updated", 0) == 0 and counts.get("created", 0) == 0


# --- Starting values and treatment categories -----------------------------------------------------


def test_starting_values_are_seeded_once_and_listed(db, world, source):
    first, _ = _run(db, world, source)
    names = set(
        db.scalars(
            select(TreatmentCategory.name).where(TreatmentCategory.organisation_id == world.organisation.id)
        )
    )
    assert names == CATEGORIES
    sources = set(
        db.scalars(select(EnquirySource.name).where(EnquirySource.organisation_id == world.organisation.id))
    )
    assert sources == {"Invented Newspaper", "Phone", "Walk-in", "Website", "WhatsApp", "Other"}
    assert first.counts["starting_values"]["enquiry_source"] == {"seeded": 4, "present": 1}
    assert first.counts["starting_values"]["treatment_category"] == {"seeded": 12}
    assert first.counts["starting_values"]["gender"] == {"seeded": 1}
    listed = db.scalars(
        select(MigrationMap).where(
            MigrationMap.organisation_id == world.organisation.id,
            MigrationMap.legacy_table == "starting_values",
        )
    ).all()
    assert len(listed) == 12 + 5 + 1

    # Renamed by the clinic, a seeded value is not seeded again.
    walk_in = _named(db, world, EnquirySource, "Walk-in")
    walk_in.name = "Invented Walk In"
    db.flush()
    second, _ = _run(db, world, source)
    assert second.counts["starting_values"]["enquiry_source"] == {"present": 5}
    assert second.counts["starting_values"]["treatment_category"] == {"present": 12}
    sources = set(
        db.scalars(select(EnquirySource.name).where(EnquirySource.organisation_id == world.organisation.id))
    )
    assert "Walk-in" not in sources


def test_treatment_categories_are_proposed_by_keyword(db, world, source):
    _run(db, world, source)

    def category_of(tid):
        treatment = _one(
            db.scalars(
                select(ProcedureMaster).where(
                    ProcedureMaster.organisation_id == world.organisation.id,
                    ProcedureMaster.legacy_table == "tbl_Treatment",
                    ProcedureMaster.legacy_id == str(tid),
                )
            ).all()
        )
        found = (
            db.get(TreatmentCategory, treatment.treatment_category_id)
            if treatment.treatment_category_id
            else None
        )
        return found.name if found else None

    assert category_of(1) == "Laser hair reduction"
    assert category_of(2) == "Peels"
    assert category_of(3) == "Weight management"
    assert category_of(4) == "Not a treatment (money entries)"
    assert category_of(5) is None
    maps = _maps(db, world, "treatment_category")
    assert maps["invented upper lip laser"].proposed_by == "rule"
    assert maps["invented mystery service"].proposed_by == "none"


# --- AC5: secrets and archive-only sections -------------------------------------------------------


@pytest.mark.parametrize("kind", ["trial", "final"])
def test_the_api_key_column_is_never_selected(db, world, source, kind):
    run, readers = _run(db, world, source, kind=kind)
    for reader in readers:
        for table, cols in reader.selects:
            if table.lower() == "tbl_apisettings":
                assert all("apikey" not in c.lower() for c in cols), cols
    records = db.scalars(
        select(LegacyRecord).where(LegacyRecord.organisation_id == world.organisation.id)
    ).all()
    dumped = json.dumps([r.data for r in records]) + json.dumps([run.counts, run.issues], default=str)
    assert fake_source.API_KEY_SENTINEL not in dumped
    assert fake_source.PASSWORD_SENTINEL not in dumped


def test_archive_only_sections_are_kept_without_secret_columns(db, world, source):
    run, _ = _run(db, world, source)
    kept = {
        (r.legacy_table, r.legacy_id): r.data
        for r in db.scalars(select(LegacyRecord).where(LegacyRecord.organisation_id == world.organisation.id))
    }
    assert kept[("Tbl_Questionnaire", "1")]["question"] == "Invented question one?"
    assert kept[("tbl_ExpenseHead", "1")]["head"] == "Invented Petty"
    assert "apikey" not in {k.lower() for k in kept[("Tbl_ApiSettings", "1")]}
    assert kept[("tbl_CommunicationSettings", "5")]["value"] == "INV-TEMPLATE-1"
    waiting = run.counts["tables"]
    # F-07-T3: the questionnaire has its home (the reception intake checklist); still archived whole.
    assert "waiting_F-07" not in waiting["Tbl_Questionnaire"]
    assert waiting["Tbl_Questionnaire"].get("added") == 1
    assert waiting["tbl_ExpenseHead"].get("waiting_F-11") == 1
    assert waiting["Tbl_ApiSettings"].get("waiting_F-24") == 1
    assert waiting["tbl_CommunicationSettings"].get("waiting_F-24") == 1


def test_message_settings_are_loaded(db, world, source):
    _run(db, world, source)
    org = world.organisation.id
    assert get_setting("messages.clinic_name", organisation_id=org, db=db) == "Invented Skin Studio"
    assert get_setting("messages.front_desk_number", organisation_id=org, db=db) == "0000000004"
    assert get_setting("messages.sender_email", organisation_id=org, db=db) == "desk@invented.example"
    assert get_setting("messages.copy_number", organisation_id=org, db=db) == "0000000005"


def test_a_dry_run_keeps_no_master(db, world, source):
    run, _ = _run(db, world, source, kind="dry")
    assert run.status == "rolled_back"
    assert (
        db.scalars(
            select(TreatmentCategory).where(TreatmentCategory.organisation_id == world.organisation.id)
        ).all()
        == []
    )
    assert db.scalars(select(MigrationRun).where(MigrationRun.id == run.id)).one().counts["value_maps"]


def _treatment(db, world, tid) -> ProcedureMaster:
    return _one(
        db.scalars(
            select(ProcedureMaster).where(
                ProcedureMaster.organisation_id == world.organisation.id,
                ProcedureMaster.legacy_table == "tbl_Treatment",
                ProcedureMaster.legacy_id == str(tid),
            )
        ).all()
    )


def _review(db, world, row, target_id) -> None:
    row.target_id, row.reviewed_at, row.reviewed_by = target_id, datetime.now(UTC), world.users["admin"].id
    db.flush()


def test_a_reviewed_treatment_category_map_is_applied_on_the_next_run(db, world, source):
    _run(db, world, source)
    laser = _treatment(db, world, 1)
    peels = _named(db, world, TreatmentCategory, "Peels")
    assert laser.treatment_category_id != peels.id
    _review(db, world, _maps(db, world, "treatment_category")["invented upper lip laser"], peels.id)
    _run(db, world, source)
    db.refresh(laser)
    assert laser.treatment_category_id == peels.id
    # A map the clinic fills for a treatment with no proposal is applied too.
    mystery = _treatment(db, world, 5)
    tests = _named(db, world, TreatmentCategory, "Tests")
    _review(db, world, _maps(db, world, "treatment_category")["invented mystery service"], tests.id)
    _run(db, world, source)
    db.refresh(mystery)
    assert mystery.treatment_category_id == tests.id


def test_a_treatment_category_set_by_hand_is_kept_over_a_reviewed_map(db, world, source):
    _run(db, world, source)
    laser = _treatment(db, world, 1)
    facials = _named(db, world, TreatmentCategory, "Facials")
    laser.treatment_category_id = facials.id  # the clinic chose it on Admin › Masters
    db.flush()
    _review(
        db,
        world,
        _maps(db, world, "treatment_category")["invented upper lip laser"],
        _named(db, world, TreatmentCategory, "Peels").id,
    )
    _run(db, world, source)
    db.refresh(laser)
    assert laser.treatment_category_id == facials.id


# --- Verify R7: a master value built from an old value goes through F-04's rules ----------------------


def test_values_built_from_old_values_go_through_the_master_rules(db, world, source, monkeypatch):
    from app.modules.masters.framework import FieldError, validate_row
    from app.modules.migration import value_maps

    seen: list[tuple[str, Any]] = []

    def checked(db_, actor, mdef, data, **kw):
        seen.append((mdef.key, data.get("name")))
        if data.get("name") == "Invented other":  # stands for a value that breaks a master rule
            return {}, [FieldError("name", "invalid_value", "Invented rule.")]
        return validate_row(db_, actor, mdef, data, **kw)

    monkeypatch.setattr(value_maps, "validate_row", checked, raising=False)
    run, _ = _run(db, world, source)
    assert ("genders", "Female") in seen and ("payment-modes", "CARD") in seen
    assert any(key == "bill-categories" for key, _ in seen)
    maps = _maps(db, world, "gender")
    assert maps["female"].target_id == _named(db, world, Gender, "Female").id
    # The value that breaks the rule is not created: it is left for the clinic and listed.
    other = maps["invented other"]
    assert (other.target_id, other.proposed_by) == (None, "none")
    assert not db.scalars(
        select(Gender).where(Gender.organisation_id == world.organisation.id, Gender.name == "Invented other")
    ).all()
    assert {
        (i["table"], i["rule"], i["field"], i["target_table"])
        for i in run.issues
        if i["rule"] == "invalid_value"
    } >= {("Tbl_Patient", "invalid_value", "name", "gender")}
    # A bill category built from an old value still gets its bill series (F-04's on_activate).
    category = db.get(BillCategory, _maps(db, world, "bill_category")["consumables"].target_id)
    assert category is not None and category.code == "CONSUMABLES"


# --- Verify R8: the history columns read for value maps have dispositions ------------------------------


def test_every_history_column_a_run_reads_has_a_disposition():
    from app.modules.migration import columns as colreg
    from app.modules.migration.loaders import access, lists, treatments

    read = {source for kind in (*lists.KINDS, access.ROLE_TEMPLATE) for source in kind.sources}
    read |= {(treatments.LINES, column) for column in treatments.LINE_COLUMNS}
    for table, column in sorted(read):
        found = colreg.disposition(table, column)
        assert found is not None and found.kind != "secret", (table, column)
    assert colreg.disposition("Tbl_PaymentDetails", "mode").kind == "mapped"
    assert colreg.disposition("Tbl_Patient", "pname") is None  # a patient's name is never read


@pytest.mark.parametrize(
    ("table", "column"), [("Tbl_Patient", "pname"), ("tbl_Login", "password")], ids=["unregistered", "secret"]
)
def test_a_value_map_refuses_a_column_without_a_readable_disposition(db, world, source, table, column):
    from app.modules.migration.value_maps import ValueMapKind, build_value_map

    kind = ValueMapKind(code="gender", sources=((table, column),), target_model=Gender)
    readers: list[Any] = []

    def factory():
        readers.append(fake_source.reader(source))
        return readers[-1]

    run = engine.run_migration(
        db,
        organisation_id=world.organisation.id,
        operator_id=world.users["admin"].id,
        kind="trial",
        reader_factory=factory,
        sections=[engine.Section("vm", lambda ctx: build_value_map(ctx, kind))],
    )
    assert run.status == "stopped" and f"{table}.{column}" in (run.stop_reason or ""), run.stop_reason
    assert not [s for s in readers[0].selects if s[0] == table]


# --- Verify R16: a category changed by a reviewed map keeps the treatment's own fields ----------------


def test_a_category_changed_by_a_reviewed_map_keeps_consent_photos_and_sessions(db, world, source):
    _run(db, world, source)
    laser = _treatment(db, world, 1)
    peels = _named(db, world, TreatmentCategory, "Peels")
    assert laser.treatment_category_id != peels.id
    kept = (not peels.consent_required, not peels.photos_required, 7)
    laser.consent_required, laser.photos_required, laser.default_sessions = kept
    db.flush()
    _review(db, world, _maps(db, world, "treatment_category")["invented upper lip laser"], peels.id)
    _run(db, world, source)
    db.refresh(laser)
    assert laser.treatment_category_id == peels.id
    assert (laser.consent_required, laser.photos_required, laser.default_sessions) == kept
