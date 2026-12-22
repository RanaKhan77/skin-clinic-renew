"""Two people at once on follow-ups (F-16 slice 7; decision 7910169204 on #106; AC8, AC9; inv#11). Real
sessions on committed, invented data, removed afterwards. ``interleave`` stops the first transaction
half-way, holding its locks, until the second waits on one or has finished, so an opposite lock order
shows as a deadlock instead of hiding behind first-finishes-first."""

import threading
import time as clock
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import time, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.models.registry import Base
from app.modules.appointments import service as appointments
from app.modules.appointments.models import Appointment
from app.modules.appointments.schemas import AppointmentIn, ArriveIn, CancelIn
from app.modules.consultations.models import FollowUp
from app.modules.followups import hooks, service
from app.modules.followups.models import FollowUpCall
from app.modules.followups.schemas import AddIn, BookIn, CallIn, ReasonIn
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
from app.modules.masters.models.lists import AppointmentType, CallOutcome
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient
from app.modules.settings.models import SettingValue
from tests.appointments_support import MON, appointment, today
from tests.journeys_support import own_session

WAIT = 5.0


@dataclass
class Committed:
    actor: Actor
    doctor_id: int
    patient_id: int
    journey_id: int
    outcome_id: int
    open_id: int  # an open follow-up
    other_id: int  # another open follow-up of the same patient
    booked_id: int  # a follow-up booked for ``today_id``
    today_id: int  # today's Scheduled appointment, on the journey
    today_version: int


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    with own_session(engine) as s:
        org_id: int | None = None
        try:
            code = "FU" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Follow-up Race Clinic")
            s.add(org)
            s.flush()
            org_id = org.id
            branch = Branch(organisation_id=org_id, code=code + "1", name="Invented Race", kind="clinic")
            kind = AppointmentType(organisation_id=org_id, name="Consultation", system_code="consultation")
            who = Doctor(organisation_id=org_id, name="Dr Invented Followrace")
            category = TreatmentCategory(organisation_id=org_id, name="Invented Race Care")
            outcome = CallOutcome(organisation_id=org_id, name="Invented answer")
            s.add_all([branch, kind, who, category, outcome])
            s.flush()
            s.add(DoctorBranch(organisation_id=org_id, branch_id=branch.id, doctor_id=who.id))
            s.add_all(
                DoctorSchedule(
                    organisation_id=org_id, branch_id=branch.id, doctor_id=who.id, weekday=day,
                    start_time=time(9), end_time=time(11), slot_minutes=15,
                )
                for day in range(7)
            )  # fmt: skip
            person = Patient(
                organisation_id=org_id, branch_id=branch.id, patient_number=code + "P",
                full_name="Invented Followrace Person", mobile="+919000088001",
            )  # fmt: skip
            s.add(person)
            s.flush()
            journey = TreatmentJourney(
                organisation_id=org_id, branch_id=branch.id, patient_id=person.id,
                treatment_category_id=category.id, doctor_id=who.id, start_date=today(), planned_sessions=4,
                status="active", origin="patient",
            )  # fmt: skip
            s.add(journey)
            s.flush()
            # Today's appointment is not past its cut-off whatever the time of the run.
            s.add(
                SettingValue(
                    organisation_id=org_id, key="appointments.missed_cutoff", scope="organisation",
                    value="next_morning",
                )
            )  # fmt: skip
            visit = appointment(s, person, who, today(), time(9))
            visit.journey_id = journey.id

            def follow_up(state: str = "open", appointment_id: int | None = None) -> FollowUp:
                row = FollowUp(
                    organisation_id=org_id, branch_id=branch.id, patient_id=person.id, source="manual",
                    purpose="Invented call", kind="date", due_on=today(), journey_id=journey.id, state=state,
                    list_due_on=today(), list_journey_id=journey.id, appointment_id=appointment_id,
                )  # fmt: skip
                s.add(row)
                s.flush()
                return row

            one, two, booked = follow_up(), follow_up(), follow_up("booked", visit.id)
            actor = Actor(
                user_id=None, organisation_id=org_id, branch_ids=frozenset({branch.id}),
                active_branch_id=branch.id, permissions=frozenset(PERMISSIONS),
            )  # fmt: skip
            s.commit()
            yield Committed(
                actor,
                who.id,
                person.id,
                journey.id,
                outcome.id,
                one.id,
                two.id,
                booked.id,
                visit.id,
                visit.version,
            )
        finally:
            s.rollback()
            if org_id is not None:
                for table in reversed(Base.metadata.sorted_tables):
                    if "organisation_id" in table.c and table.name != "audit_log":
                        s.execute(delete(table).where(table.c.organisation_id == org_id))
                s.execute(delete(Organisation).where(Organisation.id == org_id))
            s.commit()


class Pause:
    """Stops the first session at a named call until released."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, module: Any, name: str) -> None:
        self.session: Session | None = None
        self.reached, self.release = threading.Event(), threading.Event()
        real = getattr(module, name)

        def paused(db: Session, *args: Any, **kwargs: Any) -> Any:
            if db is self.session and not self.reached.is_set():
                self.reached.set()
                assert self.release.wait(3 * WAIT)
            return real(db, *args, **kwargs)

        monkeypatch.setattr(module, name, paused)


def interleave(
    engine, c: Committed, pause: Pause, first: Callable[[Session], Any], second: Callable[[Session], Any]
) -> tuple[str, str, bool]:
    """The outcomes of both ("ok" or the error code) and whether the second waited on a lock of the
    first, stopped at ``pause``."""
    out: dict[str, str] = {}
    pid: list[int] = []

    def run(name: str, s: Session, action: Callable[[Session], Any]) -> None:
        try:
            action(s)
            s.commit()
            out[name] = "ok"
        except Exception as exc:
            s.rollback()
            out[name] = exc.code if isinstance(exc, AppError) else type(getattr(exc, "orig", exc)).__name__

    with own_session(engine) as one, own_session(engine) as two:
        one.info["actor"] = two.info["actor"] = c.actor
        pause.session = one
        pid.append(int(two.scalar(text("SELECT pg_backend_pid()")) or 0))
        two.rollback()
        a = threading.Thread(target=run, args=("first", one, first), daemon=True)
        b = threading.Thread(target=run, args=("second", two, second), daemon=True)
        a.start()
        waited = False
        try:
            assert pause.reached.wait(WAIT), f"the first never reached the pause: {out}"
            b.start()
            deadline = clock.monotonic() + WAIT
            with engine.connect() as watcher:
                while clock.monotonic() < deadline and b.is_alive() and not waited:
                    kind = watcher.execute(
                        text("SELECT wait_event_type FROM pg_stat_activity WHERE pid = :pid"), {"pid": pid[0]}
                    ).scalar()
                    watcher.rollback()
                    waited = kind == "Lock"
                    clock.sleep(0.02)
        finally:
            pause.release.set()
            a.join(4 * WAIT)
            if b.ident:
                b.join(4 * WAIT)
        assert not a.is_alive() and not b.is_alive(), "a request never finished"
    return out["first"], out["second"], waited


# --- The actions ------------------------------------------------------------------------------------


def _book(c: Committed, follow_up_id: int, at: time = time(9)) -> Callable[[Session], Any]:
    body = BookIn(version=1, doctor_id=c.doctor_id, date=MON, start_time=at, source="phone")
    return lambda s: service.book(s, c.actor, follow_up_id, body)


def _close(c: Committed, follow_up_id: int) -> Callable[[Session], Any]:
    body = ReasonIn(version=1, reason="Invented: moved away")
    return lambda s: service.close(s, c.actor, follow_up_id, body)


def _call(c: Committed, follow_up_id: int) -> Callable[[Session], Any]:
    body = CallIn(follow_up_id=follow_up_id, outcome_id=c.outcome_id)
    return lambda s: service.log_call(s, c.actor, body)


def _cancel(c: Committed) -> Callable[[Session], Any]:
    body = CancelIn(version=c.today_version, reason="Invented: travelling")
    return lambda s: appointments.cancel(s, c.actor, c.today_id, body)


def _arrive(c: Committed) -> Callable[[Session], Any]:
    return lambda s: appointments.arrival(s, c.actor, c.today_id, ArriveIn(version=c.today_version))


def _f08_book(c: Committed) -> Callable[[Session], Any]:
    body = AppointmentIn(
        patient_id=c.patient_id, doctor_id=c.doctor_id, date=MON, start_time=time(9), source="phone",
        journey_id=c.journey_id,
    )  # fmt: skip
    return lambda s: appointments.book(s, c.actor, body)


def _add(c: Committed) -> Callable[[Session], Any]:
    body = AddIn(
        patient_id=c.patient_id, journey_id=c.journey_id, purpose="Invented call",
        due_on=today() + timedelta(days=1),
    )  # fmt: skip
    return lambda s: service.add(s, c.actor, body)


def _state(engine, follow_up_id: int) -> tuple[str | None, int | None]:
    with own_session(engine) as s:
        row = s.get(FollowUp, follow_up_id)
        assert row is not None
        return row.state, row.appointment_id


def _new_appointments(engine, c: Committed) -> int:
    with own_session(engine) as s:
        return int(
            s.scalar(
                select(func.count())
                .select_from(Appointment)
                .where(Appointment.organisation_id == c.actor.organisation_id, Appointment.id != c.today_id)
            )
            or 0
        )


# --- AC8 --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("at", [time(9), time(9, 15)])
def test_ac8_two_bookings_of_one_follow_up_make_one_appointment(engine, monkeypatch, at):
    pause = Pause(monkeypatch, hooks, "lock_row")
    with _committed(engine) as c:
        found = interleave(engine, c, pause, _book(c, c.open_id), _book(c, c.open_id, at))
        assert found == ("ok", "follow_up_not_open", True)
        state, appointment_id = _state(engine, c.open_id)
        assert state == "booked" and appointment_id is not None
        assert _new_appointments(engine, c) == 1


def test_ac8_a_close_that_lands_during_a_booking_wins_and_takes_the_appointment_back(engine, monkeypatch):
    pause = Pause(monkeypatch, hooks, "lock_row")  # F-08 has booked; the follow-up is not locked yet
    with _committed(engine) as c:
        found = interleave(engine, c, pause, _book(c, c.open_id), _close(c, c.open_id))
        assert found == ("follow_up_not_open", "ok", False)
        assert _state(engine, c.open_id) == ("closed", None)
        assert _new_appointments(engine, c) == 0


@pytest.mark.parametrize(
    ("first", "second", "state", "made"), [(_book, _close, "booked", 1), (_close, _book, "closed", 0)]
)
def test_ac8_a_booking_and_a_close_holding_the_row_give_one_winner(
    engine, monkeypatch, first, second, state, made
):
    pause = Pause(monkeypatch, service, "follow_up_out")  # the first holds the row, changed
    with _committed(engine) as c:
        found = interleave(engine, c, pause, first(c, c.open_id), second(c, c.open_id))
        assert found[0] == "ok" and found[1] in ("follow_up_not_open", "stale_record") and found[2]
        assert _state(engine, c.open_id)[0] == state and _new_appointments(engine, c) == made


@pytest.mark.parametrize("act", [_cancel, _arrive], ids=["cancel", "arrival"])
@pytest.mark.parametrize("second", ["same", "other"])
def test_ac8_no_deadlock_between_f08s_cancel_or_arrival_and_a_booking(engine, monkeypatch, act, second):
    """F-08 stops with its appointment (and, arriving, the patient) held and the follow-up not yet."""
    pause = Pause(monkeypatch, hooks, "lock_row")
    with _committed(engine) as c:
        target = c.booked_id if second == "same" else c.other_id
        first, other, _ = interleave(engine, c, pause, act(c), _book(c, target))
        assert first == "ok"
        assert other == ("follow_up_not_open" if second == "same" else "ok")
        done = ("open", None) if act is _cancel else ("done", c.today_id)
        assert _state(engine, c.booked_id) == done


@pytest.mark.parametrize("act", [_cancel, _arrive], ids=["cancel", "arrival"])
def test_ac8_no_deadlock_when_a_booking_stops_first(engine, monkeypatch, act):
    pause = Pause(monkeypatch, hooks, "lock_row")
    with _committed(engine) as c:
        first, second, waited = interleave(engine, c, pause, _book(c, c.open_id), act(c))
        assert (first, second) == ("ok", "ok") and waited is (act is _arrive)  # an arrival needs the patient


@pytest.mark.parametrize("act", [_f08_book, _add], ids=["F-08 booking", "add by hand"])
def test_ac8_no_deadlock_with_f08s_booking_or_an_add(engine, monkeypatch, act):
    pause = Pause(monkeypatch, hooks, "lock_row")
    with _committed(engine) as c:
        first, second, waited = interleave(engine, c, pause, _book(c, c.open_id), act(c))
        assert first == "ok" and waited
        assert second == ("slot_taken" if act is _f08_book else "ok")


@pytest.mark.parametrize("act", [_close, _book], ids=["close", "book"])
def test_a_call_racing_a_close_or_a_booking_is_refused_once_it_lands(engine, monkeypatch, act):
    pause = Pause(monkeypatch, service, "follow_up_out")
    with _committed(engine) as c:
        found = interleave(engine, c, pause, act(c, c.open_id), _call(c, c.open_id))
        assert found == ("ok", "follow_up_not_open", True)
        with own_session(engine) as s:
            assert s.scalar(select(func.count()).where(FollowUpCall.follow_up_id == c.open_id)) == 0
