"""Refunds against a bill (F-11-T4; task #99; Master PRD F-11-T03; PRD #95 req. 15; REQ-BIL-005 (refund); PO
decision 5; Open architecture decision 8; tech spec #95 §Architecture, Refunds, §Contracts routes).

A refund is recorded by a holder of the approve-refunds right (``billing.refunds.approve``), who is named on
it and on the refund note; there is no request-and-wait step. It needs a reason (checked before anything
else), an active payment mode with its reference where the mode needs one, and an amount not above what the
bill received and has not yet returned (409 ``refund_over_received``), against a bill that is not cancelled
and is dated within ``billing.refund_limit_days`` of today (409 ``refund_window_passed``; empty: no limit).

Lock order, as every billing write: the day lock (shared, today; 409 ``day_closed``) → the patient row (of the
bill; a closed patient is not refused) → the bill ``FOR UPDATE`` (read afresh) → the receipt series counter.
The refund and its ledger entry refer to the patient, so the patient must come before the bill, or a refund
would deadlock with a payment. The check and the update run under the bill's row lock,
so two simultaneous refunds never return more than was received; the schema's ``refunded_amount <=
allocated_amount`` is the backstop. A part refund leaves a balance due (Part paid); a refund of everything
received leaves the bill Unpaid, for a cancel by the cancel right (decision 8). The refund takes its number
from the receipt series in the savepoint that holds its row (inv#17) and is posted to the patient ledger
(+amount) in the same transaction. The answer carries ids, the number, amounts, the status and ``version``,
never the reason (inv#21).
"""

from typing import Any

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, Conflict, NotFound
from app.core.idempotency import HEADER, run_once
from app.core.ids import MAX_ID, MIN_ID
from app.core.permissions import require
from app.core.request_context import Actor
from app.modules.billing import access, ledger, rules
from app.modules.billing.models import REFERENCE_LEN, Refund
from app.modules.billing.payments import RECEIPT, applied_at, bill_state, mode_for, open_till, restatus
from app.modules.billing.schemas import MoneyText
from app.modules.patients.schemas import PlainText
from app.modules.settings.numbering import next_number
from app.modules.settings.service import get_setting

refunds_router = APIRouter(tags=["billing"])
APPROVE = "billing.refunds.approve"


class RefundIn(BaseModel):
    """A refund against a bill (PRD #95 req. 15): the amount (a decimal string), the mode it is returned
    by, its reference and the reason."""

    model_config = ConfigDict(extra="forbid")

    amount: MoneyText | None = None
    payment_mode_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    reference: PlainText | None = Field(default=None, max_length=REFERENCE_LEN)
    reason: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)


def _required(message: str, field: str) -> AppError:
    return AppError(message, code="required", status_code=422, field=field)


def create_refund(db: Session, actor: Actor, bill_id: int, body: RefundIn) -> dict[str, Any]:
    """Record a refund against the bill at the active branch, approved by the actor (201)."""
    reason = (body.reason or "").strip()
    if not reason:
        raise _required("Enter the reason for the refund.", "reason")
    if body.amount is None:
        raise _required("Enter the amount to refund.", "amount")
    till = open_till(db, actor)
    access.lock_patient_of_bill(db, actor, bill_id, branch_id=till.branch.id)
    bill = access.bill_for_write(db, actor, bill_id, branch_id=till.branch.id)
    if not bill.is_active:
        raise NotFound("Record not found.")
    if bill.status == rules.CANCELLED:
        raise Conflict("This bill is cancelled.", code="bill_cancelled")
    mode, reference = mode_for(db, actor, body.payment_mode_id, body.reference, "")
    limit = get_setting("billing.refund_limit_days", organisation_id=actor.organisation_id, db=db)
    amount = rules.paise(body.amount)
    rules.refund_check(
        bill.allocated_amount,
        bill.refunded_amount,
        amount,
        bill.bill_date,
        till.on,
        int(limit) if limit is not None else None,
    )
    at = applied_at(db, [bill.id])
    with db.begin_nested():
        refund = Refund(
            created_at=at,
            updated_at=at,
            organisation_id=actor.organisation_id,
            branch_id=bill.branch_id,
            bill_id=bill.id,
            patient_id=bill.patient_id,
            refund_number=next_number(
                db, organisation_id=actor.organisation_id, branch_id=bill.branch_id, key=RECEIPT, at=till.now
            ),
            refunded_at=till.now,
            refunded_on=till.on,
            amount=amount,
            payment_mode_id=mode.id,
            reference=reference,
            reason=reason,
            approved_by=actor.user_id,
        )
        db.add(refund)
        bill.refunded_amount = rules.paise(bill.refunded_amount + amount)
        restatus(bill, actor, till.now)
        db.flush()
        ledger.post(
            db,
            actor,
            "refund",
            patient_id=bill.patient_id,
            branch_id=bill.branch_id,
            entry_date=till.on,
            amount=amount,
            refund_id=refund.id,
        )
    return {
        "id": refund.id,
        "refund_number": refund.refund_number,
        "amount": rules.money_text(refund.amount),
        "bill": bill_state(bill),
    }


@refunds_router.post("/billing/bills/{bill_id}/refunds", status_code=201)
def refund_bill(
    bill_id: int,
    body: RefundIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(APPROVE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /billing/bills/{bill_id}/refunds", body.model_dump(mode="json"),
        lambda: create_refund(db, actor, bill_id, body),
    )  # fmt: skip
