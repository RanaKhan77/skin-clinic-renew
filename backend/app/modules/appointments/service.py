"""Appointments service (F-08-T1): the day view and the slots of a doctor, clinic holidays and doctors'
leave with their clashes, and the Needs attention list (PRD #55 req. 1 to 4, 16, 20 to 22; tech spec
#55 §Architecture).

- Every query is scoped to the organisation and the actor's branches (inv#2); a record of another
  organisation or branch answers 404. The diary is kept at clinic branches only (REQ-LOC-007).
- A user without ``appointments.view_all`` sees only the doctor linked to their own account
  (``visible_doctor_ids``); another doctor's records answer 404 as another branch's do.
- A patient's name and number appear only for an actor holding ``patients.view``.
- Slots come from ``rules.slots_for`` and blocked periods from ``rules.blocked_by``: the day view,
  the clashes of a holiday or leave save and the Needs attention list use the same rule.
- A holiday or leave saved over Scheduled appointments succeeds and lists them; nothing is moved,
  cancelled or messaged. Holidays and leave are deactivated, never deleted (inv#5). Every change is
  audited by the session hook (inv#6); writes run in the caller's transaction.
"""

import hashlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, exists, false, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.access.models import AppUser
from app.modules.appointments import rules
from app.modules.appointments.models import (
    ARRIVED,
    CANCELLED,
    COMPLETED,
    HOLDING,
    MISSED,
    SCHEDULED,
    SOURCES,
    Appointment,
    AppointmentStatusEvent,
    DoctorLeave,
    Holiday,
)
from app.modules.appointments.schemas import (
    AppointmentIn,
    ArriveIn,
    CancelIn,
    CloseMissedIn,
    HolidayEditIn,
    HolidayIn,
    LeaveEditIn,
    LeaveIn,
    RescheduleIn,
)
from app.modules.audit.service import record_event
from app.modules.followups import hooks as follow_up_hooks
from app.modules.journeys import sessions as journey_sessions
from app.modules.journeys.access import enabled as journeys_enabled
from app.modules.journeys.link import check_link
from app.modules.journeys.reads import labels as journey_labels
from app.modules.masters.models.doctors import Doctor, DoctorBranch, DoctorSchedule
from app.modules.masters.models.lists import AppointmentType
from app.modules.masters.service import active_options
from app.modules.notifications.service import notify
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.patients.models import Patient, Visit
from app.modules.patients.schemas import PatientFields, VisitIn
from app.modules.patients.service import branch_today, branch_zone
from app.modules.settings.service import get_setting

CLINIC = "clinic"
VIEW_ALL = "appointments.view_all"
PATIENTS_VIEW = "patients.view"
SLOT_SETTING = "appointments.slot_minutes"
OUTSIDE_LOCATION = "Appointments are made only at clinic branches."
FREE, TAKEN, PAST = "free", "taken", "past"
CUTOFF_SETTING = "appointments.missed_cutoff"
AFTER_MINUTES_SETTING = "appointments.missed_after_minutes"
MORNING_SETTING = "appointments.missed_morning_time"
MISSED_DAYS_DEFAULT = 7
MISSED_DAYS_MAX = 31


# --- Shared parts ---------------------------------------------------------------------------------


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


def _invalid(message: str, code: str, field: str | None) -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


def _hhmm(at: time | None) -> str | None:
    return None if at is None else at.strftime("%H:%M")


def _lock(db: Session, *parts: object, shared: bool = False) -> None:
    """A transaction lock on a key worked out here, so no value is sent to the database as text
    (as ``patients.service.lock_mobile``). Released at commit or rollback. A shared lock waits only
    for the exclusive one on the same key."""
    digest = hashlib.blake2b(":".join(map(str, parts)).encode(), digest_size=8).digest()
    key = int.from_bytes(digest, "big", signed=True)
    take = func.pg_advisory_xact_lock_shared if shared else func.pg_advisory_xact_lock
    db.execute(select(take(key)))


def _lock_doctor_day(db: Session, organisation_id: int, doctor_id: int, day: date) -> None:
    """The lock every booking and reschedule takes for a doctor's day, so two of them on one day run
    one after the other (PRD req. 11, 23)."""
    _lock(db, "appointment.doctor_day", organisation_id, doctor_id, day)


def _lock_doctor_leave(
    db: Session, organisation_id: int, doctor_id: int, branch_id: int, *, shared: bool
) -> None:
    """A leave save holds this key alone; bookings and reschedules share it, so a leave saved while a
    booking is in progress waits for it and lists it among its clashes. One lock per save, whatever
    the leave's length (review #57 F1)."""
    _lock(db, "doctor_leave", organisation_id, doctor_id, branch_id, shared=shared)


def _lock_holiday_date(db: Session, organisation_id: int, branch_id: int, day: date, *, shared: bool) -> None:
    """A holiday save holds this key alone; bookings share it, so a holiday saved while a booking is
    in progress waits for it and lists it among its clashes."""
    _lock(db, "holiday", organisation_id, branch_id, day, shared=shared)


def _flush(db: Session, conflict: AppError) -> None:
    """Flush; a uniqueness race past the checks answers ``conflict``, never the database's text."""
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise conflict from None
        raise _invalid("A value is not valid for this record.", "invalid_value", None) from None


def diary_branch(db: Session, actor: Actor, branch_id: int | None = None) -> Branch:
    """The branch whose diary is read or changed: ``branch_id``, else the active branch. It must be
    an active branch of the organisation that the actor holds (404 otherwise) and a clinic."""
    wanted = branch_id if branch_id is not None else actor.active_branch_id
    if wanted is None:
        raise _invalid("Choose a branch first.", "branch_required", None)
    branch = db.scalar(
        select(Branch).where(
            Branch.id == wanted, Branch.organisation_id == actor.organisation_id, Branch.is_active.is_(True)
        )
    )
    if branch is None or not actor.can_see_branch(branch.id):
        raise NotFound("Record not found.")
    if branch.kind != CLINIC:
        raise Conflict(OUTSIDE_LOCATION, code="outside_location")
    return branch


def visible_doctor_ids(db: Session, actor: Actor) -> set[int] | None:
    """The doctors whose diary the actor may see: every doctor (None) with ``appointments.view_all``,
    else only the doctor linked to their own account, or none (PRD req. 21)."""
    if actor.can(VIEW_ALL):
        return None
    if actor.user_id is None:
        return set()
    doctor_id = db.scalar(select(AppUser.doctor_id).where(AppUser.id == actor.user_id))
    return {doctor_id} if doctor_id is not None else set()


def _doctor_filter(column: Any, visible: set[int] | None) -> ColumnElement[bool]:
    condition: ColumnElement[bool]
    if visible is None:
        condition = column.isnot(None)
    else:
        condition = column.in_(visible) if visible else false()
    return condition


def _branch_doctors(db: Session, actor: Actor, branch: Branch, visible: set[int] | None) -> list[Doctor]:
    """Active doctors with an active link to ``branch`` that the actor may see, by name."""
    links = scoped(select(DoctorBranch.doctor_id), DoctorBranch, actor, branch_id=branch.id).where(
        DoctorBranch.is_active.is_(True)
    )
    return list(
        db.scalars(
            select(Doctor)
            .where(
                Doctor.organisation_id == actor.organisation_id,
                Doctor.is_active.is_(True),
                Doctor.id.in_(links),
                _doctor_filter(Doctor.id, visible),
            )
            .order_by(func.lower(Doctor.name), Doctor.id)
        )
    )


def doctor_at(db: Session, actor: Actor, branch: Branch, doctor_id: int, field: str = "doctor_id") -> Doctor:
    """A doctor the actor may see, working at ``branch``. A doctor of another organisation, one the
    actor may not see, or one working only at branches the actor does not hold answers 404; one
    working at another of the actor's branches answers 422 ``doctor_not_at_branch``."""
    visible = visible_doctor_ids(db, actor)
    doctor = db.scalar(
        select(Doctor).where(
            Doctor.id == doctor_id,
            Doctor.organisation_id == actor.organisation_id,
            Doctor.is_active.is_(True),
        )
    )
    if doctor is None or (visible is not None and doctor.id not in visible):
        raise NotFound("Record not found.")
    links = set(
        db.scalars(
            select(DoctorBranch.branch_id).where(
                DoctorBranch.doctor_id == doctor.id,
                DoctorBranch.organisation_id == actor.organisation_id,
                DoctorBranch.is_active.is_(True),
            )
        )
    )
    if not any(actor.can_see_branch(b) for b in links):
        raise NotFound("Record not found.")
    if branch.id not in links:
        raise _invalid("This doctor does not work at this branch.", "doctor_not_at_branch", field)
    return doctor


def _now() -> datetime:
    return datetime.now(UTC)


def _holidays(
    db: Session, actor: Actor, branch_id: int, day_from: date, day_to: date
) -> list[rules.HolidayPeriod]:
    rows = db.scalars(
        scoped(select(Holiday), Holiday, actor, branch_id=branch_id).where(
            Holiday.is_active.is_(True), Holiday.holiday_date >= day_from, Holiday.holiday_date <= day_to
        )
    )
    return [rules.HolidayPeriod(h.id, h.holiday_date, h.name) for h in rows]


def _period(row: DoctorLeave) -> rules.LeavePeriod:
    return rules.LeavePeriod(row.id, row.doctor_id, row.date_from, row.date_to, row.from_time, row.to_time)


def _leave_rows(
    db: Session, actor: Actor, branch_id: int, day_from: date, day_to: date, visible: set[int] | None
) -> list[DoctorLeave]:
    return list(
        db.scalars(
            scoped(select(DoctorLeave), DoctorLeave, actor, branch_id=branch_id)
            .where(
                DoctorLeave.is_active.is_(True),
                DoctorLeave.date_from <= day_to,
                DoctorLeave.date_to >= day_from,
                _doctor_filter(DoctorLeave.doctor_id, visible),
            )
            .order_by(DoctorLeave.date_from, DoctorLeave.from_time.nulls_first(), DoctorLeave.id)
        )
    )


def _slot_minutes(db: Session, organisation_id: int) -> int:
    return int(get_setting(SLOT_SETTING, organisation_id=organisation_id, db=db))


def _timings(
    db: Session, actor: Actor, branch_id: int, doctor_ids: Iterable[int]
) -> dict[int, list[DoctorSchedule]]:
    wanted = set(doctor_ids)
    found: dict[int, list[DoctorSchedule]] = {d: [] for d in wanted}
    if not wanted:
        return found
    for row in db.scalars(
        scoped(select(DoctorSchedule), DoctorSchedule, actor, branch_id=branch_id).where(
            DoctorSchedule.is_active.is_(True), DoctorSchedule.doctor_id.in_(wanted)
        )
    ):
        found[row.doctor_id].append(row)
    return found


# --- The missed cut-off: show on read (F-08-T3; PRD req. 15; D-31; AC-APT-04) ----------------------


class Cutoffs:
    """The missed cut-off of an organisation's appointments (``rules.missed_cutoff``) with the
    organisation's settings, read once, and each doctor's timings at a branch, read once. The screens,
    the writes and the ``mark-missed`` job all use it: one semantic authority."""

    def __init__(self, db: Session, organisation_id: int) -> None:
        self.db = db
        self.organisation_id = organisation_id
        self._settings: tuple[str, int, time] | None = None
        self._timings: dict[tuple[int, int], list[DoctorSchedule]] = {}
        self._zones: dict[int, str] = {}

    def _values(self) -> tuple[str, int, time]:
        if self._settings is None:
            org, db = self.organisation_id, self.db
            self._settings = (
                str(get_setting(CUTOFF_SETTING, organisation_id=org, db=db)),
                int(get_setting(AFTER_MINUTES_SETTING, organisation_id=org, db=db)),
                time.fromisoformat(str(get_setting(MORNING_SETTING, organisation_id=org, db=db))),
            )
        return self._settings

    def _zone(self, branch_id: int) -> str:
        if branch_id not in self._zones:
            self._zones[branch_id] = branch_zone(self.db, self.organisation_id, branch_id)
        return self._zones[branch_id]

    def _doctor_timings(self, doctor_id: int, branch_id: int) -> list[DoctorSchedule]:
        found = self._timings.get((doctor_id, branch_id))
        if found is None:
            found = list(
                self.db.scalars(
                    select(DoctorSchedule).where(
                        DoctorSchedule.organisation_id == self.organisation_id,
                        DoctorSchedule.branch_id == branch_id,
                        DoctorSchedule.doctor_id == doctor_id,
                        DoctorSchedule.is_active.is_(True),
                    )
                )
            )
            self._timings[(doctor_id, branch_id)] = found
        return found

    def cutoff(self, row: Appointment) -> datetime:
        mode, minutes, morning = self._values()
        last = None
        if mode == rules.END_OF_DAY:
            last = rules.last_end(self._doctor_timings(row.doctor_id, row.branch_id), row.local_date)
        return rules.missed_cutoff(mode, minutes, morning, row, last, self._zone(row.branch_id))

    def missed(self, row: Appointment, now: datetime) -> bool:
        """A stored Scheduled appointment whose cut-off has passed: Missed on read."""
        return row.status == SCHEDULED and rules.is_missed(self.cutoff(row), now)

    def status(self, row: Appointment, now: datetime) -> str:
        """The effective status: ``missed`` for a Scheduled appointment past its cut-off, else the
        stored one. The one entry point every reader uses (the tech spec's ``effective_status``;
        Verify R8)."""
        return MISSED if self.missed(row, now) else row.status


def store_missed(db: Session, row: Appointment, cutoff: datetime, now: datetime) -> None:
    """Store a Scheduled appointment past its cut-off as Missed with one ``missed`` event (no user:
    the cut-off, not a person, made it Missed). The row must be locked by the caller. Used by the
    job and by Close and Rebook, so the event always follows the status move."""
    row.status, row.missed_at = MISSED, now
    db.flush()
    db.add(
        AppointmentStatusEvent(
            organisation_id=row.organisation_id,
            branch_id=row.branch_id,
            appointment_id=row.id,
            kind="missed",
            at=now,
            user_id=None,
            cutoff_at=cutoff,
        )
    )
    db.flush()


# --- Appointment rows -----------------------------------------------------------------------------


def _names(db: Session, model: Any, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return dict(db.execute(select(model.id, model.name).where(model.id.in_(wanted))).all())


def _block_out(block: rules.Block | None) -> dict[str, Any] | None:
    return None if block is None else {"kind": block.kind, "id": block.id, "name": block.name}


def _times(row: Appointment, zone: str) -> tuple[time, time]:
    return rules.local_time(row.starts_at, zone), rules.local_time(row.ends_at, zone)


def _clash(
    row: Appointment,
    zone: str,
    holidays: Sequence[rules.HolidayPeriod],
    leave: Sequence[rules.LeavePeriod],
) -> rules.Block | None:
    """The holiday or leave a Scheduled appointment falls in (``rules.blocked_by``), or None."""
    if row.status != SCHEDULED:
        return None
    start, end = _times(row, zone)
    return rules.blocked_by(row.doctor_id, row.local_date, start, end, holidays, leave)


def _appointment_rows(
    db: Session,
    actor: Actor,
    rows: Sequence[Appointment],
    zone: str,
    holidays: Sequence[rules.HolidayPeriod] = (),
    leave: Sequence[rules.LeavePeriod] = (),
) -> list[dict[str, Any]]:
    """Appointments as the screens show them. Patient fields only with ``patients.view``."""
    see_patients = actor.can(PATIENTS_VIEW)
    cutoffs, now = Cutoffs(db, actor.organisation_id), _now()
    patients: dict[int, Patient] = {}
    if see_patients and rows:
        patients = {
            p.id: p for p in db.scalars(select(Patient).where(Patient.id.in_({r.patient_id for r in rows})))
        }
    doctors = _names(db, Doctor, (r.doctor_id for r in rows))
    types = _names(db, AppointmentType, (r.appointment_type_id for r in rows))
    # The label only of a journey the actor may see; another's keeps its id and has ``journey`` null.
    journeys = journey_labels(db, actor, {r.journey_id for r in rows if r.journey_id is not None})
    # F-16 (REQ-FUP-006): the follow-up an appointment was booked from, so planned follow-ups are told
    # apart from other visits.
    follow_ups = follow_up_hooks.linked_follow_ups(db, [r.id for r in rows])
    out = []
    for r in rows:
        start, end = _times(r, zone)
        patient = patients.get(r.patient_id)
        status = cutoffs.status(r, now)
        out.append(
            {
                "id": r.id,
                "branch_id": r.branch_id,
                "doctor_id": r.doctor_id,
                "doctor": doctors.get(r.doctor_id),
                "patient_id": r.patient_id if see_patients else None,
                "patient_name": patient.full_name if patient else None,
                "patient_number": patient.patient_number if patient else None,
                "appointment_type_id": r.appointment_type_id,
                "appointment_type": types.get(r.appointment_type_id),
                "local_date": r.local_date,
                "start": _hhmm(start),
                "end": _hhmm(end),
                "starts_at": r.starts_at,
                "ends_at": r.ends_at,
                "status": status,
                "missed_pending": status == MISSED and r.status == SCHEDULED,
                "source": r.source,
                "overbooked": r.overbooked,
                "note": r.note,
                "version": r.version,
                "clash": _block_out(_clash(r, zone, holidays, leave)),
                "rebooked_from_id": r.rebooked_from_id,
                "journey_id": r.journey_id,
                "journey": (
                    {"id": r.journey_id, "label": journeys[r.journey_id]}
                    if r.journey_id in journeys
                    else None
                ),
                "follow_up_id": follow_ups.get(r.id),
            }
        )
    return out


# --- Options of the booking dialog (F-08-T4; review #57 finding F5) --------------------------------

SOURCE_LABELS = {
    "walk_in": "Walk-in", "phone": "Phone", "website": "Website", "whatsapp": "WhatsApp", "other": "Other",
}  # fmt: skip


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """What the booking dialog needs in one read: the clinic branches the actor holds, each with the
    doctors the actor may see there; the active appointment types and the locked default; the fixed
    source list; today on the active branch's clock; and whether overbooking is on and allowed for
    the actor. Outside locations are left out (PRD req. 16); nothing here names a patient."""
    visible = visible_doctor_ids(db, actor)
    branches = db.scalars(
        select(Branch)
        .where(
            Branch.organisation_id == actor.organisation_id,
            Branch.is_active.is_(True),
            Branch.kind == CLINIC,
        )
        .order_by(Branch.id)
    ).all()
    held = [b for b in branches if actor.can_see_branch(b.id)]
    types = active_options(db, actor, "appointment-types")
    default = next((t.id for t in types if getattr(t, "system_code", None) == CONSULTATION), None)
    active = actor.active_branch_id
    today = (
        branch_today(db, actor.organisation_id, active)
        if active is not None and any(b.id == active for b in held)
        else None
    )
    overbooking = bool(get_setting(OVERBOOK_SETTING, organisation_id=actor.organisation_id, db=db))
    return {
        "branches": [
            {
                "id": b.id,
                "code": b.code,
                "name": b.name,
                "doctors": [{"id": d.id, "name": d.name} for d in _branch_doctors(db, actor, b, visible)],
                "journeys_enabled": journeys_enabled(db, actor.organisation_id, b.id),
            }
            for b in held
        ],
        "active_branch_id": active,
        "journeys_enabled": journeys_enabled(db, actor.organisation_id, active)
        if active is not None
        else False,
        "today": today,
        "appointment_types": [
            {
                "id": t.id,
                "name": t.name,
                "system_code": getattr(t, "system_code", None),
                "needs_journey": bool(t.needs_journey),
                "counts_as_session": bool(t.counts_as_session),
            }
            for t in types
        ],
        "default_appointment_type_id": default,
        "sources": [{"value": v, "label": SOURCE_LABELS[v]} for v in SOURCES],
        "overbooking": overbooking,
        "can_overbook": overbooking and actor.can(OVERBOOK),
        "missed_cutoff": str(get_setting(CUTOFF_SETTING, organisation_id=actor.organisation_id, db=db)),
    }


# --- Day view and slots (PRD req. 1, 20) ----------------------------------------------------------


def _overlapping(rows: Sequence[Appointment], doctor_id: int, begin: datetime, end: datetime) -> list[int]:
    return [a.id for a in rows if a.doctor_id == doctor_id and a.starts_at < end and a.ends_at > begin]


def _slot_rows(
    doctor: Doctor,
    timings: Sequence[DoctorSchedule],
    day: date,
    zone: str,
    now: datetime,
    default_minutes: int,
    holding: Sequence[Appointment],
    holidays: Sequence[rules.HolidayPeriod],
    leave: Sequence[rules.LeavePeriod],
    elsewhere: Sequence[Appointment] = (),
) -> list[dict[str, Any]]:
    """A doctor's slots on ``day`` with their state: blocked (holiday, leave) first, then taken (a
    Scheduled or Arrived appointment overlaps it, also one that started in an earlier slot: T1 review
    F1; or one of the doctor's at another branch, as the booking check counts it: Verify R4), then
    past, else free. Every slot lists the holding appointments of this branch that overlap it, and
    those of other branches by id only (``other_branch_ids``)."""
    out = []
    for slot in rules.slots_for(timings, day, default_minutes, doctor_minutes=doctor.slot_minutes):
        begin = rules.moment(day, slot.start, zone)
        end = rules.slot_end(day, slot, zone)
        inside = _overlapping(holding, doctor.id, begin, end)
        away = _overlapping(elsewhere, doctor.id, begin, end)
        block = rules.blocked_by(doctor.id, day, slot.start, slot.end, holidays, leave)
        if block is not None:
            state: str = block.kind
        elif inside or away:
            state = TAKEN
        elif rules.is_past(day, slot, zone, now):
            state = PAST
        else:
            state = FREE
        out.append(
            {
                "start": _hhmm(slot.start),
                "end": _hhmm(slot.end),
                "minutes": slot.minutes,
                "state": state,
                "appointment_ids": inside,
                "other_branch_ids": away,
                "block": _block_out(block),
            }
        )
    return out


def _elsewhere(
    db: Session, actor: Actor, branch_id: int, doctor_ids: Iterable[int], day: date
) -> list[Appointment]:
    """The Scheduled or Arrived appointments of these doctors at the organisation's other branches
    around ``day`` (the day before and after cover another branch's clock). Only their ids and times
    are used: no patient or branch detail leaves this read (Verify R4)."""
    wanted = set(doctor_ids)
    if not wanted:
        return []
    return list(
        db.scalars(
            select(Appointment).where(
                Appointment.organisation_id == actor.organisation_id,
                Appointment.branch_id != branch_id,
                Appointment.doctor_id.in_(wanted),
                Appointment.status.in_(HOLDING),
                Appointment.is_active.is_(True),
                Appointment.local_date >= day - timedelta(days=1),
                Appointment.local_date <= day + timedelta(days=1),
            )
        )
    )


def _holiday_out(row: Holiday) -> dict[str, Any]:
    return {
        "id": row.id,
        "branch_id": row.branch_id,
        "holiday_date": row.holiday_date,
        "name": row.name,
        "is_active": row.is_active,
        "version": row.version,
    }


def _leave_out(row: DoctorLeave, doctors: dict[int, str]) -> dict[str, Any]:
    return {
        "id": row.id,
        "branch_id": row.branch_id,
        "doctor_id": row.doctor_id,
        "doctor": doctors.get(row.doctor_id),
        "date_from": row.date_from,
        "date_to": row.date_to,
        "from_time": _hhmm(row.from_time),
        "to_time": _hhmm(row.to_time),
        "reason": row.reason,
        "is_active": row.is_active,
        "version": row.version,
    }


def day_view(db: Session, actor: Actor, day: date | None = None) -> dict[str, Any]:
    """One day of the active branch: a column per visible doctor working there that day (or holding
    an appointment that day) with their slots, the day's appointments with their clash marks, the
    cancelled ones, the holiday and the leave."""
    branch = diary_branch(db, actor)
    zone = branch_zone(db, actor.organisation_id, branch.id)
    now = _now()
    today = now.astimezone(ZoneInfo(zone)).date()
    day = day or today
    visible = visible_doctor_ids(db, actor)
    rows = list(
        db.scalars(
            scoped(select(Appointment), Appointment, actor, branch_id=branch.id)
            .where(
                Appointment.local_date == day,
                Appointment.is_active.is_(True),
                _doctor_filter(Appointment.doctor_id, visible),
            )
            .order_by(Appointment.starts_at, Appointment.id)
        )
    )
    doctors = {d.id: d for d in _branch_doctors(db, actor, branch, visible)}
    missing = {r.doctor_id for r in rows} - set(doctors)
    if missing:
        doctors.update(
            {
                d.id: d
                for d in db.scalars(
                    select(Doctor).where(
                        Doctor.id.in_(missing), Doctor.organisation_id == actor.organisation_id
                    )
                )
            }
        )
    holidays = _holidays(db, actor, branch.id, day, day)
    leave_rows = _leave_rows(db, actor, branch.id, day, day, visible)
    leave = [_period(r) for r in leave_rows]
    timings = _timings(db, actor, branch.id, doctors)
    default_minutes = _slot_minutes(db, actor.organisation_id)
    holding = [r for r in rows if r.status in HOLDING]
    elsewhere = _elsewhere(db, actor, branch.id, doctors, day)
    columns = []
    for doctor in sorted(doctors.values(), key=lambda d: (d.name.lower(), d.id)):
        slots = _slot_rows(
            doctor, timings[doctor.id], day, zone, now, default_minutes, holding, holidays, leave, elsewhere
        )
        if slots or any(r.doctor_id == doctor.id for r in rows):
            columns.append({"doctor_id": doctor.id, "doctor": doctor.name, "slots": slots})
    names = {d.id: d.name for d in doctors.values()}
    holiday_rows = [h for h in holidays if h.day == day]
    return {
        "date": day,
        "today": today,
        "branch_id": branch.id,
        "holiday": {"id": holiday_rows[0].id, "name": holiday_rows[0].name} if holiday_rows else None,
        "columns": columns,
        "appointments": _appointment_rows(
            db, actor, [r for r in rows if r.status != CANCELLED], zone, holidays, leave
        ),
        "cancelled": _appointment_rows(db, actor, [r for r in rows if r.status == CANCELLED], zone),
        "leave": [_leave_out(r, names) for r in leave_rows],
    }


def slots(
    db: Session, actor: Actor, doctor_id: int, day: date, branch_id: int | None = None
) -> dict[str, Any]:
    """The slots of one doctor on ``day`` at a branch (default the active one), with their state."""
    branch = diary_branch(db, actor, branch_id)
    doctor = doctor_at(db, actor, branch, doctor_id)
    zone = branch_zone(db, actor.organisation_id, branch.id)
    holding = list(
        db.scalars(
            scoped(select(Appointment), Appointment, actor, branch_id=branch.id).where(
                Appointment.doctor_id == doctor.id,
                Appointment.local_date == day,
                Appointment.is_active.is_(True),
                Appointment.status.in_(HOLDING),
            )
        )
    )
    leave = [_period(r) for r in _leave_rows(db, actor, branch.id, day, day, {doctor.id})]
    rows = _slot_rows(
        doctor,
        _timings(db, actor, branch.id, [doctor.id])[doctor.id],
        day,
        zone,
        _now(),
        _slot_minutes(db, actor.organisation_id),
        holding,
        _holidays(db, actor, branch.id, day, day),
        leave,
        _elsewhere(db, actor, branch.id, [doctor.id], day),
    )
    return {"doctor_id": doctor.id, "doctor": doctor.name, "branch_id": branch.id, "date": day, "slots": rows}


# --- Clashes and Needs attention (PRD req. 4) -----------------------------------------------------


def _scheduled(db: Session, actor: Actor, branch_id: int, visible: set[int] | None) -> Any:
    return scoped(select(Appointment), Appointment, actor, branch_id=branch_id).where(
        Appointment.status == SCHEDULED,
        Appointment.is_active.is_(True),
        _doctor_filter(Appointment.doctor_id, visible),
    )


def _clashes(
    db: Session,
    actor: Actor,
    branch_id: int,
    query: Any,
    holidays: Sequence[rules.HolidayPeriod],
    leave: Sequence[rules.LeavePeriod],
) -> list[dict[str, Any]]:
    """The Scheduled appointments of ``query`` that fall in ``holidays`` or ``leave``, unchanged."""
    zone = branch_zone(db, actor.organisation_id, branch_id)
    rows = db.scalars(query.order_by(Appointment.starts_at, Appointment.id)).all()
    hit = [r for r in rows if _clash(r, zone, holidays, leave) is not None]
    return _appointment_rows(db, actor, hit, zone, holidays, leave)


def _holiday_clashes(db: Session, actor: Actor, row: Holiday) -> list[dict[str, Any]]:
    if not row.is_active:
        return []
    query = _scheduled(db, actor, row.branch_id, visible_doctor_ids(db, actor)).where(
        Appointment.local_date == row.holiday_date
    )
    return _clashes(
        db, actor, row.branch_id, query, [rules.HolidayPeriod(row.id, row.holiday_date, row.name)], []
    )


def _leave_clashes(db: Session, actor: Actor, row: DoctorLeave) -> list[dict[str, Any]]:
    if not row.is_active:
        return []
    query = _scheduled(db, actor, row.branch_id, visible_doctor_ids(db, actor)).where(
        Appointment.doctor_id == row.doctor_id,
        Appointment.local_date >= row.date_from,
        Appointment.local_date <= row.date_to,
    )
    return _clashes(db, actor, row.branch_id, query, [], [_period(row)])


def attention(db: Session, actor: Actor) -> dict[str, Any]:
    """Scheduled appointments of the active branch from today on that fall in an active holiday or
    leave. Each stays until it is rescheduled or cancelled, or the holiday or leave is deactivated."""
    branch = diary_branch(db, actor)
    zone = branch_zone(db, actor.organisation_id, branch.id)
    today = _now().astimezone(ZoneInfo(zone)).date()
    visible = visible_doctor_ids(db, actor)
    on_holiday = exists().where(
        Holiday.branch_id == Appointment.branch_id,
        Holiday.organisation_id == Appointment.organisation_id,
        Holiday.holiday_date == Appointment.local_date,
        Holiday.is_active.is_(True),
    )
    on_leave = exists().where(
        DoctorLeave.branch_id == Appointment.branch_id,
        DoctorLeave.organisation_id == Appointment.organisation_id,
        DoctorLeave.doctor_id == Appointment.doctor_id,
        DoctorLeave.date_from <= Appointment.local_date,
        DoctorLeave.date_to >= Appointment.local_date,
        DoctorLeave.is_active.is_(True),
    )
    query = _scheduled(db, actor, branch.id, visible).where(
        Appointment.local_date >= today, or_(on_holiday, on_leave)
    )
    rows = db.scalars(query.order_by(Appointment.starts_at, Appointment.id)).all()
    if not rows:
        return {"items": []}
    last = max(r.local_date for r in rows)
    holidays = _holidays(db, actor, branch.id, today, last)
    leave = [_period(r) for r in _leave_rows(db, actor, branch.id, today, last, visible)]
    cutoffs, now = Cutoffs(db, actor.organisation_id), _now()
    # A clash already past its cut-off is Missed: it is rebooked from the missed list instead.
    hit = [r for r in rows if _clash(r, zone, holidays, leave) is not None and not cutoffs.missed(r, now)]
    return {"items": _appointment_rows(db, actor, hit, zone, holidays, leave)}


# --- Writes --------------------------------------------------------------------------------------


def _write[T](db: Session, row: Any, change: Callable[[], T]) -> T:
    """Run a holiday or leave change: no query flushes it early, and a refused change leaves the
    session as it was, so a refusal changes nothing (the new row is dropped, an existing one is
    read again)."""
    try:
        with db.no_autoflush, db.begin_nested():
            return change()
    except AppError:
        if row.id is not None and row in db:
            db.expire(row)
        raise


# --- Holidays (PRD req. 2) ------------------------------------------------------------------------


def _holiday_exists() -> Conflict:
    return Conflict("This branch already has a holiday on this date.", code="holiday_exists")


def _check_free_date(db: Session, row: Holiday) -> None:
    query = select(Holiday.id).where(
        Holiday.branch_id == row.branch_id,
        Holiday.holiday_date == row.holiday_date,
        Holiday.is_active.is_(True),
    )
    if row.id is not None:
        query = query.where(Holiday.id != row.id)
    if db.scalar(query) is not None:
        raise _holiday_exists()


def _holiday_for(db: Session, actor: Actor, holiday_id: int) -> Holiday:
    row = db.scalar(scoped(select(Holiday), Holiday, actor).where(Holiday.id == holiday_id))
    if row is None:
        raise NotFound("Record not found.")
    return row


def list_holidays(
    db: Session, actor: Actor, day_from: date | None = None, day_to: date | None = None
) -> dict[str, Any]:
    branch = diary_branch(db, actor)
    query = scoped(select(Holiday), Holiday, actor, branch_id=branch.id)
    if day_from is not None:
        query = query.where(Holiday.holiday_date >= day_from)
    if day_to is not None:
        query = query.where(Holiday.holiday_date <= day_to)
    rows = db.scalars(query.order_by(Holiday.holiday_date, Holiday.id)).all()
    return {"items": [_holiday_out(r) for r in rows]}


def _holiday_name(value: str | None) -> str:
    name = (value or "").strip()
    if not name:
        raise _required("name", "Name")
    return name


def _holiday_saved(
    db: Session, actor: Actor, row: Holiday, values: dict[str, Any] | None = None
) -> dict[str, Any]:
    def change() -> None:
        for field, value in (values or {}).items():
            setattr(row, field, value)
        db.add(row)
        _lock_holiday_date(db, actor.organisation_id, row.branch_id, row.holiday_date, shared=False)
        if row.is_active:
            _check_free_date(db, row)
        _flush(db, _holiday_exists())

    _write(db, row, change)
    return {"holiday": _holiday_out(row), "clashes": _holiday_clashes(db, actor, row)}


def add_holiday(db: Session, actor: Actor, body: HolidayIn) -> dict[str, Any]:
    branch = diary_branch(db, actor)
    if body.holiday_date is None:
        raise _required("holiday_date", "Date")
    row = Holiday(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        holiday_date=body.holiday_date,
        name=_holiday_name(body.name),
        is_active=True,
    )
    return _holiday_saved(db, actor, row)


def edit_holiday(db: Session, actor: Actor, holiday_id: int, body: HolidayEditIn) -> dict[str, Any]:
    row = _holiday_for(db, actor, holiday_id)
    check_version(row, body.version)
    given = body.model_fields_set
    if "holiday_date" in given and body.holiday_date is None:
        raise _required("holiday_date", "Date")
    values: dict[str, Any] = {}
    if body.holiday_date is not None:
        values["holiday_date"] = body.holiday_date
    if "name" in given:
        values["name"] = _holiday_name(body.name)
    return _holiday_saved(db, actor, row, values)


def set_holiday_active(
    db: Session, actor: Actor, holiday_id: int, version: int | None, *, active: bool
) -> dict[str, Any]:
    row = _holiday_for(db, actor, holiday_id)
    check_version(row, version)
    return _holiday_saved(db, actor, row, {"is_active": active})


# --- Doctors' leave (PRD req. 3) ------------------------------------------------------------------


def _leave_for(db: Session, actor: Actor, leave_id: int) -> DoctorLeave:
    visible = visible_doctor_ids(db, actor)
    row = db.scalar(
        scoped(select(DoctorLeave), DoctorLeave, actor).where(
            DoctorLeave.id == leave_id, _doctor_filter(DoctorLeave.doctor_id, visible)
        )
    )
    if row is None:
        raise NotFound("Record not found.")
    return row


def list_leave(
    db: Session,
    actor: Actor,
    day_from: date | None = None,
    day_to: date | None = None,
    doctor_id: int | None = None,
) -> dict[str, Any]:
    branch = diary_branch(db, actor)
    query = scoped(select(DoctorLeave), DoctorLeave, actor, branch_id=branch.id).where(
        _doctor_filter(DoctorLeave.doctor_id, visible_doctor_ids(db, actor))
    )
    if doctor_id is not None:
        query = query.where(DoctorLeave.doctor_id == doctor_id)
    if day_from is not None:
        query = query.where(DoctorLeave.date_to >= day_from)
    if day_to is not None:
        query = query.where(DoctorLeave.date_from <= day_to)
    rows = db.scalars(
        query.order_by(DoctorLeave.date_from, DoctorLeave.from_time.nulls_first(), DoctorLeave.id)
    ).all()
    names = _names(db, Doctor, (r.doctor_id for r in rows))
    return {"items": [_leave_out(r, names) for r in rows]}


def _check_leave_values(row: DoctorLeave) -> None:
    """Dates in order; part-day leave has both times, the first before the second, on one date."""
    if row.date_to < row.date_from:
        raise _invalid("The last day cannot be before the first day.", "invalid_dates", "date_to")
    if (row.from_time is None) != (row.to_time is None):
        field = "to_time" if row.to_time is None else "from_time"
        raise _invalid("Give both times for part-day leave, or neither.", "invalid_times", field)
    if row.from_time is not None and row.to_time is not None:
        if row.from_time >= row.to_time:
            raise _invalid("The end time must be after the start time.", "invalid_times", "to_time")
        if row.date_from != row.date_to:
            raise _invalid("Part-day leave covers one date only.", "invalid_times", "date_to")


def _check_no_overlap(db: Session, row: DoctorLeave) -> None:
    query = select(DoctorLeave).where(
        DoctorLeave.organisation_id == row.organisation_id,
        DoctorLeave.branch_id == row.branch_id,
        DoctorLeave.doctor_id == row.doctor_id,
        DoctorLeave.is_active.is_(True),
        DoctorLeave.date_from <= row.date_to,
        DoctorLeave.date_to >= row.date_from,
    )
    if row.id is not None:
        query = query.where(DoctorLeave.id != row.id)
    others = db.scalars(query)
    mine = _period(row)
    if any(rules.leave_overlaps(mine, _period(other)) for other in others):
        raise _invalid("This doctor already has leave in this period.", "leave_overlap", "date_from")


def _leave_saved(
    db: Session, actor: Actor, row: DoctorLeave, values: dict[str, Any] | None = None
) -> dict[str, Any]:
    def change() -> None:
        for field, value in (values or {}).items():
            setattr(row, field, value)
        _check_leave_values(row)
        db.add(row)
        if row.is_active:
            # One key per doctor and branch, held alone: two overlapping leaves saved at once cannot
            # both pass the check, and a booking in progress for this doctor at this branch (which
            # shares the key) is finished first and listed in the clashes (T1 review F2). One lock
            # whatever the leave's length (review #57 F1).
            _lock_doctor_leave(db, row.organisation_id, row.doctor_id, row.branch_id, shared=False)
            _check_no_overlap(db, row)
        _flush(db, _invalid("A value is not valid for this record.", "invalid_value", None))

    _write(db, row, change)
    names = _names(db, Doctor, [row.doctor_id])
    return {"leave": _leave_out(row, names), "clashes": _leave_clashes(db, actor, row)}


def add_leave(db: Session, actor: Actor, body: LeaveIn) -> dict[str, Any]:
    branch = diary_branch(db, actor)
    if body.doctor_id is None:
        raise _required("doctor_id", "Doctor")
    if body.date_from is None:
        raise _required("date_from", "From date")
    row = DoctorLeave(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        doctor_id=body.doctor_id,
        date_from=body.date_from,
        date_to=body.date_to or body.date_from,
        from_time=body.from_time,
        to_time=body.to_time,
        reason=(body.reason or "").strip() or None,
        is_active=True,
    )
    _check_leave_values(row)
    doctor_at(db, actor, branch, body.doctor_id)
    return _leave_saved(db, actor, row)


def edit_leave(db: Session, actor: Actor, leave_id: int, body: LeaveEditIn) -> dict[str, Any]:
    row = _leave_for(db, actor, leave_id)
    check_version(row, body.version)
    given = body.model_fields_set
    values: dict[str, Any] = {}
    if "doctor_id" in given:
        if body.doctor_id is None:
            raise _required("doctor_id", "Doctor")
        if body.doctor_id != row.doctor_id:
            doctor_at(db, actor, diary_branch(db, actor, row.branch_id), body.doctor_id)
        values["doctor_id"] = body.doctor_id
    if "date_from" in given:
        if body.date_from is None:
            raise _required("date_from", "From date")
        values["date_from"] = body.date_from
    if "date_to" in given:
        values["date_to"] = body.date_to or values.get("date_from", row.date_from)
    for field in ("from_time", "to_time"):
        if field in given:
            values[field] = getattr(body, field)
    if "reason" in given:
        values["reason"] = (body.reason or "").strip() or None
    return _leave_saved(db, actor, row, values)


def set_leave_active(
    db: Session, actor: Actor, leave_id: int, version: int | None, *, active: bool
) -> dict[str, Any]:
    row = _leave_for(db, actor, leave_id)
    check_version(row, version)
    return _leave_saved(db, actor, row, {"is_active": active})


# --- Booking, reschedule, cancel and arrival (F-08-T2; PRD #55 req. 5 to 14, 16 to 18, 22, 23) ------
#
# Writes run in the caller's transaction (``run_once`` or the route commits) inside a savepoint, so a
# refusal changes nothing and gives back any number it took (inv#17). Every booking and reschedule
# takes the doctor-day lock before its slot check, so two of them on one doctor's day run one after
# the other; the partial unique index is the backstop (inv#11).

PATIENTS_MANAGE = "patients.manage"
OVERBOOK = "appointments.overbook"
OVERBOOK_SETTING = "appointments.overbooking"
OVERBOOK_CAP_SETTING = "appointments.overbook_max_per_slot"
OVERBOOKED_EVENT = "appointment_overbooked"
CONSULTATION = "consultation"  # the locked appointment type (F-04, inv#19)
PATIENT_ARRIVED = "patient_arrived"
ARRIVED_LINK = "/reception/appointments?tab=arrived"
SLOT_TAKEN = "Slot taken"
SWITCH_BRANCH = "Switch to the appointment's branch to mark arrival"
SEEN = (ARRIVED, COMPLETED)  # arrived appointments, also once F-09 completes them


@dataclass(frozen=True)
class _Booked:
    """The slot a booking or reschedule takes, worked out under the doctor-day lock."""

    day: date
    starts_at: datetime
    ends_at: datetime
    overbooked: bool
    holder_ids: list[int]


def _slot_taken(can_overbook: bool) -> Conflict:
    return Conflict(SLOT_TAKEN, code="slot_taken", details={"can_overbook": can_overbook})


def _appointment_type(db: Session, actor: Actor, type_id: int | None) -> int:
    """An active appointment type of the organisation; by default the locked Consultation."""
    query = select(AppointmentType.id).where(
        AppointmentType.organisation_id == actor.organisation_id, AppointmentType.is_active.is_(True)
    )
    if type_id is None:
        found = db.scalar(query.where(AppointmentType.system_code == CONSULTATION))
        if found is None:
            raise _required("appointment_type_id", "Appointment type")
        return int(found)
    if db.scalar(query.where(AppointmentType.id == type_id)) is None:
        raise _invalid("Choose an appointment type from the list.", "invalid_value", "appointment_type_id")
    return type_id


def _source(value: str | None) -> str:
    source = (value or "").strip()
    if not source:
        raise _required("source", "Source")
    if source not in SOURCES:
        raise _invalid("Choose a source from the list.", "invalid_value", "source")
    return source


def _take_slot(
    db: Session,
    actor: Actor,
    branch: Branch,
    doctor: Doctor,
    day: date | None,
    start: time | None,
    *,
    overbook: bool,
    exclude_id: int | None = None,
) -> _Booked:
    """Booking checks 6 (tech spec #55): under the doctor-day lock, the time must start a slot of the
    doctor's timing, not be past, not be blocked, and not be taken unless the actor may overbook it
    and the slot holds fewer than ``1 + cap`` active appointments."""
    if day is None:
        raise _required("date", "Date")
    if start is None:
        raise _required("start_time", "Time")
    org = actor.organisation_id
    zone = branch_zone(db, org, branch.id)
    _lock_doctor_day(db, org, doctor.id, day)
    _lock_holiday_date(db, org, branch.id, day, shared=True)
    _lock_doctor_leave(db, org, doctor.id, branch.id, shared=True)
    timings = _timings(db, actor, branch.id, [doctor.id])[doctor.id]
    offered = rules.slots_for(timings, day, _slot_minutes(db, org), doctor_minutes=doctor.slot_minutes)
    slot = next((s for s in offered if s.start == start), None)
    if slot is None:
        raise _invalid("This time is not a slot of the doctor's timing.", "not_a_slot", "start_time")
    if rules.is_past(day, slot, zone, _now()):
        raise _invalid("This time has already passed.", "time_past", "start_time")
    leave = [_period(r) for r in _leave_rows(db, actor, branch.id, day, day, {doctor.id})]
    block = rules.blocked_by(
        doctor.id, day, slot.start, slot.end, _holidays(db, actor, branch.id, day, day), leave
    )
    if block is not None:
        raise AppError(
            "This time is blocked by a clinic holiday or the doctor's leave.",
            code="slot_blocked",
            status_code=422,
            field="start_time",
            details={"kind": block.kind, "id": block.id},
        )
    begins = rules.moment(day, slot.start, zone)
    ends = rules.slot_end(day, slot, zone)
    # Any Scheduled or Arrived appointment of the doctor overlapping the slot holds it, whatever the
    # branch (one doctor cannot be in two places), also one that started in an earlier slot.
    query = select(Appointment).where(
        Appointment.organisation_id == org,
        Appointment.doctor_id == doctor.id,
        Appointment.status.in_(HOLDING),
        Appointment.is_active.is_(True),
        Appointment.starts_at < ends,
        Appointment.ends_at > begins,
    )
    if exclude_id is not None:
        query = query.where(Appointment.id != exclude_id)
    holders = db.scalars(query.order_by(Appointment.id)).all()
    if not holders:
        return _Booked(day, begins, ends, False, [])
    allowed = bool(get_setting(OVERBOOK_SETTING, organisation_id=org, db=db)) and actor.can(OVERBOOK)
    cap = int(get_setting(OVERBOOK_CAP_SETTING, organisation_id=org, db=db))
    # The extra patients are the active appointments in the slot less the one it is booked for,
    # whatever their flags: once the base booking is cancelled the slot holds one patient fewer and
    # the cap is counted again from it (Verify R3). Counted under the doctor-day lock taken above.
    extra = len(holders) - 1
    if not (overbook and allowed):
        raise _slot_taken(allowed and extra < cap)
    if extra >= cap:
        raise Conflict(
            "No more patients can be added to this slot", code="overbook_limit", details={"limit": cap}
        )
    return _Booked(day, begins, ends, True, [h.id for h in holders])


def _event(db: Session, actor: Actor, row: Appointment, kind: str, **values: Any) -> None:
    db.add(
        AppointmentStatusEvent(
            organisation_id=row.organisation_id,
            branch_id=row.branch_id,
            appointment_id=row.id,
            kind=kind,
            at=_now(),
            user_id=actor.user_id,
            **values,
        )
    )
    db.flush()


def _overbooked_event(db: Session, actor: Actor, row: Appointment, taken: _Booked) -> None:
    """The dedicated audit event of an overbooking: ids and times only, never a name (inv#6, inv#21)."""
    record_event(
        db,
        OVERBOOKED_EVENT,
        organisation_id=row.organisation_id,
        user_id=actor.user_id,
        branch_id=row.branch_id,
        table_name="appointment",
        record_id=row.id,
        ip_address=actor.ip_address,
        after={
            "appointment_id": row.id,
            "doctor_id": row.doctor_id,
            "starts_at": row.starts_at.isoformat(),
            "holder_ids": taken.holder_ids,
        },
    )


def _out(db: Session, actor: Actor, row: Appointment) -> dict[str, Any]:
    zone = branch_zone(db, actor.organisation_id, row.branch_id)
    out = _appointment_rows(db, actor, [row], zone)[0]
    out.update(
        {
            "visit_id": row.visit_id,
            "arrived_at": row.arrived_at,
            "missed_at": row.missed_at,
            "journey_id": row.journey_id,
        }
    )
    return out


def _new_patient_values(
    db: Session, actor: Actor, branch: Branch, fields: PatientFields
) -> tuple[dict[str, Any], date]:
    """F-06's own checks of a new patient's fields; a refused field is named under ``new_patient``."""
    if not actor.can(PATIENTS_MANAGE):
        raise Forbidden("You do not have permission to register a patient.")
    try:
        return patients.prepare_patient(db, actor, branch, fields.model_dump(exclude={"confirm_new"}))
    except AppError as exc:
        if exc.field:
            exc.field = f"new_patient.{exc.field}"
        raise


def _locked_patient(db: Session, actor: Actor, patient_id: int) -> Patient:
    """An existing patient the actor may see, read afresh and locked for this transaction (404
    otherwise), so a close as duplicate or a deactivation racing the booking is seen before the
    appointment is saved (inv#22; Verify R1). Taken before the doctor-day lock, as ``open_visit``
    takes it before a visit: patient, then doctor-day, keeps the lock order acyclic."""
    patient = db.scalar(
        patients.clinic_patients(actor)
        .where(Patient.id == patient_id)
        .with_for_update(of=Patient)
        .execution_options(populate_existing=True)
    )
    if patient is None:
        raise NotFound("Record not found.")
    return patient


def book(db: Session, actor: Actor, body: AppointmentIn) -> dict[str, Any]:
    """Book an existing or a new patient into a slot (with ``arrive``: and mark arrival); 201
    ``{appointment, visit, slip, patient}``. The patient and the appointment are saved together or
    not at all, so a refused booking takes no patient number (PRD req. 5, 17; inv#17)."""
    branch = diary_branch(db, actor, body.branch_id)
    if body.patient_id is not None and body.new_patient is not None:
        raise _invalid(
            "Choose an existing patient or enter a new one, not both.", "invalid_value", "new_patient"
        )
    patient_id = body.patient_id
    rebooked: Appointment | None = None
    if body.rebooked_from_id is not None:
        rebooked, patient_id = _rebook_from(db, actor, body.rebooked_from_id, body)
    patient: Patient | None = None
    prepared: tuple[dict[str, Any], date] | None = None
    if body.new_patient is not None:
        prepared = _new_patient_values(db, actor, branch, body.new_patient)
    elif patient_id is not None:
        patient = _locked_patient(db, actor, patient_id)
        patients.check_open(patient)
    else:
        raise _required("patient_id", "Patient")
    if body.doctor_id is None:
        raise _required("doctor_id", "Doctor")
    doctor = doctor_at(db, actor, branch, body.doctor_id)
    type_id = _appointment_type(db, actor, body.appointment_type_id)
    source = _source(body.source)
    if body.arrive:
        if body.date is not None and body.date != branch_today(db, actor.organisation_id, branch.id):
            raise _invalid("Book and arrive is for today only.", "arrive_today_only", "date")
        if branch.id != actor.active_branch_id:
            raise Conflict(SWITCH_BRANCH, code="switch_branch")
    # F-10 (AC-APT-03): after the type and the patient lock, before the slot; the journey row is held
    # FOR SHARE until commit (lock order appointment, patient, journey, doctor-day, holiday, leave).
    # A new patient has no journey yet, so a refusal here takes no patient number.
    journey_id = check_link(
        db, actor, patient_id=patient.id if patient is not None else None, branch_id=branch.id,
        type_id=type_id, journey_id=body.journey_id,
    )  # fmt: skip
    with db.begin_nested():
        taken = _take_slot(db, actor, branch, doctor, body.date, body.start_time, overbook=body.overbook)
        if prepared is not None and body.new_patient is not None:
            values, today = prepared
            patient = patients.insert_patient(
                db, actor, branch, values, today, confirm_new=body.new_patient.confirm_new
            )
        assert patient is not None
        row = Appointment(
            organisation_id=actor.organisation_id,
            branch_id=branch.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            appointment_type_id=type_id,
            local_date=taken.day,
            starts_at=taken.starts_at,
            ends_at=taken.ends_at,
            status=SCHEDULED,
            source=source,
            note=(body.note or "").strip() or None,
            overbooked=taken.overbooked,
            journey_id=journey_id,
            rebooked_from_id=rebooked.id if rebooked is not None else None,
        )
        if rebooked is not None:
            _store_if_pending(db, rebooked)
        db.add(row)
        _flush(db, _slot_taken(False))
        if rebooked is not None:  # F-16: a follow-up booked for the missed appointment moves to this one
            follow_up_hooks.on_rebooked(db, actor, rebooked, row)
        _event(
            db,
            actor,
            row,
            "booked",
            to_starts_at=row.starts_at,
            to_doctor_id=doctor.id,
            overbooked=taken.overbooked,
        )
        if taken.overbooked:
            _overbooked_event(db, actor, row, taken)
        result: dict[str, Any] = {"visit": None, "slip": None, "patient": None}
        if prepared is not None:
            result["patient"] = {
                "id": patient.id,
                "patient_number": patient.patient_number,
                "full_name": patient.full_name,
            }
        if body.arrive:
            arrival = _arrive_row(db, actor, row)
            result.update(visit=arrival["visit"], slip=arrival["slip"])
    result["appointment"] = _out(db, actor, row)
    return result


# --- The missed list, Close and Rebook (F-08-T3; PRD req. 6, 15; decision 11) ---------------------


def _not_in_missed_list(row: Appointment, **details: Any) -> Conflict:
    return Conflict(
        "This appointment is not in the missed list.",
        code="appointment_not_missed",
        details={"status": row.status, **details},
    )


def _closed_or_rebooked(db: Session, row: Appointment) -> dict[str, bool]:
    closed = db.scalar(
        select(AppointmentStatusEvent.id).where(
            AppointmentStatusEvent.appointment_id == row.id, AppointmentStatusEvent.kind == "missed_closed"
        )
    )
    rebooked = db.scalar(select(Appointment.id).where(Appointment.rebooked_from_id == row.id).limit(1))
    return {"closed": closed is not None, "rebooked": rebooked is not None}


def _check_in_missed_list(db: Session, row: Appointment) -> None:
    """The appointment is Missed (stored, or on read) and neither closed nor rebooked yet."""
    if row.status != MISSED and not Cutoffs(db, row.organisation_id).missed(row, _now()):
        raise _not_in_missed_list(row)
    left = _closed_or_rebooked(db, row)
    if any(left.values()):
        raise _not_in_missed_list(row, **left)


def _store_if_pending(db: Session, row: Appointment) -> None:
    """A Scheduled appointment missed only on read is stored as Missed first, by the job's own code,
    so the ``missed`` event comes before the Close or the Rebook."""
    if row.status == SCHEDULED:
        cutoffs, now = Cutoffs(db, row.organisation_id), _now()
        store_missed(db, row, cutoffs.cutoff(row), now)


def _rebook_from(db: Session, actor: Actor, missed_id: int, body: AppointmentIn) -> tuple[Appointment, int]:
    """The missed appointment a booking rebooks (locked, so it is rebooked once) and its patient."""
    row = _locked(db, actor, missed_id)
    _check_in_missed_list(db, row)
    if body.new_patient is not None:
        raise _invalid("A rebooking is for the missed appointment's patient.", "invalid_value", "new_patient")
    if body.patient_id is not None and body.patient_id != row.patient_id:
        raise _invalid("A rebooking is for the missed appointment's patient.", "invalid_value", "patient_id")
    return row, row.patient_id


def missed_list(
    db: Session, actor: Actor, day_from: date | None = None, day_to: date | None = None
) -> dict[str, Any]:
    """The active branch's appointments that are Missed (stored, or on read with ``missed_pending``)
    in the date range, unless closed or rebooked; by default the last 7 days, at most 31."""
    branch = diary_branch(db, actor)
    zone = branch_zone(db, actor.organisation_id, branch.id)
    now = _now()
    day_to = day_to or now.astimezone(ZoneInfo(zone)).date()
    day_from = day_from or day_to - timedelta(days=MISSED_DAYS_DEFAULT - 1)
    if day_from > day_to:
        raise _invalid("The first day cannot be after the last day.", "invalid_dates", "from")
    if (day_to - day_from).days + 1 > MISSED_DAYS_MAX:
        raise _invalid(f"Choose at most {MISSED_DAYS_MAX} days.", "range_too_long", "to")
    later = aliased(Appointment)
    closed = exists().where(
        AppointmentStatusEvent.appointment_id == Appointment.id,
        AppointmentStatusEvent.kind == "missed_closed",
    )
    rebooked = exists().where(later.rebooked_from_id == Appointment.id)
    rows = db.scalars(
        scoped(select(Appointment), Appointment, actor, branch_id=branch.id)
        .where(
            Appointment.local_date >= day_from,
            Appointment.local_date <= day_to,
            Appointment.is_active.is_(True),
            Appointment.status.in_((MISSED, SCHEDULED)),
            Appointment.starts_at <= now,
            _doctor_filter(Appointment.doctor_id, visible_doctor_ids(db, actor)),
            ~closed,
            ~rebooked,
        )
        .order_by(Appointment.starts_at, Appointment.id)
    ).all()
    cutoffs = Cutoffs(db, actor.organisation_id)
    keep = [r for r in rows if r.status == MISSED or cutoffs.missed(r, now)]
    return {
        "from": day_from,
        "to": day_to,
        "branch_id": branch.id,
        "items": _appointment_rows(db, actor, keep, zone),
    }


def close_missed(db: Session, actor: Actor, appointment_id: int, body: CloseMissedIn) -> dict[str, Any]:
    """Close a missed appointment without rebooking ("No rebooking", decision 11): a required reason,
    a ``missed_closed`` event, and the row leaves the missed list. The status stays Missed: a missed
    appointment is never cancelled (PRD req. 6)."""
    row = _locked(db, actor, appointment_id)
    reason = (body.reason or "").strip()
    if not reason:
        raise _required("reason", "Reason")
    if body.version is not None:
        check_version(row, body.version)
    _check_in_missed_list(db, row)
    with db.begin_nested():
        _store_if_pending(db, row)
        _event(db, actor, row, "missed_closed", reason=reason)
        follow_up_hooks.on_missed_closed(db, actor, row)  # F-16: its follow-up goes back on the list
    return {"appointment": _out(db, actor, row)}


def _locked(db: Session, actor: Actor, appointment_id: int) -> Appointment:
    """An appointment the actor may see (organisation, branch, doctor), read afresh and locked."""
    row = db.scalar(
        scoped(select(Appointment), Appointment, actor)
        .where(
            Appointment.id == appointment_id,
            Appointment.is_active.is_(True),
            _doctor_filter(Appointment.doctor_id, visible_doctor_ids(db, actor)),
        )
        .with_for_update(of=Appointment)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("Record not found.")
    return row


def _scheduled_only(row: Appointment) -> None:
    if not rules.can_move(row.status, CANCELLED):  # only Scheduled moves (rules.MOVES)
        raise Conflict(
            f"This appointment is {row.status} and cannot be changed.",
            code="appointment_not_scheduled",
            details={"status": row.status},
        )


def _not_missed(db: Session, row: Appointment) -> None:
    """A Scheduled appointment past its cut-off is Missed on read: it is not arrived, moved or
    cancelled, but rebooked (PRD req. 6, 15)."""
    if Cutoffs(db, row.organisation_id).missed(row, _now()):
        raise Conflict(
            "This appointment was missed. Rebook it from the missed list.", code="appointment_missed"
        )


def reschedule(db: Session, actor: Actor, appointment_id: int, body: RescheduleIn) -> dict[str, Any]:
    """Move a Scheduled appointment to another free slot of the same or another doctor at its branch;
    the earlier time and doctor stay in a ``rescheduled`` event (PRD req. 8)."""
    row = _locked(db, actor, appointment_id)
    check_version(row, body.version)
    _scheduled_only(row)
    _not_missed(db, row)
    branch = diary_branch(db, actor, row.branch_id)
    doctor = doctor_at(db, actor, branch, body.doctor_id or row.doctor_id)
    # F-10 (PRD #62 req. 12): a linked appointment keeps its link (still Active when its type needs
    # one); an unlinked one of a needs-journey type is linked with the move. Before the slot lock.
    journey_id = check_link(
        db, actor, patient_id=row.patient_id, branch_id=row.branch_id, type_id=row.appointment_type_id,
        journey_id=body.journey_id, current_journey_id=row.journey_id,
    )  # fmt: skip
    with db.begin_nested():
        taken = _take_slot(
            db, actor, branch, doctor, body.date, body.start_time, overbook=body.overbook, exclude_id=row.id
        )
        row.journey_id = journey_id
        old_start, old_doctor = row.starts_at, row.doctor_id
        row.local_date, row.starts_at, row.ends_at = taken.day, taken.starts_at, taken.ends_at
        row.doctor_id, row.overbooked = doctor.id, taken.overbooked
        _flush(db, _slot_taken(False))
        _event(
            db, actor, row, "rescheduled",
            from_starts_at=old_start, to_starts_at=row.starts_at, from_doctor_id=old_doctor,
            to_doctor_id=doctor.id, overbooked=taken.overbooked, reason=(body.reason or "").strip() or None,
        )  # fmt: skip
        if taken.overbooked:
            _overbooked_event(db, actor, row, taken)
    return {"appointment": _out(db, actor, row)}


def cancel(db: Session, actor: Actor, appointment_id: int, body: CancelIn) -> dict[str, Any]:
    """Cancel a Scheduled appointment with a reason; it stays readable and frees its slot (req. 9)."""
    row = _locked(db, actor, appointment_id)
    reason = (body.reason or "").strip()
    if not reason:
        raise _required("reason", "Reason")
    check_version(row, body.version)
    _scheduled_only(row)
    _not_missed(db, row)
    with db.begin_nested():
        row.status = CANCELLED
        db.flush()
        _event(db, actor, row, "cancelled", reason=reason)
        follow_up_hooks.on_cancelled(db, actor, row)  # F-16: its follow-up goes back on the list
    return {"appointment": _out(db, actor, row)}


def _visit_and_slip(db: Session, actor: Actor, row: Appointment) -> dict[str, Any]:
    visit = db.get(Visit, row.visit_id)
    assert visit is not None
    return {"visit": patients.visit_out(visit), "slip": patients.slip(db, actor, visit.id)}


def _notify_doctor(db: Session, row: Appointment, visit: dict[str, Any]) -> None:
    """``patient_arrived`` to the active users linked to the doctor, titled with the OP number, never
    the name (inv#21). With no linked user nobody is told."""
    users = list(
        db.scalars(
            select(AppUser.id).where(
                AppUser.organisation_id == row.organisation_id,
                AppUser.doctor_id == row.doctor_id,
                AppUser.is_active.is_(True),
                AppUser.is_blocked.is_(False),
            )
        )
    )
    if not users:
        return
    notify(
        db,
        organisation_id=row.organisation_id,
        branch_id=row.branch_id,
        kind=PATIENT_ARRIVED,
        title=f"Patient arrived: OP {visit['visit_number']}",
        user_ids=users,
        record_table="visit",
        record_id=visit["id"],
        link=ARRIVED_LINK,
    )


def _arrive_row(db: Session, actor: Actor, row: Appointment) -> dict[str, Any]:
    """Mark a Scheduled appointment arrived: F-06's ``open_visit`` opens the visit (OP number,
    charges from ``charges_due``, slip) in this transaction; any refusal of it changes nothing."""
    if row.local_date != branch_today(db, actor.organisation_id, row.branch_id):
        raise _invalid("An appointment is marked arrived on its own date only.", "arrive_today_only", None)
    if row.branch_id != actor.active_branch_id:
        raise Conflict(SWITCH_BRANCH, code="switch_branch")
    opened = patients.open_visit(
        db,
        actor,
        row.patient_id,
        VisitIn(doctor_id=row.doctor_id, appointment_type_id=row.appointment_type_id),
    )
    visit = opened["visit"]
    row.status, row.arrived_at, row.visit_id = ARRIVED, _now(), visit["id"]
    db.flush()
    _event(db, actor, row, "arrived", visit_id=visit["id"])
    # F-10 (PRD #62 req. 22): a linked appointment of a counting type records an attended session on
    # its journey, in this transaction; it never refuses the arrival.
    journey_sessions.on_arrival(db, actor, row)
    follow_up_hooks.on_arrived(db, actor, row)  # F-16: its follow-up is Done (the row is locked last)
    _notify_doctor(db, row, visit)
    return {"visit": visit, "slip": opened["slip"]}


def arrival(db: Session, actor: Actor, appointment_id: int, body: ArriveIn) -> tuple[dict[str, Any], bool]:
    """Mark arrival (PRD req. 12): ``({appointment, visit, slip}, opened)``. The row is locked and read
    afresh, so of two clicks one opens the visit and the other, waiting for it, finds the appointment
    arrived and answers its stored visit with ``opened`` false (inv#11; Verify R2)."""
    row = _locked(db, actor, appointment_id)
    if row.status in SEEN and row.visit_id is not None:
        return {"appointment": _out(db, actor, row), **_visit_and_slip(db, actor, row)}, False
    if body.version is not None:
        check_version(row, body.version)
    _scheduled_only(row)
    _not_missed(db, row)
    with db.begin_nested():
        arrived = _arrive_row(db, actor, row)
    return {"appointment": _out(db, actor, row), **arrived}, True


def arrived_today(db: Session, actor: Actor, doctor_id: int | None = None) -> dict[str, Any]:
    """The appointments marked arrived today at the active branch, per doctor, oldest first (req. 14)."""
    branch = diary_branch(db, actor)
    zone = branch_zone(db, actor.organisation_id, branch.id)
    day = _now().astimezone(ZoneInfo(zone)).date()
    query = scoped(select(Appointment), Appointment, actor, branch_id=branch.id).where(
        Appointment.local_date == day,
        Appointment.status.in_(SEEN),
        Appointment.visit_id.isnot(None),
        Appointment.is_active.is_(True),
        _doctor_filter(Appointment.doctor_id, visible_doctor_ids(db, actor)),
    )
    if doctor_id is not None:
        doctor_at(db, actor, branch, doctor_id)
        query = query.where(Appointment.doctor_id == doctor_id)
    rows = list(db.scalars(query.order_by(Appointment.arrived_at, Appointment.id)))
    numbers = dict(
        db.execute(select(Visit.id, Visit.visit_number).where(Visit.id.in_({r.visit_id for r in rows}))).all()
    )
    items = []
    for row, out in zip(rows, _appointment_rows(db, actor, rows, zone), strict=True):
        arrived = row.arrived_at.astimezone(ZoneInfo(zone)) if row.arrived_at else None
        out.update(
            {
                "appointment_id": row.id,
                "visit_id": row.visit_id,
                "visit_number": numbers.get(row.visit_id or 0),
                "arrived_at": row.arrived_at,
                "arrival_time": arrived.strftime("%H:%M") if arrived else None,
            }
        )
        items.append(out)
    items.sort(key=lambda i: ((i["doctor"] or "").lower(), i["doctor_id"]))
    return {"date": day, "branch_id": branch.id, "items": items}


def appointment_details(db: Session, actor: Actor, appointment_id: int) -> dict[str, Any]:
    """An appointment with its events, newest first (PRD req. 7)."""
    row = db.scalar(
        scoped(select(Appointment), Appointment, actor).where(
            Appointment.id == appointment_id,
            Appointment.is_active.is_(True),
            _doctor_filter(Appointment.doctor_id, visible_doctor_ids(db, actor)),
        )
    )
    if row is None:
        raise NotFound("Record not found.")
    zone = branch_zone(db, actor.organisation_id, row.branch_id)
    events = db.scalars(
        select(AppointmentStatusEvent)
        .where(AppointmentStatusEvent.appointment_id == row.id)
        .order_by(AppointmentStatusEvent.at.desc(), AppointmentStatusEvent.id.desc())
    ).all()
    users = dict(
        db.execute(
            select(AppUser.id, AppUser.full_name).where(
                AppUser.id.in_({e.user_id for e in events if e.user_id})
            )
        ).all()
    )
    doctors = _names(db, Doctor, [i for e in events for i in (e.from_doctor_id, e.to_doctor_id)])

    def local(at: datetime | None) -> tuple[date | None, str | None]:
        if at is None:
            return None, None
        moment = at.astimezone(ZoneInfo(zone))
        return moment.date(), moment.strftime("%H:%M")

    out = []
    for e in events:
        from_date, from_start = local(e.from_starts_at)
        to_date, to_start = local(e.to_starts_at)
        out.append(
            {
                "id": e.id,
                "kind": e.kind,
                "at": e.at,
                "user_id": e.user_id,
                "user": users.get(e.user_id) if e.user_id else None,
                "from_date": from_date,
                "from_start": from_start,
                "to_date": to_date,
                "to_start": to_start,
                "from_doctor": doctors.get(e.from_doctor_id) if e.from_doctor_id else None,
                "to_doctor": doctors.get(e.to_doctor_id) if e.to_doctor_id else None,
                "overbooked": e.overbooked,
                "visit_id": e.visit_id,
                "reason": e.reason,
                "cutoff_at": e.cutoff_at,
            }
        )
    return {"appointment": _out(db, actor, row), "events": out}
