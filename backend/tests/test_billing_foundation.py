"""The F-11 foundation (F-11-T1; task #96 AC1, AC3, AC4; Master PRD F-11-T01; tech spec #95 §Contracts
(migration ``f_11_billing``, settings, permissions), §Architecture (numbers, the run_once fix), §Testing
T1; inv#2, inv#3, inv#4, inv#10, inv#11, inv#14, inv#16, inv#17, inv#19).

The schema of the eleven tables and the two changed ones, the round trip of the migration, the
``run_once`` Decimal fix, the ten permissions, the settings (stages, the four fee tax settings and the
``master_ref`` type), the locked bill categories with their series, the payment mode's "needs a
reference" field, the Expense heads master, and the activity labels and audit masks. Every name, number
and amount is invented (inv#8).
"""

import json
import uuid
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, inspect, select, text

from app.core.idempotency import run_once
from app.core.request_context import Actor
from app.models.registry import Base
from app.modules.audit.models import AuditLog
from app.modules.auth.models import IdempotencyRequest
from app.modules.masters.models.billing import TaxRate
from app.modules.masters.models.lists import BillCategory
from app.modules.settings.models import NumberSeries
from tests.conftest import BACKEND, TEST_URI, sign_in

D = Decimal
SETTINGS = "/api/v1/admin/settings"
MASTERS = "/api/v1/admin/masters"
F14_HEAD = "332107916db9"  # re-pointed at Verify: F-14 was released first

TABLES = (
    "bill",
    "bill_line",
    "bill_version",
    "payment",
    "payment_mode_line",
    "payment_allocation",
    "refund",
    "expense_head",
    "expense",
    "day_close",
    "document_print",
)
BRANCH_TABLES = tuple(t for t in TABLES if t != "expense_head")
SHARED = {"id", "organisation_id", "version", "is_active", "created_at", "created_by", "updated_at",
          "updated_by", "legacy_source", "legacy_table", "legacy_id"}  # fmt: skip

CODES = {
    "billing.view": {"admin", "manager", "reception"},
    "billing.print": {"admin", "manager", "reception"},
    "billing.create": {"admin", "reception"},
    "billing.edit": {"admin", "manager", "reception"},
    "billing.collect": {"admin", "reception"},
    "billing.cancel": {"admin", "manager"},
    "billing.refunds.approve": {"admin", "manager"},
    "billing.expenses": {"admin", "manager", "reception"},
    "billing.dayclose": {"admin", "manager", "reception"},
    "billing.dayclose.reopen": {"admin"},
}
BUILT_NOW = (
    "billing.cancel_window",
    "billing.refund_limit_days",
    "billing.rounding",
    "billing.payment_head_required",
    "billing.cess_on_new_bills",
    "billing.opening_cash_entry",
    "org.clinic_type",
    "procedures.discount_limit_percent",
)
FEE_TAX = ("billing.consultation_fee_tax_rate", "billing.registration_fee_tax_rate")
FEE_SAC = ("billing.consultation_fee_sac", "billing.registration_fee_sac")


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _err(r: Any) -> str:
    return r.json().get("error", {}).get("code", "")


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _model(table: str) -> Any:
    found = [m.class_ for m in Base.registry.mappers if getattr(m.class_, "__tablename__", None) == table]
    assert found, f"no model for table {table}"
    return found[0]


# --- AC1: the migration --------------------------------------------------------------------------------


def test_the_migration_creates_the_eleven_tables_with_shared_columns_keys_and_money_types(engine):
    insp = inspect(engine)
    assert set(TABLES) <= set(insp.get_table_names()), sorted(set(TABLES) - set(insp.get_table_names()))
    for table in TABLES:
        columns = {c["name"]: c for c in insp.get_columns(table)}
        assert SHARED <= set(columns), (table, sorted(SHARED - set(columns)))
        assert ("branch_id" in columns) == (table in BRANCH_TABLES), table
        assert f"uq_{table}_legacy" in {ix["name"] for ix in insp.get_indexes(table)}, table
        for fk in insp.get_foreign_keys(table):
            assert fk["options"].get("ondelete") == "RESTRICT", (table, fk["name"])
        for name, col in columns.items():
            if name in ("amount", "total", "gross", "net", "allocated_amount", "counted_cash"):
                assert (col["type"].precision, col["type"].scale) == (12, 2), (table, name)
            if name.endswith("_pct"):
                assert (col["type"].precision, col["type"].scale) == (7, 3), (table, name)
    bill = {c["name"]: c for c in insp.get_columns("bill")}
    assert bill["visit_id"]["nullable"] and not bill["bill_number"]["nullable"]
    assert str(bill["billed_at"]["type"]).startswith("TIMESTAMP")
    assert {c["name"]: c for c in insp.get_columns("bill_line")}["quantity"]["type"].scale == 3


def test_the_bill_checks_and_indexes(engine):
    insp = inspect(engine)
    checks = {ck["name"]: ck["sqltext"] for ck in insp.get_check_constraints("bill")}
    for name in (
        "ck_bill_kind",
        "ck_bill_status",
        "ck_bill_origin",
        "ck_bill_visit_unless_migration",
        "ck_bill_total_is_net_plus_round_off",
        "ck_bill_refunded_within_allocated",
        "ck_bill_received_within_total",
        "ck_bill_cancelled_together",
    ):
        assert name in checks, (name, sorted(checks))
    assert "round_off" in checks["ck_bill_total_is_net_plus_round_off"]
    unique = {u["name"] for u in insp.get_unique_constraints("bill")} | {
        ix["name"] for ix in insp.get_indexes("bill") if ix["unique"]
    }
    assert {"uq_bill_branch_id_bill_number", "uq_bill_consultation_visit"} <= unique, sorted(unique)
    with engine.connect() as conn:
        definition = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_bill_consultation_visit'")
        ).scalar_one()
        open_index = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_bill_open'")
        ).scalar_one()
        close_index = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_day_close_branch_date'")
        ).scalar_one()
    assert "UNIQUE" in definition and "consultation" in definition and "cancelled" in definition
    assert "is_active" in definition
    assert "unpaid" in open_index and "part_paid" in open_index
    assert "UNIQUE" in close_index and "closed" in close_index
    lines = {ck["name"] for ck in insp.get_check_constraints("bill_line")}
    assert {"ck_bill_line_amount_adds_up", "ck_bill_line_discount_within_gross",
            "ck_bill_line_item_kind", "ck_bill_line_entry_mode"} <= lines  # fmt: skip
    closes = {ck["name"] for ck in insp.get_check_constraints("day_close")}
    assert {"ck_day_close_reopened_together", "ck_day_close_difference_reason"} <= closes
    payments = {ck["name"] for ck in insp.get_check_constraints("payment")}
    assert "ck_payment_allocated_within_amount" in payments
    prints = {ix["name"] for ix in insp.get_indexes("document_print") if ix["unique"]}
    assert "uq_document_print_copy" in prints


def test_the_ledger_is_widened_and_payment_modes_say_whether_they_need_a_reference(engine):
    insp = inspect(engine)
    ledger = {c["name"]: c for c in insp.get_columns("patient_ledger")}
    for column in ("bill_id", "payment_id", "refund_id"):
        assert column in ledger and ledger[column]["nullable"], column
    referred = {fk["referred_table"] for fk in insp.get_foreign_keys("patient_ledger")}
    assert {"bill", "payment", "refund"} <= referred
    checks = {ck["name"]: ck["sqltext"] for ck in insp.get_check_constraints("patient_ledger")}
    for kind in ("opening_balance", "bill", "bill_adjust", "bill_cancel", "payment", "refund"):
        assert kind in checks["ck_patient_ledger_entry_kind"], kind
    assert "ck_patient_ledger_entry_reference" in checks
    mode = {c["name"]: c for c in insp.get_columns("payment_mode")}
    assert "needs_reference" in mode and not mode["needs_reference"]["nullable"]


def _alembic() -> tuple[Any, Any]:
    from alembic.config import Config

    from alembic import command
    from app.core.db import _normalise

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    return command, cfg


def test_the_migration_round_trips(engine):
    command, cfg = _alembic()
    try:
        command.downgrade(cfg, F14_HEAD)
        insp = inspect(engine)
        down_tables = set(insp.get_table_names())
        down_ledger = {c["name"] for c in insp.get_columns("patient_ledger")}
        down_mode = {c["name"] for c in insp.get_columns("payment_mode")}
        down_check = {ck["name"]: ck["sqltext"] for ck in insp.get_check_constraints("patient_ledger")}
    finally:
        command.upgrade(cfg, "head")
    assert not down_tables & set(TABLES), sorted(down_tables & set(TABLES))
    assert not down_ledger & {"bill_id", "payment_id", "refund_id"}
    assert "needs_reference" not in down_mode
    assert "payment" not in down_check["ck_patient_ledger_entry_kind"]
    assert set(TABLES) <= set(inspect(engine).get_table_names())


def test_the_migration_is_the_one_head_on_f14():
    versions = list((BACKEND / "alembic" / "versions").glob("*_f_11_billing.py"))
    assert len(versions) == 1, versions
    source = versions[0].read_text(encoding="utf-8")
    assert f'down_revision: str | None = "{F14_HEAD}"' in source
    assert "op.bulk_insert" not in source and "INSERT INTO" not in source.upper()


# --- AC3: run_once stores a Decimal as its exact decimal string ------------------------------------


def test_run_once_stores_a_decimal_as_its_exact_string_and_answers_the_same(db, world):
    admin = world.users["admin"]
    actor = Actor(admin.id, admin.organisation_id, frozenset(), True, None)
    key = "decimal-" + uuid.uuid4().hex[:12]

    def action() -> dict[str, Any]:
        return {"total": D("2500.50"), "lines": [{"amount": D("0.10")}, {"amount": D("1E+3")}], "id": 7}

    first = run_once(db, actor, key, "POST /billing/test", {"a": 1}, action)
    stored = db.scalar(select(IdempotencyRequest).where(IdempotencyRequest.request_key == key))
    assert stored is not None
    assert stored.response_body == {"total": "2500.50", "lines": [{"amount": "0.10"}, {"amount": "1000"}],
                                    "id": 7}  # fmt: skip
    assert b'"total":"2500.50"' in first.body
    again = run_once(db, actor, key, "POST /billing/test", {"a": 1}, action)
    # The replay comes from the JSONB column (keys in its own order): the same values, still strings.
    assert json.loads(again.body) == json.loads(first.body) == stored.response_body
    assert again.headers["Idempotent-Replay"] == "true"


# --- AC4: permissions --------------------------------------------------------------------------------


def test_the_ten_billing_permissions_are_declared_in_their_module():
    from app.core.permissions import DEFAULT_ROLES, MODULE_TITLES, PERMISSIONS

    billing = {code for code, (module, _) in PERMISSIONS.items() if module == "billing"}
    assert billing == set(CODES)
    assert MODULE_TITLES.get("billing") == "Billing and payments"
    for code, roles in CODES.items():
        assert set(DEFAULT_ROLES[code]) == roles, code


# --- AC4: settings -------------------------------------------------------------------------------------


def _catalogue() -> dict[str, Any]:
    from app.modules.settings.catalogue import CATALOGUE

    return dict(CATALOGUE)


def test_the_f11_settings_are_built_and_discount_approver_roles_stays_later():
    catalogue = _catalogue()
    for key in BUILT_NOW:
        assert catalogue[key].stage == "built" and catalogue[key].feature is None, key
    later = catalogue["procedures.discount_approver_roles"]
    assert (later.stage, later.feature) == ("later", "F-12")
    assert catalogue["billing.pharmacy_separate_series"].stage == "later"


def test_the_four_fee_tax_settings():
    from app.modules.settings.registry import TYPES

    assert "master_ref" in TYPES
    catalogue = _catalogue()
    for key in (*FEE_TAX, *FEE_SAC):
        entry = catalogue[key]
        assert (entry.area, entry.scope, entry.permission, entry.stage) == (
            "billing", "organisation", "admin.settings.billing", "built")  # fmt: skip
        assert entry.default is None and entry.nullable, key
    for key in FEE_TAX:
        assert (catalogue[key].type, catalogue[key].master) == ("master_ref", "tax-rates"), key
    for key in FEE_SAC:
        assert (catalogue[key].type, catalogue[key].max_length) == ("text", 20), key


def test_the_registry_check_covers_the_master_ref_type():
    import dataclasses

    from app.modules.settings.registry import InvalidValue, SettingDef, check_catalogue, validate_value

    base = _catalogue()
    assert check_catalogue(base) == []
    entry = base[FEE_TAX[0]]
    for broken in (
        dataclasses.replace(entry, master="no-such-master"),
        dataclasses.replace(entry, master=None),
    ):
        problems = check_catalogue({**base, broken.key: broken})
        assert problems and all(broken.key in p for p in problems), problems
    plain = SettingDef(key="test.sample", area="billing", label="Sample", help="Invented",
                       scope="organisation", type="int", default=1, master="tax-rates",
                       permission="admin.settings.billing")  # fmt: skip
    problems = check_catalogue({**base, plain.key: plain})
    assert problems and all("test.sample" in p for p in problems), problems
    assert validate_value(entry, 12) == 12 and validate_value(entry, None) is None
    for bad in (True, "12", 0, -3, 1.5, 2**63):
        with pytest.raises(InvalidValue):
            validate_value(entry, bad)


def _tax(db, organisation_id: int, name: str, *, active: bool = True) -> TaxRate:
    row = TaxRate(
        organisation_id=organisation_id, name=name, cgst_pct=D("9"), sgst_pct=D("9"), is_active=active
    )
    db.add(row)
    db.flush()
    return row


def test_a_fee_tax_rate_setting_takes_an_active_tax_rate_of_the_organisation(
    client, admin, db, world, other_world
):
    from app.modules.settings.service import get_setting

    org = world.organisation.id
    good = _tax(db, org, "Invented GST 18")
    inactive = _tax(db, org, "Invented Old GST", active=False)
    foreign = _tax(db, other_world.organisation.id, "Invented Foreign GST")
    key = FEE_TAX[0]
    for refused in (inactive.id, foreign.id, 2**40):
        r = client.put(f"{SETTINGS}/{key}", headers=admin, json={"value": refused, "version": None})
        assert r.status_code == 422 and _err(r) == "setting_invalid", (refused, r.text)
        assert r.json()["error"]["field"] == "value"
    assert get_setting(key, organisation_id=org, db=db) is None
    r = client.put(f"{SETTINGS}/{key}", headers=admin, json={"value": good.id, "version": None})
    assert r.status_code == 200, r.text
    assert r.json()["value"] == good.id
    assert get_setting(key, organisation_id=org, db=db) == good.id
    r = client.put(f"{SETTINGS}/{FEE_SAC[0]}", headers=admin, json={"value": "998312", "version": None})
    assert r.status_code == 200, r.text
    r = client.put(f"{SETTINGS}/{FEE_SAC[0]}", headers=admin, json={"value": "9" * 21, "version": 1})
    assert r.status_code == 422 and _err(r) == "setting_invalid"


def test_the_settings_screen_offers_the_organisations_active_tax_rates(client, admin, db, world, other_world):
    org = world.organisation.id
    good = _tax(db, org, "Invented GST 5")
    inactive = _tax(db, org, "Invented Retired GST", active=False)
    foreign = _tax(db, other_world.organisation.id, "Invented Elsewhere GST")
    r = client.get(f"{SETTINGS}?area=billing", headers=admin)
    assert r.status_code == 200, r.text
    rows = {e["key"]: e for e in r.json()}
    entry = rows[FEE_TAX[0]]
    assert entry["type"] == "master_ref" and entry["master"] == "tax-rates" and entry["can_change"]
    offered = {o["id"]: o for o in entry["options"]}
    assert good.id in offered and offered[good.id]["label"] == "Invented GST 5"
    assert inactive.id not in offered and foreign.id not in offered
    assert rows[FEE_SAC[0]]["options"] is None and rows[FEE_SAC[0]]["master"] is None
    # A stored value that is no longer offered is still shown, marked as not offered.
    from app.modules.settings.models import SettingValue

    db.add(SettingValue(organisation_id=org, key=FEE_TAX[1], scope="organisation", value=inactive.id))
    db.flush()
    rows = {e["key"]: e for e in client.get(f"{SETTINGS}?area=billing", headers=admin).json()}
    kept = {o["id"]: o for o in rows[FEE_TAX[1]]["options"]}
    assert kept[inactive.id]["offered"] is False and kept[good.id]["offered"] is True


def test_billing_settings_can_now_be_changed(client, admin, world):
    for key, value in (
        ("billing.payment_head_required", True),
        ("billing.refund_limit_days", 30),
        ("billing.opening_cash_entry", False),
        ("org.clinic_type", "Invented Skin and Hair Clinic"),
    ):
        r = client.put(f"{SETTINGS}/{key}", headers=admin, json={"value": value, "version": None})
        assert r.status_code == 200, (key, r.text)
    r = client.put(
        f"{SETTINGS}/procedures.discount_limit_percent",
        headers=admin,
        json={"value": "15", "role_id": world.roles["reception"].id, "version": None},
    )
    assert r.status_code == 200, r.text


# --- AC4: masters ----------------------------------------------------------------------------------


def _locked_categories(db, organisation_id: int) -> dict[str, BillCategory]:
    rows = db.scalars(
        select(BillCategory).where(
            BillCategory.organisation_id == organisation_id, BillCategory.system_code.isnot(None)
        )
    )
    return {r.system_code: r for r in rows if r.system_code}


def _series(db, organisation_id: int) -> set[tuple[str, int | None]]:
    rows = db.scalars(select(NumberSeries).where(NumberSeries.organisation_id == organisation_id))
    return {(s.key, s.branch_id) for s in rows if s.key.startswith("bill.")}


def test_the_bill_categories_consultation_and_procedure_are_locked_with_their_series_on_every_branch(
    client, admin, db, world
):
    locked = _locked_categories(db, world.organisation.id)
    assert set(locked) == {"consultation", "procedure"}
    assert {(c.code, c.name, c.is_active) for c in locked.values()} == {
        ("consultation", "Consultation", True), ("procedure", "Procedure", True)}  # fmt: skip
    series = _series(db, world.organisation.id)
    for code in ("consultation", "procedure"):
        for branch in world.branches:
            assert (f"bill.{code}", branch.id) in series, (code, branch.code)
    row = locked["consultation"]
    r = client.post(
        f"{MASTERS}/bill-categories/{row.id}/deactivate", headers=admin, json={"version": row.version}
    )
    assert r.status_code == 409 and _err(r) == "locked_value"
    r = client.patch(
        f"{MASTERS}/bill-categories/{row.id}", headers=admin, json={"version": row.version, "name": "Visits"}
    )
    assert r.status_code == 409 and _err(r) == "locked_value"


def test_ensure_system_values_twice_changes_nothing_and_heals_a_missing_series(db, world):
    from app.modules.masters.system_values import ensure_system_values

    org = world.organisation.id

    def snapshot() -> list[tuple[Any, ...]]:
        return sorted(
            (c.id, c.code, c.name, c.system_code, c.version) for c in _locked_categories(db, org).values()
        )

    before, series_before = snapshot(), _series(db, org)
    audit_before = db.scalar(select(func.count()).select_from(AuditLog))
    assert ensure_system_values(db, org) == 0
    assert ensure_system_values(db, org) == 0
    db.flush()
    assert snapshot() == before and _series(db, org) == series_before
    assert db.scalar(select(func.count()).select_from(AuditLog)) == audit_before


def test_ensure_system_values_adopts_a_category_typed_with_the_same_code(db):
    from app.devdata.synthetic import Synthetic
    from app.modules.masters.system_values import ensure_system_values

    gen = Synthetic(db, seed=95)
    org = gen.organisation("ORGF")
    branch = gen.branch(org, "ORGF1")
    typed = BillCategory(organisation_id=org.id, code="procedure", name="Invented Treatment Bills")
    db.add(typed)
    db.flush()
    ensure_system_values(db, org.id)
    db.flush()
    rows = db.scalars(select(BillCategory).where(BillCategory.organisation_id == org.id)).all()
    by_code = {r.code: r for r in rows}
    assert set(by_code) == {"consultation", "procedure"}
    assert by_code["procedure"].id == typed.id and by_code["procedure"].system_code == "procedure"
    assert by_code["consultation"].system_code == "consultation"
    assert {("bill.consultation", branch.id), ("bill.procedure", branch.id)} <= _series(db, org.id)


def test_a_payment_mode_says_whether_it_needs_a_reference(client, admin, db, world):
    r = client.get(MASTERS, headers=admin)
    modes = {m["key"]: m for m in r.json()}["payment-modes"]
    assert "needs_reference" in {f["name"] for f in modes["fields"]}
    r = client.post(f"{MASTERS}/payment-modes", headers={**admin, **_key()},
                    json={"name": "Invented Card Swipe", "needs_reference": True})  # fmt: skip
    assert r.status_code == 201, r.text
    row = r.json()
    assert row["values"]["needs_reference"] is True
    plain = client.post(
        f"{MASTERS}/payment-modes", headers={**admin, **_key()}, json={"name": "Invented Voucher"}
    )
    assert plain.json()["values"]["needs_reference"] is False
    r = client.patch(f"{MASTERS}/payment-modes/{row['id']}", headers=admin,
                     json={"version": row["version"], "needs_reference": False})  # fmt: skip
    assert r.status_code == 200 and r.json()["values"]["needs_reference"] is False
    cash = [m for m in client.get(f"{MASTERS}/payment-modes", headers=admin).json()["items"] if m["locked"]][
        0
    ]
    assert cash["values"]["needs_reference"] is False


def test_the_expense_heads_master_creates_deactivates_and_never_deletes(client, admin, db, world):
    catalogue = {m["key"]: m for m in client.get(MASTERS, headers=admin).json()}
    heads = catalogue["expense-heads"]
    assert heads["group"] == "Billing" and heads["kind"] == "simple"
    assert {f["name"] for f in heads["fields"]} >= {"name", "code", "type"}
    r = client.post(f"{MASTERS}/expense-heads", headers={**admin, **_key()},
                    json={"name": "Invented Tea and Snacks", "code": "TEA", "type": "Petty"})  # fmt: skip
    assert r.status_code == 201, r.text
    row = r.json()
    assert row["values"]["type"] == "Petty"
    dup = client.post(
        f"{MASTERS}/expense-heads", headers={**admin, **_key()}, json={"name": "invented tea and snacks"}
    )
    assert dup.status_code == 409
    r = client.post(
        f"{MASTERS}/expense-heads/{row['id']}/deactivate", headers=admin, json={"version": row["version"]}
    )
    assert r.status_code == 200 and r.json()["is_active"] is False
    r = client.delete(f"{MASTERS}/expense-heads/{row['id']}", headers=admin)
    assert r.status_code in (404, 405)
    assert client.get(f"{MASTERS}/expense-heads/{row['id']}", headers=admin).status_code == 200
    too_long = client.post(f"{MASTERS}/expense-heads", headers={**admin, **_key()}, json={"name": "x" * 151})
    assert too_long.status_code == 422


# --- Activity labels and audit masks -----------------------------------------------------------------


MASKED = {
    "bill": {"cancel_reason"},
    "bill_line": {"comment"},
    "bill_version": {"reason", "snapshot"},
    "payment": {"note"},
    "payment_mode_line": {"reference"},
    "refund": {"reason", "reference"},
    "expense": {"note", "deactivate_reason"},
    "day_close": {"difference_reason", "reopen_reason"},
}


def test_every_new_table_has_its_label_and_the_document_printed_type():
    from app.modules.audit.activity import TABLE_LABELS, TYPES

    for table in TABLES:
        assert TABLE_LABELS.get(table), table
    assert TABLE_LABELS["patient_ledger"] == "Patient ledger"
    printed = TYPES.get("document_printed")
    assert printed is not None and printed.label == "Document printed"
    assert (printed.actions, printed.tables) == (("insert",), ("document_print",))


@pytest.mark.parametrize("table", sorted(MASKED))
def test_free_text_is_masked_in_the_audit_row(table):
    model = _model(table)
    assert set(model.__audit_masked__) >= MASKED[table], table


def test_the_billing_package_holds_the_planned_modules():
    package = BACKEND / "app" / "modules" / "billing"
    for name in ("models.py", "rules.py", "access.py", "daylock.py", "ledger.py"):
        assert (package / name).exists(), name
