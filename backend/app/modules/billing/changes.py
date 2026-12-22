"""Billing API: edit while unpaid with versions and cancel (F-11-T5; task #100; Master PRD F-11-T04; PRD #95
req. 13, 14; REQ-BIL-005, REQ-PRT-005; BR-BIL-046; AC-BIL-03; tech spec #95 §Architecture (edit while
unpaid, cancel), §Contracts (change routes)).

- *Edit* (``billing.edit``): the patient locked, then the bill ``FOR UPDATE``; the copy's ``version``
  (409 ``stale_record``); not cancelled (409 ``bill_cancelled``); nothing applied (409
  ``bill_not_editable``; a migrated bill is never recalculated, REQ-PRT-007); a reason (422 ``required``).
  The lines are rebuilt by the bill service's own line builder **at the bill's date** (the rate and tax
  rate in force then). The bill and its lines before the edit are kept as ``bill_version`` n+1 with the
  reason, who and when (append-only); the old lines are deactivated (inv#5), the new ones inserted, the
  totals and the edit stamp updated; the number never changes; the ledger posts the difference
  (``bill_adjust``; nothing when the total is unchanged).
- *Preview of an edit* (``billing.edit``): what the edit would store, by the same refusals and the same line
  builder at the bill's date; it locks and writes nothing and takes no key (Verify R3).
- *Cancel* (``billing.cancel``): the reason first (422 ``required``, so a cancel without one never reaches
  the bill); the day lock shared for today and the day open (409 ``day_closed``); the bill's patient
  locked (a closed patient is not refused), then the bill ``FOR UPDATE``, its ``version``;
  ``rules.cancel_check`` (``billing.cancel_window``, on the branch's calendar; nothing received). The bill
  keeps its number, lines, payments and refunds; an audit event ``cancel`` on ``bill`` with the reason masked;
  the ledger reverses the bill's total. A cancelled consultation bill frees its visit (the partial index
  excludes cancelled bills).
- Lock order (as every billing write): the day lock (a cancel; an edit moves no money and takes none) → the
  patient row → the bill row. The ledger entry refers to the patient, so the patient always comes first.
- Write answers carry ids, the number, status, amounts and ``version`` only (inv#21): ``run_once`` stores
  them. Every route declares one access rule (inv#3); every write takes an ``Idempotency-Key``; there is
  no delete route (inv#5).
"""

from collections.abc import Sequence
from dataclasses import fields
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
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
from app.modules.audit.service import MASK, record_event
from app.modules.billing import access, bills, daylock, ledger, rules
from app.modules.billing.models import Bill, BillLine, BillVersion
from app.modules.billing.schemas import FeeLineIn, ProcedureLineIn
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.patients.models import Visit
from app.modules.patients.schemas import PlainText
from app.modules.settings.service import get_setting

changes_router = APIRouter(tags=["billing"])
VIEW = "billing.view"
EDIT = "billing.edit"
CANCEL = "billing.cancel"
_LIST_BOUND = 500

BILL_CANCELLED = "This bill is cancelled."
NOT_EDITABLE = "A bill loaded from the earlier system is never recalculated."


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BillEditIn(_Shape):
    """An edit of an unpaid bill (PRD #95 req. 13). ``lines`` take the shape of the bill's kind: fee lines
    (``FeeLineIn``) on a consultation bill, procedure lines (``ProcedureLineIn``) on a procedure bill.
    ``payment_head_id`` left out keeps the bill's."""

    version: int | None = None
    reason: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)
    payment_head_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    lines: list[dict[str, Any]] | None = Field(default=None, max_length=_LIST_BOUND)


class BillEditPreviewIn(_Shape):
    """The lines of an edit to preview, in the shape ``BillEditIn`` takes. The payment head is accepted and
    not used, as in the preview of a new bill: the totals do not depend on it."""

    payment_head_id: int | None = Field(default=None, ge=MIN_ID, le=MAX_ID)
    lines: list[dict[str, Any]] | None = Field(default=None, max_length=_LIST_BOUND)


class BillCancelIn(_Shape):
    """A cancel of a bill (PRD #95 req. 14)."""

    version: int | None = None
    reason: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)


def _now() -> datetime:
    """The moment of a change (one place, so a test can fix the clock)."""
    return datetime.now(UTC)


def _reason(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        raise AppError("A reason is required.", code="required", status_code=422, field="reason")
    return text


def _lines_as[Shape: BaseModel](model: type[Shape], items: Sequence[dict[str, Any]]) -> list[Shape]:
    """The request's lines read as ``model``; a refusal names the line and the field, never the value."""
    out = []
    for index, item in enumerate(items):
        try:
            out.append(model.model_validate(item))
        except AppError as exc:
            exc.field = f"lines.{index}.{exc.field}" if exc.field else f"lines.{index}"
            raise
        except ValidationError as exc:
            first = exc.errors(include_input=False)[0]
            where = ".".join(str(p) for p in first.get("loc", ()))
            raise AppError(
                str(first.get("msg", "Invalid input")),
                code="validation_error",
                status_code=422,
                field=f"lines.{index}.{where}" if where else f"lines.{index}",
            ) from None
    return out


def _active_lines(db: Session, actor: Actor, bill_id: int) -> list[BillLine]:
    return list(
        db.scalars(
            scoped(select(BillLine), BillLine, actor)
            .where(BillLine.bill_id == bill_id, BillLine.is_active.is_(True))
            .order_by(BillLine.line_no, BillLine.id)
        )
    )


def _snapshot(bill: Bill, lines: Sequence[BillLine]) -> dict[str, Any]:
    """The bill and its lines as they stand, amounts as decimal strings (JSON, never a float)."""
    return {
        "bill_number": bill.bill_number,
        "kind": bill.kind,
        "bill_date": bill.bill_date.isoformat(),
        "doctor_id": bill.doctor_id,
        "department_id": bill.department_id,
        "payment_head_id": bill.payment_head_id,
        **bills._amounts(bill),
        "status": bill.status,
        "version": bill.version,
        "edit_count": bill.edit_count,
        "edited_by": bill.edited_by,
        "edited_at": bill.edited_at.isoformat() if bill.edited_at is not None else None,
        "lines": [bills.line_out(line) for line in lines],
    }


def _answer(bill: Bill) -> dict[str, Any]:
    out = bills.bill_out(bill, created=False)
    out.pop("created")
    out["edit_count"] = bill.edit_count
    return out


def _bill_here(db: Session, actor: Actor, bill_id: int, branch_id: int) -> Bill:
    """The bill, of the actor's organisation at the active branch, locked and read afresh; 404 otherwise
    (a deactivated bill too)."""
    bill = access.bill_for_write(db, actor, bill_id, branch_id=branch_id)
    if not bill.is_active:
        raise NotFound("Record not found.")
    return bill


def _check_editable(bill: Bill) -> None:
    """Only an unpaid clinic bill of a visit that is not cancelled is edited (409 otherwise)."""
    if bill.status == rules.CANCELLED:
        raise Conflict(BILL_CANCELLED, code="bill_cancelled")
    if bill.origin != rules.CLINIC or bill.visit_id is None:
        raise Conflict(NOT_EDITABLE, code="bill_not_editable")
    rules.edit_check(bill.allocated_amount)


def _rebuilt(
    db: Session, actor: Actor, branch: Branch, bill: Bill, lines: Sequence[dict[str, Any]]
) -> tuple[bills.Desk, list[bills.Built]]:
    """The bill's new lines, built at **its own** moment and date: the rates, tax rates and discounts in
    force when it was made. The save and its preview both come here, so they give the same amounts."""
    visit = db.get(Visit, bill.visit_id)
    if visit is None:
        raise NotFound("Record not found.")
    desk = bills.Desk(branch, visit, bill.billed_at, bill.bill_date)
    if bill.kind == bills.CONSULTATION:
        return desk, bills.fee_lines(db, actor, desk, _lines_as(FeeLineIn, lines))
    if bill.kind == bills.PROCEDURE:
        return desk, bills.procedure_lines(db, actor, desk, _lines_as(ProcedureLineIn, lines))
    # Pharmacy and package bills are edited by their own features (F-12, F-15).
    raise Conflict(NOT_EDITABLE, code="bill_not_editable")


def preview_edit(db: Session, actor: Actor, bill_id: int, body: BillEditPreviewIn) -> dict[str, Any]:
    """The lines and totals the edit would store for a bill at the active branch; nothing is locked or
    written."""
    branch = access.billing_branch(db, actor)
    bill = db.scalar(
        access.patient_scoped(select(Bill), Bill, actor, branch_id=branch.id).where(
            Bill.id == bill_id, Bill.is_active.is_(True)
        )
    )
    if bill is None:
        raise NotFound("Record not found.")
    _check_editable(bill)
    patients.check_open(patients.get_visible(db, actor, bill.patient_id))
    desk, built = _rebuilt(db, actor, branch, bill, body.lines or [])
    return bills.preview_out(db, actor, desk, built)


def edit_bill(db: Session, actor: Actor, bill_id: int, body: BillEditIn) -> dict[str, Any]:
    """Edit an unpaid bill in place, keeping the earlier version (REQ-BIL-005, BR-BIL-046)."""
    branch = access.billing_branch(db, actor)
    patient = access.lock_patient_of_bill(db, actor, bill_id, branch_id=branch.id)
    bill = _bill_here(db, actor, bill_id, branch.id)
    check_version(bill, body.version)
    _check_editable(bill)
    reason = _reason(body.reason)
    patients.check_open(patient)
    _, built = _rebuilt(db, actor, branch, bill, body.lines or [])
    if "payment_head_id" in body.model_fields_set or bill.payment_head_id is None:
        head_id = bills._payment_head(db, actor, branch.id, body.payment_head_id)
    else:
        head_id = bill.payment_head_id
    totals = bills.bill_totals(db, actor, built)
    old_lines = _active_lines(db, actor, bill.id)
    old_total = bill.total
    now = _now()
    number = bill.edit_count + 1
    status = rules.status_of(totals.total, rules.ZERO, rules.ZERO, False)
    with db.begin_nested():
        db.add(
            BillVersion(
                organisation_id=bill.organisation_id,
                branch_id=bill.branch_id,
                bill_id=bill.id,
                number=number,
                snapshot=_snapshot(bill, old_lines),
                reason=reason,
            )
        )
        for line in old_lines:
            line.is_active = False
        db.flush()
        for made in built:
            made.line.bill_id = bill.id
            db.add(made.line)
        for f in fields(totals):
            setattr(bill, f.name, getattr(totals, f.name))
        settled = status == rules.PAID  # nothing to pay
        bill.status = status
        bill.settled_by = actor.user_id if settled else None
        bill.settled_at = now if settled else None
        bill.payment_head_id = head_id
        bill.edited_by = actor.user_id
        bill.edited_at = now
        bill.edit_count = number
        db.flush()
        difference = bill.total - old_total
        if difference != 0:
            ledger.post(
                db,
                actor,
                "bill_adjust",
                patient_id=bill.patient_id,
                branch_id=bill.branch_id,
                entry_date=patients.branch_today(db, actor.organisation_id, bill.branch_id, now=now),
                amount=difference,
                bill_id=bill.id,
            )
    return _answer(bill)


def cancel_bill(db: Session, actor: Actor, bill_id: int, body: BillCancelIn) -> dict[str, Any]:
    """Cancel a bill with a reason within the cancel window (REQ-BIL-005, BR-BIL-046, AC-BIL-03)."""
    reason = _reason(body.reason)
    branch = access.billing_branch(db, actor)
    now = _now()
    today = patients.branch_today(db, actor.organisation_id, branch.id, now=now)
    daylock.hold(db, branch.id, today)
    daylock.ensure_open(db, actor, branch.id, today)
    access.lock_patient_of_bill(db, actor, bill_id, branch_id=branch.id)
    bill = _bill_here(db, actor, bill_id, branch.id)
    check_version(bill, body.version)
    if bill.status == rules.CANCELLED:
        raise Conflict(BILL_CANCELLED, code="bill_cancelled")
    window = str(get_setting("billing.cancel_window", organisation_id=actor.organisation_id, db=db))
    rules.cancel_check(window, bill.bill_date, today, bill.allocated_amount - bill.refunded_amount)
    with db.begin_nested():
        bill.status = rules.CANCELLED
        bill.cancel_reason = reason
        bill.cancelled_by = actor.user_id
        bill.cancelled_at = now
        db.flush()
        record_event(
            db,
            "cancel",
            organisation_id=actor.organisation_id,
            user_id=actor.user_id,
            branch_id=bill.branch_id,
            table_name="bill",
            record_id=bill.id,
            description=f"Bill cancelled #{bill.id}",
            reason=MASK,
            ip_address=actor.ip_address,
        )
        ledger.post(
            db,
            actor,
            "bill_cancel",
            patient_id=bill.patient_id,
            branch_id=bill.branch_id,
            entry_date=today,
            amount=bill.total,
            bill_id=bill.id,
        )
    return _answer(bill)


def bill_version(db: Session, actor: Actor, bill_id: int, number: int) -> dict[str, Any]:
    """One earlier version of a bill of the actor's branches, with who, when and why; 404 otherwise."""
    bill = db.scalar(
        access.patient_scoped(select(Bill.id), Bill, actor).where(
            Bill.id == bill_id, Bill.is_active.is_(True)
        )
    )
    if bill is None:
        raise NotFound("Record not found.")
    row = db.scalar(
        scoped(select(BillVersion), BillVersion, actor).where(
            BillVersion.bill_id == bill_id, BillVersion.number == number
        )
    )
    if row is None:
        raise NotFound("Record not found.")
    name = db.scalar(
        select(AppUser.full_name).where(
            AppUser.id == row.created_by, AppUser.organisation_id == actor.organisation_id
        )
    )
    return {
        "bill_id": bill_id,
        "number": row.number,
        "reason": row.reason,
        "edited_at": row.created_at,
        "edited_by": name,
        "snapshot": row.snapshot,
    }


@changes_router.put("/billing/bills/{bill_id}")
def edit(
    bill_id: int,
    body: BillEditIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(EDIT),
    db: Session = Depends(get_db),
) -> JSONResponse:
    # Only the fields sent: a payment head left out keeps the bill's, given empty clears it.
    payload = body.model_dump(mode="json", exclude_unset=True)
    return run_once(
        db, actor, idempotency_key, f"PUT /billing/bills/{bill_id}", payload,
        lambda: edit_bill(db, actor, bill_id, body), status_code=200,
    )  # fmt: skip


@changes_router.post("/billing/bills/{bill_id}/preview")
def preview(
    bill_id: int, body: BillEditPreviewIn, actor: Actor = require(EDIT), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return preview_edit(db, actor, bill_id, body)


@changes_router.post("/billing/bills/{bill_id}/cancel")
def cancel(
    bill_id: int,
    body: BillCancelIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(CANCEL),
    db: Session = Depends(get_db),
) -> JSONResponse:
    payload = body.model_dump(mode="json", exclude_unset=True)
    return run_once(
        db, actor, idempotency_key, f"POST /billing/bills/{bill_id}/cancel", payload,
        lambda: cancel_bill(db, actor, bill_id, body), status_code=200,
    )  # fmt: skip


@changes_router.get("/billing/bills/{bill_id}/versions/{number}")
def version(
    bill_id: int, number: int, actor: Actor = require(VIEW), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return bill_version(db, actor, bill_id, number)
