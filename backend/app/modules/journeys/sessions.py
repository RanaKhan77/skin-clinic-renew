"""Journey sessions (F-10-T3; task #65; Master PRD F-10-T03; PRD #62 req. 7, 8, 10, 15, 18, 22;
REQ-TRT-004; BR-TRT-025; tech spec #62 §Architecture sessions, progress, numbering, lock order).

Imports only the journey models, ``journeys.access`` and ``rules``, masters, F-08's models and F-06's
branch clock, never ``appointments.service``, so F-08's arrival can call ``on_arrival`` without a loop.

- ``on_arrival``: F-08's ``_arrive_row`` calls it after the ``arrived`` event, in the arrival's
  transaction. A linked appointment whose type ``counts_as_session`` records one ``attended`` session
  and a ``session_attended`` event; never a second one for the same appointment (the unique partial
  index ``ux_journey_session_appointment_id``). It is recorded on an On hold or closed journey and
  with the switch off too (the one exception to the read-only rule, PRD req. 15), it is not narrowed
  by the journey visibility rule, and it never refuses the arrival.
- ``complete`` (``journeys.sessions.complete``): an attended session of an Active journey becomes
  completed. ``record`` (``journeys.edit``): a completed session without an appointment, dated not
  after today on the branch clock. ``undo`` (``journeys.edit``, a reason): a completed session returns
  to attended (with an appointment) or becomes undone (without); refused on a closed journey, so its
  count stays final. The reason is a ``session_undo`` note, masked in the audit row (inv#21).
- Every action checks the switch (``access.ensure_writable``), reads the journey through
  ``access.journeys`` (404 for one the actor may not see) and locks it ``FOR SHARE``, then locks the
  session ``FOR UPDATE`` and checks ``version`` (inv#11). A close takes the journey ``FOR UPDATE``, so
  a completion and a close serialise: the close waits for the completion, or the completion reads the
  closed journey afresh and answers ``journey_not_active``.
- Progress and numbering are computed on read (``rules.progress``, ``rules.number_sessions``).
  Nothing is deleted (inv#5).

Lock order: arrival: appointment → patient (F-06 visit) → journey (shared) → session insert;
complete and undo: journey (shared) → session. No path takes a session lock and then waits for a
journey, patient or appointment lock.
"""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.versioning import check_version
from app.modules.appointments.models import Appointment
from app.modules.journeys import access, rules
from app.modules.journeys.models import JourneyEvent, JourneyNote, JourneySession, TreatmentJourney
from app.modules.journeys.schemas import RecordSessionIn, UndoSessionIn, VersionIn
from app.modules.masters.models.lists import AppointmentType
from app.modules.patients.service import branch_today


def _now() -> datetime:
    return datetime.now(UTC)


def _status_label(status: str) -> str:
    return rules.STATUS_LABELS.get(status, status).lower()


def _not_active(row: TreatmentJourney) -> Conflict:
    return Conflict(
        f"This journey is {_status_label(row.status)}; sessions are completed on an Active journey only.",
        code="journey_not_active",
        details={"status": row.status},
    )


def _journey_closed(row: TreatmentJourney) -> Conflict:
    return Conflict(
        f"This journey is {_status_label(row.status)}. Reopen it before undoing a session.",
        code="journey_move_not_allowed",
        details={"status": row.status},
    )


def _session_refused(row: JourneySession) -> Conflict:
    return Conflict(
        f"This session is {row.status} and cannot be changed this way.",
        code="session_move_not_allowed",
        details={"status": row.status},
    )


def _event(
    db: Session,
    actor: Actor,
    journey: TreatmentJourney,
    kind: str,
    session: JourneySession,
    note_id: int | None = None,
) -> None:
    db.add(
        JourneyEvent(
            organisation_id=journey.organisation_id,
            branch_id=journey.branch_id,
            journey_id=journey.id,
            kind=kind,
            at=_now(),
            user_id=actor.user_id,
            session_id=session.id,
            note_id=note_id,
        )
    )
    db.flush()


# --- Progress and the answer ----------------------------------------------------------------------


def _facts(db: Session, journey: TreatmentJourney) -> tuple[list[rules.SessionFact], list[rules.LinkedFact]]:
    sessions = [
        rules.SessionFact(s.id, s.status, s.session_date, s.completed_at)
        for s in db.scalars(
            select(JourneySession).where(
                JourneySession.journey_id == journey.id,
                JourneySession.organisation_id == journey.organisation_id,
                JourneySession.is_active.is_(True),
            )
        )
    ]
    linked = [
        rules.LinkedFact(a.id, a.status, a.local_date, a.starts_at, a.ends_at)
        for a in db.scalars(
            select(Appointment).where(
                Appointment.journey_id == journey.id,
                Appointment.organisation_id == journey.organisation_id,
                Appointment.is_active.is_(True),
            )
        )
    ]
    return sessions, linked


def journey_progress(db: Session, journey: TreatmentJourney) -> rules.Progress:
    """The journey's progress from its stored sessions and linked appointments."""
    sessions, linked = _facts(db, journey)
    return rules.progress(journey.planned_sessions, sessions, linked, _now())


def session_out(row: JourneySession, numbers: dict[int, int]) -> dict[str, Any]:
    """A session as the screens read it: ids, dates, status and source; never a note (inv#21)."""
    return {
        "id": row.id,
        "journey_id": row.journey_id,
        "appointment_id": row.appointment_id,
        "session_date": row.session_date,
        "status": row.status,
        "source": row.source,
        "number": numbers.get(row.id),
        "attended_at": row.attended_at,
        "completed_at": row.completed_at,
        "completed_by": row.completed_by,
        "version": row.version,
    }


def _answer(db: Session, journey: TreatmentJourney, row: JourneySession) -> dict[str, Any]:
    sessions, linked = _facts(db, journey)
    return {
        "session": session_out(row, rules.number_sessions(sessions)),
        "progress": asdict(rules.progress(journey.planned_sessions, sessions, linked, _now())),
    }


# --- Attended on arrival (PRD req. 22) ------------------------------------------------------------


def on_arrival(db: Session, actor: Actor, appointment: Appointment) -> JourneySession | None:
    """Record the attended session of an arriving appointment, if it is linked and its type counts as
    a session. Never refuses the arrival: anything that stops the session leaves the arrival as it is."""
    if appointment.journey_id is None:
        return None
    counts = db.scalar(
        select(AppointmentType.counts_as_session).where(
            AppointmentType.id == appointment.appointment_type_id,
            AppointmentType.organisation_id == appointment.organisation_id,
        )
    )
    to = rules.session_move_to("attend", None, True)
    if not counts or to is None:
        return None
    journey = db.scalar(
        select(TreatmentJourney)
        .where(
            TreatmentJourney.id == appointment.journey_id,
            TreatmentJourney.organisation_id == appointment.organisation_id,
        )
        .with_for_update(of=TreatmentJourney, read=True)
        .execution_options(populate_existing=True)
    )
    if journey is None:
        return None
    if (
        db.scalar(select(JourneySession.id).where(JourneySession.appointment_id == appointment.id))
        is not None
    ):
        return None
    try:
        with db.begin_nested():
            row = JourneySession(
                organisation_id=journey.organisation_id,
                branch_id=journey.branch_id,
                journey_id=journey.id,
                appointment_id=appointment.id,
                session_date=appointment.local_date,
                status=to,
                source=rules.FROM_APPOINTMENT,
                attended_at=appointment.arrived_at or _now(),
            )
            db.add(row)
            db.flush()
            _event(db, actor, journey, rules.SESSION_MOVES["attend"].event, row)
    except IntegrityError:  # the unique index: the appointment's session already exists
        return None
    return row


# --- Complete, record, undo (PRD req. 7, 8, 18) ---------------------------------------------------


def _locked_journey(db: Session, actor: Actor, journey_id: int) -> TreatmentJourney:
    """A journey the actor may see, read afresh and locked ``FOR SHARE``; 404 otherwise."""
    row = db.scalar(
        access.journeys(db, actor)
        .where(TreatmentJourney.id == journey_id, TreatmentJourney.is_active.is_(True))
        .with_for_update(of=TreatmentJourney, read=True)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("Record not found.")
    return row


def _locked_session(db: Session, journey: TreatmentJourney, session_id: int) -> JourneySession:
    """A session of ``journey``, read afresh and locked ``FOR UPDATE``; 404 otherwise."""
    row = db.scalar(
        select(JourneySession)
        .where(
            JourneySession.id == session_id,
            JourneySession.journey_id == journey.id,
            JourneySession.organisation_id == journey.organisation_id,
            JourneySession.is_active.is_(True),
        )
        .with_for_update(of=JourneySession)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("Record not found.")
    return row


def _writable_journey(db: Session, actor: Actor, journey_id: int) -> TreatmentJourney:
    journey = _locked_journey(db, actor, journey_id)
    access.ensure_writable(db, actor, journey.branch_id)
    return journey


def complete(db: Session, actor: Actor, journey_id: int, session_id: int, body: VersionIn) -> dict[str, Any]:
    """Mark an attended session completed; 200 ``{session, progress}``."""
    move = rules.SESSION_MOVES["complete"]
    journey = _writable_journey(db, actor, journey_id)
    if journey.status not in move.journey_statuses:
        raise _not_active(journey)
    row = _locked_session(db, journey, session_id)
    check_version(row, body.version)
    to = rules.session_move_to(move.action, row.status, row.appointment_id is not None)
    if to is None:
        raise _session_refused(row)
    row.status, row.completed_at, row.completed_by = to, _now(), actor.user_id
    db.flush()
    _event(db, actor, journey, move.event, row)
    return _answer(db, journey, row)


def record(db: Session, actor: Actor, journey_id: int, body: RecordSessionIn) -> dict[str, Any]:
    """Record a completed session without an appointment; 201 ``{session, progress}``."""
    move = rules.SESSION_MOVES["record"]
    journey = _writable_journey(db, actor, journey_id)
    if journey.status not in move.journey_statuses:
        raise _not_active(journey)
    if body.session_date is None:
        raise AppError("Session date is required.", code="required", status_code=422, field="session_date")
    if body.session_date > branch_today(db, journey.organisation_id, journey.branch_id):
        raise AppError(
            "The session date cannot be after today.",
            code="session_date_in_future",
            status_code=422,
            field="session_date",
        )
    to = rules.session_move_to(move.action, None, False)
    assert to is not None
    row = JourneySession(
        organisation_id=journey.organisation_id,
        branch_id=journey.branch_id,
        journey_id=journey.id,
        session_date=body.session_date,
        status=to,
        source=rules.MANUAL,
        completed_at=_now(),
        completed_by=actor.user_id,
    )
    db.add(row)
    db.flush()
    _event(db, actor, journey, move.event, row)
    return _answer(db, journey, row)


def undo(db: Session, actor: Actor, journey_id: int, session_id: int, body: UndoSessionIn) -> dict[str, Any]:
    """Undo a session completion with a reason; 200 ``{session, progress}`` (the reason is not
    echoed)."""
    move = rules.SESSION_MOVES["undo"]
    journey = _writable_journey(db, actor, journey_id)
    if journey.status not in move.journey_statuses:
        raise _journey_closed(journey)
    row = _locked_session(db, journey, session_id)
    check_version(row, body.version)
    to = rules.session_move_to(move.action, row.status, row.appointment_id is not None)
    if to is None:
        raise _session_refused(row)
    reason = (body.reason or "").strip()
    if not reason:
        raise AppError("A reason is required.", code="required", status_code=422, field="reason")
    note = JourneyNote(
        organisation_id=journey.organisation_id,
        branch_id=journey.branch_id,
        journey_id=journey.id,
        kind=rules.SESSION_UNDO,
        text=reason,
        author_id=actor.user_id,
        written_at=_now(),
    )
    db.add(note)
    row.status, row.completed_at, row.completed_by = to, None, None
    db.flush()
    _event(db, actor, journey, move.event, row, note_id=note.id)
    return _answer(db, journey, row)
