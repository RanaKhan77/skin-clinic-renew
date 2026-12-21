"""Number series engine and administration (F-03-T03; REQ-REG-002, D-04, Master PRD §11 Numbering;
PRD #19 req. 8, 9, 12; tech spec #19 req. 8-9; inv#2, inv#3, inv#5, inv#6, inv#9, inv#11).

AC1 pattern, padding and the financial year; AC2 concurrency and roll-back; AC3 raise-only
administration; AC4 loaded last numbers, organisation-wide and branch series, ``ensure_series``;
AC5 isolation and permissions. All names, codes and numbers are invented.
"""

import importlib
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from types import ModuleType
from typing import Any

import pytest
from sqlalchemy import Connection, delete, func, select, text
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.errors import Conflict
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic
from app.modules.audit.models import AuditLog
from app.modules.org.models import Branch, Organisation
from app.modules.settings.models import NumberSeries, NumberSeriesCounter
from tests.conftest import PASSWORD, sign_in

API = "/api/v1/admin/number-series"

# 31 March 2027, 23:30 and 1 April 2027, 00:01 in India (UTC+05:30).
LAST_EVENING_IST = datetime(2027, 3, 31, 18, 0, tzinfo=UTC)
FIRST_MINUTE_IST = datetime(2027, 3, 31, 18, 31, tzinfo=UTC)
MID_YEAR = datetime(2026, 9, 15, 6, 0, tzinfo=UTC)


def _numbering() -> ModuleType:
    try:
        return importlib.import_module("app.modules.settings.numbering")
    except ModuleNotFoundError as exc:  # reported as a failed assertion, not a collection error
        pytest.fail(f"app.modules.settings.numbering is missing ({exc})")


def _next(
    db: Session, branch: Branch | None, key: str, at: datetime = MID_YEAR, *, org_id: int | None = None
):
    organisation_id = org_id if org_id is not None else branch.organisation_id  # type: ignore[union-attr]
    return _numbering().next_number(
        db, organisation_id=organisation_id, branch_id=branch.id if branch else None, key=key, at=at
    )


def _err(r: Any) -> str:
    return r.json().get("error", {}).get("code", "")


def _series(db: Session, organisation_id: int, branch_id: int | None, key: str) -> NumberSeries | None:
    query = select(NumberSeries).where(
        NumberSeries.organisation_id == organisation_id, NumberSeries.key == key
    )
    query = query.where(
        NumberSeries.branch_id.is_(None) if branch_id is None else NumberSeries.branch_id == branch_id
    )
    return db.scalar(query)


def _counter(db: Session, series: NumberSeries, period: str) -> NumberSeriesCounter | None:
    return db.scalar(
        select(NumberSeriesCounter)
        .where(NumberSeriesCounter.series_id == series.id, NumberSeriesCounter.period == period)
        .execution_options(populate_existing=True)
    )


@pytest.fixture
def admin(client, world):
    return sign_in(client, world.users["admin"].username)


def _entry(rows: list[dict[str, Any]], key: str, branch_id: int | None) -> dict[str, Any]:
    found = [r for r in rows if r["key"] == key and r["branch_id"] == branch_id]
    assert len(found) == 1, (key, branch_id, rows)
    return found[0]


def _rows(client, headers) -> list[dict[str, Any]]:
    r = client.get(API, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _put(client, headers, body: dict[str, Any]) -> Any:
    return client.put(API, headers=headers, json=body)


def _body(row: dict[str, Any], **changes: Any) -> dict[str, Any]:
    body = {
        "branch_id": row["branch_id"],
        "key": row["key"],
        "pattern": row["pattern"],
        "padding": row["padding"],
        "reset_rule": row["reset_rule"],
        "next_number": None,
        "version": row["version"],
    }
    body.update(changes)
    return body


# --- AC1: pattern, padding, financial year -------------------------------------------------------


def test_ac1_catalogue_holds_the_section_11_series():
    series = _numbering().SERIES
    assert {"patient", "receipt", "purchase", "item_code", "employee_code"} <= set(series)
    assert series["patient"].per_branch and series["patient"].reset_rule == "never"
    assert series["receipt"].per_branch and series["receipt"].reset_rule == "financial_year"
    assert series["purchase"].reset_rule == "financial_year"
    # F-14-T1 (tech spec #86 decision 14): purchase returns and supplier payments, per branch.
    assert series["purchase_return"].pattern == "{branch}/PR/{fy}/{number}"
    assert series["supplier_payment"].pattern == "{branch}/SP/{fy}/{number}"
    for key, label in (("purchase_return", "Purchase return"), ("supplier_payment", "Supplier payment")):
        assert series[key].label == label and series[key].per_branch, key
        assert series[key].padding == 5 and series[key].reset_rule == "financial_year", key
    assert not series["item_code"].per_branch and not series["employee_code"].per_branch
    for definition in series.values():
        assert "{number}" in definition.pattern
        if definition.reset_rule == "financial_year":
            assert "{fy}" in definition.pattern


def test_ac1_numbers_follow_the_pattern_and_padding(db, world):
    branch = world.branches[0]
    numbering = _numbering()
    series = numbering.ensure_series(
        db, organisation_id=branch.organisation_id, branch_id=branch.id, key="patient"
    )
    series.pattern, series.padding = "{branch}-{fy}-{number}", 4
    db.flush()
    assert _next(db, branch, "patient") == f"{branch.code}-2026-27-0001"
    assert _next(db, branch, "patient") == f"{branch.code}-2026-27-0002"
    series.pattern, series.padding = "P{number}", 0
    db.flush()
    assert _next(db, branch, "patient") == "P3"


def test_ac1_default_patient_number_starts_with_the_branch_code(db, world):
    branch = world.branches[0]
    first = _next(db, branch, "patient")
    assert first.startswith(branch.code) and first.endswith("1")


def test_ac1_financial_year_series_moves_and_restarts_on_1_april_in_the_branch_time_zone(db, world):
    branch = world.branches[0]  # Asia/Kolkata
    assert branch.time_zone == "Asia/Kolkata"
    numbering = _numbering()
    series = numbering.ensure_series(
        db, organisation_id=branch.organisation_id, branch_id=branch.id, key="receipt"
    )
    series.pattern, series.padding = "R/{fy}/{number}", 3
    db.flush()
    assert _next(db, branch, "receipt", LAST_EVENING_IST) == "R/2026-27/001"
    assert _next(db, branch, "receipt", LAST_EVENING_IST) == "R/2026-27/002"
    # One minute after midnight in India it is already 1 April (still 31 March in UTC).
    assert _next(db, branch, "receipt", FIRST_MINUTE_IST) == "R/2027-28/001"
    assert _next(db, branch, "receipt", FIRST_MINUTE_IST) == "R/2027-28/002"
    assert numbering.financial_year_label(LAST_EVENING_IST, "Asia/Kolkata", 4) == "2026-27"
    assert numbering.financial_year_label(FIRST_MINUTE_IST, "Asia/Kolkata", 4) == "2027-28"


def test_ac1_the_branch_time_zone_decides_the_period(db, world):
    branch = world.branches[1]
    branch.time_zone = "UTC"
    db.flush()
    numbering = _numbering()
    series = numbering.ensure_series(
        db, organisation_id=branch.organisation_id, branch_id=branch.id, key="receipt"
    )
    series.pattern = "{fy}/{number}"
    series.padding = 0
    db.flush()
    # 18:31 UTC on 31 March: still the old financial year in a UTC branch.
    assert _next(db, branch, "receipt", FIRST_MINUTE_IST) == "2026-27/1"


def test_ac1_start_month_comes_from_the_setting(db, world, set_setting):
    branch = world.branches[0]
    set_setting("numbering.financial_year_start_month", 1, organisation_id=world.organisation.id)
    numbering = _numbering()
    series = numbering.ensure_series(
        db, organisation_id=branch.organisation_id, branch_id=branch.id, key="receipt"
    )
    series.pattern, series.padding = "{fy}/{number}", 0
    db.flush()
    assert _next(db, branch, "receipt", datetime(2026, 12, 31, 17, 0, tzinfo=UTC)) == "2026/1"
    # 1 January 2027 00:30 in India restarts the series.
    assert _next(db, branch, "receipt", datetime(2026, 12, 31, 19, 0, tzinfo=UTC)) == "2027/1"
    assert numbering.financial_year_label(MID_YEAR, "Asia/Kolkata", 7) == "2026-27"
    assert numbering.financial_year_label(MID_YEAR, "Asia/Kolkata", 10) == "2025-26"


def test_ac1_a_never_reset_series_continues_across_the_year(db, world):
    branch = world.branches[0]
    numbering = _numbering()
    series = numbering.ensure_series(
        db, organisation_id=branch.organisation_id, branch_id=branch.id, key="patient"
    )
    series.pattern, series.padding = "{number}", 0
    db.flush()
    assert _next(db, branch, "patient", LAST_EVENING_IST) == "1"
    assert _next(db, branch, "patient", FIRST_MINUTE_IST) == "2"
    assert {
        c.period
        for c in db.scalars(select(NumberSeriesCounter).where(NumberSeriesCounter.series_id == series.id))
    } == {""}


# --- AC2: roll-back and concurrency ---------------------------------------------------------------


def test_ac2_a_rolled_back_save_releases_its_number(db, world):
    branch = world.branches[0]
    _numbering().ensure_series(db, organisation_id=branch.organisation_id, branch_id=branch.id, key="patient")
    first = _next(db, branch, "patient")
    savepoint = db.begin_nested()
    second = _next(db, branch, "patient")
    savepoint.rollback()  # the record's save failed
    again = _next(db, branch, "patient")
    assert second == again
    assert first != again


WAIT_SECONDS = 5.0
JOIN_SECONDS = 15.0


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
def _committed_branch(engine) -> Iterator[tuple[int, int]]:
    """An invented organisation with one branch and its patient series, committed; removed after."""
    with _own_session(engine) as setup:
        org_id: int | None = None
        try:
            gen = Synthetic(setup, seed=77)
            org = gen.organisation("SERX")
            org_id = org.id
            branch = gen.branch(org, "SERX1")
            series = _numbering().ensure_series(
                setup, organisation_id=org.id, branch_id=branch.id, key="patient"
            )
            series.pattern, series.padding = "{number}", 0
            setup.commit()
            yield org_id, branch.id
        finally:
            setup.rollback()
            if org_id is not None:
                assert setup.scalar(select(AuditLog.id).where(AuditLog.organisation_id == org_id)) is None
                setup.execute(
                    delete(NumberSeriesCounter).where(NumberSeriesCounter.organisation_id == org_id)
                )
                setup.execute(delete(NumberSeries).where(NumberSeries.organisation_id == org_id))
                setup.execute(delete(Branch).where(Branch.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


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


def _race(engine, *, first_commits: bool, existing_counter: bool = False) -> tuple[str, str]:
    """Session 1 takes a number and keeps its transaction open; session 2 asks for the same series
    on its own connection and must wait. Then session 1 commits (or rolls back).

    With ``existing_counter`` a first number is taken and committed beforehand, so session 2 waits
    on the row lock of ``UPDATE … RETURNING`` on a committed counter row (the steady state), not on
    the speculative insert of a new counter (Verify R5)."""
    with (
        _committed_branch(engine) as (org_id, branch_id),
        _own_session(engine) as first,
        _own_session(engine) as second,
    ):
        numbering = _numbering()
        outcome: dict[str, str] = {}
        pid: list[int] = []
        pid_ready = threading.Event()
        if existing_counter:
            numbering.next_number(
                first, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR
            )
            first.commit()
        taken = numbering.next_number(
            first, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR
        )

        def take() -> None:
            try:
                pid.append(_pid(second))  # inside the transaction that asks for the number
                pid_ready.set()
                outcome["second"] = numbering.next_number(
                    second, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR
                )
                second.commit()
            except Exception as exc:
                second.rollback()
                outcome["error"] = repr(exc)

        worker = threading.Thread(target=take, daemon=True)
        worker.start()
        try:
            assert _waits_on_a_lock(engine, pid_ready, pid), f"the second request did not wait: {outcome}"
            assert worker.is_alive()
            if first_commits:
                first.commit()
            else:
                first.rollback()
        finally:
            first.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the second request never finished"
        assert "error" not in outcome, outcome
        return taken, outcome["second"]


def test_ac2_two_connections_never_get_the_same_number(engine):
    first, second = _race(engine, first_commits=True)
    assert (first, second) == ("1", "2")


def test_ac2_a_rolled_back_save_on_another_connection_leaves_no_gap(engine):
    first, second = _race(engine, first_commits=False)
    assert (first, second) == ("1", "1")


def test_ac2_on_an_existing_counter_two_connections_never_get_the_same_number(engine):
    first, second = _race(engine, first_commits=True, existing_counter=True)
    assert (first, second) == ("2", "3")


def test_ac2_on_an_existing_counter_a_rolled_back_save_leaves_no_gap(engine):
    first, second = _race(engine, first_commits=False, existing_counter=True)
    assert (first, second) == ("2", "2")


def _actor(org_id: int) -> Actor:
    return Actor(None, org_id, frozenset(), True, None)


def _series_count(engine, org_id: int, key: str) -> int:
    with _own_session(engine) as check:
        return int(
            check.scalar(
                select(func.count())
                .select_from(NumberSeries)
                .where(NumberSeries.organisation_id == org_id, NumberSeries.key == key)
            )
            or 0
        )


def _first_save_race(engine, *, same_values: bool) -> dict[str, str]:
    """Verify R2: two first saves (version null) of a series not created yet, on two connections.
    Session 1 creates it and keeps its transaction open; session 2 must wait on the new row, then
    treat it as a repeat (same values) or as someone else's change (409), never answer 500."""
    with (
        _committed_branch(engine) as (org_id, branch_id),
        _own_session(engine) as first,
        _own_session(engine) as second,
    ):
        numbering = _numbering()
        outcome: dict[str, str] = {}
        pid: list[int] = []
        pid_ready = threading.Event()
        body: dict[str, Any] = {
            "branch_id": branch_id,
            "key": "receipt",
            "pattern": "{branch}/RC/{fy}/{number}",
            "padding": 6,
            "reset_rule": "financial_year",
            "next_number": None,
            "version": None,
        }
        numbering.update_series(first, _actor(org_id), **body, at=MID_YEAR)
        other = body if same_values else {**body, "padding": 7}

        def save() -> None:
            try:
                pid.append(_pid(second))
                pid_ready.set()
                numbering.update_series(second, _actor(org_id), **other, at=MID_YEAR)
                second.commit()
                outcome["second"] = "saved"
            except Conflict as exc:
                second.rollback()
                outcome["second"] = exc.code
            except Exception as exc:
                second.rollback()
                outcome["error"] = repr(exc)

        worker = threading.Thread(target=save, daemon=True)
        worker.start()
        try:
            assert _waits_on_a_lock(engine, pid_ready, pid), f"the second save did not wait: {outcome}"
            first.commit()
        finally:
            first.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the second save never finished"
        assert _series_count(engine, org_id, "receipt") == 1
        saved = first.scalar(
            select(NumberSeries.padding).where(
                NumberSeries.organisation_id == org_id, NumberSeries.key == "receipt"
            )
        )
        assert saved == 6  # the first save stands; nothing changed twice
        return outcome


def test_ac3_a_simultaneous_identical_first_save_is_a_repeat(engine):
    assert _first_save_race(engine, same_values=True) == {"second": "saved"}


def test_ac3_a_simultaneous_different_first_save_is_refused_as_stale(engine):
    assert _first_save_race(engine, same_values=False) == {"second": "stale_record"}


def test_ac3_simultaneous_opposite_reset_rule_switches_both_finish(engine):
    """Verify R4: two changes of one series that switch the reset rule in opposite directions (one
    read the series before a third change committed, one after) lock the same two counters. They
    must lock them in one order: both finish, one may be refused as stale, neither deadlocks."""
    with (
        _committed_branch(engine) as (org_id, branch_id),
        _own_session(engine) as setup,
        _own_session(engine) as first,
        _own_session(engine) as second,
        _own_session(engine) as holder,
    ):
        numbering = _numbering()
        series = numbering.ensure_series(setup, organisation_id=org_id, branch_id=branch_id, key="patient")
        numbering.next_number(setup, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR)
        series.pattern, series.reset_rule = "{fy}/{number}", "financial_year"
        setup.flush()
        numbering.next_number(setup, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR)
        setup.commit()  # both counters exist: "" and the financial year
        stale_copy = second.get_one(NumberSeries, series.id)  # the second change read it now ...
        assert stale_copy.reset_rule == "financial_year"
        series.reset_rule = "never"  # ... before this change committed
        setup.commit()
        current_version = series.version

        holder.execute(  # hold both counters, so both changes queue on their first lock
            select(NumberSeriesCounter.id).where(NumberSeriesCounter.series_id == series.id).with_for_update()
        ).all()

        outcome: dict[str, str] = {}

        def change(name: str, session: Session, reset_rule: str, version: int, pids: list[int],
                   ready: threading.Event) -> None:  # fmt: skip
            try:
                pids.append(_pid(session))
                ready.set()
                numbering.update_series(
                    session, _actor(org_id), branch_id=branch_id, key="patient",
                    pattern="{fy}/{number}", padding=0, reset_rule=reset_rule, next_number=None,
                    version=version, at=MID_YEAR,
                )  # fmt: skip
                session.commit()
                outcome[name] = "committed"
            except Conflict as exc:
                session.rollback()
                outcome[name] = exc.code
            except StaleDataError:
                session.rollback()
                outcome[name] = "stale_record"
            except Exception as exc:
                session.rollback()
                outcome[name] = repr(exc)

        workers = []
        for name, session, rule, version in (
            ("first", first, "financial_year", current_version),
            ("second", second, "never", stale_copy.version),
        ):
            pids: list[int] = []
            ready = threading.Event()
            worker = threading.Thread(
                target=change, args=(name, session, rule, version, pids, ready), daemon=True
            )
            worker.start()
            workers.append(worker)
            assert _waits_on_a_lock(engine, ready, pids), f"the {name} change did not wait: {outcome}"
        holder.rollback()
        for worker in workers:
            worker.join(JOIN_SECONDS)
        assert not any(w.is_alive() for w in workers), "a change never finished"
        assert set(outcome.values()) <= {"committed", "stale_record"}, outcome
        assert "committed" in outcome.values(), outcome


def test_ac3_a_raise_waiting_on_a_reset_rule_change_is_refused_as_stale(engine):
    """Verify N1: a raise that read the series, then waited for the counter lock while another
    change of the reset rule committed, must be checked against the series as it is now: 409,
    never a 200 written to the counter of the old reset rule."""
    with (
        _committed_branch(engine) as (org_id, branch_id),
        _own_session(engine) as setup,
        _own_session(engine) as first,
        _own_session(engine) as second,
    ):
        numbering = _numbering()
        series = numbering.ensure_series(setup, organisation_id=org_id, branch_id=branch_id, key="patient")
        series.pattern = "{fy}/{number}"
        setup.flush()
        for _ in range(3):
            numbering.next_number(
                setup, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR
            )
        setup.commit()
        loaded = series.version
        common: dict[str, Any] = {"branch_id": branch_id, "key": "patient", "pattern": "{fy}/{number}"}

        # Session 1 switches the series to restart every financial year and keeps it open.
        numbering.update_series(
            first, _actor(org_id), **common, padding=0, reset_rule="financial_year",
            next_number=None, version=loaded, at=MID_YEAR,
        )  # fmt: skip

        outcome: dict[str, str] = {}
        pid: list[int] = []
        pid_ready = threading.Event()

        def raise_next() -> None:  # the copy loaded before session 1's change
            try:
                pid.append(_pid(second))
                pid_ready.set()
                numbering.update_series(
                    second, _actor(org_id), **common, padding=0, reset_rule="never",
                    next_number=100, version=loaded, at=MID_YEAR,
                )  # fmt: skip
                second.commit()
                outcome["second"] = "committed"
            except Conflict as exc:
                second.rollback()
                outcome["second"] = exc.code
            except StaleDataError:
                second.rollback()
                outcome["second"] = "stale_record"
            except Exception as exc:
                second.rollback()
                outcome["error"] = repr(exc)

        worker = threading.Thread(target=raise_next, daemon=True)
        worker.start()
        try:
            assert _waits_on_a_lock(engine, pid_ready, pid), f"the raise did not wait: {outcome}"
            first.commit()
        finally:
            first.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the raise never finished"
        assert outcome == {"second": "stale_record"}, outcome
        setup.rollback()
        assert _counter(setup, series, "").last_number == 3  # type: ignore[union-attr]


def test_ac2_a_number_waiting_on_a_reset_rule_change_uses_the_new_period(engine):
    """Verify O3 (invariant 17): a number asked for while a change of the reset rule holds the
    counter is issued from the counter of the rule committed by that change, never from the old
    one: every number stays distinct."""
    with (
        _committed_branch(engine) as (org_id, branch_id),
        _own_session(engine) as setup,
        _own_session(engine) as first,
        _own_session(engine) as second,
    ):
        numbering = _numbering()
        series = numbering.ensure_series(setup, organisation_id=org_id, branch_id=branch_id, key="patient")
        series.pattern = "{fy}/{number}"
        setup.flush()
        issued = [
            numbering.next_number(
                setup, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR
            )
            for _ in range(3)
        ]
        setup.commit()
        label = issued[0].split("/")[0]

        # Session 1 switches the series to restart every financial year and keeps it open.
        numbering.update_series(
            first, _actor(org_id), branch_id=branch_id, key="patient", pattern="{fy}/{number}",
            padding=0, reset_rule="financial_year", next_number=None, version=series.version,
            at=MID_YEAR,
        )  # fmt: skip

        outcome: dict[str, str] = {}
        pid: list[int] = []
        pid_ready = threading.Event()

        def take() -> None:
            try:
                pid.append(_pid(second))
                pid_ready.set()
                outcome["second"] = numbering.next_number(
                    second, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR
                )
                second.commit()
            except Exception as exc:
                second.rollback()
                outcome["error"] = repr(exc)

        worker = threading.Thread(target=take, daemon=True)
        worker.start()
        try:
            assert _waits_on_a_lock(engine, pid_ready, pid), f"the number did not wait: {outcome}"
            first.commit()
        finally:
            first.rollback()
            worker.join(JOIN_SECONDS)
        assert not worker.is_alive(), "the waiting number was never issued"
        assert "error" not in outcome, outcome
        issued.append(outcome["second"])
        with _own_session(engine) as later:  # the next save, on its own connection
            issued.append(
                numbering.next_number(
                    later, organisation_id=org_id, branch_id=branch_id, key="patient", at=MID_YEAR
                )
            )
            later.commit()
        assert issued == [f"{label}/1", f"{label}/2", f"{label}/3", f"{label}/4", f"{label}/5"], issued
        assert len(set(issued)) == len(issued)
        assert _counter(setup, series, "").last_number == 3  # type: ignore[union-attr]
        assert _counter(setup, series, label).last_number == 5  # type: ignore[union-attr]


# --- AC3: administration (raise only, audited, format for the next number) -----------------------


def test_ac3_lowering_the_next_number_is_refused_and_changes_nothing(client, admin, db, world):
    branch = world.branches[0]
    for _ in range(5):
        _next(db, branch, "patient", datetime.now(UTC))
    row = _entry(_rows(client, admin), "patient", branch.id)
    assert row["next_number"] == 6
    series = _series(db, world.organisation.id, branch.id, "patient")
    assert series is not None
    before = (series.pattern, series.padding, series.reset_rule, series.version)
    r = _put(client, admin, _body(row, next_number=3, pattern="X{number}"))
    assert r.status_code == 422 and _err(r) == "number_cannot_be_lowered", r.text
    db.refresh(series)
    assert (series.pattern, series.padding, series.reset_rule, series.version) == before
    assert _counter(db, series, "").last_number == 5  # type: ignore[union-attr]
    assert _entry(_rows(client, admin), "patient", branch.id)["next_number"] == 6


def test_ac3_raising_the_next_number_is_accepted_and_audited(client, admin, db, world):
    branch = world.branches[0]
    row = _entry(_rows(client, admin), "patient", branch.id)
    assert row["next_number"] == 1
    r = _put(client, admin, _body(row, next_number=500))
    assert r.status_code == 200, r.text
    assert r.json()["next_number"] == 500
    first = _next(db, branch, "patient", datetime.now(UTC))
    assert first.endswith("500")
    events = list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.organisation_id == world.organisation.id, AuditLog.action == "number_series_raised"
            )
        )
    )
    assert len(events) == 1
    assert events[0].after["key"] == "patient" and events[0].after["branch_id"] == branch.id
    assert events[0].after["old_next_number"] == 1 and events[0].after["new_next_number"] == 500
    assert events[0].user_id == world.users["admin"].id


def test_ac3_a_next_number_beyond_the_allowed_range_is_refused(client, admin, db, world):
    """Verify R3: an out-of-range next number answers 422 and changes nothing (never a 500 from a
    bigint overflow); the highest allowed number keeps every formatted number within 12 digits."""
    branch = world.branches[0]
    row = _entry(_rows(client, admin), "patient", branch.id)
    for too_big in (10**12, 10**19):
        r = _put(client, admin, _body(row, next_number=too_big))
        assert r.status_code == 422, r.text
        assert r.json()["error"]["field"] == "next_number", r.text
    assert _entry(_rows(client, admin), "patient", branch.id)["next_number"] == 1
    r = _put(client, admin, _body(row, next_number=10**12 - 1))
    assert r.status_code == 200, r.text
    assert r.json()["next_number"] == 10**12 - 1


def test_ac3_a_format_change_applies_to_the_next_number_only(client, admin, db, world):
    branch = world.branches[0]
    issued = _next(db, branch, "patient", datetime.now(UTC))
    row = _entry(_rows(client, admin), "patient", branch.id)
    r = _put(client, admin, _body(row, pattern="NEW-{number}", padding=3))
    assert r.status_code == 200, r.text
    assert r.json()["preview"] == "NEW-002"
    following = _next(db, branch, "patient", datetime.now(UTC))
    assert following == "NEW-002"
    assert issued != following and issued.endswith("1")  # the issued number keeps its old format
    edits = db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.table_name == "number_series", AuditLog.organisation_id == world.organisation.id)
    )
    assert edits and edits >= 1  # the series edit is audited by the session hook


def test_ac3_an_outdated_copy_is_refused(client, admin, db, world):
    branch = world.branches[0]
    row = _entry(_rows(client, admin), "patient", branch.id)
    assert _put(client, admin, _body(row, padding=3)).status_code == 200
    r = _put(client, admin, _body(row, padding=4))  # the copy loaded before the first change
    assert r.status_code == 409 and _err(r) == "stale_record", r.text


def test_ac3_repeating_the_same_first_save_changes_nothing(client, admin, db, world):
    branch = world.branches[0]
    row = _entry(_rows(client, admin), "receipt", branch.id)
    assert row["version"] is None
    body = _body(row, padding=6)
    assert _put(client, admin, body).status_code == 200
    assert _put(client, admin, body).status_code == 200  # the repeated click
    rows = db.scalar(
        select(func.count())
        .select_from(NumberSeries)
        .where(
            NumberSeries.organisation_id == world.organisation.id,
            NumberSeries.branch_id == branch.id,
            NumberSeries.key == "receipt",
        )
    )
    assert rows == 1


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"pattern": "{branch}-"}, "pattern"),  # no {number}
        ({"pattern": "{number}-{number}"}, "pattern"),
        ({"pattern": "{branch}{year}{number}"}, "pattern"),  # unknown token
        ({"pattern": "{number"}, "pattern"),
        ({"pattern": "R/{number}", "reset_rule": "financial_year"}, "pattern"),  # yearly needs {fy}
        ({"padding": 13}, "padding"),
        ({"padding": -1}, "padding"),
        ({"reset_rule": "monthly"}, "reset_rule"),
    ],
)
def test_ac3_invalid_formats_are_refused(client, admin, world, changes, field):
    row = _entry(_rows(client, admin), "patient", world.branches[0].id)
    r = _put(client, admin, _body(row, **changes))
    assert r.status_code == 422, r.text
    assert r.json()["error"]["field"] == field, r.text


def test_ac3_an_organisation_wide_series_takes_no_branch(client, admin, world):
    rows = _rows(client, admin)
    item = _entry(rows, "item_code", None)
    r = _put(client, admin, _body(item, pattern="{branch}{number}"))
    assert r.status_code == 422 and r.json()["error"]["field"] == "pattern"
    r = _put(client, admin, _body(item, branch_id=world.branches[0].id))
    assert r.status_code == 422 and r.json()["error"]["field"] == "branch_id"
    patient = _entry(rows, "patient", world.branches[0].id)
    r = _put(client, admin, _body(patient, branch_id=None))
    assert r.status_code == 422 and r.json()["error"]["field"] == "branch_id"


def test_ac3_changing_the_reset_rule_never_repeats_a_number(client, admin, db, world):
    branch = world.branches[0]
    now = datetime.now(UTC)
    for _ in range(3):
        _next(db, branch, "patient", now)
    row = _entry(_rows(client, admin), "patient", branch.id)
    r = _put(client, admin, _body(row, pattern="{fy}/{number}", padding=0, reset_rule="financial_year"))
    assert r.status_code == 200, r.text
    label = _numbering().financial_year_label(now, branch.time_zone, 4)
    assert _next(db, branch, "patient", now) == f"{label}/4"


# --- AC4: loaded last numbers, organisation-wide and branch series, ensure_series ----------------


def test_ac4_numbering_continues_after_a_loaded_last_number(db, world):
    branch = world.branches[0]
    series = _numbering().ensure_series(
        db, organisation_id=world.organisation.id, branch_id=branch.id, key="patient"
    )
    series.pattern, series.padding = "{number}", 0
    # As migration (F-05) will load the current application's last number.
    db.add(
        NumberSeriesCounter(
            organisation_id=world.organisation.id, series_id=series.id, period="", last_number=1234
        )
    )
    db.flush()
    assert _next(db, branch, "patient") == "1235"


def test_ac4_organisation_wide_and_branch_series_are_kept_apart(db, world):
    one, two = world.branches
    numbering = _numbering()
    for branch in (one, two):
        series = numbering.ensure_series(
            db, organisation_id=world.organisation.id, branch_id=branch.id, key="patient"
        )
        series.pattern, series.padding = "{number}", 0
    item = numbering.ensure_series(db, organisation_id=world.organisation.id, branch_id=None, key="item_code")
    item.pattern, item.padding = "I{number}", 0
    db.flush()
    assert item.branch_id is None
    assert _next(db, one, "patient") == "1"
    assert _next(db, two, "patient") == "1"
    assert _next(db, one, "patient") == "2"
    # An organisation-wide series is one counter for every branch.
    assert _next(db, one, "item_code") == "I1"
    assert _next(db, two, "item_code") == "I2"
    assert _next(db, None, "item_code", org_id=world.organisation.id) == "I3"


def test_ac4_ensure_series_creates_a_bill_series_once(db, world):
    branch = world.branches[0]
    numbering = _numbering()
    first = numbering.ensure_series(
        db, organisation_id=world.organisation.id, branch_id=branch.id, key="bill.CONS"
    )
    again = numbering.ensure_series(
        db, organisation_id=world.organisation.id, branch_id=branch.id, key="bill.CONS"
    )
    assert first.id == again.id
    assert first.reset_rule == "financial_year" and "{fy}" in first.pattern and "{number}" in first.pattern
    count = db.scalar(
        select(func.count())
        .select_from(NumberSeries)
        .where(NumberSeries.organisation_id == world.organisation.id, NumberSeries.key == "bill.CONS")
    )
    assert count == 1
    assert _next(db, branch, "bill.CONS").endswith("00001")


def test_ac4_a_bill_series_must_be_created_first_and_keys_are_checked(db, world):
    branch = world.branches[0]
    numbering = _numbering()
    with pytest.raises(numbering.UnknownSeries):
        _next(db, branch, "bill.NOTMADE")
    with pytest.raises(numbering.UnknownSeries):
        _next(db, branch, "invented_series")
    with pytest.raises(numbering.UnknownSeries):
        numbering.ensure_series(
            db, organisation_id=world.organisation.id, branch_id=branch.id, key="bill.bad code"
        )
    with pytest.raises(numbering.UnknownSeries):  # a branch series needs its branch
        _next(db, None, "patient", org_id=world.organisation.id)


def test_ac4_listing_shows_each_series_with_its_next_number(client, admin, db, world):
    one, two = world.branches
    _numbering().ensure_series(db, organisation_id=world.organisation.id, branch_id=one.id, key="bill.PROC")
    for _ in range(2):
        _next(db, one, "receipt", datetime.now(UTC))
    rows = _rows(client, admin)
    for branch in (one, two):
        for key in ("patient", "receipt", "purchase"):
            _entry(rows, key, branch.id)
    for key in ("item_code", "employee_code"):
        _entry(rows, key, None)
    assert _entry(rows, "receipt", one.id)["next_number"] == 3
    assert _entry(rows, "receipt", two.id)["next_number"] == 1
    bill = _entry(rows, "bill.PROC", one.id)
    assert bill["version"] is not None and bill["next_number"] == 1
    assert not [r for r in rows if r["key"] == "bill.PROC" and r["branch_id"] == two.id]


def test_ac4_a_bill_series_can_be_edited_once_created_only(client, admin, db, world):
    branch = world.branches[0]
    body = {
        "branch_id": branch.id, "key": "bill.NOPE", "pattern": "{fy}/{number}", "padding": 3,
        "reset_rule": "financial_year", "next_number": None, "version": None,
    }  # fmt: skip
    r = _put(client, admin, body)
    assert r.status_code == 404, r.text


# --- AC5: isolation and permissions ---------------------------------------------------------------


def test_ac5_another_organisations_series_answer_not_found(client, admin, db, world, other_world):
    foreign_branch = other_world.branches[0]
    numbering = _numbering()
    foreign = numbering.ensure_series(
        db, organisation_id=other_world.organisation.id, branch_id=foreign_branch.id, key="patient"
    )
    foreign.pattern = "ZETA{number}"
    foreign_item = numbering.ensure_series(
        db, organisation_id=other_world.organisation.id, branch_id=None, key="item_code"
    )
    foreign_item.pattern = "ZETAITEM{number}"
    db.flush()
    _next(db, foreign_branch, "patient")
    r = client.get(API, headers=admin)
    assert r.status_code == 200
    assert "ZETA" not in r.text
    assert foreign_branch.id not in {row["branch_id"] for row in r.json()}
    body = {
        "branch_id": foreign_branch.id, "key": "patient", "pattern": "TAKEN{number}", "padding": 0,
        "reset_rule": "never", "next_number": 900, "version": foreign.version,
    }  # fmt: skip
    r = _put(client, admin, body)
    assert r.status_code == 404, r.text
    db.refresh(foreign)
    assert foreign.pattern == "ZETA{number}"
    assert _counter(db, foreign, "").last_number == 1  # type: ignore[union-attr]
    # The own organisation-wide series is a separate row; ORGB's is untouched.
    own_item = _entry(r_json := _rows(client, admin), "item_code", None)
    assert _put(client, admin, _body(own_item, pattern="OWN{number}")).status_code == 200
    db.refresh(foreign_item)
    assert foreign_item.pattern == "ZETAITEM{number}"
    assert r_json


def test_ac5_a_branch_the_user_cannot_see_answers_not_found(client, db, world):
    one, two = world.branches
    gen = Synthetic(db, seed=31)
    role = gen.role(world.organisation, "series_keeper", ["admin.settings.view", "admin.settings.manage"])
    gen.user(world.organisation, "series.keeper", PASSWORD, roles=[role], branches=[one])
    headers = sign_in(client, "series.keeper")
    rows = _rows(client, headers)
    assert {r["branch_id"] for r in rows} == {one.id, None}
    _numbering().ensure_series(db, organisation_id=world.organisation.id, branch_id=two.id, key="patient")
    body = {
        "branch_id": two.id, "key": "patient", "pattern": "{number}", "padding": 0,
        "reset_rule": "never", "next_number": 50, "version": 1,
    }  # fmt: skip
    r = _put(client, headers, body)
    assert r.status_code == 404, r.text
    own = _entry(rows, "patient", one.id)
    assert _put(client, headers, _body(own, padding=2)).status_code == 200


def test_ac5_routes_without_the_permission_answer_forbidden(client, db, world):
    desk = sign_in(client, world.users[f"desk_{world.branches[0].code}"].username)
    assert client.get(API, headers=desk).status_code == 403
    body = {
        "branch_id": world.branches[0].id, "key": "patient", "pattern": "{number}", "padding": 0,
        "reset_rule": "never", "next_number": None, "version": None,
    }  # fmt: skip
    assert _put(client, desk, body).status_code == 403
    gen = Synthetic(db, seed=32)
    role = gen.role(world.organisation, "series_viewer", ["admin.settings.view"])
    gen.user(world.organisation, "series.viewer", PASSWORD, roles=[role], branches=world.branches)
    viewer = sign_in(client, "series.viewer")
    assert client.get(API, headers=viewer).status_code == 200
    r = _put(client, viewer, body)
    assert r.status_code == 403, r.text
    assert _series(db, world.organisation.id, world.branches[0].id, "patient") is None
