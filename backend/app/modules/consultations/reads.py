"""Consultation reads (F-09-T1, T2 and T5; tech spec #78 §Architecture (the doctor queue, the patient
profile, journey history, case sheet print, readers see the last submitted version), §Contracts read
routes; Open architecture decisions 2, 4, 6).

- ``consultation``: the header with its journey links and, for an editor, the journeys it may still link
  (every Active journey of the patient at the consultation's branch, named by id, label and treating doctor
  only: decision 6; the journey's view, notes, sessions and timeline still follow F-10's own-journey rule);
  the content and the notes. An **editor** (``access.may_edit``) reads the live content and each notes
  field's current version; **any other reader** reads the latest submitted version
  (``access.last_submitted``), so a reopened consultation shows its last submitted state until it is
  submitted again. The versions list carries who, when and why.
- ``version``: one submitted version with who, when and the reopen's reason, who and when.
- ``queue``: the doctor queue at the active clinic branch (PRD #78 req. 1): today's visits on the branch
  clock whose doctor is the user's linked doctor, of open patients, in arrival order (``rules.queue_order``),
  each with the status of ``rules.queue_status``, the waiting minutes of a waiting row, the patient's Active
  journeys (labels under F-10's visibility, ``journeys.reads.labels``) and whether the visit's assessment is
  done; **Later today** (decision 2): today's Scheduled appointments of the doctor at the branch not past
  their cut-off (``appointments.service.Cutoffs``, the one effective-status authority), read-only. A user
  with no linked doctor gets an empty queue and ``linked_doctor: null``. No clinical text.
- ``patient_consultations``: every consultation of the patient at the user's branches submitted at least
  once, newest first, paged, optionally of one journey (decision 4), from each one's latest version.
- ``journey_consultations`` (AC-CON-03): the consultations whose latest version links a journey the user
  may see under F-10's rule, each with only the items tagged to that journey.
- ``case_sheet`` (REQ-PRT-001, §10.1.6): a submitted version's print data: the header from the organisation
  and branch (``settings.printing.print_header``), the paper size ``print.paper.case_sheet``, the patient,
  clinical, medicines and added blocks and the footer; 409 ``consultation_not_submitted`` before the first
  submit.
- ``options`` and ``search_medicines`` (F-09-T2): the form's values and the medicine search.

Reception and the pharmacist hold no consultation code, so every read answers 403 for them (the route's
rule); another organisation's or branch's record, and another author's never-submitted draft, answer 404.
"""

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.errors import Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser
from app.modules.appointments.models import Appointment
from app.modules.appointments.service import Cutoffs
from app.modules.appointments.statuses import SCHEDULED
from app.modules.assessments.models import Assessment
from app.modules.consultations import access, notes, rules
from app.modules.consultations.models import (
    Consultation,
    ConsultationJourney,
    ConsultationVersion,
    VoiceNote,
    VoiceNoteText,
)
from app.modules.journeys import access as journey_access
from app.modules.journeys import reads as journey_reads
from app.modules.journeys import rules as journey_rules
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters import service as masters
from app.modules.masters.framework import option_clauses
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.lists import Gender
from app.modules.masters.models.pharmacy import Medicine, Unit
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.patients import rules as patient_rules
from app.modules.patients import service as patients
from app.modules.patients.models import Patient, Visit
from app.modules.settings.printing import paper_size, print_header

CASE_SHEET = "case_sheet"  # the print's paper-size setting, print.paper.case_sheet (§10.1)
NOT_SUBMITTED = "This consultation has not been submitted yet."


def journey_entries(
    db: Session, actor: Actor, *, ids: list[int] | None = None, patient_id: int | None = None, branch_id: int
) -> list[dict[str, Any]]:
    """Journeys at ``branch_id`` named by id, label and treating doctor only (decision 6): those in ``ids``,
    or the Active journeys of ``patient_id``."""
    query = (
        scoped(
            select(
                TreatmentJourney.id, ProcedureMaster.name, TreatmentCategory.name, Doctor.name
            ).select_from(TreatmentJourney),
            TreatmentJourney,
            actor,
            branch_id=branch_id,
        )
        .join(TreatmentCategory, TreatmentCategory.id == TreatmentJourney.treatment_category_id)
        .outerjoin(ProcedureMaster, ProcedureMaster.id == TreatmentJourney.treatment_id)
        .join(Doctor, Doctor.id == TreatmentJourney.doctor_id)
        .where(TreatmentJourney.is_active.is_(True))
        .order_by(TreatmentJourney.start_date, TreatmentJourney.id)
    )
    if ids is not None:
        query = query.where(TreatmentJourney.id.in_(ids))
    if patient_id is not None:
        query = query.where(
            TreatmentJourney.patient_id == patient_id, TreatmentJourney.status == journey_rules.ACTIVE
        )
    return [
        {"id": jid, "label": treatment or category, "doctor": doctor}
        for jid, treatment, category, doctor in db.execute(query)
    ]


def _readable(db: Session, actor: Actor, consultation_id: int) -> Consultation:
    row = db.scalar(access.visible(db, actor).where(Consultation.id == consultation_id))
    if row is None:
        raise NotFound("Record not found.")
    return row


def _user_names(db: Session, organisation_id: int, ids: Iterable[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    found = db.execute(
        select(AppUser.id, AppUser.full_name).where(
            AppUser.id.in_(wanted), AppUser.organisation_id == organisation_id
        )
    )
    return {uid: name for uid, name in found}


def _content(snapshot: dict[str, Any]) -> dict[str, Any]:
    """The content of a snapshot (or a live build of one) as the screens read it."""
    head = snapshot.get("consultation", {})
    return {
        "journeys": snapshot.get("journeys", []),
        "vitals": snapshot.get("vitals", []),
        "diagnoses": snapshot.get("diagnoses", []),
        "procedures": snapshot.get("procedures", []),
        "prescription": snapshot.get("prescription"),
        "investigations": snapshot.get("investigations", []),
        "follow_up": snapshot.get("follow_up"),
        "billing_comment": head.get("billing_comment"),
        "allergies": head.get("allergies"),
    }


def _note_out(text: VoiceNoteText) -> dict[str, Any]:
    return {
        "number": text.number,
        "text": text.text,
        "source": text.source,
        "reviewed": text.reviewed,
        "saved_at": text.saved_at,
    }


def _notes_at(db: Session, consultation_id: int, numbers: dict[str, int] | None) -> dict[str, dict[str, Any]]:
    """Each notes field's text at the version number given (a snapshot's ``notes``); the current one of each
    field when ``numbers`` is None."""
    if numbers is None:
        numbers = notes.current_numbers(db, consultation_id)
    if not numbers:
        return {}
    found = db.execute(
        select(VoiceNote.field, VoiceNoteText)
        .join(VoiceNote, VoiceNote.id == VoiceNoteText.voice_note_id)
        .where(VoiceNote.consultation_id == consultation_id, VoiceNote.field.in_(list(numbers)))
    ).all()
    return {field: _note_out(text) for field, text in found if numbers.get(field) == text.number}


def _versions(db: Session, row: Consultation) -> list[dict[str, Any]]:
    found = list(
        db.scalars(
            select(ConsultationVersion)
            .where(
                ConsultationVersion.consultation_id == row.id,
                ConsultationVersion.organisation_id == row.organisation_id,
            )
            .order_by(ConsultationVersion.number.desc())
        )
    )
    names = _user_names(
        db, row.organisation_id, [v.submitted_by for v in found] + [v.reopened_by for v in found]
    )
    return [_version_head(v, names) for v in found]


def _version_head(v: ConsultationVersion, names: dict[int, str]) -> dict[str, Any]:
    return {
        "number": v.number,
        "submitted_by": v.submitted_by,
        "submitted_by_name": names.get(v.submitted_by) if v.submitted_by is not None else None,
        "submitted_at": v.submitted_at,
        "reopen_reason": v.reopen_reason,
        "reopened_by": v.reopened_by,
        "reopened_by_name": names.get(v.reopened_by) if v.reopened_by is not None else None,
        "reopened_at": v.reopened_at,
    }


def consultation(db: Session, actor: Actor, consultation_id: int) -> dict[str, Any]:
    """The consultation: its header, links and ``can`` flags, its content and notes (live for an editor, the
    latest submitted version for any other reader) and its versions. 404 for a consultation the actor may not
    read (another organisation's or branch's, another author's never-submitted draft)."""
    from app.modules.consultations.lifecycle import snapshot_of  # lifecycle imports notes, as this does

    row = _readable(db, actor, consultation_id)
    own = access.own_doctor_id(db, actor)
    editable = access.may_edit(actor, row, own)
    journeys_on = journey_access.enabled(db, row.organisation_id, row.branch_id)
    links = db.execute(
        select(ConsultationJourney.journey_id, ConsultationJourney.started_here)
        .where(ConsultationJourney.consultation_id == row.id, ConsultationJourney.is_active.is_(True))
        .order_by(ConsultationJourney.id)
    ).all()
    linked = {
        e["id"]: e for e in journey_entries(db, actor, ids=[j for j, _ in links], branch_id=row.branch_id)
    }
    linkable: list[dict[str, Any]] = []
    if editable and journeys_on:
        linkable = [
            entry
            for entry in journey_entries(db, actor, patient_id=row.patient_id, branch_id=row.branch_id)
            if entry["id"] not in linked
        ]
    doctor = db.scalar(select(Doctor.name).where(Doctor.id == row.doctor_id)) if row.doctor_id else None
    shown = access.last_submitted(db, row) if not editable else None
    view: dict[str, Any]
    if shown is None:
        content, note_texts = _content(snapshot_of(db, row)), _notes_at(db, row.id, None)
        view = {"source": "live", "number": None}
    else:
        content = _content(shown.snapshot)
        note_texts = _notes_at(db, row.id, shown.snapshot.get("notes", {}))
        view = {"source": "version", "number": shown.number}
    return {
        "consultation": {
            "id": row.id,
            "patient_id": row.patient_id,
            "visit_id": row.visit_id,
            "branch_id": row.branch_id,
            "doctor_id": row.doctor_id,
            "doctor": doctor,
            "consulted_on": row.consulted_on,
            "status": row.status,
            "submitted_version": row.submitted_version,
            "version": row.version,
            "journeys_enabled": journeys_on,
            "journeys": [
                {
                    "journey_id": jid,
                    "label": linked.get(jid, {}).get("label"),
                    "doctor": linked.get(jid, {}).get("doctor"),
                    "started_here": started_here,
                }
                for jid, started_here in links
            ],
            "linkable_journeys": linkable,
            "can": {
                "edit": editable,
                "reopen": row.status == rules.SUBMITTED and access.may_reopen(actor, row, own),
                "start_journey": editable and journeys_on and actor.can("journeys.create"),
                "print": row.submitted_version >= 1,
            },
        },
        "shown": view,
        "content": content,
        "notes": note_texts,
        "versions": _versions(db, row),
    }


def version(db: Session, actor: Actor, consultation_id: int, number: int) -> dict[str, Any]:
    """One submitted version of a consultation the actor may read, with who, when and why; 404 otherwise."""
    row = _readable(db, actor, consultation_id)
    found = access.last_submitted(db, row, number)
    if found is None:
        raise NotFound("Record not found.")
    names = _user_names(db, row.organisation_id, [found.submitted_by, found.reopened_by])
    return {
        "consultation_id": row.id,
        **_version_head(found, names),
        "content": _content(found.snapshot),
        "notes": _notes_at(db, row.id, found.snapshot.get("notes", {})),
    }


# --- The doctor queue (PRD #78 req. 1; REQ-CON-001; decision 2) ------------------------------------------


@dataclass(frozen=True)
class _Arrival:
    visited_at: datetime
    visit_id: int
    visit: Visit
    patient: Patient


def _day_bounds(day: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, zone)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def _active_journeys(
    db: Session, actor: Actor, branch_id: int, patient_ids: set[int]
) -> dict[int, list[dict[str, Any]]]:
    """Each patient's Active journeys at the branch that the user may see (labels under F-10's rule)."""
    if not patient_ids:
        return {}
    rows = db.execute(
        scoped(
            select(TreatmentJourney.id, TreatmentJourney.patient_id),
            TreatmentJourney,
            actor,
            branch_id=branch_id,
        )
        .where(
            TreatmentJourney.patient_id.in_(patient_ids),
            TreatmentJourney.status == journey_rules.ACTIVE,
            TreatmentJourney.is_active.is_(True),
        )
        .order_by(TreatmentJourney.start_date, TreatmentJourney.id)
    ).all()
    labels = journey_reads.labels(db, actor, {jid for jid, _ in rows})
    found: dict[int, list[dict[str, Any]]] = {}
    for jid, patient_id in rows:
        if jid in labels:
            found.setdefault(patient_id, []).append({"id": jid, "label": labels[jid]})
    return found


def _later_today(
    db: Session, actor: Actor, branch_id: int, doctor_id: int, today: date, zone: ZoneInfo, now: datetime
) -> list[dict[str, Any]]:
    rows = db.execute(
        scoped(select(Appointment, Patient).select_from(Appointment), Appointment, actor, branch_id=branch_id)
        .join(Patient, Patient.id == Appointment.patient_id)
        .where(
            Appointment.doctor_id == doctor_id,
            Appointment.local_date == today,
            Appointment.status == SCHEDULED,
            Appointment.is_active.is_(True),
            Patient.is_active.is_(True),
            Patient.closed_into_id.is_(None),
        )
        .order_by(Appointment.starts_at, Appointment.id)
    ).all()
    cutoffs = Cutoffs(db, actor.organisation_id)
    shown = [(a, p) for a, p in rows if not cutoffs.missed(a, now)]
    labels = journey_reads.labels(db, actor, {a.journey_id for a, _ in shown if a.journey_id is not None})
    return [
        {
            "appointment_id": a.id,
            "patient_id": p.id,
            "patient_number": p.patient_number,
            "full_name": p.full_name,
            "time": a.starts_at.astimezone(zone).strftime("%H:%M"),
            "journey_id": a.journey_id if a.journey_id in labels else None,
            "journey": labels.get(a.journey_id) if a.journey_id is not None else None,
        }
        for a, p in shown
    ]


def queue(db: Session, actor: Actor) -> dict[str, Any]:
    """The signed-in doctor's queue of today at the active clinic branch, with Later today."""
    branch = patients.active_clinic_branch(db, actor)
    org = actor.organisation_id
    zone = ZoneInfo(patients.branch_zone(db, org, branch.id))
    now = datetime.now(UTC)
    today = now.astimezone(zone).date()
    own = access.own_doctor_id(db, actor)
    answer: dict[str, Any] = {
        "linked_doctor": None,
        "branch_id": branch.id,
        "today": today,
        "items": [],
        "later_today": [],
        "counts": {"waiting": 0, "in_consultation": 0, "done": 0, "later_today": 0, "longest_wait": None},
    }
    if own is None:
        return answer
    name = db.scalar(select(Doctor.name).where(Doctor.id == own, Doctor.organisation_id == org))
    answer["linked_doctor"] = {"id": own, "name": name}
    start, end = _day_bounds(today, zone)
    arrivals = rules.queue_order(
        _Arrival(visit.visited_at, visit.id, visit, patient)
        for visit, patient in db.execute(
            scoped(select(Visit, Patient).select_from(Visit), Visit, actor, branch_id=branch.id)
            .join(Patient, Patient.id == Visit.patient_id)
            .where(
                Visit.doctor_id == own,
                Visit.is_active.is_(True),
                Visit.visited_at >= start,
                Visit.visited_at < end,
                Patient.organisation_id == org,
                Patient.is_active.is_(True),
                Patient.closed_into_id.is_(None),
            )
        ).tuples()
    )
    visit_ids = [a.visit_id for a in arrivals]
    consulted = {
        visit_id: (cid, status)
        for visit_id, cid, status in db.execute(
            select(Consultation.visit_id, Consultation.id, Consultation.status).where(
                Consultation.organisation_id == org,
                Consultation.visit_id.in_(visit_ids),
                Consultation.is_active.is_(True),
            )
        )
    }
    assessed = set(
        db.scalars(
            select(Assessment.visit_id).where(
                Assessment.organisation_id == org,
                Assessment.visit_id.in_(visit_ids),
                Assessment.is_active.is_(True),
            )
        )
    )
    journeys = _active_journeys(db, actor, branch.id, {a.patient.id for a in arrivals})
    items: list[dict[str, Any]] = []
    for a in arrivals:
        cid, status = consulted.get(a.visit_id, (None, None))
        shown = rules.queue_status(status)
        waited = max(0, int((now - a.visited_at).total_seconds() // 60)) if shown == rules.WAITING else None
        items.append(
            {
                "visit_id": a.visit_id,
                "visit_number": a.visit.visit_number,
                "patient_id": a.patient.id,
                "patient_number": a.patient.patient_number,
                "full_name": a.patient.full_name,
                "arrived_at": a.visited_at,
                "arrival_time": a.visited_at.astimezone(zone).strftime("%H:%M"),
                "waiting_minutes": waited,
                "journeys": journeys.get(a.patient.id, []),
                "assessment_done": a.visit_id in assessed,
                "consultation_id": cid,
                "status": shown,
            }
        )
    later = _later_today(db, actor, branch.id, own, today, zone, now)
    waits: list[int] = [i["waiting_minutes"] for i in items if i["waiting_minutes"] is not None]
    answer.update(
        items=items,
        later_today=later,
        counts={
            "waiting": sum(1 for i in items if i["status"] == rules.WAITING),
            "in_consultation": sum(1 for i in items if i["status"] == rules.IN_CONSULTATION),
            "done": sum(1 for i in items if i["status"] == rules.DONE),
            "later_today": len(later),
            "longest_wait": max(waits) if waits else None,
        },
    )
    return answer


# --- Earlier consultations and a journey's consultations (decision 4; AC-CON-03) -------------------------


def _links_journey(journey_id: int) -> Any:
    """The latest submitted version of the consultation names ``journey_id`` among its journeys."""
    latest = aliased(ConsultationVersion)
    return (
        exists()
        .where(
            latest.consultation_id == Consultation.id,
            latest.number == Consultation.submitted_version,
            latest.snapshot.contains({"journeys": [{"journey_id": journey_id}]}),
        )
        .correlate(Consultation)
    )


def _with_latest(query: Any) -> Any:
    return query.add_columns(ConsultationVersion).join(
        ConsultationVersion,
        (ConsultationVersion.consultation_id == Consultation.id)
        & (ConsultationVersion.number == Consultation.submitted_version),
    )


def _diagnosis_label(item: dict[str, Any]) -> str | None:
    return item.get("keyword") or item.get("text")


def patient_consultations(
    db: Session, actor: Actor, patient_id: int, *, journey_id: int | None = None, page: int = 1
) -> dict[str, Any]:
    """The patient's consultations at the user's branches submitted at least once, newest first, paged;
    only those of ``journey_id`` when given."""
    patients.get_visible(db, actor, patient_id)
    query = access.visible(db, actor).where(
        Consultation.patient_id == patient_id, Consultation.submitted_version >= 1
    )
    if journey_id is not None:
        query = query.where(_links_journey(journey_id))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    size = patients.page_size(db, actor)
    rows = db.execute(
        _with_latest(query)
        .order_by(Consultation.consulted_on.desc(), Consultation.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    items = []
    for row, latest in rows:
        snap = latest.snapshot
        items.append(
            {
                "id": row.id,
                "consulted_on": row.consulted_on,
                "branch_id": row.branch_id,
                "doctor_id": row.doctor_id,
                "doctor": snap.get("consultation", {}).get("doctor"),
                "status": row.status,
                "number": latest.number,
                "journeys": [
                    {"journey_id": j["journey_id"], "label": j.get("label")} for j in snap.get("journeys", [])
                ],
                "diagnoses": [_diagnosis_label(d) for d in snap.get("diagnoses", [])],
            }
        )
    return {"items": items, "page": page, "page_size": size, "total": total, "has_more": page * size < total}


def _own_items(snap: dict[str, Any], journey_id: int) -> dict[str, Any]:
    def tagged(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [i for i in items if i.get("journey_id") == journey_id]

    follow = snap.get("follow_up")
    return {
        "diagnoses": tagged(snap.get("diagnoses", [])),
        "procedures": tagged(snap.get("procedures", [])),
        "prescription_lines": tagged((snap.get("prescription") or {}).get("lines", [])),
        "investigations": tagged(snap.get("investigations", [])),
        "follow_up": follow if follow and follow.get("journey_id") == journey_id else None,
    }


def journey_consultations(db: Session, actor: Actor, journey_id: int) -> dict[str, Any]:
    """The consultations whose latest submitted version links the journey, newest first, each with only the
    items tagged to it (AC-CON-03). The journey must be one the user may see under F-10's rule (404)."""
    journey = db.scalar(
        journey_access.journeys(db, actor).where(
            TreatmentJourney.id == journey_id, TreatmentJourney.is_active.is_(True)
        )
    )
    if journey is None:
        raise NotFound("Record not found.")
    rows = db.execute(
        _with_latest(
            access.visible(db, actor).where(Consultation.submitted_version >= 1, _links_journey(journey.id))
        ).order_by(Consultation.consulted_on.desc(), Consultation.id.desc())
    ).all()
    return {
        "journey_id": journey.id,
        "items": [
            {
                "id": row.id,
                "consulted_on": row.consulted_on,
                "doctor_id": row.doctor_id,
                "doctor": latest.snapshot.get("consultation", {}).get("doctor"),
                "status": row.status,
                "number": latest.number,
                "submitted_at": latest.submitted_at,
                **_own_items(latest.snapshot, journey.id),
            }
            for row, latest in rows
        ],
    }


# --- The case sheet print data (REQ-PRT-001, §10.1.6) ------------------------------------------------------


def case_sheet(db: Session, actor: Actor, consultation_id: int, number: int | None = None) -> dict[str, Any]:
    """The print data of a submitted version (by default the latest): 409 ``consultation_not_submitted``
    before the first submit; 404 for a version that does not exist."""
    row = _readable(db, actor, consultation_id)
    if row.submitted_version < 1:
        raise Conflict(NOT_SUBMITTED, code="consultation_not_submitted")
    found = access.last_submitted(db, row, number)
    if found is None:
        raise NotFound("Record not found.")
    patient = db.scalar(patients.clinic_patients(actor).where(Patient.id == row.patient_id))
    if patient is None:
        raise NotFound("Record not found.")
    snap = found.snapshot
    head = snap.get("consultation", {})
    consulted_on = date.fromisoformat(head["consulted_on"]) if head.get("consulted_on") else row.consulted_on
    doctor = db.get(Doctor, row.doctor_id) if row.doctor_id is not None else None
    doctor_name = head.get("doctor") or (doctor.name if doctor is not None else None)
    gender = (
        db.scalar(select(Gender.name).where(Gender.id == patient.gender_id)) if patient.gender_id else None
    )
    note_texts = _notes_at(db, row.id, snap.get("notes", {}))

    def note(field: str) -> str | None:
        return note_texts[field]["text"] if field in note_texts else None

    prescription = snap.get("prescription") or {}
    return {
        "consultation_id": row.id,
        "number": found.number,
        "header": asdict(print_header(db, organisation_id=row.organisation_id, branch_id=row.branch_id)),
        "paper_size": paper_size(db, row.organisation_id, CASE_SHEET),
        "consulted_on": consulted_on,
        "patient": {
            "id": patient.id,
            "patient_number": patient.patient_number,
            "title": patient.title,
            "full_name": patient.full_name,
            "age": patient_rules.age_on(patient.date_of_birth, consulted_on),
            "gender": gender,
            "mobile": patient.mobile,
            "address": patient.address,
        },
        "doctor": {
            "name": doctor_name,
            "registration_number": doctor.registration_number if doctor is not None else None,
        },
        "clinical": {
            "complaints": note(rules.COMPLAINTS),
            "findings": note(rules.FINDINGS),
            "treatment_advised": note(rules.TREATMENT_ADVISED),
            "vitals": snap.get("vitals", []),
            "diagnoses": snap.get("diagnoses", []),
            "procedures": snap.get("procedures", []),
            "investigations": snap.get("investigations", []),
            "follow_up": snap.get("follow_up"),
        },
        "medicines": [
            {
                "medicine": line.get("medicine"),
                "unit": line.get("unit"),
                "dosage": line.get("dosage"),
                "days": line.get("days"),
                "remarks": line.get("remarks"),
            }
            for line in prescription.get("lines", [])
        ],
        "prescription_text": prescription.get("text"),
        "journeys": [j.get("label") for j in snap.get("journeys", [])],
        "allergies": head.get("allergies"),
        "footer": {"consultant": doctor_name},
    }


# --- The form's options and the medicine search (F-09-T2) ------------------------------------------

MEDICINES_SHOWN = 20


def _named(rows: Any) -> list[dict[str, Any]]:
    return [{"id": row.id, "name": row.name} for row in rows]


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """The values offered for new items (active, of the actor's organisation; inv#19), the follow-up kinds
    and units, whether journeys apply at the active branch, today on its clock and the ``can`` flags."""
    branch_id = actor.active_branch_id
    fields = masters.active_options(db, actor, "clinical-fields")
    return {
        "clinical_fields": [
            {
                "id": f.id,
                "label": f.label,
                "unit": f.unit,
                "field_type": f.field_type,
                "normal_range": f.normal_range,
                "required": f.required,
            }
            for f in fields
        ],
        "diagnosis_keywords": _named(masters.active_options(db, actor, "diagnosis-keywords")),
        "investigations": _named(masters.active_options(db, actor, "investigations")),
        "procedures": [
            {"id": p.id, "name": p.name, "default_sessions": p.default_sessions}
            for p in masters.active_options(db, actor, "treatments")
        ],
        "units": _named(masters.active_options(db, actor, "units")),
        "follow_up_kinds": list(rules.FOLLOW_UP_KINDS),
        "follow_up_units": list(rules.INTERVAL_UNITS),
        "journeys_enabled": (
            journey_access.enabled(db, actor.organisation_id, branch_id) if branch_id is not None else None
        ),
        "today": patients.branch_today(db, actor.organisation_id, branch_id)
        if branch_id is not None
        else None,
        "can": {"write": actor.can(access.WRITE), "add_keyword": actor.can(access.WRITE)},
    }


def search_medicines(db: Session, actor: Actor, q: str) -> dict[str, Any]:
    """Up to 20 active medicines of the organisation whose name or item code holds ``q`` (case ignored),
    with the active sale unit, default dosage and days the new line takes."""
    mdef = masters.get_master("medicines")
    needle = q.strip().lower()
    query = (
        scoped(select(Medicine, Unit.name).select_from(Medicine), Medicine, actor)
        .outerjoin(Unit, (Unit.id == Medicine.sale_unit_id) & Unit.is_active.is_(True))
        .where(*option_clauses(db, actor, mdef))
        .order_by(func.lower(Medicine.name), Medicine.id)
        .limit(MEDICINES_SHOWN)
    )
    if needle:
        query = query.where(
            or_(
                func.lower(Medicine.name).contains(needle, autoescape=True),
                func.lower(Medicine.item_code).contains(needle, autoescape=True),
            )
        )
    return {
        "medicines": [
            {
                "id": medicine.id,
                "name": medicine.name,
                "item_code": medicine.item_code,
                "unit_id": medicine.sale_unit_id if unit is not None else None,
                "unit": unit,
                "dosage": medicine.default_dosage,
                "days": medicine.default_days if medicine.default_days else None,
            }
            for medicine, unit in db.execute(query)
        ]
    }
