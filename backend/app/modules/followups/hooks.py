"""What F-09 and F-08 call so the follow-up list follows the consultation and the appointment (F-16;
decision 7910169204 on #106, scope 1 and 2). Imports only models and the pure rules, so
``consultations.lifecycle`` and ``appointments.service`` can call it without an import loop.

- ``on_submitted`` (F-09's submit, after the snapshot, in its transaction): the follow-up a
  consultation first put on the list keeps that role for good; each submit copies the active row's
  date and journey to ``list_due_on`` and ``list_journey_id``. A first submit with a date or an
  interval puts the active row on the list (``state`` open); "not required" takes a listed follow-up
  off the lists (``list_due_on`` empty) and leaves its state, its calls and any booking as they are.
- The follow-up row is always the last lock of a path: a submit holds the patient and the
  consultation first, F-08's writes the appointment (and the patient for an arrival) first. It is
  locked ``FOR NO KEY UPDATE``, which a call's foreign-key check (``FOR KEY SHARE``) does not wait for.
- F-08: a cancel or the close of a missed appointment returns a follow-up booked for it to the list
  (open, no appointment); a rebook of the missed appointment moves the link to the new one (still
  Booked); an arrival makes it Done. A reschedule changes nothing: the link stays. An appointment no
  follow-up was booked for changes nothing.
"""

from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.request_context import Actor
from app.modules.appointments.models import Appointment
from app.modules.consultations.models import Consultation, FollowUp
from app.modules.followups import rules
from app.modules.followups.statuses import BOOKED, OPEN


def lock_row(db: Session, *where: object) -> FollowUp | None:
    """The follow-up matching ``where``, read afresh and locked ``FOR NO KEY UPDATE``."""
    return db.scalar(
        select(FollowUp)
        .where(*where)  # type: ignore[arg-type]
        .with_for_update(of=FollowUp, key_share=True)
        .execution_options(populate_existing=True)
    )


def on_submitted(db: Session, row: Consultation) -> None:
    """A consultation was submitted: its follow-up takes the submitted date and treatment."""
    active = db.scalar(
        select(FollowUp).where(FollowUp.consultation_id == row.id, FollowUp.is_active.is_(True))
    )
    listed = lock_row(db, FollowUp.consultation_id == row.id, FollowUp.state.isnot(None))
    due = active.due_on if active is not None else None
    if listed is None:
        if active is None or due is None:
            return
        listed = lock_row(db, FollowUp.id == active.id)
        assert listed is not None
        listed.state = OPEN
    listed.list_due_on = due
    listed.list_journey_id = active.journey_id if active is not None and due is not None else None
    db.flush()


def _back_on_the_list(db: Session, appointment: Appointment, action: str) -> None:
    row = lock_row(db, FollowUp.appointment_id == appointment.id, FollowUp.state == BOOKED)
    if row is None:
        return
    after = rules.move(row.state, action)
    assert after is not None
    row.state, row.appointment_id, row.booked_at, row.booked_by = after, None, None, None
    db.flush()


def on_cancelled(db: Session, actor: Actor, appointment: Appointment) -> None:
    """F-08 cancelled an appointment: a follow-up booked for it goes back on the list."""
    _back_on_the_list(db, appointment, "cancel")


def on_missed_closed(db: Session, actor: Actor, appointment: Appointment) -> None:
    """F-08 closed a missed appointment without rebooking: a follow-up booked for it goes back on the
    list (it is Done only when the patient arrives; reception may still close it with a reason)."""
    _back_on_the_list(db, appointment, "missed_closed")


def on_rebooked(db: Session, actor: Actor, missed: Appointment, new: Appointment) -> None:
    """F-08 rebooked a missed appointment: the follow-up's link moves to the new one; it stays Booked."""
    row = lock_row(db, FollowUp.appointment_id == missed.id, FollowUp.state == BOOKED)
    if row is None:
        return
    after = rules.move(row.state, "rebook")
    assert after is not None
    row.state, row.appointment_id = after, new.id
    row.booked_at, row.booked_by = datetime.now(UTC), actor.user_id
    db.flush()


def on_arrived(db: Session, actor: Actor, appointment: Appointment) -> None:
    """F-08 marked an appointment arrived: a follow-up booked for it is Done."""
    row = lock_row(db, FollowUp.appointment_id == appointment.id, FollowUp.state == BOOKED)
    if row is None:
        return
    after = rules.move(row.state, "arrive")
    assert after is not None
    row.state, row.done_at = after, datetime.now(UTC)
    db.flush()


def linked_follow_ups(db: Session, appointment_ids: Iterable[int]) -> dict[int, int]:
    """The follow-up each appointment was booked from (REQ-FUP-006): appointment id to follow-up id."""
    wanted = set(appointment_ids)
    if not wanted:
        return {}
    return {
        int(a): int(f)
        for a, f in db.execute(
            select(FollowUp.appointment_id, FollowUp.id).where(FollowUp.appointment_id.in_(wanted))
        )
        if a is not None
    }
