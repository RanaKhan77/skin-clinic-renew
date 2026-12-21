"""The one writer of stock (F-14-T1; PRD #86 req. 1, 3, 11, 12; REQ-PHA-008, VR-042, BR-PHA-039 to
BR-PHA-041, D-17, AC-PHA-02; tech spec #86 §Architecture ``pharmacy/stock.py``, §Contracts, §Testing T1).

AC1 the migration (eleven tables, keys, checks, indexes, round trip); AC2 never negative
(``apply_movement`` refuses below zero, also under two simultaneous removals on one batch; the check
constraint refuses a direct negative update; the quantity equals the movement sum, historical rows
excluded); AC3 D-17 (a sale from an expired batch or of a consumable refused with no override;
``find_or_create_batch`` under two sessions makes one batch); AC4 the five permission codes with their
defaults and isolation (another organisation's or branch's batch answers not found).

The race tests need real concurrent transactions: their data is committed to the test database (audit
off) and deleted again at the end. All names, numbers and batches are invented.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import delete, inspect, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFound
from app.core.permissions import DEFAULT_ROLES, MODULE_TITLES, PERMISSIONS
from app.core.request_context import Actor
from app.main import create_app
from app.models.registry import Base
from app.modules.masters.models.pharmacy import Medicine, StockAdjustmentReason
from app.modules.org.models import Branch, Organisation
from app.modules.patients.service import branch_today
from app.modules.pharmacy import rules, stock
from app.modules.pharmacy.models import MedicineBatch, StockAdjustment, StockMovement
from tests.conftest import BACKEND, TEST_URI
from tests.journeys_support import own_session, race

PHARMACY_CODES = {
    "pharmacy.view": {"admin", "manager", "pharmacist"},
    "pharmacy.purchases.manage": {"admin", "pharmacist"},
    "pharmacy.purchases.cancel": {"admin", "pharmacist"},
    "pharmacy.stock.adjust": {"admin", "pharmacist"},
    "pharmacy.suppliers.pay": {"admin", "pharmacist"},
}
F14_TABLES = {
    "stock_adjustment_reason",
    "medicine_batch",
    "stock_movement",
    "stock_adjustment",
    "stock_snapshot",
    "supplier_invoice",
    "supplier_invoice_line",
    "purchase_return",
    "supplier_payment",
    "supplier_payment_allocation",
    "supplier_ledger",
}


# --- Helpers ---------------------------------------------------------------------------------------


def _actor(org_id: int, branch: Branch, user_id: int | None = None) -> Actor:
    return Actor(
        user_id=user_id,
        organisation_id=org_id,
        branch_ids=frozenset({branch.id}),
        all_branches=False,
        active_branch_id=branch.id,
        permissions=frozenset(PERMISSIONS),
    )


def _medicine(db: Session, org_id: int, code: str, *, kind: str = "medicine") -> Medicine:
    item = Medicine(organisation_id=org_id, item_code=code, name=f"Invented Cream {code}", kind=kind)
    db.add(item)
    db.flush()
    return item


def _batch(
    db: Session, actor: Actor, item: Medicine, number: str = "INV-B1", *, expiry: date | None = None
) -> MedicineBatch:
    assert actor.active_branch_id is not None
    return stock.find_or_create_batch(
        db, actor, branch_id=actor.active_branch_id, medicine_id=item.id, batch_number=number,
        expiry=expiry or date.today() + timedelta(days=400), purchase_rate=Decimal("12.50"),
        mrp=Decimal("20.00"),
    )  # fmt: skip


def _opening(db: Session, actor: Actor, batch: MedicineBatch, qty: str) -> StockMovement:
    """Raise a batch's stock (an ``opening`` movement needs no source row)."""
    locked = stock.lock_batches(db, actor, [batch.id])[0]
    return stock.apply_movement(db, actor, locked, rules.OPENING, Decimal(qty))


def _sale(db: Session, actor: Actor, batch: MedicineBatch, qty: str) -> StockMovement:
    locked = stock.lock_batches(db, actor, [batch.id])[0]
    return stock.apply_movement(db, actor, locked, rules.SALE, -Decimal(qty))


def _adjust(db: Session, actor: Actor, batch: MedicineBatch, qty: str) -> StockMovement:
    reason = db.scalar(
        select(StockAdjustmentReason).where(StockAdjustmentReason.organisation_id == actor.organisation_id)
    )
    if reason is None:
        reason = StockAdjustmentReason(organisation_id=actor.organisation_id, name="Invented count fix")
        db.add(reason)
        db.flush()
    locked = stock.lock_batches(db, actor, [batch.id])[0]
    row = StockAdjustment(
        organisation_id=actor.organisation_id, branch_id=locked.branch_id, medicine_batch_id=locked.id,
        reason_id=reason.id, quantity=Decimal(qty),
    )  # fmt: skip
    db.add(row)
    db.flush()
    return stock.apply_movement(
        db, actor, locked, rules.ADJUSTMENT, Decimal(qty), source={"stock_adjustment_id": row.id}
    )


def _movements(db: Session, batch_id: int) -> list[StockMovement]:
    return list(
        db.scalars(
            select(StockMovement)
            .where(StockMovement.medicine_batch_id == batch_id)
            .order_by(StockMovement.id)
        )
    )


@dataclass
class Scene:
    actor: Actor
    item: Medicine
    org_id: int
    branch: Branch
    other_branch: Branch


@pytest.fixture
def scene(db, world) -> Scene:
    org_id = world.organisation.id
    branch, other = world.branches[0], world.branches[1]
    actor = _actor(org_id, branch, world.users["admin"].id)
    db.info["actor"] = actor
    return Scene(actor, _medicine(db, org_id, "INV-M1"), org_id, branch, other)


# --- AC1: the migration ----------------------------------------------------------------------------


def test_the_models_declare_the_eleven_tables_with_shared_columns_and_legacy_trace():
    tables = Base.metadata.tables
    assert set(tables) >= F14_TABLES
    for name in F14_TABLES:
        columns = set(tables[name].c.keys())
        assert {"id", "organisation_id", "version", "legacy_source", "legacy_table", "legacy_id"} <= columns
        if name != "stock_adjustment_reason":
            assert "branch_id" in columns, name
        for fk in tables[name].foreign_keys:
            assert fk.ondelete == "RESTRICT", (name, fk.parent.name)


def test_every_f14_column_names_its_source_or_is_marked_added():
    shared = {
        "id", "created_at", "created_by", "updated_at", "updated_by", "is_active", "version",
        "organisation_id", "legacy_source", "legacy_table", "legacy_id",
        "code", "name", "sort_order", "system_code",
    }  # fmt: skip
    missing = [
        f"{name}.{c.name}"
        for name in F14_TABLES
        for c in Base.metadata.tables[name].c
        if c.name not in shared and not c.info.get("source")
    ]
    assert missing == []


def test_the_migration_creates_the_tables_with_their_keys_checks_and_indexes(engine):
    insp = inspect(engine)
    assert F14_TABLES <= set(insp.get_table_names())
    checks = {c["name"] for c in insp.get_check_constraints("medicine_batch")}
    assert "ck_medicine_batch_quantity_not_negative" in checks
    movement_checks = {c["name"] for c in insp.get_check_constraints("stock_movement")}
    assert {
        "ck_stock_movement_kind",
        "ck_stock_movement_quantity_not_zero",
        "ck_stock_movement_source_of_kind",
        "ck_stock_movement_historical_is_legacy",
    } <= movement_checks
    batch_indexes = {i["name"]: i for i in insp.get_indexes("medicine_batch")}
    assert batch_indexes["uq_medicine_batch"]["unique"]
    invoice_indexes = {i["name"]: i for i in insp.get_indexes("supplier_invoice")}
    assert invoice_indexes["uq_supplier_invoice_number"]["unique"]
    assert "ck_supplier_ledger_one_side" in {c["name"] for c in insp.get_check_constraints("supplier_ledger")}


def test_the_migration_round_trips(engine):
    from alembic.config import Config

    from alembic import command
    from app.core.db import _normalise

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.attributes["database_uri"] = _normalise(TEST_URI)
    try:
        command.downgrade(cfg, "17952f8a08c1")
        down = set(inspect(engine).get_table_names())
    finally:
        command.upgrade(cfg, "head")
    assert not down & F14_TABLES
    assert "medicine" in down and "assessment" in down
    assert F14_TABLES <= set(inspect(engine).get_table_names())


# --- AC2: never negative ---------------------------------------------------------------------------


def test_a_movement_moves_the_batch_and_records_who_when_and_the_quantity_after(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    version = batch.version
    move = _opening(db, scene.actor, batch, "10")
    assert batch.quantity == Decimal("10")
    assert batch.version == version + 1
    assert move.quantity == Decimal("10") and move.quantity_after == Decimal("10")
    assert move.kind == "opening" and move.historical is False
    assert move.created_by == scene.actor.user_id and move.moved_at is not None
    assert move.branch_id == scene.branch.id and move.organisation_id == scene.org_id
    assert batch.first_received_on == branch_today(db, scene.org_id, scene.branch.id)


def test_a_removal_beyond_the_stock_on_hand_is_refused_and_changes_nothing(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    _opening(db, scene.actor, batch, "4")
    with pytest.raises(AppError) as refused:
        _sale(db, scene.actor, batch, "4.001")
    assert refused.value.code == "stock_insufficient" and refused.value.status_code == 409
    db.refresh(batch)
    assert batch.quantity == Decimal("4")
    assert [m.kind for m in _movements(db, batch.id)] == ["opening"]


def test_an_adjustment_out_beyond_the_stock_is_refused(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    _adjust(db, scene.actor, batch, "3")
    with pytest.raises(AppError) as refused:
        _adjust(db, scene.actor, batch, "-5")
    assert refused.value.code == "stock_insufficient"
    db.refresh(batch)
    assert batch.quantity == Decimal("3")


def test_a_removal_to_exactly_zero_is_allowed(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    _opening(db, scene.actor, batch, "2.5")
    move = _sale(db, scene.actor, batch, "2.5")
    assert batch.quantity == Decimal("0") and move.quantity_after == Decimal("0")


def test_the_check_constraint_refuses_a_direct_negative_update(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    with pytest.raises(IntegrityError) as refused, db.begin_nested():
        db.execute(update(MedicineBatch).where(MedicineBatch.id == batch.id).values(quantity=Decimal("-1")))
    assert "ck_medicine_batch_quantity_not_negative" in str(refused.value.orig)


def test_apply_movement_needs_the_batch_locked_in_the_transaction(db, scene):
    item = _medicine(db, scene.org_id, "INV-M9")
    unlocked = stock.find_or_create_batch(
        db, scene.actor, branch_id=scene.branch.id, medicine_id=item.id, batch_number="INV-B9",
        expiry=date.today() + timedelta(days=90), purchase_rate=Decimal("1"), mrp=Decimal("2"), lock=False,
    )  # fmt: skip
    with pytest.raises(RuntimeError):
        stock.apply_movement(db, scene.actor, unlocked, rules.OPENING, Decimal("1"))
    assert unlocked.quantity == Decimal("0")


def test_a_movement_must_carry_its_kinds_sign_and_source(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    with pytest.raises(ValueError):
        stock.apply_movement(db, scene.actor, batch, rules.OPENING, Decimal("-1"))
    with pytest.raises(ValueError):
        stock.apply_movement(db, scene.actor, batch, rules.OPENING, Decimal("0"))
    with pytest.raises(ValueError):  # an adjustment names its adjustment row
        stock.apply_movement(db, scene.actor, batch, rules.ADJUSTMENT, Decimal("1"))
    with pytest.raises(ValueError):  # a sale names no F-14 source
        stock.apply_movement(
            db, scene.actor, batch, rules.SALE, Decimal("-1"), source={"purchase_return_id": 1}
        )
    assert batch.quantity == Decimal("0") and _movements(db, batch.id) == []


def test_the_quantity_equals_the_sum_of_its_movements_and_historical_rows_are_excluded(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    _opening(db, scene.actor, batch, "12")
    _sale(db, scene.actor, batch, "2")
    _adjust(db, scene.actor, batch, "-3.5")
    _adjust(db, scene.actor, batch, "1.25")
    # F-22's migrated edit history: kept beside the batch, never part of today's quantity.
    db.add(
        StockMovement(
            organisation_id=scene.org_id, branch_id=scene.branch.id, medicine_batch_id=batch.id,
            kind=rules.ADJUSTMENT, quantity=Decimal("40"), quantity_after=Decimal("52"),
            moved_at=batch.created_at, historical=True, legacy_source="invented",
            legacy_table="Tbl_EditStockHistory", legacy_id="INV-H1",
        )
    )  # fmt: skip
    db.flush()
    db.refresh(batch)
    moves = _movements(db, batch.id)
    assert len(moves) == 5
    assert batch.quantity == Decimal("7.75") == rules.quantity_from(moves)
    assert [m.quantity_after for m in moves if not m.historical] == [
        Decimal("12"), Decimal("10"), Decimal("6.5"), Decimal("7.75"),
    ]  # fmt: skip


def test_a_historical_movement_needs_a_legacy_id(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    with pytest.raises(IntegrityError) as refused, db.begin_nested():
        db.add(
            StockMovement(
                organisation_id=scene.org_id, branch_id=scene.branch.id, medicine_batch_id=batch.id,
                kind=rules.ADJUSTMENT, quantity=Decimal("1"), quantity_after=Decimal("1"),
                moved_at=batch.created_at, historical=True,
            )
        )  # fmt: skip
        db.flush()
    assert "ck_stock_movement_historical_is_legacy" in str(refused.value.orig)


def test_a_movement_without_the_source_of_its_kind_is_refused_by_the_database(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    with pytest.raises(IntegrityError) as refused, db.begin_nested():
        db.add(
            StockMovement(
                organisation_id=scene.org_id, branch_id=scene.branch.id, medicine_batch_id=batch.id,
                kind=rules.ADJUSTMENT, quantity=Decimal("1"), quantity_after=Decimal("1"),
                moved_at=batch.created_at,
            )
        )  # fmt: skip
        db.flush()
    assert "ck_stock_movement_source_of_kind" in str(refused.value.orig)


# --- AC3: D-17, no sale from an expired batch or of a consumable -----------------------------------


def test_a_sale_from_an_expired_batch_is_refused_with_no_override(db, scene):
    today = branch_today(db, scene.org_id, scene.branch.id)
    batch = _batch(db, scene.actor, scene.item, "INV-OLD", expiry=today - timedelta(days=1))
    _opening(db, scene.actor, batch, "5")
    with pytest.raises(AppError) as refused:
        _sale(db, scene.actor, batch, "1")
    assert refused.value.code == "batch_expired" and refused.value.status_code == 409
    db.refresh(batch)
    assert batch.quantity == Decimal("5")
    # Still adjustable: an expired batch is cleared by an adjustment (D-37).
    _adjust(db, scene.actor, batch, "-5")
    assert batch.quantity == Decimal("0")


def test_a_sale_from_a_batch_expiring_today_is_allowed(db, scene):
    today = branch_today(db, scene.org_id, scene.branch.id)
    batch = _batch(db, scene.actor, scene.item, "INV-TODAY", expiry=today)
    _opening(db, scene.actor, batch, "5")
    assert _sale(db, scene.actor, batch, "1").quantity_after == Decimal("4")


def test_a_sale_of_a_consumable_is_refused_with_no_override(db, scene):
    gloves = _medicine(db, scene.org_id, "INV-C1", kind="consumable")
    batch = _batch(db, scene.actor, gloves, "INV-G1")
    _opening(db, scene.actor, batch, "100")
    with pytest.raises(AppError) as refused:
        _sale(db, scene.actor, batch, "1")
    assert refused.value.code == "item_not_for_sale"
    db.refresh(batch)
    assert batch.quantity == Decimal("100")
    _adjust(db, scene.actor, batch, "-10")  # used up through an adjustment (PRD req. 7)
    assert batch.quantity == Decimal("90")


def test_find_or_create_batch_tops_up_the_same_number_in_any_case_and_expiry(db, scene):
    expiry = date.today() + timedelta(days=300)
    first = _batch(db, scene.actor, scene.item, "inv-ab12", expiry=expiry)
    again = _batch(db, scene.actor, scene.item, " INV-AB12 ", expiry=expiry)
    other_expiry = _batch(db, scene.actor, scene.item, "INV-AB12", expiry=expiry + timedelta(days=1))
    other_number = _batch(db, scene.actor, scene.item, "INV-AB13", expiry=expiry)
    assert again.id == first.id
    assert len({first.id, other_expiry.id, other_number.id}) == 3
    assert first.batch_number == "inv-ab12" and first.quantity == Decimal("0")
    assert first.purchase_rate == Decimal("12.50") and first.mrp == Decimal("20.00")


def test_sellable_batches_are_in_stock_not_expired_for_sale_earliest_expiry_first(db, scene):
    today = branch_today(db, scene.org_id, scene.branch.id)
    late = _batch(db, scene.actor, scene.item, "INV-LATE", expiry=today + timedelta(days=300))
    soon = _batch(db, scene.actor, scene.item, "INV-SOON", expiry=today + timedelta(days=20))
    expiring_today = _batch(db, scene.actor, scene.item, "INV-TDY", expiry=today)
    expired = _batch(db, scene.actor, scene.item, "INV-EXP", expiry=today - timedelta(days=1))
    empty = _batch(db, scene.actor, scene.item, "INV-EMPTY", expiry=today + timedelta(days=5))
    for b in (late, soon, expiring_today, expired):
        _opening(db, scene.actor, b, "3")
    assert empty.quantity == 0
    offered = stock.sellable_batches(db, scene.actor, scene.branch.id, scene.item.id)
    assert [b.id for b in offered] == [expiring_today.id, soon.id, late.id]
    gloves = _medicine(db, scene.org_id, "INV-C2", kind="consumable")
    _opening(db, scene.actor, _batch(db, scene.actor, gloves, "INV-G2"), "50")
    assert stock.sellable_batches(db, scene.actor, scene.branch.id, gloves.id) == []


# --- AC4: isolation and permissions ----------------------------------------------------------------


def test_another_branchs_or_organisations_batch_answers_not_found(db, scene, other_world):
    mine = _batch(db, scene.actor, scene.item)
    other_branch_actor = _actor(scene.org_id, scene.other_branch)
    with pytest.raises(NotFound):
        stock.lock_batches(db, other_branch_actor, [mine.id])
    foreign = _actor(other_world.organisation.id, other_world.branches[0])
    with pytest.raises(NotFound):
        stock.lock_batches(db, foreign, [mine.id])
    with pytest.raises(NotFound):  # another organisation's item
        stock.find_or_create_batch(
            db, foreign, branch_id=other_world.branches[0].id, medicine_id=scene.item.id,
            batch_number="INV-X", expiry=date.today() + timedelta(days=30), purchase_rate=Decimal("1"),
            mrp=Decimal("1"),
        )  # fmt: skip
    with pytest.raises(NotFound):  # a branch the actor does not hold
        stock.find_or_create_batch(
            db, scene.actor, branch_id=scene.other_branch.id, medicine_id=scene.item.id,
            batch_number="INV-X", expiry=date.today() + timedelta(days=30), purchase_rate=Decimal("1"),
            mrp=Decimal("1"),
        )  # fmt: skip
    _opening(db, scene.actor, mine, "5")
    assert stock.sellable_batches(db, other_branch_actor, scene.branch.id, scene.item.id) == []
    assert stock.sellable_batches(db, foreign, scene.branch.id, scene.item.id) == []


def test_the_five_pharmacy_codes_are_declared_with_their_defaults_and_module_title():
    for code, roles in PHARMACY_CODES.items():
        assert PERMISSIONS[code][0] == "pharmacy", code
        assert set(DEFAULT_ROLES[code]) == roles, code
        assert "reception" not in DEFAULT_ROLES[code]
    assert MODULE_TITLES["pharmacy"] == "Pharmacy and stock"
    assert {c for c in PERMISSIONS if c.startswith("pharmacy.")} == set(PHARMACY_CODES)


def test_every_pharmacy_route_uses_a_pharmacy_code_and_none_deletes():
    from app.core.permissions import ACCESS_ATTR

    for ctx in iter_route_contexts(create_app().routes):
        route = ctx.original_route
        if not isinstance(route, APIRoute) or not ctx.path.startswith("/api/v1/pharmacy"):
            continue
        assert "DELETE" not in route.methods, ctx.path
        rules_found = [getattr(d.call, ACCESS_ATTR, None) for d in route.dependant.dependencies]
        codes = [r[1] for r in rules_found if r and r[0] == "permission"]
        assert len(codes) == 1 and codes[0] in PHARMACY_CODES, ctx.path


# --- AC2 / AC3 under two real sessions -------------------------------------------------------------


@dataclass
class Committed:
    actor: Actor
    item_id: int
    batch_id: int


@contextmanager
def _committed_batch(engine, quantity: str) -> Iterator[Committed]:
    """An invented organisation, clinic branch, item and a batch holding ``quantity``, committed;
    everything is removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "ST" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Stock Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic"
            )
            setup.add(branch)
            setup.flush()
            actor = _actor(org.id, branch)
            setup.info["actor"] = actor
            item = _medicine(setup, org.id, code + "M")
            batch = _batch(setup, actor, item, "INV-RACE")
            if Decimal(quantity):
                stock.apply_movement(setup, actor, batch, rules.OPENING, Decimal(quantity))
            setup.commit()
            yield Committed(actor, item.id, batch.id)
        finally:
            setup.rollback()
            if org_id is not None:
                for model in (StockMovement, StockAdjustment, MedicineBatch, Medicine, Branch):
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def test_two_simultaneous_removals_on_one_batch_give_one_success_and_one_stock_insufficient(engine):
    with _committed_batch(engine, "8") as c:

        def take_five(session: Session) -> Decimal:
            batch = stock.lock_batches(session, c.actor, [c.batch_id])[0]
            return stock.apply_movement(session, c.actor, batch, rules.SALE, Decimal("-5")).quantity_after

        first, second, waited, _ = race(engine, c, take_five, take_five)
        assert first == "ok"
        assert waited, "the second removal did not wait for the first one's row lock"
        assert second == "stock_insufficient"
        with own_session(engine) as check:
            batch = check.get(MedicineBatch, c.batch_id)
            assert batch is not None and batch.quantity == Decimal("3")
            moves = _movements(check, c.batch_id)
            assert [m.quantity for m in moves] == [Decimal("8"), Decimal("-5")]
            assert rules.quantity_from(moves) == batch.quantity


def test_find_or_create_batch_under_two_sessions_makes_one_batch(engine):
    with _committed_batch(engine, "0") as c:
        assert c.actor.active_branch_id is not None
        made: list[int] = []

        def find_or_create(session: Session) -> int:
            batch = stock.find_or_create_batch(
                session, c.actor, branch_id=c.actor.active_branch_id or 0, medicine_id=c.item_id,
                batch_number="inv-twin", expiry=date.today() + timedelta(days=200),
                purchase_rate=Decimal("3"), mrp=Decimal("5"),
            )  # fmt: skip
            made.append(batch.id)
            return batch.id

        first, second, waited, second_id = race(engine, c, find_or_create, find_or_create)
        assert (first, second) == ("ok", "ok")
        assert waited, "the second creation did not wait on the first one's unique row"
        assert second_id == made[0]
        with own_session(engine) as check:
            twins = check.scalars(
                select(MedicineBatch.id).where(
                    MedicineBatch.medicine_id == c.item_id, MedicineBatch.batch_number.ilike("inv-twin")
                )
            ).all()
            assert list(twins) == [made[0]]


# --- Review 7889375878 F1: quantities exact to the Quantity scale -----------------------------------


@pytest.mark.parametrize("qty", ["-0.0005", "0.0005", "1.0001", "-0.0004"])
def test_a_quantity_finer_than_the_quantity_scale_is_refused_and_changes_nothing(db, scene, qty):
    batch = _batch(db, scene.actor, scene.item)
    _opening(db, scene.actor, batch, "1")
    locked = stock.lock_batches(db, scene.actor, [batch.id])[0]
    kind = rules.SALE if Decimal(qty) < 0 else rules.OPENING
    with pytest.raises(ValueError):
        stock.apply_movement(db, scene.actor, locked, kind, Decimal(qty))
    db.refresh(batch)
    moves = _movements(db, batch.id)
    assert batch.quantity == Decimal("1") and [m.quantity for m in moves] == [Decimal("1")]


def test_a_quantity_with_three_decimals_moves_and_keeps_the_sum_equal(db, scene):
    batch = _batch(db, scene.actor, scene.item)
    _opening(db, scene.actor, batch, "1")
    _sale(db, scene.actor, batch, "0.125")
    db.refresh(batch)
    moves = _movements(db, batch.id)
    assert batch.quantity == Decimal("0.875") == rules.quantity_from(moves)
