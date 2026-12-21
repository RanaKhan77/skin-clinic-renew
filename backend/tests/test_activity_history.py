"""Admin › Activity history (F-21-T02, F-21-T03; REQ-AUD-001, REQ-AUD-002, AC-NTF-02, BR-NTF-060;
Master PRD §3.2 and §10.2.4; issue #29 decision AC3, AC4).

A search over the existing ``audit_log``: by date range, activity type, user, record and branch;
read-only; ``audit.view`` (Admin full, Manager view). Bills arrive with F-11, so AC-NTF-02 is shown
with the records that exist today (a branch and a user). All names are invented.
"""

from datetime import timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin"
ACTIVITY = f"{API}/activity"

# Master PRD §10.2.4 "User activity" types.
SECTION_10_2_4 = {
    "bill_edited": "Bill edited",
    "bill_cancelled": "Bill cancelled",
    "stock_edited": "Stock edited",
    "item_deleted": "Item deleted",
    "purchase_return": "Purchase return",
    "user_type_changed": "User type changed",
    "branch_access_changed": "Branch access changed",
}
# Audit actions written today (F-01 audit hook and record_event calls).
AUDIT_ACTIONS = {
    "insert",
    "update",
    "delete",
    "deactivate",
    "reactivate",
    "sign_in",
    "sign_out",
    "sign_in_failed",
    "sign_in_refused_locked",
    "sign_in_refused_inactive",
    "account_locked",
    "password_changed",
    "password_change_failed",
    "password_change_refused_locked",
    "password_reset",
    "permissions_change",
    "file_viewed",
}


@pytest.fixture
def manager(db: Session, world: SyntheticWorld) -> AppUser:
    return Synthetic(db, seed=71).user(
        world.organisation,
        "orga.manager",
        PASSWORD,
        roles=[world.roles["manager"]],
        branches=world.branches,
        all_branches=True,
    )


def _working_in(headers, branch):  # type: ignore[no-untyped-def]
    """The audit row of a change carries the branch the user is working in (the active branch)."""
    return {**headers, "X-Branch-Id": str(branch.id)}


def _rename_branch(client, headers, branch, name):  # type: ignore[no-untyped-def]
    current = client.get(f"{API}/branches/{branch.id}", headers=headers).json()
    r = client.patch(
        f"{API}/branches/{branch.id}", headers=headers, json={"version": current["version"], "name": name}
    )
    assert r.status_code == 200, r.text
    return current["name"]


def _search(client, headers, **params):  # type: ignore[no-untyped-def]
    r = client.get(ACTIVITY, headers=headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _local_day(db: Session, world: SyntheticWorld, row_id: int):  # type: ignore[no-untyped-def]
    row = db.get(AuditLog, row_id)
    assert row is not None
    branch = world.branches[0]  # the administrator's active branch; dates are its calendar days
    return row.occurred_at.astimezone(ZoneInfo(branch.time_zone)).date()


# --- AC3 (AC-NTF-02 with today's records) -------------------------------------------------------


def test_a_change_shows_user_time_branch_and_before_and_after(client, db, world):
    admin = world.users["admin"]
    branch = world.branches[0]
    headers = sign_in(client, admin.username)
    old = _rename_branch(client, headers, branch, "Invented Renamed Clinic")

    body = _search(client, headers, table="branch", record_id=str(branch.id), type="update")
    assert body["total"] == 1
    row = body["items"][0]
    assert row["user_id"] == admin.id and row["user_name"] == admin.full_name
    assert row["occurred_at"]
    assert row["branch_id"] == branch.id and row["branch_code"] == branch.code
    assert row["table_name"] == "branch" and row["record_id"] == str(branch.id)
    assert row["action"] == "update" and row["type_label"]
    assert row["before"] == {"name": old} and row["after"] == {"name": "Invented Renamed Clinic"}
    assert row["description"]  # a readable line even for an automatic row
    assert "reason" in row and "record_label" in row


def test_search_by_user_date_type_and_record_finds_it_and_the_filters_combine(client, db, world):
    admin = world.users["admin"]
    desk = world.users[f"desk_{world.branches[0].code}"]
    branch = world.branches[1]
    headers = sign_in(client, admin.username)
    _rename_branch(client, _working_in(headers, branch), branch, "Invented Combined Clinic")
    found = _search(client, headers, table="branch", record_id=str(branch.id))
    row_id = found["items"][0]["id"]
    assert found["items"][0]["branch_id"] == branch.id
    day = _local_day(db, world, row_id)
    before, after = (day - timedelta(days=1)).isoformat(), (day + timedelta(days=1)).isoformat()

    def ids(**params) -> set[int]:  # type: ignore[no-untyped-def]
        return {r["id"] for r in _search(client, headers, page_size=200, **params)["items"]}

    # Each filter alone finds it.
    assert row_id in ids(user_id=admin.id)
    assert row_id in ids(date_from=day.isoformat(), date_to=day.isoformat())
    assert row_id in ids(type="update")
    assert row_id in ids(table="branch", record_id=str(branch.id))
    assert row_id in ids(branch_id=branch.id)
    # Each filter alone can also leave it out.
    assert row_id not in ids(user_id=desk.id)
    assert row_id not in ids(date_from=before, date_to=before)
    assert row_id not in ids(date_from=after)
    assert row_id not in ids(type="insert")
    assert row_id not in ids(table="app_user")
    assert row_id not in ids(branch_id=world.branches[0].id)
    # Combined: all must hold.
    combined = {
        "user_id": admin.id,
        "date_from": day.isoformat(),
        "date_to": day.isoformat(),
        "type": "update",
        "table": "branch",
        "record_id": str(branch.id),
        "branch_id": branch.id,
    }
    assert ids(**combined) == {row_id}
    for change in (
        {"user_id": desk.id},
        {"type": "insert"},
        {"date_from": after, "date_to": after},
        {"record_id": "0"},
    ):
        assert ids(**{**combined, **change}) == set(), change


def test_newest_first_and_paged(client, db, world):
    headers = sign_in(client, world.users["admin"].username)
    branch = world.branches[0]
    _rename_branch(client, headers, branch, "Invented First Name")
    _rename_branch(client, headers, branch, "Invented Second Name")
    full = _search(client, headers, table="branch", record_id=str(branch.id), type="update")
    assert full["total"] == 2
    assert full["items"][0]["after"] == {"name": "Invented Second Name"}
    p1 = _search(client, headers, table="branch", record_id=str(branch.id), type="update", page_size=1)
    p2 = _search(
        client, headers, table="branch", record_id=str(branch.id), type="update", page_size=1, page=2
    )
    assert p1["total"] == p2["total"] == 2 and p1["page"] == 1 and p2["page"] == 2
    assert [p1["items"][0]["id"], p2["items"][0]["id"]] == [r["id"] for r in full["items"]]


def test_section_10_2_4_types_user_type_and_branch_access_changed(client, db, world):
    admin = world.users["admin"]
    headers = sign_in(client, admin.username)
    desk = world.users[f"desk_{world.branches[0].code}"]
    current = client.get(f"{API}/users/{desk.id}", headers=headers).json()
    r = client.patch(
        f"{API}/users/{desk.id}",
        headers=headers,
        json={
            "version": current["version"],
            "role_ids": [world.roles["reception"].id],
            "branch_ids": [b.id for b in world.branches],
            "default_branch_id": world.branches[0].id,
        },
    )
    assert r.status_code == 200, r.text
    typed = _search(client, headers, type="user_type_changed", user_id=admin.id, page_size=200)
    assert typed["total"] >= 1
    assert {row["table_name"] for row in typed["items"]} == {"user_role"}
    access = _search(client, headers, type="branch_access_changed", user_id=admin.id, page_size=200)
    assert access["total"] >= 1
    assert {row["table_name"] for row in access["items"]} == {"user_branch"}


def test_stock_edited_is_a_stock_adjustment_and_the_pharmacy_tables_have_labels():
    """F-14-T1 (tech spec #86 §Audit): ``stock_edited`` named a table that never existed; it is the
    insert of a stock adjustment. The ten pharmacy tables carry readable names."""
    from app.modules.audit.activity import TABLE_LABELS, TYPES

    assert TYPES["stock_edited"].actions == ("insert",)
    assert TYPES["stock_edited"].tables == ("stock_adjustment",)
    assert TYPES["purchase_return"].tables == ("purchase_return",)
    for table in (
        "medicine_batch", "stock_movement", "stock_adjustment", "stock_snapshot", "supplier_invoice",
        "supplier_invoice_line", "purchase_return", "supplier_payment", "supplier_payment_allocation",
        "supplier_ledger",
    ):  # fmt: skip
        assert TABLE_LABELS.get(table), table


@pytest.mark.parametrize("code", sorted(set(SECTION_10_2_4) - {"user_type_changed", "branch_access_changed"}))
def test_a_type_with_no_data_yet_shows_no_rows(client, world, code):
    headers = sign_in(client, world.users["admin"].username)
    assert _search(client, headers, type=code) == {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": _search(client, headers, type=code)["page_size"],
    }


def test_rows_per_page_come_from_the_organisation_setting(client, world, set_setting):
    headers = sign_in(client, world.users["admin"].username)
    assert _search(client, headers)["page_size"] == 50
    set_setting("activity.page_size", 25, organisation_id=world.organisation.id)
    assert _search(client, headers)["page_size"] == 25


def test_dates_fall_back_to_the_organisation_time_zone_setting(db, world):
    from app.modules.audit.activity import _zone

    actor = SimpleNamespace(organisation_id=world.organisation.id, active_branch_id=None)
    assert _zone(db, actor, None) == ZoneInfo("Asia/Kolkata")  # F-03's org.time_zone


def test_options_list_the_types_users_and_branches(client, world):
    headers = sign_in(client, world.users["admin"].username)
    r = client.get(f"{ACTIVITY}/options", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    types = {t["code"]: t["label"] for t in body["types"]}
    for code, label in SECTION_10_2_4.items():
        assert types.get(code) == label, code
    assert AUDIT_ACTIONS <= set(types)
    assert {u["id"] for u in body["users"]} >= {u.id for u in world.users.values()}
    assert {b["id"] for b in body["branches"]} == {b.id for b in world.branches}
    assert {"code", "label"} <= set(body["tables"][0])


def test_bad_filters_answer_422(client, world):
    headers = sign_in(client, world.users["admin"].username)
    for params in (
        {"type": "no_such_type"},
        {"date_from": "2026-12-10", "date_to": "2026-12-01"},
        {"page": 0},
        {"page_size": 100000},
    ):
        assert client.get(ACTIVITY, headers=headers, params=params).status_code == 422, params


# --- AC4 (adversarial) ---------------------------------------------------------------------------


def test_no_route_changes_or_deletes_an_audit_row():
    """BR-NTF-060, inv#18: the activity routes only read, and no route anywhere writes to them."""
    writing = []
    activity = []
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if not isinstance(route, APIRoute):
            continue
        if "/activity" in ctx.path or "/audit" in ctx.path:
            activity.append(ctx.path)
            writing += [(m, ctx.path) for m in route.methods if m not in {"GET", "HEAD"}]
    assert activity, "the activity routes are missing"
    assert writing == []


def test_writing_methods_on_the_activity_routes_change_nothing(client, db, world):
    headers = sign_in(client, world.users["admin"].username)
    row = db.scalars(
        select(AuditLog).where(AuditLog.organisation_id == world.organisation.id).order_by(AuditLog.id)
    ).first()
    assert row is not None
    snapshot = {c.key: getattr(row, c.key) for c in AuditLog.__mapper__.column_attrs}
    assert client.get(ACTIVITY, headers=headers).status_code == 200
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        for url in (ACTIVITY, f"{ACTIVITY}/{row.id}"):
            r = client.request(method, url, headers=headers, json={"action": "x", "description": "x"})
            assert r.status_code in (404, 405), (method, url, r.status_code)
    db.refresh(row)
    assert {c.key: getattr(row, c.key) for c in AuditLog.__mapper__.column_attrs} == snapshot


def test_routes_without_the_permission_answer_403(client, world):
    desk = world.users[f"desk_{world.branches[0].code}"]  # holds no permission
    headers = sign_in(client, desk.username)
    for url in (ACTIVITY, f"{ACTIVITY}/options"):
        r = client.get(url, headers=headers)
        assert r.status_code == 403, (url, r.text)


def test_a_manager_can_view_but_not_write(client, world, manager):
    headers = sign_in(client, manager.username)
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert "audit.view" in me["permissions"]
    assert client.get(ACTIVITY, headers=headers).status_code == 200
    assert client.get(f"{ACTIVITY}/options", headers=headers).status_code == 200
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert client.request(method, ACTIVITY, headers=headers, json={}).status_code in (404, 405)


def test_another_organisations_audit_rows_are_never_returned(client, db, world, other_world):
    foreign_admin = other_world.users["admin"]
    foreign_branch = other_world.branches[0]
    foreign_headers = sign_in(client, foreign_admin.username)
    _rename_branch(client, foreign_headers, foreign_branch, "Zeta Invented Hidden Clinic")

    headers = sign_in(client, world.users["admin"].username)
    for params in (
        {},
        {"table": "branch", "record_id": str(foreign_branch.id)},
        {"user_id": foreign_admin.id},
        {"branch_id": foreign_branch.id},
        {"type": "update", "page_size": 200},
    ):
        r = client.get(ACTIVITY, headers=headers, params=params)
        assert r.status_code == 200, r.text
        assert "Zeta Invented Hidden Clinic" not in r.text, params
        assert all(row["user_id"] != foreign_admin.id for row in r.json()["items"]), params
    options = client.get(f"{ACTIVITY}/options", headers=headers)
    assert foreign_admin.full_name not in options.text and foreign_branch.name not in options.text


def test_a_branch_limited_viewer_sees_only_their_branches_rows(client, db, world):
    admin_headers = sign_in(client, world.users["admin"].username)
    held, other = world.branches
    _rename_branch(client, _working_in(admin_headers, other), other, "Invented Other Branch Clinic")
    gen = Synthetic(db, seed=72)
    role = gen.role(world.organisation, "activity_viewer", ["audit.view"])
    viewer = gen.user(world.organisation, "orga.viewer", PASSWORD, roles=[role], branches=[held])
    headers = sign_in(client, viewer.username)
    body = _search(client, headers, page_size=200)
    assert body["total"] >= 1
    assert {row["branch_id"] for row in body["items"]} <= {held.id}
    assert _search(client, headers, branch_id=other.id)["total"] == 0
    assert "Invented Other Branch Clinic" not in client.get(ACTIVITY, headers=headers).text
