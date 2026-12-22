"""Expenses, the day's figures, the day close and its reopen (F-11-T6; task #101; Master PRD F-11-T05; PRD #95
req. 17; REQ-BIL-006; PO decision 6; Open architecture decisions 11, 15, 17; tech spec #95 §Architecture, Day
close and the day lock, §Contracts routes).

- *Expenses* (``billing.expenses``) are dated today at the active clinic branch, with a head of the Expense
  heads master and a payment mode. One is edited, or removed (deactivated with a reason, never deleted,
  inv#5), while **its own day** is open, so a reopened day can be put right.
- *The day's figures* are worked out from the rows by their business dates on the branch's calendar
  (``paid_on``, ``refunded_on``, ``spent_on``), never by when a row was written: collections by mode (the mode
  lines of the day's payments; applying on-account money later moves no cash and is no collection), refunds
  by mode, expenses by head and by mode, and ``expected = opening + cash collected − cash refunds − cash
  expenses``, Cash being the locked mode.
- *Close* (``billing.dayclose``): today or an earlier day; the day lock **exclusive**, so it waits for the
  money writes in flight and the later ones see it; no active close (409 ``day_already_closed``); no earlier
  day with money activity left open (409 ``earlier_day_open``, naming it); the opening cash entered while
  ``billing.opening_cash_entry`` is on, else carried from the latest active close before the day; every
  figure recomputed under the lock and stored; a reason when the counted cash differs.
- *Reopen* (``billing.dayclose.reopen``): a reason, the day lock exclusive, then the close ``FOR UPDATE``. The
  row stays as history; the next close adds a new one.
- Lock order, as every billing write: the day lock first. A close and a reopen hold it exclusive and never
  wait for a patient, bill or payment row.
- Rows loaded by the migration (F-22) are part of a day's figures, but are no reason to call an earlier day
  open: their days belong to the earlier system.
- Write answers carry ids, dates, statuses, amounts (decimal strings) and ``version``, never a reason or a
  note (inv#21): ``run_once`` stores them. Every route declares one access rule (inv#3); every write takes an
  ``Idempotency-Key``; there is no delete route (inv#5).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import ColumnElement, and_, func, select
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
from app.modules.billing import access, daylock, payments, rules
from app.modules.billing.bills import MONEY_MAX
from app.modules.billing.models import (
    CLOSED,
    REOPENED,
    Bill,
    DayClose,
    Expense,
    Payment,
    PaymentModeLine,
    Refund,
)
from app.modules.billing.schemas import MoneyText
from app.modules.masters.models.billing import ExpenseHead
from app.modules.masters.models.lists import PaymentMode
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.patients.schemas import PlainText
from app.modules.settings.service import get_setting

dayclose_router = APIRouter(tags=["billing"])
VIEW = "billing.view"
EXPENSES = "billing.expenses"
CLOSE = "billing.dayclose"
REOPEN = "billing.dayclose.reopen"
CASH = "cash"  # the system code of the locked payment mode
ENTERED = "entered"
CARRIED = "carried"


# --- Request shapes ---------------------------------------------------------------------------------------


def _id() -> Any:
    return Field(default=None, ge=MIN_ID, le=MAX_ID)


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExpenseIn(_Shape):
    """A petty expense of today: its head, amount (a decimal string), payment mode and note."""

    expense_head_id: int | None = _id()
    amount: MoneyText | None = None
    payment_mode_id: int | None = _id()
    note: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)


class ExpenseEditIn(ExpenseIn):
    """An edit of an expense; a field left out keeps its value."""

    version: int | None = None


class ExpenseRemoveIn(_Shape):
    version: int | None = None
    reason: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)


class CloseIn(_Shape):
    """The close of a day: ``opening_cash`` only while it is entered (``billing.opening_cash_entry``)."""

    day: date | None = Field(default=None, alias="date")
    opening_cash: MoneyText | None = None
    counted_cash: MoneyText | None = None
    difference_reason: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)


class ReopenIn(_Shape):
    version: int | None = None
    reason: PlainText | None = Field(default=None, max_length=rules.REASON_MAX)


def _refuse(message: str, field: str | None, code: str = "invalid_value") -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


def _reason(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        raise _refuse("A reason is required.", "reason", "required")
    return text


def _now() -> datetime:
    """The moment of a change (one place, so a test can fix the clock)."""
    return datetime.now(UTC)


# --- Expenses ---------------------------------------------------------------------------------------------


def _master(db: Session, actor: Actor, model: Any, row_id: int | None, field: str, label: str) -> int:
    """The id of an active row of the organisation's master (422 otherwise)."""
    if row_id is None:
        raise _refuse(f"Choose the {label}.", field, "required")
    found: int | None = db.scalar(
        scoped(select(model.id), model, actor).where(model.id == row_id, model.is_active.is_(True))
    )
    if found is None:
        raise _refuse(f"Choose the {label} from the list.", field)
    return found


def _head(db: Session, actor: Actor, row_id: int | None) -> int:
    return _master(db, actor, ExpenseHead, row_id, "expense_head_id", "expense head")


def _mode(db: Session, actor: Actor, row_id: int | None) -> int:
    return _master(db, actor, PaymentMode, row_id, "payment_mode_id", "payment mode")


def _amount(value: Decimal | None) -> Decimal:
    if value is None:
        raise _refuse("Enter the amount of the expense.", "amount", "required")
    if value <= 0:
        raise _refuse("The amount must be more than 0.", "amount")
    return rules.paise(value)


def expense_out(row: Expense) -> dict[str, Any]:
    """An expense in a write answer (never its note or a reason)."""
    return {
        "id": row.id,
        "spent_on": row.spent_on,
        "expense_head_id": row.expense_head_id,
        "payment_mode_id": row.payment_mode_id,
        "amount": rules.money_text(row.amount),
        "is_active": row.is_active,
        "version": row.version,
    }


def create_expense(db: Session, actor: Actor, body: ExpenseIn) -> dict[str, Any]:
    """Record an expense of today at the active branch (201)."""
    till = payments.open_till(db, actor)
    row = Expense(
        organisation_id=actor.organisation_id,
        branch_id=till.branch.id,
        expense_head_id=_head(db, actor, body.expense_head_id),
        spent_on=till.on,
        amount=_amount(body.amount),
        payment_mode_id=_mode(db, actor, body.payment_mode_id),
        note=body.note or None,
    )
    with db.begin_nested():
        db.add(row)
        db.flush()
    return expense_out(row)


def _expense_for_write(db: Session, actor: Actor, expense_id: int, version: int | None) -> Expense:
    """An active expense at the active branch, its own day held (shared) and open, then the row locked and
    read afresh and its ``version`` checked."""
    branch = access.billing_branch(db, actor)
    query = scoped(select(Expense), Expense, actor, branch_id=branch.id).where(
        Expense.id == expense_id, Expense.is_active.is_(True)
    )
    found = db.scalar(query)
    if found is None:
        raise NotFound("Record not found.")
    # The date of an expense never changes, so the day read before the lock is the day of the expense.
    daylock.hold(db, branch.id, found.spent_on)
    daylock.ensure_open(db, actor, branch.id, found.spent_on)
    row = db.scalar(query.with_for_update(of=Expense).execution_options(populate_existing=True))
    if row is None:
        raise NotFound("Record not found.")
    check_version(row, version)
    return row


def edit_expense(db: Session, actor: Actor, expense_id: int, body: ExpenseEditIn) -> dict[str, Any]:
    """Change an expense while its day is open; a head or mode kept as it is may have been retired since."""
    row = _expense_for_write(db, actor, expense_id, body.version)
    sent = body.model_fields_set
    with db.begin_nested():
        if "expense_head_id" in sent and body.expense_head_id != row.expense_head_id:
            row.expense_head_id = _head(db, actor, body.expense_head_id)
        if "payment_mode_id" in sent and body.payment_mode_id != row.payment_mode_id:
            row.payment_mode_id = _mode(db, actor, body.payment_mode_id)
        if "amount" in sent:
            row.amount = _amount(body.amount)
        if "note" in sent:
            row.note = body.note or None
        db.flush()
    return expense_out(row)


def remove_expense(db: Session, actor: Actor, expense_id: int, body: ExpenseRemoveIn) -> dict[str, Any]:
    """Remove an expense with a reason while its day is open: deactivated, never deleted (inv#5)."""
    reason = _reason(body.reason)
    row = _expense_for_write(db, actor, expense_id, body.version)
    with db.begin_nested():
        row.is_active = False
        row.deactivate_reason = reason
        db.flush()
    return expense_out(row)


# --- The day's figures --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Part:
    """An amount of the day under a payment mode or an expense head."""

    id: int
    name: str
    amount: Decimal
    cash: bool = False


def _total(parts: Iterable[Part], *, cash_only: bool = False) -> Decimal:
    return rules.paise(sum((p.amount for p in parts if p.cash or not cash_only), rules.ZERO))


@dataclass(frozen=True)
class Figures:
    """What moved on a branch's day, from the stored rows."""

    collections: list[Part]
    refunds: list[Part]
    expenses: list[Part]  # by payment mode
    heads: list[Part]  # the same expenses by head

    def expected(self, opening: Decimal) -> Decimal:
        return rules.expected_cash(
            opening,
            _total(self.collections, cash_only=True),
            _total(self.refunds, cash_only=True),
            _total(self.expenses, cash_only=True),
        )

    def by_mode(self) -> dict[str, Any]:
        """The breakdown stored on the close and printed: names as they are now, decimal strings."""

        def modes(parts: list[Part]) -> list[dict[str, Any]]:
            return [
                {
                    "payment_mode_id": p.id,
                    "mode": p.name,
                    "is_cash": p.cash,
                    "amount": rules.money_text(p.amount),
                }
                for p in parts
            ]

        return {
            "collections": modes(self.collections),
            "refunds": modes(self.refunds),
            "expenses": modes(self.expenses),
            "expenses_by_head": [
                {"expense_head_id": p.id, "head": p.name, "amount": rules.money_text(p.amount)}
                for p in self.heads
            ],
        }


def day_figures(db: Session, actor: Actor, branch_id: int, day: date) -> Figures:
    """The day's collections, refunds and expenses at the branch, by their business dates."""

    def grouped(
        model: Any, master: Any, key: Any, *where: ColumnElement[bool], join: Any = None
    ) -> list[Part]:
        query = scoped(
            select(master.id, master.name, master.system_code, func.sum(model.amount)),
            model,
            actor,
            branch_id=branch_id,
        ).join(master, master.id == key)
        if join is not None:
            query = query.join(*join)
        rows = db.execute(
            query.where(model.is_active.is_(True), *where)
            .group_by(master.id, master.name, master.system_code, master.sort_order)
            .order_by(master.sort_order.asc().nulls_last(), master.name, master.id)
        )
        return [
            Part(row_id, name, rules.paise(amount), master is PaymentMode and code == CASH)
            for row_id, name, code, amount in rows
        ]

    spent = Expense.spent_on == day
    return Figures(
        collections=grouped(
            PaymentModeLine,
            PaymentMode,
            PaymentModeLine.payment_mode_id,
            Payment.paid_on == day,
            Payment.is_active.is_(True),
            join=(Payment, Payment.id == PaymentModeLine.payment_id),
        ),
        refunds=grouped(Refund, PaymentMode, Refund.payment_mode_id, Refund.refunded_on == day),
        expenses=grouped(Expense, PaymentMode, Expense.payment_mode_id, spent),
        heads=grouped(Expense, ExpenseHead, Expense.expense_head_id, spent),
    )


def _closes(db: Session, actor: Actor, branch_id: int, day: date) -> list[DayClose]:
    """Every close of the branch's day, newest first."""
    return list(
        db.scalars(
            scoped(select(DayClose), DayClose, actor, branch_id=branch_id)
            .where(DayClose.business_date == day, DayClose.is_active.is_(True))
            .order_by(DayClose.id.desc())
        )
    )


def carried_opening(db: Session, actor: Actor, branch_id: int, day: date) -> tuple[Decimal, date | None]:
    """The counted cash of the branch's latest active close before ``day`` and its date; 0 with none."""
    found = db.execute(
        scoped(select(DayClose.counted_cash, DayClose.business_date), DayClose, actor, branch_id=branch_id)
        .where(DayClose.business_date < day, DayClose.status == CLOSED, DayClose.is_active.is_(True))
        .order_by(DayClose.business_date.desc())
        .limit(1)
    ).first()
    return (found[0], found[1]) if found is not None else (rules.ZERO, None)


def earlier_open_day(db: Session, actor: Actor, branch_id: int, day: date) -> date | None:
    """The first day of the branch before ``day`` with money activity (a payment, a refund or an expense made
    here, not loaded by the migration) and no active close (Open architecture decision 11)."""
    found: list[date] = []
    sources: tuple[tuple[Any, Any, ColumnElement[bool]], ...] = (
        (Payment, Payment.paid_on, Payment.origin == rules.CLINIC),
        (Refund, Refund.refunded_on, Refund.legacy_id.is_(None)),
        (Expense, Expense.spent_on, Expense.legacy_id.is_(None)),
    )
    for model, on, made_here in sources:
        closed = (
            select(DayClose.id)
            .where(
                DayClose.organisation_id == actor.organisation_id,
                DayClose.branch_id == branch_id,
                DayClose.business_date == on,
                DayClose.status == CLOSED,
                DayClose.is_active.is_(True),
            )
            .exists()
        )
        first = db.scalar(
            scoped(select(func.min(on)), model, actor, branch_id=branch_id).where(
                on < day, model.is_active.is_(True), made_here, ~closed
            )
        )
        if first is not None:
            found.append(first)
    return min(found, default=None)


# --- Close and reopen ---------------------------------------------------------------------------------------


def _day_text(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def close_out(row: DayClose) -> dict[str, Any]:
    """A close in a write answer (never a reason)."""
    return {
        "id": row.id,
        "date": row.business_date,
        "status": row.status,
        "opening_cash": rules.money_text(row.opening_cash),
        "opening_source": row.opening_source,
        "collected": rules.money_text(row.collected),
        "refunded": rules.money_text(row.refunded),
        "expenses": rules.money_text(row.expenses),
        "expected_cash": rules.money_text(row.expected_cash),
        "counted_cash": rules.money_text(row.counted_cash),
        "difference": rules.money_text(row.difference),
        "version": row.version,
    }


def _opening(
    db: Session, actor: Actor, branch_id: int, day: date, given: Decimal | None
) -> tuple[Decimal, str]:
    if get_setting("billing.opening_cash_entry", organisation_id=actor.organisation_id, db=db):
        if given is None:
            raise _refuse("Enter the opening cash.", "opening_cash", "required")
        return rules.paise(given), ENTERED
    if given is not None:
        raise _refuse("The opening cash is carried from the previous close.", "opening_cash")
    return carried_opening(db, actor, branch_id, day)[0], CARRIED


def close_day(db: Session, actor: Actor, body: CloseIn) -> dict[str, Any]:
    """Close a day of the active branch with its figures as they stand under the exclusive day lock (201)."""
    if body.day is None:
        raise _refuse("Choose the day to close.", "date", "required")
    if body.counted_cash is None:
        raise _refuse("Enter the counted cash.", "counted_cash", "required")
    branch = access.billing_branch(db, actor)
    day = body.day
    if day > patients.branch_today(db, actor.organisation_id, branch.id, now=_now()):
        raise _refuse("A day that has not come cannot be closed.", "date")
    daylock.hold(db, branch.id, day, exclusive=True)
    if any(row.status == CLOSED for row in _closes(db, actor, branch.id, day)):
        raise Conflict("This day is already closed.", code="day_already_closed")
    earlier = earlier_open_day(db, actor, branch.id, day)
    if earlier is not None:
        raise Conflict(
            f"Close {_day_text(earlier)} first: money moved on that day and it is not closed.",
            code="earlier_day_open",
            field="date",
            details={"date": earlier.isoformat()},
        )
    opening, source = _opening(db, actor, branch.id, day, body.opening_cash)
    figures = day_figures(db, actor, branch.id, day)
    expected = figures.expected(opening)
    counted = rules.paise(body.counted_cash)
    difference = counted - expected
    collected, refunded, spent = (
        _total(parts) for parts in (figures.collections, figures.refunds, figures.expenses)
    )
    if any(abs(value) > MONEY_MAX for value in (collected, refunded, spent, expected, difference)):
        raise _refuse("The amounts of this day are too large.", "opening_cash", "out_of_range")
    reason = (body.difference_reason or "").strip()
    if difference != 0 and not reason:
        raise AppError(
            "Give the reason for the difference between the counted and the expected cash.",
            code="required",
            status_code=422,
            field="difference_reason",
            details={
                "expected_cash": rules.money_text(expected),
                "difference": rules.money_text(difference),
            },
        )
    # When the day was closed: read under the lock, so no money of the day is later than its close.
    now = _now()
    row = DayClose(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        business_date=day,
        status=CLOSED,
        opening_cash=opening,
        opening_source=source,
        collected=collected,
        refunded=refunded,
        expenses=spent,
        expected_cash=expected,
        counted_cash=counted,
        difference=difference,
        by_mode=figures.by_mode(),
        difference_reason=reason if difference != 0 else None,
        created_at=now,
        updated_at=now,
    )
    with db.begin_nested():
        db.add(row)
        db.flush()
    return close_out(row)


def reopen_day(db: Session, actor: Actor, close_id: int, body: ReopenIn) -> dict[str, Any]:
    """Reopen a closed day of the active branch with a reason; the close stays as history."""
    reason = _reason(body.reason)
    branch = access.billing_branch(db, actor)
    query = scoped(select(DayClose), DayClose, actor, branch_id=branch.id).where(
        DayClose.id == close_id, DayClose.is_active.is_(True)
    )
    found = db.scalar(query)
    if found is None:
        raise NotFound("Record not found.")
    daylock.hold(db, branch.id, found.business_date, exclusive=True)
    row = db.scalar(query.with_for_update(of=DayClose).execution_options(populate_existing=True))
    if row is None:
        raise NotFound("Record not found.")
    check_version(row, body.version)
    if row.status != CLOSED:
        raise Conflict("This day is not closed.", code="day_not_closed")
    with db.begin_nested():
        row.status = REOPENED
        row.reopen_reason = reason
        row.reopened_by = actor.user_id
        row.reopened_at = _now()
        db.flush()
    return close_out(row)


# --- The day on the screen ----------------------------------------------------------------------------------


def _people(db: Session, actor: Actor, ids: Iterable[int | None]) -> dict[int | None, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.execute(
        select(AppUser.id, AppUser.full_name).where(
            AppUser.id.in_(wanted), AppUser.organisation_id == actor.organisation_id
        )
    )
    return {user_id: name for user_id, name in rows}


def _close_detail(row: DayClose, people: dict[int | None, str]) -> dict[str, Any]:
    return {
        **close_out(row),
        "by_mode": row.by_mode,
        "difference_reason": row.difference_reason,
        "closed_by": people.get(row.created_by),
        "closed_at": row.created_at,
        "reopen_reason": row.reopen_reason,
        "reopened_by": people.get(row.reopened_by),
        "reopened_at": row.reopened_at,
    }


def _expenses(db: Session, actor: Actor, branch_id: int, day: date) -> list[tuple[Expense, str, str]]:
    rows = db.execute(
        scoped(select(Expense, ExpenseHead.name, PaymentMode.name), Expense, actor, branch_id=branch_id)
        .join(ExpenseHead, ExpenseHead.id == Expense.expense_head_id)
        .join(PaymentMode, PaymentMode.id == Expense.payment_mode_id)
        .where(Expense.spent_on == day, Expense.is_active.is_(True))
        .order_by(Expense.id)
    )
    return [(expense, head, mode) for expense, head, mode in rows]


def _transactions(
    db: Session, actor: Actor, branch_id: int, day: date, expenses: list[tuple[Expense, str, str]]
) -> list[dict[str, Any]]:
    """The branch's payments, refunds, cancels and expenses of the day in the order they were made. A cancel
    is listed with its bill's total; it moves no money.

    Every row is listed, since every sum counts it. A patient registered at a branch the actor does not
    hold is not named: ``patient`` is null (Product Owner decision 2026-12-21)."""

    def seen(patient_id: Any) -> ColumnElement[bool]:
        return and_(Patient.id == patient_id, access.visible_patient(actor, Patient.id))

    def shown(who: Patient | None) -> dict[str, Any] | None:
        return payments._patient(who) if who is not None else None

    out: list[dict[str, Any]] = []

    def add(kind: str, row_id: int, at: datetime | None, amount: Decimal, **more: Any) -> None:
        out.append(
            {
                "kind": kind,
                "id": row_id,
                "at": at,
                "number": None,
                "bill_number": None,
                "patient": None,
                "expense_head": None,
                "modes": [],
                "amount": rules.money_text(amount),
                **more,
            }
        )

    paid = db.execute(
        scoped(select(Payment, Patient), Payment, actor, branch_id=branch_id)
        .outerjoin(Patient, seen(Payment.patient_id))
        .where(Payment.paid_on == day, Payment.is_active.is_(True))
    ).all()
    modes = payments._mode_names(db, actor, [payment.id for payment, _ in paid])
    for payment, who in paid:
        add(
            "payment",
            payment.id,
            payment.paid_at,
            payment.amount,
            number=payment.receipt_number,
            patient=shown(who),
            modes=modes.get(payment.id, []),
        )
    refunded = db.execute(
        scoped(
            select(Refund, Bill.bill_number, Patient, PaymentMode.name), Refund, actor, branch_id=branch_id
        )
        .join(Bill, Bill.id == Refund.bill_id)
        .outerjoin(Patient, seen(Refund.patient_id))
        .join(PaymentMode, PaymentMode.id == Refund.payment_mode_id)
        .where(Refund.refunded_on == day, Refund.is_active.is_(True))
    )
    for refund, bill_number, who, mode in refunded:
        add(
            "refund",
            refund.id,
            refund.refunded_at,
            refund.amount,
            number=refund.refund_number,
            bill_number=bill_number,
            patient=shown(who),
            modes=[mode],
        )
    # A cancel has no date of its own: its moment, on the branch's calendar.
    zone = patients.branch_zone(db, actor.organisation_id, branch_id)
    cancelled = db.execute(
        scoped(select(Bill, Patient), Bill, actor, branch_id=branch_id)
        .outerjoin(Patient, seen(Bill.patient_id))
        .where(
            Bill.status == rules.CANCELLED,
            Bill.is_active.is_(True),
            func.date(func.timezone(zone, Bill.cancelled_at)) == day,
        )
    )
    for bill, who in cancelled:
        add(
            "cancel",
            bill.id,
            bill.cancelled_at,
            bill.total,
            bill_number=bill.bill_number,
            patient=shown(who),
        )
    for expense, head, mode in expenses:
        add("expense", expense.id, expense.created_at, expense.amount, expense_head=head, modes=[mode])
    return sorted(out, key=lambda item: (item["at"], item["kind"], item["id"]))


def day_view(db: Session, actor: Actor, day: date | None) -> dict[str, Any]:
    """The active branch's day (today when none is given): its figures, transactions and expenses, its active
    close and the earlier ones. An open day's expected cash starts from the carried opening cash."""
    branch = access.billing_branch(db, actor)
    today = patients.branch_today(db, actor.organisation_id, branch.id)
    day = day or today
    rows = _closes(db, actor, branch.id, day)
    active = next((row for row in rows if row.status == CLOSED), None)
    figures = day_figures(db, actor, branch.id, day)
    carried, carried_from = carried_opening(db, actor, branch.id, day)
    opening, source = (active.opening_cash, active.opening_source) if active else (carried, CARRIED)
    people = _people(db, actor, (i for row in rows for i in (row.created_by, row.reopened_by)))
    expenses = _expenses(db, actor, branch.id, day)
    return {
        "branch_id": branch.id,
        "date": day,
        "today": today,
        "status": CLOSED if active else "open",
        "opening_cash_entry": bool(
            get_setting("billing.opening_cash_entry", organisation_id=actor.organisation_id, db=db)
        ),
        "opening_cash": rules.money_text(opening),
        "opening_source": source,
        "carried_from": carried_from if source == CARRIED else None,
        "collected": rules.money_text(_total(figures.collections)),
        "refunded": rules.money_text(_total(figures.refunds)),
        "expenses": rules.money_text(_total(figures.expenses)),
        "by_mode": figures.by_mode(),
        "expected_cash": rules.money_text(figures.expected(opening)),
        "expense_rows": [
            {**expense_out(expense), "expense_head": head, "mode": mode, "note": expense.note}
            for expense, head, mode in expenses
        ],
        "transactions": _transactions(db, actor, branch.id, day, expenses),
        "close": _close_detail(active, people) if active else None,
        "history": [_close_detail(row, people) for row in rows if row.status == REOPENED],
        "can": {
            "add_expense": active is None and day == today and actor.can(EXPENSES),
            "edit_expenses": active is None and actor.can(EXPENSES),
            "close": active is None and day <= today and actor.can(CLOSE),
            "reopen": active is not None and actor.can(REOPEN),
        },
    }


# --- Routes -------------------------------------------------------------------------------------------------


@dayclose_router.post("/billing/expenses", status_code=201)
def add_expense(
    body: ExpenseIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(EXPENSES),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /billing/expenses", body.model_dump(mode="json"),
        lambda: create_expense(db, actor, body),
    )  # fmt: skip


@dayclose_router.put("/billing/expenses/{expense_id}")
def change_expense(
    expense_id: int,
    body: ExpenseEditIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(EXPENSES),
    db: Session = Depends(get_db),
) -> JSONResponse:
    # Only the fields sent: one left out keeps its value, a note given empty is cleared.
    payload = body.model_dump(mode="json", exclude_unset=True)
    return run_once(
        db, actor, idempotency_key, f"PUT /billing/expenses/{expense_id}", payload,
        lambda: edit_expense(db, actor, expense_id, body), status_code=200,
    )  # fmt: skip


@dayclose_router.post("/billing/expenses/{expense_id}/deactivate")
def deactivate_expense(
    expense_id: int,
    body: ExpenseRemoveIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(EXPENSES),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /billing/expenses/{expense_id}/deactivate",
        body.model_dump(mode="json"), lambda: remove_expense(db, actor, expense_id, body), status_code=200,
    )  # fmt: skip


@dayclose_router.get("/billing/day-close")
def day(
    on: date | None = Query(default=None, alias="date"),
    actor: Actor = require(VIEW),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return day_view(db, actor, on)


@dayclose_router.post("/billing/day-close", status_code=201)
def close(
    body: CloseIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(CLOSE),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, "POST /billing/day-close", body.model_dump(mode="json"),
        lambda: close_day(db, actor, body),
    )  # fmt: skip


@dayclose_router.post("/billing/day-close/{close_id}/reopen")
def reopen(
    close_id: int,
    body: ReopenIn,
    idempotency_key: str | None = Header(default=None, alias=HEADER),
    actor: Actor = require(REOPEN),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return run_once(
        db, actor, idempotency_key, f"POST /billing/day-close/{close_id}/reopen",
        body.model_dump(mode="json"), lambda: reopen_day(db, actor, close_id, body), status_code=200,
    )  # fmt: skip
