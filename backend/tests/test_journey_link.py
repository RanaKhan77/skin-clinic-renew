"""The journey link of an appointment (F-10-T2; task #64; Master PRD F-10-T02; PRD #62 req. 11, 12, 15,
16, 18, 23; REQ-APT-007; AC-APT-03; tech spec #62 §Architecture "The AC-APT-03 rule in F-08", lock
order, §Contracts, §Testing T2; inv#2, inv#3, inv#11, inv#17, inv#18, inv#25).

AC1 a needs-journey type is not booked, booked and arrived or rebooked without a journey, and a new
patient refused this way takes no number; AC2 a journey of another patient, branch, branch not held,
organisation or (without ``journeys.view_all``) doctor, or one that is not Active, is refused with its
code; AC3 a booking and a close racing in two sessions never leave a booking on a closed journey;
AC4 the reschedule and switch-off rules. End to end through the API, except the race, which commits an
invented organisation and removes it afterwards. Every name, number and mobile is invented (inv#8).
"""

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.ratelimit import sign_in_limiter
from app.core.request_context import Actor
from app.devdata.synthetic import Synthetic
from app.modules.access.models import AppUser
from app.modules.appointments import service as appointments
from app.modules.appointments.models import Appointment, AppointmentStatusEvent
from app.modules.appointments.schemas import AppointmentIn
from app.modules.journeys.models import JourneyEvent, JourneyNote, JourneySession, TreatmentJourney
from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
from app.modules.masters.models.lists import AppointmentType
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.org.models import Branch, Organisation
from app.modules.patients.models import Patient
from app.modules.settings.models import SettingValue
from tests.appointments_support import (
    MON,
    TUE,
    Scene,
    appointment,
    counters,
    counts,
    doctor,
    error,
    make_scene,
    ok,
    patient,
    today,
    walk_in_doctor,
    walk_in_slot,
)
from tests.conftest import PASSWORD, sign_in
from tests.journeys_support import own_session, race

BRANCH_HEADER = "x-branch-id"
YESTERDAY = today() - timedelta(days=1)
BOOKER = ["appointments.view", "appointments.view_all", "appointments.manage"]


@dataclass
class Link:
    s: Scene
    cat: TreatmentCategory
    needs: AppointmentType  # needs_journey
    optional: AppointmentType  # no flag
    gen: Synthetic

    @property
    def db(self) -> Session:
        return self.s.db

    def journey(
        self,
        *,
        who: Patient | None = None,
        branch: Branch | None = None,
        doc: Doctor | None = None,
        status: str = "active",
        organisation_id: int | None = None,
        category_id: int | None = None,
    ) -> TreatmentJourney:
        """A journey written directly, in any status."""
        who = who or self.s.p1
        row = TreatmentJourney(
            organisation_id=organisation_id or self.s.org,
            branch_id=(branch or self.s.a1).id,
            patient_id=who.id,
            treatment_category_id=category_id or self.cat.id,
            doctor_id=(doc or self.s.d1).id,
            start_date=today(),
            status=status,
            origin="patient",
            closed_at=None if status in ("active", "on_hold") else datetime.now(UTC),
        )
        self.db.add(row)
        self.db.flush()
        return row

    def set_status(self, row: TreatmentJourney, status: str) -> None:
        row.status = status
        row.closed_at = None if status in ("active", "on_hold") else datetime.now(UTC)
        self.db.flush()

    def user(
        self, permissions: list[str], *, doctor_id: int | None = None, branches: list[Branch] | None = None
    ) -> dict[str, str]:
        name = f"inv.{uuid.uuid4().hex[:10]}"
        org = self.s.world.organisation
        role = self.gen.role(org, name.replace(".", "_"), permissions)
        made = self.gen.user(org, name, PASSWORD, roles=[role], branches=branches or [self.s.a1])
        if doctor_id is not None:
            made.doctor_id = doctor_id
            self.db.flush()
        sign_in_limiter.reset()  # many invented users sign in from one address in a test
        return sign_in(self.s.client, made.username)

    def book(self, headers: dict[str, str] | None = None, **over: Any) -> Any:
        over.setdefault("appointment_type_id", self.needs.id)
        return self.s.book(headers, **over)

    def reschedule(
        self, row: Appointment | dict[str, Any], headers: dict[str, str] | None = None, **body: Any
    ):
        if isinstance(row, Appointment):
            self.db.refresh(row)
            ident, version = row.id, row.version
        else:
            ident, version = row["id"], row["version"]
        body.setdefault("date", MON.isoformat())
        return self.s.post(f"/{ident}/reschedule", {"version": version, **body}, headers)

    def stored(self, ident: int) -> Appointment:
        self.db.expire_all()
        found = self.db.get(Appointment, ident)
        assert found is not None
        return found

    def old_unlinked(self, day: date = MON, at: time = time(10)) -> Appointment:
        """An appointment of a needs-journey type saved before F-10: no journey."""
        row = appointment(self.db, self.s.p1, self.s.d1, day, at)
        row.appointment_type_id = self.needs.id
        self.db.flush()
        return row


@pytest.fixture
def link(client, db, world) -> Link:
    scene = make_scene(client, db, world)
    cat = TreatmentCategory(organisation_id=scene.org, name="Invented Pigment Care")
    needs = AppointmentType(organisation_id=scene.org, name="Invented Session Visit", needs_journey=True)
    optional = AppointmentType(organisation_id=scene.org, name="Invented Review Visit")
    db.add_all([cat, needs, optional])
    db.flush()
    return Link(scene, cat, needs, optional, Synthetic(db, seed=97))


def _switch_off(set_setting: Any, link: Link, branch: Branch | None = None) -> None:
    set_setting("journeys.enabled", False, organisation_id=link.s.org, branch_id=(branch or link.s.a1).id)


# --- AC1: a needs-journey type needs a journey ----------------------------------------------------


def test_a_needs_journey_type_is_refused_without_a_journey_naming_journey_id(link, db):
    before = counts(db)
    err = error(link.book(), 422, "journey_required")
    assert err["field"] == "journey_id"
    assert err["message"] == "Choose the patient's treatment journey for this appointment type."
    assert counts(db) == before


def test_a_needs_journey_type_books_with_an_active_journey_of_the_patient(link, db):
    j = link.journey()
    row = ok(link.book(journey_id=j.id), 201)["appointment"]
    assert row["journey_id"] == j.id
    assert link.stored(row["id"]).journey_id == j.id


def test_book_and_arrive_needs_a_journey_and_links_it(link, db):
    walk_in = walk_in_doctor(db, link.s.a1)
    day, start = walk_in_slot()
    body = {"doctor_id": walk_in.id, "date": day.isoformat(), "start_time": start, "source": "walk_in",
            "arrive": True}  # fmt: skip
    before, numbers = counts(db), counters(db)
    assert error(link.book(**body), 422, "journey_required")["field"] == "journey_id"
    assert counts(db) == before and counters(db) == numbers  # no visit, no visit number
    j = link.journey(doc=walk_in)
    made = ok(link.book(journey_id=j.id, **body), 201)
    assert made["appointment"]["status"] == "arrived"
    assert link.stored(made["appointment"]["id"]).journey_id == j.id


def test_a_rebook_of_a_needs_journey_type_needs_a_journey(link, db):
    gone = appointment(db, link.s.p1, link.s.d1, YESTERDAY, time(9))  # missed on read only
    assert (
        error(link.book(patient_id=None, rebooked_from_id=gone.id), 422, "journey_required")["field"]
        == "journey_id"
    )
    j = link.journey()
    row = ok(link.book(patient_id=None, rebooked_from_id=gone.id, journey_id=j.id), 201)["appointment"]
    assert row["rebooked_from_id"] == gone.id and link.stored(row["id"]).journey_id == j.id


def test_a_new_patient_with_a_needs_journey_type_is_refused_and_takes_no_number(link, db):
    fields = {"full_name": "Invented Tarsa Mellow", "mobile": "9000074101", "gender_id": link.s.gender.id,
              "date_of_birth": "1991-03-04"}  # fmt: skip
    before, numbers = counts(db), counters(db)
    err = error(link.book(patient_id=None, new_patient=fields), 422, "journey_required")
    assert err["field"] == "journey_id"
    assert counts(db) == before and counters(db) == numbers
    # A journey of an existing patient cannot be linked to the new one either.
    j = link.journey()
    error(link.book(patient_id=None, new_patient=fields, journey_id=j.id), 422, "journey_other_patient")
    assert counts(db) == before and counters(db) == numbers


def test_an_optional_type_books_with_and_without_a_journey(link, db):
    j = link.journey()
    plain = ok(link.book(appointment_type_id=link.optional.id), 201)["appointment"]
    assert link.stored(plain["id"]).journey_id is None
    linked = ok(link.book(appointment_type_id=link.optional.id, start_time="09:15", journey_id=j.id), 201)[
        "appointment"
    ]
    assert link.stored(linked["id"]).journey_id == j.id
    # The checks still apply when a journey is given.
    other = link.journey(who=link.s.p2)
    error(link.book(appointment_type_id=link.optional.id, start_time="09:30", journey_id=other.id),
          422, "journey_other_patient")  # fmt: skip
    held = link.journey(status="on_hold")
    error(link.book(appointment_type_id=link.optional.id, start_time="09:30", journey_id=held.id),
          409, "journey_not_active")  # fmt: skip


# --- AC2: isolation and status --------------------------------------------------------------------


def test_a_journey_of_another_patient_is_refused(link, db):
    j = link.journey(who=link.s.p2)
    before = counts(db)
    assert error(link.book(journey_id=j.id), 422, "journey_other_patient")["field"] == "journey_id"
    assert counts(db) == before


def test_a_journey_at_another_branch_is_refused(link, db):
    j = link.journey(branch=link.s.a2, doc=doctor(db, link.s.a2, "Dr Invented Farbranch"))
    assert error(link.book(journey_id=j.id), 422, "journey_other_branch")["field"] == "journey_id"
    assert counts(db)[2] == 0


def test_a_journey_at_a_branch_not_held_answers_invalid_value(link, db):
    j = link.journey(branch=link.s.a2, doc=doctor(db, link.s.a2, "Dr Invented Farbranch"))
    a1_only = link.user([*BOOKER, "journeys.view", "journeys.view_all"])
    err = error(link.book(a1_only, journey_id=j.id), 422, "invalid_value")
    assert err["field"] == "journey_id" and err["message"] == "Choose a journey from the list."
    assert counts(db)[2] == 0


def test_a_journey_of_another_organisation_or_unknown_answers_invalid_value(link, db, other_world):
    org_b = other_world.organisation.id
    branch_b = other_world.branches[0]
    cat_b = TreatmentCategory(organisation_id=org_b, name="Invented Other Care")
    doc_b = Doctor(organisation_id=org_b, name="Dr Invented Othertown")
    db.add_all([cat_b, doc_b])
    db.flush()
    who_b = patient(db, branch_b, "ZJL0901", "Invented Other Person", "+919000074901")
    foreign = link.journey(who=who_b, branch=branch_b, doc=doc_b, organisation_id=org_b, category_id=cat_b.id)
    for ident in (foreign.id, 10**12):
        err = error(link.book(journey_id=ident), 422, "invalid_value")
        assert err["field"] == "journey_id", ident
    assert counts(db)[2] == 0


def test_without_view_all_only_the_users_own_doctors_journey_links(link, db):
    own_only = link.user([*BOOKER, "journeys.view"], doctor_id=link.s.d1.id)
    theirs = link.journey(doc=link.s.d2)
    mine = link.journey(doc=link.s.d1)
    assert error(link.book(own_only, journey_id=theirs.id), 422, "invalid_value")["field"] == "journey_id"
    row = ok(link.book(own_only, journey_id=mine.id), 201)["appointment"]
    assert link.stored(row["id"]).journey_id == mine.id
    unlinked = link.user([*BOOKER, "journeys.view"])  # no doctor linked: no journey visible
    error(link.book(unlinked, start_time="09:15", journey_id=mine.id), 422, "invalid_value")


@pytest.mark.parametrize("status", ["on_hold", "completed", "discontinued"])
def test_a_journey_that_is_not_active_is_refused_with_its_status(link, db, status):
    j = link.journey(status=status)
    err = error(link.book(journey_id=j.id), 409, "journey_not_active")
    assert err["details"]["status"] == status
    assert counts(db)[2] == 0


# --- AC4: reschedule ------------------------------------------------------------------------------


def test_an_old_unlinked_needs_journey_appointment_needs_a_journey_to_move_and_is_then_linked(link, db):
    old = link.old_unlinked()
    assert error(link.reschedule(old, start_time="10:15"), 422, "journey_required")["field"] == "journey_id"
    assert link.stored(old.id).journey_id is None
    other = link.journey(who=link.s.p2)
    error(link.reschedule(old, start_time="10:15", journey_id=other.id), 422, "journey_other_patient")
    j = link.journey()
    moved = ok(link.reschedule(old, start_time="10:15", journey_id=j.id))["appointment"]
    assert moved["start"] == "10:15" and moved["journey_id"] == j.id
    assert link.stored(old.id).journey_id == j.id


def test_a_linked_appointment_keeps_its_link_and_refuses_another(link, db):
    j = link.journey()
    row = ok(link.book(journey_id=j.id), 201)["appointment"]
    row = ok(link.reschedule(row, start_time="09:15"))["appointment"]
    assert row["journey_id"] == j.id
    row = ok(link.reschedule(row, start_time="09:30", journey_id=j.id))["appointment"]
    assert row["journey_id"] == j.id
    other = link.journey()
    before = link.stored(row["id"]).starts_at
    err = error(
        link.reschedule(row, start_time="09:45", journey_id=other.id), 422, "journey_change_not_allowed"
    )
    assert err["field"] == "journey_id"
    stored = link.stored(row["id"])
    assert stored.journey_id == j.id and stored.starts_at == before


@pytest.mark.parametrize("status", ["on_hold", "completed", "discontinued"])
def test_a_linked_appointment_does_not_move_while_its_journey_is_not_active(link, db, status):
    j = link.journey()
    row = ok(link.book(journey_id=j.id), 201)["appointment"]
    link.set_status(j, status)
    err = error(link.reschedule(row, start_time="09:15"), 409, "journey_not_active")
    assert err["details"]["status"] == status
    assert link.stored(row["id"]).local_date == MON


def test_cancel_arrive_and_close_missed_of_old_unlinked_appointments_still_work(link, db):
    dropped = link.old_unlinked()
    db.refresh(dropped)
    ok(link.s.post(f"/{dropped.id}/cancel", {"reason": "Invented", "version": dropped.version}))
    walk_in = walk_in_doctor(db, link.s.a1)
    day, start = walk_in_slot()
    here = appointment(db, link.s.p1, walk_in, day, time.fromisoformat(start), minutes=5)
    here.appointment_type_id = link.needs.id
    db.flush()
    ok(link.s.post(f"/{here.id}/arrive", {}), 201)
    gone = appointment(db, link.s.p1, link.s.d1, YESTERDAY, time(9))
    gone.appointment_type_id = link.needs.id
    db.flush()
    ok(link.s.post(f"/{gone.id}/close-missed", {"reason": "Invented: moved away"}))
    assert [link.stored(r.id).status for r in (dropped, here, gone)] == ["cancelled", "arrived", "missed"]


# --- AC4: the switch off at the branch ------------------------------------------------------------


def test_with_the_switch_off_a_needs_journey_type_books_as_before(link, db, set_setting):
    _switch_off(set_setting, link)
    row = ok(link.book(), 201)["appointment"]
    assert link.stored(row["id"]).journey_id is None
    old = link.old_unlinked()
    ok(link.reschedule(old, start_time="10:15"))
    assert link.stored(old.id).journey_id is None


def test_with_the_switch_off_a_journey_is_refused_journeys_disabled(link, db, set_setting):
    j = link.journey()
    _switch_off(set_setting, link)
    before = counts(db)
    assert error(link.book(journey_id=j.id), 409, "journeys_disabled")["field"] == "journey_id"
    error(link.book(appointment_type_id=link.optional.id, journey_id=j.id), 409, "journeys_disabled")
    assert counts(db) == before
    old = link.old_unlinked()
    error(link.reschedule(old, start_time="10:15", journey_id=j.id), 409, "journeys_disabled")
    assert link.stored(old.id).journey_id is None


def test_with_the_switch_off_a_linked_appointment_moves_with_its_link_untouched(link, db, set_setting):
    j = link.journey()
    row = ok(link.book(journey_id=j.id), 201)["appointment"]
    link.set_status(j, "on_hold")
    _switch_off(set_setting, link)
    row = ok(link.reschedule(row, date=TUE.isoformat(), start_time="09:15"))["appointment"]
    assert row["local_date"] == TUE.isoformat() and row["journey_id"] == j.id
    assert link.stored(row["id"]).journey_id == j.id


def test_the_switch_at_another_branch_does_not_apply(link, db, set_setting):
    _switch_off(set_setting, link, link.s.a2)
    error(link.book(), 422, "journey_required")


# --- AC3: a booking and a close racing (two sessions, both orders) --------------------------------
#
# Real concurrent transactions need committed data: an invented organisation is committed (audit off,
# so nothing append-only is written to the shared history) and removed at the end.


@dataclass
class Committed:
    actor: Actor
    journey_id: int
    version: int
    booking: AppointmentIn


@contextmanager
def _committed(engine) -> Iterator[Committed]:
    """An invented organisation, clinic branch, doctor working every day 09:00 to 10:00, a
    needs-journey type, a patient and one Active journey, committed; everything removed afterwards."""
    with own_session(engine) as setup:
        org_id: int | None = None
        try:
            code = "JL" + uuid.uuid4().hex[:6].upper()
            org = Organisation(code=code, name="Invented Link Race Clinic")
            setup.add(org)
            setup.flush()
            org_id = org.id
            branch = Branch(
                organisation_id=org.id, code=code + "1", name="Invented Race Branch", kind="clinic"
            )
            setup.add(branch)
            setup.flush()
            needs = AppointmentType(organisation_id=org.id, name="Invented Race Session", needs_journey=True)
            race_doctor = Doctor(organisation_id=org.id, name="Dr Invented Linkrace")
            category = TreatmentCategory(organisation_id=org.id, name="Invented Race Care")
            setup.add_all([needs, race_doctor, category])
            setup.add(
                AppointmentType(organisation_id=org.id, name="Consultation", system_code="consultation")
            )
            setup.flush()
            setup.add(DoctorBranch(organisation_id=org.id, branch_id=branch.id, doctor_id=race_doctor.id))
            for weekday in range(7):
                setup.add(
                    DoctorSchedule(
                        organisation_id=org.id, branch_id=branch.id, doctor_id=race_doctor.id,
                        weekday=weekday, start_time=time(9), end_time=time(10), slot_minutes=15,
                    )
                )  # fmt: skip
            person = Patient(organisation_id=org.id, branch_id=branch.id, patient_number=f"{code}P",
                             full_name="Invented Linkrace Person", mobile="+919000074301")  # fmt: skip
            setup.add(person)
            setup.flush()
            journey = TreatmentJourney(
                organisation_id=org.id, branch_id=branch.id, patient_id=person.id,
                treatment_category_id=category.id, doctor_id=race_doctor.id, start_date=today(),
                status="active", origin="patient",
            )  # fmt: skip
            setup.add(journey)
            setup.flush()
            actor = Actor(
                user_id=None, organisation_id=org.id, branch_ids=frozenset({branch.id}), all_branches=False,
                active_branch_id=branch.id, permissions=frozenset(PERMISSIONS),
            )  # fmt: skip
            booking = AppointmentIn(
                patient_id=person.id, doctor_id=race_doctor.id, appointment_type_id=needs.id, date=MON,
                start_time=time(9), source="phone", journey_id=journey.id,
            )  # fmt: skip
            setup.commit()
            yield Committed(actor, journey.id, journey.version, booking)
        finally:
            setup.rollback()
            if org_id is not None:
                for model in (
                    AppointmentStatusEvent, Appointment, JourneyEvent, JourneySession, JourneyNote,
                    TreatmentJourney, Patient, DoctorSchedule, DoctorBranch, Doctor, TreatmentCategory,
                    SettingValue, AppUser, AppointmentType, Branch,
                ):  # fmt: skip
                    setup.execute(delete(model).where(model.organisation_id == org_id))
                setup.execute(delete(Organisation).where(Organisation.id == org_id))
            setup.commit()


def _close(c: Committed) -> Callable[[Session], Any]:
    from app.modules.journeys import service as journeys
    from app.modules.journeys.schemas import CloseIn

    return lambda s: journeys.change_status(
        s, c.actor, c.journey_id, "complete", CloseIn(notes="Invented outcome", version=c.version)
    )


def _booked(engine, c: Committed) -> list[tuple[int | None, str]]:
    with own_session(engine) as check:
        return [
            (row.journey_id, row.status)
            for row in check.scalars(
                select(Appointment).where(Appointment.organisation_id == c.actor.organisation_id)
            )
        ]


def _journey_status(engine, c: Committed) -> str:
    with own_session(engine) as check:
        row = check.get(TreatmentJourney, c.journey_id)
        assert row is not None
        return row.status


def test_a_booking_first_holds_the_journey_and_the_close_waits_and_lists_it(engine):
    with _committed(engine) as c:
        first, second, waited, closed = race(
            engine, c, lambda s: appointments.book(s, c.actor, c.booking), _close(c)
        )
        assert first == "ok"
        assert waited, "the close did not wait for the booking's shared lock on the journey"
        assert second == "ok"
        booked = _booked(engine, c)
        assert booked == [(c.journey_id, "scheduled")]
        # The booking was made against an Active journey; the close lists it and moves nothing.
        assert len(closed["scheduled"]) == 1
        assert _journey_status(engine, c) == "completed"


def test_a_close_first_makes_the_waiting_booking_answer_journey_not_active(engine):
    with _committed(engine) as c:
        first, second, waited, _ = race(
            engine, c, _close(c), lambda s: appointments.book(s, c.actor, c.booking)
        )
        assert first == "ok"
        assert waited, "the booking did not wait for the close's lock on the journey"
        assert second == "journey_not_active"
        assert _booked(engine, c) == []
        assert _journey_status(engine, c) == "completed"
