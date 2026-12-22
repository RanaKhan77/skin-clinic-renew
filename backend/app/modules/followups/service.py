"""Follow-ups service (F-16; decision 7910169204 on #106, scope 1 to 4; REQ-FUP-001 to 006, 008, 009;
AC-FUP-01 to 03; BR-FUP-037; D-15, D-31).

- Every read and write is scoped to the organisation and the actor's branches (inv#2); the lists are
  the active branch's, a clinic (F-08's ``diary_branch``). A record of another organisation or branch
  answers 404. A closed or merged (closed as a duplicate) or inactive patient's follow-ups are not
  listed. Patient fields appear only for an actor holding ``patients.view``.
- Due and Overdue are worked out when read (``rules``) from ``list_due_on``, the settings
  ``followups.lead_days`` and ``followups.overdue_grace_days`` and the branch's calendar. Only listed
  follow-ups (``state`` set: a submitted consultation's, or one added by hand) appear.
- The Missed tab is F-08's missed list (``appointments.service.missed_list``); the Sessions tab is the
  Active journeys at the branch with a session plan not finished (completed and attended sessions below
  the plan) and no coming appointment of a type that counts as a session.
- Add by hand: the patient locked and read afresh (404, 409 ``patient_closed``, ``patient_inactive``),
  then the journey ``FOR SHARE`` (F-10's visibility; Active, the patient's, at the branch), then the
  insert: the lock order patient, journey, row of every follow-up write. Writes run in the caller's
  transaction inside a savepoint, so a refusal changes nothing.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Select, exists, false, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.access.models import AppUser
from app.modules.appointments import rules as appointment_rules
from app.modules.appointments import service as appointments
from app.modules.appointments.models import MISSED, SCHEDULED, Appointment, AppointmentStatusEvent
from app.modules.appointments.schemas import AppointmentIn
from app.modules.consultations.models import Consultation, FollowUp
from app.modules.followups import hooks, rules
from app.modules.followups.models import FollowUpCall
from app.modules.followups.schemas import AddIn, BookIn, CallIn, ReasonIn
from app.modules.followups.statuses import BOOKED, CLOSED, MANUAL, OPEN
from app.modules.journeys import access as journeys_access
from app.modules.journeys import link as journey_link
from app.modules.journeys import rules as journey_rules
from app.modules.journeys.models import JourneySession, TreatmentJourney
from app.modules.journeys.reads import labels as journey_labels
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import AppointmentType, CallOutcome
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.patients.service import branch_today, branch_zone
from app.modules.settings.service import get_setting

TABS = ("due", "overdue", "missed", "sessions", "closed")
APPOINTMENTS_VIEW = "appointments.view"
ORDERS = ("due", "next_call")
LEAD_SETTING = "followups.lead_days"
GRACE_SETTING = "followups.overdue_grace_days"
PATIENTS_VIEW = "patients.view"
APPOINTMENTS_MANAGE = "appointments.manage"
FIELD_JOURNEY = "journey_id"
TAKEN_SESSIONS = (journey_rules.SESSION_COMPLETED, journey_rules.ATTENDED)


# --- Shared parts ---------------------------------------------------------------------------------


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


def _invalid(message: str, field: str | None, code: str = "invalid_value") -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


def _now() -> datetime:
    return datetime.now(UTC)


def settings_of(db: Session, organisation_id: int) -> tuple[int, int]:
    """The organisation's lead time and overdue grace days (D-15, D-31)."""
    return (
        int(get_setting(LEAD_SETTING, organisation_id=organisation_id, db=db)),
        int(get_setting(GRACE_SETTING, organisation_id=organisation_id, db=db)),
    )


class _Days:
    """Each branch's today, read once."""

    def __init__(self, db: Session, organisation_id: int) -> None:
        self.db, self.organisation_id, self._days = db, organisation_id, {}  # type: ignore[var-annotated]

    def __call__(self, branch_id: int) -> date:
        if branch_id not in self._days:
            self._days[branch_id] = branch_today(self.db, self.organisation_id, branch_id)
        found: date = self._days[branch_id]
        return found


def _open_patient() -> list[ColumnElement[bool]]:
    return [Patient.is_active.is_(True), Patient.closed_into_id.is_(None)]


def _search(query: Select[Any], q: str | None) -> Select[Any]:
    text = (q or "").strip()
    if not text:
        return query
    condition, _ = patients.text_condition(text)
    return query.where(condition)


def _page(db: Session, actor: Actor, query: Select[Any], page: int) -> tuple[list[Any], int, int]:
    total = int(db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)
    size = patients.page_size(db, actor)
    rows = list(db.scalars(query.offset((page - 1) * size).limit(size)))
    return rows, total, size


def _names(db: Session, model: Any, column: Any, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return dict(db.execute(select(model.id, column).where(model.id.in_(wanted))).all())


# --- Calls as the screens show them ---------------------------------------------------------------


def call_rows(db: Session, calls: Sequence[FollowUpCall]) -> list[dict[str, Any]]:
    outcomes = _names(db, CallOutcome, CallOutcome.name, (c.outcome_id for c in calls))
    users = _names(db, AppUser, AppUser.full_name, (c.called_by for c in calls))
    return [
        {
            "id": c.id,
            "follow_up_id": c.follow_up_id,
            "appointment_id": c.appointment_id,
            "journey_id": c.journey_id,
            "outcome_id": c.outcome_id,
            "outcome": outcomes.get(c.outcome_id),
            "next_call_on": c.next_call_on,
            "note": c.note,
            "called_at": c.called_at,
            "called_by": c.called_by,
            "by": users.get(c.called_by) if c.called_by else None,
        }
        for c in calls
    ]


def last_calls(db: Session, column: Any, ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """The newest call of each target (a follow-up, an appointment or a journey) by its column."""
    wanted = set(ids)
    if not wanted:
        return {}
    calls = db.scalars(
        select(FollowUpCall)
        .where(column.in_(wanted))
        .order_by(column, FollowUpCall.called_at.desc(), FollowUpCall.id.desc())
    ).all()
    newest: dict[int, FollowUpCall] = {}
    for call in calls:
        newest.setdefault(int(getattr(call, column.key)), call)
    rows = call_rows(db, list(newest.values()))
    return {int(r[column.key]): r for r in rows}


def _next_call(column: Any, outer: Any) -> Any:
    """The next call date of a target's newest call (for ordering by next call date)."""
    return (
        select(FollowUpCall.next_call_on)
        .where(column == outer)
        .order_by(FollowUpCall.called_at.desc(), FollowUpCall.id.desc())
        .limit(1)
        .correlate_except(FollowUpCall)
        .scalar_subquery()
    )


# --- Follow-ups as the screens show them ----------------------------------------------------------


def _patients_of(db: Session, actor: Actor, ids: Iterable[int]) -> dict[int, Patient]:
    wanted = set(ids)
    if not wanted or not actor.can(PATIENTS_VIEW):
        return {}
    return {p.id: p for p in db.scalars(select(Patient).where(Patient.id.in_(wanted)))}


def _from(db: Session, rows: Sequence[FollowUp]) -> dict[int, str | None]:
    """Who each follow-up is from: the consultation's doctor, or the user who added it."""
    doctor_of = dict(
        db.execute(
            select(Consultation.id, Doctor.name)
            .join(Doctor, Doctor.id == Consultation.doctor_id)
            .where(Consultation.id.in_({r.consultation_id for r in rows if r.consultation_id}))
        ).all()
    )
    users = _names(db, AppUser, AppUser.full_name, (r.created_by for r in rows if r.consultation_id is None))
    return {
        r.id: doctor_of.get(r.consultation_id) if r.consultation_id else users.get(r.created_by or 0)
        for r in rows
    }


def _appointments_of(db: Session, actor: Actor, rows: Sequence[FollowUp]) -> dict[int, dict[str, Any]]:
    ids = {r.appointment_id for r in rows if r.appointment_id}
    if not ids:
        return {}
    found = db.scalars(scoped(select(Appointment), Appointment, actor).where(Appointment.id.in_(ids))).all()
    cutoffs, now = appointments.Cutoffs(db, actor.organisation_id), _now()
    out = {}
    for a in found:
        zone = branch_zone(db, actor.organisation_id, a.branch_id)
        out[a.id] = {
            "id": a.id,
            "local_date": a.local_date,
            "start": appointment_rules.local_time(a.starts_at, zone).strftime("%H:%M"),
            "status": cutoffs.status(a, now),
            "doctor_id": a.doctor_id,
        }
    return out


def follow_up_rows(db: Session, actor: Actor, rows: Sequence[FollowUp]) -> list[dict[str, Any]]:
    _, grace = settings_of(db, actor.organisation_id)
    days = _Days(db, actor.organisation_id)
    people = _patients_of(db, actor, (r.patient_id for r in rows))
    labels = journey_labels(db, actor, {r.list_journey_id for r in rows if r.list_journey_id})
    froms = _from(db, rows)
    people_by = _names(
        db, AppUser, AppUser.full_name, (u for r in rows for u in (r.closed_by, r.reopened_by))
    )
    calls = last_calls(db, FollowUpCall.follow_up_id, (r.id for r in rows))
    booked = _appointments_of(db, actor, rows)
    out = []
    for r in rows:
        person = people.get(r.patient_id)
        out.append(
            {
                "id": r.id,
                "version": r.version,
                "branch_id": r.branch_id,
                "source": r.source,
                "consultation_id": r.consultation_id,
                "status": rules.status_on(r.state or OPEN, r.list_due_on, days(r.branch_id), grace),
                "due_on": r.list_due_on,
                "purpose": r.purpose,
                "note": r.note,
                "patient_id": r.patient_id if actor.can(PATIENTS_VIEW) else None,
                "patient_name": person.full_name if person else None,
                "patient_number": person.patient_number if person else None,
                "mobile": person.mobile if person else None,
                "journey_id": r.list_journey_id,
                "journey": (
                    {"id": r.list_journey_id, "label": labels[r.list_journey_id]}
                    if r.list_journey_id in labels
                    else None
                ),
                "from": froms.get(r.id),
                "created_at": r.created_at,
                "last_call": calls.get(r.id),
                "appointment_id": r.appointment_id,
                "appointment": booked.get(r.appointment_id) if r.appointment_id else None,
                "booked_at": r.booked_at,
                "done_at": r.done_at,
                "closed_at": r.closed_at,
                "closed_by": r.closed_by,
                "closed_by_name": people_by.get(r.closed_by) if r.closed_by else None,
                "close_reason": r.close_reason,
                "reopened_at": r.reopened_at,
                "reopened_by": r.reopened_by,
                "reopened_by_name": people_by.get(r.reopened_by) if r.reopened_by else None,
                "reopen_reason": r.reopen_reason,
            }
        )
    return out


def follow_up_out(db: Session, actor: Actor, row: FollowUp) -> dict[str, Any]:
    return follow_up_rows(db, actor, [row])[0]


# --- Options --------------------------------------------------------------------------------------


def active_outcomes(db: Session, actor: Actor) -> list[CallOutcome]:
    """The organisation's active call outcomes in the master's order (F-04: order, then name)."""
    return list(
        db.scalars(
            scoped(select(CallOutcome), CallOutcome, actor)
            .where(CallOutcome.is_active.is_(True))
            .order_by(CallOutcome.sort_order.asc().nulls_last(), func.lower(CallOutcome.name), CallOutcome.id)
        )
    )


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """What the screens need in one read: the active call outcomes, the two settings, and today and
    the journeys switch of the active branch (when it is a clinic the actor holds)."""
    lead, grace = settings_of(db, actor.organisation_id)
    active = actor.active_branch_id
    held = active is not None and actor.can_see_branch(active)
    return {
        "outcomes": [{"id": o.id, "name": o.name} for o in active_outcomes(db, actor)],
        "lead_days": lead,
        "grace_days": grace,
        "today": branch_today(db, actor.organisation_id, active) if held else None,
        "journeys_enabled": journeys_access.enabled(db, actor.organisation_id, active) if held else False,
        "tabs": list(TABS),
    }


# --- The four lists (scope 4) ---------------------------------------------------------------------


def listed(actor: Actor, branch_id: int) -> Select[FollowUp]:
    """The branch's open follow-ups on the lists, of open patients (also counted by the daily job)."""
    return (
        scoped(select(FollowUp), FollowUp, actor, branch_id=branch_id)
        .join(Patient, Patient.id == FollowUp.patient_id)
        .where(FollowUp.state == OPEN, FollowUp.list_due_on.isnot(None), *_open_patient())
    )


def _due(query: Select[Any], today: date, lead: int, grace: int) -> Select[Any]:
    # rules.on_due_list in SQL: due - lead <= today < due + grace + 1.
    return query.where(
        FollowUp.list_due_on <= today + timedelta(days=lead),
        FollowUp.list_due_on >= today - timedelta(days=grace),
    )


def _overdue(query: Select[Any], today: date, grace: int) -> Select[Any]:
    # rules.on_overdue_list in SQL: today >= due + grace + 1.
    return query.where(FollowUp.list_due_on <= today - timedelta(days=grace + 1))


def _count(db: Session, query: Select[Any]) -> int:
    return int(db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0)


def _sessions_query(db: Session, actor: Actor, branch_id: int) -> Select[TreatmentJourney]:
    taken = (
        select(func.count(JourneySession.id))
        .where(
            JourneySession.journey_id == TreatmentJourney.id,
            JourneySession.is_active.is_(True),
            JourneySession.status.in_(TAKEN_SESSIONS),
        )
        .correlate(TreatmentJourney)
        .scalar_subquery()
    )
    coming = exists().where(
        Appointment.journey_id == TreatmentJourney.id,
        Appointment.status == SCHEDULED,
        Appointment.is_active.is_(True),
        Appointment.ends_at > _now(),
        Appointment.appointment_type_id == AppointmentType.id,
        AppointmentType.counts_as_session.is_(True),
    )
    return (
        journeys_access.journeys(db, actor, branch_id=branch_id)
        .join(Patient, Patient.id == TreatmentJourney.patient_id)
        .where(
            TreatmentJourney.status == journey_rules.ACTIVE,
            TreatmentJourney.is_active.is_(True),
            TreatmentJourney.planned_sessions.isnot(None),
            taken < TreatmentJourney.planned_sessions,
            ~coming,
            *_open_patient(),
        )
    )


def _missed(db: Session, actor: Actor, day_from: date | None, day_to: date | None) -> list[dict[str, Any]]:
    """F-08's missed list, with F-08's own visibility: nothing without ``appointments.view`` (review
    N5); ``missed_list`` applies the doctor rule (``appointments.view_all``)."""
    if not actor.can(APPOINTMENTS_VIEW):
        return []
    items: list[dict[str, Any]] = appointments.missed_list(db, actor, day_from, day_to)["items"]
    return items


def _session_rows(db: Session, actor: Actor, rows: Sequence[TreatmentJourney]) -> list[dict[str, Any]]:
    ids = [j.id for j in rows]
    counts: dict[tuple[int, str], int] = {}
    if ids:
        for journey_id, status, n in db.execute(
            select(JourneySession.journey_id, JourneySession.status, func.count())
            .where(JourneySession.journey_id.in_(ids), JourneySession.is_active.is_(True))
            .group_by(JourneySession.journey_id, JourneySession.status)
        ):
            counts[(journey_id, status)] = n
    people = _patients_of(db, actor, (j.patient_id for j in rows))
    labels = journey_labels(db, actor, set(ids))
    doctors = _names(db, Doctor, Doctor.name, (j.doctor_id for j in rows))
    calls = last_calls(db, FollowUpCall.journey_id, ids)
    out = []
    for j in rows:
        person = people.get(j.patient_id)
        completed = counts.get((j.id, journey_rules.SESSION_COMPLETED), 0)
        attended = counts.get((j.id, journey_rules.ATTENDED), 0)
        out.append(
            {
                "id": j.id,
                "version": j.version,
                "journey": {"id": j.id, "label": labels.get(j.id)},
                "patient_id": j.patient_id if actor.can(PATIENTS_VIEW) else None,
                "patient_name": person.full_name if person else None,
                "patient_number": person.patient_number if person else None,
                "mobile": person.mobile if person else None,
                "doctor_id": j.doctor_id,
                "doctor": doctors.get(j.doctor_id),
                "planned": j.planned_sessions,
                "completed": completed,
                "attended": attended,
                "left": rules.sessions_left(j.planned_sessions, completed, attended),
                "start_date": j.start_date,
                "last_call": calls.get(j.id),
            }
        )
    return out


def _missed_rows(db: Session, actor: Actor, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [i["id"] for i in items]
    linked = hooks.linked_follow_ups(db, ids)
    calls = last_calls(db, FollowUpCall.appointment_id, ids)
    people = _patients_of(db, actor, (i["patient_id"] for i in items if i["patient_id"]))
    for item in items:
        person = people.get(item["patient_id"]) if item["patient_id"] else None
        item.update(
            {
                "follow_up_id": linked.get(item["id"]),
                "last_call": calls.get(item["id"]),
                "mobile": person.mobile if person else None,
            }
        )
    return items


def _matches(item: dict[str, Any], q: str | None) -> bool:
    text = (q or "").strip().lower()
    if not text:
        return True
    return any(text in (item.get(k) or "").lower() for k in ("patient_name", "patient_number", "mobile"))


def lists(
    db: Session,
    actor: Actor,
    tab: str = "due",
    *,
    q: str | None = None,
    page: int = 1,
    order: str = "due",
    day_from: date | None = None,
    day_to: date | None = None,
) -> dict[str, Any]:
    """One tab of the active branch's follow-up lists, with the four counts (which ignore the search),
    the total of the tab (with it) and a page. ``order`` ``next_call`` orders by the newest call's next
    call date (empty last); ``from`` and ``to`` are F-08's missed list range."""
    if tab not in TABS:
        raise _invalid("Choose a list: due, overdue, missed, sessions or closed.", "tab")
    if order not in ORDERS:
        raise _invalid("Order by the due date or the next call date.", "order")
    branch = appointments.diary_branch(db, actor)
    lead, grace = settings_of(db, actor.organisation_id)
    today = branch_today(db, actor.organisation_id, branch.id)
    base = listed(actor, branch.id)
    sessions = _sessions_query(db, actor, branch.id)
    missed = _missed(db, actor, day_from, day_to)
    closed = (
        scoped(select(FollowUp), FollowUp, actor, branch_id=branch.id)
        .join(Patient, Patient.id == FollowUp.patient_id)
        .where(FollowUp.state == CLOSED, FollowUp.list_due_on.isnot(None), *_open_patient())
    )
    counts = {
        "due": _count(db, _due(base, today, lead, grace)),
        "overdue": _count(db, _overdue(base, today, grace)),
        "missed": len(missed),
        "sessions": _count(db, sessions),
        "closed": _count(db, closed),
    }
    size = patients.page_size(db, actor)
    items: list[dict[str, Any]]
    if tab in ("due", "overdue"):
        query = _due(base, today, lead, grace) if tab == "due" else _overdue(base, today, grace)
        query = _search(query, q)
        ordering: list[Any] = [FollowUp.list_due_on, FollowUp.id]
        if order == "next_call":
            ordering.insert(0, _next_call(FollowUpCall.follow_up_id, FollowUp.id).asc().nulls_last())
        rows, total, size = _page(db, actor, query.order_by(*ordering), page)
        items = follow_up_rows(db, actor, rows)
    elif tab == "closed":  # Product Owner decision 4 of 22 December: reopened from here
        query = _search(closed, q).order_by(FollowUp.closed_at.desc(), FollowUp.id.desc())
        rows, total, size = _page(db, actor, query, page)
        items = follow_up_rows(db, actor, rows)
    elif tab == "sessions":
        query = _search(sessions, q)
        ordering = [TreatmentJourney.start_date, TreatmentJourney.id]
        if order == "next_call":
            ordering.insert(0, _next_call(FollowUpCall.journey_id, TreatmentJourney.id).asc().nulls_last())
        journeys, total, size = _page(db, actor, query.order_by(*ordering), page)
        items = _session_rows(db, actor, journeys)
    else:
        found = [i for i in _missed_rows(db, actor, missed) if _matches(i, q)]
        if order == "next_call":
            found.sort(key=lambda i: (i["last_call"] is None or i["last_call"]["next_call_on"] is None,
                                      (i["last_call"] or {}).get("next_call_on") or date.max))  # fmt: skip
        total = len(found)
        items = found[(page - 1) * size : page * size]
    return {
        "tab": tab,
        "branch_id": branch.id,
        "today": today,
        "lead_days": lead,
        "grace_days": grace,
        "counts": counts,
        "items": items,
        "total": total,
        "page": page,
        "page_size": size,
    }


# --- One follow-up, a journey's, a patient's coming appointments ----------------------------------


def visible(db: Session, actor: Actor, follow_up_id: int) -> FollowUp:
    """A listed follow-up of the actor's organisation and branches (404 otherwise). It follows its own
    branch, as F-08's appointments do, wherever the patient is registered."""
    row = db.scalar(
        scoped(select(FollowUp), FollowUp, actor).where(
            FollowUp.id == follow_up_id,
            FollowUp.state.isnot(None),
        )
    )
    if row is None:
        raise NotFound("Record not found.")
    return row


def calls_of(db: Session, column: Any, target_id: int) -> list[dict[str, Any]]:
    """Every call on a target, newest first."""
    rows = db.scalars(
        select(FollowUpCall)
        .where(column == target_id)
        .order_by(FollowUpCall.called_at.desc(), FollowUpCall.id.desc())
    ).all()
    return call_rows(db, rows)


def details(db: Session, actor: Actor, follow_up_id: int) -> dict[str, Any]:
    row = visible(db, actor, follow_up_id)
    return {
        "follow_up": follow_up_out(db, actor, row),
        "calls": calls_of(db, FollowUpCall.follow_up_id, row.id),
    }


def journey_follow_ups(db: Session, actor: Actor, journey_id: int) -> dict[str, Any]:
    """The listed follow-ups of a journey the actor may see (F-10's visibility; 404 otherwise)."""
    journey = db.scalar(journeys_access.journeys(db, actor).where(TreatmentJourney.id == journey_id))
    if journey is None:
        raise NotFound("Record not found.")
    rows = db.scalars(
        scoped(select(FollowUp), FollowUp, actor)
        .where(
            FollowUp.list_journey_id == journey.id,
            FollowUp.state.isnot(None),
            FollowUp.list_due_on.isnot(None),
        )
        .order_by(FollowUp.list_due_on, FollowUp.id)
    ).all()
    return {"journey_id": journey.id, "items": follow_up_rows(db, actor, rows)}


def coming(db: Session, actor: Actor, patient_id: int) -> dict[str, Any]:
    """The patient's coming appointments at the actor's branches, across all their treatments
    (REQ-FUP-004, AC-FUP-03): Scheduled, not ended and not missed, soonest first. F-08's visibility
    applies (review N5): none without ``appointments.view``, and the doctor rule."""
    patient = patients.get_visible(db, actor, patient_id)
    if not actor.can(APPOINTMENTS_VIEW):
        return {"patient_id": patient.id, "items": []}
    now = _now()
    rows = db.scalars(
        scoped(select(Appointment), Appointment, actor)
        .where(
            Appointment.patient_id == patient.id,
            Appointment.status == SCHEDULED,
            Appointment.is_active.is_(True),
            Appointment.ends_at > now,
            _doctor_visible(db, actor),
        )
        .order_by(Appointment.starts_at, Appointment.id)
    ).all()
    cutoffs = appointments.Cutoffs(db, actor.organisation_id)
    rows = [r for r in rows if not cutoffs.missed(r, now)]
    labels = journey_labels(db, actor, {r.journey_id for r in rows if r.journey_id})
    doctors = _names(db, Doctor, Doctor.name, (r.doctor_id for r in rows))
    types = _names(db, AppointmentType, AppointmentType.name, (r.appointment_type_id for r in rows))
    linked = hooks.linked_follow_ups(db, [r.id for r in rows])
    items = []
    for r in rows:
        zone = branch_zone(db, actor.organisation_id, r.branch_id)
        items.append(
            {
                "id": r.id,
                "branch_id": r.branch_id,
                "local_date": r.local_date,
                "start": appointment_rules.local_time(r.starts_at, zone).strftime("%H:%M"),
                "doctor_id": r.doctor_id,
                "doctor": doctors.get(r.doctor_id),
                "appointment_type": types.get(r.appointment_type_id),
                "journey_id": r.journey_id,
                "journey": (
                    {"id": r.journey_id, "label": labels[r.journey_id]} if r.journey_id in labels else None
                ),
                "follow_up_id": linked.get(r.id),
                "version": r.version,
            }
        )
    return {"patient_id": patient.id, "items": items}


# --- Add by hand (scope 1) ------------------------------------------------------------------------


def locked_patient(db: Session, actor: Actor, patient_id: int) -> Patient:
    """A clinic patient the actor may see, read afresh and locked for this transaction (404 otherwise)."""
    patient = db.scalar(
        patients.clinic_patients(actor)
        .where(Patient.id == patient_id)
        .with_for_update(of=Patient)
        .execution_options(populate_existing=True)
    )
    if patient is None:
        raise NotFound("Record not found.")
    return patient


def _journey_for(
    db: Session, actor: Actor, patient: Patient, branch_id: int, journey_id: int | None
) -> int | None:
    """The journey of a follow-up added by hand: needed while journeys are on at the branch, read
    through F-10's visibility and held ``FOR SHARE``; refused when they are off."""
    if not journeys_access.enabled(db, actor.organisation_id, branch_id):
        if journey_id is not None:
            raise Conflict(journeys_access.DISABLED, code="journeys_disabled", field=FIELD_JOURNEY)
        return None
    if journey_id is None:
        raise _invalid("Choose the patient's treatment journey.", FIELD_JOURNEY, "journey_required")
    row = db.scalar(
        journeys_access.journeys(db, actor)
        .where(TreatmentJourney.id == journey_id, TreatmentJourney.is_active.is_(True))
        .with_for_update(of=TreatmentJourney, read=True)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise _invalid(journey_link.NOT_LISTED, FIELD_JOURNEY)
    if row.patient_id != patient.id:
        raise _invalid(journey_link.OTHER_PATIENT, FIELD_JOURNEY, "journey_other_patient")
    if row.branch_id != branch_id:
        raise _invalid(journey_link.OTHER_BRANCH, FIELD_JOURNEY, "journey_other_branch")
    if row.status != journey_rules.ACTIVE:
        label = journey_rules.STATUS_LABELS.get(row.status, row.status)
        raise Conflict(
            f"This journey is {label.lower()}; follow-ups are added to an Active journey.",
            code="journey_not_active",
            field=FIELD_JOURNEY,
            details={"status": row.status},
        )
    return row.id


def add(db: Session, actor: Actor, body: AddIn) -> dict[str, Any]:
    """Add a follow-up by hand at the active branch; 201 ``{follow_up}``. It goes on the list at once."""
    branch = appointments.diary_branch(db, actor)
    if body.patient_id is None:
        raise _required("patient_id", "Patient")
    purpose = (body.purpose or "").strip()
    if not purpose:
        raise _required("purpose", "What it is for")
    if body.due_on is None:
        raise _required("due_on", "Due date")
    if body.due_on < branch_today(db, actor.organisation_id, branch.id):
        raise _invalid("The due date cannot be in the past.", "due_on")
    with db.begin_nested():
        patient = locked_patient(db, actor, body.patient_id)
        patients.check_open(patient)
        journey_id = _journey_for(db, actor, patient, branch.id, body.journey_id)
        row = FollowUp(
            organisation_id=actor.organisation_id,
            branch_id=branch.id,
            patient_id=patient.id,
            source=MANUAL,
            purpose=purpose,
            note=(body.note or "").strip() or None,
            kind="date",
            due_on=body.due_on,
            journey_id=journey_id,
            state=OPEN,
            list_due_on=body.due_on,
            list_journey_id=journey_id,
        )
        db.add(row)
        db.flush()
    return {"follow_up": follow_up_out(db, actor, row)}


# --- Booking (scope 2) ----------------------------------------------------------------------------


def not_open(row: FollowUp) -> Conflict:
    status = row.state or OPEN
    return Conflict(
        f"This follow-up is {status} and cannot be changed this way.",
        code="follow_up_not_open",
        details={"state": row.state},
    )


def book(db: Session, actor: Actor, follow_up_id: int, body: BookIn) -> dict[str, Any]:
    """Book from a follow-up through F-08's booking, in one transaction; 201 ``{follow_up, appointment}``.

    The appointment is F-08's own (``appointments.service.book``: slots, leave, holidays, overbooking,
    the journey rule) for the follow-up's patient at its branch, with its journey while journeys are on
    there. Lock order: the patient (taken here, so two bookings of one follow-up run one after the other
    and the second reads it Booked and is refused before it books), then F-08's own (journey, doctor-day,
    holiday, leave), then the follow-up row, read afresh: a close that won meanwhile refuses the booking
    and the savepoint takes the appointment back. Both or neither (AC-FUP-02)."""
    if not actor.can(APPOINTMENTS_MANAGE):
        raise Forbidden("You do not have permission to book appointments.")
    row = visible(db, actor, follow_up_id)
    check_version(row, body.version)
    if rules.move(row.state, "book") is None or row.list_due_on is None:
        raise not_open(row)
    with db.begin_nested():
        patient = locked_patient(db, actor, row.patient_id)
        fresh = db.scalar(
            select(FollowUp).where(FollowUp.id == row.id).execution_options(populate_existing=True)
        )
        assert fresh is not None
        if rules.move(fresh.state, "book") is None:
            raise not_open(fresh)
        check_version(fresh, body.version)
        journey_id = (
            fresh.list_journey_id
            if journeys_access.enabled(db, actor.organisation_id, fresh.branch_id)
            else None
        )
        result = appointments.book(
            db,
            actor,
            AppointmentIn(
                branch_id=fresh.branch_id,
                patient_id=patient.id,
                doctor_id=body.doctor_id,
                appointment_type_id=body.appointment_type_id,
                date=body.date,
                start_time=body.start_time,
                source=body.source,
                note=body.note,
                overbook=body.overbook,
                journey_id=journey_id,
            ),
        )
        locked = hooks.lock_row(db, FollowUp.id == row.id)
        assert locked is not None
        if rules.move(locked.state, "book") is None:
            raise not_open(locked)
        check_version(locked, body.version)
        locked.state = BOOKED
        locked.appointment_id = result["appointment"]["id"]
        locked.booked_at, locked.booked_by = _now(), actor.user_id
        db.flush()
    appointment = dict(result["appointment"])
    appointment["follow_up_id"] = locked.id
    return {"follow_up": follow_up_out(db, actor, locked), "appointment": appointment}


# --- Calls (scope 3) ------------------------------------------------------------------------------


def _doctor_visible(db: Session, actor: Actor) -> ColumnElement[bool]:
    """F-08's doctor rule: every doctor with ``appointments.view_all``, else one's own linked doctor."""
    doctors = appointments.visible_doctor_ids(db, actor)
    if doctors is None:
        return Appointment.doctor_id.isnot(None)
    return Appointment.doctor_id.in_(doctors) if doctors else false()


def _one_target(follow_up_id: int | None, appointment_id: int | None, journey_id: int | None) -> None:
    if sum(x is not None for x in (follow_up_id, appointment_id, journey_id)) != 1:
        raise _invalid("Choose one follow-up, missed appointment or journey for the call.", "follow_up_id")


def _outcome(db: Session, actor: Actor, outcome_id: int | None) -> CallOutcome:
    if outcome_id is None:
        raise _required("outcome_id", "Outcome")
    row = db.scalar(scoped(select(CallOutcome), CallOutcome, actor).where(CallOutcome.id == outcome_id))
    if row is None:
        raise _invalid("Choose an outcome from the list.", "outcome_id")
    if not row.is_active:
        raise _invalid(
            "This value is no longer offered. Choose another one.", "outcome_id", "inactive_reference"
        )
    return row


def _call_follow_up(db: Session, actor: Actor, follow_up_id: int) -> FollowUp:
    """An open, listed follow-up, held ``FOR SHARE`` (last lock): a close or a booking racing the call
    waits for it, or the call reads the closed or booked row afresh and is refused."""
    visible(db, actor, follow_up_id)
    row = db.scalar(
        select(FollowUp)
        .where(FollowUp.id == follow_up_id)
        .with_for_update(of=FollowUp, read=True)
        .execution_options(populate_existing=True)
    )
    assert row is not None
    if row.state != OPEN or row.list_due_on is None:
        raise not_open(row)
    return row


def _call_appointment(db: Session, actor: Actor, appointment_id: int) -> Appointment:
    """A missed appointment on F-08's missed list (Missed, stored or on read, neither closed nor
    rebooked) that the actor may see, held ``FOR SHARE``."""
    row = db.scalar(
        scoped(select(Appointment), Appointment, actor)
        .where(
            Appointment.id == appointment_id,
            Appointment.is_active.is_(True),
            _doctor_visible(db, actor),
        )
        .with_for_update(of=Appointment, read=True)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("Record not found.")
    missed = row.status == MISSED or appointments.Cutoffs(db, actor.organisation_id).missed(row, _now())
    closed = db.scalar(
        select(AppointmentStatusEvent.id).where(
            AppointmentStatusEvent.appointment_id == row.id, AppointmentStatusEvent.kind == "missed_closed"
        )
    )
    rebooked = db.scalar(select(Appointment.id).where(Appointment.rebooked_from_id == row.id).limit(1))
    if not missed or closed is not None or rebooked is not None:
        raise Conflict(
            "This appointment is not in the missed list.",
            code="appointment_not_missed",
            details={"status": row.status},
        )
    return row


def _call_journey(db: Session, actor: Actor, journey_id: int) -> TreatmentJourney:
    """An Active journey the actor may see (F-10's visibility), held ``FOR SHARE``."""
    row = db.scalar(
        journeys_access.journeys(db, actor)
        .where(TreatmentJourney.id == journey_id, TreatmentJourney.is_active.is_(True))
        .with_for_update(of=TreatmentJourney, read=True)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("Record not found.")
    if row.status != journey_rules.ACTIVE:
        label = journey_rules.STATUS_LABELS.get(row.status, row.status)
        raise Conflict(
            f"This journey is {label.lower()}; calls are logged for an Active journey.",
            code="journey_not_active",
            details={"status": row.status},
        )
    return row


def log_call(db: Session, actor: Actor, body: CallIn) -> dict[str, Any]:
    """Log a call on a follow-up, a missed appointment or a journey; 201 ``{call}``. The call is kept
    with its outcome (an active one), the next call date (not before today on the target's branch
    clock), the note (masked in the audit), who and when; it is never edited or deleted."""
    _one_target(body.follow_up_id, body.appointment_id, body.journey_id)
    outcome = _outcome(db, actor, body.outcome_id)
    with db.begin_nested():
        target: FollowUp | Appointment | TreatmentJourney
        if body.follow_up_id is not None:
            target = _call_follow_up(db, actor, body.follow_up_id)
        elif body.appointment_id is not None:
            target = _call_appointment(db, actor, body.appointment_id)
        else:
            assert body.journey_id is not None
            target = _call_journey(db, actor, body.journey_id)
        if body.next_call_on is not None and body.next_call_on < branch_today(
            db, actor.organisation_id, target.branch_id
        ):
            raise _invalid("The next call date cannot be in the past.", "next_call_on")
        call = FollowUpCall(
            organisation_id=actor.organisation_id,
            branch_id=target.branch_id,
            follow_up_id=body.follow_up_id,
            appointment_id=body.appointment_id,
            journey_id=body.journey_id,
            outcome_id=outcome.id,
            next_call_on=body.next_call_on,
            note=(body.note or "").strip() or None,
            called_at=_now(),
            called_by=actor.user_id,
        )
        db.add(call)
        db.flush()
    return {"call": call_rows(db, [call])[0]}


def calls(
    db: Session,
    actor: Actor,
    *,
    follow_up_id: int | None = None,
    appointment_id: int | None = None,
    journey_id: int | None = None,
) -> dict[str, Any]:
    """Every call on one target the actor may see, newest first."""
    _one_target(follow_up_id, appointment_id, journey_id)
    if follow_up_id is not None:
        visible(db, actor, follow_up_id)
        return {"items": calls_of(db, FollowUpCall.follow_up_id, follow_up_id)}
    if appointment_id is not None:
        found = db.scalar(
            scoped(select(Appointment.id), Appointment, actor).where(
                Appointment.id == appointment_id,
                _doctor_visible(db, actor),
            )
        )
        if found is None:
            raise NotFound("Record not found.")
        return {"items": calls_of(db, FollowUpCall.appointment_id, appointment_id)}
    assert journey_id is not None
    if db.scalar(journeys_access.journeys(db, actor).where(TreatmentJourney.id == journey_id)) is None:
        raise NotFound("Record not found.")
    return {"items": calls_of(db, FollowUpCall.journey_id, journey_id)}


# --- Close and reopen (scope 1; decision 3) -------------------------------------------------------


def _reason(body: ReasonIn) -> str:
    reason = (body.reason or "").strip()
    if not reason:
        raise _required("reason", "Reason")
    return reason


def _locked_for_move(db: Session, actor: Actor, follow_up_id: int, body: ReasonIn, action: str) -> FollowUp:
    """The follow-up the actor may see, locked ``FOR NO KEY UPDATE`` and read afresh (its only lock: a
    booking holds the patient and F-08's locks first and takes this one last, so the two never wait for
    each other in a cycle), from the copy of ``version`` and allowed to make ``action``."""
    visible(db, actor, follow_up_id)
    row = hooks.lock_row(db, FollowUp.id == follow_up_id)
    assert row is not None
    check_version(row, body.version)
    if rules.move(row.state, action) is None:
        raise not_open(row)
    if action == "reopen" and row.list_due_on is None:  # on no list any more: nothing to reopen onto
        raise not_open(row)
    return row


def close(db: Session, actor: Actor, follow_up_id: int, body: ReasonIn) -> dict[str, Any]:
    """Close an open follow-up without a booking, with a reason (decision 3); ``{follow_up}``. It keeps
    who, when and why and leaves the lists; a booked one is refused (409 ``follow_up_not_open``)."""
    reason = _reason(body)
    with db.begin_nested():
        row = _locked_for_move(db, actor, follow_up_id, body, "close")
        row.state = rules.move(row.state, "close")
        row.closed_at, row.closed_by, row.close_reason = _now(), actor.user_id, reason
        db.flush()
    return {"follow_up": follow_up_out(db, actor, row)}


def reopen(db: Session, actor: Actor, follow_up_id: int, body: ReasonIn) -> dict[str, Any]:
    """Reopen a closed follow-up with a reason; it is back on its list as Due or Overdue; the last
    reopen keeps who, when and why (the close before it stays in the activity history)."""
    reason = _reason(body)
    with db.begin_nested():
        row = _locked_for_move(db, actor, follow_up_id, body, "reopen")
        row.state = rules.move(row.state, "reopen")
        row.closed_at = row.closed_by = row.close_reason = None
        row.reopened_at, row.reopened_by, row.reopen_reason = _now(), actor.user_id, reason
        db.flush()
    return {"follow_up": follow_up_out(db, actor, row)}
