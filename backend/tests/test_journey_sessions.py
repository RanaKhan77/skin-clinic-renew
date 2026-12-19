"""Journey sessions: attended on arrival, complete, record without an appointment, undo, and the
completion and close race (F-10-T3; task #65; Master PRD F-10-T03; PRD #62 req. 7, 8, 10, 15, 18, 22;
REQ-TRT-004; BR-TRT-025; tech spec #62 §Architecture sessions, progress, numbering, lock order,
§Contracts session routes, §Testing T3; inv#2, inv#3, inv#5, inv#6, inv#11, inv#21).

AC2 an arrival of a linked counting type creates exactly one attended session and leaves progress
unchanged; unlinked or non-counting arrivals create none; arrival never fails because of the journey.
AC3 complete, record and undo follow their rights, states, ``version`` and idempotency rules; a
completion and a close racing in two sessions, both orders, give a consistent result. End to end
through the API, except the race, which commits an invented organisation and removes it afterwards.
Every name, number and mobile is invented (inv#8).
"""

import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.ratelimit import sign_in_limiter
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic
from app.modules.access.models import AppUser
from app.modules.appointments.models import Appointment, AppointmentStatusEvent
from app.modules.audit.models import AuditLog
from app.modules.audit.service import MASK
from app.modules.journeys import sessions
from app.modules.journeys.models import JourneyEvent, JourneyNote, JourneySession, TreatmentJourney
from app.modules.journeys.schemas import VersionIn
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import AppointmentType
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient
from app.modules.settings.models import SettingValue
from tests.appointments_support import (
    Scene,
    appointment,
    error,
    make_scene,
    ok,
    today,
    walk_in_doctor,
    walk_in_slot,
)
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session, race

J = "/api/v1/journeys"
SECRET_REASON = "Invented undo reason Quorvatheline 5512"  # must never reach the activity history


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def one[T](items: Sequence[T]) -> T:
    assert len(items) == 1, items
    return items[0]


@dataclass
class Sess:
    s: Scene
    cat: TreatmentCategory
    counting: AppointmentType  # needs_journey and counts_as_session
    counting_optional: AppointmentType  # counts_as_session only
    plain: AppointmentType  # neither flag
    users: dict[str, dict[str, str]]
    gen: Synthetic

    @property
    def db(self) -> Session:
        return self.s.db

    @property
    def admin(self) -> dict[str, str]:
        return self.s.admin

    def user(self, role: str, *, doctor_id: int | None = None) -> dict[str, str]:
        name = f"inv.{uuid.uuid4().hex[:10]}"
        made = self.gen.user(
            self.s.world.organisation, name, PASSWORD, roles=[self.s.world.roles[role]], branches=[self.s.a1]
        )
        if doctor_id is not None:
            made.doctor_id = doctor_id
            self.db.flush()
        sign_in_limiter.reset()  # many invented users sign in from one address in a test
        return sign_in(self.s.client, made.username)

    def journey(self, *, status: str = "active", planned: int | None = 6) -> TreatmentJourney:
        row = TreatmentJourney(
            organisation_id=self.s.org, branch_id=self.s.a1.id, patient_id=self.s.p1.id,
            treatment_category_id=self.cat.id, doctor_id=self.s.d1.id,
            start_date=today() - timedelta(days=30),
            planned_sessions=planned, status=status, origin="patient",
            closed_at=None if status in ("active", "on_hold") else datetime.now(UTC),
        )  # fmt: skip
        self.db.add(row)
        self.db.flush()
        return row

    def set_status(self, row: TreatmentJourney, status: str) -> None:
        row.status = status
        row.closed_at = None if status in ("active", "on_hold") else datetime.now(UTC)
        self.db.flush()

    def today_appointment(
        self, j: TreatmentJourney | None, *, kind: AppointmentType | None = None, at: time = time(9)
    ) -> Appointment:
        row = appointment(self.db, self.s.p1, self.s.d1, today(), at)
        row.appointment_type_id = (kind or self.counting).id
        row.journey_id = j.id if j is not None else None
        self.db.flush()
        return row

    def arrive(self, row: Appointment, headers: dict[str, str] | None = None) -> Any:
        return self.s.post(f"/{row.id}/arrive", {}, headers)

    def attended(self, j: TreatmentJourney, at: time = time(9)) -> JourneySession:
        """An attended session on ``j``, made by an arrival through the API."""
        row = self.today_appointment(j, at=at)
        ok(self.arrive(row), 201)
        return one([s for s in self.sessions(j) if s.appointment_id == row.id])

    def sessions(self, j: TreatmentJourney) -> list[JourneySession]:
        self.db.expire_all()
        return list(
            self.db.scalars(
                select(JourneySession).where(JourneySession.journey_id == j.id).order_by(JourneySession.id)
            )
        )

    def events(self, j: TreatmentJourney) -> list[JourneyEvent]:
        return list(
            self.db.scalars(
                select(JourneyEvent).where(JourneyEvent.journey_id == j.id).order_by(JourneyEvent.id)
            )
        )

    def progress(self, j: TreatmentJourney) -> tuple[int, int]:
        self.db.expire_all()
        got = sessions.journey_progress(self.db, j)
        return got.done, got.attended

    def complete(
        self,
        j: TreatmentJourney,
        session: JourneySession | int,
        version: int | None = None,
        headers: dict[str, str] | None = None,
        idem: dict[str, str] | None = None,
    ) -> Any:
        sid, current = (session, None) if isinstance(session, int) else (session.id, session.version)
        body = {"version": version if version is not None else current}
        return self.s.client.post(
            f"{J}/{j.id}/sessions/{sid}/complete",
            json=body,
            headers={**(headers or self.admin), **(idem or key())},
        )

    def record(self, j: TreatmentJourney, body: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
        return self.s.client.post(
            f"{J}/{j.id}/sessions", json=body, headers={**(headers or self.admin), **key()}
        )

    def undo(
        self,
        j: TreatmentJourney,
        session: JourneySession,
        reason: str | None = "Invented reason",
        headers: dict[str, str] | None = None,
        version: int | None = None,
    ) -> Any:
        self.db.refresh(session)
        body: dict[str, Any] = {"version": version if version is not None else session.version}
        if reason is not None:
            body["reason"] = reason
        return self.s.client.post(
            f"{J}/{j.id}/sessions/{session.id}/undo", json=body, headers={**(headers or self.admin), **key()}
        )


@pytest.fixture
def ss(client, db, world, set_setting) -> Sess:
    scene = make_scene(client, db, world)
    # Today's 09:00 appointments must not be past their cut-off whatever the time of the run.
    set_setting("appointments.missed_cutoff", "next_morning", organisation_id=scene.org)
    cat = TreatmentCategory(organisation_id=scene.org, name="Invented Glow Care")
    counting = AppointmentType(
        organisation_id=scene.org, name="Invented Course Visit", needs_journey=True, counts_as_session=True
    )
    counting_optional = AppointmentType(
        organisation_id=scene.org, name="Invented Booster Visit", counts_as_session=True
    )
    plain = AppointmentType(organisation_id=scene.org, name="Invented Check Visit")
    db.add_all([cat, counting, counting_optional, plain])
    db.flush()
    made = Sess(scene, cat, counting, counting_optional, plain, {}, Synthetic(db, seed=96))
    made.users["doctor"] = made.user("doctor", doctor_id=scene.d1.id)
    for role in ("procedure_staff", "reception", "manager"):
        made.users[role] = made.user(role)
    return made


# --- AC2: attended on arrival --------------------------------------------------------------------


def test_an_arrival_of_a_linked_counting_type_records_one_attended_session_and_leaves_progress(ss):
    j = ss.journey()
    row = ss.today_appointment(j)
    assert ss.progress(j) == (0, 0)
    made = ok(ss.arrive(row), 201)
    assert made["appointment"]["status"] == "arrived"
    session = one(ss.sessions(j))
    assert (session.status, session.source, session.appointment_id) == ("attended", "appointment", row.id)
    assert session.session_date == today()  # the appointment's branch date
    assert session.attended_at is not None and session.completed_at is None
    assert (session.organisation_id, session.branch_id) == (j.organisation_id, j.branch_id)
    event = one([e for e in ss.events(j) if e.kind == "session_attended"])
    assert event.session_id == session.id
    assert ss.progress(j) == (0, 1)  # attended, awaiting completion: never counted


def test_book_and_arrive_of_a_linked_counting_type_records_the_attended_session(ss):
    walk_in = walk_in_doctor(ss.db, ss.s.a1)
    j = ss.journey()
    j.doctor_id = walk_in.id
    ss.db.flush()
    day, start = walk_in_slot()
    made = ok(ss.s.book(doctor_id=walk_in.id, date=day.isoformat(), start_time=start, source="walk_in",
                        arrive=True, appointment_type_id=ss.counting.id, journey_id=j.id), 201)  # fmt: skip
    assert made["appointment"]["status"] == "arrived"
    session = one(ss.sessions(j))
    assert (session.status, session.appointment_id) == ("attended", made["appointment"]["id"])
    assert [e.kind for e in ss.events(j)] == ["session_attended"]


def test_an_unlinked_or_non_counting_arrival_records_no_session(ss):
    j = ss.journey()
    unlinked = ss.today_appointment(None, kind=ss.counting_optional, at=time(9))
    non_counting = ss.today_appointment(j, kind=ss.plain, at=time(9, 15))
    ok(ss.arrive(unlinked), 201)
    ok(ss.arrive(non_counting), 201)
    assert ss.db.scalars(select(JourneySession)).all() == []
    assert ss.events(j) == []


def test_a_repeated_arrival_records_no_second_session(ss):
    j = ss.journey()
    row = ss.today_appointment(j)
    ok(ss.arrive(row), 201)
    again = ok(ss.arrive(row), 200)  # the stored visit again
    assert again["appointment"]["status"] == "arrived"
    assert len(ss.sessions(j)) == 1
    assert [e.kind for e in ss.events(j)] == ["session_attended"]


@pytest.mark.parametrize("status", ["on_hold", "completed", "discontinued"])
def test_an_arrival_on_a_journey_that_is_not_active_still_records_the_session(ss, status):
    j = ss.journey()
    row = ss.today_appointment(j)
    ss.set_status(j, status)
    ok(ss.arrive(row), 201)
    session = one(ss.sessions(j))
    assert session.status == "attended"


def test_an_arrival_with_the_switch_off_still_records_the_session(ss, set_setting):
    j = ss.journey()
    row = ss.today_appointment(j)
    set_setting("journeys.enabled", False, organisation_id=ss.s.org, branch_id=ss.s.a1.id)
    ok(ss.arrive(row), 201)
    session = one(ss.sessions(j))
    assert session.status == "attended"


# --- AC3: complete -------------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["procedure_staff", "doctor", "admin"])
def test_complete_raises_progress_and_writes_session_completed(ss, who):
    j = ss.journey()
    session = ss.attended(j)
    headers = ss.admin if who == "admin" else ss.users[who]
    made = ok(ss.complete(j, session, headers=headers))
    assert made["session"]["status"] == "completed" and made["session"]["number"] == 1
    assert made["progress"]["done"] == 1 and made["progress"]["attended"] == 0
    assert made["progress"]["planned"] == 6
    stored = one(ss.sessions(j))
    assert stored.status == "completed" and stored.completed_at is not None
    assert stored.completed_by is not None
    assert stored.version == made["session"]["version"]
    event = ss.events(j)[-1]
    assert (event.kind, event.session_id) == ("session_completed", session.id)
    assert ss.progress(j) == (1, 0)


def test_reception_and_manager_cannot_complete_a_session(ss):
    j = ss.journey()
    session = ss.attended(j)
    for role in ("reception", "manager"):
        error(ss.complete(j, session, headers=ss.users[role]), 403, "forbidden")
    assert ss.sessions(j)[0].status == "attended"


@pytest.mark.parametrize("status", ["on_hold", "completed", "discontinued"])
def test_complete_needs_an_active_journey(ss, status):
    j = ss.journey()
    session = ss.attended(j)
    ss.set_status(j, status)
    body = error(ss.complete(j, session), 409, "journey_not_active")
    assert body["details"]["status"] == status
    assert ss.sessions(j)[0].status == "attended"


def test_complete_refuses_an_outdated_copy_and_a_completed_session(ss):
    j = ss.journey()
    session = ss.attended(j)
    old = session.version
    made = ok(ss.complete(j, session))
    error(ss.complete(j, session.id, version=old), 409, "stale_record")
    body = error(
        ss.complete(j, session.id, version=made["session"]["version"]), 409, "session_move_not_allowed"
    )
    assert body["details"]["status"] == "completed"
    error(ss.complete(j, session.id, version=None), 422, "version_required")
    assert [e.kind for e in ss.events(j)].count("session_completed") == 1


def test_a_repeated_completion_with_one_key_replays(ss):
    j = ss.journey()
    session = ss.attended(j)
    idem, copy = key(), session.version  # the same request twice, from the same copy
    first = ss.complete(j, session.id, version=copy, idem=idem)
    second = ss.complete(j, session.id, version=copy, idem=idem)
    assert first.status_code == second.status_code == 200
    assert second.headers.get("Idempotent-Replay") == "true"
    assert second.json() == first.json()
    assert [e.kind for e in ss.events(j)].count("session_completed") == 1


def test_a_session_of_another_journey_answers_not_found(ss):
    j = ss.journey()
    other = ss.journey()
    session = ss.attended(other)
    error(ss.complete(j, session), 404, "not_found")
    session = ss.sessions(other)[0]
    error(ss.undo(j, session), 404, "not_found")
    error(ss.complete(j, 10**12, version=1), 404, "not_found")


def test_a_doctor_without_view_all_cannot_complete_another_doctors_journey(ss):
    j = ss.journey()
    session = ss.attended(j)
    other_doctor = ss.user("doctor", doctor_id=ss.s.d2.id)
    error(ss.complete(j, session, headers=other_doctor), 404, "not_found")
    ok(ss.complete(j, session, headers=ss.users["doctor"]))  # the journey's own doctor


# --- AC3: record without an appointment ----------------------------------------------------------


def test_record_without_an_appointment_counts_and_is_labelled_manual(ss):
    j = ss.journey()
    day = today() - timedelta(days=3)
    made = ok(ss.record(j, {"session_date": day.isoformat()}, ss.users["doctor"]), 201)
    assert made["session"]["status"] == "completed" and made["session"]["source"] == "manual"
    assert made["session"]["appointment_id"] is None and made["session"]["number"] == 1
    assert made["progress"]["done"] == 1
    stored = one(ss.sessions(j))
    assert (stored.session_date, stored.source, stored.appointment_id) == (day, "manual", None)
    assert stored.completed_at is not None and stored.attended_at is None
    event = ss.events(j)[-1]
    assert (event.kind, event.session_id) == ("session_completed", stored.id)
    ok(ss.record(j, {"session_date": today().isoformat()}), 201)  # today is not in the future
    assert ss.progress(j) == (2, 0)


def test_record_needs_journeys_edit(ss):
    j = ss.journey()
    for role in ("procedure_staff", "reception", "manager"):
        error(ss.record(j, {"session_date": today().isoformat()}, ss.users[role]), 403, "forbidden")
    assert ss.sessions(j) == []


def test_record_needs_a_date_not_in_the_future_and_an_active_journey(ss):
    j = ss.journey()
    assert error(ss.record(j, {}), 422, "required")["field"] == "session_date"
    tomorrow = (today() + timedelta(days=1)).isoformat()
    assert (
        error(ss.record(j, {"session_date": tomorrow}), 422, "session_date_in_future")["field"]
        == "session_date"
    )
    error(ss.record(j, {"session_date": today().isoformat(), "appointment_id": 1}), 422, "validation_error")
    ss.set_status(j, "on_hold")
    body = error(ss.record(j, {"session_date": today().isoformat()}), 409, "journey_not_active")
    assert body["details"]["status"] == "on_hold"
    assert ss.sessions(j) == []


# --- AC3: undo -----------------------------------------------------------------------------------


def test_undo_returns_an_appointment_session_to_attended_and_lowers_progress(ss):
    j = ss.journey()
    session = ss.attended(j)
    ok(ss.complete(j, session))
    assert ss.progress(j) == (1, 0)
    made = ok(ss.undo(j, session, reason=SECRET_REASON, headers=ss.users["doctor"]))
    assert made["session"]["status"] == "attended" and made["session"]["number"] is None
    assert made["progress"]["done"] == 0 and made["progress"]["attended"] == 1
    assert SECRET_REASON not in str(made)
    stored = one(ss.sessions(j))
    assert (stored.status, stored.completed_at, stored.completed_by) == ("attended", None, None)
    note = one(ss.db.scalars(select(JourneyNote).where(JourneyNote.journey_id == j.id)).all())
    assert (note.kind, note.text) == ("session_undo", SECRET_REASON)
    event = ss.events(j)[-1]
    assert (event.kind, event.session_id, event.note_id) == ("session_undone", session.id, note.id)
    audit = ss.db.scalars(select(AuditLog).where(AuditLog.table_name == "journey_note")).all()
    assert audit and all(a.after.get("text") == MASK for a in audit if a.after)
    everything = " ".join(str((a.before, a.after)) for a in ss.db.scalars(select(AuditLog)))
    assert "Quorvatheline" not in everything
    # Attended again, it can be completed again.
    ok(ss.complete(j, ss.sessions(j)[0]))
    assert ss.progress(j) == (1, 0)


def test_undo_makes_a_manual_session_undone_for_good(ss):
    j = ss.journey()
    made = ok(ss.record(j, {"session_date": today().isoformat()}), 201)["session"]
    session = ss.db.get(JourneySession, made["id"])
    assert session is not None
    done = ok(ss.undo(j, session))
    assert done["session"]["status"] == "undone" and done["progress"]["done"] == 0
    stored = one(ss.sessions(j))
    assert (stored.status, stored.completed_at) == ("undone", None)
    body = error(ss.undo(j, stored), 409, "session_move_not_allowed")
    assert body["details"]["status"] == "undone"
    error(ss.complete(j, stored), 409, "session_move_not_allowed")
    assert ss.progress(j) == (0, 0)


def test_undo_needs_journeys_edit_and_a_reason(ss):
    j = ss.journey()
    session = ss.attended(j)
    ok(ss.complete(j, session))
    for role in ("procedure_staff", "reception", "manager"):
        error(ss.undo(j, session, headers=ss.users[role]), 403, "forbidden")
    for reason in (None, "", "   "):
        assert error(ss.undo(j, session, reason=reason), 422, "required")["field"] == "reason"
    error(ss.undo(j, session, reason="x" * 501), 422, "validation_error")
    assert ss.sessions(j)[0].status == "completed"


def test_undo_refuses_an_attended_session_and_an_outdated_copy(ss):
    j = ss.journey()
    session = ss.attended(j)
    body = error(ss.undo(j, session), 409, "session_move_not_allowed")
    assert body["details"]["status"] == "attended"
    old = session.version
    ok(ss.complete(j, session))
    error(ss.undo(j, session, version=old), 409, "stale_record")


def test_undo_works_on_hold_and_is_refused_on_a_closed_journey(ss):
    j = ss.journey()
    first = ss.attended(j)
    second = ss.attended(j, at=time(9, 15))
    ok(ss.complete(j, first))
    ok(ss.complete(j, second))
    ss.set_status(j, "on_hold")
    ok(ss.undo(j, first))
    for status in ("completed", "discontinued"):
        ss.set_status(j, status)
        body = error(ss.undo(j, second), 409, "journey_move_not_allowed")
        assert body["details"]["status"] == status
    assert ss.progress(j) == (1, 1)  # a closed journey's count stays final


def test_numbering_closes_up_after_an_undo(ss):
    j = ss.journey()
    a = ss.attended(j)
    b = ss.attended(j, at=time(9, 15))
    ok(ss.record(j, {"session_date": (today() - timedelta(days=5)).isoformat()}), 201)
    ok(ss.complete(j, a))
    third = ok(ss.complete(j, b))
    assert third["session"]["number"] == 3 and third["progress"]["done"] == 3
    undone = ok(ss.undo(j, a))
    assert undone["progress"]["done"] == 2
    again = ok(ss.complete(j, ss.db.get(JourneySession, a.id) or a))
    assert again["session"]["number"] == 3  # same date as b, completed after it now


# --- AC3: the switch -----------------------------------------------------------------------------


def test_with_the_switch_off_complete_record_and_undo_answer_journeys_disabled(ss, set_setting):
    j = ss.journey()
    attended = ss.attended(j)
    done = ss.attended(j, at=time(9, 15))
    ok(ss.complete(j, done))
    set_setting("journeys.enabled", False, organisation_id=ss.s.org, branch_id=ss.s.a1.id)
    error(ss.complete(j, attended), 409, "journeys_disabled")
    error(ss.record(j, {"session_date": today().isoformat()}), 409, "journeys_disabled")
    error(ss.undo(j, ss.sessions(j)[1]), 409, "journeys_disabled")
    assert [s.status for s in ss.sessions(j)] == ["attended", "completed"]


# --- AC3: a completion and a close racing (two sessions, both orders) ----------------------------


@dataclass
class Committed:
    actor: Actor
    journey_id: int
    journey_version: int
    session_id: int
    session_version: int


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    """An invented organisation, clinic branch, doctor, counting type, patient, one Active journey and
    one attended session from an arrived appointment, committed; everything removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "JS" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Session Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic"
            )
            setup.add(branch)
            setup.flush()
            counting = AppointmentType(
                organisation_id=org.id,
                name="Invented Race Course",
                needs_journey=True,
                counts_as_session=True,
            )
            race_doctor = Doctor(organisation_id=org.id, name="Dr Invented Sessrace")
            category = TreatmentCategory(organisation_id=org.id, name="Invented Race Glow")
            setup.add_all([counting, race_doctor, category])
            setup.flush()
            person = Patient(organisation_id=org.id, branch_id=branch.id, patient_number=f"{code}P",
                             full_name="Invented Sessrace Person", mobile="+919000074401")  # fmt: skip
            setup.add(person)
            setup.flush()
            journey = TreatmentJourney(
                organisation_id=org.id, branch_id=branch.id, patient_id=person.id,
                treatment_category_id=category.id, doctor_id=race_doctor.id, start_date=today(),
                planned_sessions=4, status="active", origin="patient",
            )  # fmt: skip
            setup.add(journey)
            setup.flush()
            starts = datetime.now(UTC).replace(microsecond=0)
            visit = Appointment(
                organisation_id=org.id, branch_id=branch.id, patient_id=person.id, doctor_id=race_doctor.id,
                appointment_type_id=counting.id, local_date=today(), starts_at=starts,
                ends_at=starts + timedelta(minutes=15), status="arrived", source="phone",
                arrived_at=starts, journey_id=journey.id,
            )  # fmt: skip
            setup.add(visit)
            setup.flush()
            session = JourneySession(
                organisation_id=org.id, branch_id=branch.id, journey_id=journey.id, appointment_id=visit.id,
                session_date=today(), status="attended", source="appointment", attended_at=starts,
            )  # fmt: skip
            setup.add(session)
            setup.flush()
            actor = Actor(
                user_id=None, organisation_id=org.id, branch_ids=frozenset({branch.id}), all_branches=False,
                active_branch_id=branch.id, permissions=frozenset(PERMISSIONS),
            )  # fmt: skip
            setup.commit()
            yield Committed(actor, journey.id, journey.version, session.id, session.version)
        finally:
            setup.rollback()
            if org_id is not None:
                for model in (
                    JourneyEvent, JourneyNote, JourneySession, AppointmentStatusEvent, Appointment,
                    TreatmentJourney, Patient, Doctor, TreatmentCategory, SettingValue, AppUser,
                    AppointmentType, Branch,
                ):  # fmt: skip
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _complete_session(c: Committed) -> Callable[[Session], Any]:
    return lambda s: sessions.complete(
        s, c.actor, c.journey_id, c.session_id, VersionIn(version=c.session_version)
    )


def _close(c: Committed) -> Callable[[Session], Any]:
    from app.modules.journeys import service as journeys
    from app.modules.journeys.schemas import CloseIn

    return lambda s: journeys.change_status(
        s, c.actor, c.journey_id, "complete", CloseIn(notes="Invented outcome", version=c.journey_version)
    )


def _state(engine, c: Committed) -> tuple[str, str]:
    with own_session(engine) as check:
        journey = check.get(TreatmentJourney, c.journey_id)
        session = check.get(JourneySession, c.session_id)
        assert journey is not None and session is not None
        return journey.status, session.status


def test_a_completion_first_holds_the_journey_and_the_close_waits(engine):
    with _committed(engine) as c:
        first, second, waited, _ = race(engine, c, _complete_session(c), _close(c))
        assert first == "ok"
        assert waited, "the close did not wait for the completion's shared lock on the journey"
        assert second == "ok"
        # The completion was made against an Active journey; the close then closed it with it counted.
        assert _state(engine, c) == ("completed", "completed")


def test_a_close_first_makes_the_waiting_completion_answer_journey_not_active(engine):
    with _committed(engine) as c:
        first, second, waited, _ = race(engine, c, _close(c), _complete_session(c))
        assert first == "ok"
        assert waited, "the completion did not wait for the close's lock on the journey"
        assert second == "journey_not_active"
        assert _state(engine, c) == ("completed", "attended")


# --- A note and a close racing (two sessions, both orders; review #63 F3) --------------------------


def _add_note(c: Committed) -> Callable[[Session], Any]:
    from app.modules.journeys import service as journeys
    from app.modules.journeys.schemas import NoteIn

    return lambda s: journeys.add_note(s, c.actor, c.journey_id, NoteIn(text="Invented race note"))


def _close_as(c: Committed, action: str) -> Callable[[Session], Any]:
    from app.modules.journeys import service as journeys
    from app.modules.journeys.schemas import CloseIn

    return lambda s: journeys.change_status(
        s, c.actor, c.journey_id, action, CloseIn(notes="Invented outcome", version=c.journey_version)
    )


def _notes(engine, c: Committed) -> tuple[str, list[str]]:
    with own_session(engine) as check:
        journey = check.get(TreatmentJourney, c.journey_id)
        assert journey is not None
        kinds = check.scalars(
            select(JourneyNote.kind).where(JourneyNote.journey_id == c.journey_id).order_by(JourneyNote.id)
        ).all()
        return journey.status, list(kinds)


@pytest.mark.parametrize(("action", "closed"), [("complete", "completed"), ("discontinue", "discontinued")])
def test_a_note_first_holds_the_journey_and_the_close_waits(engine, action, closed):
    with _committed(engine) as c:
        first, second, waited, _ = race(engine, c, _add_note(c), _close_as(c, action))
        assert first == "ok"
        assert waited, "the close did not wait for the note's shared lock on the journey"
        assert second == "ok"
        # The note was added to an Active journey; the close then closed it with its outcome note.
        assert _notes(engine, c) == (closed, ["note", "outcome"])


@pytest.mark.parametrize(("action", "closed"), [("complete", "completed"), ("discontinue", "discontinued")])
def test_a_close_first_makes_the_waiting_note_answer_journey_move_not_allowed(engine, action, closed):
    with _committed(engine) as c:
        first, second, waited, _ = race(engine, c, _close_as(c, action), _add_note(c))
        assert first == "ok"
        assert waited, "the note did not wait for the close's lock on the journey"
        assert second == "journey_move_not_allowed"
        assert _notes(engine, c) == (closed, ["outcome"])  # never a note on a closed journey
