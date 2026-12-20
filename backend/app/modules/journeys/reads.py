"""Journey reads (F-10-T4; task #66; PRD #62 req. 9, 13, 14, 15, 16, 23; REQ-TRT-004, REQ-TRT-005; D-33;
tech spec #62 §Architecture lists and timeline, §Contracts read routes).

- Every read goes through ``access.journeys`` (organisation, the user's branches, and the own-journey rule
  without ``journeys.view_all``): a journey the user may not see answers 404; a list leaves it out.
- No read calls ``access.ensure_writable``: every read answers while the switch is off; ``writable`` and
  the allowed ``actions`` tell the screens to hide the changes (PRD req. 15).
- Progress, last and next visit are computed on read by ``rules.progress`` from the stored sessions and
  linked appointments; session numbers by ``rules.number_sessions``; the timeline is merged and filtered by
  ``rules.merge_timeline`` and ``rules.filter_timeline``.
- Notes, outcome text and reasons are sent only with ``journeys.notes.view``; session records only with
  ``journeys.sessions.view``; the patient's name and number only with ``patients.view``. The timeline and
  the lists never carry a note text (inv#21).
"""

from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Forbidden, NotFound
from app.core.permissions import PERMISSIONS
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser
from app.modules.appointments.models import Appointment, AppointmentStatusEvent
from app.modules.consultations.models import Consultation, ConsultationVersion
from app.modules.journeys import access, rules, service
from app.modules.journeys.models import JourneyEvent, JourneyNote, JourneySession, TreatmentJourney
from app.modules.journeys.schemas import SearchIn
from app.modules.masters.models.doctors import Doctor, DoctorBranch
from app.modules.masters.models.lists import AppointmentType
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.settings.service import get_setting

PATIENTS_VIEW = "patients.view"
NOTES_VIEW = "journeys.notes.view"
CONSULTATIONS_VIEW = "consultations.view"
SESSIONS_VIEW = "journeys.sessions.view"
JOURNEY_CODES = tuple(code for code in PERMISSIONS if code.startswith("journeys."))


def _now() -> datetime:
    return datetime.now(UTC)


def _visible_journey(db: Session, actor: Actor, journey_id: int) -> TreatmentJourney:
    row = db.scalar(
        access.journeys(db, actor).where(
            TreatmentJourney.id == journey_id, TreatmentJourney.is_active.is_(True)
        )
    )
    if row is None:
        raise NotFound("Record not found.")
    return row


def _users(db: Session, actor: Actor, user_ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in user_ids if i is not None}
    if not wanted:
        return {}
    rows = db.execute(
        select(AppUser.id, AppUser.full_name).where(
            AppUser.id.in_(wanted), AppUser.organisation_id == actor.organisation_id
        )
    )
    return {uid: name for uid, name in rows}


def _names(db: Session, model: Any, ids: set[int]) -> dict[int, str]:
    if not ids:
        return {}
    return {i: name for i, name in db.execute(select(model.id, model.name).where(model.id.in_(ids)))}


def labels(db: Session, actor: Actor, journey_ids: set[int]) -> dict[int, str]:
    """The label of each journey the actor may see: its treatment's name, or its category's without one.
    A journey the actor may not see (organisation, branches, own-journey rule) has no label (PRD req. 23;
    review #66 F1)."""
    if not journey_ids:
        return {}
    query = access.visible(
        scoped(
            select(TreatmentJourney.id, ProcedureMaster.name, TreatmentCategory.name).select_from(
                TreatmentJourney
            ),
            TreatmentJourney,
            actor,
        ),
        db,
        actor,
    )
    rows = db.execute(
        query.join(TreatmentCategory, TreatmentCategory.id == TreatmentJourney.treatment_category_id)
        .outerjoin(ProcedureMaster, ProcedureMaster.id == TreatmentJourney.treatment_id)
        .where(TreatmentJourney.id.in_(journey_ids))
    )
    return {jid: treatment or category for jid, treatment, category in rows}


# --- Progress and cards ----------------------------------------------------------------------------


def _progress_map(db: Session, rows: list[TreatmentJourney]) -> dict[int, rules.Progress]:
    """Progress of each journey from two queries (sessions, linked appointments)."""
    if not rows:
        return {}
    wanted = {r.id for r in rows}
    org = rows[0].organisation_id
    sessions: dict[int, list[rules.SessionFact]] = {i: [] for i in wanted}
    for s in db.scalars(
        select(JourneySession).where(
            JourneySession.journey_id.in_(wanted),
            JourneySession.organisation_id == org,
            JourneySession.is_active.is_(True),
        )
    ):
        sessions[s.journey_id].append(rules.SessionFact(s.id, s.status, s.session_date, s.completed_at))
    linked: dict[int, list[rules.LinkedFact]] = {i: [] for i in wanted}
    for a in db.scalars(
        select(Appointment).where(
            Appointment.journey_id.in_(wanted),
            Appointment.organisation_id == org,
            Appointment.is_active.is_(True),
        )
    ):
        assert a.journey_id is not None
        linked[a.journey_id].append(rules.LinkedFact(a.id, a.status, a.local_date, a.starts_at, a.ends_at))
    now = _now()
    return {r.id: rules.progress(r.planned_sessions, sessions[r.id], linked[r.id], now) for r in rows}


def _progress_out(db: Session, row: TreatmentJourney, progress: rules.Progress) -> dict[str, Any]:
    """Progress with the next visit's date and time on the branch's clock."""
    out = asdict(progress)
    out["next_date"], out["next_time"] = None, None
    if progress.next_visit is not None:
        zone = ZoneInfo(patients.branch_zone(db, row.organisation_id, row.branch_id))
        local = progress.next_visit.astimezone(zone)
        out["next_date"], out["next_time"] = local.date(), local.strftime("%H:%M")
    return out


def _cards(db: Session, actor: Actor, rows: list[TreatmentJourney]) -> list[dict[str, Any]]:
    progress = _progress_map(db, rows)
    return [
        {**service.journey_out(db, actor, r), "progress": _progress_out(db, r, progress[r.id])} for r in rows
    ]


# --- Options ---------------------------------------------------------------------------------------


def _active_branch(db: Session, actor: Actor) -> Any:
    try:
        return patients.active_clinic_branch(db, actor)
    except AppError:
        return None


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """What the start dialog and the screens need in one read (PRD req. 6, 15, 21)."""
    org = actor.organisation_id
    branch = _active_branch(db, actor)
    own = access.visible_doctor_ids(db, actor)
    doctors: list[Doctor] = []
    if branch is not None:
        query = (
            select(Doctor)
            .join(DoctorBranch, DoctorBranch.doctor_id == Doctor.id)
            .where(
                Doctor.organisation_id == org,
                Doctor.is_active.is_(True),
                DoctorBranch.branch_id == branch.id,
                DoctorBranch.organisation_id == org,
                DoctorBranch.is_active.is_(True),
            )
            .order_by(Doctor.name, Doctor.id)
        )
        if own is not None:
            query = query.where(Doctor.id.in_(own))
        doctors = list(db.scalars(query))
    categories = list(
        db.scalars(
            select(TreatmentCategory)
            .where(TreatmentCategory.organisation_id == org, TreatmentCategory.is_active.is_(True))
            .order_by(TreatmentCategory.name, TreatmentCategory.id)
        )
    )
    category_defaults = {c.id: c.default_sessions for c in categories}
    treatments = db.scalars(
        select(ProcedureMaster)
        .where(
            ProcedureMaster.organisation_id == org,
            ProcedureMaster.is_active.is_(True),
            ProcedureMaster.is_clinical.is_(True),
            ProcedureMaster.treatment_category_id.in_(list(category_defaults)),
        )
        .order_by(ProcedureMaster.name, ProcedureMaster.id)
    )
    return {
        "branch_id": branch.id if branch is not None else None,
        "enabled": access.enabled(db, org, branch.id) if branch is not None else False,
        "today": patients.branch_today(db, org, branch.id) if branch is not None else None,
        "categories": [
            {"id": c.id, "name": c.name, "default_sessions": c.default_sessions} for c in categories
        ],
        "treatments": [
            {
                "id": t.id,
                "name": t.name,
                "treatment_category_id": t.treatment_category_id,
                "default_sessions": t.default_sessions or category_defaults.get(t.treatment_category_id or 0),
            }
            for t in treatments
        ],
        "doctors": [{"id": d.id, "name": d.name} for d in doctors],
        "statuses": [{"value": s, "label": rules.STATUS_LABELS[s]} for s in rules.STATUSES],
        "require_treatment": bool(get_setting(service.REQUIRE_TREATMENT, organisation_id=org, db=db)),
        "max_future_start_days": int(get_setting(service.MAX_FUTURE_DAYS, organisation_id=org, db=db)),
        "can": {code: actor.can(code) for code in JOURNEY_CODES},
        "doctor_id": access.own_doctor_id(db, actor),
    }


# --- Patient cards and the booking picker ------------------------------------------------------------


def patient_cards(db: Session, actor: Actor, patient_id: int) -> dict[str, Any]:
    """The patient's visible journeys as cards: by status order, then newest start first."""
    patients.get_visible(db, actor, patient_id)
    rows = list(
        db.scalars(
            access.journeys(db, actor).where(
                TreatmentJourney.patient_id == patient_id, TreatmentJourney.is_active.is_(True)
            )
        )
    )
    rows.sort(key=lambda r: (rules.status_rank(r.status), -r.start_date.toordinal(), -r.id))
    return {"items": _cards(db, actor, rows)}


def active_for_booking(db: Session, actor: Actor, patient_id: int, branch_id: int | None) -> dict[str, Any]:
    """The patient's visible Active journeys at the booking's branch; empty while the switch is off there."""
    patients.get_visible(db, actor, patient_id)
    branch = branch_id if branch_id is not None else actor.active_branch_id
    if branch is None or not access.enabled(db, actor.organisation_id, branch):
        return {"items": []}
    rows = list(
        db.scalars(
            access.journeys(db, actor, branch_id=branch)
            .where(
                TreatmentJourney.patient_id == patient_id,
                TreatmentJourney.status == rules.ACTIVE,
                TreatmentJourney.is_active.is_(True),
            )
            .order_by(TreatmentJourney.start_date.desc(), TreatmentJourney.id.desc())
        )
    )
    names = labels(db, actor, {r.id for r in rows})
    doctors = _names(db, Doctor, {r.doctor_id for r in rows})
    return {
        "items": [
            {
                "id": r.id,
                "label": names[r.id],
                "doctor_id": r.doctor_id,
                "doctor": doctors.get(r.doctor_id),
                "start_date": r.start_date,
                "branch_id": r.branch_id,
            }
            for r in rows
        ]
    }


# --- The Treatments list -------------------------------------------------------------------------------


def search(db: Session, actor: Actor, body: SearchIn) -> dict[str, Any]:
    """The journeys the actor may see at their branches, one status at a time, with the count of each."""
    status = body.status or rules.ACTIVE
    if status not in rules.STATUSES:
        raise AppError(
            "Choose a status from the list.", code="invalid_value", status_code=422, field="status"
        )
    text = body.q.strip()
    conditions: list[ColumnElement[bool]] = [TreatmentJourney.is_active.is_(True)]
    if text:
        if not actor.can(PATIENTS_VIEW):
            raise Forbidden("You do not have permission to search patients.")
        conditions.append(patients.text_condition(text)[0])
    if body.treatment_category_id is not None:
        conditions.append(TreatmentJourney.treatment_category_id == body.treatment_category_id)
    if body.doctor_id is not None:
        conditions.append(TreatmentJourney.doctor_id == body.doctor_id)
    join = Patient.id == TreatmentJourney.patient_id
    counted = access.visible(
        scoped(
            select(TreatmentJourney.status, func.count()).select_from(TreatmentJourney).join(Patient, join),
            TreatmentJourney,
            actor,
        ),
        db,
        actor,
    )
    counts = {s: 0 for s in rules.STATUSES}
    for status_name, number in db.execute(counted.where(*conditions).group_by(TreatmentJourney.status)):
        counts[status_name] = number
    size = patients.page_size(db, actor)
    rows = list(
        db.scalars(
            access.journeys(db, actor)
            .join(Patient, join)
            .where(*conditions, TreatmentJourney.status == status)
            .order_by(TreatmentJourney.start_date.desc(), TreatmentJourney.id.desc())
            .limit(size)
            .offset((body.page - 1) * size)
        )
    )
    cards = _cards(db, actor, rows)
    people: dict[int, Patient] = {}
    if rows and actor.can(PATIENTS_VIEW):
        people = {
            p.id: p for p in db.scalars(select(Patient).where(Patient.id.in_({r.patient_id for r in rows})))
        }
    for card in cards:
        person = people.get(card["patient_id"])
        card["patient_name"] = person.full_name if person else None
        card["patient_number"] = person.patient_number if person else None
    return {"items": cards, "total": counts[status], "page": body.page, "page_size": size, "counts": counts}


# --- Detail ------------------------------------------------------------------------------------------


def _actions(actor: Actor, row: TreatmentJourney, writable: bool) -> dict[str, bool]:
    """The actions the user may take now: by permission, the journey's status and the switch."""

    def move(action: str) -> bool:
        m = rules.MOVES[action]
        return writable and actor.can(m.permission) and rules.move_for(row.status, action) is not None

    def session(action: str) -> bool:
        m = rules.SESSION_MOVES[action]
        return (
            writable
            and m.permission is not None
            and actor.can(m.permission)
            and row.status in m.journey_statuses
        )

    return {
        "edit": writable and actor.can("journeys.edit") and rules.editable(row.status),
        "hold": move("hold"),
        "resume": move("resume"),
        "complete": move("complete"),
        "discontinue": move("discontinue"),
        "reopen": move("reopen"),
        "add_note": writable and actor.can("journeys.notes.create") and rules.editable(row.status),
        "record_session": session("record"),
        "undo_session": session("undo"),
        "complete_session": session("complete"),
    }


def detail(db: Session, actor: Actor, journey_id: int) -> dict[str, Any]:
    row = _visible_journey(db, actor, journey_id)
    (card,) = _cards(db, actor, [row])
    person = None
    if actor.can(PATIENTS_VIEW):
        found = db.scalar(patients.clinic_patients(actor).where(Patient.id == row.patient_id))
        if found is not None:
            person = {"id": found.id, "name": found.full_name, "number": found.patient_number}
    out: dict[str, Any] = {
        "journey": card,
        "patient": person,
        "scheduled": service.scheduled_appointments(db, actor, row),
        "actions": _actions(actor, row, bool(card["writable"])),
    }
    if actor.can(NOTES_VIEW):
        notes = db.scalars(
            select(JourneyNote)
            .where(
                JourneyNote.journey_id == row.id,
                JourneyNote.organisation_id == row.organisation_id,
                JourneyNote.is_active.is_(True),
            )
            .order_by(JourneyNote.written_at.desc(), JourneyNote.id.desc())
        ).all()
        authors = _users(db, actor, (n.author_id for n in notes))
        out["notes"] = [
            {
                "id": n.id,
                "kind": n.kind,
                "text": n.text,
                "author_id": n.author_id,
                "author": authors.get(n.author_id) if n.author_id is not None else None,
                "written_at": n.written_at,
            }
            for n in notes
        ]
    return out


# --- Sessions ----------------------------------------------------------------------------------------


def session_list(db: Session, actor: Actor, journey_id: int) -> dict[str, Any]:
    from app.modules.journeys import sessions as journey_sessions

    row = _visible_journey(db, actor, journey_id)
    found = list(
        db.scalars(
            select(JourneySession)
            .where(
                JourneySession.journey_id == row.id,
                JourneySession.organisation_id == row.organisation_id,
                JourneySession.is_active.is_(True),
            )
            .order_by(JourneySession.session_date, JourneySession.id)
        )
    )
    numbers = rules.number_sessions(
        rules.SessionFact(s.id, s.status, s.session_date, s.completed_at) for s in found
    )
    names = _users(db, actor, (s.completed_by for s in found))
    can_notes = actor.can(NOTES_VIEW)
    reasons: dict[int, str] = {}
    if can_notes and found:
        undone = db.execute(
            select(JourneyEvent.session_id, JourneyNote.text)
            .join(JourneyNote, JourneyNote.id == JourneyEvent.note_id)
            .where(
                JourneyEvent.journey_id == row.id,
                JourneyEvent.kind == "session_undone",
                JourneyEvent.organisation_id == row.organisation_id,
            )
            .order_by(JourneyEvent.id)
        )
        reasons = {sid: text for sid, text in undone if sid is not None}
    items = []
    for s in found:
        out = journey_sessions.session_out(s, numbers)
        out["completed_by_name"] = names.get(s.completed_by) if s.completed_by is not None else None
        out["reason"] = reasons.get(s.id) if s.status == rules.UNDONE else None
        items.append(out)
    return {"items": items, "progress": _progress_out(db, row, _progress_map(db, [row])[row.id])}


# --- Timeline ----------------------------------------------------------------------------------------


def timeline(db: Session, actor: Actor, journey_id: int, page: int) -> dict[str, Any]:
    """The journey's own events, its linked appointments' events and, for a user holding
    ``consultations.view``, the submitted versions of the consultations linking it (F-09; ids and labels
    only), newest first, one page at a time."""
    row = _visible_journey(db, actor, journey_id)
    org = row.organisation_id
    events = db.scalars(
        select(JourneyEvent).where(
            JourneyEvent.journey_id == row.id,
            JourneyEvent.organisation_id == org,
            JourneyEvent.is_active.is_(True),
        )
    ).all()
    linked = (
        db.execute(
            select(AppointmentStatusEvent, Appointment)
            .join(Appointment, Appointment.id == AppointmentStatusEvent.appointment_id)
            .where(
                Appointment.journey_id == row.id,
                Appointment.organisation_id == org,
                AppointmentStatusEvent.organisation_id == org,
                AppointmentStatusEvent.is_active.is_(True),
            )
        )
        .tuples()
        .all()
    )
    # The third source (F-09): each submitted version of a consultation whose snapshot links the journey.
    consulted = (
        db.execute(
            select(
                ConsultationVersion.id,
                ConsultationVersion.number,
                ConsultationVersion.submitted_at,
                ConsultationVersion.submitted_by,
                Consultation.id,
                Consultation.doctor_id,
            )
            .join(Consultation, Consultation.id == ConsultationVersion.consultation_id)
            .where(
                Consultation.organisation_id == org,
                Consultation.is_active.is_(True),
                ConsultationVersion.organisation_id == org,
                ConsultationVersion.is_active.is_(True),
                ConsultationVersion.snapshot.contains({"journeys": [{"journey_id": row.id}]}),
            )
        )
        .tuples()
        .all()
        if actor.can(CONSULTATIONS_VIEW)
        else []
    )
    users = _users(
        db,
        actor,
        [e.user_id for e in events] + [e.user_id for e, _ in linked] + [c[3] for c in consulted],
    )
    zone = ZoneInfo(patients.branch_zone(db, org, row.branch_id))
    doctors = _names(db, Doctor, {a.doctor_id for _, a in linked} | {c[5] for c in consulted if c[5]})
    types = _names(db, AppointmentType, {a.appointment_type_id for _, a in linked})
    items = [
        rules.TimelineItem(
            source=rules.JOURNEY_SOURCE,
            event_id=e.id,
            kind=e.kind,
            label=rules.EVENT_LABELS.get(e.kind, e.kind),
            at=e.at,
            user=users.get(e.user_id) if e.user_id is not None else None,
            journey_event_id=e.id,
            note_id=e.note_id,
            session_id=e.session_id,
            fields=e.fields,
        )
        for e in events
    ]
    items += [
        rules.TimelineItem(
            source=rules.APPOINTMENT_SOURCE,
            event_id=e.id,
            kind=e.kind,
            label=rules.APPOINTMENT_EVENT_LABELS.get(e.kind, e.kind),
            at=e.at,
            user=users.get(e.user_id) if e.user_id is not None else None,
            appointment_id=a.id,
            appointment={
                "date": a.local_date,
                "time": a.starts_at.astimezone(zone).strftime("%H:%M"),
                "doctor": doctors.get(a.doctor_id),
                "type": types.get(a.appointment_type_id),
            },
        )
        for e, a in linked
    ]
    for version_id, number, submitted_at, submitted_by, consultation_id, doctor_id in consulted:
        kind, label = rules.consultation_event(number)
        items.append(
            rules.TimelineItem(
                source=rules.CONSULTATION_SOURCE,
                event_id=version_id,
                kind=kind,
                label=label,
                at=submitted_at,
                user=users.get(submitted_by) if submitted_by is not None else None,
                consultation_id=consultation_id,
                consultation={
                    "number": number,
                    "doctor": doctors.get(doctor_id) if doctor_id is not None else None,
                },
            )
        )
    shown = rules.merge_timeline(
        rules.filter_timeline(
            items,
            actor.can(NOTES_VIEW),
            actor.can(SESSIONS_VIEW),
            can_consultations=actor.can(CONSULTATIONS_VIEW),
        )
    )
    size = patients.page_size(db, actor)
    return {
        "items": [asdict(i) for i in shown[(page - 1) * size : page * size]],
        "page": page,
        "page_size": size,
        "total": len(shown),
        "has_more": page * size < len(shown),
    }
