"""Billing-side masters (F-04-T1; Master PRD F-04-T03, F-04-T04; PRD #25 req. 4, 5, 8; tech spec #25
§Architecture req. 4 and 5, Open architecture decision 5).

AC5 bill categories and their number series; tax rates (validity and the cess rule), referral
commission, corporate discount. All names and codes are invented.
"""

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.modules.audit.models import AuditLog
from app.modules.settings.models import NumberSeries
from tests.conftest import sign_in

API = "/api/v1/admin/masters"
ADMIN = "/api/v1/admin"


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _create(client, headers, master, body):
    return client.post(f"{API}/{master}", headers={**headers, **_key()}, json=body)


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _series_branches(db, organisation_id, key):
    return {
        s.branch_id
        for s in db.scalars(
            select(NumberSeries).where(
                NumberSeries.organisation_id == organisation_id, NumberSeries.key == key
            )
        )
    }


# --- AC5: bill categories and their series ---------------------------------------------------------


def test_new_bill_category_creates_its_series_on_every_active_branch(client, admin, db, world):
    first, second = world.branches
    second.is_active = False
    db.flush()
    r = _create(client, admin, "bill-categories", {"code": "PHX", "name": "Invented Pharmacy Bills"})
    assert r.status_code == 201, r.text
    assert _series_branches(db, world.organisation.id, "bill.PHX") == {first.id}
    series = db.scalar(select(NumberSeries).where(NumberSeries.key == "bill.PHX"))
    assert series.pattern == "{branch}/PHX/{fy}/{number}"
    # The creation is audited (number_series insert, by the session hook).
    assert db.scalar(
        select(AuditLog).where(AuditLog.table_name == "number_series", AuditLog.record_id == str(series.id))
    )


def test_a_branch_created_later_gets_every_active_categorys_series(client, admin, db, world):
    for code in ("OPX", "PRX", "OLD"):
        assert (
            _create(client, admin, "bill-categories", {"code": code, "name": f"Invented {code}"}).status_code
            == 201
        )
    old = client.get(f"{API}/bill-categories?q=OLD", headers=admin).json()["items"][0]
    r = client.post(
        f"{API}/bill-categories/{old['id']}/deactivate", headers=admin, json={"version": old["version"]}
    )
    assert r.status_code == 200
    r = client.post(
        f"{ADMIN}/branches", headers={**admin, **_key()}, json={"code": "NEWB", "name": "Invented Annex"}
    )
    assert r.status_code == 201, r.text
    new_branch = r.json()["id"]
    org = world.organisation.id
    assert new_branch in _series_branches(db, org, "bill.OPX")
    assert new_branch in _series_branches(db, org, "bill.PRX")
    assert new_branch not in _series_branches(db, org, "bill.OLD")


def test_reactivated_category_gets_series_on_branches_added_meanwhile(client, admin, db, world):
    row = _create(client, admin, "bill-categories", {"code": "REX", "name": "Invented Return"}).json()
    row = client.post(
        f"{API}/bill-categories/{row['id']}/deactivate", headers=admin, json={"version": row["version"]}
    ).json()
    new_branch = client.post(
        f"{ADMIN}/branches", headers={**admin, **_key()}, json={"code": "LATR", "name": "Invented Later"}
    ).json()["id"]
    assert new_branch not in _series_branches(db, world.organisation.id, "bill.REX")
    r = client.post(
        f"{API}/bill-categories/{row['id']}/reactivate", headers=admin, json={"version": row["version"]}
    )
    assert r.status_code == 200, r.text
    assert new_branch in _series_branches(db, world.organisation.id, "bill.REX")


def test_bill_category_code_is_required_valid_and_cannot_change(client, admin):
    for body in (
        {"name": "No Code"},
        {"code": "BAD CODE", "name": "Space"},
        {"code": "X" * 21, "name": "Too Long"},
        {"code": "a/b", "name": "Slash"},
    ):
        r = _create(client, admin, "bill-categories", body)
        assert r.status_code == 422, (body, r.text)
        assert r.json()["error"]["field"] == "code"
    row = _create(client, admin, "bill-categories", {"code": "FIX", "name": "Invented Fixed"}).json()
    r = client.patch(
        f"{API}/bill-categories/{row['id']}", headers=admin, json={"version": row["version"], "code": "FIY"}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "immutable_field"
    # Sending the same code back is not a change.
    r = client.patch(
        f"{API}/bill-categories/{row['id']}", headers=admin,
        json={"version": row["version"], "code": "FIX", "name": "Invented Fixed Two"},
    )  # fmt: skip
    assert r.status_code == 200, r.text


# --- Tax rates ------------------------------------------------------------------------------------


def test_tax_rate_validity_dates_are_checked(client, admin):
    body = {
        "name": "Backwards",
        "cgst_pct": "9",
        "sgst_pct": "9",
        "valid_from": "2027-01-01",
        "valid_to": "2026-01-01",
    }
    r = _create(client, admin, "tax-rates", body)
    assert r.status_code == 422 and r.json()["error"]["field"] == "valid_to"
    body = {
        "name": "Forwards",
        "cgst_pct": "9",
        "sgst_pct": "9",
        "valid_from": "2026-01-01",
        "valid_to": "2027-01-01",
    }
    r = _create(client, admin, "tax-rates", body)
    assert r.status_code == 201, r.text
    row = r.json()
    # An edit is checked against the dates already stored.
    r = client.patch(
        f"{API}/tax-rates/{row['id']}",
        headers=admin,
        json={"version": row["version"], "valid_to": "2025-12-31"},
    )
    assert r.status_code == 422 and r.json()["error"]["field"] == "valid_to"
    for field in ("cgst_pct", "sgst_pct", "igst_pct"):
        r = _create(
            client,
            admin,
            "tax-rates",
            {"name": f"Bad {field}", "cgst_pct": "1", "sgst_pct": "1", field: "100.5"},
        )
        assert r.status_code == 422 and r.json()["error"]["field"] == field


def _options(db, world, key="tax-rates"):
    from app.modules.masters.service import active_options

    actor = Actor(
        user_id=world.users["admin"].id,
        organisation_id=world.organisation.id,
        permissions=frozenset(PERMISSIONS),
    )
    return {r.name for r in active_options(db, actor, key)}


def test_tax_rates_offered_for_new_records_follow_validity_and_the_cess_setting(
    client, admin, db, world, set_setting
):
    today = date.today()
    rows = {
        "Invented Medical": {"cgst_pct": "6", "sgst_pct": "6"},
        "Invented Cess": {"cgst_pct": "1", "sgst_pct": "1", "is_cess": True},
        "Invented Expired": {"cgst_pct": "9", "sgst_pct": "9", "valid_to": str(today - timedelta(days=2))},
        "Invented Future": {"cgst_pct": "9", "sgst_pct": "9", "valid_from": str(today + timedelta(days=2))},
        "Invented Dated": {
            "cgst_pct": "9", "sgst_pct": "9",
            "valid_from": str(today - timedelta(days=2)), "valid_to": str(today + timedelta(days=2)),
        },
        "Invented Hidden": {"cgst_pct": "2", "sgst_pct": "2"},
    }  # fmt: skip
    made = {}
    for name, body in rows.items():
        r = _create(client, admin, "tax-rates", {"name": name, **body})
        assert r.status_code == 201, r.text
        made[name] = r.json()
    hidden = made["Invented Hidden"]
    client.post(
        f"{API}/tax-rates/{hidden['id']}/deactivate", headers=admin, json={"version": hidden["version"]}
    )

    offered = _options(db, world)
    assert offered == {"Invented Medical", "Invented Dated"}
    set_setting("billing.cess_on_new_bills", True, organisation_id=world.organisation.id)
    assert _options(db, world) == {"Invented Medical", "Invented Dated", "Invented Cess"}
    # The cess type stays listed on the masters screen either way.
    listed = {r["values"]["name"] for r in client.get(f"{API}/tax-rates", headers=admin).json()["items"]}
    assert "Invented Cess" in listed and "Invented Hidden" in listed


def test_active_options_keep_to_the_organisation(client, admin, db, world, other_world):
    other = sign_in(client, other_world.users["admin"].username)
    assert (
        _create(
            client, other, "tax-rates", {"name": "Zeta Tax", "cgst_pct": "1", "sgst_pct": "1"}
        ).status_code
        == 201
    )
    assert "Zeta Tax" not in _options(db, world)
    assert "Cash" in _options(db, world, "payment-modes")


# --- Referral agents and corporate discounts -----------------------------------------------------


def test_referral_commission_is_a_percent_or_an_amount(client, admin):
    bad = (
        {"commission_type": "percent"},
        {"commission_type": "percent", "commission_amount": "100"},
        {"commission_type": "percent", "commission_pct": "5", "commission_amount": "100"},
        {"commission_type": "amount", "commission_pct": "5"},
        {"commission_pct": "5"},
        {"commission_type": "percent", "commission_pct": "100.5"},
        {"commission_type": "amount", "commission_amount": "-1"},
    )
    for i, body in enumerate(bad):
        r = _create(client, admin, "referral-agents", {"name": f"Agent {i}", **body})
        assert r.status_code == 422, (body, r.text)
    for i, body in enumerate(
        (
            {"commission_type": "percent", "commission_pct": "7.5"},
            {"commission_type": "amount", "commission_amount": "500"},
            {},
        )
    ):
        r = _create(
            client, admin, "referral-agents",
            {"name": f"Good Agent {i}", "agent_type": "Invented Partner", "phone": "9000012345",
             "email": "agent@example.invalid", "address": "1 Invented Road", **body},
        )  # fmt: skip
        assert r.status_code == 201, (body, r.text)
    row = client.get(f"{API}/referral-agents?q=Good Agent 0", headers=admin).json()["items"][0]
    # Switching the type alone leaves the other value missing.
    r = client.patch(
        f"{API}/referral-agents/{row['id']}",
        headers=admin,
        json={"version": row["version"], "commission_type": "amount"},
    )
    assert r.status_code == 422


def test_corporate_discount_percent_is_between_0_and_100(client, admin):
    for value, status in (("-0.5", 422), ("100.001", 422), ("0", 201), ("100", 201)):
        r = _create(
            client, admin, "corporate-discounts", {"name": f"Invented Corp {value}", "percent": value}
        )
        assert r.status_code == status, (value, r.text)
    r = _create(client, admin, "corporate-discounts", {"name": "No Percent"})
    assert r.status_code == 422 and r.json()["error"]["field"] == "percent"


def test_gst_rate_percent_is_unique(client, admin):
    assert _create(client, admin, "gst-rates", {"name": "18%", "percent": "18"}).status_code == 201
    r = _create(client, admin, "gst-rates", {"name": "Eighteen", "percent": "18.000"})
    assert r.status_code == 409 and r.json()["error"]["field"] == "percent"


def test_reactivated_branch_gets_the_series_of_categories_added_while_it_was_inactive(
    client, admin, db, world
):
    """Tech spec #25 decision 5: every active branch always has every active category's series,
    including a branch reactivated after categories were added (review finding F1 on #30)."""
    from app.modules.settings.numbering import next_number

    branch = world.branches[1]
    shown = client.get(f"{ADMIN}/branches/{branch.id}", headers=admin).json()
    r = client.patch(
        f"{ADMIN}/branches/{branch.id}", headers=admin, json={"version": shown["version"], "is_active": False}
    )
    assert r.status_code == 200, r.text
    assert (
        _create(client, admin, "bill-categories", {"code": "WHL", "name": "Invented While"}).status_code
        == 201
    )
    assert branch.id not in _series_branches(db, world.organisation.id, "bill.WHL")

    r = client.patch(
        f"{ADMIN}/branches/{branch.id}",
        headers=admin,
        json={"version": r.json()["version"], "is_active": True},
    )
    assert r.status_code == 200, r.text
    assert branch.id in _series_branches(db, world.organisation.id, "bill.WHL")
    number = next_number(db, organisation_id=world.organisation.id, branch_id=branch.id, key="bill.WHL")
    assert number.endswith("00001") and f"{branch.code}/WHL/" in number
