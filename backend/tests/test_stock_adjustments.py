"""Stock adjustments with a reason (F-14-T4; task #90 AC1, AC3; PRD #86 req. 4, 7, 11, 12;
REQ-PHA-008, BR-PHA-041; tech spec #86 §Architecture stock adjustment, §Contracts routes; inv#2, inv#3,
inv#5, inv#6, inv#11).

End to end through ``/api/v1/pharmacy/adjustments``. All names and numbers are invented (inv#8).
"""

from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.modules.audit.models import AuditLog
from app.modules.pharmacy import rules
from app.modules.pharmacy.models import StockAdjustment, StockMovement
from tests.conftest import PASSWORD, sign_in
from tests.pharmacy_support import ADJUSTMENTS, Scene, error, key, make_scene, medicine, ok, role_user


@pytest.fixture
def scene(client, db, world) -> Scene:
    return make_scene(client, db, world)


def _movements(db, batch_id):
    return list(
        db.scalars(
            select(StockMovement)
            .where(StockMovement.medicine_batch_id == batch_id)
            .order_by(StockMovement.id)
        )
    )


def _counts(db) -> tuple[int, int]:
    return (
        int(db.scalar(select(func.count()).select_from(StockAdjustment)) or 0),
        int(db.scalar(select(func.count()).select_from(StockMovement)) or 0),
    )


# --- AC1: in and out with a reason -------------------------------------------------------------------


def test_an_adjustment_out_lowers_the_batch_and_records_its_movement(db, scene):
    body = ok(scene.adjust(direction="out", quantity="3", note="Two tubes cracked, one leaked"), 201)
    assert Decimal(body["quantity"]) == Decimal("-3")
    assert Decimal(body["quantity_after"]) == Decimal("7")
    assert (body["batch_id"], body["reason_id"]) == (scene.batch.id, scene.back.id)
    row = scene.reload()
    assert (row.quantity, row.version) == (Decimal("7.000"), scene.batch.version)
    last = _movements(db, row.id)[-1]
    assert (last.kind, last.quantity, last.quantity_after) == (
        rules.ADJUSTMENT, Decimal("-3.000"), Decimal("7.000"),
    )  # fmt: skip
    adj = db.get(StockAdjustment, body["id"])
    assert adj is not None
    assert (adj.medicine_batch_id, adj.reason_id, adj.quantity) == (row.id, scene.back.id, Decimal("-3.000"))
    assert last.stock_adjustment_id == adj.id
    assert last.created_by == scene.world.users["admin"].id


def test_an_adjustment_in_raises_the_batch(db, scene):
    body = ok(scene.adjust(direction="in", quantity="4.5", reason_id=scene.add.id), 201)
    assert Decimal(body["quantity"]) == Decimal("4.5")
    assert scene.reload().quantity == Decimal("14.500")
    assert Decimal(body["quantity_after"]) == Decimal("14.5")


def test_the_note_is_kept_and_is_optional(db, scene):
    first = ok(scene.adjust(note="Shelf count, second floor"), 201)
    assert db.get(StockAdjustment, first["id"]).note == "Shelf count, second floor"
    scene.db.refresh(scene.batch)
    second = ok(scene.adjust(version=scene.batch.version), 201)
    assert db.get(StockAdjustment, second["id"]).note is None


def test_the_batch_quantity_equals_the_sum_of_its_movements_after_adjustments(db, scene):
    ok(scene.adjust(direction="out", quantity="2"), 201)
    ok(scene.adjust(direction="in", quantity="5", version=scene.reload().version), 201)
    ok(scene.adjust(direction="out", quantity="1.25", version=scene.reload().version), 201)
    row = scene.reload()
    assert row.quantity == rules.quantity_from(_movements(db, row.id)) == Decimal("11.75")


@pytest.mark.parametrize("quantity", ["0", "-1", "abc", "1.0005"])
def test_a_quantity_that_is_not_a_positive_amount_is_refused(db, scene, quantity):
    before = _counts(db)
    r = scene.adjust(quantity=quantity)
    assert r.status_code == 422, r.text
    assert _counts(db) == before
    assert scene.reload().quantity == Decimal("10.000")


def test_an_unknown_direction_is_refused(db, scene):
    before = _counts(db)
    assert scene.adjust(direction="sideways").status_code == 422
    assert _counts(db) == before


def test_extra_fields_are_refused(db, scene):
    assert scene.adjust(quantity_after="99").status_code == 422
    assert scene.reload().quantity == Decimal("10.000")


# --- AC1: the reason and its direction ---------------------------------------------------------------


def test_a_direction_the_reason_does_not_allow_is_refused(db, scene):
    before = _counts(db)
    error(scene.adjust(direction="out", reason_id=scene.add.id), 422, "reason_direction")
    error(scene.adjust(direction="in", reason_id=scene.remove.id), 422, "reason_direction")
    assert _counts(db) == before
    assert scene.reload().quantity == Decimal("10.000")


def test_a_reason_for_both_directions_allows_each(db, scene):
    ok(scene.adjust(direction="in", quantity="1"), 201)
    ok(scene.adjust(direction="out", quantity="1", version=scene.reload().version), 201)


def test_an_inactive_reason_is_refused(db, scene):
    scene.back.is_active = False
    db.flush()
    before = _counts(db)
    body = error(scene.adjust(), 422, "invalid_value")
    assert body["field"] == "reason_id"
    assert _counts(db) == before


def test_another_organisations_reason_answers_not_found(db, scene, other_world):
    from tests.pharmacy_support import reason

    foreign = reason(db, other_world.organisation.id, "Invented foreign reason")
    before = _counts(db)
    error(scene.adjust(reason_id=foreign.id), 404, "not_found")
    assert _counts(db) == before


# --- AC1: never below zero, stale versions ------------------------------------------------------------


def test_a_removal_beyond_on_hand_is_refused_and_changes_nothing(db, scene):
    before = _counts(db)
    body = error(scene.adjust(direction="out", quantity="10.001"), 409, "stock_insufficient")
    assert body["details"] == {"available": "10.000"}
    assert _counts(db) == before
    row = scene.reload()
    assert row.quantity == Decimal("10.000")


def test_the_whole_quantity_may_be_removed_but_not_one_more(db, scene):
    ok(scene.adjust(direction="out", quantity="10"), 201)
    assert scene.reload().quantity == Decimal("0.000")
    error(
        scene.adjust(direction="out", quantity="0.001", version=scene.reload().version),
        409,
        "stock_insufficient",
    )


def test_a_stale_batch_version_answers_409_and_changes_nothing(db, scene):
    seen = scene.batch.version
    ok(scene.adjust(direction="out", quantity="1", version=seen), 201)
    before = _counts(db)
    error(scene.adjust(direction="out", quantity="1", version=seen), 409, "stale_record")
    assert _counts(db) == before
    assert scene.reload().quantity == Decimal("9.000")


def test_the_version_is_required(db, scene):
    body = {"batch_id": scene.batch.id, "direction": "out", "quantity": "1", "reason_id": scene.back.id}
    r = scene.client.post(ADJUSTMENTS, json=body, headers={**scene.admin, **key()})
    assert r.status_code == 422, r.text


# --- AC3: consumables, expired batches ---------------------------------------------------------------


def test_a_consumable_is_used_up_through_an_adjustment(db, scene):
    from tests.pharmacy_support import batch

    glove = batch(db, scene.actor, scene.consumable, "T4-G1", "20")
    used = scene.remove
    ok(
        scene.adjust(
            batch_id=glove.id, direction="out", quantity="20", reason_id=used.id, version=glove.version
        ),
        201,
    )
    db.refresh(glove)
    assert glove.quantity == Decimal("0.000")


def test_an_expired_batch_is_still_adjustable_out_and_in(db, scene):
    from tests.pharmacy_support import batch

    old = batch(db, scene.actor, scene.item, "T4-OLD", "6", days=-30)
    ok(scene.adjust(batch_id=old.id, direction="out", quantity="6", version=old.version), 201)
    db.refresh(old)
    assert old.quantity == Decimal("0.000")
    ok(scene.adjust(batch_id=old.id, direction="in", quantity="1", version=old.version), 201)


# --- AC3: audit and the activity type ----------------------------------------------------------------


def test_the_adjustment_is_audited_and_listed_as_stock_edited(db, scene):
    body = ok(scene.adjust(direction="out", quantity="1"), 201)
    rows = db.scalars(
        select(AuditLog).where(
            AuditLog.table_name == "stock_adjustment", AuditLog.record_id == str(body["id"])
        )
    ).all()
    assert [r.action for r in rows] == ["insert"]
    assert rows[0].user_id == scene.world.users["admin"].id
    assert db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.table_name == "medicine_batch", AuditLog.record_id == str(scene.batch.id))
    )  # the batch quantity change is audited too
    r = scene.client.get(
        "/api/v1/admin/activity", headers=scene.admin, params={"type": "stock_edited", "page_size": 50}
    )
    assert r.status_code == 200, r.text
    assert {row["record_id"] for row in r.json()["items"]} >= {str(body["id"])}
    assert {row["table_name"] for row in r.json()["items"]} == {"stock_adjustment"}


# --- idempotency ---------------------------------------------------------------------------------------


def test_one_idempotency_key_makes_one_adjustment(db, scene):
    headers = {**scene.admin, **key()}
    body = {
        "batch_id": scene.batch.id, "direction": "out", "quantity": "2", "reason_id": scene.back.id,
        "version": scene.batch.version,
    }  # fmt: skip
    first = scene.client.post(ADJUSTMENTS, json=body, headers=headers)
    second = scene.client.post(ADJUSTMENTS, json=body, headers=headers)
    assert first.status_code == 201 and second.status_code == 201
    assert second.json() == first.json()
    assert scene.reload().quantity == Decimal("8.000")
    assert db.scalar(select(func.count()).select_from(StockAdjustment)) == 1


def test_a_missing_idempotency_key_is_refused(db, scene):
    body = {
        "batch_id": scene.batch.id, "direction": "out", "quantity": "2", "reason_id": scene.back.id,
        "version": scene.batch.version,
    }  # fmt: skip
    r = scene.client.post(ADJUSTMENTS, json=body, headers=scene.admin)
    assert r.json()["error"]["code"] == "idempotency_key_required"
    assert scene.reload().quantity == Decimal("10.000")


# --- permissions and isolation -------------------------------------------------------------------------


def test_the_pharmacist_may_adjust_and_the_front_desk_and_manager_may_not(db, scene):
    pharmacist = role_user(db, scene.world, "t4.pharm", "pharmacist", scene.branch)
    h = sign_in(scene.client, pharmacist.username, PASSWORD)
    ok(scene.adjust(headers=h), 201)
    desk = sign_in(scene.client, scene.world.users[f"desk_{scene.branch.code}"].username)
    error(scene.adjust(headers=desk, version=scene.reload().version), 403, "forbidden")
    manager = role_user(db, scene.world, "t4.mgr", "manager", scene.branch)
    mh = sign_in(scene.client, manager.username, PASSWORD)
    error(scene.adjust(headers=mh, version=scene.reload().version), 403, "forbidden")
    assert scene.reload().quantity == Decimal("8.000")


def test_the_manager_may_view_the_history_but_not_adjust(db, scene):
    ok(scene.adjust(), 201)
    manager = role_user(db, scene.world, "t4.mgr2", "manager", scene.branch)
    mh = sign_in(scene.client, manager.username, PASSWORD)
    assert scene.client.get(ADJUSTMENTS, headers=mh).status_code == 200
    desk = sign_in(scene.client, scene.world.users[f"desk_{scene.branch.code}"].username)
    assert scene.client.get(ADJUSTMENTS, headers=desk).status_code == 403


def test_another_organisations_batch_answers_not_found(db, scene, other_world):
    from tests.pharmacy_support import actor_for, batch

    theirs = actor_for(other_world, other_world.branches[0])
    foreign = batch(db, theirs, medicine(db, other_world.organisation.id, "T4-X1"), "T4-FX", "5")
    before = _counts(db)
    error(scene.adjust(batch_id=foreign.id, version=foreign.version), 404, "not_found")
    assert _counts(db) == before


def test_a_batch_of_another_branch_answers_not_found(db, scene):
    from tests.pharmacy_support import actor_for, batch

    elsewhere = batch(db, actor_for(scene.world, scene.other_branch), scene.item, "T4-ELSE", "5")
    scene.actor = scene.actor  # the admin's active branch is the first branch
    before = _counts(db)
    error(
        scene.adjust(headers={**scene.admin, "X-Branch-Id": str(scene.branch.id)}, batch_id=elsewhere.id,
                     version=elsewhere.version), 404, "not_found",
    )  # fmt: skip
    assert _counts(db) == before


def test_the_history_lists_adjustments_of_the_branch_only(db, scene):
    from tests.pharmacy_support import actor_for, batch

    ok(scene.adjust(direction="out", quantity="1", note="Invented note"), 201)
    other = actor_for(scene.world, scene.other_branch)
    theirs = batch(db, other, scene.item, "T4-THEIRS", "5")
    scene.client.post(
        ADJUSTMENTS,
        json={"batch_id": theirs.id, "direction": "out", "quantity": "1", "reason_id": scene.back.id,
              "version": theirs.version},
        headers={**scene.admin, "X-Branch-Id": str(scene.other_branch.id), **key()},
    )  # fmt: skip
    listing = ok(scene.client.get(ADJUSTMENTS, headers={**scene.admin, "X-Branch-Id": str(scene.branch.id)}))
    assert listing["total"] == 1
    item = listing["items"][0]
    assert item["batch_number"] == "T4-B1" and item["reason"] == "Invented count fix"
    assert item["note"] == "Invented note" and Decimal(item["quantity"]) == Decimal("-1")
    assert item["item_name"] == scene.item.name and item["created_by"] and item["created_at"]


def test_there_is_no_delete_or_edit_route():
    from fastapi.routing import APIRoute, iter_route_contexts

    from app.main import create_app

    methods = {
        m
        for ctx in iter_route_contexts(create_app().routes)
        if isinstance(ctx.original_route, APIRoute) and ctx.path == "/api/v1/pharmacy/adjustments"
        for m in ctx.original_route.methods
    }
    assert methods == {"GET", "POST"}


# --- review F1: quantities travel as decimal strings (inv#10) --------------------------------------------


def test_the_post_answers_quantities_as_decimal_strings_and_its_replay_and_the_get_agree(db, scene):
    headers = {**scene.admin, **key()}
    body = {
        "batch_id": scene.batch.id, "direction": "in", "quantity": "4.5", "reason_id": scene.add.id,
        "version": scene.batch.version,
    }  # fmt: skip
    first = scene.client.post(ADJUSTMENTS, json=body, headers=headers)
    replay = scene.client.post(ADJUSTMENTS, json=body, headers=headers)
    assert first.status_code == 201 and replay.status_code == 201
    for answer in (first.json(), replay.json()):
        assert isinstance(answer["quantity"], str) and isinstance(answer["quantity_after"], str)
        assert (answer["quantity"], answer["quantity_after"]) == ("4.500", "14.500")
    listed = ok(scene.client.get(ADJUSTMENTS, headers=scene.admin))["items"][0]
    assert (listed["quantity"], listed["quantity_after"]) == ("4.500", "14.500")
