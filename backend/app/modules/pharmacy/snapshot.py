"""The ``stock-snapshot`` job (F-14-T5; Master PRD F-14-T05; PRD #86 req. 8; REQ-PHA-008, BR-PHA-042;
tech spec #86 §Architecture "Daily snapshot, reorder and dead stock", decisions 5 and 6). Called only by
the command line (``python -m app.cli stock-snapshot``), daily at 00:30.

- One transaction under ``pg_try_advisory_xact_lock``, as F-08's ``mark-missed``: a run that finds the
  lock taken does nothing and says so. The lock is released at commit or rollback, so none outlives
  the run on a pooled connection.
- Each active organisation runs in its own savepoint as a system actor (no user), so the audit hook
  records a system action. A failing organisation is rolled back to its savepoint and logged by error
  class only (inv#21); the others still commit.
- For each active clinic branch it records a day's closing stock of every batch with stock: the sum
  of the batch's non-historical movements made before the day's end on the branch clock, with the
  value at the batch's purchase rate (to the paisa). Because the figure comes from the movements, a
  day can be recorded after it ended: the default is yesterday, and a late run catches up every day
  since the last day evaluated for the branch (its last snapshot or ``low_stock`` notice day, at most
  ``rules.SNAPSHOT_CATCH_UP_DAYS`` back). A row already recorded
  for a batch and day is kept, so a second run changes nothing. ``day`` records one given past day.
- After recording a branch's days, the job raises the ``low_stock`` notice once for the branch and
  the last day recorded (decision 6): to the pharmacist role (the kind's role), with the count of
  items whose available stock (non-expired batches) is at or below their reorder level at that day's
  end and was not at the end of the day before the run's first day; never item names in the title. A
  notice already raised for that branch and day is not raised again. A given ``day`` raises none.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.modules.masters.models.pharmacy import Medicine
from app.modules.notifications.models import Notification
from app.modules.notifications.service import notify
from app.modules.org.models import Branch, Organisation
from app.modules.patients.service import CLINIC, branch_zone
from app.modules.pharmacy import rules
from app.modules.pharmacy.models import MedicineBatch, StockMovement, StockSnapshot

log = logging.getLogger(__name__)

# pg_try_advisory_xact_lock(<namespace "SS">, 0): one key for every run of the job.
LOCK_NAMESPACE = int.from_bytes(b"SS", "big")
IN_PROGRESS = "Another stock-snapshot run is in progress; nothing done."
CATCH_UP_DAYS = rules.SNAPSHOT_CATCH_UP_DAYS
NOTICE_KIND = "low_stock"
NOTICE_TABLE = "stock_snapshot"
REORDER_LINK = "/pharmacy/stock?tab=reorder"


@dataclass
class BranchResult:
    branch_id: int
    code: str
    days: list[date] = field(default_factory=list)
    rows: int = 0
    low_items: int = 0
    notified: int = 0
    not_ended: bool = False


@dataclass
class OrganisationResult:
    organisation_id: int
    code: str
    branches: list[BranchResult] = field(default_factory=list)
    failed: str | None = None

    @property
    def rows(self) -> int:
        return sum(b.rows for b in self.branches)

    @property
    def days(self) -> int:
        return sum(len(b.days) for b in self.branches)

    @property
    def notified(self) -> int:
        return sum(b.notified for b in self.branches)


@dataclass
class RunResult:
    in_progress: bool = False
    dry_run: bool = False
    day: date | None = None
    organisations: list[OrganisationResult] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return any(o.failed for o in self.organisations)


class Closing(NamedTuple):
    """A batch's stock at a day's end."""

    batch_id: int
    medicine_id: int
    expiry: date
    purchase_rate: Decimal
    quantity: Decimal


def try_lock(db: Session) -> bool:
    """Take the run lock for this transaction without waiting; False when another run holds it."""
    return bool(db.scalar(select(func.pg_try_advisory_xact_lock(LOCK_NAMESPACE, 0))))


def closing_stock(db: Session, organisation_id: int, branch_id: int, end: datetime) -> list[Closing]:
    """Every batch of the branch with stock before ``end``: the sum of its non-historical movements."""
    total = func.sum(StockMovement.quantity)
    rows = db.execute(
        select(
            MedicineBatch.id,
            MedicineBatch.medicine_id,
            MedicineBatch.expiry,
            MedicineBatch.purchase_rate,
            total,
        )
        .join(MedicineBatch, MedicineBatch.id == StockMovement.medicine_batch_id)
        .where(
            StockMovement.organisation_id == organisation_id,
            StockMovement.branch_id == branch_id,
            StockMovement.historical.is_(False),
            StockMovement.moved_at < end,
        )
        .group_by(
            MedicineBatch.id, MedicineBatch.medicine_id, MedicineBatch.expiry, MedicineBatch.purchase_rate
        )
        .having(total > 0)
        .order_by(MedicineBatch.id)
    ).all()
    return [Closing(*row) for row in rows]


def _record_day(db: Session, organisation_id: int, branch_id: int, zone: str, day: date) -> int:
    """Record the branch's closing stock of ``day``; a batch already recorded that day is kept."""
    done = set(
        db.scalars(
            select(StockSnapshot.medicine_batch_id).where(
                StockSnapshot.branch_id == branch_id, StockSnapshot.snapshot_date == day
            )
        )
    )
    new = [
        StockSnapshot(
            organisation_id=organisation_id,
            branch_id=branch_id,
            snapshot_date=day,
            medicine_id=c.medicine_id,
            medicine_batch_id=c.batch_id,
            quantity=c.quantity,
            value=rules.paise(c.quantity * c.purchase_rate),
        )  # fmt: skip
        for c in closing_stock(db, organisation_id, branch_id, rules.day_end(day, zone))
        if c.batch_id not in done
    ]
    db.add_all(new)
    db.flush()
    return len(new)


def _low_items(
    db: Session, organisation_id: int, branch_id: int, zone: str, day: date, levels: dict[int, Decimal | None]
) -> set[int]:
    """The items at or below their reorder level at the end of ``day``: available = the stock of the
    batches not expired on that day."""
    available: dict[int, Decimal] = {}
    for c in closing_stock(db, organisation_id, branch_id, rules.day_end(day, zone)):
        if not rules.is_expired(c.expiry, day):
            available[c.medicine_id] = available.get(c.medicine_id, Decimal(0)) + Decimal(c.quantity)
    return rules.at_or_below(available, levels)


def _notice_title(count: int) -> str:
    if count == 1:
        return "1 item at or below its reorder level"
    return f"{count} items at or below their reorder level"


def _notify_low_stock(
    db: Session, organisation_id: int, branch: Branch, zone: str, days: Sequence[date], one: BranchResult
) -> None:
    """Raise the ``low_stock`` notice for the last day recorded, once per branch and day."""
    levels: dict[int, Decimal | None] = {
        item_id: level
        for item_id, level in db.execute(
            select(Medicine.id, Medicine.reorder_level).where(
                Medicine.organisation_id == organisation_id,
                Medicine.is_active.is_(True),
                Medicine.reorder_level.is_not(None),
            )
        )
    }
    if not levels:
        return
    last, before = days[-1], days[0] - timedelta(days=1)
    newly = _low_items(db, organisation_id, branch.id, zone, last, levels) - _low_items(
        db, organisation_id, branch.id, zone, before, levels
    )
    one.low_items = len(newly)
    if not newly:
        return
    raised = db.scalar(
        select(Notification.id)
        .where(
            Notification.organisation_id == organisation_id,
            Notification.branch_id == branch.id,
            Notification.kind == NOTICE_KIND,
            Notification.record_table == NOTICE_TABLE,
            Notification.record_id == last.isoformat(),
        )
        .limit(1)
    )
    if raised is not None:
        return
    rows = notify(
        db, organisation_id=organisation_id, branch_id=branch.id, kind=NOTICE_KIND,
        title=_notice_title(len(newly)), record_table=NOTICE_TABLE, record_id=last.isoformat(),
        link=REORDER_LINK,
    )  # fmt: skip
    one.notified = len(rows)


def _last_evaluated(db: Session, organisation_id: int, branch_id: int) -> date | None:
    """The last day the job evaluated for the branch: the later of its last snapshot day and the day of
    its last ``low_stock`` notice (review F1). A day with no stock at all writes no snapshot row, so the
    snapshot date alone would stop moving once a branch is empty, and every later run would compare
    with the same old day and notify again items already low. A notice's day moves it on. Days after
    it with no stock and no notice are evaluated again by the next run (at most the catch-up cap), which
    stores nothing and notifies nothing new: an item can only rise above its level with stock, which
    writes a snapshot row for that day."""
    last = db.scalar(
        select(func.max(StockSnapshot.snapshot_date)).where(StockSnapshot.branch_id == branch_id)
    )
    notice_days = db.scalars(
        select(Notification.record_id)
        .where(
            Notification.organisation_id == organisation_id,
            Notification.branch_id == branch_id,
            Notification.kind == NOTICE_KIND,
            Notification.record_table == NOTICE_TABLE,
        )
        .distinct()
    )
    for raw in notice_days:
        try:
            day = date.fromisoformat(raw or "")
        except ValueError:  # not a day this job wrote
            continue
        if last is None or day > last:
            last = day
    return last


def _snapshot_organisation(
    db: Session, organisation_id: int, now: datetime, day: date | None
) -> list[BranchResult]:
    """Record the organisation's active clinic branches: their missed days, or the given ``day``."""
    out: list[BranchResult] = []
    branches = db.scalars(
        select(Branch)
        .where(Branch.organisation_id == organisation_id, Branch.is_active.is_(True), Branch.kind == CLINIC)
        .order_by(Branch.id)
    ).all()
    for branch in branches:
        one = BranchResult(branch.id, branch.code)
        out.append(one)
        zone = branch_zone(db, organisation_id, branch.id)
        today = now.astimezone(ZoneInfo(zone)).date()
        if day is not None:
            if day >= today:  # the day has not ended on this branch's clock
                one.not_ended = True
                continue
            one.days = [day]
        else:
            last = _last_evaluated(db, organisation_id, branch.id)
            one.days = rules.catch_up_days(last, today - timedelta(days=1), CATCH_UP_DAYS)
        for each in one.days:
            one.rows += _record_day(db, organisation_id, branch.id, zone, each)
        if day is None and one.days:
            _notify_low_stock(db, organisation_id, branch, zone, one.days, one)
    return out


def _run_organisations(db: Session, now: datetime, day: date | None, result: RunResult) -> None:
    organisations = db.execute(
        select(Organisation.id, Organisation.code)
        .where(Organisation.is_active.is_(True))
        .order_by(Organisation.id)
    ).all()
    for organisation_id, code in organisations:
        one = OrganisationResult(organisation_id, code)
        result.organisations.append(one)
        db.info["actor"] = Actor(user_id=None, organisation_id=organisation_id, all_branches=True)
        try:
            with db.begin_nested():
                one.branches = _snapshot_organisation(db, organisation_id, now, day)
        except Exception as exc:  # isolate the organisation; the others still commit
            one.branches = []
            one.failed = type(exc).__name__
            sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
            log.error(  # by class and SQLSTATE only, never the message (inv#21)
                "stock-snapshot failed for organisation %s: %s%s",
                organisation_id, one.failed, f" (SQLSTATE {sqlstate})" if sqlstate else "",
            )  # fmt: skip


def run(
    db: Session, now: datetime | None = None, *, day: date | None = None, dry_run: bool = False
) -> RunResult:
    """One run of the job in ``db``'s transaction, committed once at the end. ``day`` records that one
    past day instead of the missed days. With ``dry_run`` the counts are worked out and every change is
    rolled back. A run that finds the lock taken changes nothing, ends its transaction and reports
    ``in_progress``."""
    now = now or datetime.now(UTC)
    result = RunResult(dry_run=dry_run, day=day)
    if not try_lock(db):
        db.rollback()  # end the transaction the lock attempt opened, as a finished run does
        result.in_progress = True
        return result
    saved = db.info.get("actor")
    try:
        if dry_run:
            work = db.begin_nested()
            try:
                _run_organisations(db, now, day, result)
            finally:
                work.rollback()
        else:
            _run_organisations(db, now, day, result)
    finally:
        if saved is None:
            db.info.pop("actor", None)
        else:
            db.info["actor"] = saved
    db.commit()
    return result
