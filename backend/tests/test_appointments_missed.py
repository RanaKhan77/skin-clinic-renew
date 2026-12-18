"""Missed at the cut-off: the rule for each mode, show on read, the ``mark-missed`` job, the missed list
with Close and Rebook, the cut-off settings and the scheduler files (F-08-T3; task #58 AC1 to AC3, AC5;
Master PRD F-08-T03; PRD #55 req. 6, 15; REQ-APT-011; BR-APT-014; D-31; AC-APT-04; tech spec #55
§Architecture "Show on read and the cut-off", "The missed job", "Scheduling the job", "Missed list";
inv#5, inv#6, inv#11, inv#16, inv#21).

The rule is unit-tested without a database. Show on read, Close and Rebook run through the API; the job
runs on the test session with a fixed ``now``. The races (two runs at once, an arrival holding the row)
need committed data on two connections, as the booking races do. Every name, number and mobile is
invented (inv#8).
"""

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import cli
from app.modules.appointments import missed, rules
from app.modules.appointments.models import Appointment, AppointmentStatusEvent
from app.modules.audit.models import AuditLog
from app.modules.settings.catalogue import CATALOGUE
from app.modules.settings.models import SettingValue
from tests.appointments_support import (
    MON,
    SECRET_NAME,
    ZONE,
    Scene,
    appointment,
    error,
    make_scene,
    ok,
    today,
)
from tests.test_appointments_booking import _committed_diary, _own_session

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
YESTERDAY = today() - timedelta(days=1)


def at(day: date, clock: str) -> datetime:
    """A moment on the branch clock, in UTC."""
    return rules.moment(day, time.fromisoformat(clock), ZONE)


@pytest.fixture
def scene(client, db, world) -> Scene:
    return make_scene(client, db, world)


def _events(db: Session, row_id: int) -> list[AppointmentStatusEvent]:
    return list(
        db.scalars(
            select(AppointmentStatusEvent)
            .where(AppointmentStatusEvent.appointment_id == row_id)
            .order_by(AppointmentStatusEvent.id)
        )
    )


def _kinds(db: Session, row_id: int) -> list[str]:
    return [e.kind for e in _events(db, row_id)]


def _stored(db: Session, row: Appointment) -> Appointment:
    db.refresh(row)
    return row


def _mode(set_setting: Any, scene: Scene, mode: str, **extra: Any) -> None:
    set_setting("appointments.missed_cutoff", mode, organisation_id=scene.org)
    for key, value in extra.items():
        set_setting(f"appointments.{key}", value, organisation_id=scene.org)


def _org_result(result: Any, organisation_id: int) -> Any:
    found = [o for o in result.organisations if o.organisation_id == organisation_id]
    assert len(found) == 1, f"organisation {organisation_id} not in the run's results: {result}"
    return found[0]


# --- The cut-off rule for each mode (D-31; unit, no database) -------------------------------------


def _appt(day: date, start: str, minutes: int = 15) -> SimpleNamespace:
    starts = at(day, start)
    return SimpleNamespace(local_date=day, starts_at=starts, ends_at=starts + timedelta(minutes=minutes))


def test_last_end_is_the_end_of_the_last_timing_that_applies_that_day():
    monday = MON
    timings = [
        rules.Timing(weekday=0, start_time=time(9), end_time=time(11)),
        rules.Timing(weekday=0, start_time=time(14), end_time=time(17, 30)),
        rules.Timing(weekday=1, start_time=time(9), end_time=time(20)),
        rules.Timing(weekday=0, start_time=time(18), end_time=time(21), valid_to=monday - timedelta(days=1)),
    ]
    assert rules.last_end(timings, monday) == time(17, 30)
    assert rules.last_end(timings, monday + timedelta(days=1)) == time(20)
    assert rules.last_end(timings, monday + timedelta(days=2)) is None


def test_end_of_day_is_the_end_of_the_doctors_last_timing_that_day():
    row = _appt(MON, "09:00")
    cutoff = rules.missed_cutoff(rules.END_OF_DAY, 30, time(9), row, time(17, 30), ZONE)
    assert cutoff == at(MON, "17:30")
    assert cutoff.tzinfo is not None and cutoff.utcoffset() == timedelta(0)


def test_end_of_day_is_the_appointments_own_end_when_later_or_without_a_timing():
    late = _appt(MON, "17:30")  # overbooked past the timing, or timings changed after booking
    assert rules.missed_cutoff(rules.END_OF_DAY, 30, time(9), late, time(17, 30), ZONE) == at(MON, "17:45")
    row = _appt(MON, "09:00")
    assert rules.missed_cutoff(rules.END_OF_DAY, 30, time(9), row, None, ZONE) == at(MON, "09:15")


def test_minutes_after_slot_counts_from_the_slots_end():
    row = _appt(MON, "09:00")
    assert rules.missed_cutoff(rules.MINUTES_AFTER_SLOT, 30, time(9), row, time(17), ZONE) == at(MON, "09:45")
    assert rules.missed_cutoff(rules.MINUTES_AFTER_SLOT, 0, time(9), row, time(17), ZONE) == at(MON, "09:15")


def test_next_morning_is_the_next_calendar_day_at_the_morning_time_on_the_branch_clock():
    row = _appt(MON, "19:45")
    nxt = MON + timedelta(days=1)
    assert rules.missed_cutoff(rules.NEXT_MORNING, 30, time(9), row, time(20), ZONE) == at(nxt, "09:00")
    assert rules.missed_cutoff(rules.NEXT_MORNING, 30, time(7, 30), row, None, ZONE) == at(nxt, "07:30")


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        rules.missed_cutoff("someday", 30, time(9), _appt(MON, "09:00"), time(11), ZONE)


# --- Settings (inv#16; AC3) ------------------------------------------------------------------------


def test_the_cut_off_settings_are_declared_and_built():
    cutoff = CATALOGUE["appointments.missed_cutoff"]
    assert (cutoff.type, cutoff.default, cutoff.stage) == ("choice", "end_of_day", "built")
    assert cutoff.choices == ("end_of_day", "minutes_after_slot", "next_morning")
    assert cutoff.label == "Missed cut-off"
    after = CATALOGUE["appointments.missed_after_minutes"]
    assert (after.type, after.default, after.minimum, after.maximum, after.stage) == (
        "int",
        30,
        0,
        720,
        "built",
    )
    morning = CATALOGUE["appointments.missed_morning_time"]
    assert (morning.type, morning.default, morning.stage) == ("time", "09:00", "built")
    assert CATALOGUE["appointments.slot_minutes"].stage == "built"
    for key in ("appointments.missed_cutoff", "appointments.missed_after_minutes",
                "appointments.missed_morning_time"):  # fmt: skip
        assert CATALOGUE[key].scope == "organisation" and CATALOGUE[key].area == "appointments", key


def test_no_value_was_ever_stored_for_the_redeclared_cut_off(db):
    """The key was a Later-stage time: F-03 refused changes to it and F-05 never loads it, so no stored
    value can be unreadable as the new choice."""
    stored = db.scalar(
        select(func.count()).select_from(SettingValue).where(SettingValue.key == "appointments.missed_cutoff")
    )
    assert stored == 0
    loaders = BACKEND / "app" / "modules" / "migration"
    assert not [p for p in loaders.rglob("*.py") if "missed_cutoff" in p.read_text(encoding="utf-8")]


# --- Show on read (AC1; Product Owner "Job + show on read") ---------------------------------------


def test_the_day_view_shows_a_scheduled_appointment_past_its_cut_off_as_missed(db, scene):
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    came = appointment(db, scene.p2, scene.d1, YESTERDAY, time(9, 15), status="arrived")
    body = ok(scene.get("/day", date=YESTERDAY.isoformat()))
    shown = {a["id"]: a for a in body["appointments"]}
    assert (shown[gone.id]["status"], shown[gone.id].get("missed_pending")) == ("missed", True)
    assert (shown[came.id]["status"], shown[came.id].get("missed_pending")) == ("arrived", False)
    assert _stored(db, gone).status == "scheduled"  # a read stores nothing


def test_a_future_appointment_stays_scheduled_on_read(db, scene):
    ahead = appointment(db, scene.p1, scene.d1, MON, time(9))
    shown = ok(scene.get("/day", date=MON.isoformat()))["appointments"]
    assert [(a["id"], a["status"], a.get("missed_pending")) for a in shown] == [
        (ahead.id, "scheduled", False)
    ]
    assert ok(scene.get(f"/{ahead.id}"))["appointment"]["status"] == "scheduled"


def test_appointment_details_show_missed_on_read(db, scene):
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    shown = ok(scene.get(f"/{gone.id}"))["appointment"]
    assert (shown["status"], shown.get("missed_pending")) == ("missed", True)


def test_the_cut_off_follows_the_mode_on_read(db, scene, set_setting):
    """Next morning: yesterday's appointment is missed only from today's morning time."""
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    _mode(set_setting, scene, "next_morning", missed_morning_time="23:59")
    if datetime.now(UTC) >= at(today(), "23:59"):
        pytest.skip("the morning time has already passed on the branch clock")
    assert ok(scene.get(f"/{gone.id}"))["appointment"]["status"] == "scheduled"


def _missed_today(db: Session, scene: Scene, set_setting: Any) -> Appointment:
    """A Scheduled appointment today whose cut-off (its slot's end, 00:15) has passed; skipped before
    it (Verify R5)."""
    if datetime.now(UTC) < at(today(), "00:15"):
        pytest.skip("no slot has ended yet today on the branch clock")
    _mode(set_setting, scene, "minutes_after_slot", missed_after_minutes=0)
    return appointment(db, scene.p1, scene.d1, today(), time(0))


def test_the_missed_today_helper_skips_until_its_appointment_is_missed(db, scene, set_setting, monkeypatch):
    """Verify R5 (review #58 F1): run as if at 00:12 on the branch clock, the helper either skips or
    gives an appointment already past its cut-off (here 00:15: the slot's end, 0 minutes after)."""
    import sys

    from app.modules.appointments.service import Cutoffs

    early = at(today(), "00:12")

    class Early(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> "Early":
            moment = early.astimezone(tz) if tz is not None else early
            return cls.fromtimestamp(moment.timestamp(), tz)

    monkeypatch.setattr(sys.modules[__name__], "datetime", Early)
    try:
        row = _missed_today(db, scene, set_setting)
    except pytest.skip.Exception:
        return
    assert Cutoffs(db, scene.org).missed(row, early), "the helper gave an appointment before its cut-off"


def test_arrive_cancel_and_reschedule_past_the_cut_off_answer_appointment_missed(db, scene, set_setting):
    row = _missed_today(db, scene, set_setting)
    error(scene.post(f"/{row.id}/arrive", {}), 409, "appointment_missed")
    error(scene.post(f"/{row.id}/cancel", {"reason": "Invented", "version": 1}), 409, "appointment_missed")
    body = {"date": MON.isoformat(), "start_time": "09:00", "version": 1}
    error(scene.post(f"/{row.id}/reschedule", body), 409, "appointment_missed")
    stored = _stored(db, row)
    assert (stored.status, stored.version, stored.visit_id) == ("scheduled", 1, None)
    assert _kinds(db, row.id) == []


def test_a_past_days_appointment_answers_appointment_missed_on_arrival(db, scene):
    row = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    error(scene.post(f"/{row.id}/arrive", {}), 409, "appointment_missed")


# --- The job (AC1, AC2; REQ-APT-011, BR-APT-014) ---------------------------------------------------


def test_the_job_marks_unarrived_appointments_past_the_cut_off_and_leaves_the_others(db, scene):
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    came = appointment(db, scene.p2, scene.d1, YESTERDAY, time(9, 15), status="arrived")
    dropped = appointment(db, scene.p3, scene.d1, YESTERDAY, time(9, 30), status="cancelled")
    ahead = appointment(db, scene.p1, scene.d1, MON, time(9))
    later = at(YESTERDAY, "11:00")  # d1 works 09:00 to 11:00: the end of the clinic day
    result = missed.run(db, now=later)
    assert not result.in_progress and not result.failed
    assert (_org_result(result, scene.org).checked, _org_result(result, scene.org).marked) == (1, 1)
    stored = _stored(db, gone)
    assert (stored.status, stored.missed_at, stored.version) == ("missed", later, 2)
    assert [(e.kind, e.user_id, e.cutoff_at) for e in _events(db, gone.id)] == [("missed", None, later)]
    for row, status in ((came, "arrived"), (dropped, "cancelled"), (ahead, "scheduled")):
        assert _stored(db, row).status == status
        assert _kinds(db, row.id) == []


def test_before_the_cut_off_the_job_marks_nothing(db, scene):
    row = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    result = missed.run(db, now=at(YESTERDAY, "10:59"))
    assert (_org_result(result, scene.org).checked, _org_result(result, scene.org).marked) == (1, 0)
    assert _stored(db, row).status == "scheduled" and _kinds(db, row.id) == []


@pytest.mark.parametrize(
    ("mode", "extra", "just_before", "cutoff"),
    [
        ("minutes_after_slot", {"missed_after_minutes": 30}, (0, "09:44"), (0, "09:45")),
        ("minutes_after_slot", {"missed_after_minutes": 0}, (0, "09:14"), (0, "09:15")),
        ("next_morning", {"missed_morning_time": "08:30"}, (1, "08:29"), (1, "08:30")),
        ("end_of_day", {}, (0, "10:59"), (0, "11:00")),
    ],
)
def test_the_job_follows_each_mode(db, scene, set_setting, mode, extra, just_before, cutoff):
    _mode(set_setting, scene, mode, **extra)
    row = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    early = at(YESTERDAY + timedelta(days=just_before[0]), just_before[1])
    assert _org_result(missed.run(db, now=early), scene.org).marked == 0
    moment = at(YESTERDAY + timedelta(days=cutoff[0]), cutoff[1])
    assert _org_result(missed.run(db, now=moment), scene.org).marked == 1
    assert [(e.kind, e.cutoff_at) for e in _events(db, row.id)] == [("missed", moment)]


def test_running_the_job_twice_marks_each_appointment_once_with_one_event(db, scene):
    rows = [
        appointment(db, p, scene.d1, YESTERDAY, time(9, 15 * i)) for i, p in enumerate((scene.p1, scene.p2))
    ]
    later = at(today(), "23:00")
    assert _org_result(missed.run(db, now=later), scene.org).marked == 2
    second = missed.run(db, now=later + timedelta(minutes=15))
    assert (_org_result(second, scene.org).checked, _org_result(second, scene.org).marked) == (0, 0)
    for row in rows:
        stored = _stored(db, row)
        assert (stored.status, stored.version) == ("missed", 2)
        assert _kinds(db, row.id) == ["missed"]


def test_a_late_run_catches_up_on_every_day_it_missed(db, scene):
    days = [today() - timedelta(days=n) for n in (5, 3, 1)]
    rows = [appointment(db, scene.p1, scene.d1, day, time(9)) for day in days]
    assert _org_result(missed.run(db, now=at(today(), "00:01")), scene.org).marked == 3
    assert [_stored(db, r).status for r in rows] == ["missed"] * 3
    assert [e.cutoff_at for r in rows for e in _events(db, r.id)] == [at(d, "11:00") for d in days]


def test_the_job_acts_as_the_system_in_the_audit(db, scene):
    row = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    ok(scene.get("/day"))  # a signed-in request leaves its actor on the session
    missed.run(db, now=at(today(), "00:01"))
    audit = db.scalars(
        select(AuditLog).where(
            AuditLog.table_name == "appointment",
            AuditLog.record_id == str(row.id),
            AuditLog.action == "update",
        )
    ).all()
    assert len(audit) == 1 and audit[0].user_id is None
    assert audit[0].after is not None and audit[0].after["status"] == "missed"
    assert audit[0].organisation_id == scene.org
    events = db.scalars(select(AuditLog).where(AuditLog.table_name == "appointment_status_event")).all()
    assert events and all(e.user_id is None for e in events)
    assert db.info["actor"].user_id == scene.world.users["admin"].id  # the request's actor is back


def test_a_dry_run_counts_and_stores_nothing(db, scene):
    row = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    result = missed.run(db, now=at(today(), "00:01"), dry_run=True)
    assert result.dry_run and _org_result(result, scene.org).marked == 1
    assert _stored(db, row).status == "scheduled" and _kinds(db, row.id) == []


def test_one_organisation_failing_leaves_the_others_marked(db, scene, other_world, monkeypatch, caplog):
    ours = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    b1 = other_world.branches[0]
    from tests.appointments_support import doctor as make_doctor
    from tests.appointments_support import patient as make_patient

    theirs = appointment(
        db,
        make_patient(db, b1, "ZQM0001", "Invented Other Org Person", "+919000072001"),
        make_doctor(db, b1, "Dr Invented Other Org"),
        YESTERDAY,
        time(9),
    )
    real = missed._mark_organisation

    def failing(db_: Session, organisation_id: int, now: datetime) -> Any:
        if organisation_id == scene.org:
            real(db_, organisation_id, now)  # it marks, then fails: all of it is undone
            raise RuntimeError("invented failure " + SECRET_NAME)
        return real(db_, organisation_id, now)

    monkeypatch.setattr(missed, "_mark_organisation", failing)
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(missed.log, "disabled", False)  # alembic's fileConfig in the harness disables it
    result = missed.run(db, now=at(today(), "00:01"))
    assert result.failed
    assert _org_result(result, scene.org).failed == "RuntimeError"
    assert _org_result(result, other_world.organisation.id).marked == 1
    assert _stored(db, ours).status == "scheduled" and _kinds(db, ours.id) == []
    assert _stored(db, theirs).status == "missed" and _kinds(db, theirs.id) == ["missed"]
    assert SECRET_NAME not in caplog.text and "RuntimeError" in caplog.text


# --- The command line (exit codes; counts only) ----------------------------------------------------


def _fake_run(result: missed.RunResult, seen: dict[str, Any]) -> Any:
    def run(db: Session, now: datetime | None = None, *, dry_run: bool = False) -> missed.RunResult:
        seen.update(now=now, dry_run=dry_run)
        result.dry_run = dry_run
        return result

    return run


def test_the_command_prints_counts_and_exits_0(monkeypatch, capsys):
    seen: dict[str, Any] = {}
    done = missed.RunResult(organisations=[missed.OrganisationResult(1, "ORGA", checked=3, marked=2)])
    monkeypatch.setattr(missed, "run", _fake_run(done, seen))
    assert cli.main(["mark-missed", "--now", "2026-12-01T06:00:00+00:00", "--dry-run"]) == 0
    assert seen == {"now": datetime(2026, 12, 1, 6, tzinfo=UTC), "dry_run": True}
    out = capsys.readouterr().out
    assert "ORGA" in out and "checked 3" in out and "marked 2" in out


def test_the_command_reports_a_run_in_progress_and_exits_0(monkeypatch, capsys):
    monkeypatch.setattr(missed, "run", _fake_run(missed.RunResult(in_progress=True), {}))
    assert cli.main(["mark-missed"]) == 0
    assert "Another mark-missed run is in progress; nothing done." in capsys.readouterr().out


def test_the_command_exits_1_when_an_organisation_failed(monkeypatch):
    failed = missed.RunResult(organisations=[missed.OrganisationResult(1, "ORGA", failed="RuntimeError")])
    monkeypatch.setattr(missed, "run", _fake_run(failed, {}))
    assert cli.main(["mark-missed"]) == 1


def test_the_command_refuses_a_bad_or_unallowed_now(monkeypatch):
    seen: dict[str, Any] = {}
    monkeypatch.setattr(missed, "run", _fake_run(missed.RunResult(), seen))
    assert cli.main(["mark-missed", "--now", "yesterday"]) == 2
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ENVIRONMENT", "production")
    assert cli.main(["mark-missed", "--now", "2026-12-01T06:00:00+00:00"]) == 2
    assert seen == {}


# --- The races: two runs at once, an arrival holding the row (AC2) ---------------------------------


@contextmanager
def _committed_missed(engine, count: int) -> Iterator[tuple[Any, list[int]]]:
    """The booking races' committed diary with ``count`` Scheduled appointments yesterday (doctor
    working 09:00 to 10:00), committed; everything is removed afterwards."""
    with _committed_diary(engine) as diary, _own_session(engine) as setup:
        type_id = setup.scalar(
            text("SELECT id FROM appointment_type WHERE organisation_id = :o"),
            {"o": diary.actor.organisation_id},
        )
        ids = []
        for n in range(count):
            starts = at(YESTERDAY, "09:00") + timedelta(minutes=15 * n)
            row = Appointment(
                organisation_id=diary.actor.organisation_id, branch_id=diary.branch_id,
                patient_id=diary.patient_ids[n], doctor_id=diary.doctor_id, appointment_type_id=type_id,
                local_date=YESTERDAY, starts_at=starts, ends_at=starts + timedelta(minutes=15),
                status="scheduled", source="phone",
            )  # fmt: skip
            setup.add(row)
            setup.flush()
            ids.append(row.id)
        setup.commit()
        yield diary, ids


def _state(engine, ids: list[int]) -> list[tuple[str, list[str]]]:
    with _own_session(engine) as check:
        out = []
        for row_id in ids:
            status = check.scalar(select(Appointment.status).where(Appointment.id == row_id))
            out.append((str(status), _kinds(check, row_id)))
        return out


def test_a_run_while_another_holds_the_lock_reports_in_progress_and_changes_nothing(engine):
    with _committed_missed(engine, 2) as (_, ids):
        with _own_session(engine) as one, _own_session(engine) as two:
            assert missed.try_lock(one)
            result = missed.run(two, now=at(today(), "00:01"))
            assert result.in_progress and result.organisations == []
            assert not two.in_transaction(), "a run in progress left its transaction open (Verify R7)"
            one.rollback()
        assert _state(engine, ids) == [("scheduled", [])] * 2


def test_two_runs_in_parallel_mark_each_appointment_once(engine, monkeypatch):
    """Two runs at once, with the contention proven (Verify R6; review #58 F2): the first run holds the
    lock and is paused inside it while the second starts; exactly one run reports in_progress and the
    other marks every appointment once."""
    with _committed_missed(engine, 3) as (_, ids):
        inside, release = threading.Event(), threading.Event()
        work = missed._run_organisations

        def paused(db: Session, now: datetime, result: Any) -> None:
            inside.set()
            release.wait(10)
            work(db, now, result)

        monkeypatch.setattr(missed, "_run_organisations", paused)
        results: list[Any] = []

        def first() -> None:
            with _own_session(engine) as session:
                results.append(missed.run(session, now=at(today(), "00:01")))

        worker = threading.Thread(target=first, daemon=True)
        worker.start()
        try:
            assert inside.wait(10), "the first run never took the lock"
            with _own_session(engine) as session:
                results.append(missed.run(session, now=at(today(), "00:01")))
        finally:
            release.set()
            worker.join(20)
        assert not worker.is_alive(), "the first run never finished"
        assert len(results) == 2 and not any(r.failed for r in results)
        assert sorted(r.in_progress for r in results) == [False, True]
        marked = sum(o.marked for r in results for o in r.organisations)
        assert marked == 3
        assert _state(engine, ids) == [("missed", ["missed"])] * 3


def test_an_arrival_holding_the_row_is_never_overwritten(engine):
    with _committed_missed(engine, 2) as (diary, ids):
        held, free = ids
        with _own_session(engine) as arrival, _own_session(engine) as job:
            row = arrival.scalar(select(Appointment).where(Appointment.id == held).with_for_update())
            assert row is not None
            row.status, row.arrived_at = "arrived", datetime.now(UTC)
            arrival.flush()
            result = missed.run(job, now=at(today(), "00:01"))  # does not wait for the held row
            assert _org_result(result, diary.actor.organisation_id).marked == 1
            arrival.commit()
        assert _state(engine, ids) == [("arrived", []), ("missed", ["missed"])]
        assert free == ids[1]


# --- The missed list, Close and Rebook (PRD req. 15; AC3) -----------------------------------------


def test_the_missed_list_shows_missed_appointments_with_their_pending_mark(db, scene):
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))
    stored = appointment(db, scene.p2, scene.d1, YESTERDAY, time(9, 15), status="missed")
    appointment(db, scene.p3, scene.d1, YESTERDAY, time(9, 30), status="arrived")
    appointment(db, scene.p3, scene.d1, MON, time(9))
    old = appointment(db, scene.p3, scene.d1, today() - timedelta(days=20), time(9), status="missed")
    body = ok(scene.get("/missed"))
    assert [(i["id"], i["status"], i.get("missed_pending")) for i in body["items"]] == [
        (gone.id, "missed", True),
        (stored.id, "missed", False),
    ]
    assert body["items"][0]["patient_name"] == SECRET_NAME and body["items"][0]["start"] == "09:00"
    ranged = ok(scene.get("/missed", **{"from": (today() - timedelta(days=21)).isoformat()}))
    assert old.id in {i["id"] for i in ranged["items"]}


def test_the_missed_list_refuses_more_than_31_days(scene):
    start = today() - timedelta(days=31)
    error(
        scene.get("/missed", **{"from": start.isoformat(), "to": today().isoformat()}), 422, "range_too_long"
    )
    ok(scene.get("/missed", **{"from": (start + timedelta(days=1)).isoformat(), "to": today().isoformat()}))


def test_close_keeps_the_status_missed_writes_the_event_and_leaves_the_list(db, scene):
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))  # missed on read only
    body = ok(scene.post(f"/{gone.id}/close-missed", {"reason": "Invented: moved away"}))
    assert body["appointment"]["status"] == "missed"
    stored = _stored(db, gone)
    assert stored.status == "missed" and stored.missed_at is not None
    events = _events(db, gone.id)
    assert [(e.kind, e.reason) for e in events] == [
        ("missed", None),
        ("missed_closed", "Invented: moved away"),
    ]
    assert events[1].user_id == scene.world.users["admin"].id
    assert gone.id not in {i["id"] for i in ok(scene.get("/missed"))["items"]}


def test_close_needs_a_reason_and_a_missed_appointment(db, scene):
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9), status="missed")
    assert (
        error(scene.post(f"/{gone.id}/close-missed", {"reason": " "}), 422, "required")["field"] == "reason"
    )
    ahead = appointment(db, scene.p2, scene.d1, MON, time(9))
    dropped = appointment(db, scene.p3, scene.d1, YESTERDAY, time(9, 15), status="cancelled")
    for row in (ahead, dropped):
        error(scene.post(f"/{row.id}/close-missed", {"reason": "Invented"}), 409, "appointment_not_missed")
    ok(scene.post(f"/{gone.id}/close-missed", {"reason": "Invented"}))
    error(scene.post(f"/{gone.id}/close-missed", {"reason": "Invented"}), 409, "appointment_not_missed")
    assert _kinds(db, gone.id) == ["missed_closed"]
    assert _stored(db, ahead).status == "scheduled" and _stored(db, dropped).status == "cancelled"


def test_a_missed_appointment_is_never_cancelled(db, scene):
    stored = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9), status="missed")
    error(
        scene.post(f"/{stored.id}/cancel", {"reason": "Invented", "version": 1}),
        409,
        "appointment_not_scheduled",
    )
    assert _stored(db, stored).status == "missed"


def test_rebook_books_a_new_appointment_linked_to_the_missed_one(db, scene):
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9))  # missed on read only
    body = ok(scene.book(patient_id=None, rebooked_from_id=gone.id), 201)["appointment"]
    assert body["rebooked_from_id"] == gone.id and body["patient_id"] == scene.p1.id
    new = db.get(Appointment, body["id"])
    assert new is not None and new.rebooked_from_id == gone.id and new.status == "scheduled"
    assert _stored(db, gone).status == "missed" and _kinds(db, gone.id) == ["missed"]
    assert gone.id not in {i["id"] for i in ok(scene.get("/missed"))["items"]}
    # Once rebooked it is not rebooked or closed again.
    error(scene.book(start_time="09:15", rebooked_from_id=gone.id), 409, "appointment_not_missed")
    error(scene.post(f"/{gone.id}/close-missed", {"reason": "Invented"}), 409, "appointment_not_missed")


def test_rebook_needs_a_missed_appointment_of_the_same_patient(db, scene):
    ahead = appointment(db, scene.p1, scene.d1, MON, time(9))
    error(scene.book(start_time="09:15", rebooked_from_id=ahead.id), 409, "appointment_not_missed")
    gone = appointment(db, scene.p1, scene.d1, YESTERDAY, time(9), status="missed")
    err = error(
        scene.book(patient_id=scene.p2.id, start_time="09:15", rebooked_from_id=gone.id), 422, "invalid_value"
    )
    assert err["field"] == "patient_id"
    error(scene.book(start_time="09:15", rebooked_from_id=10**12), 404, "not_found")
    assert (
        db.scalar(
            select(func.count()).select_from(Appointment).where(Appointment.rebooked_from_id.isnot(None))
        )
        == 0
    )


# --- The scheduler files (AC5) ---------------------------------------------------------------------


def test_the_cron_sample_names_the_command_in_both_variants():
    path = REPO / "deploy" / "cron" / "renew-mark-missed"
    assert path.is_file(), "the cron sample is missing"
    sample = path.read_text(encoding="utf-8")
    lines = [
        line
        for line in sample.splitlines()
        if "mark-missed" in line and line.lstrip().startswith(("*/15", "# */15"))
    ]
    assert any(".venv/bin/python -m app.cli mark-missed" in line for line in lines), sample
    assert any("docker compose exec -T api python -m app.cli mark-missed" in line for line in lines), sample
    assert "<app-user>" in sample and "<app-dir>" in sample and "<log-dir>" in sample


def test_the_readme_gives_the_windows_task_and_the_ubuntu_cron_steps():
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    assert 'schtasks /Create /TN "Renew mark missed" /SC MINUTE /MO 15' in readme
    assert "python -m app.cli mark-missed" in readme
    assert "*/15 * * * * cd <app>/backend && .venv/bin/python -m app.cli mark-missed" in readme
    assert "docker compose exec -T api python -m app.cli mark-missed" in readme
    assert "/etc/cron.d/renew-mark-missed" in readme
    # Verify R9 (review #58 F5): the placeholders are filled in a copy before it is installed, and
    # the compose variant names the docker group the application user needs.
    steps = readme[readme.index("**Ubuntu server: cron.**") :]
    assert steps.index("Fill in `<app-user>`") < steps.index("sudo install"), (
        "fill the copy before installing it"
    )
    assert "`docker` group" in steps


def test_the_effective_status_has_one_entry_point():
    """Verify R8 (review #58 F4): every reader uses ``Cutoffs.status``; no second, unused entry."""
    from app.modules.appointments import service

    assert hasattr(service.Cutoffs, "status")
    assert not hasattr(service, "effective_status")
