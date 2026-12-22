"""Payments with their mode lines and allocations, on-account money, the bills' statuses, the outstanding list
and the patient's history (F-11-T4; task #99; Master PRD F-11-T03; PRD #95 req. 10 to 12; REQ-BIL-002 to
REQ-BIL-004; AC-BIL-02; D-20; tech spec #95 §Architecture, Payments, allocation and on account, Patient
ledger, Security implications (money integrity), §Contracts routes).

- *A payment* is taken at the actor's active clinic branch and dated today on its calendar: one or more modes
  (each active, its amount positive, a reference where the mode needs one), allocated to bills of the same
  patient at the same branch that are not cancelled; whatever is not allocated stays **on account** and is
  applied to later bills by ``POST /billing/payments/{id}/allocations``. A payment is never edited and has no
  cancel route; a mistake on a bill is a refund (``refunds.py``), then a cancel.
- *Money integrity.* One lock order, as every billing write: the day lock (shared, today; 409 ``day_closed``)
  → the patient row → the payment row (applying later) → the bills in id order (``FOR UPDATE``, read afresh)
  → the receipt series counter. ``rules.allocation_check`` runs on the locked rows, so two payments to one
  bill never apply more than its balance; the schema's checks are the backstop. The receipt number is taken
  after every check in the savepoint that holds the rows, so a refused payment leaves no gap (inv#17).
- *The order money was applied to a bill* is the ``created_at`` of its allocations and refunds
  (``applied_at``), read while the bill is locked, never the start of the transaction; the receipt's balance
  after a payment is worked out from it.
- *Statuses* are held on the bill (``rules.status_of`` under its lock) with who settled it and when.
- The patient ledger is posted once per payment (−amount) in the same transaction; applying on-account
  money later posts nothing (the money was posted when it was received).
- Writes run in the caller's transaction; the route (``run_once``) commits. Write answers carry ids,
  numbers, statuses, amounts and ``version`` only, never a name or a note (inv#21). Money is a decimal string
  both ways (inv#10). Every route declares one rule (inv#3); there is no delete route (inv#5).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, Conflict, NotFound
from app.core.idempotency import HEADER, run_once
from app.core.ids import MAX_ID, MIN_ID
from app.core.permissions import require
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.access.models import AppUser
from app.modules.billing import access, daylock, ledger, rules
from app.modules.billing.bills import MONEY_MAX, balance_of, received_of
from app.modules.billing.models import (
    REFERENCE_LEN,
    Bill,
    Payment,
    PaymentAllocation,
    PaymentModeLine,
    Refund,
)
from app.modules.billing.schemas import MoneyText
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import PaymentMode
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.patients.schemas import MAX_PAGE, PlainText
from app.modules.settings.numbering import next_number

payments_router = APIRouter(tags=["billing"])
VIEW = "billing.view"
COLLECT = "billing.collect"
RECEIPT = "receipt"

# A technical bound on a list in one request; the caps of a payment (``rules.MAX_MODES``,
# ``rules.MAX_ALLOCATIONS``) are the service's, answered 422 ``too_many``.
_LIST_BOUND = 500


def _id() -> Any:
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModeIn(_Shape):
    """One mode of a payment: the mode, its amount (a decimal string) and its reference (a card's last four
    digits, a UPI reference)."""

    payment_mode_id: int | None = _id()
    amount: MoneyText | None = None
    reference: PlainText | None = Field(default=None, max_length=REFERENCE_LEN)


class AllocationIn(_Shape):
    """Money of the payment applied to one bill."""

    bill_id: int | None = _id()
    amount: MoneyText | None = None


class PaymentIn(_Shape):
    """A payment of a patient (PRD #95 req. 10): its modes, the bills it settles and a note."""

    patient_id: int | None = _id()
    modes: list[ModeIn] = Field(default_factory=list, max_length=_LIST_BOUND)
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=_LIST_BOUND)
    note: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)


class ApplyIn(_Shape):
    """On-account money of a payment applied to bills later."""

    version: int | None = None
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=_LIST_BOUND)


def _refuse(message: str, field: str | None, code: str = "invalid_value") -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


# --- Shared by payments and refunds -------------------------------------------------------------------------


@dataclass(frozen=True)
class Till:
    """Where and when money moves: the active clinic branch, the moment and the branch's date, with the day
    lock held (shared) and the day open."""

    branch: Branch
    now: datetime
    on: date


def open_till(db: Session, actor: Actor) -> Till:
    """The active clinic branch and today on its calendar, the day lock taken shared and the day checked
    open (409 ``day_closed``): the first step of every payment, allocation and refund."""
    branch = access.billing_branch(db, actor)
    now = datetime.now(UTC)
    on = patients.branch_today(db, actor.organisation_id, branch.id, now=now)
    daylock.hold(db, branch.id, on)
    daylock.ensure_open(db, actor, branch.id, on)
    return Till(branch, now, on)


def restatus(bill: Bill, actor: Actor, now: datetime) -> None:
    """The bill's status from what it received, held on the bill under its lock; who settled it and when
    are set as it becomes Paid and cleared when it stops being Paid."""
    status = rules.status_of(
        bill.total, bill.allocated_amount, bill.refunded_amount, bill.status == rules.CANCELLED
    )
    if status == rules.PAID and bill.status != rules.PAID:
        bill.settled_by, bill.settled_at = actor.user_id, now
    elif status != rules.PAID:
        bill.settled_by, bill.settled_at = None, None
    bill.status = status


def applied_at(db: Session, bill_ids: Iterable[int]) -> datetime:
    """The moment money is applied to, or returned on, the bills, for ``created_at`` of the allocations or the
    refund. Call it with the bills **locked** and before the rows are added.

    The database's clock now, and at least a microsecond after every allocation and refund these bills already
    have: under the lock, a bill's movements are strictly in the order they were applied, whichever
    transaction began first and even if the clock stands still or is set back."""
    ids = list(bill_ids)
    tick = timedelta(microseconds=1)
    latest = [
        select(func.max(model.created_at) + tick).where(model.bill_id.in_(ids)).scalar_subquery()
        for model in (PaymentAllocation, Refund)
    ]
    # greatest() leaves out the empty ones (a bill with no movement yet).
    at: datetime = db.execute(select(func.greatest(func.clock_timestamp(), *latest))).scalar_one()
    return at


def mode_for(
    db: Session, actor: Actor, mode_id: int | None, reference: str | None, field: str
) -> tuple[PaymentMode, str | None]:
    """An active payment mode of the organisation (422) and the reference it needs (422 ``required``)."""
    if mode_id is None:
        raise _refuse("Choose the payment mode.", f"{field}payment_mode_id", "required")
    mode = db.scalar(
        scoped(select(PaymentMode), PaymentMode, actor).where(
            PaymentMode.id == mode_id, PaymentMode.is_active.is_(True)
        )
    )
    if mode is None:
        raise _refuse("Choose a payment mode from the list.", f"{field}payment_mode_id")
    text = (reference or "").strip() or None
    if mode.needs_reference and text is None:
        raise _refuse(f"Enter the reference for {mode.name}.", f"{field}reference", "required")
    return mode, text


def bill_state(bill: Bill) -> dict[str, Any]:
    """A bill in a write answer: its id, status, balance and ``version``."""
    return {
        "id": bill.id,
        "status": bill.status,
        "balance": rules.money_text(balance_of(bill)),
        "version": bill.version,
    }


# --- Allocations ------------------------------------------------------------------------------------------


def _wanted(allocations: Sequence[AllocationIn]) -> list[tuple[int, Decimal]]:
    """The allocations asked for, each with its bill and amount (422 ``required``); at most
    ``rules.MAX_ALLOCATIONS`` (422 ``too_many``), counted before any bill is locked."""
    if len(allocations) > rules.MAX_ALLOCATIONS:
        raise _refuse(
            f"A payment can be applied to at most {rules.MAX_ALLOCATIONS} bills at once.",
            "allocations",
            "too_many",
        )
    wanted = []
    for index, allocation in enumerate(allocations):
        if allocation.bill_id is None:
            raise _refuse("Choose the bill.", f"allocations.{index}.bill_id", "required")
        if allocation.amount is None:
            raise _refuse("Enter the amount applied to the bill.", f"allocations.{index}.amount", "required")
        wanted.append((allocation.bill_id, allocation.amount))
    return wanted


def _bills_to_settle(
    db: Session, actor: Actor, till: Till, patient_id: int, wanted: Sequence[tuple[int, Decimal]]
) -> list[Bill]:
    """The bills of the allocations, locked in id order: each of the patient, at the branch, active (404)
    and not cancelled (409 ``bill_cancelled``)."""
    rows = access.bills_for_write(db, actor, [bill_id for bill_id, _ in wanted], branch_id=till.branch.id)
    for bill in rows:
        if bill.patient_id != patient_id or not bill.is_active:
            raise NotFound("Record not found.", field="allocations")
        if bill.status == rules.CANCELLED:
            raise Conflict("This bill is cancelled.", code="bill_cancelled", field="allocations")
    return rows


def _allocate(
    db: Session,
    actor: Actor,
    till: Till,
    payment: Payment,
    bills: Sequence[Bill],
    wanted: Sequence[tuple[int, Decimal]],
) -> None:
    """Write the allocations and update the payment and each bill under their locks (the caller checked
    them with ``rules.allocation_check``)."""
    by_id = {bill.id: bill for bill in bills}
    at = applied_at(db, by_id)
    for bill_id, amount in wanted:
        db.add(
            PaymentAllocation(
                organisation_id=actor.organisation_id,
                branch_id=till.branch.id,
                payment_id=payment.id,
                bill_id=bill_id,
                amount=amount,
                allocated_on=till.on,
                created_at=at,
                updated_at=at,
            )
        )
        bill = by_id[bill_id]
        bill.allocated_amount = rules.paise(bill.allocated_amount + amount)
        payment.allocated_amount = rules.paise(payment.allocated_amount + amount)
    for bill in bills:
        restatus(bill, actor, till.now)
    db.flush()


def payment_out(payment: Payment, bills: Iterable[Bill]) -> dict[str, Any]:
    """A payment in a write answer: ids, number, date, amounts, ``version`` and the bills it touched."""
    return {
        "id": payment.id,
        "receipt_number": payment.receipt_number,
        "patient_id": payment.patient_id,
        "paid_on": payment.paid_on,
        "amount": rules.money_text(payment.amount),
        "allocated": rules.money_text(payment.allocated_amount),
        "on_account": rules.money_text(payment.amount - payment.allocated_amount),
        "version": payment.version,
        "bills": [bill_state(bill) for bill in sorted(bills, key=lambda b: b.id)],
    }


# --- Take a payment ---------------------------------------------------------------------------------------


def _modes(
    db: Session, actor: Actor, modes: Sequence[ModeIn]
) -> list[tuple[PaymentMode, Decimal, str | None]]:
    if not modes:
        raise _refuse("Add at least one payment mode.", "modes", "required")
    if len(modes) > rules.MAX_MODES:
        raise _refuse(f"A payment holds at most {rules.MAX_MODES} modes.", "modes", "too_many")
    found = []
    for index, line in enumerate(modes):
        field = f"modes.{index}."
        if line.amount is None:
            raise _refuse("Enter the amount of this mode.", f"{field}amount", "required")
        if line.amount <= 0:
            raise _refuse("The amount of a mode must be more than 0.", f"{field}amount")
        mode, reference = mode_for(db, actor, line.payment_mode_id, line.reference, field)
        found.append((mode, rules.paise(line.amount), reference))
    return found


def create_payment(db: Session, actor: Actor, body: PaymentIn) -> dict[str, Any]:
    """Take a payment of the patient at the active branch, applied to the bills asked for; the rest stays on
    account (201)."""
    if body.patient_id is None:
        raise _refuse("Choose the patient.", "patient_id", "required")
    wanted = _wanted(body.allocations)
    till = open_till(db, actor)
    patient = patients.lock_patients(db, actor, {body.patient_id}).get(body.patient_id)
    if patient is None:
        raise NotFound("Record not found.", field="patient_id")
    patients.check_open(patient)
    modes = _modes(db, actor, body.modes)
    amount = rules.paise(sum((value for _, value, _ in modes), rules.ZERO))
    if amount > MONEY_MAX:
        raise _refuse("The amount of this payment is too large.", "modes", "out_of_range")
    bills = _bills_to_settle(db, actor, till, patient.id, wanted)
    rules.allocation_check(amount, {bill.id: balance_of(bill) for bill in bills}, wanted)
    with db.begin_nested():
        payment = Payment(
            organisation_id=actor.organisation_id,
            branch_id=till.branch.id,
            patient_id=patient.id,
            receipt_number=next_number(
                db, organisation_id=actor.organisation_id, branch_id=till.branch.id, key=RECEIPT, at=till.now
            ),
            paid_at=till.now,
            paid_on=till.on,
            amount=amount,
            allocated_amount=rules.ZERO,
            note=body.note or None,
            origin=rules.CLINIC,
        )
        db.add(payment)
        db.flush()
        for mode, value, reference in modes:
            db.add(
                PaymentModeLine(
                    organisation_id=actor.organisation_id,
                    branch_id=till.branch.id,
                    payment_id=payment.id,
                    payment_mode_id=mode.id,
                    amount=value,
                    reference=reference,
                )
            )
        _allocate(db, actor, till, payment, bills, wanted)
        ledger.post(
            db,
            actor,
            "payment",
            patient_id=patient.id,
            branch_id=till.branch.id,
            entry_date=till.on,
            amount=amount,
            payment_id=payment.id,
        )
    return payment_out(payment, bills)


def apply_on_account(db: Session, actor: Actor, payment_id: int, body: ApplyIn) -> dict[str, Any]:
    """Apply a payment's on-account money to bills of its patient at the active branch (the payment's)."""
    wanted = _wanted(body.allocations)
    if not wanted:
        raise _refuse("Choose the bills to apply the money to.", "allocations", "required")
    till = open_till(db, actor)
    query = access.patient_scoped(select(Payment), Payment, actor, branch_id=till.branch.id).where(
        Payment.id == payment_id, Payment.is_active.is_(True)
    )
    found = db.scalar(query)
    if found is None:
        raise NotFound("Record not found.")
    patient = patients.lock_patients(db, actor, {found.patient_id}).get(found.patient_id)
    if patient is None:
        raise NotFound("Record not found.")
    patients.check_open(patient)
    payment = db.scalar(query.with_for_update(of=Payment).execution_options(populate_existing=True))
    if payment is None:
        raise NotFound("Record not found.")
    check_version(payment, body.version)
    bills = _bills_to_settle(db, actor, till, patient.id, wanted)
    rules.allocation_check(
        payment.amount - payment.allocated_amount, {bill.id: balance_of(bill) for bill in bills}, wanted
    )
    with db.begin_nested():
        _allocate(db, actor, till, payment, bills, wanted)
    return payment_out(payment, bills)


# --- Reads ------------------------------------------------------------------------------------------------


def _patient(patient: Patient) -> dict[str, Any]:
    return {"id": patient.id, "patient_number": patient.patient_number, "full_name": patient.full_name}


def _count(db: Session, query: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)


def on_account_of(db: Session, actor: Actor, patient_ids: Iterable[int]) -> dict[int, Decimal]:
    """Each patient's money on account at the actor's branches (patients with none are left out)."""
    ids = set(patient_ids)
    if not ids:
        return {}
    left = func.sum(Payment.amount - Payment.allocated_amount)
    rows = db.execute(
        access.patient_scoped(select(Payment.patient_id, left), Payment, actor)
        .where(Payment.patient_id.in_(ids), Payment.is_active.is_(True))
        .group_by(Payment.patient_id)
    )
    return {pid: rules.paise(amount) for pid, amount in rows if amount and amount > 0}


def _mode_names(db: Session, actor: Actor, payment_ids: list[int]) -> dict[int, list[str]]:
    names: dict[int, list[str]] = {}
    if not payment_ids:
        return names
    for payment_id, name in db.execute(
        scoped(select(PaymentModeLine.payment_id, PaymentMode.name), PaymentModeLine, actor)
        .join(PaymentMode, PaymentMode.id == PaymentModeLine.payment_mode_id)
        .where(PaymentModeLine.payment_id.in_(payment_ids), PaymentModeLine.is_active.is_(True))
        .order_by(PaymentModeLine.id)
    ):
        names.setdefault(payment_id, []).append(name)
    return names


def _payment_row(payment: Payment, patient: Patient, modes: list[str]) -> dict[str, Any]:
    return {
        "id": payment.id,
        "receipt_number": payment.receipt_number,
        "branch_id": payment.branch_id,
        "paid_at": payment.paid_at,
        "paid_on": payment.paid_on,
        "patient": _patient(patient),
        "amount": rules.money_text(payment.amount),
        "allocated": rules.money_text(payment.allocated_amount),
        "on_account": rules.money_text(payment.amount - payment.allocated_amount),
        "modes": modes,
        "version": payment.version,
    }


def list_payments(
    db: Session, actor: Actor, *, day: date | None, patient_id: int | None, page: int
) -> dict[str, Any]:
    """The payments of the actor's branches, newest first, by day and patient."""
    query = (
        access.patient_scoped(select(Payment, Patient), Payment, actor)
        .join(Patient, Patient.id == Payment.patient_id)
        .where(Payment.is_active.is_(True))
    )
    if day is not None:
        query = query.where(Payment.paid_on == day)
    if patient_id is not None:
        query = query.where(Payment.patient_id == patient_id)
    total = _count(db, query.with_only_columns(Payment.id))
    size = patients.page_size(db, actor)
    rows = db.execute(
        query.order_by(Payment.paid_at.desc(), Payment.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    modes = _mode_names(db, actor, [payment.id for payment, _ in rows])
    return {
        "items": [_payment_row(payment, who, modes.get(payment.id, [])) for payment, who in rows],
        "total": total,
        "page": page,
        "page_size": size,
    }


def payment_detail(db: Session, actor: Actor, payment_id: int) -> dict[str, Any]:
    """One payment of the actor's branches with its modes and references, its allocations and what the user
    may do; 404 otherwise."""
    payment = db.scalar(
        access.patient_scoped(select(Payment), Payment, actor).where(
            Payment.id == payment_id, Payment.is_active.is_(True)
        )
    )
    if payment is None:
        raise NotFound("Record not found.")
    patient = patients.get_visible(db, actor, payment.patient_id)
    modes = db.execute(
        scoped(select(PaymentModeLine, PaymentMode.name), PaymentModeLine, actor)
        .join(PaymentMode, PaymentMode.id == PaymentModeLine.payment_mode_id)
        .where(PaymentModeLine.payment_id == payment.id, PaymentModeLine.is_active.is_(True))
        .order_by(PaymentModeLine.id)
    ).all()
    allocations = db.execute(
        scoped(select(PaymentAllocation, Bill.bill_number), PaymentAllocation, actor)
        .join(Bill, Bill.id == PaymentAllocation.bill_id)
        .where(PaymentAllocation.payment_id == payment.id, PaymentAllocation.is_active.is_(True))
        .order_by(PaymentAllocation.id)
    ).all()
    received_by = db.scalar(
        select(AppUser.full_name).where(
            AppUser.id == payment.created_by, AppUser.organisation_id == actor.organisation_id
        )
    )
    left = payment.amount - payment.allocated_amount
    here = actor.active_branch_id == payment.branch_id
    return {
        **_payment_row(payment, patient, [name for _, name in modes]),
        "received_by": received_by,
        "modes": [
            {
                "payment_mode_id": line.payment_mode_id,
                "mode": name,
                "amount": rules.money_text(line.amount),
                "reference": line.reference,
            }
            for line, name in modes
        ],
        "allocations": [
            {
                "id": allocation.id,
                "bill_id": allocation.bill_id,
                "bill_number": number,
                "amount": rules.money_text(allocation.amount),
                "allocated_on": allocation.allocated_on,
            }
            for allocation, number in allocations
        ],
        "can": {"apply": here and actor.can(COLLECT) and left > 0},
    }


@dataclass(frozen=True)
class OutstandingFilter:
    patient_id: int | None = None
    doctor_id: int | None = None
    from_date: date | None = None
    to_date: date | None = None


def outstanding(db: Session, actor: Actor, wanted: OutstandingFilter, *, page: int = 1) -> dict[str, Any]:
    """The unpaid and part-paid bills of the actor's branches with their balances, oldest first, and the
    on-account money of each patient listed (AC-BIL-02; D-20)."""
    query = (
        access.patient_scoped(select(Bill, Patient, Doctor.name), Bill, actor)
        .join(Patient, Patient.id == Bill.patient_id)
        .outerjoin(Doctor, Doctor.id == Bill.doctor_id)
        .where(Bill.is_active.is_(True), Bill.status.in_((rules.UNPAID, rules.PART_PAID)))
    )
    if wanted.patient_id is not None:
        query = query.where(Bill.patient_id == wanted.patient_id)
    if wanted.doctor_id is not None:
        query = query.where(Bill.doctor_id == wanted.doctor_id)
    if wanted.from_date is not None:
        query = query.where(Bill.bill_date >= wanted.from_date)
    if wanted.to_date is not None:
        query = query.where(Bill.bill_date <= wanted.to_date)
    total = _count(db, query.with_only_columns(Bill.id))
    size = patients.page_size(db, actor)
    rows = db.execute(query.order_by(Bill.bill_date, Bill.id).offset((page - 1) * size).limit(size)).all()
    listed = {who.id for _, who, _ in rows}
    if wanted.patient_id is not None:
        listed.add(wanted.patient_id)
    money = on_account_of(db, actor, listed)
    return {
        "items": [
            {
                "id": bill.id,
                "bill_number": bill.bill_number,
                "bill_date": bill.bill_date,
                "branch_id": bill.branch_id,
                "kind": bill.kind,
                "patient": _patient(who),
                "doctor": doctor,
                "total": rules.money_text(bill.total),
                "received": rules.money_text(received_of(bill)),
                "balance": rules.money_text(balance_of(bill)),
                "status": bill.status,
                "version": bill.version,
            }
            for bill, who, doctor in rows
        ],
        "on_account": [
            {"patient_id": pid, "amount": rules.money_text(amount)} for pid, amount in sorted(money.items())
        ],
        "total": total,
        "page": page,
        "page_size": size,
    }


def patient_history(db: Session, actor: Actor, patient_id: int) -> dict[str, Any]:
    """The patient's bills, payments and refunds at the actor's branches with their statuses and balances,
    newest first, and the patient's outstanding and on-account totals (REQ-BIL-004)."""
    patient = db.scalar(patients.clinic_patients(actor).where(Patient.id == patient_id))
    if patient is None:
        raise NotFound("Record not found.")
    bills = db.scalars(
        scoped(select(Bill), Bill, actor)
        .where(Bill.patient_id == patient.id, Bill.is_active.is_(True))
        .order_by(Bill.bill_date.desc(), Bill.id.desc())
    ).all()
    paid = db.scalars(
        scoped(select(Payment), Payment, actor)
        .where(Payment.patient_id == patient.id, Payment.is_active.is_(True))
        .order_by(Payment.paid_at.desc(), Payment.id.desc())
    ).all()
    returned = db.execute(
        scoped(select(Refund, Bill.bill_number, PaymentMode.name), Refund, actor)
        .join(Bill, Bill.id == Refund.bill_id)
        .join(PaymentMode, PaymentMode.id == Refund.payment_mode_id)
        .where(Refund.patient_id == patient.id, Refund.is_active.is_(True))
        .order_by(Refund.refunded_at.desc(), Refund.id.desc())
    ).all()
    modes = _mode_names(db, actor, [payment.id for payment in paid])
    owed = sum((balance_of(bill) for bill in bills), rules.ZERO)
    left = sum((payment.amount - payment.allocated_amount for payment in paid), rules.ZERO)
    return {
        "patient": _patient(patient),
        "bills": [
            {
                "id": bill.id,
                "bill_number": bill.bill_number,
                "bill_date": bill.bill_date,
                "branch_id": bill.branch_id,
                "kind": bill.kind,
                "status": bill.status,
                "total": rules.money_text(bill.total),
                "received": rules.money_text(received_of(bill)),
                "balance": rules.money_text(balance_of(bill)),
            }
            for bill in bills
        ],
        "payments": [_payment_row(payment, patient, modes.get(payment.id, [])) for payment in paid],
        "refunds": [
            {
                "id": refund.id,
                "refund_number": refund.refund_number,
                "refunded_on": refund.refunded_on,
                "bill_id": refund.bill_id,
                "bill_number": number,
                "amount": rules.money_text(refund.amount),
                "mode": mode,
            }
            for refund, number, mode in returned
        ],
        "outstanding": rules.money_text(owed),
        "on_account": rules.money_text(left),
    }


# --- Routes -----------------------------------------------------------------------------------------------


@payments_router.post("/billing/payments", status_code=201)
def take_payment(
    body: PaymentIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(COLLECT),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /billing/payments", body.model_dump(mode="json"),
        lambda: create_payment(db, actor, body),
    )  # fmt: skip


@payments_router.post("/billing/payments/{payment_id}/allocations")
def apply_payment(
    payment_id: int,
    body: ApplyIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(COLLECT),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /billing/payments/{payment_id}/allocations",
        body.model_dump(mode="json"), lambda: apply_on_account(db, actor, payment_id, body), status_code=200,
    )  # fmt: skip


@payments_router.get("/billing/payments")
def payments_list(
    day: date | None = Query(default=None, alias="date"),
    patient_id: int | None = Query(default=None, ge=MIN_ID, le=MAX_ID),
    page: int = Query(default=1, ge=1, le=MAX_PAGE),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return list_payments(db, actor, day=day, patient_id=patient_id, page=page)


@payments_router.get("/billing/payments/{payment_id}")
def payment(payment_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return payment_detail(db, actor, payment_id)


@payments_router.get("/billing/outstanding")
def outstanding_list(
    patient_id: int | None = Query(default=None, ge=MIN_ID, le=MAX_ID),
    doctor_id: int | None = Query(default=None, ge=MIN_ID, le=MAX_ID),
    from_date: date | None = Query(default=None, alias="from"),
    to_date: date | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1, le=MAX_PAGE),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    wanted = OutstandingFilter(patient_id, doctor_id, from_date, to_date)
    return outstanding(db, actor, wanted, page=page)


@payments_router.get("/billing/patients/{patient_id}/history")
def history(patient_id: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)) -> dict[str, Any]:
    return patient_history(db, actor, patient_id)
