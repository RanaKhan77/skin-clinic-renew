"""The one writer of stock (F-14-T1; PRD #86 req. 1, 3, 12; REQ-PHA-008, BR-PHA-039 to BR-PHA-041,
D-17; tech spec #86 §Architecture ``pharmacy/stock.py``, Lock order).

- ``lock_batches``: lock batch rows ``FOR UPDATE`` in id order and read them afresh. Every change of
  a batch's stock starts here, so two simultaneous movements on one batch run one after the other.
- ``apply_movement``: the only code that changes ``medicine_batch.quantity``. It needs the batch row
  locked by ``lock_batches`` in the same transaction, refuses a result below zero (409
  ``stock_insufficient``), refuses a ``sale`` from an expired batch or of a not-for-sale item (409
  ``batch_expired``, ``item_not_for_sale``; no override, D-17), and writes the movement with the
  quantity after it in the same transaction, so the stored quantity always equals the sum of the
  non-historical movements. The ``quantity >= 0`` check constraint is the backstop.
- ``find_or_create_batch``: the batch of an item, batch number (any case) and expiry at a branch, made
  once even under two simultaneous sessions (a savepoint around the insert; the unique index decides).
- ``sellable_batches``: the batches F-15 may sell from: in stock, not expired, of an item that is for
  sale, earliest expiry first (BR-PHA-040).

Lock order (inv#11): payment row, invoice rows (id order), batch rows (id order). Nothing here locks a
batch and then waits for an invoice or a payment.
"""

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.models.base import Quantity
from app.modules.masters.models.pharmacy import Medicine
from app.modules.org.models import Branch
from app.modules.patients.service import branch_today
from app.modules.pharmacy import rules
from app.modules.pharmacy.models import MedicineBatch, StockMovement

# Decimal places of a stored quantity (the scale of ``Quantity``, numeric(12,3)).
_QUANTITY_SCALE = Quantity.scale or 0

# Session.info key: the batch ids locked by ``lock_batches`` in the current transaction.
_LOCKS = "pharmacy_batch_locks"


def _locked(db: Session) -> set[int]:
    held = db.info.get(_LOCKS)
    if held is None or held[0] is not db.get_transaction():
        return set()
    ids: set[int] = held[1]
    return ids


def lock_batches(
    db: Session, actor: Actor, ids: Iterable[int], *, branch_id: int | None = None
) -> list[MedicineBatch]:
    """Lock the batches ``FOR UPDATE`` in id order and return them read afresh, in id order. A batch
    of another organisation or branch (or outside ``branch_id``) answers not found."""
    wanted = sorted(set(ids))
    if not wanted:
        return []
    rows = list(
        db.scalars(
            scoped(select(MedicineBatch), MedicineBatch, actor, branch_id=branch_id)
            .where(MedicineBatch.id.in_(wanted))
            .order_by(MedicineBatch.id)
            .with_for_update(of=MedicineBatch)
            .execution_options(populate_existing=True)
        )
    )
    if [b.id for b in rows] != wanted:
        raise NotFound("Record not found.")
    transaction = db.get_transaction()
    held = _locked(db)
    held.update(wanted)
    db.info[_LOCKS] = (transaction, held)
    return rows


def apply_movement(
    db: Session,
    actor: Actor,
    batch: MedicineBatch,
    kind: str,
    quantity: Decimal,
    *,
    source: Mapping[str, int] | None = None,
    moved_at: datetime | None = None,
) -> StockMovement:
    """Move ``quantity`` (signed: inward > 0) in or out of a batch locked by ``lock_batches``, and
    record the movement. Refuses a result below zero and a sale that D-17 forbids."""
    if batch.id not in _locked(db):
        raise RuntimeError("apply_movement needs the batch locked by lock_batches in this transaction")
    quantity = Decimal(quantity)
    # The stored quantities are numeric(12,3): a finer quantity would be rounded separately on the
    # movement and the batch, and the batch would no longer equal the sum of its movements.
    exponent = quantity.normalize().as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -_QUANTITY_SCALE:
        raise ValueError(f"A movement quantity has at most {_QUANTITY_SCALE} decimal places")
    if not rules.sign_allowed(kind, quantity):
        raise ValueError(f"A {kind!r} movement cannot carry the quantity {quantity}")
    given = dict(source or {})
    expected = {column for column, kinds in rules.SOURCE_COLUMNS.items() if kind in kinds}
    if set(given) != expected or any(not value for value in given.values()):
        raise ValueError(f"A {kind!r} movement names exactly its source: {sorted(expected)}")

    today = branch_today(db, batch.organisation_id, batch.branch_id)
    if kind == rules.SALE:
        item_kind = db.scalar(select(Medicine.kind).where(Medicine.id == batch.medicine_id))
        if item_kind in rules.NOT_FOR_SALE_KINDS:
            raise Conflict("This item is not for sale.", code="item_not_for_sale", field="medicine_batch_id")
        if rules.is_expired(batch.expiry, today):
            raise Conflict(
                "This batch has expired and cannot be sold.", code="batch_expired", field="medicine_batch_id"
            )
    after = Decimal(batch.quantity) + quantity
    if after < 0:
        raise Conflict(
            "Not enough stock in this batch.",
            code="stock_insufficient",
            field="quantity",
            details={"available": str(batch.quantity)},
        )
    batch.quantity = after
    if quantity > 0 and batch.first_received_on is None:
        batch.first_received_on = today
    movement = StockMovement(
        organisation_id=batch.organisation_id,
        branch_id=batch.branch_id,
        medicine_batch_id=batch.id,
        kind=kind,
        quantity=quantity,
        quantity_after=after,
        moved_at=moved_at or datetime.now(UTC),
        created_by=actor.user_id,
        **given,
    )
    db.add(movement)
    db.flush()
    return movement


def find_or_create_batch(
    db: Session,
    actor: Actor,
    *,
    branch_id: int,
    medicine_id: int,
    batch_number: str,
    expiry: date,
    purchase_rate: Decimal,
    mrp: Decimal,
    lock: bool = True,
) -> MedicineBatch:
    """The batch of the item with this number (any case) and expiry at the branch, made if missing.
    Under two simultaneous sessions one makes it and the other finds it. With ``lock`` the batch is
    returned locked (``lock_batches``); a caller with several batches passes ``lock=False`` and locks
    them together in id order."""
    branch = db.scalar(
        select(Branch.id).where(Branch.id == branch_id, Branch.organisation_id == actor.organisation_id)
    )
    if branch is None or not actor.can_see_branch(branch_id):
        raise NotFound("Record not found.")
    medicine = db.scalar(scoped(select(Medicine.id), Medicine, actor).where(Medicine.id == medicine_id))
    if medicine is None:
        raise NotFound("Record not found.")
    number = batch_number.strip()

    def existing() -> int | None:
        return db.scalar(
            select(MedicineBatch.id).where(
                MedicineBatch.organisation_id == actor.organisation_id,
                MedicineBatch.branch_id == branch_id,
                MedicineBatch.medicine_id == medicine_id,
                func.lower(MedicineBatch.batch_number) == number.lower(),
                MedicineBatch.expiry == expiry,
            )
        )

    batch_id = existing()
    if batch_id is None:
        try:
            with db.begin_nested():
                batch = MedicineBatch(
                    organisation_id=actor.organisation_id,
                    branch_id=branch_id,
                    medicine_id=medicine_id,
                    batch_number=number,
                    expiry=expiry,
                    purchase_rate=purchase_rate,
                    mrp=mrp,
                    quantity=Decimal(0),
                )
                db.add(batch)
                db.flush()
                batch_id = batch.id
        except IntegrityError as exc:
            if getattr(getattr(exc.orig, "diag", None), "constraint_name", None) != "uq_medicine_batch":
                raise
            batch_id = existing()
            if batch_id is None:  # pragma: no cover - the unique index just named a committed row
                raise
    if lock:
        return lock_batches(db, actor, [batch_id], branch_id=branch_id)[0]
    found = db.get(MedicineBatch, batch_id)
    assert found is not None
    return found


def sellable_batches(
    db: Session, actor: Actor, branch_id: int, medicine_id: int, today: date | None = None
) -> list[MedicineBatch]:
    """The batches of an item at a branch that may be sold: in stock, not expired on the branch
    clock, of an item that is for sale; earliest expiry first (BR-PHA-040, AC-PHA-02). Not locked:
    the sale locks the batches it takes from and ``apply_movement`` checks again."""
    if today is None:
        today = branch_today(db, actor.organisation_id, branch_id)
    query = (
        scoped(select(MedicineBatch), MedicineBatch, actor, branch_id=branch_id)
        .join(Medicine, Medicine.id == MedicineBatch.medicine_id)
        .where(
            MedicineBatch.medicine_id == medicine_id,
            MedicineBatch.is_active.is_(True),
            MedicineBatch.quantity > 0,
            MedicineBatch.expiry >= today,
            Medicine.organisation_id == actor.organisation_id,
            Medicine.kind.not_in(rules.NOT_FOR_SALE_KINDS),
        )
    )
    return rules.sale_order(db.scalars(query))
