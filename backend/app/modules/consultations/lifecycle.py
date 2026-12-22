"""Submit, lock, versions and reopen of a consultation (F-09-T4; Master PRD F-09-T03; PRD #78 req. 5, 10, 14;
BR-CON-018; AC-CON-02; tech spec #78 §Architecture (submit, lock, reopen and versions; Integrity),
§Contracts (submit and reopen routes); Open architecture decisions 1, 5, 7, 10, 14).

- *Submit*: the lock order is the patient row, the consultation row ``FOR UPDATE``
  (``access.locked_for_write``) and the linked journeys ``FOR SHARE``; then ``check_version`` (409
  ``stale_record``), the own rule (``access.ensure_editable``: 403 ``not_your_patient``, 409
  ``consultation_locked``), the patient open (409 ``patient_closed``, ``patient_inactive``) and
  ``rules.submit_problems`` (422 ``journey_required`` where journeys are on, AC-CON-02;
  ``follow_up_required``, decision 5; ``required`` naming the clinical field). ``snapshot_of`` builds the
  full content and version n+1 is inserted with who and when and, after a reopen, its reason, who and
  when; the consultation becomes ``submitted`` and its reopen columns are cleared. A note save takes the
  consultation row ``FOR SHARE``, so a racing note either lands before the snapshot (the submit waits for
  it) or is refused once the submit committed (409 ``consultation_locked``).
- *Reopen*: a reason is required (422 ``required``); ``check_version`` comes first, so the second of two
  simultaneous reopens answers ``stale_record``; only a submitted consultation (409
  ``consultation_not_submitted``); ``access.may_reopen`` (403 ``amend_not_allowed``: the author with
  ``consultations.amend`` or a holder of ``consultations.amend_all``).
- *Versions are snapshots* (decision 10): append-only, never changed. A snapshot holds every active item
  with its stable id, its journey and the master labels as they are at the submit, the acted-on marks, and
  each notes field's current version number (the texts keep one home in ``voice_note_text``; a field with
  no version is left out). An acted-on item's free-text edit made while reopened is therefore in version
  n+1 only (decision 14; ``rules.amend_check`` still refuses its removal or identity change at the save).
- Write answers carry ids, numbers, status and ``version`` only: ``run_once`` stores them (inv#21). The
  snapshot and the reopen reason are masked in the audit row (``__audit_masked__``).
"""

from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.versioning import check_version
from app.modules.consultations import access, notes, rules
from app.modules.consultations.models import (
    Consultation,
    ConsultationDiagnosis,
    ConsultationJourney,
    ConsultationProcedure,
    ConsultationVersion,
    ConsultationVital,
    FollowUp,
    InvestigationOrder,
    Prescription,
    PrescriptionLine,
)
from app.modules.consultations.schemas import ReopenIn, VersionIn
from app.modules.followups import hooks as follow_up_hooks
from app.modules.journeys import access as journey_access
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters import service as masters
from app.modules.masters.models.clinical import ClinicalField, DiagnosisKeyword, Investigation
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.pharmacy import Medicine, Unit
from app.modules.masters.models.treatments import ProcedureMaster, TreatmentCategory
from app.modules.patients import service as patients
from app.modules.patients.models import Patient

SNAPSHOT_SCHEMA = 1
FIELDS_KEY = "clinical-fields"
MESSAGES = {
    "journey_required": "Link at least one treatment journey before submitting.",
    "follow_up_required": "Record the follow-up: a date, an interval or not required.",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _json(value: Any) -> Any:
    """A value as the snapshot stores it: dates and times as ISO text, decimals as exact text."""
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _labels(db: Session, model: Any, column: Any, ids: Iterable[int | None]) -> dict[int, Any]:
    """Master labels of ``ids`` as they are now, inactive values included (an item keeps its value)."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {
        row_id: label for row_id, label in db.execute(select(model.id, column).where(model.id.in_(wanted)))
    }


def _active(db: Session, model: Any, consultation_id: int) -> list[Any]:
    order = [model.sort_order, model.id] if hasattr(model, "sort_order") else [model.id]
    return list(
        db.scalars(
            select(model)
            .where(model.consultation_id == consultation_id, model.is_active.is_(True))
            .order_by(*order)
        )
    )


def _links(db: Session, consultation_id: int) -> list[tuple[int, bool]]:
    found = db.execute(
        select(ConsultationJourney.journey_id, ConsultationJourney.started_here)
        .where(
            ConsultationJourney.consultation_id == consultation_id,
            ConsultationJourney.is_active.is_(True),
        )
        .order_by(ConsultationJourney.id)
    )
    return [(journey_id, started_here) for journey_id, started_here in found]


def _journeys(db: Session, ids: list[int]) -> dict[int, tuple[str | None, str | None]]:
    """Each linked journey's label (treatment, else category) and treating doctor, as they are now."""
    if not ids:
        return {}
    found = db.execute(
        select(TreatmentJourney.id, ProcedureMaster.name, TreatmentCategory.name, Doctor.name)
        .select_from(TreatmentJourney)
        .outerjoin(TreatmentCategory, TreatmentCategory.id == TreatmentJourney.treatment_category_id)
        .outerjoin(ProcedureMaster, ProcedureMaster.id == TreatmentJourney.treatment_id)
        .outerjoin(Doctor, Doctor.id == TreatmentJourney.doctor_id)
        .where(TreatmentJourney.id.in_(ids))
    )
    return {jid: (treatment or category, doctor) for jid, treatment, category, doctor in found}


def _lines(db: Session, prescription: Prescription | None) -> list[PrescriptionLine]:
    if prescription is None:
        return []
    return list(
        db.scalars(
            select(PrescriptionLine)
            .where(PrescriptionLine.prescription_id == prescription.id, PrescriptionLine.is_active.is_(True))
            .order_by(PrescriptionLine.sort_order, PrescriptionLine.id)
        )
    )


def snapshot_of(db: Session, row: Consultation) -> dict[str, Any]:
    """The full content of the consultation as a version stores it (schema version 1); the one builder."""
    links = _links(db, row.id)
    journeys = _journeys(db, [jid for jid, _ in links])
    vitals = _active(db, ConsultationVital, row.id)
    fields = {
        f.id: f
        for f in db.scalars(
            select(ClinicalField).where(ClinicalField.id.in_([v.clinical_field_id for v in vitals]))
        )
    }
    diagnoses = _active(db, ConsultationDiagnosis, row.id)
    keywords = _labels(
        db, DiagnosisKeyword, DiagnosisKeyword.name, (d.diagnosis_keyword_id for d in diagnoses)
    )
    procedures = _active(db, ConsultationProcedure, row.id)
    procedure_names = _labels(
        db, ProcedureMaster, ProcedureMaster.name, (p.procedure_master_id for p in procedures)
    )
    prescription = db.scalar(
        select(Prescription).where(Prescription.consultation_id == row.id, Prescription.is_active.is_(True))
    )
    lines = _lines(db, prescription)
    medicines = _labels(db, Medicine, Medicine.name, (line.medicine_id for line in lines))
    units = _labels(db, Unit, Unit.name, (line.unit_id for line in lines))
    investigations = _active(db, InvestigationOrder, row.id)
    investigation_names = _labels(
        db, Investigation, Investigation.name, (i.investigation_id for i in investigations)
    )
    follow = db.scalar(
        select(FollowUp).where(FollowUp.consultation_id == row.id, FollowUp.is_active.is_(True))
    )
    doctor = db.scalar(select(Doctor.name).where(Doctor.id == row.doctor_id)) if row.doctor_id else None
    return {
        "schema": SNAPSHOT_SCHEMA,
        "consultation": {
            "id": row.id,
            "patient_id": row.patient_id,
            "visit_id": row.visit_id,
            "branch_id": row.branch_id,
            "doctor_id": row.doctor_id,
            "doctor": doctor,
            "consulted_on": _json(row.consulted_on),
            "billing_comment": row.billing_comment,
            "allergies": row.allergies,
        },
        "journeys": [
            {
                "journey_id": jid,
                "label": journeys.get(jid, (None, None))[0],
                "doctor": journeys.get(jid, (None, None))[1],
                "started_here": started_here,
            }
            for jid, started_here in links
        ],
        "vitals": [
            {
                "id": v.id,
                "clinical_field_id": v.clinical_field_id,
                "label": fields[v.clinical_field_id].label if v.clinical_field_id in fields else None,
                "unit": fields[v.clinical_field_id].unit if v.clinical_field_id in fields else None,
                "value_number": _json(v.value_number),
                "value_text": v.value_text,
            }
            for v in vitals
        ],
        "diagnoses": [
            {
                "id": d.id,
                "diagnosis_keyword_id": d.diagnosis_keyword_id,
                "keyword": keywords.get(d.diagnosis_keyword_id),
                "text": d.text,
                "journey_id": d.journey_id,
            }
            for d in diagnoses
        ],
        "procedures": [
            {
                "id": p.id,
                "procedure_master_id": p.procedure_master_id,
                "procedure": procedure_names.get(p.procedure_master_id),
                "journey_id": p.journey_id,
                "instructions": p.instructions,
                "planned_sessions": p.planned_sessions,
                "planned_on": _json(p.planned_on),
                "planned_time": _json(p.planned_time),
                "acted_on_at": _json(p.acted_on_at),
                "acted_on_kind": p.acted_on_kind,
            }
            for p in procedures
        ],
        "prescription": (
            {
                "id": prescription.id,
                "text": prescription.text,
                "lines": [
                    {
                        "id": line.id,
                        "medicine_id": line.medicine_id,
                        "medicine": medicines.get(line.medicine_id),
                        "unit_id": line.unit_id,
                        "unit": units.get(line.unit_id) if line.unit_id is not None else None,
                        "dosage": line.dosage,
                        "days": line.days,
                        "remarks": line.remarks,
                        "journey_id": line.journey_id,
                        "acted_on_at": _json(line.acted_on_at),
                        "acted_on_kind": line.acted_on_kind,
                    }
                    for line in lines
                ],
            }
            if prescription is not None
            else None
        ),
        "investigations": [
            {
                "id": i.id,
                "investigation_id": i.investigation_id,
                "investigation": investigation_names.get(i.investigation_id),
                "journey_id": i.journey_id,
                "remarks": i.remarks,
            }
            for i in investigations
        ],
        "follow_up": (
            {
                "id": follow.id,
                "kind": follow.kind,
                "due_on": _json(follow.due_on),
                "interval_count": follow.interval_count,
                "interval_unit": follow.interval_unit,
                "journey_id": follow.journey_id,
            }
            if follow is not None
            else None
        ),
        "notes": notes.current_numbers(db, row.id),
    }


def _check_submit(db: Session, actor: Actor, row: Consultation, links: list[tuple[int, bool]]) -> None:
    """What a submit needs (``rules.submit_problems``): 422 naming the first problem."""
    journeys_on = journey_access.enabled(db, row.organisation_id, row.branch_id)
    follow_kind = db.scalar(
        select(FollowUp.kind).where(FollowUp.consultation_id == row.id, FollowUp.is_active.is_(True))
    )
    filled = frozenset(v.clinical_field_id for v in _active(db, ConsultationVital, row.id))
    required = {f.id: f.label for f in masters.active_options(db, actor, FIELDS_KEY) if f.required}
    draft = rules.SubmitDraft(journey_count=len(links), follow_up_kind=follow_kind, filled_fields=filled)
    for problem in rules.submit_problems(draft, journeys_on, required):
        if problem.code == "required":
            raise AppError(
                f"{required[problem.item]} is required before submitting.",
                code="required",
                status_code=422,
                field=problem.field,
            )
        raise AppError(MESSAGES[problem.code], code=problem.code, status_code=422, field=problem.field)


def submit(db: Session, actor: Actor, consultation_id: int, body: VersionIn) -> dict[str, Any]:
    """Submit a draft or reopened consultation: lock it and record version n+1; 201 ``{id, number, status,
    version}``."""
    row = access.locked_for_write(db, actor, consultation_id)
    check_version(row, body.version)
    access.ensure_editable(db, actor, row)
    patient = db.get(Patient, row.patient_id)
    if patient is None:
        raise NotFound("Record not found.")
    patients.check_open(patient)
    links = _links(db, row.id)
    if links:  # the linked journeys stay as they are while the version names them (after the row)
        db.execute(
            select(TreatmentJourney.id)
            .where(TreatmentJourney.id.in_([jid for jid, _ in links]))
            .order_by(TreatmentJourney.id)
            .with_for_update(read=True)
        )
    _check_submit(db, actor, row, links)
    number = row.submitted_version + 1
    db.add(
        ConsultationVersion(
            organisation_id=row.organisation_id,
            branch_id=row.branch_id,
            consultation_id=row.id,
            number=number,
            submitted_by=actor.user_id,
            submitted_at=_now(),
            reopen_reason=row.reopen_reason,
            reopened_by=row.reopened_by,
            reopened_at=row.reopened_at,
            snapshot=snapshot_of(db, row),
        )
    )
    row.status = rules.SUBMITTED
    row.submitted_version = number
    row.reopen_reason = row.reopened_by = row.reopened_at = None
    db.flush()
    # F-16 (decision 7910169204 on #106, scope 1): the follow-up list takes the submitted date and
    # treatment now, in this transaction; a reopened consultation changed nothing on it until here.
    follow_up_hooks.on_submitted(db, row)
    return {"id": row.id, "number": number, "status": row.status, "version": row.version}


def reopen(db: Session, actor: Actor, consultation_id: int, body: ReopenIn) -> dict[str, Any]:
    """Reopen a submitted consultation with a reason; ``{id, status, version}``."""
    reason = body.reason.strip() if body.reason is not None else ""
    if not reason:
        raise AppError("A reason is required to reopen.", code="required", status_code=422, field="reason")
    row = access.locked_for_write(db, actor, consultation_id)
    check_version(row, body.version)
    if row.status != rules.SUBMITTED:
        raise Conflict("Only a submitted consultation can be reopened.", code="consultation_not_submitted")
    if not access.may_reopen(actor, row, access.own_doctor_id(db, actor)):
        raise Forbidden(
            "Only the consultation's doctor or an administrator can reopen it.", code="amend_not_allowed"
        )
    row.status = rules.REOPENED
    row.reopen_reason = reason
    row.reopened_by = actor.user_id
    row.reopened_at = _now()
    db.flush()
    return {"id": row.id, "status": row.status, "version": row.version}
