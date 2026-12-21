"""The pharmacy reads: options, stock by item and batch with movements, the expiry, reorder and dead-stock
lists, and the supplier-invoice list and detail (F-14-T5; task #91 AC3; Master PRD F-14-T05; PRD #86
req. 1, 3, 8, 11; REQ-PHA-008, BR-PHA-039, BR-PHA-042, BR-PHA-068; tech spec #86 §Contracts read
routes, decisions 5 and 12, planning review S1).

AC3: stock per item and batch at the active branch (available = non-expired stock); a batch's movements
newest first; the expiry list (expired, and near expiry within ``pharmacy.expiry_alert_days`` or the
screen's window); the reorder list (at or below the level, items with no stock listed, items without a
level not listed but counted, expired stock not available); dead stock (no outward movement for
``pharmacy.dead_stock_days``: a sale, or for a consumable an out adjustment; a new purchase does not
reset the age; never moved counts from the first receipt). Amounts and quantities are decimal strings.
Every name, number and batch is invented (inv#8).
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.modules.masters.models.pharmacy import Medicine
from app.modules.pharmacy import rules, stock
from app.modules.pharmacy.models import MedicineBatch, StockAdjustment
from tests.appointments_support import error, ok
from tests.pharmacy_support import reason
from tests.supplier_support import API, BRANCH_HEADER, SupplierScene, make_scene

D = Decimal
STOCK = f"{API}/stock"
P = f"{API}/purchases"


@pytest.fixture
def s(client, db, world) -> SupplierScene:
    return make_scene(client, db, world)


def _actor(s: SupplierScene, branch_id: int | None = None) -> Actor:
    return Actor(
        user_id=s.world.users["admin"].id, organisation_id=s.org,
        branch_ids=frozenset(b.id for b in s.world.branches), all_branches=True,
        active_branch_id=branch_id or s.a1.id, permissions=frozenset(PERMISSIONS),
    )  # fmt: skip


def _ago(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


def stocked(
    s: SupplierScene,
    item: Medicine,
    number: str,
    qty: str,
    *,
    expiry_days: int = 400,
    received_days_ago: int = 0,
    branch_id: int | None = None,
    rate: str = "12.50",
) -> MedicineBatch:
    """A batch holding ``qty`` (an opening movement), first received ``received_days_ago`` days ago."""
    actor = _actor(s, branch_id)
    assert actor.active_branch_id is not None
    row = stock.find_or_create_batch(
        s.db, actor, branch_id=actor.active_branch_id, medicine_id=item.id, batch_number=number,
        expiry=s.today + timedelta(days=expiry_days), purchase_rate=D(rate), mrp=D("30.00"),
    )  # fmt: skip
    if D(qty) > 0:
        stock.apply_movement(s.db, actor, row, rules.OPENING, D(qty), moved_at=_ago(received_days_ago))
    row.first_received_on = s.today - timedelta(days=received_days_ago)
    s.db.flush()
    return row


def sold(s: SupplierScene, row: MedicineBatch, qty: str, days_ago: int) -> None:
    actor = _actor(s, row.branch_id)
    locked = stock.lock_batches(s.db, actor, [row.id])[0]
    stock.apply_movement(s.db, actor, locked, rules.SALE, -D(qty), moved_at=_ago(days_ago))
    s.db.flush()


def adjusted(s: SupplierScene, row: MedicineBatch, qty: str, days_ago: int) -> None:
    actor = _actor(s, row.branch_id)
    why = reason(s.db, s.org, f"Invented reason {row.batch_number} {qty}")
    locked = stock.lock_batches(s.db, actor, [row.id])[0]
    adj = StockAdjustment(
        organisation_id=s.org, branch_id=row.branch_id, medicine_batch_id=row.id, reason_id=why.id,
        quantity=D(qty),
    )  # fmt: skip
    s.db.add(adj)
    s.db.flush()
    stock.apply_movement(
        s.db, actor, locked, rules.ADJUSTMENT, D(qty), source={"stock_adjustment_id": adj.id},
        moved_at=_ago(days_ago),
    )  # fmt: skip
    s.db.flush()


def get(s: SupplierScene, url: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
    return s.client.get(url, params=params, headers=headers or s.pharmacist)


def _items(body: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {i["medicine_id"]: i for i in body["items"]}


# --- Options ----------------------------------------------------------------------------------------


def test_options_give_the_branch_today_settings_permissions_and_the_active_masters(
    s: SupplierScene, set_setting
):
    set_setting("pharmacy.expiry_alert_days", 30, organisation_id=s.org)
    set_setting("pharmacy.dead_stock_days", 45, organisation_id=s.org)
    why = reason(s.db, s.org, "Invented count fix", "out")
    reason(s.db, s.org, "Invented retired reason", active=False)
    body = ok(get(s, f"{API}/options"))
    assert body["branch"]["id"] == s.a1.id and body["today"] == s.today.isoformat()
    assert (body["expiry_alert_days"], body["dead_stock_days"]) == (30, 45)
    assert body["can"] == {
        "view": True, "purchases_manage": True, "purchases_cancel": True, "stock_adjust": True,
        "suppliers_pay": True,
    }  # fmt: skip
    suppliers = {x["id"]: x for x in body["suppliers"]}
    assert set(suppliers) == {s.sup_in.id, s.sup_out.id, s.sup_nostate.id}
    assert suppliers[s.sup_in.id]["state_id"] == s.home.id and suppliers[s.sup_in.id]["credit_days"] == 30
    medicines = {x["id"]: x for x in body["medicines"]}
    assert s.med_off.id not in medicines and medicines[s.med.id]["gst_pct"] == "12.000"
    assert medicines[s.nogst.id]["gst_pct"] is None and medicines[s.consumable.id]["kind"] == "consumable"
    assert [(r["id"], r["direction"]) for r in body["reasons"]] == [(why.id, "out")]
    assert body["payment_modes"] and all("name" in m for m in body["payment_modes"])
    manager = ok(get(s, f"{API}/options", s.manager))["can"]
    assert manager == {
        "view": True, "purchases_manage": False, "purchases_cancel": False, "stock_adjust": False,
        "suppliers_pay": False,
    }  # fmt: skip
    error(get(s, f"{API}/options", s.desk), 403, "forbidden")


# --- Stock by item and batch ------------------------------------------------------------------------


def test_stock_by_item_and_batch_at_the_active_branch(s: SupplierScene):
    s.saved()  # med, batch INV-B1: 10 + 2 free at 25.00
    expired = stocked(s, s.med, "INV-EXP", "3", expiry_days=-1)
    near = stocked(s, s.med, "INV-NEAR", "2", expiry_days=10)
    stocked(s, s.med, "INV-EMPTY", "0", expiry_days=200)
    stocked(s, s.consumable, "INV-GLV", "5")
    stocked(s, s.med, "INV-THERE", "7", branch_id=s.a2.id)
    s.med.reorder_level = D("20")
    s.db.flush()
    body = ok(get(s, STOCK))
    items = _items(body)
    med = items[s.med.id]
    assert (med["available"], med["expired"], med["on_hand"]) == ("14.000", "3.000", "17.000")
    assert (med["reorder_level"], med["status"], med["item_code"], med["gst_pct"]) == (
        "20.000", "low", "INV-M01", "12.000",
    )  # fmt: skip
    batches = med["batches"]
    assert [b["batch_number"] for b in batches] == ["INV-EXP", "INV-NEAR", "INV-B1"]  # earliest expiry first
    assert [(b["expired"], b["near_expiry"]) for b in batches] == [
        (True, False),
        (False, True),
        (False, False),
    ]
    assert batches[0]["id"] == expired.id and batches[1]["id"] == near.id
    far = batches[2]
    assert (far["quantity"], far["purchase_rate"], far["mrp"]) == ("12.000", "25.00", "40.00")
    assert isinstance(far["version"], int)
    assert items[s.consumable.id]["available"] == "5.000" and items[s.consumable.id]["status"] == "ok"
    assert items[s.zero.id]["on_hand"] == "0.000" and items[s.zero.id]["batches"] == []
    assert s.med_off.id not in items  # inactive and without stock
    assert body["branch_id"] == s.a1.id and body["today"] == s.today.isoformat()


def test_stock_filters_search_kind_and_hide_empty(s: SupplierScene):
    stocked(s, s.med, "INV-A", "4")
    stocked(s, s.consumable, "INV-GLV", "5")
    assert set(_items(ok(get(s, STOCK, q="m05")))) == {s.consumable.id}
    assert set(_items(ok(get(s, STOCK, q="invented item inv-m01")))) == {s.med.id}
    assert set(_items(ok(get(s, STOCK, kind="consumable")))) == {s.consumable.id}
    assert set(_items(ok(get(s, STOCK, hide_empty="true")))) == {s.med.id, s.consumable.id}
    assert ok(get(s, STOCK))["total"] == 4  # med, zero, nogst, consumable (the inactive one has no stock)


def test_an_inactive_item_with_stock_is_still_shown(s: SupplierScene):
    stocked(s, s.med_off, "INV-OFF", "2")
    assert _items(ok(get(s, STOCK)))[s.med_off.id]["on_hand"] == "2.000"


def test_another_branchs_stock_is_seen_only_at_that_branch(s: SupplierScene):
    stocked(s, s.med, "INV-THERE", "7", branch_id=s.a2.id)
    assert _items(ok(get(s, STOCK)))[s.med.id]["on_hand"] == "0.000"
    there = ok(get(s, STOCK, {**s.manager, BRANCH_HEADER: str(s.a2.id)}))
    assert _items(there)[s.med.id]["on_hand"] == "7.000"
    error(get(s, STOCK, {**s.pharmacist, BRANCH_HEADER: str(s.a2.id)}), 403, "branch_forbidden")
    error(get(s, STOCK, s.desk), 403, "forbidden")


def test_a_batch_with_its_movements_newest_first(s: SupplierScene):
    invoice = s.saved()
    batch_id = invoice["lines"][0]["medicine_batch_id"]
    s.take_out(batch_id, "2")
    body = ok(get(s, f"{STOCK}/batches/{batch_id}"))
    assert body["batch"]["id"] == batch_id and body["batch"]["quantity"] == "10.000"
    assert body["batch"]["item_name"] == s.med.name and body["batch"]["medicine_id"] == s.med.id
    moves = [(m["kind"], m["quantity"], m["quantity_after"]) for m in body["items"]]
    assert moves == [("sale", "-2.000", "10.000"), ("purchase", "12.000", "12.000")]
    assert body["items"][1]["supplier_invoice_line_id"] == invoice["lines"][0]["id"]
    assert body["total"] == 2
    there = stocked(s, s.med, "INV-THERE", "7", branch_id=s.a2.id)
    error(get(s, f"{STOCK}/batches/{there.id}"), 404, "not_found")
    ok(get(s, f"{STOCK}/batches/{there.id}", s.manager))  # the manager holds both branches
    error(get(s, f"{STOCK}/batches/{10**12}"), 404, "not_found")


# --- Expiry list ------------------------------------------------------------------------------------


def test_the_expiry_list_shows_expired_and_near_expiry_batches_with_stock(s: SupplierScene, set_setting):
    set_setting("pharmacy.expiry_alert_days", 30, organisation_id=s.org)
    expired = stocked(s, s.med, "INV-EXP", "3", expiry_days=-1)
    today = stocked(s, s.med, "INV-TODAY", "1", expiry_days=0)  # expires today: near, not expired
    edge = stocked(s, s.zero, "INV-EDGE", "2", expiry_days=30)
    stocked(s, s.zero, "INV-OUT", "2", expiry_days=31)
    stocked(s, s.zero, "INV-NONE", "0", expiry_days=5)  # no stock: not listed
    stocked(s, s.med, "INV-THERE", "4", expiry_days=3, branch_id=s.a2.id)
    body = ok(get(s, f"{STOCK}/expiry"))
    assert body["days"] == 30
    assert [(i["batch_id"], i["status"]) for i in body["items"]] == [
        (expired.id, "expired"), (today.id, "near_expiry"), (edge.id, "near_expiry"),
    ]  # fmt: skip
    first = body["items"][0]
    assert (first["quantity"], first["value"], first["item_name"]) == ("3.000", "37.50", s.med.name)
    narrow = ok(get(s, f"{STOCK}/expiry", days=5))
    assert narrow["days"] == 5 and [i["batch_id"] for i in narrow["items"]] == [expired.id, today.id]
    error(get(s, f"{STOCK}/expiry", days=0), 422, "validation_error")


def test_the_expiry_window_defaults_to_the_setting(s: SupplierScene):
    stocked(s, s.med, "INV-89", "1", expiry_days=89)
    stocked(s, s.med, "INV-91", "1", expiry_days=91)
    body = ok(get(s, f"{STOCK}/expiry"))
    assert body["days"] == 90 and [i["batch_number"] for i in body["items"]] == ["INV-89"]


# --- Reorder list -----------------------------------------------------------------------------------


def test_the_reorder_list_is_at_or_below_the_level_and_counts_items_without_one(s: SupplierScene):
    extra = Medicine(organisation_id=s.org, item_code="INV-M06", name="Invented Item INV-M06", kind="retail")
    s.db.add(extra)
    s.db.flush()
    s.med.reorder_level = D("15")
    s.zero.reorder_level = D("0")  # no stock at all: 0 <= 0, listed
    s.consumable.reorder_level = D("5")  # exactly at the level: listed
    extra.reorder_level = D("1")  # 4 on hand: above
    s.med_off.reorder_level = D("10")  # inactive: never listed
    s.db.flush()
    stocked(s, s.med, "INV-A", "12")
    stocked(s, s.med, "INV-EXP", "30", expiry_days=-1)  # expired: not available
    stocked(s, s.med, "INV-THERE", "100", branch_id=s.a2.id)  # another branch: not counted here
    stocked(s, s.consumable, "INV-GLV", "5")
    stocked(s, extra, "INV-X", "4")
    body = ok(get(s, f"{STOCK}/reorder"))
    rows = {i["medicine_id"]: (i["available"], i["reorder_level"]) for i in body["items"]}
    assert rows == {
        s.med.id: ("12.000", "15.000"),
        s.zero.id: ("0.000", "0.000"),
        s.consumable.id: ("5.000", "5.000"),
    }
    assert body["without_level"] == 1  # nogst (the inactive item is not counted)
    there = ok(get(s, f"{STOCK}/reorder", {**s.manager, BRANCH_HEADER: str(s.a2.id)}))
    assert s.med.id not in {i["medicine_id"] for i in there["items"]}


# --- Dead stock -------------------------------------------------------------------------------------


def test_dead_stock_counts_only_outward_movements(s: SupplierScene, set_setting):
    set_setting("pharmacy.dead_stock_days", 30, organisation_id=s.org)
    org = s.org

    def item(code: str, kind: str = "medicine") -> Medicine:
        row = Medicine(organisation_id=org, item_code=code, name=f"Invented Dead {code}", kind=kind)
        s.db.add(row)
        s.db.flush()
        return row

    never = stocked(s, item("DS-A"), "DS-A1", "5", received_days_ago=40)  # never sold: dead
    recent = stocked(s, item("DS-B"), "DS-B1", "5", received_days_ago=40)
    sold(s, recent, "1", 10)  # sold 10 days ago: alive
    old_item = item("DS-C")
    old = stocked(s, old_item, "DS-C1", "2", received_days_ago=60)
    sold(s, old, "2", 50)  # last sale 50 days ago
    fresh = stocked(s, old_item, "DS-C2", "4", received_days_ago=1)  # a new purchase does not reset it
    used = stocked(s, item("DS-E", "consumable"), "DS-E1", "5", received_days_ago=40)
    adjusted(s, used, "-1", 5)  # a consumable used up 5 days ago: alive
    topped = stocked(s, item("DS-F", "consumable"), "DS-F1", "5", received_days_ago=40)
    adjusted(s, topped, "2", 5)  # an inward adjustment: still dead
    counted = stocked(s, item("DS-G"), "DS-G1", "5", received_days_ago=40)
    adjusted(s, counted, "-1", 5)  # a medicine's out adjustment is not a sale: still dead
    stocked(s, item("DS-H"), "DS-H1", "5", received_days_ago=10)  # received 10 days ago: alive
    edge = stocked(s, item("DS-I"), "DS-I1", "1", received_days_ago=30)  # exactly the setting: dead
    stocked(s, item("DS-J"), "DS-J1", "5", received_days_ago=40, branch_id=s.a2.id)  # not this branch
    body = ok(get(s, f"{STOCK}/dead"))
    assert body["days"] == 30
    found = {i["batch_id"]: i for i in body["items"]}
    assert set(found) == {never.id, fresh.id, topped.id, counted.id, edge.id}
    assert found[never.id]["last_outward"] is None
    assert found[never.id]["since"] == (s.today - timedelta(days=40)).isoformat()
    assert found[fresh.id]["last_outward"] == (s.today - timedelta(days=50)).isoformat()
    assert (found[fresh.id]["quantity"], found[fresh.id]["value"]) == ("4.000", "50.00")
    assert body["value_total"] == "262.50"  # (5 + 4 + 7 + 4 + 1) x 12.50
    assert old.id not in found  # emptied: nothing to list


def test_dead_stock_follows_the_setting(s: SupplierScene, set_setting):
    row = stocked(s, s.med, "INV-D", "2", received_days_ago=40)
    assert ok(get(s, f"{STOCK}/dead"))["items"] == []  # the default is 90 days
    set_setting("pharmacy.dead_stock_days", 40, organisation_id=s.org)
    assert [i["batch_id"] for i in ok(get(s, f"{STOCK}/dead"))["items"]] == [row.id]


# --- Supplier invoices: list and detail -------------------------------------------------------------


def test_the_invoice_list_with_outstanding_status_and_filters(s: SupplierScene):
    one = s.saved()  # 280.00
    two = s.saved(s.line(quantity="5", free_quantity="0", rate="10.00", batch_number="INV-B2"))  # 56.00
    gone = s.saved(s.line(batch_number="INV-B3"))
    ok(s.cancel(gone), 200)
    s.paid("100.00", (one, "100.00"))
    far = s.saved(supplier_id=s.sup_out.id)
    body = ok(get(s, P))
    rows = {i["id"]: i for i in body["items"]}
    assert set(rows) == {one["id"], two["id"], gone["id"], far["id"]} and body["total"] == 4
    assert (rows[one["id"]]["outstanding"], rows[one["id"]]["status"]) == ("180.00", "part_paid")
    assert (rows[two["id"]]["grand_total"], rows[two["id"]]["status"]) == ("56.00", "due")
    assert (rows[gone["id"]]["outstanding"], rows[gone["id"]]["status"]) == ("0.00", "cancelled")
    assert rows[one["id"]]["lines"] == 1 and rows[one["id"]]["supplier_name"] == s.sup_in.name
    assert rows[far["id"]]["due_date"] is None
    status = {i["id"] for i in ok(get(s, P, status="part_paid"))["items"]}
    assert status == {one["id"]}
    assert {i["id"] for i in ok(get(s, P, status="cancelled"))["items"]} == {gone["id"]}
    assert {i["id"] for i in ok(get(s, P, status="due"))["items"]} == {two["id"], far["id"]}
    assert {i["id"] for i in ok(get(s, P, supplier_id=s.sup_out.id))["items"]} == {far["id"]}
    assert {i["id"] for i in ok(get(s, P, q=two["invoice_number"].lower()))["items"]} == {two["id"]}
    assert {i["id"] for i in ok(get(s, P, q=one["entry_number"]))["items"]} == {one["id"]}
    future = (s.today + timedelta(days=1)).isoformat()
    assert ok(get(s, P, **{"from": future}))["items"] == []
    assert ok(get(s, P, **{"to": s.today.isoformat()}))["total"] == 4
    error(get(s, P, status="lost"), 422, "validation_error")
    error(get(s, P, headers=s.desk), 403, "forbidden")


def test_the_invoice_list_shows_the_users_branches_only(s: SupplierScene):
    mine = s.saved()
    theirs = ok(s.save(s.body(), headers={**s.admin, BRANCH_HEADER: str(s.a2.id)}), 201)["invoice"]
    assert {i["id"] for i in ok(get(s, P))["items"]} == {mine["id"]}
    assert {i["id"] for i in ok(get(s, P, s.manager))["items"]} == {mine["id"], theirs["id"]}


def test_an_invoice_with_its_lines_returns_and_allocations(s: SupplierScene):
    invoice = s.saved()
    payment = s.paid("50.00", (invoice, "50.00"))
    returned = s.returned(invoice, "1")
    body = ok(get(s, f"{P}/{invoice['id']}"))
    got = body["invoice"]
    assert got["id"] == invoice["id"] and got["lines"] == invoice["lines"]
    assert got["totals"]["grand_total"] == "280.00"
    assert got["outstanding"] == "206.67" and got["display_status"] == "part_paid"  # 280 - 50 - 23.33
    assert [r["id"] for r in body["returns"]] == [returned["id"]]
    assert [
        (a["payment_id"], a["payment_number"], a["amount"], a["is_active"]) for a in body["allocations"]
    ] == [(payment["id"], payment["payment_number"], "50.00", True)]
    ok(get(s, f"{P}/{invoice['id']}", s.manager))
    theirs = ok(s.save(s.body(), headers={**s.admin, BRANCH_HEADER: str(s.a2.id)}), 201)["invoice"]
    error(get(s, f"{P}/{theirs['id']}"), 404, "not_found")
    error(get(s, f"{P}/{10**12}"), 404, "not_found")
    error(get(s, f"{P}/{invoice['id']}", s.desk), 403, "forbidden")


def test_amounts_and_quantities_are_decimal_strings(s: SupplierScene):
    s.saved()
    stock_items = ok(get(s, STOCK))["items"]
    for value in (stock_items[0]["available"], stock_items[0]["on_hand"]):
        assert isinstance(value, str)
    listed = ok(get(s, P))["items"][0]
    assert isinstance(listed["grand_total"], str) and isinstance(listed["outstanding"], str)


def test_dates_are_branch_dates(s: SupplierScene):
    """The list's dates are ISO dates (the branch's), never times."""
    s.saved()
    listed = ok(get(s, P))["items"][0]
    assert date.fromisoformat(listed["invoice_date"]) == s.today
