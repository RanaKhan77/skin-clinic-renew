"""Isolation of the pharmacy module (F-14-T5; task #91 AC4; PRD #86 req. 11; tech spec #86 §Security
implications, §Contracts routes; inv#2, inv#3).

Every route of the module, read from the route table, has an organisation case and a branch case. The
organisation case: an administrator of another organisation (holding every right there) names this
organisation's invoice, payment, batch, invoice line, supplier or item; a route that names a record in
its path answers 404, a write that names one in its body is refused without writing (404, or 422
``invalid_value`` on the field where the record is a choice of the form), and a list never shows it. The
branch case: a pharmacist of the first branch names the second branch's records the same way, and a
request made at a branch the user does not hold is refused (403 ``branch_forbidden``). A route added to
the module without a case here fails the coverage test. Every name, number and batch is invented
(inv#8).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import func, select

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.main import create_app
from app.modules.pharmacy import rules, stock
from app.modules.pharmacy.models import SupplierInvoice, SupplierPayment
from tests.appointments_support import error, ok
from tests.conftest import sign_in
from tests.pharmacy_support import reason
from tests.supplier_support import API, BRANCH_HEADER, SupplierScene, key, make_scene

D = Decimal
PREFIX = "/api/v1"


def _module_routes() -> set[tuple[str, str]]:
    """(method, path under /api/v1) of every route whose handler lives in the pharmacy routes."""
    found = set()
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and route.endpoint.__module__.startswith(
            "app.modules.pharmacy.routes"
        ):
            found.update((m, ctx.path.removeprefix(PREFIX)) for m in route.methods)
    return found


@dataclass
class W:
    s: SupplierScene
    outsider: dict[str, str]  # another organisation's administrator
    a2_admin: dict[str, str]
    inv1: dict[str, Any]
    inv2: dict[str, Any]
    pay1: dict[str, Any]
    pay2: dict[str, Any]
    ret1: dict[str, Any]
    ret2: dict[str, Any]
    adj1: dict[str, Any]
    adj2: dict[str, Any]
    near1: int
    near2: int
    dead1: int
    dead2: int
    reason_id: int

    @property
    def batch1(self) -> int:
        return int(self.inv1["lines"][0]["medicine_batch_id"])

    @property
    def batch2(self) -> int:
        return int(self.inv2["lines"][0]["medicine_batch_id"])

    def get(self, path: str, headers: dict[str, str], **params: Any) -> Any:
        return self.s.client.get(API + path, params=params, headers=headers)

    def post(self, path: str, body: dict[str, Any], headers: dict[str, str]) -> Any:
        return self.s.client.post(API + path, json=body, headers={**headers, **key()})


def _batch(
    s: SupplierScene, branch_id: int, number: str, qty: str, expiry_days: int, received_ago: int
) -> int:
    actor = Actor(
        user_id=s.world.users["admin"].id, organisation_id=s.org, branch_ids=frozenset({branch_id}),
        active_branch_id=branch_id, permissions=frozenset(PERMISSIONS),
    )  # fmt: skip
    row = stock.find_or_create_batch(
        s.db, actor, branch_id=branch_id, medicine_id=s.consumable.id, batch_number=number,
        expiry=s.today + timedelta(days=expiry_days), purchase_rate=D("4.00"), mrp=D("6.00"),
    )  # fmt: skip
    stock.apply_movement(
        s.db, actor, row, rules.OPENING, D(qty), moved_at=datetime.now(UTC) - timedelta(days=received_ago)
    )
    row.first_received_on = s.today - timedelta(days=received_ago)
    s.db.flush()
    return row.id


@pytest.fixture
def w(client, db, world, other_world, set_setting) -> W:
    s = make_scene(client, db, world)
    set_setting("pharmacy.dead_stock_days", 30, organisation_id=s.org)
    a2_admin = {**s.admin, BRANCH_HEADER: str(s.a2.id)}
    inv1 = s.saved()
    inv2 = ok(s.save(s.body(s.line(s.zero, batch_number="INV-Z2")), headers=a2_admin), 201)["invoice"]
    pay1 = s.paid("100.00", (inv1, "50.00"))
    pay2 = ok(s.pay(s.pay_body("100.00", (inv2, "5.00")), headers=a2_admin), 201)["payment"]
    ret1 = s.returned(inv1, "1")
    ret2 = ok(s.return_(s.return_body(inv2, "1"), headers=a2_admin), 201)["return"]
    why = reason(db, s.org, "Invented count fix")
    adj1 = ok(s.client.post(
        f"{API}/adjustments", headers={**s.pharmacist, **key()},
        json={"batch_id": inv1["lines"][0]["medicine_batch_id"], "direction": "out", "quantity": "1",
              "reason_id": why.id, "version": s.batch(inv1["lines"][0]["medicine_batch_id"]).version},
    ), 201)  # fmt: skip
    adj2 = ok(s.client.post(
        f"{API}/adjustments", headers={**a2_admin, **key()},
        json={"batch_id": inv2["lines"][0]["medicine_batch_id"], "direction": "out", "quantity": "1",
              "reason_id": why.id, "version": s.batch(inv2["lines"][0]["medicine_batch_id"]).version},
    ), 201)  # fmt: skip
    return W(
        s=s, outsider=sign_in(client, other_world.users["admin"].username), a2_admin=a2_admin,
        inv1=inv1, inv2=inv2, pay1=pay1, pay2=pay2, ret1=ret1, ret2=ret2, adj1=adj1, adj2=adj2,
        near1=_batch(s, s.a1.id, "ISO-N1", "3", 5, 0), near2=_batch(s, s.a2.id, "ISO-N2", "3", 5, 0),
        dead1=_batch(s, s.a1.id, "ISO-D1", "3", 400, 40), dead2=_batch(s, s.a2.id, "ISO-D2", "3", 400, 40),
        reason_id=why.id,
    )  # fmt: skip


# --- The cases ------------------------------------------------------------------------------------
# Each case gets the scene and "org" or "branch" and asserts the outcome for the outsider (another
# organisation) or the first branch's pharmacist (the second branch's records).


def _who(w: W, case: str) -> dict[str, str]:
    return w.outsider if case == "org" else w.s.pharmacist


def _not_found(r: Any) -> None:
    error(r, 404, "not_found")


def _named(case: str, w: W, mine: Any, theirs: Any) -> Any:
    """The record the case names: this organisation's (org case) or the second branch's (branch case)."""
    return mine if case == "org" else theirs


def c_invoice_get(w: W, case: str) -> None:
    inv = _named(case, w, w.inv1, w.inv2)
    _not_found(w.get(f"/purchases/{inv['id']}", _who(w, case)))


def c_invoice_cancel(w: W, case: str) -> None:
    inv = _named(case, w, w.inv1, w.inv2)
    _not_found(
        w.post(
            f"/purchases/{inv['id']}/cancel", {"version": inv["version"], "reason": "Invented"}, _who(w, case)
        )
    )
    assert w.s.db.get(SupplierInvoice, inv["id"]).status == rules.SAVED  # type: ignore[union-attr]


def c_payment_allocate(w: W, case: str) -> None:
    pay, inv = _named(case, w, (w.pay1, w.inv1), (w.pay2, w.inv2))
    body = {"version": pay["version"], "allocations": [{"invoice_id": inv["id"], "amount": "1.00"}]}
    _not_found(w.post(f"/supplier-payments/{pay['id']}/allocations", body, _who(w, case)))


def c_payment_cancel(w: W, case: str) -> None:
    pay = _named(case, w, w.pay1, w.pay2)
    _not_found(
        w.post(
            f"/supplier-payments/{pay['id']}/cancel",
            {"version": pay["version"], "reason": "Invented"},
            _who(w, case),
        )
    )
    assert w.s.db.get(SupplierPayment, pay["id"]).status == rules.SAVED  # type: ignore[union-attr]


def c_batch_get(w: W, case: str) -> None:
    _not_found(w.get(f"/stock/batches/{_named(case, w, w.batch1, w.batch2)}", _who(w, case)))


def c_supplier_ledger(w: W, case: str) -> None:
    if case == "org":
        _not_found(w.get(f"/suppliers/{w.s.sup_in.id}/ledger", w.outsider))
        return
    body = ok(w.get(f"/suppliers/{w.s.sup_in.id}/ledger", w.s.pharmacist))
    assert {i["branch_id"] for i in body["items"]} == {w.s.a1.id}
    assert w.inv2["id"] not in {i["id"] for i in body["open_invoices"]}


def c_previous(w: W, case: str) -> None:
    if case == "org":
        _not_found(w.get("/purchases/previous", w.outsider, medicine_id=w.s.med.id))
        return
    # The item was bought at the second branch only: nothing previous at the first.
    assert ok(w.get("/purchases/previous", w.s.pharmacist, medicine_id=w.s.zero.id))["previous"] is None


def c_return_record(w: W, case: str) -> None:
    inv = _named(case, w, w.inv1, w.inv2)
    body = {
        "invoice_line_id": inv["lines"][0]["id"],
        "quantity": "1",
        "reason": "Invented",
        "batch_version": 1,
    }
    _not_found(w.post("/returns", body, _who(w, case)))


def c_adjust(w: W, case: str) -> None:
    batch_id = _named(case, w, w.batch1, w.batch2)
    body = {"batch_id": batch_id, "direction": "out", "quantity": "1", "reason_id": w.reason_id, "version": 1}
    _not_found(w.post("/adjustments", body, _who(w, case)))


def c_payment_record(w: W, case: str) -> None:
    s = w.s
    before = s.db.scalar(select(func.count()).select_from(SupplierPayment))
    if case == "org":
        e = error(w.post("/supplier-payments", s.pay_body("10.00"), w.outsider), 422, "invalid_value")
        assert e["field"] == "supplier_id"
    else:
        e = error(
            w.post("/supplier-payments", s.pay_body("10.00", (w.inv2, "1.00")), s.pharmacist),
            422,
            "invalid_value",
        )
        assert e["field"] == "allocations[0].invoice_id"
    assert s.db.scalar(select(func.count()).select_from(SupplierPayment)) == before


def _purchase_case(path: str) -> Callable[[W, str], None]:
    def case_(w: W, case: str) -> None:
        s = w.s
        before = s.db.scalar(select(func.count()).select_from(SupplierInvoice))
        if case == "org":
            e = error(w.post(path, s.body(), w.outsider), 422, "invalid_value")
            assert e["field"] == "supplier_id"
        else:
            error(
                w.post(path, s.body(), {**s.pharmacist, BRANCH_HEADER: str(s.a2.id)}), 403, "branch_forbidden"
            )
        assert s.db.scalar(select(func.count()).select_from(SupplierInvoice)) == before

    return case_


def _listed(
    path: str,
    field: str,
    mine: Callable[[W], set[Any]],
    theirs: Callable[[W], set[Any]],
    *,
    items: str = "items",
) -> Callable[[W, str], None]:
    def case_(w: W, case: str) -> None:
        body = ok(w.get(path, _who(w, case)))
        shown = {i[field] for i in body[items]}
        hidden = (mine(w) | theirs(w)) if case == "org" else theirs(w)
        assert hidden and not shown & hidden, (path, case, shown, hidden)
        if case == "branch":
            assert mine(w) <= shown, (path, shown, mine(w))

    return case_


def c_stock(w: W, case: str) -> None:
    s = w.s
    body = ok(w.get("/stock", _who(w, case)))
    items = {i["medicine_id"]: i for i in body["items"]}
    if case == "org":
        assert not set(items) & {s.med.id, s.zero.id, s.consumable.id}
    else:
        assert items[s.zero.id]["on_hand"] == "0.000"  # the second branch's stock is not counted
        assert w.batch2 not in {b["id"] for i in items.values() for b in i["batches"]}


def c_reorder(w: W, case: str) -> None:
    s = w.s
    s.zero.reorder_level = D("1")
    s.db.flush()
    body = ok(w.get("/stock/reorder", _who(w, case)))
    rows = {i["medicine_id"]: i for i in body["items"]}
    if case == "org":
        assert s.zero.id not in rows
    else:
        assert rows[s.zero.id]["available"] == "0.000"  # 10 at the second branch are not counted here


def c_suppliers(w: W, case: str) -> None:
    s = w.s
    body = ok(w.get("/suppliers", _who(w, case)))
    rows = {i["id"]: i for i in body["items"]}
    if case == "org":
        assert not set(rows) & {s.sup_in.id, s.sup_out.id}
        return
    both = {i["id"]: i for i in ok(w.get("/suppliers", s.manager))["items"]}
    # The pharmacist's balance counts the first branch only: 280 - 100 - 23.33 (one of 12 units at
    # average cost, to the paisa) = 156.67.
    assert rows[s.sup_in.id]["balance"] == "156.67"
    assert D(both[s.sup_in.id]["balance"]) > D(rows[s.sup_in.id]["balance"])


def c_options(w: W, case: str) -> None:
    s = w.s
    if case == "org":
        body = ok(w.get("/options", w.outsider))
        assert not {x["id"] for x in body["suppliers"]} & {s.sup_in.id, s.sup_out.id}
        assert not {x["id"] for x in body["medicines"]} & {s.med.id, s.zero.id}
        assert body["reasons"] == []
    else:
        error(w.get("/options", {**s.pharmacist, BRANCH_HEADER: str(s.a2.id)}), 403, "branch_forbidden")


CASES: dict[tuple[str, str], Callable[[W, str], None]] = {
    ("GET", "/pharmacy/options"): c_options,
    ("GET", "/pharmacy/purchases"): _listed(
        "/purchases", "id", lambda w: {w.inv1["id"]}, lambda w: {w.inv2["id"]}
    ),
    ("GET", "/pharmacy/purchases/{invoice_id}"): c_invoice_get,
    ("GET", "/pharmacy/purchases/previous"): c_previous,
    ("POST", "/pharmacy/purchases/preview"): _purchase_case("/purchases/preview"),
    ("POST", "/pharmacy/purchases"): _purchase_case("/purchases"),
    ("POST", "/pharmacy/purchases/{invoice_id}/cancel"): c_invoice_cancel,
    ("GET", "/pharmacy/stock"): c_stock,
    ("GET", "/pharmacy/stock/batches/{batch_id}"): c_batch_get,
    ("GET", "/pharmacy/stock/expiry"): _listed(
        "/stock/expiry", "batch_id", lambda w: {w.near1}, lambda w: {w.near2}
    ),
    ("GET", "/pharmacy/stock/reorder"): c_reorder,
    ("GET", "/pharmacy/stock/dead"): _listed(
        "/stock/dead", "batch_id", lambda w: {w.dead1}, lambda w: {w.dead2}
    ),
    ("GET", "/pharmacy/adjustments"): _listed(
        "/adjustments", "id", lambda w: {w.adj1["id"]}, lambda w: {w.adj2["id"]}
    ),
    ("POST", "/pharmacy/adjustments"): c_adjust,
    ("GET", "/pharmacy/returns"): _listed(
        "/returns", "id", lambda w: {w.ret1["id"]}, lambda w: {w.ret2["id"]}
    ),
    ("POST", "/pharmacy/returns"): c_return_record,
    ("GET", "/pharmacy/suppliers"): c_suppliers,
    ("GET", "/pharmacy/suppliers/{supplier_id}/ledger"): c_supplier_ledger,
    ("GET", "/pharmacy/supplier-payments"): _listed(
        "/supplier-payments", "id", lambda w: {w.pay1["id"]}, lambda w: {w.pay2["id"]}
    ),
    ("POST", "/pharmacy/supplier-payments"): c_payment_record,
    ("POST", "/pharmacy/supplier-payments/{payment_id}/allocations"): c_payment_allocate,
    ("POST", "/pharmacy/supplier-payments/{payment_id}/cancel"): c_payment_cancel,
}


def test_the_route_table_is_covered_by_the_cases_of_this_file():
    routes = _module_routes()
    assert len(routes) == 22, sorted(routes)
    assert routes == set(CASES), sorted(routes ^ set(CASES))


@pytest.mark.parametrize("route", sorted(CASES), ids=lambda r: f"{r[0]} {r[1]}")
def test_another_organisation_cannot_reach_this_organisations_records(w: W, route: tuple[str, str]):
    CASES[route](w, "org")


@pytest.mark.parametrize("route", sorted(CASES), ids=lambda r: f"{r[0]} {r[1]}")
def test_a_user_of_one_branch_cannot_reach_another_branchs_records(w: W, route: tuple[str, str]):
    CASES[route](w, "branch")
