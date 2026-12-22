"""Who bills where, the discount limit and the bill locks (F-11-T1; tech spec #95 §Architecture, module
layout, Discounts, Security implications (money integrity)).

- ``discount_limit``: the setting ``procedures.discount_limit_percent`` read with the user, so the highest
  of the user's roles applies; a user with no value has 0 (D-28; the limit is a stored value, never code).
- ``billing_branch``: the actor's active clinic branch (``patients.active_clinic_branch``); outside
  locations bill nothing (D-32).
- ``patient_scoped``: **the patient's branch decides** (Product Owner decision 2026-12-21). A visit to bill, a
  bill, a payment or a refund is the actor's only when its own branch is (``scoped``, inv#2) **and** the
  actor holds the clinic branch where its patient is registered (``patients.clinic_patients``). Every read,
  list, print and write of such a record goes through it (404, or left out of a list). The day's sums do not:
  they count all the branch's money, and a row whose patient the actor may not see names nobody
  (``visible_patient``).
- ``bill_for_write`` / ``bills_for_write``: bills of the actor (``patient_scoped``), locked ``FOR UPDATE``
  and read afresh; several are locked in id order. **The callers take the day lock and the patient row
  first**: the rows they insert refer to the patient, so PostgreSQL locks it (``FOR KEY SHARE``) at the
  insert anyway, and a writer that took the bill first would deadlock with one that holds the patient.
- ``lock_patient_of_bill``: that patient row, for a write that starts from a bill (edit, refund, cancel).
"""

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, Select, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.billing.models import Bill
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.settings.service import get_setting

DISCOUNT_LIMIT = "procedures.discount_limit_percent"


def discount_limit(db: Session, actor: Actor) -> Decimal:
    """The highest discount percent of the actor's roles; 0 when none of them has a value."""
    if actor.user_id is None:
        return Decimal(0)
    value = get_setting(DISCOUNT_LIMIT, organisation_id=actor.organisation_id, user_id=actor.user_id, db=db)
    return Decimal(value) if value is not None else Decimal(0)


def billing_branch(db: Session, actor: Actor) -> Branch:
    """The branch a bill, payment, refund, expense or close is written at: the active clinic branch."""
    return patients.active_clinic_branch(db, actor)


def visible_patient(actor: Actor, patient_id: Any) -> ColumnElement[bool]:
    """The condition that ``patient_id`` (a column) is a patient the actor may see: registered at a clinic
    branch the actor holds."""
    condition: ColumnElement[bool] = patient_id.in_(
        patients.clinic_patients(actor).with_only_columns(Patient.id)
    )
    return condition


def patient_scoped[*Ts](
    query: Select[*Ts], model: Any, actor: Actor, *, branch_id: int | None = None
) -> Select[*Ts]:
    """``scoped`` for a record of a patient (``model.patient_id``): its own branch **and** its patient's
    must be the actor's."""
    return scoped(query, model, actor, branch_id=branch_id).where(visible_patient(actor, model.patient_id))


def lock_patient_of_bill(db: Session, actor: Actor, bill_id: int, *, branch_id: int) -> Patient:
    """Lock and return the patient of an active bill of the actor's at the branch, before the bill; 404
    otherwise, a patient registered at a branch the actor does not hold included.

    Only the branch refuses: the patient's own state is the caller's check, so a patient closed as a
    duplicate can still have a bill refunded and cancelled."""
    patient_id = db.scalar(
        patient_scoped(select(Bill.patient_id), Bill, actor, branch_id=branch_id).where(
            Bill.id == bill_id, Bill.is_active.is_(True)
        )
    )
    patient = patients.lock_patients(db, actor, {patient_id}).get(patient_id) if patient_id else None
    if patient is None:
        raise NotFound("Record not found.")
    return patient


def bill_for_write(db: Session, actor: Actor, bill_id: int, *, branch_id: int | None = None) -> Bill:
    """One bill of the actor's organisation and branches (``branch_id`` narrows to one), locked
    ``FOR UPDATE`` and read afresh; 404 otherwise."""
    return bills_for_write(db, actor, [bill_id], branch_id=branch_id)[0]


def bills_for_write(
    db: Session, actor: Actor, bill_ids: Iterable[int], *, branch_id: int | None = None
) -> list[Bill]:
    """The bills, locked ``FOR UPDATE`` in id order (one order everywhere, so two writers never wait on
    each other in a cycle) and read afresh; 404 when one is missing or not the actor's."""
    wanted = sorted(set(bill_ids))
    if not wanted:
        return []
    rows = list(
        db.scalars(
            patient_scoped(select(Bill), Bill, actor, branch_id=branch_id)
            .where(Bill.id.in_(wanted))
            .order_by(Bill.id)
            .with_for_update(of=Bill)
            .execution_options(populate_existing=True)
        )
    )
    if [row.id for row in rows] != wanted:
        raise NotFound("Record not found.")
    return rows
