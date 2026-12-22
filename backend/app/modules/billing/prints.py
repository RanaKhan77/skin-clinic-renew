"""Billing API: the print data and the print record of every F-11 print (F-11-T3; PRD #95 req. 4, 18, 19;
REQ-BIL-008, REQ-PRT-002 to REQ-PRT-008, AC-BIL-04; tech spec #95 §Architecture, Prints, §Contracts).

Until the Product Owner chooses the server PDF engine (after phase 2; Open architecture decision 1) every
F-11 print is a browser print page. This module is the server half of it: ``POST /billing/prints`` finds the
document (of the actor's branches, and its patient too: ``access.patient_scoped``; 404 otherwise), records
the copy (``printlog``), builds the print data and answers it with ``Cache-Control: no-store``. The screen
renders it with the shared print component and computes nothing.

The print data is built from **stored values only** (REQ-PRT-007): every amount, percentage, rate, name and
HSN/SAC comes from the bill and its lines as saved, so a migrated bill, a cancelled bill and a reprint are
never recalculated and a later master, setting or rate change never alters them. The only arithmetic is
the display of what was received and what is still due. The header, the paper size and the footer texts
come from ``settings.printing``; nothing is written into a page (REQ-PRT-002, REQ-PRT-003, REQ-PRT-006).

The route is a POST so a browser prefetch never records a copy. It takes no ``Idempotency-Key``: opening
the print page is itself the copy, and ``run_once`` stores the answer body, which would hold the patient's
name (inv#21). The receipt and the refund note came with F-11-T4 (from the payment, its modes and
allocations, and the refund as stored), the day close with F-11-T6 (from the figures stored at the close).
Every route declares one access rule (inv#3); there is no delete route (inv#5).
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import MAX_ID
from app.core.permissions import require
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser
from app.modules.appointments.models import Appointment
from app.modules.appointments.statuses import SCHEDULED
from app.modules.billing import access, printlog, rules
from app.modules.billing.models import (
    DOCUMENT_KINDS,
    PURPOSES,
    REOPENED,
    Bill,
    BillLine,
    DayClose,
    Payment,
    PaymentAllocation,
    PaymentModeLine,
    Refund,
)
from app.modules.files import service as files_service
from app.modules.journeys import reads as journeys
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import AppointmentType, Gender, PaymentMode
from app.modules.org.models import Department
from app.modules.patients import rules as patient_rules
from app.modules.patients import service as patients
from app.modules.patients.models import Patient, Visit
from app.modules.settings.printing import footer_texts, paper_size, print_header
from app.modules.settings.service import get_setting

API_PREFIX = "/api/v1"  # as app.main (a router cannot import the app that includes it)
prints_router = APIRouter(tags=["billing"])

PRINT = "billing.print"
COMPUTER_GENERATED = "This is a computer-generated document."
NOT_AVAILABLE = "This print is not available yet."
NO_BILLS = "This visit has no bill to print."

TITLES = {
    "consultation_bill": "OP / CONSULTATION BILL",
    "procedure_bill": "PROCEDURE BILL",
    "consolidated_bill": "CONSOLIDATED BILL",
    "receipt": "PAYMENT RECEIPT",
    "refund_note": "REFUND NOTE",
    "day_close": "DAY CLOSE",
}
RECEIVED_WITH_THANKS = "Received with thanks the sum of"
ON_ACCOUNT = "On account"
NO_MARKS: dict[str, Any] = {"cancelled": None, "edited_on": None}
# The bill kind (the category's locked code) each bill print shows.
BILL_KIND = {"consultation_bill": "consultation", "procedure_bill": "procedure"}
CONSULTATION_ITEMS = ("registration", "consultation")
PROCEDURE_ITEMS = ("procedure", "package")
PERCENT = Decimal("0.001")


class PrintIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[
        "consultation_bill", "procedure_bill", "consolidated_bill", "receipt", "refund_note", "day_close"
    ]
    id: int = Field(ge=1, le=MAX_ID)
    purpose: Literal["print", "download"]


@dataclass
class Document:
    """A document found for the actor: where it belongs (the print record's branch), its id as the record
    counts it, and how to build its data once the copy number is known."""

    document_id: int
    branch_id: int
    build: Callable[[int], dict[str, Any]]


# --- Small readers -------------------------------------------------------------------------------------


def _percent(value: Decimal) -> str:
    return format(Decimal(value).quantize(PERCENT), "f")


def _quantity(value: Decimal) -> str:
    return format(Decimal(value).normalize(), "f")


def _nonzero(value: Decimal) -> str | None:
    """A stored amount as text, or ``None`` when it is zero (the round-off and the cess are printed only
    when there is one)."""
    return None if value == 0 else rules.money_text(value)


def _local(at: datetime, zone: str) -> datetime:
    return (at if at.tzinfo is not None else at.replace(tzinfo=UTC)).astimezone(ZoneInfo(zone))


def _people(db: Session, actor: Actor, ids: set[int | None]) -> dict[int | None, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.execute(
        select(AppUser.id, AppUser.full_name).where(
            AppUser.id.in_(wanted), AppUser.organisation_id == actor.organisation_id
        )
    )
    return {uid: name for uid, name in rows}


def _name(db: Session, model: Any, value: int | None) -> str | None:
    return db.scalar(select(model.name).where(model.id == value)) if value is not None else None


def _stamp(name: str | None, at: datetime | None, zone: str) -> dict[str, Any] | None:
    """Who and when, in the branch's wall clock so the printed date and time belong together whatever
    the browser's zone (as the OP slip)."""
    if name is None and at is None:
        return None
    local = _local(at, zone) if at is not None else None
    return {
        "name": name,
        "date": local.date().isoformat() if local else None,
        "time": local.strftime("%H:%M") if local else None,
    }


# --- The blocks every bill print shares ------------------------------------------------------------------


def _header(db: Session, organisation_id: int, branch_id: int, kind: str) -> dict[str, Any]:
    clinic_type = get_setting("org.clinic_type", organisation_id=organisation_id, db=db)
    return {
        "header": asdict(print_header(db, organisation_id=organisation_id, branch_id=branch_id)),
        "clinic_type": str(clinic_type) if clinic_type else None,
        "paper_size": paper_size(db, organisation_id, kind),
    }


def _footer(db: Session, organisation_id: int) -> dict[str, Any]:
    texts = footer_texts(db, organisation_id)
    return {
        "declaration": texts.declaration,
        "terms": texts.terms,
        "computer_generated": COMPUTER_GENERATED,
    }


def _patient_block(db: Session, patient: Patient, on: date) -> dict[str, Any]:
    return {
        "id": patient.id,
        "patient_number": patient.patient_number,
        "title": patient.title,
        "full_name": patient.full_name,
        "age": patient_rules.age_on(patient.date_of_birth, on),
        "gender": _name(db, Gender, patient.gender_id),
        "mobile": patient.mobile,
        "address": patient.address,
    }


def _line_block(line: BillLine, journey_names: dict[int, str]) -> dict[str, Any]:
    gst = line.cgst + line.sgst + line.igst
    return {
        "no": line.line_no,
        "item_kind": line.item_kind,
        "name": line.item_name,
        "hsn_sac": line.hsn_sac,
        "clinical_type": line.clinical_type,
        "comment": line.comment,
        "journey": journey_names.get(line.journey_id) if line.journey_id is not None else None,
        "corporate_discount_name": line.corporate_discount_name,
        "entry_mode": line.entry_mode,
        "rate": rules.money_text(line.rate),
        "quantity": _quantity(line.quantity),
        "gross": rules.money_text(line.gross),
        "discount": rules.money_text(line.discount),
        "after_discount": rules.money_text(line.gross - line.discount),
        "taxable": rules.money_text(line.taxable),
        "cgst_pct": _percent(line.cgst_pct),
        "sgst_pct": _percent(line.sgst_pct),
        "igst_pct": _percent(line.igst_pct),
        "cess_pct": _percent(line.cess_pct),
        "gst_pct": _percent(line.cgst_pct + line.sgst_pct + line.igst_pct),
        "cgst": rules.money_text(line.cgst),
        "sgst": rules.money_text(line.sgst),
        "igst": rules.money_text(line.igst),
        "cess": rules.money_text(line.cess),
        "gst_amount": rules.money_text(gst),
        "amount": rules.money_text(line.amount),
    }


def _lines_of(db: Session, actor: Actor, bill_ids: list[int]) -> list[BillLine]:
    return list(
        db.scalars(
            scoped(select(BillLine), BillLine, actor)
            .where(BillLine.bill_id.in_(bill_ids), BillLine.is_active.is_(True))
            .order_by(BillLine.bill_id, BillLine.line_no)
        )
    )


def _journey_names(db: Session, actor: Actor, lines: list[BillLine]) -> dict[int, str]:
    return journeys.labels(db, actor, {line.journey_id for line in lines if line.journey_id is not None})


def _totals(bill: Bill, lines: list[BillLine]) -> dict[str, Any]:
    """The bill's stored totals as printed (§10.1.2 Totals): nothing is recomputed from the rates."""
    non_taxable = sum(
        (
            line.taxable
            for line in lines
            if line.cgst_pct + line.sgst_pct + line.igst_pct + line.cess_pct == 0
        ),
        Decimal(0),
    )
    groups: dict[tuple[Decimal, Decimal, Decimal], dict[str, Decimal]] = {}
    for line in lines:
        key = (line.cgst_pct, line.sgst_pct, line.cess_pct)
        group = groups.setdefault(key, {"taxable": Decimal(0), "cgst": Decimal(0), "sgst": Decimal(0)})
        group["taxable"] += line.taxable
        group["cgst"] += line.cgst
        group["sgst"] += line.sgst
    return {
        "total_rate": rules.money_text(bill.gross),
        "total_discount": rules.money_text(bill.discount),
        "non_taxable": rules.money_text(non_taxable),
        "taxable": rules.money_text(bill.taxable),
        "cgst": rules.money_text(bill.cgst),
        "sgst": rules.money_text(bill.sgst),
        "igst": rules.money_text(bill.igst),
        "total_gst": rules.money_text(bill.cgst + bill.sgst + bill.igst),
        "cess": _nonzero(bill.cess),
        "net": rules.money_text(bill.net),
        "round_off": _nonzero(bill.round_off),
        "total": rules.money_text(bill.total),
        "tax_rows": [
            {
                "cgst_pct": _percent(cgst_pct),
                "sgst_pct": _percent(sgst_pct),
                "cess_pct": _percent(cess_pct) if cess_pct else None,
                "taxable": rules.money_text(group["taxable"]),
                "cgst": rules.money_text(group["cgst"]),
                "sgst": rules.money_text(group["sgst"]),
            }
            for (cgst_pct, sgst_pct, cess_pct), group in groups.items()
        ],
    }


def _payment_block(db: Session, actor: Actor, bill: Bill) -> dict[str, Any]:
    """What was received on the bill, by payment and mode, and what is still due (§10.1.1 Payment)."""
    allocations = db.execute(
        scoped(select(PaymentAllocation, Payment), PaymentAllocation, actor)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .where(PaymentAllocation.bill_id == bill.id, PaymentAllocation.is_active.is_(True))
        .order_by(PaymentAllocation.id)
    ).all()
    payments: list[dict[str, Any]] = []
    for allocation, payment in allocations:
        modes = db.execute(
            select(PaymentMode.name, PaymentModeLine.amount)
            .join(PaymentMode, PaymentMode.id == PaymentModeLine.payment_mode_id)
            .where(PaymentModeLine.payment_id == payment.id, PaymentModeLine.is_active.is_(True))
            .order_by(PaymentModeLine.id)
        ).all()
        payments.append(
            {
                # A payment may be applied to one bill more than once (on-account money applied later):
                # each allocation is its own row (review 7905299677 F1).
                "allocation_id": allocation.id,
                "receipt_number": payment.receipt_number,
                "date": payment.paid_on.isoformat(),
                "applied": rules.money_text(allocation.amount),
                "payment_amount": rules.money_text(payment.amount),
                # The whole payment went to this bill: the page prints each mode with its amount.
                "whole": allocation.amount == payment.amount,
                "modes": [{"mode": name, "amount": rules.money_text(amount)} for name, amount in modes],
            }
        )
    refunds = db.execute(
        select(Refund, PaymentMode.name)
        .join(PaymentMode, PaymentMode.id == Refund.payment_mode_id)
        .where(Refund.bill_id == bill.id, Refund.organisation_id == actor.organisation_id)
        .order_by(Refund.id)
    ).all()
    received = bill.allocated_amount - bill.refunded_amount
    cancelled = bill.status == rules.CANCELLED
    due = Decimal(0) if cancelled else max(bill.total - received, Decimal(0))
    return {
        "status": bill.status,
        "received": rules.money_text(received),
        "balance_due": rules.money_text(due),
        "payments": payments,
        "refunds": [
            {
                "refund_number": refund.refund_number,
                "date": refund.refunded_on.isoformat(),
                "amount": rules.money_text(refund.amount),
                "mode": mode,
            }
            for refund, mode in refunds
        ],
    }


def _next_appointment(db: Session, actor: Actor, bill: Bill, zone: str) -> dict[str, Any] | None:
    found = db.scalar(
        scoped(select(Appointment), Appointment, actor, branch_id=bill.branch_id)
        .where(
            Appointment.patient_id == bill.patient_id,
            Appointment.status == SCHEDULED,
            Appointment.is_active.is_(True),
            Appointment.starts_at > datetime.now(UTC),
        )
        .order_by(Appointment.starts_at)
        .limit(1)
    )
    if found is None:
        return None
    local = _local(found.starts_at, zone)
    return {
        "date": local.date().isoformat(),
        "time": local.strftime("%H:%M"),
        "doctor": _name(db, Doctor, found.doctor_id),
    }


# --- The consultation and procedure bills --------------------------------------------------------------


def _bill_data(db: Session, actor: Actor, kind: str, bill: Bill, copy_number: int) -> dict[str, Any]:
    org = bill.organisation_id
    zone = patients.branch_zone(db, org, bill.branch_id)
    patient = patients.get_visible(db, actor, bill.patient_id)
    visit = (
        db.scalar(scoped(select(Visit), Visit, actor).where(Visit.id == bill.visit_id))
        if bill.visit_id is not None
        else None
    )
    lines = _lines_of(db, actor, [bill.id])
    names = _journey_names(db, actor, lines)
    cancelled = bill.status == rules.CANCELLED
    saved_by, saved_at = bill.created_by, bill.billed_at
    if bill.edit_count > 0 and bill.edited_by is not None:
        saved_by, saved_at = bill.edited_by, bill.edited_at or bill.billed_at
    people = _people(db, actor, {bill.created_by, saved_by, bill.settled_by})
    local_visit = _local(visit.visited_at, zone) if visit is not None else None
    data: dict[str, Any] = {
        "kind": kind,
        "title": TITLES[kind],
        "document_id": bill.id,
        "copy_number": copy_number,
        "duplicate": copy_number > 1,
        **_header(db, org, bill.branch_id, kind),
        "patient": _patient_block(db, patient, bill.bill_date),
        "visit": {
            "visit_number": visit.visit_number if visit is not None else None,
            "date": local_visit.date().isoformat() if local_visit else None,
            "time": local_visit.strftime("%H:%M") if local_visit else None,
            "department": _name(db, Department, visit.department_id if visit else bill.department_id),
            "doctor": _name(db, Doctor, bill.doctor_id),
            "visit_type": _name(db, AppointmentType, visit.appointment_type_id if visit else None),
        },
        "bill": {
            "bill_number": bill.bill_number,
            "bill_date": bill.bill_date.isoformat(),
            "origin": bill.origin,
        },
        "lines": [_line_block(line, names) for line in lines],
        "totals": _totals(bill, lines),
        "total_in_words": rules.amount_in_words(bill.total),
        "payment": _payment_block(db, actor, bill),
        "marks": {
            "duplicate": copy_number > 1,
            "cancelled": {
                "reason": bill.cancel_reason,
                "date": _local(bill.cancelled_at, zone).date().isoformat() if bill.cancelled_at else None,
            }
            if cancelled
            else None,
            "edited_on": _local(bill.edited_at, zone).date().isoformat()
            if bill.edit_count > 0 and bill.edited_at is not None
            else None,
        },
        "footer": {
            **_footer(db, org),
            "prepared_by": _stamp(people.get(bill.created_by), bill.billed_at, zone),
            "billed_by": _stamp(people.get(saved_by), saved_at, zone),
            "settled_by": _stamp(people.get(bill.settled_by), bill.settled_at, zone)
            if bill.settled_by is not None or bill.settled_at is not None
            else None,
        },
    }
    if kind == "consultation_bill":
        data["next_appointment"] = _next_appointment(db, actor, bill, zone)
    return data


def _bill_document(db: Session, actor: Actor, kind: str, document_id: int) -> Document:
    bill = db.scalar(
        access.patient_scoped(select(Bill), Bill, actor).where(
            Bill.id == document_id, Bill.kind == BILL_KIND[kind], Bill.is_active.is_(True)
        )
    )
    if bill is None:
        raise NotFound("Record not found.")
    return Document(bill.id, bill.branch_id, lambda copy: _bill_data(db, actor, kind, bill, copy))


# --- The consolidated bill of a visit --------------------------------------------------------------------


def _charge(fee_lines: list[BillLine], item_kind: str) -> str:
    """The stored charge (before tax) of the visit's registration or consultation lines."""
    return (
        rules.money_text(sum((line.taxable for line in fee_lines if line.item_kind == item_kind), Decimal(0)))
        or ""
    )


def _consolidated_data(
    db: Session, actor: Actor, visit: Visit, patient: Patient, bills: list[Bill], copy_number: int
) -> dict[str, Any]:
    org = visit.organisation_id
    zone = patients.branch_zone(db, org, visit.branch_id)
    lines = _lines_of(db, actor, [b.id for b in bills])
    names = _journey_names(db, actor, lines)
    numbers = {b.id: b.bill_number for b in bills}
    blocks = [(line, {**_line_block(line, names), "bill_number": numbers[line.bill_id]}) for line in lines]
    consultation = [block for line, block in blocks if line.item_kind in CONSULTATION_ITEMS]
    procedure = [(line, block) for line, block in blocks if line.item_kind in PROCEDURE_ITEMS]
    pharmacy = [block for line, block in blocks if line.item_kind == "medicine"]
    fee_lines = [line for line in lines if line.item_kind in CONSULTATION_ITEMS]
    total = sum((b.total for b in bills), Decimal(0))
    received = sum((b.allocated_amount - b.refunded_amount for b in bills), Decimal(0))
    local_visit = _local(visit.visited_at, zone)
    return {
        "kind": "consolidated_bill",
        "title": TITLES["consolidated_bill"],
        "document_id": visit.id,
        "copy_number": copy_number,
        "duplicate": copy_number > 1,
        **_header(db, org, visit.branch_id, "consolidated_bill"),
        "patient": _patient_block(db, patient, local_visit.date()),
        "date": local_visit.date().isoformat(),
        "visit": {"visit_number": visit.visit_number},
        "consultation": {
            "visit_type": _name(db, AppointmentType, visit.appointment_type_id),
            "department": _name(db, Department, visit.department_id),
            "doctor": _name(db, Doctor, visit.doctor_id),
            "registration_charge": _charge(fee_lines, "registration"),
            "consultation_charge": _charge(fee_lines, "consultation"),
            "cgst": rules.money_text(sum((line.cgst for line in fee_lines), Decimal(0))),
            "sgst": rules.money_text(sum((line.sgst for line in fee_lines), Decimal(0))),
            "lines": consultation,
        },
        "procedures": {
            "lines": [block for _, block in procedure],
            "total_discount": rules.money_text(sum((line.discount for line, _ in procedure), Decimal(0))),
        },
        "pharmacy": {"lines": pharmacy},
        "bills": [
            {"bill_number": b.bill_number, "kind": b.kind, "total": rules.money_text(b.total)} for b in bills
        ],
        "round_off": _nonzero(sum((b.round_off for b in bills), Decimal(0))),
        "total_to_pay": rules.money_text(total),
        "received": rules.money_text(received),
        "balance_due": rules.money_text(max(total - received, Decimal(0))),
        "total_in_words": rules.amount_in_words(total),
        "marks": {"duplicate": copy_number > 1, "cancelled": None, "edited_on": None},
        "footer": _footer(db, org),
    }


def _consolidated_document(db: Session, actor: Actor, kind: str, document_id: int) -> Document:
    visit = db.scalar(access.patient_scoped(select(Visit), Visit, actor).where(Visit.id == document_id))
    if visit is None:
        raise NotFound("Record not found.")
    patient = patients.get_visible(db, actor, visit.patient_id)
    bills = list(
        db.scalars(
            scoped(select(Bill), Bill, actor)
            .where(
                Bill.visit_id == visit.id,
                Bill.is_active.is_(True),
                Bill.status != rules.CANCELLED,
            )
            .order_by(Bill.id)
        )
    )
    if not bills:
        raise Conflict(NO_BILLS, code="no_bills_to_print")
    return Document(
        visit.id,
        visit.branch_id,
        lambda copy: _consolidated_data(db, actor, visit, patient, bills, copy),
    )


# --- The payment receipt and the refund note (F-11-T4) ------------------------------------------------------


def _receipt_data(
    db: Session, actor: Actor, payment: Payment, patient: Patient, copy_number: int
) -> dict[str, Any]:
    """The receipt of a payment (Master PRD §10.1.5) from the stored payment, its modes and allocations.

    Each bill settled shows the amount applied and the bill's balance just after that allocation: its total
    less what it had received by then (its allocations up to this one, less the refunds recorded before it),
    so a reprint after a later payment shows what this payment left, never today's balance.

    The order is the one the money was applied in under the bill's lock: allocations by id (taken at the
    insert), refunds against them by ``created_at`` (``payments.applied_at``). A refund and an allocation of
    one bill never share that value when the service wrote them; if loaded rows do, the refund counts as the
    later one, since money is received before it is returned."""
    org = payment.organisation_id
    zone = patients.branch_zone(db, org, payment.branch_id)
    modes = db.execute(
        select(PaymentModeLine, PaymentMode.name)
        .join(PaymentMode, PaymentMode.id == PaymentModeLine.payment_mode_id)
        .where(PaymentModeLine.payment_id == payment.id, PaymentModeLine.is_active.is_(True))
        .order_by(PaymentModeLine.id)
    ).all()
    allocations = db.execute(
        select(PaymentAllocation, Bill)
        .join(Bill, Bill.id == PaymentAllocation.bill_id)
        .where(PaymentAllocation.payment_id == payment.id, PaymentAllocation.is_active.is_(True))
        .order_by(PaymentAllocation.id)
    ).all()
    bills: list[dict[str, Any]] = []
    last: dict[int, Decimal] = {}
    for allocation, bill in allocations:
        applied = db.scalar(
            select(func.coalesce(func.sum(PaymentAllocation.amount), 0)).where(
                PaymentAllocation.bill_id == bill.id,
                PaymentAllocation.is_active.is_(True),
                PaymentAllocation.id <= allocation.id,
            )
        )
        returned = db.scalar(
            select(func.coalesce(func.sum(Refund.amount), 0)).where(
                Refund.bill_id == bill.id,
                Refund.is_active.is_(True),
                Refund.created_at < allocation.created_at,
            )
        )
        after = max(bill.total - (Decimal(applied or 0) - Decimal(returned or 0)), Decimal(0))
        last[bill.id] = after
        bills.append(
            {
                "allocation_id": allocation.id,
                "bill_number": bill.bill_number,
                "bill_date": bill.bill_date.isoformat(),
                "allocated_on": allocation.allocated_on.isoformat(),
                "applied": rules.money_text(allocation.amount),
                "balance_after": rules.money_text(after),
            }
        )
    numbers = list(dict.fromkeys(bill.bill_number for _, bill in allocations))
    people = _people(db, actor, {payment.created_by})
    local = _local(payment.paid_at, zone)
    return {
        "kind": "receipt",
        "title": TITLES["receipt"],
        "document_id": payment.id,
        "copy_number": copy_number,
        "duplicate": copy_number > 1,
        **_header(db, org, payment.branch_id, "receipt"),
        "receipt": {
            "receipt_number": payment.receipt_number,
            "date": payment.paid_on.isoformat(),
            "time": local.strftime("%H:%M"),
        },
        "received_with_thanks": f"{RECEIVED_WITH_THANKS} {rules.amount_in_words(payment.amount)}",
        "total_in_words": rules.amount_in_words(payment.amount),
        "patient": _patient_block(db, patient, payment.paid_on),
        "description": f"Bills settled: {', '.join(numbers)}" if numbers else ON_ACCOUNT,
        "modes": [
            {"mode": name, "amount": rules.money_text(line.amount), "reference": line.reference}
            for line, name in modes
        ],
        "amount": rules.money_text(payment.amount),
        "bills": bills,
        "balance_after": rules.money_text(sum(last.values(), Decimal(0))),
        "on_account": rules.money_text(payment.amount - payment.allocated_amount),
        "received_by": _stamp(people.get(payment.created_by), payment.paid_at, zone),
        "marks": {"duplicate": copy_number > 1, **NO_MARKS},
        "footer": _footer(db, org),
    }


def _receipt_document(db: Session, actor: Actor, kind: str, document_id: int) -> Document:
    payment = db.scalar(
        access.patient_scoped(select(Payment), Payment, actor).where(
            Payment.id == document_id, Payment.is_active.is_(True)
        )
    )
    if payment is None:
        raise NotFound("Record not found.")
    patient = patients.get_visible(db, actor, payment.patient_id)
    return Document(
        payment.id, payment.branch_id, lambda copy: _receipt_data(db, actor, payment, patient, copy)
    )


def _refund_data(
    db: Session, actor: Actor, refund: Refund, bill: Bill, patient: Patient, copy_number: int
) -> dict[str, Any]:
    """The refund note (Master PRD §10.1.7), in the receipt's layout: the original bill, the amount in figures
    and words, the reason, the mode and who approved it, as stored."""
    org = refund.organisation_id
    zone = patients.branch_zone(db, org, refund.branch_id)
    people = _people(db, actor, {refund.approved_by})
    local = _local(refund.refunded_at, zone)
    return {
        "kind": "refund_note",
        "title": TITLES["refund_note"],
        "document_id": refund.id,
        "copy_number": copy_number,
        "duplicate": copy_number > 1,
        **_header(db, org, refund.branch_id, "refund_note"),
        "refund": {
            "refund_number": refund.refund_number,
            "date": refund.refunded_on.isoformat(),
            "time": local.strftime("%H:%M"),
        },
        "patient": _patient_block(db, patient, refund.refunded_on),
        "bill": {
            "bill_number": bill.bill_number,
            "bill_date": bill.bill_date.isoformat(),
            "total": rules.money_text(bill.total),
        },
        "amount": rules.money_text(refund.amount),
        "total_in_words": rules.amount_in_words(refund.amount),
        "reason": refund.reason,
        "mode": _name(db, PaymentMode, refund.payment_mode_id),
        "reference": refund.reference,
        "approved_by": _stamp(people.get(refund.approved_by), refund.refunded_at, zone),
        "marks": {"duplicate": copy_number > 1, **NO_MARKS},
        "footer": _footer(db, org),
    }


def _refund_document(db: Session, actor: Actor, kind: str, document_id: int) -> Document:
    found = db.execute(
        access.patient_scoped(select(Refund, Bill), Refund, actor)
        .join(Bill, Bill.id == Refund.bill_id)
        .where(Refund.id == document_id, Refund.is_active.is_(True))
    ).first()
    if found is None:
        raise NotFound("Record not found.")
    refund, bill = found
    patient = patients.get_visible(db, actor, refund.patient_id)
    return Document(
        refund.id, refund.branch_id, lambda copy: _refund_data(db, actor, refund, bill, patient, copy)
    )


# --- The day close (F-11-T6) ------------------------------------------------------------------------------


def _day_close_data(db: Session, actor: Actor, row: DayClose, copy_number: int) -> dict[str, Any]:
    """The day close (Master PRD §10.1.7) from the figures stored when the day was closed: never worked out
    again, so a later change of a master or a new payment does not alter it. A reopened close prints
    REOPENED with its reason and the day it was reopened."""
    org = row.organisation_id
    zone = patients.branch_zone(db, org, row.branch_id)
    people = _people(db, actor, {row.created_by})
    parts = row.by_mode

    def named(block: str, name: str) -> list[dict[str, Any]]:
        return [{name: part[name], "amount": part["amount"]} for part in parts.get(block, [])]

    reopened = None
    if row.status == REOPENED and row.reopened_at is not None:
        reopened = {
            "reason": row.reopen_reason,
            "date": _local(row.reopened_at, zone).date().isoformat(),
        }
    return {
        "kind": "day_close",
        "title": TITLES["day_close"],
        "document_id": row.id,
        "copy_number": copy_number,
        "duplicate": copy_number > 1,
        **_header(db, org, row.branch_id, "day_close"),
        "day": {"date": row.business_date.isoformat(), "status": row.status},
        "opening_cash": rules.money_text(row.opening_cash),
        "opening_source": row.opening_source,
        "collections": named("collections", "mode"),
        "collected": rules.money_text(row.collected),
        "refunds": named("refunds", "mode"),
        "refunded": rules.money_text(row.refunded),
        "expenses_by_head": named("expenses_by_head", "head"),
        "expenses_by_mode": named("expenses", "mode"),
        "expenses": rules.money_text(row.expenses),
        "expected_cash": rules.money_text(row.expected_cash),
        "counted_cash": rules.money_text(row.counted_cash),
        "difference": rules.money_text(row.difference),
        "difference_reason": row.difference_reason,
        "closed_by": _stamp(people.get(row.created_by), row.created_at, zone),
        "marks": {"duplicate": copy_number > 1, **NO_MARKS, "reopened": reopened},
        "footer": _footer(db, org),
    }


def _day_close_document(db: Session, actor: Actor, kind: str, document_id: int) -> Document:
    row = db.scalar(
        scoped(select(DayClose), DayClose, actor).where(
            DayClose.id == document_id, DayClose.is_active.is_(True)
        )
    )
    if row is None:
        raise NotFound("Record not found.")
    return Document(row.id, row.branch_id, lambda copy: _day_close_data(db, actor, row, copy))


# The prints of F-11, by kind.
LOADERS: dict[str, Callable[[Session, Actor, str, int], Document]] = {
    "consultation_bill": _bill_document,
    "procedure_bill": _bill_document,
    "consolidated_bill": _consolidated_document,
    "receipt": _receipt_document,
    "refund_note": _refund_document,
    "day_close": _day_close_document,
}


def _logo_link(db: Session, actor: Actor, branch_id: int) -> dict[str, Any]:
    """The signed, expiring link of the clinic logo, issued by the server (the browser of a user without
    ``files.view`` cannot ask for it), as the shell's branding does; none when no logo is set or it was
    deactivated."""
    none: dict[str, Any] = {"logo_url": None, "logo_expires_in": None}
    header = print_header(db, organisation_id=actor.organisation_id, branch_id=branch_id)
    if header.logo_file_id is None:
        return none
    link_actor = Actor(user_id=actor.user_id, organisation_id=actor.organisation_id, all_branches=True)
    try:
        link = files_service.issue_link(
            db, link_actor, header.logo_file_id, variant="view", api_prefix=API_PREFIX
        )
    except NotFound:
        return none
    return {"logo_url": link.url, "logo_expires_in": link.expires_in}


def make(db: Session, actor: Actor, kind: str, document_id: int, purpose: str) -> dict[str, Any]:
    """Find the document, record the copy and answer its print data (the caller commits). An unknown or
    unbuilt print is refused before anything is recorded."""
    loader = LOADERS.get(kind)
    if kind not in DOCUMENT_KINDS or purpose not in PURPOSES or loader is None:
        raise AppError(NOT_AVAILABLE, code="invalid_value", status_code=422, field="kind")
    document = loader(db, actor, kind, document_id)
    # ``issue_link`` commits, so the link is issued before anything is recorded: a failure leaves no
    # half-recorded copy (review F3).
    logo = _logo_link(db, actor, document.branch_id)
    copy_number = printlog.record_print(db, actor, kind, document.document_id, document.branch_id, purpose)
    data = document.build(copy_number)
    data["header"].update(logo)
    return data


@prints_router.post("/billing/prints")
def print_data(body: PrintIn, actor: Actor = require(PRINT), db: Session = Depends(get_db)) -> JSONResponse:
    data = make(db, actor, body.kind, body.id, body.purpose)
    db.commit()
    return JSONResponse(jsonable_encoder(data), headers={"Cache-Control": "no-store"})
