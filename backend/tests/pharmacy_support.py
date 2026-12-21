"""Shared set-up of the F-14-T4 tests: an invented organisation with stock at its first branch, the
Stock adjustment reasons master rows and small API helpers. Every name and number is invented (inv#8)."""

import itertools
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic, SyntheticWorld
from app.modules.masters.models.pharmacy import Medicine, StockAdjustmentReason
from app.modules.org.models import Branch
from app.modules.pharmacy import rules, stock
from app.modules.pharmacy.models import MedicineBatch
from tests.conftest import PASSWORD, sign_in

ADJUSTMENTS = "/api/v1/pharmacy/adjustments"


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def actor_for(world: SyntheticWorld, branch: Branch) -> Actor:
    return Actor(
        user_id=world.users["admin"].id,
        organisation_id=world.organisation.id,
        branch_ids=frozenset({branch.id}),
        all_branches=False,
        active_branch_id=branch.id,
        permissions=frozenset(PERMISSIONS),
    )


def medicine(db: Session, org_id: int, code: str, *, kind: str = "medicine") -> Medicine:
    item = Medicine(organisation_id=org_id, item_code=code, name=f"Invented Gel {code}", kind=kind)
    db.add(item)
    db.flush()
    return item


def reason(
    db: Session, org_id: int, name: str, direction: str = "both", *, active: bool = True
) -> StockAdjustmentReason:
    row = StockAdjustmentReason(organisation_id=org_id, name=name, direction=direction, is_active=active)
    db.add(row)
    db.flush()
    return row


def batch(
    db: Session, actor: Actor, item: Medicine, number: str, quantity: str, *, days: int = 400
) -> MedicineBatch:
    """A batch at the actor's branch holding ``quantity`` (an opening movement), expiring in ``days``."""
    assert actor.active_branch_id is not None
    made = stock.find_or_create_batch(
        db, actor, branch_id=actor.active_branch_id, medicine_id=item.id, batch_number=number,
        expiry=date.today() + timedelta(days=days), purchase_rate=Decimal("12.50"), mrp=Decimal("20.00"),
    )  # fmt: skip
    if Decimal(quantity) > 0:
        stock.apply_movement(db, actor, made, rules.OPENING, Decimal(quantity))
    return made


@dataclass
class Scene:
    client: Any
    db: Session
    world: SyntheticWorld
    branch: Branch
    other_branch: Branch
    actor: Actor
    admin: dict[str, str]
    item: Medicine
    consumable: Medicine
    batch: MedicineBatch
    back: StockAdjustmentReason  # both
    add: StockAdjustmentReason  # in only
    remove: StockAdjustmentReason  # out only

    def adjust(self, headers: dict[str, str] | None = None, **over: Any) -> Any:
        body: dict[str, Any] = {
            "batch_id": self.batch.id,
            "direction": "out",
            "quantity": "2",
            "reason_id": self.back.id,
            "version": self.batch.version,
        }
        body.update(over)
        return self.client.post(ADJUSTMENTS, json=body, headers={**(headers or self.admin), **key()})

    def reload(self, row: MedicineBatch | None = None) -> MedicineBatch:
        row = row or self.batch
        self.db.refresh(row)
        return row


def make_scene(client, db: Session, world: SyntheticWorld) -> Scene:
    org = world.organisation.id
    branch, other = world.branches[0], world.branches[1]
    actor = actor_for(world, branch)
    db.info["actor"] = actor
    item = medicine(db, org, "T4-M1")
    consumable = medicine(db, org, "T4-C1", kind="consumable")
    row = batch(db, actor, item, "T4-B1", "10")
    db.flush()
    return Scene(
        client, db, world, branch, other, actor, sign_in(client, world.users["admin"].username),
        item, consumable, row,
        reason(db, org, "Invented count fix", "both"),
        reason(db, org, "Invented found stock", "in"),
        reason(db, org, "Invented damaged", "out"),
    )  # fmt: skip


_SEEDS = itertools.count(300)


def role_user(db: Session, world: SyntheticWorld, username: str, role: str, branch: Branch):
    return Synthetic(db, seed=next(_SEEDS)).user(
        world.organisation, username, PASSWORD, roles=[world.roles[role]], branches=[branch]
    )


def ok(r: Any, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def error(r: Any, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body = r.json()["error"]
    assert body["code"] == code, body
    return body
