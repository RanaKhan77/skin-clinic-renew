"""The ``stock-snapshot`` job, the ``low_stock`` notice and the scheduler files (F-14-T5; task #91 AC1,
AC2, AC5; Master PRD F-14-T05; PRD #86 req. 8; REQ-PHA-008, BR-PHA-042; tech spec #86 §Architecture
"Daily snapshot, reorder and dead stock", decisions 5 and 6; inv#6, inv#21).

AC1: the snapshot holds one row per batch with stock for yesterday on the branch clock, computed from
the movements (historical ones excluded); a second run gives the same rows; a run while another holds
the lock reports in progress; a late run catches up every missed day (at most 31) and counts no
movement after a day's end; ``--date`` records one given past day; one organisation failing leaves the
others recorded; the job acts as the system. AC2: ``low_stock`` is raised once per branch per day, to
the pharmacist role, only for items newly at or below their reorder level. The pure rules are tested
without a database (inv#9). Every name, number and batch is invented (inv#8).
"""

import logging
import threading
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import cli
from app.core.request_context import Actor
from app.devdata.synthetic import SyntheticWorld
from app.modules.audit.models import AuditLog
from app.modules.masters.models.pharmacy import Medicine
from app.modules.notifications.models import Notification
from app.modules.org.models import Branch
from app.modules.pharmacy import rules, snapshot, stock
from app.modules.pharmacy.models import MedicineBatch, StockMovement, StockSnapshot
from tests.journeys_support import own_session
from tests.pharmacy_support import actor_for, medicine, role_user

REPO = Path(__file__).resolve().parents[2]
ZONE = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 12, 10)  # the branch's today in the runs below
YESTERDAY = TODAY - timedelta(days=1)
NOW = datetime(2026, 12, 10, 1, 0, tzinfo=ZONE)  # 01:00 on the branch clock, after the 00:30 run time
FAR = date(2028, 6, 30)
SECRET = "Invented Secret Cream Z9"
D = Decimal


def at(day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    """A moment on the branch clock (Asia/Kolkata), in UTC."""
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=ZONE).astimezone(UTC)


def run_at(day: date) -> datetime:
    """The scheduled moment of a run on ``day`` (00:30 on the branch clock)."""
    return datetime(day.year, day.month, day.day, 0, 30, tzinfo=ZONE)


@dataclass
class Snap:
    db: Session
    world: SyntheticWorld
    branch: Branch
    other: Branch
    actor: Actor
    other_actor: Actor
    item: Medicine
    item2: Medicine

    @property
    def org(self) -> int:
        return self.world.organisation.id


@pytest.fixture
def s(db, world) -> Snap:
    org = world.organisation.id
    branch, other = world.branches
    actor = actor_for(world, branch)
    db.info["actor"] = actor
    return Snap(
        db, world, branch, other, actor, actor_for(world, other),
        medicine(db, org, "SS-M1"), medicine(db, org, "SS-M2"),
    )  # fmt: skip


def batch(
    s: Snap,
    item: Medicine,
    number: str,
    *,
    actor: Actor | None = None,
    expiry: date = FAR,
    rate: str = "12.50",
) -> MedicineBatch:
    who = actor or s.actor
    assert who.active_branch_id is not None
    return stock.find_or_create_batch(
        s.db, who, branch_id=who.active_branch_id, medicine_id=item.id, batch_number=number, expiry=expiry,
        purchase_rate=D(rate), mrp=D("30.00"), lock=False,
    )  # fmt: skip


def move(s: Snap, row: MedicineBatch, qty: str, when: datetime, *, actor: Actor | None = None) -> None:
    """Stock in (an opening movement) or out (a sale) of a batch at a moment."""
    who = actor or s.actor
    locked = stock.lock_batches(s.db, who, [row.id])[0]
    kind = rules.OPENING if D(qty) > 0 else rules.SALE
    stock.apply_movement(s.db, who, locked, kind, D(qty), moved_at=when)
    s.db.flush()


def rows(db: Session, branch_id: int, day: date | None = None) -> list[tuple[int, date, Decimal, Decimal]]:
    query = select(
        StockSnapshot.medicine_batch_id,
        StockSnapshot.snapshot_date,
        StockSnapshot.quantity,
        StockSnapshot.value,
    ).where(StockSnapshot.branch_id == branch_id)
    if day is not None:
        query = query.where(StockSnapshot.snapshot_date == day)
    return [
        tuple(r)
        for r in db.execute(query.order_by(StockSnapshot.snapshot_date, StockSnapshot.medicine_batch_id))
    ]  # type: ignore[misc]


def org_result(result: snapshot.RunResult, organisation_id: int) -> snapshot.OrganisationResult:
    found = [o for o in result.organisations if o.organisation_id == organisation_id]
    assert len(found) == 1, result
    return found[0]


def branch_result(result: snapshot.RunResult, organisation_id: int, branch_id: int) -> snapshot.BranchResult:
    found = [b for b in org_result(result, organisation_id).branches if b.branch_id == branch_id]
    assert len(found) == 1, result
    return found[0]


# --- The pure rules (no database; inv#9) ------------------------------------------------------------


def test_catch_up_days_start_after_the_last_snapshot_and_stop_at_yesterday():
    assert rules.catch_up_days(None, YESTERDAY, 31) == [YESTERDAY]
    assert rules.catch_up_days(YESTERDAY - timedelta(days=3), YESTERDAY, 31) == [
        YESTERDAY - timedelta(days=2),
        YESTERDAY - timedelta(days=1),
        YESTERDAY,
    ]
    assert rules.catch_up_days(YESTERDAY, YESTERDAY, 31) == []
    assert rules.catch_up_days(YESTERDAY + timedelta(days=2), YESTERDAY, 31) == []


def test_catch_up_days_go_back_at_most_the_cap():
    days = rules.catch_up_days(YESTERDAY - timedelta(days=60), YESTERDAY, 31)
    assert len(days) == 31 and days[0] == YESTERDAY - timedelta(days=30) and days[-1] == YESTERDAY


def test_at_or_below_counts_the_level_itself_and_skips_items_without_one():
    levels = {1: D("5"), 2: D("5"), 3: D("5"), 4: D("0")}
    available = {1: D("5"), 2: D("5.001"), 4: D("0")}  # item 3 has no stock at all
    assert rules.at_or_below(available, levels) == {1, 3, 4}


def test_the_snapshot_day_ends_at_midnight_on_the_branch_clock():
    end = rules.day_end(YESTERDAY, "Asia/Kolkata")
    assert end == datetime(2026, 12, 10, 0, 0, tzinfo=ZONE) and end.utcoffset() == timedelta(0)
    assert end == datetime(2026, 12, 9, 18, 30, tzinfo=UTC)


# --- AC1: what the snapshot records ---------------------------------------------------------------


def test_one_row_per_batch_with_stock_for_yesterday_on_the_branch_clock(db, s: Snap):
    a = batch(s, s.item, "SS-A", rate="12.50")
    b = batch(s, s.item, "SS-B")
    c = batch(s, s.item2, "SS-C", rate="7.25")
    move(s, a, "10", at(YESTERDAY - timedelta(days=3), 10))
    move(s, a, "-4", at(YESTERDAY, 23, 59, 59))  # the last second of yesterday counts
    move(s, a, "5", at(TODAY, 0, 0, 1))  # after yesterday's end: not counted
    move(s, b, "3", at(YESTERDAY, 9))
    move(s, b, "-3", at(YESTERDAY, 11))  # empty at the day's end: no row
    move(s, c, "2.5", at(YESTERDAY, 8))
    # A migrated, historical movement never changes the closing stock.
    db.add(
        StockMovement(
            organisation_id=s.org, branch_id=s.branch.id, medicine_batch_id=c.id, kind=rules.OPENING,
            quantity=D("100"), quantity_after=D("100"), moved_at=at(YESTERDAY, 7), historical=True,
            legacy_id="INV-HIST-1",
        )
    )  # fmt: skip
    db.flush()
    result = snapshot.run(db, NOW)
    assert not result.failed and not result.in_progress
    assert rows(db, s.branch.id) == [
        (a.id, YESTERDAY, D("6.000"), D("75.00")),
        (c.id, YESTERDAY, D("2.500"), D("18.12")),  # 2.5 x 7.25 = 18.125, to the paisa half to even
    ]
    stored = db.scalars(select(StockSnapshot).where(StockSnapshot.medicine_batch_id == a.id)).one()
    assert stored.medicine_id == s.item.id and stored.organisation_id == s.org
    mine = branch_result(result, s.org, s.branch.id)
    assert mine.days == [YESTERDAY] and mine.rows == 2
    assert rows(db, s.other.id) == []


def test_each_branch_records_its_own_batches(db, s: Snap):
    here = batch(s, s.item, "SS-H")
    there = batch(s, s.item, "SS-T", actor=s.other_actor)
    move(s, here, "4", at(YESTERDAY, 10))
    move(s, there, "9", at(YESTERDAY, 10), actor=s.other_actor)
    snapshot.run(db, NOW)
    assert [(r[0], r[2]) for r in rows(db, s.branch.id)] == [(here.id, D("4.000"))]
    assert [(r[0], r[2]) for r in rows(db, s.other.id)] == [(there.id, D("9.000"))]


def test_a_second_run_gives_the_same_rows(db, s: Snap):
    a = batch(s, s.item, "SS-A")
    move(s, a, "10", at(YESTERDAY, 10))
    snapshot.run(db, NOW)
    first = rows(db, s.branch.id)
    again = snapshot.run(db, NOW)
    assert rows(db, s.branch.id) == first and len(first) == 1
    assert org_result(again, s.org).rows == 0 and not again.failed


def test_a_late_run_catches_up_every_missed_day_from_the_movements(db, s: Snap):
    a = batch(s, s.item, "SS-A")
    move(s, a, "10", at(YESTERDAY - timedelta(days=1), 10))
    snapshot.run(db, NOW)  # records YESTERDAY
    move(s, a, "-1", at(TODAY, 12))
    move(s, a, "-2", at(TODAY + timedelta(days=2), 18))
    move(s, a, "-3", at(TODAY + timedelta(days=4), 0, 10))  # after the last day caught up: not counted
    later = run_at(TODAY + timedelta(days=4))
    result = snapshot.run(db, later)
    assert branch_result(result, s.org, s.branch.id).days == [TODAY + timedelta(days=n) for n in range(4)]
    assert [(r[1], r[2]) for r in rows(db, s.branch.id)] == [
        (YESTERDAY, D("10.000")),
        (TODAY, D("9.000")),
        (TODAY + timedelta(days=1), D("9.000")),
        (TODAY + timedelta(days=2), D("7.000")),
        (TODAY + timedelta(days=3), D("7.000")),
    ]


def test_the_catch_up_goes_back_at_most_31_days(db, s: Snap):
    a = batch(s, s.item, "SS-A")
    move(s, a, "10", at(YESTERDAY - timedelta(days=60), 10))
    snapshot.run(db, run_at(TODAY - timedelta(days=50)))
    result = snapshot.run(db, NOW)
    days = branch_result(result, s.org, s.branch.id).days
    assert len(days) == 31 and days[0] == YESTERDAY - timedelta(days=30) and days[-1] == YESTERDAY
    assert len(rows(db, s.branch.id)) == 32


def test_a_given_date_records_that_day_only_and_twice_changes_nothing(db, s: Snap):
    a = batch(s, s.item, "SS-A")
    move(s, a, "10", at(TODAY - timedelta(days=9), 10))
    move(s, a, "-6", at(TODAY - timedelta(days=4), 10))
    day = TODAY - timedelta(days=5)
    result = snapshot.run(db, NOW, day=day)
    assert result.day == day and branch_result(result, s.org, s.branch.id).days == [day]
    assert [(r[1], r[2]) for r in rows(db, s.branch.id)] == [(day, D("10.000"))]
    snapshot.run(db, NOW, day=day)
    assert len(rows(db, s.branch.id)) == 1


def test_a_given_day_that_has_not_ended_on_the_branch_clock_is_not_recorded(db, s: Snap):
    a = batch(s, s.item, "SS-A")
    move(s, a, "10", at(YESTERDAY, 10))
    result = snapshot.run(db, NOW, day=TODAY)
    mine = branch_result(result, s.org, s.branch.id)
    assert mine.not_ended and mine.days == [] and rows(db, s.branch.id) == []


def test_a_dry_run_counts_and_stores_nothing(db, s: Snap):
    a = batch(s, s.item, "SS-A")
    move(s, a, "10", at(YESTERDAY, 10))
    result = snapshot.run(db, NOW, dry_run=True)
    assert result.dry_run and branch_result(result, s.org, s.branch.id).rows == 1
    assert rows(db, s.branch.id) == []


def test_only_active_clinic_branches_are_recorded(db, s: Snap):
    s.other.is_active = False
    db.flush()
    result = snapshot.run(db, NOW)
    assert [b.branch_id for b in org_result(result, s.org).branches] == [s.branch.id]


def test_one_organisation_failing_leaves_the_others_recorded(db, s: Snap, other_world, monkeypatch, caplog):
    ours = batch(s, s.item, "SS-A")
    move(s, ours, "10", at(YESTERDAY, 10))
    theirs_branch = other_world.branches[0]
    theirs_actor = actor_for(other_world, theirs_branch)
    theirs_item = medicine(db, other_world.organisation.id, "SS-O1")
    theirs = stock.find_or_create_batch(
        db, theirs_actor, branch_id=theirs_branch.id, medicine_id=theirs_item.id, batch_number="SS-O",
        expiry=FAR, purchase_rate=D("3.00"), mrp=D("5.00"),
    )  # fmt: skip
    stock.apply_movement(db, theirs_actor, theirs, rules.OPENING, D("4"), moved_at=at(YESTERDAY, 10))
    db.flush()
    real = snapshot._snapshot_organisation

    def failing(db_: Session, organisation_id: int, *args: Any, **kwargs: Any) -> Any:
        out = real(db_, organisation_id, *args, **kwargs)
        if organisation_id == s.org:  # it records, then fails: all of it is undone
            raise RuntimeError("invented failure " + SECRET)
        return out

    monkeypatch.setattr(snapshot, "_snapshot_organisation", failing)
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(snapshot.log, "disabled", False)
    result = snapshot.run(db, NOW)
    assert result.failed and org_result(result, s.org).failed == "RuntimeError"
    assert org_result(result, other_world.organisation.id).failed is None
    assert rows(db, s.branch.id) == []
    assert [(r[0], r[2]) for r in rows(db, theirs_branch.id)] == [(theirs.id, D("4.000"))]
    assert SECRET not in caplog.text and "RuntimeError" in caplog.text


def test_the_job_acts_as_the_system_in_the_audit(db, s: Snap):
    a = batch(s, s.item, "SS-A")
    move(s, a, "10", at(YESTERDAY, 10))
    snapshot.run(db, NOW)
    audit = db.scalars(
        select(AuditLog).where(AuditLog.table_name == "stock_snapshot", AuditLog.action == "insert")
    ).all()
    assert len(audit) == 1 and audit[0].user_id is None and audit[0].organisation_id == s.org
    assert db.info["actor"] is s.actor  # the caller's actor is back


# --- AC1: the run lock ----------------------------------------------------------------------------


def test_a_run_while_another_holds_the_lock_reports_in_progress_and_changes_nothing(engine):
    with own_session(engine) as one, own_session(engine) as two:
        assert snapshot.try_lock(one)
        result = snapshot.run(two, NOW)
        assert result.in_progress and result.organisations == []
        assert not two.in_transaction(), "a run in progress left its transaction open"
        one.rollback()
        assert snapshot.try_lock(two), "the lock outlived the first run's transaction"
        two.rollback()


def test_two_runs_in_parallel_one_works_and_the_other_reports_in_progress(engine, monkeypatch):
    inside, release = threading.Event(), threading.Event()
    worked: list[int] = []

    def paused(db: Session, now: datetime, day: date | None, result: Any) -> None:
        inside.set()
        release.wait(10)
        worked.append(1)  # the real work is the other tests'; here only the lock is contended

    monkeypatch.setattr(snapshot, "_run_organisations", paused)
    results: list[snapshot.RunResult] = []

    def first() -> None:
        with own_session(engine) as session:
            results.append(snapshot.run(session, NOW))

    worker = threading.Thread(target=first, daemon=True)
    worker.start()
    try:
        assert inside.wait(10), "the first run never took the lock"
        with own_session(engine) as session:
            results.append(snapshot.run(session, NOW))
    finally:
        release.set()
        worker.join(20)
    assert not worker.is_alive(), "the first run never finished"
    assert sorted(r.in_progress for r in results) == [False, True]
    assert worked == [1]


# --- AC2: the low_stock notice ----------------------------------------------------------------------


def _notices(db: Session, branch_id: int) -> list[Notification]:
    return list(
        db.scalars(
            select(Notification)
            .where(Notification.branch_id == branch_id, Notification.kind == "low_stock")
            .order_by(Notification.id)
        )
    )


@pytest.fixture
def pharmacists(db, s: Snap) -> list[int]:
    one = role_user(db, s.world, "orga.ss.pharm1", "pharmacist", s.branch)
    two = role_user(db, s.world, "orga.ss.pharm2", "pharmacist", s.branch)
    role_user(db, s.world, "orga.ss.pharm3", "pharmacist", s.other)  # works at the other branch
    role_user(db, s.world, "orga.ss.mgr", "manager", s.branch)  # not a pharmacist
    return sorted([one.id, two.id])


def test_low_stock_is_raised_once_to_the_pharmacists_for_items_newly_at_or_below(db, s: Snap, pharmacists):
    s.item.reorder_level = D("5")
    s.item.name = SECRET
    db.flush()
    a = batch(s, s.item, "SS-A")
    move(s, a, "10", at(YESTERDAY - timedelta(days=3), 10))
    move(s, a, "-5", at(YESTERDAY, 12))  # 5 at the end of yesterday: at the level, newly
    result = snapshot.run(db, NOW)
    notices = _notices(db, s.branch.id)
    assert sorted(n.recipient_user_id for n in notices) == pharmacists
    assert {n.title for n in notices} == {"1 item at or below its reorder level"}
    assert all(SECRET not in n.title for n in notices)
    assert {(n.link, n.record_table, n.record_id) for n in notices} == {
        ("/pharmacy/stock?tab=reorder", "stock_snapshot", YESTERDAY.isoformat())
    }
    assert branch_result(result, s.org, s.branch.id).low_items == 1
    snapshot.run(db, NOW)  # the same day again: no second notice
    snapshot.run(db, NOW, day=YESTERDAY)
    assert len(_notices(db, s.branch.id)) == 2


def test_items_already_low_the_day_before_or_without_a_level_raise_nothing(db, s: Snap, pharmacists):
    s.item.reorder_level = D("5")  # low on both days
    other = medicine(db, s.org, "SS-M3")  # no level: never notified
    db.flush()
    a = batch(s, s.item, "SS-A")
    move(s, a, "3", at(YESTERDAY - timedelta(days=3), 10))
    move(s, a, "-1", at(YESTERDAY, 12))
    b = batch(s, other, "SS-B")
    move(s, b, "2", at(YESTERDAY - timedelta(days=3), 10))
    move(s, b, "-2", at(YESTERDAY, 12))
    s.item2.reorder_level = D("4")  # never had stock: at or below on both days, not newly
    db.flush()
    result = snapshot.run(db, NOW)
    assert _notices(db, s.branch.id) == []
    assert branch_result(result, s.org, s.branch.id).notified == 0


def test_an_item_whose_batch_expired_falls_to_its_level(db, s: Snap, pharmacists):
    s.item.reorder_level = D("2")
    db.flush()
    a = batch(s, s.item, "SS-A", expiry=YESTERDAY - timedelta(days=1))  # expired on yesterday's clock
    move(s, a, "10", at(YESTERDAY - timedelta(days=5), 10))
    snapshot.run(db, NOW)
    assert {n.title for n in _notices(db, s.branch.id)} == {"1 item at or below its reorder level"}


def test_one_notice_per_branch_for_a_catch_up_compared_with_the_day_before_it(db, s: Snap, pharmacists):
    s.item.reorder_level = D("5")
    s.item2.reorder_level = D("1")
    db.flush()
    a = batch(s, s.item, "SS-A")
    b = batch(s, s.item2, "SS-B")
    move(s, a, "10", at(YESTERDAY - timedelta(days=10), 10))
    move(s, b, "4", at(YESTERDAY - timedelta(days=10), 10))
    snapshot.run(db, run_at(YESTERDAY - timedelta(days=4)))  # records up to 5 days before yesterday
    db.execute(Notification.__table__.delete().where(Notification.branch_id == s.branch.id))
    move(s, a, "-6", at(YESTERDAY - timedelta(days=2), 10))  # newly low during the gap
    move(s, b, "-3", at(YESTERDAY, 10))  # newly low on the last day
    result = snapshot.run(db, NOW)
    assert len(branch_result(result, s.org, s.branch.id).days) == 5
    notices = _notices(db, s.branch.id)
    assert len(notices) == len(pharmacists)
    assert {(n.title, n.record_id) for n in notices} == {
        ("2 items at or below their reorder level", YESTERDAY.isoformat())
    }


def test_each_branch_gets_its_own_notice(db, s: Snap, pharmacists):
    s.item.reorder_level = D("5")
    db.flush()
    here = batch(s, s.item, "SS-H")
    there = batch(s, s.item, "SS-T", actor=s.other_actor)
    move(s, here, "9", at(YESTERDAY - timedelta(days=2), 10))
    move(s, here, "-5", at(YESTERDAY, 10))
    move(s, there, "9", at(YESTERDAY - timedelta(days=2), 10), actor=s.other_actor)  # stays above
    snapshot.run(db, NOW)
    assert len(_notices(db, s.branch.id)) == 2 and _notices(db, s.other.id) == []


def test_an_emptied_branch_is_not_notified_again_for_items_already_low(db, s: Snap, pharmacists):
    """Review 7893119072 F1: a day with no stock writes no snapshot row, so the next run must start
    after the last day the job evaluated (not the last day with rows) and compare with it."""
    s.item.reorder_level = D("5")
    db.flush()
    a = batch(s, s.item, "SS-R")
    move(s, a, "10", at(YESTERDAY - timedelta(days=10), 10))
    snapshot.run(db, run_at(YESTERDAY - timedelta(days=4)))  # records up to Y-5
    move(s, a, "-10", at(YESTERDAY - timedelta(days=3), 10))  # the whole branch is now empty
    snapshot.run(db, run_at(YESTERDAY))  # Y-4 .. Y-2: newly low, one notice per pharmacist
    assert len(_notices(db, s.branch.id)) == len(pharmacists)
    result = snapshot.run(db, NOW)  # Y-1 only: already low at Y-2, not newly
    assert branch_result(result, s.org, s.branch.id).days == [YESTERDAY]
    snapshot.run(db, run_at(TODAY + timedelta(days=1)))
    snapshot.run(db, run_at(TODAY + timedelta(days=2)))
    assert len(_notices(db, s.branch.id)) == len(pharmacists)


# --- The command line (exit codes; counts only) ----------------------------------------------------


def _fake_run(result: snapshot.RunResult, seen: dict[str, Any]) -> Any:
    def fake(
        db: Session, now: datetime | None = None, *, day: date | None = None, dry_run: bool = False
    ) -> snapshot.RunResult:
        seen.update(day=day, dry_run=dry_run)
        result.dry_run, result.day = dry_run, day
        return result

    return fake


def _done() -> snapshot.RunResult:
    branch = snapshot.BranchResult(1, "ORGA1", days=[YESTERDAY], rows=12, low_items=2, notified=1)
    return snapshot.RunResult(organisations=[snapshot.OrganisationResult(1, "ORGA", branches=[branch])])


def test_the_command_prints_counts_and_exits_0(monkeypatch, capsys):
    seen: dict[str, Any] = {}
    monkeypatch.setattr(snapshot, "run", _fake_run(_done(), seen))
    assert cli.main(["stock-snapshot", "--date", "2026-12-01", "--dry-run"]) == 0
    assert seen == {"day": date(2026, 12, 1), "dry_run": True}
    out = capsys.readouterr().out
    assert "ORGA" in out and "1 day" in out and "12 rows" in out and "dry run" in out


def test_the_command_reports_a_run_in_progress_and_exits_0(monkeypatch, capsys):
    monkeypatch.setattr(snapshot, "run", _fake_run(snapshot.RunResult(in_progress=True), {}))
    assert cli.main(["stock-snapshot"]) == 0
    assert "Another stock-snapshot run is in progress; nothing done." in capsys.readouterr().out


def test_the_command_exits_1_when_an_organisation_failed(monkeypatch):
    failed = snapshot.RunResult(organisations=[snapshot.OrganisationResult(1, "ORGA", failed="RuntimeError")])
    monkeypatch.setattr(snapshot, "run", _fake_run(failed, {}))
    assert cli.main(["stock-snapshot"]) == 1


def test_the_command_refuses_a_bad_date(monkeypatch):
    seen: dict[str, Any] = {}
    monkeypatch.setattr(snapshot, "run", _fake_run(snapshot.RunResult(), seen))
    assert cli.main(["stock-snapshot", "--date", "yesterday"]) == 2
    assert seen == {}


# --- The scheduler files (AC5) ---------------------------------------------------------------------


def test_the_cron_sample_names_the_command_in_both_variants():
    path = REPO / "deploy" / "cron" / "renew-stock-snapshot"
    assert path.is_file(), "the cron sample is missing"
    sample = path.read_text(encoding="utf-8")
    lines = [
        ln
        for ln in sample.splitlines()
        if "stock-snapshot" in ln and ln.lstrip().startswith(("30 0", "# 30 0"))
    ]
    assert any(".venv/bin/python -m app.cli stock-snapshot" in ln for ln in lines), sample
    assert any("docker compose exec -T api python -m app.cli stock-snapshot" in ln for ln in lines), sample
    assert "<app-user>" in sample and "<app-dir>" in sample and "<log-dir>" in sample


def test_the_readme_gives_the_windows_task_and_the_ubuntu_cron_steps():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("## Daily stock snapshot (F-14)") :]
    section = section[: section.index("\n## ", 4)]
    assert 'schtasks /Create /TN "Renew stock snapshot" /SC DAILY /ST 00:30' in section
    assert "python -m app.cli stock-snapshot" in section
    assert "30 0 * * * cd <app>/backend && .venv/bin/python -m app.cli stock-snapshot" in section
    assert "docker compose exec -T api python -m app.cli stock-snapshot" in section
    assert "/etc/cron.d/renew-stock-snapshot" in section and "grep CRON /var/log/syslog" in section
    steps = section[section.index("**Ubuntu server: cron.**") :]
    assert steps.index("Fill in `<app-user>`") < steps.index("sudo install")


def test_snapshot_rows_count_matches_a_query(db, s: Snap):
    """The counts the command prints are the rows stored."""
    a = batch(s, s.item, "SS-A")
    b = batch(s, s.item2, "SS-B")
    move(s, a, "1", at(YESTERDAY, 10))
    move(s, b, "1", at(YESTERDAY, 10))
    result = snapshot.run(db, NOW)
    stored = db.scalar(
        select(func.count()).select_from(StockSnapshot).where(StockSnapshot.organisation_id == s.org)
    )
    assert org_result(result, s.org).rows == stored == 2
