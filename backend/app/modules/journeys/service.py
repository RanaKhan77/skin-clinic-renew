"""Journey writes (F-10-T1; PRD #62 req. 1 to 6, 3a, 10, 15, 17, 18, 20, 21, 23; tech spec #62
§Architecture: start, statuses and moves, edit, notes, journey events).

- Every write first passes the switch (``access.ensure_writable``) and reads the journey through
  ``access.journeys`` (organisation, branches, own doctor without ``journeys.view_all``): a journey the
  actor may not see answers 404 (inv#2, PRD req. 23).
- A status move locks the journey row ``FOR UPDATE`` (read afresh), checks ``version`` (409
  ``stale_record``, inv#11) and the move (``rules.MOVES``; 409 ``journey_move_not_allowed``). A note
  locks it ``FOR SHARE``, so a close racing the note runs after it or refuses it.
- Every start, edit, move and note writes a ``journey_event`` in addition to the audit rows (inv#6);
  the text of a note, an outcome or a reason is kept in ``journey_note``, masked in the audit row and
  never echoed in an answer (inv#21). Nothing is deleted (inv#5).
- Writes run in the caller's transaction; the route (or ``run_once``) commits.
"""

from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.appointments.models import SCHEDULED, Appointment
from app.modules.journeys import access, rules
from app.modules.journeys.models import JourneyEvent, JourneyNote, TreatmentJourney
from app.modules.journeys.schemas import CloseIn, EditIn, NoteIn, ReopenIn, StartIn, VersionIn
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import AppointmentType
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.patients.models import Patient
from app.modules.settings.service import get_setting

REQUIRE_TREATMENT = "journeys.require_treatment"
MAX_FUTURE_DAYS = "journeys.max_future_start_days"
OUTSIDE_LOCATION = "Treatment journeys are kept at clinic branches only."
TEXT_LABELS = {"notes": "Outcome notes", "reason": "A reason", "text": "The note"}


# --- Shared parts ---------------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


def _invalid(message: str, code: str, field: str | None) -> AppError:
    return AppError(message, code=code, status_code=422, field=field)


def _not_allowed(status: str) -> Conflict:
    label = rules.STATUS_LABELS.get(status, status)
    return Conflict(
        f"This journey is {label.lower()} and cannot be changed this way.",
        code="journey_move_not_allowed",
        details={"status": status},
    )


def _require_treatment(db: Session, organisation_id: int) -> bool:
    return bool(get_setting(REQUIRE_TREATMENT, organisation_id=organisation_id, db=db))


def _names(db: Session, model: Any, ids: set[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {row.id: row.name for row in db.execute(select(model.id, model.name).where(model.id.in_(wanted)))}


def journey_out(db: Session, actor: Actor, row: TreatmentJourney) -> dict[str, Any]:
    """A journey as the screens read it: ids, names of its masters, status and ``writable`` (the
    switch at its branch). Never a note or the patient's name (inv#21)."""
    category = _names(db, TreatmentCategory, {row.treatment_category_id})
    treatment = _names(db, ProcedureMaster, {row.treatment_id})
    doctor = _names(db, Doctor, {row.doctor_id})
    return {
        "id": row.id,
        "patient_id": row.patient_id,
        "branch_id": row.branch_id,
        "treatment_category_id": row.treatment_category_id,
        "treatment_category": category.get(row.treatment_category_id),
        "treatment_id": row.treatment_id,
        "treatment": treatment.get(row.treatment_id) if row.treatment_id is not None else None,
        "doctor_id": row.doctor_id,
        "doctor": doctor.get(row.doctor_id),
        "start_date": row.start_date,
        "planned_sessions": row.planned_sessions,
        "status": row.status,
        "status_label": rules.STATUS_LABELS[row.status],
        "origin": row.origin,
        "closed_at": row.closed_at,
        "writable": access.enabled(db, row.organisation_id, row.branch_id),
        "version": row.version,
    }


def _locked(db: Session, actor: Actor, journey_id: int, *, shared: bool = False) -> TreatmentJourney:
    """A journey the actor may see, read afresh and locked for this transaction (``FOR UPDATE``, or
    ``FOR SHARE`` with ``shared``); 404 otherwise."""
    row = db.scalar(
        access.journeys(db, actor)
        .where(TreatmentJourney.id == journey_id, TreatmentJourney.is_active.is_(True))
        .with_for_update(of=TreatmentJourney, read=shared)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("Record not found.")
    return row


def _locked_patient(db: Session, actor: Actor, patient_id: int) -> Patient:
    """A patient the actor may see, read afresh and locked, so a close as duplicate racing the start is
    seen before the journey is saved (inv#22; the F-08 pattern)."""
    patient = db.scalar(
        patients.clinic_patients(actor)
        .where(Patient.id == patient_id)
        .with_for_update(of=Patient)
        .execution_options(populate_existing=True)
    )
    if patient is None:
        raise NotFound("Record not found.")
    return patient


def _event(
    db: Session,
    actor: Actor,
    row: TreatmentJourney,
    kind: str,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    note_id: int | None = None,
    fields: str | None = None,
) -> JourneyEvent:
    event = JourneyEvent(
        organisation_id=row.organisation_id,
        branch_id=row.branch_id,
        journey_id=row.id,
        kind=kind,
        at=_now(),
        user_id=actor.user_id,
        from_status=from_status,
        to_status=to_status,
        note_id=note_id,
        fields=fields,
    )
    db.add(event)
    db.flush()
    return event


def _note(db: Session, actor: Actor, row: TreatmentJourney, kind: str, text: str) -> JourneyNote:
    note = JourneyNote(
        organisation_id=row.organisation_id,
        branch_id=row.branch_id,
        journey_id=row.id,
        kind=kind,
        text=text,
        author_id=actor.user_id,
        written_at=_now(),
    )
    db.add(note)
    db.flush()
    return note


def _text(value: str | None, field: str) -> str:
    text = (value or "").strip()
    if not text:
        raise _required(field, TEXT_LABELS[field])
    return text


# --- The checks of Start and Edit (PRD req. 6, 20, 21) --------------------------------------------


def _category(db: Session, actor: Actor, category_id: int | None) -> TreatmentCategory:
    if category_id is None:
        raise _required("treatment_category_id", "Treatment category")
    category = db.scalar(
        select(TreatmentCategory).where(
            TreatmentCategory.id == category_id,
            TreatmentCategory.organisation_id == actor.organisation_id,
            TreatmentCategory.is_active.is_(True),
        )
    )
    if category is None:
        raise _invalid("Choose a treatment category from the list.", "invalid_value", "treatment_category_id")
    return category


def _treatment(db: Session, actor: Actor, category_id: int, treatment_id: int | None) -> int | None:
    """The treatment of a journey: required while ``journeys.require_treatment`` is on; where given,
    an active clinical treatment of the organisation in ``category_id`` (inv#19)."""
    if treatment_id is None:
        if rules.treatment_required(_require_treatment(db, actor.organisation_id), None):
            raise _required("treatment_id", "Treatment")
        return None
    treatment = db.scalar(
        select(ProcedureMaster).where(
            ProcedureMaster.id == treatment_id,
            ProcedureMaster.organisation_id == actor.organisation_id,
            ProcedureMaster.is_active.is_(True),
            ProcedureMaster.is_clinical.is_(True),
        )
    )
    if treatment is None:
        raise _invalid("Choose a treatment from the list.", "invalid_value", "treatment_id")
    if treatment.treatment_category_id != category_id:
        raise _invalid(
            "This treatment does not belong to the chosen category.",
            "treatment_not_in_category",
            "treatment_id",
        )
    return treatment.id


def _doctor(db: Session, actor: Actor, branch: Branch, doctor_id: int | None) -> Doctor:
    """An active doctor working at ``branch``; without ``journeys.view_all`` only the actor's own, so a
    user cannot start a journey they would then not see."""
    if doctor_id is None:
        raise _required("doctor_id", "Doctor")
    own = access.visible_doctor_ids(db, actor)
    if own is not None and doctor_id not in own:
        raise _invalid("You can name only the doctor linked to your account.", "doctor_not_own", "doctor_id")
    return patients.doctor_at_branch(db, actor, branch, doctor_id, "doctor_id")


def _start_date(db: Session, actor: Actor, branch_id: int, start: date | None) -> date:
    if start is None:
        raise _required("start_date", "Start date")
    max_days = int(get_setting(MAX_FUTURE_DAYS, organisation_id=actor.organisation_id, db=db))
    today = patients.branch_today(db, actor.organisation_id, branch_id)
    if not rules.start_date_ok(start, today, max_days):
        raise AppError(
            f"The start date can be at most {max_days} days after today.",
            code="start_date_too_far",
            status_code=422,
            field="start_date",
            details={"max_days": max_days},
        )
    return start


def _planned(value: int | None) -> int | None:
    if not rules.planned_sessions_ok(value):
        raise _invalid(
            f"Planned sessions are a whole number from 1 to {rules.PLANNED_MAX}, or empty.",
            "invalid_value",
            "planned_sessions",
        )
    return value


def _clinic_branch(db: Session, actor: Actor) -> Branch:
    try:
        return patients.active_clinic_branch(db, actor)
    except Conflict as exc:
        if exc.code == "outside_location":
            raise Conflict(OUTSIDE_LOCATION, code="outside_location") from None
        raise


# --- Start (PRD req. 6; VR-033) -------------------------------------------------------------------


def start(db: Session, actor: Actor, body: StartIn, *, origin: str = rules.PATIENT) -> dict[str, Any]:
    """Start a journey at the actor's active clinic branch; 201 ``{journey}``. F-09 calls this with
    ``origin="consultation"``."""
    if origin not in rules.ORIGINS:
        raise ValueError(f"unknown origin {origin!r}")
    branch = _clinic_branch(db, actor)
    access.ensure_writable(db, actor, branch.id)
    if body.patient_id is None:
        raise _required("patient_id", "Patient")
    patient = _locked_patient(db, actor, body.patient_id)
    patients.check_open(patient)
    category = _category(db, actor, body.treatment_category_id)
    treatment_id = _treatment(db, actor, category.id, body.treatment_id)
    doctor = _doctor(db, actor, branch, body.doctor_id)
    start_date = _start_date(db, actor, branch.id, body.start_date)
    planned = _planned(body.planned_sessions)
    row = TreatmentJourney(
        organisation_id=actor.organisation_id,
        branch_id=branch.id,
        patient_id=patient.id,
        treatment_category_id=category.id,
        treatment_id=treatment_id,
        doctor_id=doctor.id,
        start_date=start_date,
        planned_sessions=planned,
        status=rules.ACTIVE,
        origin=origin,
    )
    db.add(row)
    db.flush()
    _event(db, actor, row, "started", to_status=rules.ACTIVE)
    return {"journey": journey_out(db, actor, row)}


# --- Edit (PRD req. 20) ---------------------------------------------------------------------------


def edit(db: Session, actor: Actor, journey_id: int, body: EditIn) -> dict[str, Any]:
    """Change the doctor, start date or planned sessions of an open journey, or fill an empty
    treatment; the category and an existing treatment never change. Every value is checked before any
    is set; an ``edited`` event names the changed fields (names only)."""
    row = _locked(db, actor, journey_id)
    access.ensure_writable(db, actor, row.branch_id)
    check_version(row, body.version)
    if not rules.editable(row.status):
        raise _not_allowed(row.status)
    given = body.model_fields_set - {"version"}
    changes: dict[str, Any] = {}
    if "doctor_id" in given:
        branch = db.get(Branch, row.branch_id)
        assert branch is not None
        changes["doctor_id"] = _doctor(db, actor, branch, body.doctor_id).id
    if "start_date" in given:
        changes["start_date"] = _start_date(db, actor, row.branch_id, body.start_date)
    if "planned_sessions" in given:
        changes["planned_sessions"] = _planned(body.planned_sessions)
    treatment_id = row.treatment_id
    if "treatment_id" in given and body.treatment_id != row.treatment_id:
        if row.treatment_id is not None:
            raise _invalid(
                "The treatment of a journey cannot be changed. Start a new journey for another treatment.",
                "treatment_change_not_allowed",
                "treatment_id",
            )
        treatment_id = _treatment(db, actor, row.treatment_category_id, body.treatment_id)
        changes["treatment_id"] = treatment_id
    if rules.treatment_required(_require_treatment(db, actor.organisation_id), treatment_id):
        raise _required("treatment_id", "Treatment")
    changed = [name for name, value in changes.items() if getattr(row, name) != value]
    if changed:
        for name in changed:
            setattr(row, name, changes[name])
        db.flush()
        _event(db, actor, row, "edited", fields=",".join(changed))
    return {"journey": journey_out(db, actor, row)}


# --- Status moves (PRD req. 2, 3, 3a, 4, 12) ------------------------------------------------------


def scheduled_appointments(db: Session, actor: Actor, row: TreatmentJourney) -> list[dict[str, Any]]:
    """The journey's linked appointments still Scheduled whose slot has not ended: listed when the
    journey closes, never moved, cancelled or messaged (PRD req. 12)."""
    found = db.scalars(
        scoped(select(Appointment), Appointment, actor)
        .where(
            Appointment.journey_id == row.id,
            Appointment.status == SCHEDULED,
            Appointment.is_active.is_(True),
            Appointment.ends_at > _now(),
        )
        .order_by(Appointment.starts_at, Appointment.id)
    ).all()
    if not found:
        return []
    zone = ZoneInfo(patients.branch_zone(db, row.organisation_id, row.branch_id))
    doctors = _names(db, Doctor, {a.doctor_id for a in found})
    types = _names(db, AppointmentType, {a.appointment_type_id for a in found})
    return [
        {
            "id": a.id,
            "date": a.local_date,
            "time": a.starts_at.astimezone(zone).strftime("%H:%M"),
            "doctor_id": a.doctor_id,
            "doctor": doctors.get(a.doctor_id),
            "appointment_type_id": a.appointment_type_id,
            "type": types.get(a.appointment_type_id),
        }
        for a in found
    ]


def change_status(
    db: Session, actor: Actor, journey_id: int, action: str, body: VersionIn | CloseIn | ReopenIn
) -> dict[str, Any]:
    """Hold, resume, complete, discontinue or reopen (``rules.MOVES``). Closing keeps the outcome as a
    note of kind ``outcome`` and answers ``{journey, scheduled}``; reopening keeps the reason as a note
    of kind ``reopen``, clears the close fields and keeps the earlier outcome, the start date and the
    planned sessions."""
    move = rules.MOVES[action]
    row = _locked(db, actor, journey_id)
    access.ensure_writable(db, actor, row.branch_id)
    check_version(row, body.version)
    if rules.move_for(row.status, action) is None:
        raise _not_allowed(row.status)
    note: JourneyNote | None = None
    if move.text_field is not None:
        text = _text(getattr(body, move.text_field, None), move.text_field)
        kind = rules.OUTCOME if move.to in rules.CLOSED else rules.REOPEN
        note = _note(db, actor, row, kind, text)
    old = row.status
    row.status = move.to
    if move.to in rules.CLOSED:
        row.closed_at, row.closed_by = _now(), actor.user_id
    elif old in rules.CLOSED:
        row.closed_at, row.closed_by = None, None
    db.flush()
    _event(db, actor, row, move.event, from_status=old, to_status=move.to, note_id=note.id if note else None)
    result: dict[str, Any] = {"journey": journey_out(db, actor, row)}
    if move.to in rules.CLOSED:
        result["scheduled"] = scheduled_appointments(db, actor, row)
    return result


# --- Notes (PRD req. 5) ---------------------------------------------------------------------------


def add_note(db: Session, actor: Actor, journey_id: int, body: NoteIn) -> dict[str, Any]:
    """Add a note to an open journey; 201 ``{note, journey}`` (the text is not echoed)."""
    row = _locked(db, actor, journey_id, shared=True)
    access.ensure_writable(db, actor, row.branch_id)
    if not rules.editable(row.status):
        raise _not_allowed(row.status)
    note = _note(db, actor, row, rules.NOTE, _text(body.text, "text"))
    _event(db, actor, row, "note_added", note_id=note.id)
    return {
        "note": {
            "id": note.id,
            "kind": note.kind,
            "author_id": note.author_id,
            "written_at": note.written_at,
        },
        "journey": journey_out(db, actor, row),
    }
