"""The ``followups-overdue`` job (F-16; decision 7910169204 on #106, scope 5, decision 5; AC10; REQ-FUP-009,
BR-FUP-037, D-31). Called only by the command line (``python -m app.cli followups-overdue``), daily.

- One transaction under ``pg_try_advisory_xact_lock``, as ``mark-missed`` and ``stock-snapshot``: a run
  that finds the lock taken does nothing and says so.
- Each active organisation runs in its own savepoint as a system actor (no user). A failing one is
  rolled back to its savepoint and logged by error class only (inv#21); the others still commit.
- For each active clinic branch: the open, listed follow-ups of open patients whose first Overdue day
  (``rules.overdue_from``) lies after the branch's last notice day, up to today on the branch clock
  (``rules.notice_window``; at most ``CATCH_UP_DAYS`` back, also when no notice was raised yet). With
  any, one ``follow_up_overdue`` notice to reception (the kind's role) with their number, never a
  name, linking to the Overdue list; with none, no notice.
- The notice's ``record_id`` is the day, so a second run of the day finds the window empty, and a late
  run catches up. A follow-up whose first Overdue day is at or before the last notice day is not
  counted later (for example one back on the list after a cancelled booking): it is on the Overdue list.
- With notifications switched off or no reception user at a branch, ``notify`` stores no row, so the
  branch's window does not move and each run counts again (up to the cap); nothing is stored or shown.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.modules.consultations.models import FollowUp
from app.modules.followups import rules
from app.modules.followups.service import listed, settings_of
from app.modules.notifications.models import Notification
from app.modules.notifications.service import notify
from app.modules.org.models import Branch, Organisation
from app.modules.patients.service import CLINIC, branch_today

log = logging.getLogger(__name__)

# pg_try_advisory_xact_lock(<namespace "FO">, 0): one key for every run of the job.
LOCK_NAMESPACE = int.from_bytes(b"FO", "big")
IN_PROGRESS = "Another followups-overdue run is in progress; nothing done."
NOTICE_KIND = "follow_up_overdue"
NOTICE_TABLE = "follow_up"
OVERDUE_LINK = "/reception/followups?tab=overdue"
CATCH_UP_DAYS = 31


@dataclass
class BranchResult:
    branch_id: int
    code: str
    window: tuple[date, date] | None = None
    newly_overdue: int = 0
    notified: int = 0


@dataclass
class OrganisationResult:
    organisation_id: int
    code: str
    branches: list[BranchResult] = field(default_factory=list)
    failed: str | None = None

    @property
    def newly_overdue(self) -> int:
        return sum(b.newly_overdue for b in self.branches)

    @property
    def notified(self) -> int:
        return sum(b.notified for b in self.branches)


@dataclass
class RunResult:
    in_progress: bool = False
    dry_run: bool = False
    organisations: list[OrganisationResult] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return any(o.failed for o in self.organisations)


def try_lock(db: Session) -> bool:
    """Take the run lock for this transaction without waiting; False when another run holds it."""
    return bool(db.scalar(select(func.pg_try_advisory_xact_lock(LOCK_NAMESPACE, 0))))


def _last_notice(db: Session, organisation_id: int, branch_id: int) -> date | None:
    """The day of the branch's last notice (ISO days sort as text)."""
    last = db.scalar(
        select(func.max(Notification.record_id)).where(
            Notification.organisation_id == organisation_id,
            Notification.branch_id == branch_id,
            Notification.kind == NOTICE_KIND,
            Notification.record_table == NOTICE_TABLE,
        )
    )
    return date.fromisoformat(last) if last else None


def _title(count: int) -> str:
    return "1 follow-up became overdue" if count == 1 else f"{count} follow-ups became overdue"


def _organisation(db: Session, actor: Actor, now: datetime) -> list[BranchResult]:
    organisation_id = actor.organisation_id
    _, grace = settings_of(db, organisation_id)
    out: list[BranchResult] = []
    branches = db.scalars(
        select(Branch)
        .where(Branch.organisation_id == organisation_id, Branch.is_active.is_(True), Branch.kind == CLINIC)
        .order_by(Branch.id)
    ).all()
    for branch in branches:
        one = BranchResult(branch.id, branch.code)
        out.append(one)
        today = branch_today(db, organisation_id, branch.id, now=now)
        one.window = rules.notice_window(_last_notice(db, organisation_id, branch.id), today, CATCH_UP_DAYS)
        if one.window is None:
            continue
        first, last = (day - timedelta(days=grace + 1) for day in one.window)  # rules.overdue_from in SQL
        due = listed(actor, branch.id).where(FollowUp.list_due_on >= first, FollowUp.list_due_on <= last)
        one.newly_overdue = int(db.scalar(select(func.count()).select_from(due.subquery())) or 0)
        if one.newly_overdue:
            one.notified = len(
                notify(
                    db, organisation_id=organisation_id, branch_id=branch.id, kind=NOTICE_KIND,
                    title=_title(one.newly_overdue), record_table=NOTICE_TABLE,
                    record_id=today.isoformat(), link=OVERDUE_LINK,
                )
            )  # fmt: skip
    return out


def _run_organisations(db: Session, now: datetime, result: RunResult) -> None:
    organisations = db.execute(
        select(Organisation.id, Organisation.code)
        .where(Organisation.is_active.is_(True))
        .order_by(Organisation.id)
    ).all()
    for organisation_id, code in organisations:
        one = OrganisationResult(organisation_id, code)
        result.organisations.append(one)
        actor = Actor(user_id=None, organisation_id=organisation_id, all_branches=True)
        db.info["actor"] = actor
        try:
            with db.begin_nested():
                one.branches = _organisation(db, actor, now)
        except Exception as exc:  # isolate the organisation; the others still commit
            one.branches = []
            one.failed = type(exc).__name__
            sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
            log.error(  # by class and SQLSTATE only, never the message (inv#21)
                "followups-overdue failed for organisation %s: %s%s",
                organisation_id, one.failed, f" (SQLSTATE {sqlstate})" if sqlstate else "",
            )  # fmt: skip


def run(db: Session, now: datetime | None = None, *, dry_run: bool = False) -> RunResult:
    """One run of the job in ``db``'s transaction, committed once at the end. With ``dry_run`` the
    counts are worked out and every change is rolled back. A run that finds the lock taken changes
    nothing, ends its transaction and reports ``in_progress``."""
    now = now or datetime.now(UTC)
    result = RunResult(dry_run=dry_run)
    if not try_lock(db):
        db.rollback()
        result.in_progress = True
        return result
    saved = db.info.get("actor")
    try:
        if dry_run:
            work = db.begin_nested()
            try:
                _run_organisations(db, now, result)
            finally:
                work.rollback()
        else:
            _run_organisations(db, now, result)
    finally:
        if saved is None:
            db.info.pop("actor", None)
        else:
            db.info["actor"] = saved
    db.commit()
    return result
