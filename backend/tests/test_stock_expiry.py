"""Expiry and the sale helper (F-14-T4; task #90 AC2, AC3; PRD #86 req. 3, 7; BR-PHA-039, BR-PHA-040,
BR-PHA-068, D-17, AC-PHA-02; tech spec #86 §Architecture expiry and the sale helper).

An expired batch is never offered and never sold, with no override; a consumable is never offered; the
rule reads the branch clock and ``pharmacy.expiry_alert_days``. Invented data only (inv#8).
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.errors import Conflict
from app.modules.patients.service import branch_today
from app.modules.pharmacy import rules, stock
from app.modules.pharmacy.models import StockMovement
from tests.pharmacy_support import Scene, batch, make_scene, medicine, ok


@pytest.fixture
def scene(client, db, world) -> Scene:
    return make_scene(client, db, world)


def _offered(db, scene: Scene, item=None) -> list[str]:
    item = item or scene.item
    return [b.batch_number for b in stock.sellable_batches(db, scene.actor, scene.branch.id, item.id)]


def test_an_expired_batch_is_never_offered_and_the_rest_come_earliest_expiry_first(db, scene):
    batch(db, scene.actor, scene.item, "T4-LATE", "5", days=300)
    batch(db, scene.actor, scene.item, "T4-SOON", "5", days=20)
    batch(db, scene.actor, scene.item, "T4-DEAD", "5", days=-1)
    batch(db, scene.actor, scene.item, "T4-DEAD2", "5", days=-200)
    assert _offered(db, scene) == ["T4-SOON", "T4-LATE", "T4-B1"]


def test_a_batch_expiring_today_is_still_offered_and_yesterday_is_not(db, scene):
    today = branch_today(db, scene.actor.organisation_id, scene.branch.id)
    assert today == date.today() or abs((today - date.today()).days) <= 1
    for number, offset in (("T4-TODAY", 0), ("T4-YEST", -1)):
        row = batch(db, scene.actor, scene.item, number, "3")
        row.expiry = today + timedelta(days=offset)
    db.flush()
    offered = _offered(db, scene)
    assert "T4-TODAY" in offered and "T4-YEST" not in offered


def test_an_empty_batch_and_another_item_are_not_offered(db, scene):
    batch(db, scene.actor, scene.item, "T4-EMPTY", "0")
    other = medicine(db, scene.actor.organisation_id, "T4-M2")
    batch(db, scene.actor, other, "T4-OTHER", "9")
    assert _offered(db, scene) == ["T4-B1"]
    assert _offered(db, scene, other) == ["T4-OTHER"]


def test_a_consumable_is_never_offered(db, scene):
    batch(db, scene.actor, scene.consumable, "T4-GLOVE", "50", days=100)
    assert _offered(db, scene, scene.consumable) == []


def test_a_deactivated_batch_is_not_offered(db, scene):
    scene.batch.is_active = False
    db.flush()
    assert _offered(db, scene) == []


def test_the_helper_is_scoped_to_the_branch(db, scene):
    from tests.pharmacy_support import actor_for

    other = actor_for(scene.world, scene.other_branch)
    batch(db, other, scene.item, "T4-THEIRS", "8")
    assert _offered(db, scene) == ["T4-B1"]


def test_a_sale_from_an_expired_batch_is_refused_with_no_override(db, scene):
    old = batch(db, scene.actor, scene.item, "T4-OLD", "5", days=-5)
    locked = stock.lock_batches(db, scene.actor, [old.id])[0]
    with pytest.raises(Conflict) as caught:
        stock.apply_movement(db, scene.actor, locked, rules.SALE, Decimal("-1"))
    assert caught.value.code == "batch_expired"
    assert db.scalar(select(StockMovement.id).where(StockMovement.kind == rules.SALE)) is None
    db.refresh(old)
    assert old.quantity == Decimal("5.000")


def test_a_sale_of_a_consumable_is_refused(db, scene):
    glove = batch(db, scene.actor, scene.consumable, "T4-GLOVE", "50")
    locked = stock.lock_batches(db, scene.actor, [glove.id])[0]
    with pytest.raises(Conflict) as caught:
        stock.apply_movement(db, scene.actor, locked, rules.SALE, Decimal("-1"))
    assert caught.value.code == "item_not_for_sale"


# --- the near-expiry flag by the setting ------------------------------------------------------------


@pytest.mark.parametrize(
    ("days", "alert", "near"), [(0, 90, True), (89, 90, True), (90, 90, True), (91, 90, False)]
)
def test_near_expiry_follows_the_alert_window(days, alert, near):
    today = date(2026, 12, 20)
    assert rules.near_expiry(today + timedelta(days=days), today, alert) is near


def test_an_expired_batch_is_not_near_expiry():
    today = date(2026, 12, 20)
    assert rules.is_expired(today - timedelta(days=1), today)
    assert not rules.near_expiry(today - timedelta(days=1), today, 90)


def test_the_alert_window_is_the_organisation_setting(db, scene, set_setting):
    from app.modules.settings.service import get_setting

    org = scene.actor.organisation_id
    assert int(get_setting("pharmacy.expiry_alert_days", organisation_id=org, db=db)) == 90
    set_setting("pharmacy.expiry_alert_days", 30, organisation_id=org)
    assert int(get_setting("pharmacy.expiry_alert_days", organisation_id=org, db=db)) == 30


# --- an expired batch is cleared through an adjustment ------------------------------------------------


def test_an_expired_batch_stays_listed_until_an_adjustment_clears_it(db, scene):
    old = batch(db, scene.actor, scene.item, "T4-OLD", "4", days=-10)
    today = branch_today(db, scene.actor.organisation_id, scene.branch.id)
    assert old.quantity == Decimal("4.000") and rules.is_expired(old.expiry, today)
    cleared = scene.adjust(
        batch_id=old.id, direction="out", quantity="4", reason_id=scene.remove.id, version=old.version
    )
    ok(cleared, 201)
    db.refresh(old)
    assert old.quantity == Decimal("0.000")


def test_an_expired_batch_accepts_a_purchase_return_movement(db, scene):
    """Task #90 AC3: an expired batch is returnable to its supplier (the movement the return writes)."""
    from datetime import date as _date

    from app.modules.masters.models.pharmacy import Supplier
    from app.modules.pharmacy.models import PurchaseReturn, SupplierInvoice, SupplierInvoiceLine

    org, branch = scene.actor.organisation_id, scene.branch.id
    old = batch(db, scene.actor, scene.item, "T4-RET", "8", days=-20)
    supplier = Supplier(organisation_id=org, name="Invented Supplies Ltd")
    db.add(supplier)
    db.flush()
    zero = Decimal("0.00")
    invoice = SupplierInvoice(
        organisation_id=org, branch_id=branch, entry_number="T4/PE/1", supplier_id=supplier.id,
        invoice_number="T4-INV-1", invoice_date=_date.today() - timedelta(days=60), gross_total=zero,
        discount_total=zero, taxable_total=zero, cgst_total=zero, sgst_total=zero, igst_total=zero,
        round_off=zero, grand_total=zero, status="saved",
    )  # fmt: skip
    db.add(invoice)
    db.flush()
    line = SupplierInvoiceLine(
        organisation_id=org, branch_id=branch, supplier_invoice_id=invoice.id, line_no=1,
        medicine_id=scene.item.id, medicine_batch_id=old.id, item_name=scene.item.name,
        quantity=Decimal("8"), free_quantity=zero, rate=Decimal("10.00"), mrp=Decimal("15.00"),
        discount_pct=zero, discount_amount=zero, taxable=zero, gst_pct=zero, cgst=zero, sgst=zero,
        igst=zero, amount=zero,
    )  # fmt: skip
    db.add(line)
    db.flush()
    ret = PurchaseReturn(
        organisation_id=org, branch_id=branch, return_number="T4/PR/1", supplier_id=supplier.id,
        supplier_invoice_id=invoice.id, supplier_invoice_line_id=line.id, medicine_batch_id=old.id,
        quantity=Decimal("3"), rate=Decimal("10.00"), taxable=zero, cgst=zero, sgst=zero, igst=zero,
        round_off=zero, total=zero, reason="Invented: past its date", returned_on=_date.today(),
    )  # fmt: skip
    db.add(ret)
    db.flush()
    locked = stock.lock_batches(db, scene.actor, [old.id])[0]
    movement = stock.apply_movement(
        db, scene.actor, locked, rules.PURCHASE_RETURN, Decimal("-3"), source={"purchase_return_id": ret.id}
    )
    assert (movement.kind, movement.quantity, movement.quantity_after) == (
        rules.PURCHASE_RETURN, Decimal("-3.000"), Decimal("5.000"),
    )  # fmt: skip
    assert locked.quantity == Decimal("5.000")
