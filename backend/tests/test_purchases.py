"""Supplier invoices: preview, save, previous purchase and cancel (F-14-T2; task #88; PRD #86 req. 2, 7,
11, 12; REQ-PHA-007, VR-042, D-19, AC-PHA-03; tech spec #86 §Architecture supplier invoice, §Contracts
purchase routes, §Testing T2; decisions 1, 4, 8, 9, 10, 15; planning review S1).

AC1 (AC-PHA-03) an invoice raises the batch by quantity plus free quantity; an existing batch of the
same item, number (any case) and expiry is topped up, otherwise a new batch is made; consumables are
purchased like medicines. AC2 GST from the item master split by the supplier's and the branch's state;
a missing state or rate refused; paise and rupee rounding half to even with the round-off; preview
equals save. AC3 duplicate supplier invoice number refused (allowed after cancel); inactive supplier or
medicine refused; expiry passed refused; one Idempotency-Key makes one invoice; stale version 409. AC4
cancel refused with a payment, with a return, or once stock was used (the provenance case); a cancel
reverses stock and ledger. Permissions and isolation of every route. Every name, number and batch is
invented (inv#8).
"""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.permissions import ACCESS_ATTR, PERMISSIONS
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.main import create_app
from app.modules.masters.models.billing import GstRate
from app.modules.masters.models.lists import PaymentMode, PurchaseType
from app.modules.masters.models.pharmacy import Medicine, State, Supplier
from app.modules.org.models import Branch
from app.modules.patients.service import branch_today
from app.modules.pharmacy import rules, stock
from app.modules.pharmacy.models import (
    MedicineBatch,
    PurchaseReturn,
    StockMovement,
    SupplierInvoice,
    SupplierInvoiceLine,
    SupplierLedger,
    SupplierPayment,
    SupplierPaymentAllocation,
)
from tests.appointments_support import error, ok, outside_branch
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/pharmacy"
P = f"{API}/purchases"
BRANCH_HEADER = "x-branch-id"
D = Decimal

ROUTES = {
    ("POST", "/pharmacy/purchases/preview"): "pharmacy.purchases.manage",
    ("POST", "/pharmacy/purchases"): "pharmacy.purchases.manage",
    ("GET", "/pharmacy/purchases/previous"): "pharmacy.purchases.manage",
    ("POST", "/pharmacy/purchases/{invoice_id}/cancel"): "pharmacy.purchases.cancel",
    # F-14-T5 (task #91): the invoice list and detail reads (deliberate change of this route table).
    ("GET", "/pharmacy/purchases"): "pharmacy.view",
    ("GET", "/pharmacy/purchases/{invoice_id}"): "pharmacy.view",
}


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


@dataclass
class Scene:
    client: TestClient
    db: Session
    world: SyntheticWorld
    admin: dict[str, str]
    pharmacist: dict[str, str]
    manager: dict[str, str]
    desk: dict[str, str]
    a1: Branch
    a2: Branch
    home: State
    away: State
    sup_in: Supplier  # same state as the branch, 30 days' credit
    sup_out: Supplier  # another state, no credit period
    sup_nostate: Supplier
    sup_off: Supplier
    med: Medicine  # GST 12 %
    zero: Medicine  # GST 0 %
    nogst: Medicine
    med_off: Medicine
    consumable: Medicine  # GST 5 %
    seq: int = 0
    _numbers: list[str] = field(default_factory=list)

    @property
    def org(self) -> int:
        return self.world.organisation.id

    @property
    def today(self):
        return branch_today(self.db, self.org, self.a1.id)

    def number(self) -> str:
        self.seq += 1
        return f"INV-SB-{self.seq:04d}"

    def line(self, item: Medicine | None = None, **over: Any) -> dict[str, Any]:
        values: dict[str, Any] = {
            "medicine_id": (item or self.med).id,
            "batch_number": "INV-B1",
            "expiry": (self.today + timedelta(days=400)).isoformat(),
            "quantity": "10",
            "free_quantity": "2",
            "rate": "25.00",
            "mrp": "40.00",
            "discount_pct": "0",
        }
        values.update(over)
        return values

    def body(self, *lines: dict[str, Any], **over: Any) -> dict[str, Any]:
        values: dict[str, Any] = {
            "supplier_id": self.sup_in.id,
            "invoice_number": self.number(),
            "invoice_date": self.today.isoformat(),
            "delivery_number": "INV-DN-1",
            "delivery_date": self.today.isoformat(),
            "lines": list(lines) or [self.line()],
        }
        values.update(over)
        return values

    def save(self, body: dict[str, Any], headers: dict[str, str] | None = None, idem: Any = None):
        return self.client.post(P, json=body, headers={**(headers or self.pharmacist), **(idem or key())})

    def saved(self, *lines: dict[str, Any], **over: Any) -> dict[str, Any]:
        return ok(self.save(self.body(*lines, **over)), 201)["invoice"]

    def preview(self, body: dict[str, Any], headers: dict[str, str] | None = None):
        return self.client.post(f"{P}/preview", json=body, headers=headers or self.pharmacist)

    def cancel(self, invoice: dict[str, Any], headers: dict[str, str] | None = None, **over: Any):
        body = {"version": invoice["version"], "reason": "Invented: wrong batch typed"}
        body.update(over)
        return self.client.post(
            f"{P}/{invoice['id']}/cancel", json=body, headers={**(headers or self.pharmacist), **key()}
        )

    def batch(self, batch_id: int) -> MedicineBatch:
        self.db.expire_all()
        row = self.db.get(MedicineBatch, batch_id)
        assert row is not None
        return row

    def movements(self, batch_id: int) -> list[StockMovement]:
        self.db.expire_all()
        return list(
            self.db.scalars(
                select(StockMovement)
                .where(StockMovement.medicine_batch_id == batch_id)
                .order_by(StockMovement.id)
            )
        )

    def ledger(self, invoice_id: int) -> list[SupplierLedger]:
        self.db.expire_all()
        return list(
            self.db.scalars(
                select(SupplierLedger)
                .where(SupplierLedger.supplier_invoice_id == invoice_id)
                .order_by(SupplierLedger.id)
            )
        )

    def actor(self) -> Actor:
        return Actor(
            user_id=self.world.users["admin"].id,
            organisation_id=self.org,
            branch_ids=frozenset(b.id for b in self.world.branches),
            all_branches=True,
            active_branch_id=self.a1.id,
            permissions=frozenset(PERMISSIONS),
        )

    def take_out(self, batch_id: int, qty: str) -> None:
        """Stock goes out of a batch (a sale, F-15's kind, written through the one stock writer)."""
        actor = self.actor()
        locked = stock.lock_batches(self.db, actor, [batch_id])[0]
        stock.apply_movement(self.db, actor, locked, rules.SALE, -D(qty))
        self.db.flush()


def _medicine(db: Session, org: int, code: str, gst: GstRate | None, *, kind: str = "medicine", active=True):
    row = Medicine(
        organisation_id=org, item_code=code, name=f"Invented Item {code}", kind=kind,
        gst_rate_id=gst.id if gst else None, hsn_code=f"30{code[-2:]}", is_active=active,
    )  # fmt: skip
    db.add(row)
    db.flush()
    return row


def _supplier(db: Session, org: int, name: str, state: State | None, credit: int | None, active=True):
    row = Supplier(
        organisation_id=org, name=name, state_id=state.id if state else None, credit_days=credit,
        is_active=active,
    )  # fmt: skip
    db.add(row)
    db.flush()
    return row


@pytest.fixture
def s(client, db, world) -> Scene:
    org = world.organisation.id
    a1, a2 = world.branches
    synthetic = Synthetic(db, seed=91)
    pharmacist = synthetic.user(
        world.organisation, "orga.pharm", PASSWORD, roles=[world.roles["pharmacist"]], branches=[a1]
    )
    manager = synthetic.user(
        world.organisation, "orga.mgr", PASSWORD, roles=[world.roles["manager"]], branches=[a1, a2]
    )
    home = State(organisation_id=org, name="Invented Home State")
    away = State(organisation_id=org, name="Invented Far State")
    db.add_all([home, away])
    db.flush()
    a1.state_id = home.id
    a2.state_id = home.id
    gst12 = GstRate(organisation_id=org, name="12%", percent=D("12"))
    gst0 = GstRate(organisation_id=org, name="0%", percent=D("0"))
    gst5 = GstRate(organisation_id=org, name="5%", percent=D("5"))
    db.add_all([gst12, gst0, gst5])
    db.flush()
    return Scene(
        client=client,
        db=db,
        world=world,
        admin=sign_in(client, world.users["admin"].username),
        pharmacist=sign_in(client, pharmacist.username),
        manager=sign_in(client, manager.username),
        desk=sign_in(client, world.users[f"desk_{a1.code}"].username),
        a1=a1,
        a2=a2,
        home=home,
        away=away,
        sup_in=_supplier(db, org, "Invented Near Pharma", home, 30),
        sup_out=_supplier(db, org, "Invented Far Pharma", away, None),
        sup_nostate=_supplier(db, org, "Invented Stateless Pharma", None, 15),
        sup_off=_supplier(db, org, "Invented Closed Pharma", home, 30, active=False),
        med=_medicine(db, org, "INV-M01", gst12),
        zero=_medicine(db, org, "INV-M02", gst0),
        nogst=_medicine(db, org, "INV-M03", None),
        med_off=_medicine(db, org, "INV-M04", gst12, active=False),
        consumable=_medicine(db, org, "INV-M05", gst5, kind="consumable"),
    )


# --- The routes ------------------------------------------------------------------------------------


def _rules(dependant: Any) -> list[Any]:
    found = []
    for dep in dependant.dependencies:
        rule = getattr(dep.call, ACCESS_ATTR, None)
        if rule:
            found.append(rule)
        found.extend(_rules(dep))
    return found


def test_each_purchase_route_declares_its_rule_and_there_is_no_delete_or_edit():
    found = {}
    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if isinstance(route, APIRoute) and ctx.path.startswith("/api/v1/pharmacy/purchases"):
            for method in route.methods:
                found[(method, ctx.path.removeprefix("/api/v1"))] = _rules(route.dependant)
    assert set(found) == set(ROUTES)
    for route_key, code in ROUTES.items():
        assert found[route_key] == [("permission", code)], route_key


def test_permissions_on_the_purchase_routes(s: Scene):
    body = s.body()
    error(s.save(body, headers=s.manager), 403, "forbidden")
    error(s.save(body, headers=s.desk), 403, "forbidden")
    error(s.preview(body, headers=s.manager), 403, "forbidden")
    error(
        s.client.get(f"{P}/previous", params={"medicine_id": s.med.id}, headers=s.manager), 403, "forbidden"
    )
    invoice = ok(s.save(body), 201)["invoice"]
    error(s.cancel(invoice, headers=s.manager), 403, "forbidden")
    ok(s.cancel(invoice), 200)


# --- AC1: stock raised by quantity + free ----------------------------------------------------------


def test_invoice_raises_a_new_batch_by_quantity_plus_free(s: Scene):
    invoice = s.saved(s.line(quantity="10", free_quantity="2", rate="25.00", mrp="40.00"))
    line = invoice["lines"][0]
    batch = s.batch(line["medicine_batch_id"])
    assert batch.quantity == D("12")
    assert (batch.batch_number, batch.purchase_rate, batch.mrp) == ("INV-B1", D("25.00"), D("40.00"))
    assert batch.branch_id == s.a1.id and batch.medicine_id == s.med.id
    moves = s.movements(batch.id)
    assert [(m.kind, m.quantity, m.quantity_after) for m in moves] == [(rules.PURCHASE, D("12"), D("12"))]
    assert moves[0].supplier_invoice_line_id == line["id"]
    assert batch.quantity == rules.quantity_from(moves)


def test_same_item_number_and_expiry_tops_up_otherwise_a_new_batch(s: Scene):
    expiry = (s.today + timedelta(days=300)).isoformat()
    first = s.saved(s.line(batch_number="INV-B7", expiry=expiry, quantity="5", free_quantity="0"))
    batch_id = first["lines"][0]["medicine_batch_id"]
    # Same item, number in another case and expiry: topped up; the batch takes the latest rates.
    again = s.saved(
        s.line(
            batch_number="inv-b7", expiry=expiry, quantity="3", free_quantity="1", rate="26.00", mrp="41.00"
        )
    )
    assert again["lines"][0]["medicine_batch_id"] == batch_id
    batch = s.batch(batch_id)
    assert (batch.quantity, batch.purchase_rate, batch.mrp) == (D("9"), D("26.00"), D("41.00"))
    # Another expiry or another number: a new batch each.
    other_expiry = s.saved(
        s.line(batch_number="INV-B7", expiry=(s.today + timedelta(days=301)).isoformat(), quantity="1")
    )
    other_number = s.saved(s.line(batch_number="INV-B8", expiry=expiry, quantity="1"))
    ids = {
        batch_id,
        other_expiry["lines"][0]["medicine_batch_id"],
        other_number["lines"][0]["medicine_batch_id"],
    }
    assert len(ids) == 3
    assert batch.quantity == rules.quantity_from(s.movements(batch_id))


def test_two_lines_of_one_batch_on_one_invoice(s: Scene):
    invoice = s.saved(s.line(quantity="4", free_quantity="0"), s.line(quantity="6", free_quantity="1"))
    ids = {ln["medicine_batch_id"] for ln in invoice["lines"]}
    assert len(ids) == 1
    batch_id = ids.pop()
    assert s.batch(batch_id).quantity == D("11")
    assert [m.quantity_after for m in s.movements(batch_id)] == [D("4"), D("11")]


def test_consumables_are_purchased_like_medicines(s: Scene):
    invoice = s.saved(s.line(s.consumable, quantity="20", free_quantity="0", rate="2.00"))
    line = invoice["lines"][0]
    assert s.batch(line["medicine_batch_id"]).quantity == D("20")
    assert line["gst_pct"] == "5.000"


# --- AC2: GST, rounding, preview -------------------------------------------------------------------


def test_gst_from_the_item_master_split_inside_the_state(s: Scene):
    invoice = s.saved(s.line(quantity="10", free_quantity="2", rate="25.00"))
    line = invoice["lines"][0]
    assert invoice["gst_mode"] == rules.INTRA
    assert (line["gst_pct"], line["hsn_code"], line["item_name"]) == ("12.000", "3001", s.med.name)
    assert (line["taxable"], line["cgst"], line["sgst"], line["igst"], line["amount"]) == (
        "250.00", "15.00", "15.00", "0.00", "280.00",
    )  # fmt: skip
    assert invoice["totals"]["grand_total"] == "280.00"
    # The line keeps the rate it was entered with when the item master changes later.
    stored = s.db.get(SupplierInvoiceLine, line["id"])
    assert stored is not None and stored.gst_pct == D("12")


def test_gst_is_igst_from_another_state(s: Scene):
    invoice = s.saved(s.line(quantity="10", rate="25.00"), supplier_id=s.sup_out.id)
    line = invoice["lines"][0]
    assert invoice["gst_mode"] == rules.INTER
    assert (line["cgst"], line["sgst"], line["igst"]) == ("0.00", "0.00", "30.00")
    t = invoice["totals"]
    assert (t["cgst"], t["sgst"], t["igst"], t["grand_total"]) == ("0.00", "0.00", "30.00", "280.00")


def test_missing_supplier_state_branch_state_or_gst_rate_refused(s: Scene):
    e = error(s.save(s.body(supplier_id=s.sup_nostate.id)), 422, "supplier_state_missing")
    assert e["field"] == "supplier_id"
    e = error(s.save(s.body(s.line(), s.line(s.nogst))), 422, "gst_rate_missing")
    assert e["field"] == "lines[1].medicine_id"
    s.a1.state_id = None
    s.db.flush()
    error(s.save(s.body()), 409, "branch_state_missing")
    error(s.preview(s.body()), 409, "branch_state_missing")
    assert s.db.scalar(select(func.count()).select_from(SupplierInvoice)) == 0


def test_rounding_paise_and_rupee_half_even_with_round_off(s: Scene):
    # 1 x 100.50 at 0 %: 100.50 -> 100 (even), round-off -0.50.
    down = s.saved(s.line(s.zero, quantity="1", free_quantity="0", rate="100.50"))
    assert (down["totals"]["grand_total"], down["totals"]["round_off"]) == ("100.00", "-0.50")
    # 1 x 101.50: 101.50 -> 102 (even), round-off +0.50.
    up = s.saved(s.line(s.zero, quantity="1", free_quantity="0", rate="101.50"))
    assert (up["totals"]["grand_total"], up["totals"]["round_off"]) == ("102.00", "0.50")
    # Paise: 1 x 10.25 less 10 % = 9.225 -> 9.22.
    paise = s.saved(s.line(s.zero, quantity="1", free_quantity="0", rate="10.25", discount_pct="10"))
    assert (paise["lines"][0]["taxable"], paise["lines"][0]["discount_amount"]) == ("9.22", "1.03")
    stored = s.db.get(SupplierInvoice, up["id"])
    assert stored is not None and (stored.round_off, stored.grand_total) == (D("0.50"), D("102.00"))


def test_an_unknown_rounding_rule_is_refused(s: Scene, set_setting):
    set_setting("billing.rounding", "nearest_ten_rupees", organisation_id=s.org)
    error(s.preview(s.body()), 409, "rounding_rule_unknown")


def test_preview_equals_save_and_saves_nothing(s: Scene):
    body = s.body(
        s.line(quantity="3", free_quantity="1", rate="17.35", discount_pct="7.5"),
        s.line(s.consumable, batch_number="INV-C1", quantity="2.5", free_quantity="0", rate="9.99"),
    )
    preview = ok(s.preview(body))
    assert s.db.scalar(select(func.count()).select_from(SupplierInvoice)) == 0
    assert s.db.scalar(select(func.count()).select_from(MedicineBatch)) == 0
    saved = ok(s.save(body), 201)["invoice"]
    assert all(isinstance(v, str) for v in preview["totals"].values())
    assert all(isinstance(ln["amount"], str) and isinstance(ln["quantity"], str) for ln in preview["lines"])
    assert preview["totals"] == saved["totals"]
    assert preview["gst_mode"] == saved["gst_mode"] and preview["due_date"] == saved["due_date"]
    amounts = ("quantity", "free_quantity", "rate", "discount_pct", "discount_amount", "taxable", "gst_pct",
               "cgst", "sgst", "igst", "amount")  # fmt: skip
    assert [{k: ln[k] for k in amounts} for ln in preview["lines"]] == [
        {k: ln[k] for k in amounts} for ln in saved["lines"]
    ]


# --- AC3: refusals, idempotency, numbers, ledger ---------------------------------------------------


def test_duplicate_supplier_invoice_number_refused_and_allowed_after_cancel(s: Scene):
    first = s.saved(invoice_number="INV-DUP-1")
    e = error(s.save(s.body(invoice_number="inv-dup-1")), 409, "invoice_duplicate")
    assert e["field"] == "invoice_number"
    error(s.preview(s.body(invoice_number="INV-DUP-1")), 409, "invoice_duplicate")
    # Another supplier may use the same number.
    ok(s.save(s.body(invoice_number="INV-DUP-1", supplier_id=s.sup_out.id)), 201)
    ok(s.cancel(first), 200)
    again = s.saved(invoice_number="INV-DUP-1")
    assert again["id"] != first["id"]


def test_inactive_supplier_medicine_or_purchase_type_refused(s: Scene):
    e = error(s.save(s.body(supplier_id=s.sup_off.id)), 422, "invalid_value")
    assert e["field"] == "supplier_id"
    e = error(s.save(s.body(s.line(), s.line(s.med_off))), 422, "invalid_value")
    assert e["field"] == "lines[1].medicine_id"
    off_type = PurchaseType(organisation_id=s.org, name="Invented Old Type", is_active=False)
    s.db.add(off_type)
    s.db.flush()
    e = error(s.save(s.body(purchase_type_id=off_type.id)), 422, "invalid_value")
    assert e["field"] == "purchase_type_id"


def test_expiry_passed_refused_and_expiry_today_allowed(s: Scene):
    past = (s.today - timedelta(days=1)).isoformat()
    e = error(s.save(s.body(s.line(), s.line(expiry=past))), 422, "expiry_passed")
    assert e["field"] == "lines[1].expiry"
    ok(s.save(s.body(s.line(expiry=s.today.isoformat()))), 201)


def test_values_out_of_range_refused_naming_the_field(s: Scene):
    tomorrow = (s.today + timedelta(days=1)).isoformat()
    cases = [
        ({"invoice_date": tomorrow}, "invoice_date", "invalid_value"),
        ({"invoice_number": "  "}, "invoice_number", "required"),
        ({"lines": []}, "lines", "required"),
        ({"lines": [s.line(quantity="0")]}, "lines[0].quantity", "invalid_value"),
        ({"lines": [s.line(quantity="1.0001")]}, "lines[0].quantity", "invalid_value"),
        ({"lines": [s.line(free_quantity="-1")]}, "lines[0].free_quantity", "invalid_value"),
        ({"lines": [s.line(rate="-0.01")]}, "lines[0].rate", "invalid_value"),
        ({"lines": [s.line(rate="1.005")]}, "lines[0].rate", "invalid_value"),
        ({"lines": [s.line(mrp="-1")]}, "lines[0].mrp", "invalid_value"),
        ({"lines": [s.line(discount_pct="100.5")]}, "lines[0].discount_pct", "invalid_value"),
        ({"lines": [s.line(batch_number=" ")]}, "lines[0].batch_number", "required"),
    ]
    for over, fld, code in cases:
        e = error(s.save(s.body(**over)), 422, code)
        assert e["field"] == fld, (over, e)
    too_many = [s.line(batch_number=f"INV-T{i}") for i in range(rules.MAX_INVOICE_LINES + 1)]
    error(s.save(s.body(*too_many)), 422, "too_many")
    assert s.db.scalar(select(func.count()).select_from(SupplierInvoice)) == 0


def test_writes_only_at_a_clinic_branch(s: Scene):
    camp = outside_branch(s.db, s.world)
    error(s.save(s.body(), headers={**s.admin, BRANCH_HEADER: str(camp.id)}), 409, "outside_location")


def test_one_idempotency_key_makes_one_invoice(s: Scene):
    body = s.body()
    idem = key()
    first = ok(s.save(body, idem=idem), 201)["invoice"]
    replay = s.save(body, idem=idem)
    assert replay.status_code == 201 and replay.headers.get("Idempotent-Replay") == "true"
    assert replay.json()["invoice"]["id"] == first["id"]
    # Amounts and quantities are decimal strings, never JSON numbers, also in the stored replay (inv#10).
    for answer in (first, replay.json()["invoice"]):
        assert all(isinstance(v, str) for v in answer["totals"].values()), answer["totals"]
        for ln in answer["lines"]:
            for name in ("quantity", "free_quantity", "rate", "mrp", "discount_pct", "gst_pct", "taxable",
                         "cgst", "sgst", "igst", "amount", "discount_amount"):  # fmt: skip
                assert isinstance(ln[name], str), (name, ln[name])
    assert replay.json() == {"invoice": first}
    assert s.db.scalar(select(func.count()).select_from(SupplierInvoice)) == 1
    assert s.batch(first["lines"][0]["medicine_batch_id"]).quantity == D("12")


def test_entry_number_from_the_purchase_series(s: Scene):
    one = s.saved()
    two = s.saved()
    assert one["entry_number"].startswith(f"{s.a1.code}/PE/")
    assert one["entry_number"] != two["entry_number"]
    assert int(two["entry_number"].rsplit("/", 1)[1]) == int(one["entry_number"].rsplit("/", 1)[1]) + 1


def test_ledger_debit_and_due_date_from_the_credit_period(s: Scene):
    invoice = s.saved()
    assert invoice["due_date"] == (s.today + timedelta(days=30)).isoformat()
    entries = s.ledger(invoice["id"])
    assert [(e.entry_type, e.debit, e.credit, e.supplier_id, e.branch_id) for e in entries] == [
        ("invoice", D("280.00"), D("0"), s.sup_in.id, s.a1.id)
    ]
    assert entries[0].entry_date.isoformat() == invoice["invoice_date"]
    # No credit period: no due date.
    none = s.saved(supplier_id=s.sup_out.id)
    assert none["due_date"] is None


def test_previous_purchase_of_an_item(s: Scene):
    empty = ok(s.client.get(f"{P}/previous", params={"medicine_id": s.med.id}, headers=s.pharmacist))
    assert empty["previous"] is None
    s.saved(s.line(rate="24.00", mrp="39.00"))
    later = s.saved(s.line(rate="26.50", mrp="42.00", discount_pct="5", batch_number="INV-B9"),
                    supplier_id=s.sup_out.id)  # fmt: skip
    prev = ok(s.client.get(f"{P}/previous", params={"medicine_id": s.med.id}, headers=s.pharmacist))[
        "previous"
    ]
    assert prev["invoice_id"] == later["id"]
    assert (prev["supplier_id"], prev["supplier_name"]) == (s.sup_out.id, s.sup_out.name)
    assert (prev["rate"], prev["mrp"], prev["discount_pct"], prev["batch_number"]) == (
        "26.50", "42.00", "5.000", "INV-B9",
    )  # fmt: skip
    assert prev["invoice_date"] == later["invoice_date"]
    # A cancelled invoice is not a previous purchase.
    ok(s.cancel(later), 200)
    prev = ok(s.client.get(f"{P}/previous", params={"medicine_id": s.med.id}, headers=s.pharmacist))[
        "previous"
    ]
    assert prev["rate"] == "24.00"


# --- AC4: cancel ----------------------------------------------------------------------------------


def test_cancel_reverses_stock_and_ledger(s: Scene):
    invoice = s.saved()
    batch_id = invoice["lines"][0]["medicine_batch_id"]
    done = ok(s.cancel(invoice), 200)["invoice"]
    assert done["status"] == rules.CANCELLED and done["version"] == invoice["version"] + 1
    assert s.batch(batch_id).quantity == D("0")
    moves = s.movements(batch_id)
    assert [(m.kind, m.quantity) for m in moves] == [
        (rules.PURCHASE, D("12")),
        (rules.PURCHASE_CANCEL, D("-12")),
    ]
    assert moves[1].supplier_invoice_line_id == invoice["lines"][0]["id"]
    entries = s.ledger(invoice["id"])
    assert [(e.entry_type, e.debit, e.credit) for e in entries] == [
        ("invoice", D("280.00"), D("0")), ("invoice_cancel", D("0"), D("280.00")),
    ]  # fmt: skip
    stored = s.db.get(SupplierInvoice, invoice["id"])
    assert stored is not None
    assert stored.cancelled_reason == "Invented: wrong batch typed" and stored.cancelled_at is not None
    assert s.db.scalar(select(func.count()).select_from(SupplierInvoiceLine)) == 1  # lines kept
    error(s.cancel(done), 409, "invoice_cancelled")


def test_cancel_stale_version_and_missing_reason(s: Scene):
    invoice = s.saved()
    error(s.cancel(invoice, version=invoice["version"] + 5), 409, "stale_record")
    e = error(s.cancel(invoice, reason="  "), 422, "required")
    assert e["field"] == "reason"
    assert s.db.get(SupplierInvoice, invoice["id"]).status == rules.SAVED  # type: ignore[union-attr]


def test_cancel_refused_with_a_payment_allocation(s: Scene):
    invoice = s.saved()
    mode = s.db.scalar(select(PaymentMode).where(PaymentMode.organisation_id == s.org).limit(1))
    assert mode is not None
    payment = SupplierPayment(
        organisation_id=s.org, branch_id=s.a1.id, payment_number="INV-SP-1", supplier_id=s.sup_in.id,
        paid_on=s.today, payment_mode_id=mode.id, amount=D("100.00"),
    )  # fmt: skip
    s.db.add(payment)
    s.db.flush()
    s.db.add(
        SupplierPaymentAllocation(
            organisation_id=s.org, branch_id=s.a1.id, supplier_payment_id=payment.id,
            supplier_invoice_id=invoice["id"], amount=D("100.00"),
        )
    )  # fmt: skip
    s.db.flush()
    error(s.cancel(invoice), 409, "invoice_has_payments")
    assert s.batch(invoice["lines"][0]["medicine_batch_id"]).quantity == D("12")


def test_cancel_refused_with_a_return(s: Scene):
    invoice = s.saved()
    line = invoice["lines"][0]
    s.db.add(
        PurchaseReturn(
            organisation_id=s.org, branch_id=s.a1.id, return_number="INV-PR-1", supplier_id=s.sup_in.id,
            supplier_invoice_id=invoice["id"], supplier_invoice_line_id=line["id"],
            medicine_batch_id=line["medicine_batch_id"], quantity=D("1"), rate=D("25.00"),
            taxable=D("25.00"), cgst=D("1.50"), sgst=D("1.50"), igst=D("0"), round_off=D("0"),
            total=D("28.00"), reason="Invented: damaged", returned_on=s.today,
        )
    )  # fmt: skip
    s.db.flush()
    error(s.cancel(invoice), 409, "invoice_has_returns")


def test_cancel_refused_once_stock_went_out_even_with_enough_left(s: Scene):
    invoice = s.saved()
    batch_id = invoice["lines"][0]["medicine_batch_id"]
    s.take_out(batch_id, "1")
    error(s.cancel(invoice), 409, "invoice_stock_used")
    assert s.batch(batch_id).quantity == D("11")


def test_cancel_provenance_case(s: Scene):
    """Invoice A adds 10, 10 go out, invoice B adds 10 to the same batch: A cannot be cancelled."""
    a = s.saved(s.line(quantity="10", free_quantity="0"))
    batch_id = a["lines"][0]["medicine_batch_id"]
    s.take_out(batch_id, "10")
    b = s.saved(s.line(quantity="10", free_quantity="0"))
    assert b["lines"][0]["medicine_batch_id"] == batch_id
    assert s.batch(batch_id).quantity == D("10")
    error(s.cancel(a), 409, "invoice_stock_used")
    assert s.batch(batch_id).quantity == D("10")
    assert s.db.get(SupplierInvoice, a["id"]).status == rules.SAVED  # type: ignore[union-attr]
    # B's own stock is untouched since it was entered: B may be cancelled.
    ok(s.cancel(b), 200)
    assert s.batch(batch_id).quantity == D("0")


def test_a_later_inward_movement_does_not_block_a_cancel(s: Scene):
    a = s.saved(s.line(quantity="10", free_quantity="0"))
    batch_id = a["lines"][0]["medicine_batch_id"]
    s.saved(s.line(quantity="5", free_quantity="0"))
    ok(s.cancel(a), 200)
    assert s.batch(batch_id).quantity == D("5")
    assert s.batch(batch_id).quantity == rules.quantity_from(s.movements(batch_id))


# --- Isolation -------------------------------------------------------------------------------------


def test_another_branch_or_organisation_answers_not_found(s: Scene, other_world):
    mine = s.saved()
    # An invoice of the second branch, entered by the administrator there.
    theirs = ok(s.save(s.body(), headers={**s.admin, BRANCH_HEADER: str(s.a2.id)}), 201)["invoice"]
    error(s.cancel(theirs), 404, "not_found")  # the pharmacist works at the first branch only
    outsider = sign_in(s.client, other_world.users["admin"].username)
    error(s.cancel(mine, headers=outsider), 404, "not_found")
    # Another organisation's supplier or medicine is not offered.
    e = error(s.save(s.body(), headers=outsider), 422, "invalid_value")
    assert e["field"] == "supplier_id"
    error(s.client.get(f"{P}/previous", params={"medicine_id": s.med.id}, headers=outsider), 404, "not_found")
