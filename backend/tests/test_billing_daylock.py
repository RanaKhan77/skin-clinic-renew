"""The day lock with two real sessions (F-11-T1; task #96 AC3; PO decision 6; tech spec #95 §Architecture,
Day close and the day lock; Open architecture decision 17).

Every money write dated to a day takes the branch's day lock shared and then checks that the day has no
active close; a close or a reopen takes it exclusive. So a close waits for a write in flight, and a
write that waited sees the close. Like the other two-session tests, the data here is committed to the
test database (audit off, so nothing append-only is written) and removed at the end. All names are
invented.
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import Connection, delete, select, text
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic
from app.modules.access.models import AppUser
from app.modules.audit.models import AuditLog
from app.modules.billing import daylock
from app.modules.org.models import Branch, Organisation
from tests.conftest import PASSWORD

WAIT_SECONDS = 5.0
JOIN_SECONDS = 15.0
DAY = date(2026, 12, 21)
CLOSER: list[int] = []  # the committed user who reopens, while a test runs


@contextmanager
def _own_session(engine) -> Iterator[Session]:
    """A session on a dedicated connection with a lock timeout, so nothing here can hang."""
    conn: Connection = engine.connect()
    conn.execute(text("SET lock_timeout = '10s'"))
    conn.commit()
    session = Session(bind=conn, expire_on_commit=False)
    session.info["audit_disabled"] = True
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        conn.rollback()
        conn.execute(text("RESET lock_timeout"))
        conn.commit()
        conn.close()


@contextmanager
def _committed_branches(engine) -> Iterator[tuple[int, int, int]]:
    """An invented organisation with two branches and a user who reopens, committed; removed afterwards
    with its closes."""
    from app.modules.billing.models import DayClose

    with _own_session(engine) as setup:
        org_id: int | None = None
        try:
            gen = Synthetic(setup, seed=96)
            org = gen.organisation("DAYX")
            org_id = org.id
            first, second = gen.branch(org, "DAYX1"), gen.branch(org, "DAYX2")
            CLOSER.append(gen.user(org, "dayx.closer", PASSWORD, roles=[], branches=[]).id)
            setup.commit()
            yield org_id, first.id, second.id
        finally:
            setup.rollback()
            if org_id is not None:
                assert setup.scalar(select(AuditLog.id).where(AuditLog.organisation_id == org_id)) is None
                setup.execute(delete(DayClose).where(DayClose.organisation_id == org_id))
                setup.execute(delete(AppUser).where(AppUser.organisation_id == org_id))
                CLOSER.clear()
                setup.execute(delete(Branch).where(Branch.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _actor(org_id: int) -> Actor:
    return Actor(user_id=None, organisation_id=org_id, all_branches=True)


def _close(session: Session, org_id: int, branch_id: int, day: date, *, status: str = "closed") -> None:
    from app.modules.billing.models import DayClose

    zero = Decimal("0.00")
    reopened = status == "reopened"
    session.add(
        DayClose(
            organisation_id=org_id,
            branch_id=branch_id,
            business_date=day,
            status=status,
            opening_cash=zero,
            opening_source="carried",
            collected=zero,
            refunded=zero,
            expenses=zero,
            expected_cash=zero,
            counted_cash=zero,
            difference=zero,
            by_mode={},
            reopen_reason="Invented recount" if reopened else None,
            reopened_at=datetime.now(UTC) if reopened else None,
            reopened_by=CLOSER[0] if reopened else None,
        )
    )
    session.flush()


def _pid(session: Session) -> int:
    return int(session.scalar(text("SELECT pg_backend_pid()")) or 0)


def _waits_on_a_lock(engine, pid_ready: threading.Event, pid: list[int]) -> bool:
    if not pid_ready.wait(WAIT_SECONDS):
        return False
    deadline = time.monotonic() + WAIT_SECONDS
    with engine.connect() as watcher:
        while time.monotonic() < deadline:
            kind = watcher.execute(
                text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid[0]}
            ).scalar()
            watcher.rollback()
            if kind == "Lock":
                return True
            time.sleep(0.05)
    return False


def test_the_lock_key_is_stable_and_differs_by_branch_and_day():
    key = daylock.lock_key(7, DAY)
    assert key == daylock.lock_key(7, DAY)
    assert -(2**63) <= key < 2**63
    assert len({key, daylock.lock_key(8, DAY), daylock.lock_key(7, date(2026, 12, 22))}) == 3


def test_a_close_waits_for_a_write_in_flight(engine):
    with (
        _committed_branches(engine) as (org_id, branch_id, _),
        _own_session(engine) as write,
        _own_session(engine) as close,
    ):
        daylock.hold(write, branch_id, DAY)
        daylock.ensure_open(write, _actor(org_id), branch_id, DAY)
        outcome: dict[str, str] = {}
        pid: list[int] = []
        pid_ready = threading.Event()

        def run_close() -> None:
            try:
                pid.append(_pid(close))
                pid_ready.set()
                daylock.hold(close, branch_id, DAY, exclusive=True)
                outcome["write_committed_first"] = str(write_committed.is_set())
                _close(close, org_id, branch_id, DAY)
                close.commit()
            except Exception as exc:
                close.rollback()
                outcome["error"] = repr(exc)

        write_committed = threading.Event()
        worker = threading.Thread(target=run_close, daemon=True)
        worker.start()
        try:
            assert _waits_on_a_lock(engine, pid_ready, pid), f"the close did not wait: {outcome}"
            assert worker.is_alive()
            write_committed.set()
            write.commit()
        finally:
            write.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the close never finished"
        assert outcome == {"write_committed_first": "True"}, outcome


def test_a_write_that_waited_sees_the_close(engine):
    with (
        _committed_branches(engine) as (org_id, branch_id, other_branch),
        _own_session(engine) as close,
        _own_session(engine) as write,
    ):
        daylock.hold(close, branch_id, DAY, exclusive=True)
        _close(close, org_id, branch_id, DAY)
        outcome: dict[str, str] = {}
        pid: list[int] = []
        pid_ready = threading.Event()

        def run_write() -> None:
            try:
                pid.append(_pid(write))
                pid_ready.set()
                daylock.hold(write, branch_id, DAY)
                daylock.ensure_open(write, _actor(org_id), branch_id, DAY)
                outcome["result"] = "written"
            except Conflict as exc:
                outcome["result"] = exc.code
            except Exception as exc:
                outcome["error"] = repr(exc)
            finally:
                write.rollback()

        worker = threading.Thread(target=run_write, daemon=True)
        worker.start()
        try:
            assert _waits_on_a_lock(engine, pid_ready, pid), f"the write did not wait: {outcome}"
            close.commit()
        finally:
            close.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the write never finished"
        assert outcome == {"result": "day_closed"}, outcome
        # The closed day refuses with the stated message; another branch or day stays open.
        with pytest.raises(Conflict) as exc:
            daylock.ensure_open(write, _actor(org_id), branch_id, DAY)
        assert exc.value.message == "This day is closed. An administrator can reopen it."
        daylock.ensure_open(write, _actor(org_id), other_branch, DAY)
        daylock.ensure_open(write, _actor(org_id), branch_id, date(2026, 12, 22))
        write.rollback()


def test_two_writes_share_the_lock_and_a_reopened_close_does_not_block(engine):
    with (
        _committed_branches(engine) as (org_id, branch_id, _),
        _own_session(engine) as first,
        _own_session(engine) as second,
    ):
        daylock.hold(first, branch_id, DAY)
        done = threading.Event()

        def run_second() -> None:
            daylock.hold(second, branch_id, DAY)
            done.set()
            second.rollback()

        worker = threading.Thread(target=run_second, daemon=True)
        worker.start()
        assert done.wait(WAIT_SECONDS), "a second shared holder waited for the first"
        worker.join(JOIN_SECONDS)
        first.rollback()
        _close(first, org_id, branch_id, DAY, status="reopened")
        first.commit()
        daylock.hold(second, branch_id, DAY)
        daylock.ensure_open(second, _actor(org_id), branch_id, DAY)
        second.rollback()


def test_another_organisations_close_is_never_seen(engine):
    with (
        _committed_branches(engine) as (org_id, branch_id, _),
        _own_session(engine) as session,
    ):
        _close(session, org_id, branch_id, DAY)
        session.commit()
        stranger = Actor(user_id=None, organisation_id=org_id + 10_000, all_branches=True)
        daylock.ensure_open(session, stranger, branch_id, DAY)
        session.rollback()
