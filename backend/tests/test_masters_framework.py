"""Masters framework (F-04-T1; Master PRD F-04-T08; PRD #25 req. 1, 8, 11; tech spec #25 §Architecture,
§Testing T1; inv#3, inv#5, inv#6, inv#11).

AC1 catalogue check, AC2 create / edit / status / version / idempotency / uniqueness, AC3 no delete,
locked values and ``ensure_system_values``, AC4 references and "Used in", AC6 permissions and audit.

All names and codes are invented. The master modules are imported inside the tests that need them.
"""

import uuid
from dataclasses import replace
from decimal import Decimal

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import BigInteger, Column, ForeignKey, MetaData, String, Table, func, inspect, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.devdata.synthetic import Synthetic
from app.main import create_app
from app.models.base import CoreColumns, LegacyTrace, OrgScoped
from app.modules.audit.models import AuditLog
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin/masters"
T1_MASTERS = (
    "payment-modes",
    "bill-categories",
    "appointment-types",
    "genders",
    "purchase-types",
    "enquiry-sources",
    "gst-rates",
    "tax-rates",
    "referral-agents",
    "corporate-discounts",
)
T1_TABLES = (
    "payment_mode",
    "bill_category",
    "appointment_type",
    "gender",
    "purchase_type",
    "enquiry_source",
    "gst_rate",
    "tax_rate",
    "referral_agent",
    "corporate_discount",
)

# A valid first value and a valid edit of each T1 master.
SAMPLES: dict[str, tuple[dict, dict]] = {
    "payment-modes": ({"name": "Invented Wallet", "code": "IWAL"}, {"name": "Invented Wallet Two"}),
    "bill-categories": ({"code": "INVB", "name": "Invented Bills"}, {"name": "Invented Bills Two"}),
    "appointment-types": ({"name": "Invented Review"}, {"name": "Invented Review Two"}),
    "genders": ({"name": "Invented Gender"}, {"name": "Invented Gender Two"}),
    "purchase-types": ({"name": "Invented Purchase"}, {"name": "Invented Purchase Two"}),
    "enquiry-sources": ({"name": "Invented Flyer"}, {"name": "Invented Flyer Two"}),
    "gst-rates": ({"name": "7%", "percent": "7"}, {"name": "7 percent"}),
    "tax-rates": (
        {"name": "Invented Tax", "cgst_pct": "2.5", "sgst_pct": "2.5", "igst_pct": "5"},
        {"cgst_pct": "6", "sgst_pct": "6", "igst_pct": "12"},
    ),
    "referral-agents": (
        {"name": "Invented Agency", "commission_type": "percent", "commission_pct": "5"},
        {"commission_type": "amount", "commission_pct": None, "commission_amount": "250.00"},
    ),
    "corporate-discounts": ({"name": "Invented Corp", "percent": "10"}, {"percent": "12.5"}),
}


NUMERIC_FIELDS = {"percent", "cgst_pct", "sgst_pct", "igst_pct", "commission_pct", "commission_amount"}


def _same(name, shown, value):
    if value is None or name not in NUMERIC_FIELDS:
        return shown == value
    return shown is not None and Decimal(shown) == Decimal(value)


def _key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def _create(client, headers, master, body, key=None):
    return client.post(f"{API}/{master}", headers={**headers, **(key or _key())}, json=body)


def _audit(db, table, record_id):
    return db.scalars(
        select(AuditLog)
        .where(AuditLog.table_name == table, AuditLog.record_id == str(record_id))
        .order_by(AuditLog.id)
    ).all()


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _role_user(db, world, role_code, username, seed):
    return Synthetic(db, seed=seed).user(
        world.organisation, username, PASSWORD, roles=[world.roles[role_code]], branches=world.branches
    )


# --- Schema (AC7, REQ-DM-002, REQ-DM-005) -------------------------------------------------------


def test_migration_creates_the_t1_master_tables(engine):
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    for table in T1_TABLES:
        assert table in tables, table
        cols = {c["name"] for c in insp.get_columns(table)}
        assert {"id", "organisation_id", "is_active", "version", "legacy_source", "legacy_id"} <= cols
        indexes = {ix["name"] for ix in insp.get_indexes(table)}
        assert f"uq_{table}_legacy" in indexes, table
    assert "system_code" in {c["name"] for c in insp.get_columns("payment_mode")}
    cols = {c["name"]: c for c in insp.get_columns("tax_rate")}
    assert str(cols["cgst_pct"]["type"]) == "NUMERIC(7, 3)"
    cols = {c["name"]: c for c in insp.get_columns("referral_agent")}
    assert str(cols["commission_amount"]["type"]) == "NUMERIC(12, 2)"


def test_t1_migration_round_trips(engine):
    """AC7: downgrade to F-04's parent (F-21's revision) removes exactly the T1 tables; F-21's and
    F-03's tables stay; upgrade restores them."""
    from alembic.config import Config

    from alembic import command
    from app.core.db import _normalise
    from tests.conftest import BACKEND, TEST_URI

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    try:
        command.downgrade(cfg, "c7e5a1f0b921")
        down = set(inspect(engine).get_table_names())
    finally:
        command.upgrade(cfg, "head")
    assert not down & set(T1_TABLES)
    assert {"notification", "setting_value", "number_series"} <= down
    assert set(T1_TABLES) <= set(inspect(engine).get_table_names())


# --- AC1: the catalogue check -------------------------------------------------------------------


def test_catalogue_check_passes_on_the_real_catalogue():
    from app.modules.masters.catalogue import MASTERS, check_catalogue

    assert set(T1_MASTERS) <= set(MASTERS)
    assert check_catalogue(MASTERS.values()) == []


def test_catalogue_check_fails_on_a_broken_entry():
    from app.modules.masters.catalogue import MASTERS, check_catalogue
    from app.modules.masters.framework import FieldDef

    good = replace(MASTERS["payment-modes"], key="broken-entry")
    not_a_column = replace(good, fields=(*good.fields, FieldDef("no_such_column", "Nothing", "text")))
    bad_ref = replace(
        good, fields=(*good.fields, FieldDef("system_code", "System", "ref", ref="no-such-master"))
    )
    bad_permission = replace(good, manage=("masters.no_such_permission",))
    assert check_catalogue([*MASTERS.values(), good]) == []
    for broken, expected in (
        (not_a_column, "no_such_column"),
        (bad_ref, "no-such-master"),
        (bad_permission, "masters.no_such_permission"),
    ):
        problems = check_catalogue([*MASTERS.values(), broken])
        assert any(expected in p for p in problems), problems


# --- The catalogue route --------------------------------------------------------------------------


def test_catalogue_route_lists_the_t1_masters_with_fields_and_counts(client, admin):
    r = client.get(API, headers=admin)
    assert r.status_code == 200, r.text
    entries = {m["key"]: m for m in r.json()}
    assert set(T1_MASTERS) <= set(entries)
    pm = entries["payment-modes"]
    assert pm["kind"] == "simple" and pm["may_manage"] is True
    assert pm["counts"]["active"] >= 1  # the locked Cash value
    assert {f["name"] for f in pm["fields"]} >= {"name", "code"}
    assert entries["tax-rates"]["kind"] == "rich"


# --- AC2: create, edit, deactivate, reactivate for every T1 master ------------------------------


@pytest.mark.parametrize("master", T1_MASTERS)
def test_create_edit_deactivate_reactivate(master, client, admin, db):
    first, edit = SAMPLES[master]
    r = _create(client, admin, master, first)
    assert r.status_code == 201, r.text
    row = r.json()
    assert row["is_active"] is True and row["locked"] is False
    for name, value in first.items():
        assert _same(name, row["values"][name], value), (name, row["values"][name], value)

    r = client.patch(f"{API}/{master}/{row['id']}", headers=admin, json={"version": row["version"], **edit})
    assert r.status_code == 200, r.text
    edited = r.json()
    assert edited["version"] == row["version"] + 1
    for name, value in edit.items():
        assert _same(name, edited["values"][name], value), (name, edited["values"][name], value)

    r = client.post(
        f"{API}/{master}/{row['id']}/deactivate", headers=admin, json={"version": edited["version"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is False
    r = client.post(
        f"{API}/{master}/{row['id']}/reactivate", headers=admin, json={"version": r.json()["version"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is True
    assert client.get(f"{API}/{master}/{row['id']}", headers=admin).json()["is_active"] is True


def test_list_searches_and_filters_by_status(client, admin):
    for name in ("Invented Alpha", "Invented Beta", "Other Gamma"):
        assert _create(client, admin, "genders", {"name": name}).status_code == 201
    beta = client.get(f"{API}/genders?q=beta", headers=admin).json()
    assert [r["values"]["name"] for r in beta["items"]] == ["Invented Beta"]
    target = beta["items"][0]
    client.post(
        f"{API}/genders/{target['id']}/deactivate", headers=admin, json={"version": target["version"]}
    )
    active = {
        r["values"]["name"] for r in client.get(f"{API}/genders?status=active", headers=admin).json()["items"]
    }
    inactive = client.get(f"{API}/genders?status=inactive", headers=admin).json()
    assert "Invented Beta" not in active and {"Invented Alpha", "Other Gamma"} <= active
    assert [r["values"]["name"] for r in inactive["items"]] == ["Invented Beta"]
    assert inactive["total"] == 1
    every = client.get(f"{API}/genders?status=all&q=invented", headers=admin).json()
    assert every["total"] == 2
    paged = client.get(f"{API}/genders?q=invented&limit=1&offset=1", headers=admin).json()
    assert len(paged["items"]) == 1 and paged["total"] == 2
    r = client.get(f"{API}/genders?status=sometimes", headers=admin)
    assert r.status_code == 422


def test_unknown_master_answers_404(client, admin):
    assert client.get(f"{API}/no-such-master", headers=admin).status_code == 404
    assert _create(client, admin, "no-such-master", {"name": "X"}).status_code == 404


def test_outdated_version_answers_409(client, admin, db):
    row = _create(client, admin, "genders", {"name": "Invented Stale"}).json()
    ok = client.patch(
        f"{API}/genders/{row['id']}", headers=admin, json={"version": row["version"], "name": "New"}
    )
    assert ok.status_code == 200
    stale = client.patch(
        f"{API}/genders/{row['id']}", headers=admin, json={"version": row["version"], "name": "Older Copy"}
    )
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_record"
    stale = client.post(
        f"{API}/genders/{row['id']}/deactivate", headers=admin, json={"version": row["version"]}
    )
    assert stale.status_code == 409
    missing = client.patch(f"{API}/genders/{row['id']}", headers=admin, json={"name": "No Version"})
    assert missing.status_code == 422


def test_repeated_create_with_the_same_key_makes_one_row(client, admin, db):
    key = _key()
    body = {"name": "Invented Once"}
    first = _create(client, admin, "genders", body, key)
    again = _create(client, admin, "genders", body, key)
    assert first.status_code == again.status_code == 201
    assert again.headers.get("Idempotent-Replay") == "true"
    assert first.json()["id"] == again.json()["id"]
    listed = client.get(f"{API}/genders?q=once", headers=admin).json()
    assert listed["total"] == 1
    other_body = _create(client, admin, "genders", {"name": "Invented Other"}, key)
    assert other_body.status_code == 409


def test_names_and_codes_are_unique_case_insensitively(client, admin, world, other_world):
    assert (
        _create(client, admin, "payment-modes", {"name": "Invented Card", "code": "ICRD"}).status_code == 201
    )
    dup_name = _create(client, admin, "payment-modes", {"name": "INVENTED card"})
    assert dup_name.status_code == 409, dup_name.text
    assert dup_name.json()["error"] == {
        **dup_name.json()["error"],
        "code": "duplicate_value",
        "field": "name",
    }
    dup_code = _create(client, admin, "payment-modes", {"name": "Another Card", "code": "icrd"})
    assert dup_code.status_code == 409 and dup_code.json()["error"]["field"] == "code"
    # An edit into an existing name is refused too.
    row = _create(client, admin, "payment-modes", {"name": "Invented Voucher"}).json()
    r = client.patch(
        f"{API}/payment-modes/{row['id']}",
        headers=admin,
        json={"version": row["version"], "name": "invented CARD"},
    )
    assert r.status_code == 409
    # Another organisation may hold the same name.
    other = sign_in(client, other_world.users["admin"].username)
    assert (
        _create(client, other, "payment-modes", {"name": "Invented Card", "code": "ICRD"}).status_code == 201
    )
    # The same name in another master is allowed.
    assert _create(client, admin, "genders", {"name": "Invented Card"}).status_code == 201


def test_values_are_validated_from_the_field_list(client, admin):
    cases = (
        ("genders", {}, "name"),
        ("genders", {"name": "x" * 151}, "name"),
        ("genders", {"name": "Fine", "unknown_field": 1}, "unknown_field"),
        ("genders", {"name": "Fine", "sort_order": "first"}, "sort_order"),
        ("gst-rates", {"name": "Too much", "percent": "101"}, "percent"),
        ("gst-rates", {"name": "Too fine", "percent": "5.0001"}, "percent"),
        ("corporate-discounts", {"name": "Negative Corp", "percent": "-1"}, "percent"),
        ("referral-agents", {"name": "Odd Agent", "commission_type": "barter"}, "commission_type"),
    )
    for master, body, field in cases:
        r = _create(client, admin, master, body)
        assert r.status_code == 422, (master, body, r.status_code, r.text)
        assert r.json()["error"]["field"] == field, (master, body, r.json())


# --- AC3: no deletion; locked values -------------------------------------------------------------


def _master_routes() -> list[tuple[str, str]]:
    found = []
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith(API):
            found.extend((method, ctx.path) for method in route.methods)
    return found


def test_no_route_under_admin_masters_deletes():
    routes = _master_routes()
    assert len(routes) >= 7, routes
    assert not [r for r in routes if r[0] == "DELETE"], routes


def test_delete_request_is_refused_and_the_row_stays(client, admin, db):
    row = _create(client, admin, "genders", {"name": "Invented Keep"}).json()
    r = client.delete(f"{API}/genders/{row['id']}", headers=admin)
    assert r.status_code == 405
    assert client.get(f"{API}/genders/{row['id']}", headers=admin).status_code == 200


def _locked_row(client, headers, master, system_code):
    rows = client.get(f"{API}/{master}?status=all", headers=headers).json()["items"]
    locked = [r for r in rows if r["locked"]]
    assert len(locked) == 1, rows
    assert locked[0]["system_code"] == system_code
    return locked[0]


def test_locked_values_exist_and_cannot_be_deactivated_or_renamed(client, admin, db):
    cash = _locked_row(client, admin, "payment-modes", "cash")
    assert cash["values"]["name"] == "Cash" and cash["is_active"] is True
    consultation = _locked_row(client, admin, "appointment-types", "consultation")
    assert consultation["values"]["name"] == "Consultation"

    r = client.post(
        f"{API}/payment-modes/{cash['id']}/deactivate", headers=admin, json={"version": cash["version"]}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "locked_value"
    r = client.patch(
        f"{API}/payment-modes/{cash['id']}", headers=admin, json={"version": cash["version"], "name": "Money"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "locked_value"
    r = client.patch(
        f"{API}/payment-modes/{cash['id']}", headers=admin, json={"version": cash["version"], "code": "MNY"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "locked_value"
    again = client.get(f"{API}/payment-modes/{cash['id']}", headers=admin).json()
    assert again["values"]["name"] == "Cash" and again["is_active"] is True
    # A value the user adds is not locked and has no system code.
    made = _create(client, admin, "payment-modes", {"name": "Invented UPI"}).json()
    assert made["locked"] is False and made["system_code"] is None
    # The system code cannot be set through the API.
    r = _create(client, admin, "payment-modes", {"name": "Fake Cash", "system_code": "cash"})
    assert r.status_code == 422


def test_ensure_system_values_twice_changes_nothing(db, world):
    from app.modules.masters.models.lists import AppointmentType, PaymentMode
    from app.modules.masters.system_values import ensure_system_values

    org_id = world.organisation.id

    def snapshot():
        rows = []
        for model in (PaymentMode, AppointmentType):
            rows += [
                (model.__tablename__, r.id, r.name, r.system_code, r.version, r.is_active)
                for r in db.scalars(select(model).where(model.organisation_id == org_id))
            ]
        return sorted(rows)

    before = snapshot()
    assert ("payment_mode", "cash") in {(t, s) for t, _, _, s, _, _ in before}
    assert ("appointment_type", "consultation") in {(t, s) for t, _, _, s, _, _ in before}
    audit_before = db.scalar(select(func.count()).select_from(AuditLog))
    ensure_system_values(db, org_id)
    ensure_system_values(db, org_id)
    db.flush()
    assert snapshot() == before
    assert db.scalar(select(func.count()).select_from(AuditLog)) == audit_before


def test_ensure_system_values_adopts_a_value_typed_by_hand(db, world):
    """An organisation that already typed "cash" itself gets that row locked, not a duplicate."""
    from app.modules.masters.models.lists import PaymentMode
    from app.modules.masters.system_values import ensure_system_values

    org = Synthetic(db, seed=61).organisation("ORGC")
    typed = PaymentMode(organisation_id=org.id, name="CASH")
    db.add(typed)
    db.flush()
    ensure_system_values(db, org.id)
    db.flush()
    rows = db.scalars(select(PaymentMode).where(PaymentMode.organisation_id == org.id)).all()
    assert [(r.id, r.system_code) for r in rows] == [(typed.id, "cash")]


# --- AC4: references and "Used in" ----------------------------------------------------------------

# A table of a later feature that points at payment modes, built only for these tests: created
# inside the test transaction (rolled back) and kept out of the application's metadata.
_TEST_METADATA = MetaData()
for _stub in ("organisation", "app_user", "payment_mode"):
    Table(_stub, _TEST_METADATA, Column("id", BigInteger, primary_key=True))


class _TestBase(DeclarativeBase):
    metadata = _TEST_METADATA


class PaymentUse(CoreColumns, OrgScoped, LegacyTrace, _TestBase):
    __tablename__ = "zz_test_payment_use"

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    payment_mode_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("payment_mode.id", ondelete="RESTRICT")
    )


@pytest.fixture
def payment_uses(db, monkeypatch):
    from app.modules.masters import catalogue, usage
    from app.modules.masters.framework import FieldDef, MasterDef

    PaymentUse.__table__.create(db.connection())
    monkeypatch.setattr(usage, "METADATA", [*usage.METADATA, _TEST_METADATA])
    monkeypatch.setitem(
        catalogue.MASTERS,
        "test-payment-uses",
        MasterDef(
            key="test-payment-uses",
            title="Test payment uses",
            group="Test",
            model=PaymentUse,
            kind="rich",
            fields=(
                FieldDef("name", "Name", "text", required=True),
                FieldDef("payment_mode_id", "Payment mode", "ref", ref="payment-modes"),
            ),
            match_key=("name",),
            search=("name",),
            view=("masters.view",),
            manage=("masters.manage",),
        ),
    )
    return PaymentUse


def test_deactivated_value_stays_on_its_record_and_is_refused_for_a_new_one(
    client, admin, db, payment_uses, other_world
):
    mode = _create(client, admin, "payment-modes", {"name": "Invented Cheque"}).json()
    use = _create(client, admin, "test-payment-uses", {"name": "First use", "payment_mode_id": mode["id"]})
    assert use.status_code == 201, use.text
    use = use.json()

    listed = client.get(f"{API}/payment-modes?q=cheque", headers=admin).json()["items"]
    assert listed[0]["used"] == 1
    assert listed[0]["used_in"] == [{"table": "zz_test_payment_use", "count": 1}]

    mode = client.post(
        f"{API}/payment-modes/{mode['id']}/deactivate", headers=admin, json={"version": mode["version"]}
    ).json()
    assert mode["is_active"] is False

    # The record keeps it, shows its name, and an edit that does not change it succeeds.
    shown = client.get(f"{API}/test-payment-uses/{use['id']}", headers=admin).json()
    assert shown["values"]["payment_mode_id"] == mode["id"]
    assert shown["refs"]["payment_mode_id"] == {
        "id": mode["id"],
        "name": "Invented Cheque",
        "is_active": False,
    }
    r = client.patch(
        f"{API}/test-payment-uses/{use['id']}",
        headers=admin,
        json={"version": use["version"], "name": "First use renamed", "payment_mode_id": mode["id"]},
    )
    assert r.status_code == 200, r.text

    # A new record cannot choose it.
    r = _create(client, admin, "test-payment-uses", {"name": "Second use", "payment_mode_id": mode["id"]})
    assert r.status_code == 422 and r.json()["error"] == {
        **r.json()["error"],
        "code": "inactive_reference",
        "field": "payment_mode_id",
    }
    # Nor can another record switch to it.
    cash = _locked_row(client, admin, "payment-modes", "cash")
    other = _create(
        client, admin, "test-payment-uses", {"name": "Third use", "payment_mode_id": cash["id"]}
    ).json()
    r = client.patch(
        f"{API}/test-payment-uses/{other['id']}",
        headers=admin,
        json={"version": other["version"], "payment_mode_id": mode["id"]},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "inactive_reference"

    # Another organisation's value is answered exactly like a missing one (inv#2).
    foreign = sign_in(client, other_world.users["admin"].username)
    theirs = _create(client, foreign, "payment-modes", {"name": "Zeta Foreign Mode"}).json()
    for ref_id in (theirs["id"], 987654321):
        r = _create(client, admin, "test-payment-uses", {"name": "Foreign use", "payment_mode_id": ref_id})
        assert r.status_code == 404, r.text
        assert r.json()["error"]["code"] == "unknown_reference"
        assert r.json()["error"]["field"] == "payment_mode_id"
        assert "Zeta Foreign Mode" not in r.text


# --- AC6: permissions and audit --------------------------------------------------------------------


def test_manager_reads_but_cannot_write(client, admin, db, world):
    manager = _role_user(db, world, "manager", "orga.manager", 62)
    headers = sign_in(client, manager.username)
    row = _create(client, admin, "genders", {"name": "Invented Read"}).json()
    assert client.get(API, headers=headers).status_code == 200
    for master in T1_MASTERS:
        assert client.get(f"{API}/{master}", headers=headers).status_code == 200, master
        r = _create(client, headers, master, SAMPLES[master][0])
        assert r.status_code == 403, (master, r.status_code)
    assert all(m["may_manage"] is False for m in client.get(API, headers=headers).json())
    for method, url, body in (
        ("patch", f"{API}/genders/{row['id']}", {"version": row["version"], "name": "Changed"}),
        ("post", f"{API}/genders/{row['id']}/deactivate", {"version": row["version"]}),
        ("post", f"{API}/genders/{row['id']}/reactivate", {"version": row["version"]}),
    ):
        r = client.request(method, url, headers=headers, json=body)
        assert r.status_code == 403, (method, url, r.status_code)
    assert client.get(f"{API}/genders/{row['id']}", headers=admin).json()["values"]["name"] == "Invented Read"


def test_pharmacist_cannot_write_a_tax_rate_and_keeps_to_pharmacy_masters(client, admin, db, world):
    pharmacist = _role_user(db, world, "pharmacist", "orga.pharmacist", 63)
    headers = sign_in(client, pharmacist.username)
    r = _create(client, headers, "tax-rates", SAMPLES["tax-rates"][0])
    assert r.status_code == 403
    assert client.get(f"{API}/tax-rates", headers=headers).status_code == 403
    tax = _create(client, admin, "tax-rates", SAMPLES["tax-rates"][0]).json()
    r = client.patch(
        f"{API}/tax-rates/{tax['id']}", headers=headers, json={"version": tax["version"], "cgst_pct": "1"}
    )
    assert r.status_code == 403
    # Purchase types are a pharmacy master; GST rates are only read.
    assert _create(client, headers, "purchase-types", {"name": "Invented Credit Buy"}).status_code == 201
    assert client.get(f"{API}/gst-rates", headers=headers).status_code == 200
    assert _create(client, headers, "gst-rates", {"name": "3%", "percent": "3"}).status_code == 403
    visible = {m["key"]: m for m in client.get(API, headers=headers).json()}
    assert "tax-rates" not in visible and "payment-modes" not in visible
    assert visible["purchase-types"]["may_manage"] is True and visible["gst-rates"]["may_manage"] is False


def test_user_without_a_masters_permission_is_refused(client, world):
    headers = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    assert client.get(API, headers=headers).status_code == 403
    assert client.get(f"{API}/genders", headers=headers).status_code == 403


def test_every_write_is_audited_with_before_and_after(client, admin, db, world):
    row = _create(
        client, admin, "corporate-discounts", {"name": "Invented Audit Corp", "percent": "10"}
    ).json()
    row = client.patch(
        f"{API}/corporate-discounts/{row['id']}",
        headers=admin,
        json={"version": row["version"], "percent": "15"},
    ).json()
    row = client.post(
        f"{API}/corporate-discounts/{row['id']}/deactivate", headers=admin, json={"version": row["version"]}
    ).json()
    client.post(
        f"{API}/corporate-discounts/{row['id']}/reactivate", headers=admin, json={"version": row["version"]}
    )
    rows = _audit(db, "corporate_discount", row["id"])
    assert [a.action for a in rows] == ["insert", "update", "deactivate", "reactivate"]
    assert rows[0].after["name"] == "Invented Audit Corp"
    assert Decimal(rows[1].before["percent"]) == Decimal("10") and Decimal(
        rows[1].after["percent"]
    ) == Decimal("15")
    assert rows[2].before == {"is_active": True} and rows[2].after == {"is_active": False}
    assert {a.user_id for a in rows} == {world.users["admin"].id}


def test_money_and_rates_are_exact(client, admin):
    r = _create(
        client, admin, "referral-agents",
        {"name": "Exact Agent", "commission_type": "amount", "commission_amount": "1234567.89"},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    assert r.json()["values"]["commission_amount"] == "1234567.89"
    r = _create(client, admin, "tax-rates", {"name": "Exact Tax", "cgst_pct": "2.125", "sgst_pct": "2.125"})
    assert r.status_code == 201, r.text
    assert r.json()["values"]["cgst_pct"] == "2.125"
    assert r.json()["values"]["igst_pct"] == "0.000"


# --- Verify R1: integrity errors other than uniqueness are not "duplicate" ----------------------


def test_flush_maps_check_violation_to_422_invalid_value(db, world):
    from app.core.errors import AppError
    from app.modules.masters import service
    from app.modules.masters.models.billing import GstRate

    db.add(GstRate(organisation_id=world.organisation.id, name="Invented 500", percent=Decimal("500")))
    with pytest.raises(AppError) as caught:
        service._flush(db)
    assert caught.value.status_code == 422
    assert caught.value.code == "invalid_value"
    assert "500" not in caught.value.message


def test_flush_unique_maps_check_violation_to_422_invalid_value(db, world):
    from app.core.errors import AppError
    from app.modules.masters import service
    from app.modules.masters.models.billing import GstRate

    db.add(GstRate(organisation_id=world.organisation.id, name="Invented 600", percent=Decimal("600")))
    with pytest.raises(AppError) as caught:
        service.flush_unique(db, "Each required detail needs its own label.", "duplicate_value", "items")
    assert caught.value.status_code == 422
    assert caught.value.code == "invalid_value"


def test_flush_still_maps_unique_violation_to_409_duplicate_value(db, world):
    from app.core.errors import AppError
    from app.modules.masters import service
    from app.modules.masters.models.billing import GstRate

    org = world.organisation.id
    db.add(GstRate(organisation_id=org, name="Invented 7", percent=Decimal("7")))
    service._flush(db)
    db.add(GstRate(organisation_id=org, name="Invented seven", percent=Decimal("7")))
    with pytest.raises(AppError) as caught:
        service._flush(db)
    assert caught.value.status_code == 409
    assert caught.value.code == "duplicate_value"


# --- F-07-T1: Concerns and Areas of concern (PRD #70 req. 3; VR-012, VR-013; inv#19) ----------------

F07_MASTERS = {"concerns": "concern", "areas-of-concern": "area_of_concern"}


def test_the_two_f07_masters_are_declared_clinical_lists_with_the_master_rights():
    from app.modules.masters.catalogue import MASTERS

    for key, table in F07_MASTERS.items():
        entry = MASTERS[key]
        assert entry.kind == "simple" and entry.group == "Clinical", key
        assert entry.model.__tablename__ == table
        assert entry.view == ("masters.view",) and entry.manage == ("masters.manage",)
        assert entry.system_values == ()  # no locked values, no seeded list (decision 7)
    assert MASTERS["concerns"].title == "Concerns"
    assert MASTERS["areas-of-concern"].title == "Areas of concern"


@pytest.mark.parametrize("master", sorted(F07_MASTERS))
def test_the_f07_masters_create_edit_deactivate_reactivate_and_never_delete(master, client, admin, db):
    r = _create(client, admin, master, {"name": "Invented Value", "code": "INV1"})
    assert r.status_code == 201, r.text
    row = r.json()
    r = client.patch(
        f"{API}/{master}/{row['id']}",
        headers=admin,
        json={"version": row["version"], "name": "Invented Value Two"},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        f"{API}/{master}/{row['id']}/deactivate", headers=admin, json={"version": r.json()["version"]}
    )
    assert r.status_code == 200 and r.json()["is_active"] is False
    # A deactivated value is kept and listed with every status.
    listed = client.get(f"{API}/{master}?status=all", headers=admin).json()["items"]
    assert [i["values"]["name"] for i in listed if i["id"] == row["id"]] == ["Invented Value Two"]
    r = client.post(
        f"{API}/{master}/{row['id']}/reactivate", headers=admin, json={"version": r.json()["version"]}
    )
    assert r.status_code == 200 and r.json()["is_active"] is True
    assert client.delete(f"{API}/{master}/{row['id']}", headers=admin).status_code == 405
    assert client.get(f"{API}/{master}/{row['id']}", headers=admin).status_code == 200
    assert _create(client, admin, master, {"name": "invented value two"}).status_code == 409


def test_used_in_counts_the_f07_masters_from_the_assessment_foreign_keys():
    from app.modules.masters.usage import referencing_columns

    def names(table: str) -> set[str]:
        return {f"{c.table.name}.{c.name}" for c in referencing_columns(table)}

    assert {"assessment_version.primary_concern_id", "assessment_selection.concern_id"} <= names("concern")
    assert "assessment_selection.area_id" in names("area_of_concern")
    assert "assessment_selection.treatment_category_id" in names("treatment_category")


# --- F-14-T1: Stock adjustment reasons (PRD #86 req. 4; tech spec #86 decision 3) ----------------------


def test_the_stock_adjustment_reasons_master_is_a_pharmacy_list_with_a_direction():
    from app.modules.masters.catalogue import MASTERS

    entry = MASTERS["stock-adjustment-reasons"]
    assert entry.kind == "simple" and entry.group == "Pharmacy"
    assert entry.title == "Stock adjustment reasons"
    assert entry.model.__tablename__ == "stock_adjustment_reason"
    assert entry.view == ("masters.view", "masters.pharmacy.manage")
    assert entry.manage == ("masters.manage", "masters.pharmacy.manage")
    assert entry.system_values == ()  # none seeded (EXT-86-2)
    direction = {f.name: f for f in entry.fields}["direction"]
    assert direction.type == "choice" and direction.choices == ("in", "out", "both")
    assert direction.required and direction.default == "both"


def test_stock_adjustment_reasons_create_edit_deactivate_and_check_the_direction(client, admin):
    master = "stock-adjustment-reasons"
    r = _create(client, admin, master, {"name": "Invented Damage", "direction": "out"})
    assert r.status_code == 201, r.text
    row = r.json()
    assert row["values"]["direction"] == "out"
    r = client.patch(
        f"{API}/{master}/{row['id']}", headers=admin, json={"version": row["version"], "direction": "both"}
    )
    assert r.status_code == 200 and r.json()["values"]["direction"] == "both", r.text
    r = client.post(
        f"{API}/{master}/{row['id']}/deactivate", headers=admin, json={"version": r.json()["version"]}
    )
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert _create(client, admin, master, {"name": "Invented Sideways", "direction": "up"}).status_code == 422
    plain = _create(client, admin, master, {"name": "Invented Count"})
    assert plain.status_code == 201 and plain.json()["values"]["direction"] == "both", plain.text
    assert _create(client, admin, master, {"name": "invented count"}).status_code == 409
    assert client.delete(f"{API}/{master}/{row['id']}", headers=admin).status_code == 405


def test_a_pharmacist_maintains_the_stock_adjustment_reasons(client, db, world):
    _role_user(db, world, "pharmacist", "orga.pharm.reasons", 141)
    headers = sign_in(client, "orga.pharm.reasons")
    r = _create(
        client, headers, "stock-adjustment-reasons", {"name": "Invented Used In Clinic", "direction": "out"}
    )
    assert r.status_code == 201, r.text


def test_used_in_counts_the_reasons_from_the_adjustments():
    from app.modules.masters.usage import referencing_columns

    names = {f"{c.table.name}.{c.name}" for c in referencing_columns("stock_adjustment_reason")}
    assert "stock_adjustment.reason_id" in names
