"""The ``mark-missed`` job (F-08-T3; PRD #55 req. 15; REQ-APT-011, BR-APT-014; D-31; AC-APT-04; tech
spec #55 §Architecture "The missed job"). Called only by the command line
(``python -m app.cli mark-missed``).

- One transaction under ``pg_try_advisory_xact_lock``: a run that finds the lock taken does nothing and
  says so. The lock is released at commit or rollback, so none outlives the run on a pooled connection.
- Each active organisation runs in its own savepoint as a system actor (no user), so the audit hook
  records a system action. A failing organisation is rolled back to its savepoint and logged by error
  class only (inv#21); the others still commit.
- Only rows still Scheduled are selected, ``FOR UPDATE SKIP LOCKED``: a row an arrival holds is left
  to it. The move Scheduled -> Missed therefore happens at most once per appointment, and a late run
  catches up on every appointment whose cut-off has passed.
- The cut-off is ``service.Cutoffs``: the same rule the screens and the writes use.
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.modules.appointments.models import SCHEDULED, Appointment
from app.modules.appointments.service import Cutoffs, store_missed
from app.modules.org.models import Organisation

log = logging.getLogger(__name__)

# pg_try_advisory_xact_lock(<namespace "MM">, 0): one key for every run of the job.
LOCK_NAMESPACE = int.from_bytes(b"MM", "big")
IN_PROGRESS = "Another mark-missed run is in progress; nothing done."


@dataclass
class OrganisationResult:
    organisation_id: int
    code: str
    checked: int = 0
    marked: int = 0
    failed: str | None = None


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


def _mark_organisation(db: Session, organisation_id: int, now: datetime) -> tuple[int, int]:
    """Store the organisation's Scheduled appointments past their cut-off as Missed: (checked, marked)."""
    rows = db.scalars(
        select(Appointment)
        .where(
            Appointment.organisation_id == organisation_id,
            Appointment.status == SCHEDULED,
            Appointment.is_active.is_(True),
            Appointment.starts_at <= now,
        )
        .order_by(Appointment.starts_at, Appointment.id)
        .with_for_update(of=Appointment, skip_locked=True)
        .execution_options(populate_existing=True)
    ).all()
    cutoffs = Cutoffs(db, organisation_id)
    marked = 0
    for row in rows:
        cutoff = cutoffs.cutoff(row)
        if cutoff <= now:
            store_missed(db, row, cutoff, now)
            marked += 1
    return len(rows), marked


def _run_organisations(db: Session, now: datetime, result: RunResult) -> None:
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
                one.checked, one.marked = _mark_organisation(db, organisation_id, now)
        except Exception as exc:  # isolate the organisation; the others still commit
            one.checked = one.marked = 0
            one.failed = type(exc).__name__
            sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
            log.error(  # by class and SQLSTATE only, never the message (inv#21)
                "mark-missed failed for organisation %s: %s%s",
                organisation_id, one.failed, f" (SQLSTATE {sqlstate})" if sqlstate else "",
            )  # fmt: skip


def run(db: Session, now: datetime | None = None, *, dry_run: bool = False) -> RunResult:
    """One run of the job in ``db``'s transaction, committed once at the end. With ``dry_run`` the
    counts are worked out and every change is rolled back. A run that finds the lock taken changes
    nothing, ends its transaction and reports ``in_progress``."""
    now = now or datetime.now(UTC)
    result = RunResult(dry_run=dry_run)
    if not try_lock(db):
        db.rollback()  # end the transaction the lock attempt opened, as a finished run does (Verify R7)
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
