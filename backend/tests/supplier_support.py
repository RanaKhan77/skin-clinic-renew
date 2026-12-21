"""Shared support of the purchase return, supplier payment and supplier ledger tests (F-14-T3; task #89).

The scene is the supplier invoice scene of ``tests/test_purchases.py`` (same invented suppliers, items
and users) with helpers to return stock, record, allocate and cancel payments and read the ledger.
Every name, number and amount is invented (inv#8).
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.modules.masters.models.billing import GstRate
from app.modules.masters.models.lists import PaymentMode
from app.modules.masters.models.pharmacy import Medicine, State, Supplier
from app.modules.org.models import Branch, Organisation
from app.modules.pharmacy import purchases, rules, stock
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
from app.modules.pharmacy.purchase_schemas import PurchaseIn, PurchaseLineIn
from app.modules.settings.models import NumberSeries, NumberSeriesCounter
from tests import test_purchases as tp
from tests.appointments_support import ok
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session

API = tp.API
R = f"{API}/returns"
SP = f"{API}/supplier-payments"
SUP = f"{API}/suppliers"
BRANCH_HEADER = tp.BRANCH_HEADER
D = tp.D
key = tp.key


class SupplierScene(tp.Scene):
    """The invoice scene with return, payment and ledger helpers."""

    @property
    def mode(self) -> PaymentMode:
        row = self.db.scalar(
            select(PaymentMode)
            .where(PaymentMode.organisation_id == self.org, PaymentMode.is_active.is_(True))
            .order_by(PaymentMode.id)
            .limit(1)
        )
        assert row is not None
        return row

    # Returns
    def return_body(
        self, invoice: dict[str, Any], qty: str = "1", line: int = 0, **over: Any
    ) -> dict[str, Any]:
        ln = invoice["lines"][line]
        values: dict[str, Any] = {
            "invoice_line_id": ln["id"],
            "quantity": qty,
            "reason": "Invented: damaged in transit",
            "batch_version": self.batch(ln["medicine_batch_id"]).version,
        }
        values.update(over)
        return values

    def return_(self, body: dict[str, Any], headers: dict[str, str] | None = None, idem: Any = None):
        return self.client.post(R, json=body, headers={**(headers or self.pharmacist), **(idem or key())})

    def returned(self, invoice: dict[str, Any], qty: str = "1", line: int = 0, **over: Any) -> dict[str, Any]:
        return ok(self.return_(self.return_body(invoice, qty, line, **over)), 201)["return"]

    # Payments
    def pay_body(self, amount: str, *allocs: tuple[dict[str, Any], str], **over: Any) -> dict[str, Any]:
        values: dict[str, Any] = {
            "supplier_id": self.sup_in.id,
            "paid_on": self.today.isoformat(),
            "payment_mode_id": self.mode.id,
            "reference": "INV-REF-1",
            "amount": amount,
            "allocations": [{"invoice_id": inv["id"], "amount": amt} for inv, amt in allocs],
        }
        values.update(over)
        return values

    def pay(self, body: dict[str, Any], headers: dict[str, str] | None = None, idem: Any = None):
        return self.client.post(SP, json=body, headers={**(headers or self.pharmacist), **(idem or key())})

    def paid(self, amount: str, *allocs: tuple[dict[str, Any], str], **over: Any) -> dict[str, Any]:
        return ok(self.pay(self.pay_body(amount, *allocs, **over)), 201)["payment"]

    def allocate(
        self,
        payment: dict[str, Any],
        *allocs: tuple[dict[str, Any], str],
        headers: dict[str, str] | None = None,
        version: int | None = None,
    ):
        body = {
            "version": payment["version"] if version is None else version,
            "allocations": [{"invoice_id": inv["id"], "amount": amt} for inv, amt in allocs],
        }
        return self.client.post(
            f"{SP}/{payment['id']}/allocations", json=body, headers={**(headers or self.pharmacist), **key()}
        )

    def cancel_payment(
        self, payment: dict[str, Any], headers: dict[str, str] | None = None, idem: Any = None, **over: Any
    ):
        body = {"version": payment["version"], "reason": "Invented: paid twice by mistake"}
        body.update(over)
        return self.client.post(
            f"{SP}/{payment['id']}/cancel",
            json=body,
            headers={**(headers or self.pharmacist), **(idem or key())},
        )

    # Reads
    def supplier_ledger(
        self, supplier_id: int | None = None, headers: dict[str, str] | None = None, **params
    ):
        return self.client.get(
            f"{SUP}/{supplier_id or self.sup_in.id}/ledger", params=params, headers=headers or self.pharmacist
        )

    def ledger_rows(self, supplier_id: int | None = None) -> list[SupplierLedger]:
        self.db.expire_all()
        return list(
            self.db.scalars(
                select(SupplierLedger)
                .where(SupplierLedger.supplier_id == (supplier_id or self.sup_in.id))
                .order_by(SupplierLedger.id)
            )
        )

    def open_invoice(self, invoice_id: int, supplier_id: int | None = None) -> dict[str, Any]:
        body = ok(self.supplier_ledger(supplier_id))
        found = [i for i in body["open_invoices"] if i["id"] == invoice_id]
        assert found, body["open_invoices"]
        return found[0]


def make_scene(client: TestClient, db: Session, world: SyntheticWorld) -> SupplierScene:
    """The scene of ``tests/test_purchases.py``'s ``s`` fixture, built the same way."""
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
    return SupplierScene(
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
        sup_in=tp._supplier(db, org, "Invented Near Pharma", home, 30),
        sup_out=tp._supplier(db, org, "Invented Far Pharma", away, None),
        sup_nostate=tp._supplier(db, org, "Invented Stateless Pharma", None, 15),
        sup_off=tp._supplier(db, org, "Invented Closed Pharma", home, 30, active=False),
        med=tp._medicine(db, org, "INV-M01", gst12),
        zero=tp._medicine(db, org, "INV-M02", gst0),
        nogst=tp._medicine(db, org, "INV-M03", None),
        med_off=tp._medicine(db, org, "INV-M04", gst12, active=False),
        consumable=tp._medicine(db, org, "INV-M05", gst5, kind="consumable"),
    )


@dataclass
class Committed:
    actor: Actor
    line_id: int
    batch_id: int
    invoice_id: int
    supplier_id: int
    mode_id: int


@contextmanager
def committed_invoice(engine) -> Iterator[Committed]:
    """An invented organisation, clinic branch with a state, supplier, item and a saved invoice of 10
    on one batch (56.00), of which 2 went out (8 on hand), and a payment mode, committed; everything
    is removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "PR" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Return Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            state = State(organisation_id=org.id, name="Invented Race State")
            gst = GstRate(organisation_id=org.id, name="12%", percent=D("12"))
            setup.add_all([state, gst])
            setup.flush()
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic",
                state_id=state.id,
            )  # fmt: skip
            supplier = Supplier(organisation_id=org.id, name="Invented Race Pharma", state_id=state.id)
            item = Medicine(
                organisation_id=org.id, item_code=code + "M", name="Invented Race Cream", kind="medicine",
                gst_rate_id=gst.id,
            )  # fmt: skip
            mode = PaymentMode(organisation_id=org.id, name="Invented Race Mode")
            setup.add_all([branch, supplier, item, mode])
            setup.flush()
            actor = Actor(
                user_id=None, organisation_id=org.id, branch_ids=frozenset({branch.id}), all_branches=False,
                active_branch_id=branch.id, permissions=frozenset(PERMISSIONS),
            )  # fmt: skip
            setup.info["actor"] = actor
            saved = purchases.save(
                setup, actor,
                PurchaseIn(
                    supplier_id=supplier.id, invoice_number="INV-RACE-1",
                    invoice_date=date.today() - timedelta(days=1),
                    lines=[PurchaseLineIn(
                        medicine_id=item.id, batch_number="INV-RB", expiry=date.today() + timedelta(days=400),
                        quantity=D("10"), free_quantity=D("0"), rate=D("5.00"), mrp=D("9.00"),
                    )],
                ),
            )  # fmt: skip
            line = saved["invoice"]["lines"][0]
            batch = stock.lock_batches(setup, actor, [line["medicine_batch_id"]])[0]
            stock.apply_movement(setup, actor, batch, rules.SALE, D("-2"))
            setup.commit()
            yield Committed(
                actor, line["id"], line["medicine_batch_id"], saved["invoice"]["id"], supplier.id, mode.id
            )
        finally:
            setup.rollback()
            if org_id is not None:
                for model in (
                    SupplierLedger, StockMovement, PurchaseReturn, SupplierPaymentAllocation, SupplierPayment,
                    SupplierInvoiceLine, SupplierInvoice, MedicineBatch, PaymentMode, NumberSeriesCounter,
                    NumberSeries, Medicine, Supplier, GstRate, Branch, State,
                ):  # fmt: skip
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()
