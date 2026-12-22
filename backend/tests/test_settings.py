"""Settings registry, values and the settings API (F-03-T01; REQ-SET-001, REQ-SET-003, REQ-ACC-010;
PRD req. 1-5, 7, 12; tech spec #19 req. 1-5, 7; inv#2, inv#3, inv#5, inv#6, inv#7, inv#9, inv#11).

AC2 catalogue against Master PRD §11, AC3 scope resolution, AC4 refusals, AC5 change at the next
request and audit, AC7 the password rule. All names, codes and passwords are invented.
"""

import dataclasses
import importlib
import re
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from sqlalchemy import func, select

from app.core.security import check_password_strength
from app.devdata.synthetic import Synthetic
from app.modules.access.defaults import ROLE_SETTINGS
from app.modules.audit.models import AuditLog
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin/settings"
LOGIN = "/api/v1/auth/login"
REPO = Path(__file__).resolve().parents[2]


def _seeded(row: AuditLog) -> bool:
    """An audit row of a starting role value written when the organisation was made (F-11-T2)."""
    return ((row.after or row.before or {}).get("key")) in ROLE_SETTINGS


def _mod(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:  # reported as a failed assertion, not a collection error
        pytest.fail(f"{name} is missing ({exc})")


def _service() -> ModuleType:
    return _mod("app.modules.settings.service")


def _catalogue() -> dict[str, Any]:
    return _mod("app.modules.settings.catalogue").CATALOGUE


def _get(key: str, **kwargs: Any) -> Any:
    return _service().get_setting(key, **kwargs)


def _err(r: Any) -> str:
    return r.json().get("error", {}).get("code", "")


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


@pytest.fixture
def test_entries(monkeypatch):
    """Built test entries in each scope, so the API can be exercised for every target kind while
    the real branch-, role- and user-scoped settings still wait for their features."""
    try:
        registry = importlib.import_module("app.modules.settings.registry")
        catalogue = importlib.import_module("app.modules.settings.catalogue").CATALOGUE
    except ModuleNotFoundError:
        return {}  # the tests then fail on their own assertions
    entries = [
        registry.SettingDef(
            key="test.branch_count", area="organisation", label="Branch count", help="Invented",
            scope="branch", type="int", default=10, minimum=1, maximum=100,
        ),
        registry.SettingDef(
            key="test.role_limit", area="billing", label="Role limit", help="Invented",
            scope="role", type="decimal", default=Decimal("0"), minimum=Decimal("0"),
            maximum=Decimal("100"), role_combine="max", permission="admin.settings.billing",
        ),
        registry.SettingDef(
            key="test.role_floor", area="organisation", label="Role floor", help="Invented",
            scope="role", type="int", default=50, minimum=0, maximum=100, role_combine="min",
        ),
        registry.SettingDef(
            key="test.user_switch", area="organisation", label="User switch", help="Invented",
            scope="user", type="bool", default=False,
        ),
        registry.SettingDef(
            key="test.colour", area="organisation", label="Colour", help="Invented",
            scope="organisation", type="choice", default="green", choices=("green", "blue"),
        ),
        registry.SettingDef(
            key="test.opening", area="organisation", label="Opening", help="Invented",
            scope="organisation", type="time", default="09:00",
        ),
    ]  # fmt: skip
    for entry in entries:
        monkeypatch.setitem(catalogue, entry.key, entry)
    return {e.key: e for e in entries}


def _user_with(db, world, username: str, codes: list[str], *, seed: int):
    gen = Synthetic(db, seed=seed)
    role = gen.role(world.organisation, f"role_{username.replace('.', '_')}", codes)
    return gen.user(world.organisation, username, PASSWORD, roles=[role], branches=world.branches)


# --- AC2: every §11 row in the catalogue ---------------------------------------------------------

# Each row of Master PRD §11 (by its "Setting" text) and where it lives. A row maps to catalogue keys,
# or names its other home: F-02 organisation and branch fields, a master (F-04) or a number series
# (F-03-T03), as the tech spec's settings catalogue states.
SECTION_11: dict[str, list[str] | str] = {
    "Clinic name, logo, header lines 1 and 2, address, phone, email": "F-02 organisation and branch fields",
    "Clinic type": ["org.clinic_type"],
    "Declaration and terms text on bills": ["print.declaration_text", "print.terms_text"],
    "GSTIN, drug licence numbers": "F-02 branch fields",
    "Paper size per print": [
        "print.paper.consultation_bill", "print.paper.procedure_bill", "print.paper.pharmacy_bill",
        "print.paper.consolidated_bill", "print.paper.receipt", "print.paper.case_sheet",
        "print.paper.package_estimate", "print.paper.package_receipt", "print.paper.consent_form",
        "print.paper.refund_note",
        "print.paper.day_close", "print.paper.outside_note",
    ],
    "Time zone": ["org.time_zone"],
    "Patient number format": "number series (F-03-T03)",
    "Bill series per bill category, receipt, purchase and item code series": "number series (F-03-T03)",
    "Financial-year prefix on bill numbers": ["numbering.financial_year_start_month"],
    "Separate pharmacy bill series": ["billing.pharmacy_separate_series"],
    "Password rules; lock-out after failed sign-ins": [
        "security.password_min_length", "security.lockout_attempts", "security.lockout_minutes",
    ],
    "Change password at first sign-in after migration": ["security.require_change_after_migration"],
    "Session timeout": ["security.idle_lock_minutes"],
    "Bill cancellation window; refund time limit": ["billing.cancel_window", "billing.refund_limit_days"],
    "Registration fee and validity; free revisit days": "doctor master (F-04)",
    "Duplicate check on mobile number": ["registration.mobile_duplicate_check"],
    # F-07 (#70, decision 6): the intake checklist is the template on Settings › Checklists, not a setting.
    "Reception intake checklist": "checklist templates (F-07, Settings › Checklists)",
    "Slot length; doctor timings by day": ["appointments.slot_minutes"],
    "Overbooking with permission": ["appointments.overbooking"],
    "Missed cut-off": ["appointments.missed_cutoff"],
    # F-10 (#62): the journeys switch with its branch override, treatment required and the start-date bound.
    "Journeys switch (with a branch override); treatment required; start date days ahead": [
        "journeys.enabled", "journeys.require_treatment", "journeys.max_future_start_days",
    ],
    "Speech-to-text service; keep voice recordings": [
        "consultation.speech_service", "consultation.keep_recordings",
    ],
    "Payment before the procedure queue": ["procedures.pay_before_queue"],
    "Package payment": ["procedures.package_payment"],
    "Unused package sessions at expiry": ["procedures.unused_sessions_at_expiry"],
    "Discount limit per role; roles that approve above it": [
        "procedures.discount_limit_percent", "procedures.discount_approver_roles",
    ],
    "Corporate discounts": "corporate discount master (F-04)",
    "Consent methods; photo consent": ["procedures.consent_methods", "procedures.photo_consent"],
    "Deduct consumables from stock": ["procedures.deduct_consumables"],
    "Lead time; overdue grace days": ["followups.lead_days", "followups.overdue_grace_days"],
    "GST on pharmacy sales": ["pharmacy.gst_enabled"],
    "Sales margin per item": "item master (F-04)",
    "Dead stock days; expiry alert days": ["pharmacy.dead_stock_days", "pharmacy.expiry_alert_days"],
    "Bill rounding": ["billing.rounding"],
    "Payment modes": "payment mode master (F-04)",
    "Payment head required on a bill": ["billing.payment_head_required"],
    "Cess on new bills": ["billing.cess_on_new_bills"],
    "Opening cash for the day": ["billing.opening_cash_entry"],
    "Clinic name, front desk number, sender email, copy number": [
        "messages.clinic_name", "messages.front_desk_number", "messages.sender_email",
        "messages.copy_number",
    ],
    "WhatsApp provider, address and API key (encrypted)": [
        "messages.whatsapp_enabled", "messages.whatsapp_provider", "messages.whatsapp_address",
        "messages.whatsapp_api_key",
    ],
    "Message kinds on or off": [
        "messages.kinds.confirmations", "messages.kinds.reminders",
        "messages.kinds.procedure_reminders", "messages.kinds.followups",
        "messages.kinds.missed_notices", "messages.kinds.prescriptions", "messages.kinds.invoices",
    ],
    "Billing at outside locations": ["locations.outside_billing"],
    "Export formats; size for background reports": ["reports.export_formats", "reports.background_rows"],
    "Record retention": ["data.retention_years"],
    "File storage alert": ["files.storage_alert_percent"],
    "Journey gap for linking migrated history": ["migration.journey_gap_days"],
}  # fmt: skip

# The §11 starting values (the current application's values arrive with migration F-05, inv#8).
SECTION_11_DEFAULTS: dict[str, Any] = {
    "journeys.enabled": True,
    "journeys.require_treatment": True,
    "journeys.max_future_start_days": 30,
    "org.clinic_type": "Clinic",
    "org.time_zone": "Asia/Kolkata",
    "print.paper.pharmacy_bill": "A4",
    "print.paper.consultation_bill": "A4",
    "numbering.financial_year_start_month": 4,
    "billing.pharmacy_separate_series": False,
    "security.password_min_length": 8,
    "security.lockout_attempts": 5,
    "security.lockout_minutes": 15,
    "security.idle_lock_minutes": 30,
    "security.require_change_after_migration": True,
    "billing.cancel_window": "same_day",
    "billing.refund_limit_days": None,
    "registration.mobile_duplicate_check": "warn",
    "appointments.slot_minutes": 15,
    "appointments.overbooking": False,
    "appointments.missed_cutoff": "end_of_day",  # re-declared as a choice (F-08-T3, D-31)
    "consultation.speech_service": "none",
    "consultation.keep_recordings": False,
    "procedures.pay_before_queue": True,
    "procedures.package_payment": "either",
    "procedures.discount_approver_roles": ["admin"],
    "procedures.consent_methods": ["on_screen", "signed_paper"],
    "procedures.photo_consent": "once_per_treatment",
    "procedures.deduct_consumables": False,
    "followups.lead_days": 3,
    "followups.overdue_grace_days": 7,
    "pharmacy.gst_enabled": True,
    "pharmacy.dead_stock_days": 90,
    "pharmacy.expiry_alert_days": 90,
    "billing.rounding": "nearest_rupee_half_even",
    "billing.payment_head_required": False,
    "billing.cess_on_new_bills": False,
    "billing.opening_cash_entry": True,
    "messages.whatsapp_enabled": False,
    "messages.kinds.reminders": False,
    "locations.outside_billing": False,
    "reports.export_formats": ["excel", "pdf"],
    "reports.background_rows": 50000,
    "data.retention_years": 7,
    "files.storage_alert_percent": 80,
    "migration.journey_gap_days": 90,
}

# Settings F-01, F-02 and F-21 read: kept by name, built, with their defaults.
EARLIER_KEYS: dict[str, Any] = {
    "security.access_token_minutes": 15,
    "security.refresh_token_hours": 12,
    "security.sign_in_attempts_per_minute": 10,
    "security.idempotency_hours": 24,
    "files.max_upload_mb": 20,
    "files.link_minutes": 5,
    "files.preview_max_px": 2048,
    "backup.keep_sets": 14,
    "locations.outside_enabled": False,
    "licence.warn_over_limit": True,
    # F-21 (Product Owner decisions on #29): not §11 rows, read by the bell and Activity history.
    "notifications.in_app_enabled": True,
    "notifications.page_size": 20,
    "notifications.poll_seconds": 60,
    "activity.page_size": 50,
    # F-04 (PRD #25 req. 9): the Excel import of the masters, new to the clinic, so it has a switch.
    "masters.excel_import": True,
}


def _section_11_rows() -> list[str]:
    text = (REPO / "Docs" / "MASTER-PRD.md").read_text(encoding="utf-8")
    block = text.split("## 11. Configuration Requirements", 1)[1].split("**Settings ownership", 1)[0]
    rows = []
    for line in block.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0] not in ("Area", "---") and not set(cells[0]) <= {"-"}:
            rows.append(cells[1])
    return rows


def test_ac2_every_section_11_row_is_mapped():
    rows = _section_11_rows()
    assert len(rows) > 40, "could not read the §11 table"
    assert sorted(set(rows) - set(SECTION_11)) == [], "§11 rows without a home in SECTION_11"
    assert sorted(set(SECTION_11) - set(rows)) == [], "SECTION_11 rows no longer in §11"


def test_ac2_every_section_11_setting_is_in_the_catalogue_with_its_starting_value():
    catalogue = _catalogue()
    keys = [k for home in SECTION_11.values() if isinstance(home, list) for k in home]
    missing = sorted(set(keys) - set(catalogue))
    assert missing == [], f"§11 settings missing from the catalogue: {missing}"
    for key, default in {**SECTION_11_DEFAULTS, **EARLIER_KEYS}.items():
        assert key in catalogue, key
        assert catalogue[key].default == default, key
    for key in EARLIER_KEYS:
        assert catalogue[key].stage == "built", key


def test_ac2_each_entry_is_fully_declared():
    registry = _mod("app.modules.settings.registry")
    area_codes = [a[0] for a in registry.AREAS]
    assert len(area_codes) == 14  # the §11 areas, in §11 order
    assert area_codes[0] == "organisation" and area_codes[-1] == "migration"
    for key, entry in _catalogue().items():
        assert entry.key == key
        assert entry.area in area_codes and entry.label and entry.help, key
        assert entry.scope in registry.SCOPES and entry.type in registry.TYPES, key
        assert entry.stage in ("built", "later"), key
        assert entry.permission.startswith("admin.settings."), key
        if entry.stage == "later":
            assert re.fullmatch(r"F-\d\d", entry.feature or ""), key
        if entry.type in ("choice", "list") and entry.choices:
            assert isinstance(entry.choices, tuple)
    assert _catalogue()["procedures.discount_limit_percent"].scope == "role"
    assert _catalogue()["procedures.discount_limit_percent"].role_combine == "max"
    assert _catalogue()["messages.whatsapp_api_key"].type == "secret"


def test_ac2_billing_and_reports_settings_carry_their_own_permission():
    for entry in _catalogue().values():
        expected = {"billing": "admin.settings.billing", "reports": "admin.settings.reports"}.get(
            entry.area, "admin.settings.manage"
        )
        assert entry.permission == expected, entry.key


def test_later_stage_entries_name_their_owning_feature():
    catalogue = _catalogue()
    # F-11 (#95): the billing settings, org.clinic_type and the discount limit are built now; the
    # approver roles stay F-12's.
    expected = {
        "registration.mobile_duplicate_check": "F-06",
        "consultation.speech_service": "F-25",
        "procedures.discount_approver_roles": "F-12",
        "procedures.consent_methods": "F-13",
        "pharmacy.gst_enabled": "F-15",
        "messages.whatsapp_api_key": "F-24",
        "locations.outside_billing": "F-19",
        "reports.export_formats": "F-20",
        "migration.journey_gap_days": "F-22",
    }
    for key, feature in expected.items():
        assert catalogue[key].stage == "later" and catalogue[key].feature == feature, key


def test_the_two_pharmacy_settings_are_built_by_f14():
    """F-14-T1 (PRD #86 req. 10; tech spec #86 §Contracts, Settings): the deliberate change of this
    file. ``pharmacy.expiry_alert_days`` and ``pharmacy.dead_stock_days`` are no longer Later stage."""
    catalogue = _catalogue()
    for key in ("pharmacy.expiry_alert_days", "pharmacy.dead_stock_days"):
        entry = catalogue[key]
        assert entry.stage == "built" and entry.feature is None, key
        assert entry.scope == "organisation" and entry.default == 90, key
        assert (entry.minimum, entry.maximum) == (1, 3650), key


def test_the_two_follow_up_settings_are_built_by_f16():
    """F-16 (decision 7910169204 on #106, scope 1): the deliberate change of this file. The lead time and
    the overdue grace days are no longer Later stage; defaults and bounds as F-03 declared them."""
    catalogue = _catalogue()
    for key, default, maximum in (("followups.lead_days", 3, 60), ("followups.overdue_grace_days", 7, 90)):
        entry = catalogue[key]
        assert entry.stage == "built" and entry.feature is None, key
        assert entry.scope == "organisation" and entry.default == default, key
        assert (entry.minimum, entry.maximum) == (0, maximum), key


def test_the_follow_up_settings_can_be_changed_now_that_f16_builds_them(client, admin):
    for key, value in (("followups.lead_days", 5), ("followups.overdue_grace_days", 10)):
        r = client.put(f"{API}/{key}", headers=admin, json={"value": value, "version": None})
        assert r.status_code == 200, (key, r.text)
        row = {e["key"]: e for e in client.get(f"{API}?area=followups", headers=admin).json()}[key]
        assert row["stage"] == "built" and row["value"] == value and row["can_change"] is True


def test_the_pharmacy_settings_can_be_changed_now_that_f14_builds_them(client, admin):
    for key, value in (("pharmacy.expiry_alert_days", 60), ("pharmacy.dead_stock_days", 120)):
        r = client.put(f"{API}/{key}", headers=admin, json={"value": value, "version": None})
        assert r.status_code == 200, (key, r.text)
        row = {e["key"]: e for e in client.get(f"{API}?area=pharmacy", headers=admin).json()}[key]
        assert row["stage"] == "built" and row["value"] == value and row["can_change"] is True
        r = client.put(f"{API}/{key}", headers=admin, json={"value": 0, "version": None})
        assert r.status_code == 422, (key, r.text)


# --- PRD req. 7: §11 security defaults ------------------------------------------------------------


def test_security_defaults_follow_section_11():
    assert _get("security.password_min_length") == 8
    assert _get("security.lockout_attempts") == 5
    assert _get("security.lockout_minutes") == 15
    assert _get("security.idle_lock_minutes") == 30


def test_me_reports_the_idle_lock_from_the_registry(client, world, admin, set_setting):
    assert client.get("/api/v1/auth/me", headers=admin).json()["idle_lock_minutes"] == 30
    set_setting("security.idle_lock_minutes", 45, organisation_id=world.organisation.id)
    assert client.get("/api/v1/auth/me", headers=admin).json()["idle_lock_minutes"] == 45


# --- AC3: scope resolution ----------------------------------------------------------------------


def test_unknown_key_raises_and_no_organisation_reads_the_default(db, world, set_setting):
    with pytest.raises(KeyError):
        _get("nothing.declared")
    set_setting("security.lockout_attempts", 7, organisation_id=world.organisation.id)
    assert _get("security.lockout_attempts") == 5
    assert _get("security.lockout_attempts", organisation_id=world.organisation.id, db=db) == 7


def test_organisation_value_else_default_and_never_another_organisations(db, world, other_world, set_setting):
    org, other = world.organisation.id, other_world.organisation.id
    assert _get("files.max_upload_mb", organisation_id=org, db=db) == 20
    set_setting("files.max_upload_mb", 35, organisation_id=other)
    assert _get("files.max_upload_mb", organisation_id=org, db=db) == 20
    set_setting("files.max_upload_mb", 12, organisation_id=org)
    assert _get("files.max_upload_mb", organisation_id=org, db=db) == 12
    assert _get("files.max_upload_mb", organisation_id=other, db=db) == 35


def test_branch_value_else_organisation_value_else_default(db, world, test_entries, set_setting):
    org = world.organisation.id
    b1, b2 = (b.id for b in world.branches)
    assert _get("test.branch_count", organisation_id=org, branch_id=b1, db=db) == 10
    set_setting("test.branch_count", 20, organisation_id=org)
    assert _get("test.branch_count", organisation_id=org, branch_id=b1, db=db) == 20
    set_setting("test.branch_count", 30, organisation_id=org, branch_id=b1)
    assert _get("test.branch_count", organisation_id=org, branch_id=b1, db=db) == 30
    assert _get("test.branch_count", organisation_id=org, branch_id=b2, db=db) == 20
    assert _get("test.branch_count", organisation_id=org, db=db) == 20


def test_several_roles_take_the_most_generous_discount_limit(db, world, set_setting):
    org = world.organisation
    gen = Synthetic(db, seed=61)
    senior = gen.role(org, "invented_senior", [])
    junior = gen.role(org, "invented_junior", [])
    quiet = gen.role(org, "invented_quiet", [])
    set_setting("procedures.discount_limit_percent", "10", organisation_id=org.id, role_id=junior.id)
    set_setting("procedures.discount_limit_percent", "25.5", organisation_id=org.id, role_id=senior.id)
    both = gen.user(org, "orga.bothroles", PASSWORD, roles=[junior, senior, quiet], branches=world.branches)
    one = gen.user(org, "orga.oneroles", PASSWORD, roles=[junior], branches=world.branches)
    none = gen.user(org, "orga.noroles", PASSWORD, roles=[quiet], branches=world.branches)
    key = "procedures.discount_limit_percent"
    assert _get(key, organisation_id=org.id, user_id=both.id, db=db) == Decimal("25.5")
    assert _get(key, organisation_id=org.id, role_ids=[junior.id, senior.id], db=db) == Decimal("25.5")
    assert _get(key, organisation_id=org.id, user_id=one.id, db=db) == Decimal("10")
    assert _get(key, organisation_id=org.id, user_id=none.id, db=db) == _catalogue()[key].default


def test_role_combine_min_takes_the_lowest(db, world, test_entries, set_setting):
    org = world.organisation
    gen = Synthetic(db, seed=62)
    a, b = gen.role(org, "invented_a", []), gen.role(org, "invented_b", [])
    set_setting("test.role_floor", 40, organisation_id=org.id, role_id=a.id)
    set_setting("test.role_floor", 15, organisation_id=org.id, role_id=b.id)
    assert _get("test.role_floor", organisation_id=org.id, role_ids=[a.id, b.id], db=db) == 15


def test_user_value_else_default(db, world, test_entries, set_setting):
    org = world.organisation.id
    admin, desk = world.users["admin"], world.users[f"desk_{world.branches[0].code}"]
    set_setting("test.user_switch", True, organisation_id=org, user_id=admin.id)
    assert _get("test.user_switch", organisation_id=org, user_id=admin.id, db=db) is True
    assert _get("test.user_switch", organisation_id=org, user_id=desk.id, db=db) is False


def test_a_deactivated_value_is_not_used(db, world, set_setting):
    row = set_setting("files.link_minutes", 9, organisation_id=world.organisation.id)
    row.is_active = False
    db.flush()
    assert _get("files.link_minutes", organisation_id=world.organisation.id, db=db) == 5


# --- Listing ------------------------------------------------------------------------------------


def test_areas_follow_section_11_order(client, admin):
    r = client.get(f"{API}/areas", headers=admin)
    assert r.status_code == 200, r.text
    areas = r.json()
    assert [a["code"] for a in areas][:3] == ["organisation", "numbering", "security"]
    assert len(areas) == 14 and all(a["title"] for a in areas)


def test_listing_shows_value_default_source_stage_and_last_change(client, admin, world):
    r = client.get(f"{API}?area=security", headers=admin)
    assert r.status_code == 200, r.text
    rows = {e["key"]: e for e in r.json()}
    lock = rows["security.lockout_attempts"]
    assert lock["value"] == 5 and lock["default"] == 5 and lock["source"] == "default"
    assert lock["stage"] == "built" and lock["can_change"] is True
    # Built by F-05-T2 (read by the users loader of the migration).
    assert rows["security.require_change_after_migration"]["stage"] == "built"
    assert rows["security.require_change_after_migration"]["can_change"] is True
    # Built by F-11 (#95): the cancellation window can now be changed by the administrator.
    assert rows["billing.cancel_window"]["stage"] == "built"
    assert rows["billing.cancel_window"]["can_change"] is True
    assert "billing.cancel_window" in rows  # §11 places it under Security

    put = client.put(f"{API}/security.lockout_attempts", headers=admin, json={"value": 6, "version": None})
    assert put.status_code == 200, put.text
    lock = {e["key"]: e for e in client.get(f"{API}?area=security", headers=admin).json()}[
        "security.lockout_attempts"
    ]
    assert lock["value"] == 6 and lock["source"] == "own" and lock["version"] == 1
    assert lock["updated_by_name"] == world.users["admin"].full_name and lock["updated_at"]


def test_listing_masks_secret_values_and_needs_the_view_permission(client, admin, world):
    rows = {e["key"]: e for e in client.get(f"{API}?area=messages", headers=admin).json()}
    assert rows["messages.whatsapp_api_key"]["value"] in (None, "***")
    assert rows["messages.whatsapp_api_key"]["secret"] is True
    desk = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    assert client.get(f"{API}?area=security", headers=desk).status_code == 403
    assert client.get(f"{API}/areas", headers=desk).status_code == 403


def test_manager_views_settings_but_may_change_none_by_default(client, db, world):
    manager = Synthetic(db, seed=63).user(
        world.organisation, "orga.manager", PASSWORD, roles=[world.roles["manager"]], branches=world.branches
    )
    headers = sign_in(client, manager.username)
    r = client.get(f"{API}?area=security", headers=headers)
    assert r.status_code == 200, r.text
    assert not any(e["can_change"] for e in r.json())


def test_branch_target_listing_shows_the_fallback_source(client, admin, world, test_entries, set_setting):
    set_setting("test.branch_count", 20, organisation_id=world.organisation.id)
    branch = world.branches[0].id
    rows = {
        e["key"]: e for e in client.get(f"{API}?area=organisation&branch_id={branch}", headers=admin).json()
    }
    assert rows["test.branch_count"]["value"] == 20 and rows["test.branch_count"]["source"] == "organisation"


# --- AC4: refusals (adversarial) ---------------------------------------------------------------


def test_values_of_the_wrong_type_outside_the_range_or_not_a_choice_answer_422(
    client, admin, world, test_entries
):
    cases = [
        ("security.lockout_attempts", "five"),
        ("security.lockout_attempts", True),
        ("security.lockout_attempts", 2.5),
        ("security.lockout_attempts", 1),  # below the minimum: protection cannot be switched off
        ("security.lockout_minutes", 0),
        ("security.idle_lock_minutes", 481),
        ("print.paper.pharmacy_bill", "A3"),
        ("licence.warn_over_limit", "yes"),
        ("test.colour", "red"),
        ("test.opening", "25:00"),
        ("test.opening", 900),
        ("test.role_limit", "100.5"),
        ("test.role_limit", "abc"),
    ]
    for key, value in cases:
        body: dict[str, Any] = {"value": value, "version": None}
        if key == "test.role_limit":
            body["role_id"] = world.roles["reception"].id
        r = client.put(f"{API}/{key}", headers=admin, json=body)
        assert r.status_code == 422 and _err(r) == "setting_invalid", (key, value, r.status_code, r.text)


def test_valid_values_of_each_type_are_stored(client, admin, db, world, test_entries):
    org = world.organisation.id
    role = world.roles["reception"]
    for key, body, expected in (
        ("print.paper.pharmacy_bill", {"value": "A5"}, "A5"),
        ("licence.warn_over_limit", {"value": False}, False),
        ("test.colour", {"value": "blue"}, "blue"),
        ("test.opening", {"value": "10:30"}, "10:30"),
        ("test.role_limit", {"value": "12.5", "role_id": role.id}, Decimal("12.5")),
    ):
        r = client.put(f"{API}/{key}", headers=admin, json={**body, "version": None})
        assert r.status_code == 200, (key, r.text)
        kwargs: dict[str, Any] = {"role_ids": [role.id]} if "role_id" in body else {}
        assert _get(key, organisation_id=org, db=db, **kwargs) == expected, key


def test_later_stage_and_secret_settings_answer_409(client, admin):
    for key, value in (
        ("pharmacy.gst_enabled", False),  # F-15; billing.payment_head_required is built by F-11
        ("messages.whatsapp_api_key", "invented-key"),
    ):
        r = client.put(f"{API}/{key}", headers=admin, json={"value": value, "version": None})
        assert r.status_code == 409 and _err(r) == "setting_later_stage", (key, r.text)
        r = client.post(f"{API}/{key}/reset", headers=admin, json={"version": 1})
        assert r.status_code == 409 and _err(r) == "setting_later_stage", (key, r.text)


def test_unknown_key_answers_404(client, admin):
    r = client.put(f"{API}/nothing.declared", headers=admin, json={"value": 1, "version": None})
    assert r.status_code == 404


def test_billing_only_user_cannot_change_a_security_setting(client, db, world, test_entries):
    user = _user_with(db, world, "orga.billing", ["admin.settings.view", "admin.settings.billing"], seed=64)
    headers = sign_in(client, user.username)
    r = client.put(f"{API}/security.lockout_attempts", headers=headers, json={"value": 3, "version": None})
    assert r.status_code == 403, r.text
    assert _get("security.lockout_attempts", organisation_id=world.organisation.id, db=db) == 5
    role = world.roles["reception"]
    r = client.put(
        f"{API}/test.role_limit", headers=headers, json={"value": "5", "role_id": role.id, "version": None}
    )
    assert r.status_code == 200, r.text  # its own area


def test_reports_only_user_changes_reports_settings_only(client, db, world):
    user = _user_with(db, world, "orga.reports", ["admin.settings.view", "admin.settings.reports"], seed=65)
    headers = sign_in(client, user.username)
    ok = client.put(f"{API}/files.max_upload_mb", headers=headers, json={"value": 25, "version": None})
    assert ok.status_code == 200, ok.text
    again = client.put(f"{API}/files.max_upload_mb", headers=headers, json={"value": 25, "version": None})
    assert again.status_code == 200  # the same first value again changes nothing
    r = client.put(f"{API}/security.idle_lock_minutes", headers=headers, json={"value": 20, "version": None})
    assert r.status_code == 403


def test_a_user_without_the_view_permission_cannot_change(client, world):
    desk = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    r = client.put(f"{API}/security.lockout_attempts", headers=desk, json={"value": 4, "version": None})
    assert r.status_code == 403


def test_an_outdated_version_answers_409(client, admin):
    url = f"{API}/security.lockout_attempts"
    first = client.put(url, headers=admin, json={"value": 6, "version": None})
    assert first.status_code == 200, first.text
    v1 = first.json()["version"]
    assert client.put(url, headers=admin, json={"value": 7, "version": v1}).status_code == 200
    stale = client.put(url, headers=admin, json={"value": 8, "version": v1})
    assert stale.status_code == 409 and _err(stale) == "stale_record"
    # A "first value" over an existing different value is an outdated copy too.
    blind = client.put(url, headers=admin, json={"value": 9, "version": None})
    assert blind.status_code == 409 and _err(blind) == "stale_record"


def test_a_repeated_first_value_put_creates_one_row(client, admin, db, world):
    models = _mod("app.modules.settings.models")
    body = {"value": 4, "version": None}
    for _ in range(2):
        r = client.put(f"{API}/security.lockout_attempts", headers=admin, json=body)
        assert r.status_code == 200, r.text
    count = db.scalar(
        select(func.count())
        .select_from(models.SettingValue)
        .where(
            models.SettingValue.organisation_id == world.organisation.id,
            models.SettingValue.key == "security.lockout_attempts",
        )
    )
    assert count == 1


def test_targets_must_match_the_scope(client, admin, world, test_entries):
    branch = world.branches[0].id
    role = world.roles["reception"].id
    for key, body in (
        ("security.lockout_attempts", {"value": 4, "branch_id": branch}),
        ("test.role_limit", {"value": "4"}),
        ("test.user_switch", {"value": True}),
        ("test.branch_count", {"value": 4, "role_id": role}),
    ):
        r = client.put(f"{API}/{key}", headers=admin, json={**body, "version": None})
        assert r.status_code == 422 and _err(r) == "setting_invalid", (key, r.text)


def test_targets_of_another_organisation_answer_404(client, admin, db, world, other_world, test_entries):
    models = _mod("app.modules.settings.models")
    foreign_branch = other_world.branches[0].id
    foreign_role = other_world.roles["admin"].id
    foreign_user = other_world.users["admin"].id
    for key, target in (
        ("test.branch_count", {"branch_id": foreign_branch}),
        ("test.role_limit", {"role_id": foreign_role}),
        ("test.user_switch", {"user_id": foreign_user}),
    ):
        value = {"test.branch_count": 5, "test.role_limit": "5", "test.user_switch": True}[key]
        r = client.put(f"{API}/{key}", headers=admin, json={"value": value, "version": None, **target})
        assert r.status_code == 404, (key, r.text)
        r = client.post(f"{API}/{key}/reset", headers=admin, json={"version": 1, **target})
        assert r.status_code == 404, (key, r.text)
        query = "&".join(f"{k}={v}" for k, v in target.items())
        area = "billing" if key == "test.role_limit" else "organisation"
        r = client.get(f"{API}?area={area}&{query}", headers=admin)
        assert r.status_code == 404, (key, r.text)
    # Only the starting role values every organisation is given (F-11-T2, decision 7) are stored.
    stored = db.scalar(
        select(func.count())
        .select_from(models.SettingValue)
        .where(models.SettingValue.key.not_in(list(ROLE_SETTINGS)))
    )
    assert stored == 0


def test_a_branch_the_user_cannot_see_answers_404(client, db, world, test_entries):
    held, other = world.branches
    gen = Synthetic(db, seed=66)
    role = gen.role(
        world.organisation, "invented_branch_admin", ["admin.settings.view", "admin.settings.manage"]
    )
    user = gen.user(world.organisation, "orga.branchadmin", PASSWORD, roles=[role], branches=[held])
    headers = sign_in(client, user.username)
    r = client.put(
        f"{API}/test.branch_count", headers=headers, json={"value": 5, "branch_id": other.id, "version": None}
    )
    assert r.status_code == 404
    r = client.put(
        f"{API}/test.branch_count", headers=headers, json={"value": 5, "branch_id": held.id, "version": None}
    )
    assert r.status_code == 200, r.text


# --- AC5: applies at the next request, audited ---------------------------------------------------


def test_lowered_lockout_limit_is_enforced_at_the_next_sign_in(client, admin, world):
    r = client.put(f"{API}/security.lockout_attempts", headers=admin, json={"value": 3, "version": None})
    assert r.status_code == 200, r.text
    desk = world.users[f"desk_{world.branches[0].code}"]
    for _ in range(3):
        bad = client.post(LOGIN, json={"login": desk.username, "password": "Wrong-pass-1"})
        assert bad.status_code == 401
    r = client.post(LOGIN, json={"login": desk.username, "password": PASSWORD})
    assert r.status_code == 401 and _err(r) == "account_locked"


def test_every_change_and_reset_is_audited_with_old_and_new_values(client, admin, db, world):
    url = f"{API}/security.lockout_attempts"
    first = client.put(url, headers=admin, json={"value": 6, "version": None}).json()
    second = client.put(url, headers=admin, json={"value": 4, "version": first["version"]}).json()
    reset = client.post(f"{url}/reset", headers=admin, json={"version": second["version"]})
    assert reset.status_code == 200, reset.text
    assert reset.json()["value"] == 5 and reset.json()["source"] == "default"
    assert _get("security.lockout_attempts", organisation_id=world.organisation.id, db=db) == 5

    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.organisation_id == world.organisation.id, AuditLog.table_name == "setting_value")
        .order_by(AuditLog.id)
    ).all()
    rows = [r for r in rows if not _seeded(r)]  # the organisation's starting role values (F-11-T2)
    actions = [r.action for r in rows]
    assert actions[:2] == ["insert", "update"], actions
    assert rows[0].after["value"] == 6 and rows[0].after["key"] == "security.lockout_attempts"
    assert rows[1].before["value"] == 6 and rows[1].after["value"] == 4
    reset_rows = [r for r in rows if r.action == "setting_reset"]
    assert len(reset_rows) == 1
    assert reset_rows[0].after["old_value"] == 4 and reset_rows[0].after["new_value"] == 5
    assert all(r.user_id == world.users["admin"].id for r in rows)

    # A new value after a reset uses the same row again (no second row, no delete).
    again = client.put(url, headers=admin, json={"value": 7, "version": None})
    assert again.status_code == 200, again.text
    assert _get("security.lockout_attempts", organisation_id=world.organisation.id, db=db) == 7


def test_a_change_never_rewrites_what_was_stored_before(client, admin, db, world):
    """REQ-SET-003: a setting change applies from the time it is saved; a session issued under the
    old access-token lifetime keeps the expiry it was given."""
    from app.modules.auth.models import AuthSession

    before = db.scalars(select(AuthSession.expires_at)).all()
    r = client.put(f"{API}/security.refresh_token_hours", headers=admin, json={"value": 2, "version": None})
    assert r.status_code == 200, r.text
    assert db.scalars(select(AuthSession.expires_at)).all() == before


# --- AC7: the password rule (planning review S1) --------------------------------------------------


@pytest.mark.parametrize(
    ("password", "accepted"),
    [
        ("abcdefgh!", False),  # letters and symbols, no number
        ("Abc-def-ghi", False),
        ("12345678", False),
        ("1234-5678!", False),  # numbers and symbols, no letter
        ("abcdefgh", False),
        ("abcd1234", True),
        ("Abcd-1234", True),
        ("Abcdefg1", True),  # 8 characters: the §11 minimum
        ("Abc1", False),  # too short
    ],
)
def test_ac7_password_needs_a_letter_and_a_number(password, accepted):
    problem = check_password_strength(password, min_length=8)
    assert (problem is None) is accepted, (password, problem)


def test_ac7_user_create_reset_and_change_refuse_letters_with_symbols(client, admin, db, world):
    weak = "Letters-only-here!"
    users = "/api/v1/admin/users"
    r = client.post(
        users,
        headers={**admin, "Idempotency-Key": "invented-key-ac7-1"},
        json={
            "username": "orga.newcomer", "full_name": "Newcomer Invented", "mobile": "9000077001",
            "role_ids": [world.roles["reception"].id], "branch_ids": [world.branches[0].id],
            "department_ids": [], "temporary_password": weak,
        },
    )  # fmt: skip
    assert r.status_code == 422 and _err(r) == "weak_password", r.text
    desk = world.users[f"desk_{world.branches[0].code}"]
    r = client.post(f"{users}/{desk.id}/reset-password", headers=admin, json={"temporary_password": weak})
    assert r.status_code == 422 and _err(r) == "weak_password", r.text
    r = client.post(
        f"{users}/{desk.id}/reset-password", headers=admin, json={"temporary_password": "Short-pass9"}
    )
    assert r.status_code == 200, r.text
    own = sign_in(client, world.users["admin"].username)
    r = client.post("/api/v1/auth/change-password", headers=own, json={"current": PASSWORD, "new": weak})
    assert r.status_code == 422 and _err(r) == "weak_password", r.text


def test_ac7_bootstrap_asks_again_for_a_password_without_a_number(monkeypatch, capsys):
    from app import cli

    answers = iter(["Letters-and-symbols!", "Good-pass-42", "Good-pass-42"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(answers))
    assert cli._ask_password() == "Good-pass-42"
    assert "number" in capsys.readouterr().out.lower()


def test_the_catalogue_can_be_replaced_per_test(test_entries):
    """The ``test_entries`` fixture itself: entries are SettingDef instances (frozen)."""
    assert "test.colour" in test_entries and "test.colour" in _catalogue()
    entry = test_entries["test.colour"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.default = "blue"  # type: ignore[misc]


# --- AC1: the F-03 schema ------------------------------------------------------------------------


def test_migration_creates_the_f03_schema(engine):
    from sqlalchemy import inspect

    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert {"setting_value", "number_series", "number_series_counter"} <= tables
    cols = {c["name"] for c in insp.get_columns("setting_value")}
    assert {"organisation_id", "key", "scope", "branch_id", "role_id", "user_id", "value", "version",
            "is_active", "legacy_id"} <= cols  # fmt: skip
    series = {c["name"] for c in insp.get_columns("number_series")}
    assert {"organisation_id", "branch_id", "key", "pattern", "padding", "reset_rule", "version"} <= series
    counter = {c["name"] for c in insp.get_columns("number_series_counter")}
    assert {"series_id", "period", "last_number"} <= counter
    uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("setting_value")}
    assert ("organisation_id", "key", "branch_id", "role_id", "user_id") in uniques
    checks = {c["name"] for c in insp.get_check_constraints("setting_value")}
    assert any("scope" in name for name in checks), checks


def test_f03_migration_round_trips(engine):
    """AC1: downgrade to F-03's parent revision removes the F-03 tables (and the later F-21
    revision with them); upgrade restores them."""
    from alembic.config import Config
    from sqlalchemy import inspect

    from alembic import command
    from app.core.db import _normalise
    from tests.conftest import BACKEND, TEST_URI

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    f03 = {"setting_value", "number_series", "number_series_counter"}
    try:
        # F-03's parent: F-21 and F-04 migrations sit on top of F-03's.
        command.downgrade(cfg, "b3f1c2a9d0e4")
        down = set(inspect(engine).get_table_names())
    finally:
        command.upgrade(cfg, "head")
    assert not down & f03
    assert "department" in down  # F-02 is untouched
    assert f03 <= set(inspect(engine).get_table_names())


def test_setting_value_target_must_match_the_scope(db, world):
    from sqlalchemy.exc import IntegrityError

    models = _mod("app.modules.settings.models")
    bad = models.SettingValue(
        organisation_id=world.organisation.id, key="security.lockout_attempts", scope="organisation",
        branch_id=world.branches[0].id, value=4,
    )  # fmt: skip
    db.add(bad)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


# --- Product Owner decision 7760574233: settings read without an organisation -------------------

# Read by the server for every organisation at once (the per-address sign-in limit, the backup job,
# the bootstrap command's password rule): an organisation value would be silently ignored, so they
# are shown read-only with "Set by the server installation" and cannot be changed per organisation.
INSTALLATION_KEYS = (
    "security.sign_in_attempts_per_minute",
    "backup.keep_sets",
    "security.password_min_length",
)


def _has_installation_flag() -> bool:
    registry = _mod("app.modules.settings.registry")
    return "installation_only" in {f.name for f in dataclasses.fields(registry.SettingDef)}


def test_decision_a_the_catalogue_marks_installation_settings():
    assert _has_installation_flag(), "SettingDef has no installation_only flag"
    catalogue = _catalogue()
    for key in INSTALLATION_KEYS:
        assert catalogue[key].installation_only is True, key
        assert catalogue[key].stage == "built" and catalogue[key].scope == "organisation", key
    for key in ("security.lockout_attempts", "security.idle_lock_minutes", "files.max_upload_mb"):
        assert catalogue[key].installation_only is False, key


def test_decision_a_listing_shows_installation_settings_read_only_with_their_effective_value(
    client, admin, world
):
    rows = {e["key"]: e for e in client.get(API, headers=admin).json()}
    for key in INSTALLATION_KEYS:
        entry = rows[key]
        assert entry.get("installation_only") is True, (key, entry)
        assert entry["can_change"] is False, key
        assert entry["value"] == entry["default"] == _get(key), key
        assert entry["source"] == "default" and entry["version"] is None, key
    lockout = rows["security.lockout_attempts"]
    assert lockout.get("installation_only") is False and lockout["can_change"] is True
    areas = {a["code"]: a for a in client.get(f"{API}/areas", headers=admin).json()}
    assert areas["security"]["can_change"] is True  # the other Security settings stay changeable


def test_decision_b_put_and_reset_on_installation_settings_answer_409_and_store_nothing(
    client, admin, db, world
):
    models = _mod("app.modules.settings.models")
    for key in INSTALLATION_KEYS:
        default = _catalogue()[key].default
        r = client.put(f"{API}/{key}", headers=admin, json={"value": default + 1, "version": None})
        assert r.status_code == 409 and _err(r) == "setting_installation_only", (key, r.text)
        r = client.put(f"{API}/{key}", headers=admin, json={"value": "not a number", "version": None})
        assert r.status_code == 409 and _err(r) == "setting_installation_only", (key, r.text)
        r = client.post(f"{API}/{key}/reset", headers=admin, json={"version": None})
        assert r.status_code == 409 and _err(r) == "setting_installation_only", (key, r.text)
        assert _get(key, organisation_id=world.organisation.id, db=db) == default, key
    stored = db.scalar(
        select(func.count())
        .select_from(models.SettingValue)
        .where(models.SettingValue.key.in_(INSTALLATION_KEYS))
    )
    assert stored == 0
    audited = db.scalars(select(AuditLog).where(AuditLog.table_name == "setting_value")).all()
    assert [r for r in audited if not _seeded(r)] == []
