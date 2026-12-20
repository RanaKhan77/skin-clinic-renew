"""Consultation writes of F-09-T1: start, journey links, a journey started from the consultation and the
inline diagnosis keyword (Master PRD F-09-T01, part of F-09-T02; PRD #78 req. 3, 5, 13, 14; REQ-CON-003,
REQ-CON-004; BR-CON-016; D-09, D-33; AC-CON-04; tech spec #78 §Architecture; Open architecture decisions
3, 6, 7, 8), and F-09-T2's whole-draft save.

- *Start* (decision 3): at the actor's active clinic branch (409 ``outside_location``), a visit the
  actor may see (404), its patient locked and read afresh and open (409 ``patient_closed``,
  ``patient_inactive``), the visit at the active branch and dated today on the branch clock (409
  ``visit_not_today``), the visit's doctor linked to the actor (403 ``not_your_patient``). A visit holds
  one active consultation: a repeated or simultaneous start returns it (``created`` false, answered
  200); the second of two simultaneous starts waits on the patient row and finds the first, and
  ``uq_consultation_visit`` is the backstop. Allergies are copied from the patient's latest submitted
  consultation at the actor's branches (decision 8).
- *Link* (decision 6): any Active journey of the consultation's patient at the consultation's branch,
  whoever its treating doctor is, read through ``scoped`` (not F-10's own-journey rule) and locked
  ``FOR SHARE`` after the consultation row; another patient's, branch's or organisation's answers 404, an
  On hold, Completed or Discontinued one 409 ``journey_not_active``. Refused while journeys are switched
  off at the branch (409 ``journeys_disabled``; decision 7). *Unlink* is refused while an active item is
  tagged to the journey (409 ``journey_has_items``).
- *Start a journey*: also needs ``journeys.create`` (403), calls F-10's ``journeys.service.start`` with
  ``origin="consultation"`` in the same transaction and links the new journey; F-10's refusals pass
  through.
- *Save* (F-09-T2; PRD #78 req. 4 to 9; decisions 5, 7, 14): the whole editable content in one request
  from the copy of ``version``: vitals, diagnoses, procedure recommendations, the prescription text and
  lines, investigations, the follow-up, the billing comment and allergies. Items with an ``id`` change
  in place, new ones are added (with the master's defaults), the rest are deactivated; every new or
  changed item names an active master value (422 ``invalid_value``, inv#19) and one of the
  consultation's journey links (422 ``journey_required`` or ``invalid_value``); an item acted on
  downstream is never removed and its identity fields never change (409 ``item_acted_on``). Every check
  runs before the first write.
- Every change to the consultation checks ``version`` (409 ``stale_record``, inv#11), the own rule
  (``access.ensure_editable``) and moves the consultation's ``version``. Writes run in the caller's
  transaction; the route (``run_once``) commits. Answers carry ids, status and ``version`` only, never
  clinical text (the idempotency store keeps them; inv#21). Nothing is deleted (inv#5).
"""

from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.consultations import access, rules
from app.modules.consultations.models import (
    Consultation,
    ConsultationDiagnosis,
    ConsultationJourney,
    ConsultationProcedure,
    ConsultationVital,
    FollowUp,
    InvestigationOrder,
    Prescription,
    PrescriptionLine,
)
from app.modules.consultations.schemas import (
    KeywordIn,
    LinkIn,
    SaveIn,
    StartIn,
    StartJourneyIn,
    VersionIn,
)
from app.modules.journeys import access as journey_access
from app.modules.journeys import rules as journey_rules
from app.modules.journeys import service as journeys
from app.modules.journeys.models import TreatmentJourney
from app.modules.journeys.schemas import StartIn as JourneyStartIn
from app.modules.masters import service as masters
from app.modules.masters.framework import option_clauses
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.patients.models import Patient, Visit

OUTSIDE_LOCATION = "Consultations are recorded at clinic branches only."
JOURNEYS_CREATE = "journeys.create"
KEYWORDS = "diagnosis-keywords"


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


def _clinic_branch(db: Session, actor: Actor) -> Branch:
    try:
        return patients.active_clinic_branch(db, actor)
    except Conflict as exc:
        if exc.code == "outside_location":
            raise Conflict(OUTSIDE_LOCATION, code="outside_location") from None
        raise


def touch(row: Consultation) -> None:
    """Move the consultation's ``version`` with a change to its links or items (inv#11)."""
    row.updated_at = func.now()


def consultation_out(row: Consultation) -> dict[str, Any]:
    """A consultation in a write answer: ids, date, status and ``version`` only (inv#21)."""
    return {
        "id": row.id,
        "visit_id": row.visit_id,
        "patient_id": row.patient_id,
        "doctor_id": row.doctor_id,
        "consulted_on": row.consulted_on,
        "status": row.status,
        "version": row.version,
    }


def _short(row: Consultation) -> dict[str, Any]:
    return {"id": row.id, "version": row.version}


# --- Start (PRD #78 req. 3; decisions 3 and 8) ------------------------------------------------------


def _visit(db: Session, actor: Actor, visit_id: int | None) -> Visit:
    if visit_id is None:
        raise _required("visit_id", "The visit")
    visit = db.scalar(
        scoped(select(Visit), Visit, actor).where(Visit.id == visit_id, Visit.is_active.is_(True))
    )
    if visit is None:
        raise NotFound("Record not found.")
    return visit


def _active_of_visit(db: Session, visit_id: int) -> Consultation | None:
    return db.scalar(
        select(Consultation).where(Consultation.visit_id == visit_id, Consultation.is_active.is_(True))
    )


def _latest_allergies(db: Session, actor: Actor, patient_id: int) -> str | None:
    """The allergies of the patient's latest submitted consultation at the actor's branches (decision 8)."""
    return db.scalar(
        scoped(select(Consultation.allergies), Consultation, actor)
        .where(
            Consultation.patient_id == patient_id,
            Consultation.is_active.is_(True),
            Consultation.submitted_version >= 1,
        )
        .order_by(Consultation.consulted_on.desc(), Consultation.id.desc())
        .limit(1)
    )


def start(db: Session, actor: Actor, body: StartIn) -> dict[str, Any]:
    """Start the consultation of today's visit of the actor's own doctor, or return the one it has:
    ``{consultation, created}`` (the route answers 201 when created, else 200)."""
    branch = _clinic_branch(db, actor)
    visit = _visit(db, actor, body.visit_id)
    patient = patients.lock_patients(db, actor, {visit.patient_id}).get(visit.patient_id)
    if patient is None:
        raise NotFound("Record not found.")
    patients.check_open(patient)
    zone = ZoneInfo(patients.branch_zone(db, branch.organisation_id, branch.id))
    today = patients.branch_today(db, branch.organisation_id, branch.id)
    consulted_on = visit.visited_at.astimezone(zone).date()
    if visit.branch_id != branch.id or consulted_on != today:
        raise Conflict(
            "A consultation is started on the patient's visit today at this branch.",
            code="visit_not_today",
            field="visit_id",
        )
    own = access.own_doctor_id(db, actor)
    if own is None or visit.doctor_id != own:
        raise Forbidden("Only the visit's doctor can start its consultation.", code="not_your_patient")
    existing = _active_of_visit(db, visit.id)
    if existing is not None:
        return {"consultation": consultation_out(existing), "created": False}
    row = Consultation(
        organisation_id=actor.organisation_id,
        branch_id=visit.branch_id,
        patient_id=visit.patient_id,
        visit_id=visit.id,
        doctor_id=visit.doctor_id,
        consulted_on=consulted_on,
        status=rules.DRAFT,
        origin=rules.CLINIC,
        allergies=_latest_allergies(db, actor, visit.patient_id),
    )
    try:
        with db.begin_nested():  # a start that slipped past the check meets uq_consultation_visit
            db.add(row)
            db.flush()
    except IntegrityError:
        existing = _active_of_visit(db, visit.id)
        if existing is None:
            raise
        return {"consultation": consultation_out(existing), "created": False}
    return {"consultation": consultation_out(row), "created": True}


# --- Journeys (PRD #78 req. 5; decisions 6 and 7) ---------------------------------------------------


def tagged_items(db: Session, consultation_id: int) -> list[rules.Tagged]:
    """Every active item of the consultation that carries a journey (D-33), for the tagging rule: diagnoses,
    procedures, prescription lines, investigations and a follow-up with a date or an interval."""
    found: list[rules.Tagged] = []
    for kind, model in (
        (rules.DIAGNOSIS, ConsultationDiagnosis),
        (rules.PROCEDURE, ConsultationProcedure),
        (rules.INVESTIGATION, InvestigationOrder),
    ):
        rows = db.execute(
            select(model.id, model.journey_id).where(
                model.consultation_id == consultation_id, model.is_active.is_(True)
            )
        )
        found.extend(rules.Tagged(kind, item_id, journey_id) for item_id, journey_id in rows)
    # A follow-up "not required" carries no journey and is not tagged (VR-030).
    follow_ups = db.execute(
        select(FollowUp.id, FollowUp.journey_id).where(
            FollowUp.consultation_id == consultation_id,
            FollowUp.is_active.is_(True),
            FollowUp.kind != rules.FOLLOW_UP_NOT_REQUIRED,
        )
    )
    found.extend(rules.Tagged(rules.FOLLOW_UP, item_id, journey_id) for item_id, journey_id in follow_ups)
    lines = db.execute(
        select(PrescriptionLine.id, PrescriptionLine.journey_id)
        .join(Prescription, Prescription.id == PrescriptionLine.prescription_id)
        .where(
            Prescription.consultation_id == consultation_id,
            Prescription.is_active.is_(True),
            PrescriptionLine.is_active.is_(True),
        )
    )
    found.extend(rules.Tagged(rules.PRESCRIPTION_LINE, item_id, journey_id) for item_id, journey_id in lines)
    return found


def linked_journey_ids(db: Session, consultation_id: int) -> list[int]:
    return list(
        db.scalars(
            select(ConsultationJourney.journey_id)
            .where(
                ConsultationJourney.consultation_id == consultation_id,
                ConsultationJourney.is_active.is_(True),
            )
            .order_by(ConsultationJourney.id)
        )
    )


def _ensure_journeys_on(db: Session, row: Consultation) -> None:
    if not journey_access.enabled(db, row.organisation_id, row.branch_id):
        raise Conflict(journey_access.DISABLED, code="journeys_disabled", field="journey_id")


def _linkable_journey(
    db: Session, actor: Actor, row: Consultation, journey_id: int | None
) -> TreatmentJourney:
    """A journey the consultation may link, locked ``FOR SHARE`` (decision 6: whoever its doctor is)."""
    if journey_id is None:
        raise _required("journey_id", "The journey")
    journey = db.scalar(
        scoped(select(TreatmentJourney), TreatmentJourney, actor)
        .where(TreatmentJourney.id == journey_id)
        .with_for_update(of=TreatmentJourney, read=True)
        .execution_options(populate_existing=True)
    )
    problem = rules.linkable(journey, row.patient_id, row.branch_id)
    if problem == "not_found" or journey is None:
        raise NotFound("Record not found.")
    if problem is not None:
        label = journey_rules.STATUS_LABELS.get(journey.status, journey.status)
        raise Conflict(
            f"This journey is {label.lower()}; only an Active journey can be linked.",
            code="journey_not_active",
            field="journey_id",
            details={"status": journey.status},
        )
    return journey


def _add_link(db: Session, row: Consultation, journey_id: int, *, started_here: bool) -> None:
    db.add(
        ConsultationJourney(
            organisation_id=row.organisation_id,
            branch_id=row.branch_id,
            consultation_id=row.id,
            journey_id=journey_id,
            started_here=started_here,
        )
    )
    touch(row)
    db.flush()


def link(db: Session, actor: Actor, consultation_id: int, body: LinkIn) -> dict[str, Any]:
    """Link an Active journey of the patient at the consultation's branch; 201 ``{consultation,
    journey_id}``. A journey already linked is answered as linked, without a second link."""
    row = access.locked_for_write(db, actor, consultation_id)
    check_version(row, body.version)
    access.ensure_editable(db, actor, row)
    _ensure_journeys_on(db, row)
    journey = _linkable_journey(db, actor, row, body.journey_id)
    if journey.id not in linked_journey_ids(db, row.id):
        _add_link(db, row, journey.id, started_here=False)
    return {"consultation": _short(row), "journey_id": journey.id}


def unlink(
    db: Session, actor: Actor, consultation_id: int, journey_id: int, body: VersionIn
) -> dict[str, Any]:
    """Remove a journey link (deactivated, never deleted), refused while an item carries the journey."""
    row = access.locked_for_write(db, actor, consultation_id)
    check_version(row, body.version)
    access.ensure_editable(db, actor, row)
    found = db.scalar(
        select(ConsultationJourney).where(
            ConsultationJourney.consultation_id == row.id,
            ConsultationJourney.journey_id == journey_id,
            ConsultationJourney.is_active.is_(True),
        )
    )
    if found is None:
        raise NotFound("Record not found.")
    if rules.unlink_blocked(journey_id, tagged_items(db, row.id)):
        raise Conflict(
            "Items of this consultation are recorded under this journey. Move or remove them first.",
            code="journey_has_items",
            field="journey_id",
        )
    found.is_active = False
    touch(row)
    db.flush()
    return {"consultation": _short(row)}


def start_journey(db: Session, actor: Actor, consultation_id: int, body: StartJourneyIn) -> dict[str, Any]:
    """Start a journey for the consultation's patient through F-10's start (origin ``consultation``) and
    link it; 201 ``{consultation, journey}``."""
    row = access.locked_for_write(db, actor, consultation_id)
    check_version(row, body.version)
    access.ensure_editable(db, actor, row)
    if not actor.can(JOURNEYS_CREATE):
        raise Forbidden("You do not have permission to start a journey.")
    if actor.active_branch_id != row.branch_id:
        raise Conflict(
            "Switch to the consultation's branch to start a journey from it.",
            code="branch_mismatch",
        )
    started = journeys.start(
        db,
        actor,
        JourneyStartIn(
            patient_id=row.patient_id,
            treatment_category_id=body.treatment_category_id,
            treatment_id=body.treatment_id,
            doctor_id=body.doctor_id if body.doctor_id is not None else row.doctor_id,
            start_date=body.start_date,
            planned_sessions=body.planned_sessions,
        ),
        origin=journey_rules.CONSULTATION,
    )
    _add_link(db, row, started["journey"]["id"], started_here=True)
    return {"consultation": _short(row), "journey": started["journey"]}


# --- The inline diagnosis keyword (AC-CON-04; Open architecture decision 13) -----------------------


def add_keyword(db: Session, actor: Actor, body: KeywordIn) -> dict[str, Any]:
    """Add a diagnosis keyword from the consultation (or return the active one of that name); offered to
    every doctor from the next read. ``{keyword, created}``."""
    record, created = masters.add_inline(db, actor, KEYWORDS, {"name": body.name})
    return {"keyword": {"id": record["id"], "name": record["values"]["name"]}, "created": created}


# --- The whole-draft save (F-09-T2; PRD #78 req. 4 to 9; VR-023 to VR-031; decisions 5, 7, 8, 14) ------

# The masters an item names (key of the F-04 catalogue), for the active check (inv#19).
FIELDS_KEY, PROCEDURES_KEY, MEDICINES_KEY, UNITS_KEY, INVESTIGATIONS_KEY = (
    "clinical-fields", "treatments", "medicines", "units", "investigations"
)  # fmt: skip
ACTED_ON = {
    "removed": "This item was already acted on (confirmed or dispensed) and cannot be removed.",
    "changed": "This item was already acted on (confirmed or dispensed); only its notes can change.",
}


def _invalid(field: str, message: str) -> AppError:
    return AppError(message, code="invalid_value", status_code=422, field=field)


def _text(value: str | None) -> str | None:
    """Free text as stored: an empty or blank value is no value."""
    return value if value is not None and value.strip() else None


def _active_rows(db: Session, actor: Actor, key: str, ids: set[int]) -> dict[int, Any]:
    """The rows of master ``key`` among ``ids`` offered for a new record: the actor's organisation, active
    and meeting the master's own rule (inv#19). Another organisation's row is not found, like a missing
    one."""
    if not ids:
        return {}
    mdef = masters.get_master(key)
    model = mdef.model
    query = scoped(select(model), model, actor).where(*option_clauses(db, actor, mdef), model.id.in_(ids))
    return {found.id: found for found in db.scalars(query)}


@dataclass
class _Kind:
    """One kind of tagged item in a save: where it sits in the request, its model, the payload fields
    compared with the live rows and the master each item names."""

    path: str
    model: Any
    fields: tuple[str, ...]
    master_field: str
    master_key: str
    identity: tuple[str, ...] = ()


DIAGNOSES = _Kind(
    "diagnoses",
    ConsultationDiagnosis,
    ("diagnosis_keyword_id", "text", "journey_id"),
    "diagnosis_keyword_id",
    KEYWORDS,
)
PROCEDURES = _Kind(
    "procedures",
    ConsultationProcedure,
    ("procedure_master_id", "journey_id", "instructions", "planned_sessions", "planned_on", "planned_time"),
    "procedure_master_id",
    PROCEDURES_KEY,
    rules.PROCEDURE_IDENTITY,
)
LINES = _Kind(
    "prescription.lines",
    PrescriptionLine,
    ("medicine_id", "journey_id", "unit_id", "dosage", "days", "remarks"),
    "medicine_id",
    MEDICINES_KEY,
    rules.PRESCRIPTION_LINE_IDENTITY,
)
INVESTIGATIONS = _Kind(
    "investigations", InvestigationOrder, ("investigation_id", "journey_id", "remarks"), "investigation_id",
    INVESTIGATIONS_KEY,
)  # fmt: skip
TEXT_FIELDS = ("text", "instructions", "dosage", "remarks")


@dataclass
class _Planned:
    """A kind's plan, checked and ready to apply: the live rows, the plan, the payload items by position
    and the master rows the new or changed items name."""

    kind: _Kind
    current: dict[int, Any]
    plan: rules.Plan
    items: list[dict[str, Any]]
    masters: dict[int, Any] = field(default_factory=dict)


def _payload(item: Any) -> dict[str, Any]:
    data: dict[str, Any] = item.model_dump(exclude={"id"})
    for name in TEXT_FIELDS:
        if name in data:
            data[name] = _text(data[name])
    if item.id is not None:
        data["id"] = item.id
    return data


def _plan(db: Session, actor: Actor, kind: _Kind, rows: list[Any], payload: list[Any]) -> _Planned:
    """Plan one kind (keep, change, add, deactivate; ``rules.plan_items``), check the master of every new
    or changed item is active (inv#19) and the acted-on rule (``rules.amend_check``, decision 14)."""
    current = {row.id: row for row in rows}
    items = [_payload(item) for item in payload]
    plan, problems = rules.plan_items(
        {row.id: {name: getattr(row, name) for name in kind.fields} for row in rows}, items, kind=kind.path
    )
    for problem in problems:
        raise _invalid(f"{kind.path}.{problem.item}.id", "This item is not part of the consultation.")
    acted = {row.id for row in rows if row.acted_on_at is not None} if kind.identity else set()
    for problem in rules.amend_check(plan, acted, kind.identity, kind=kind.path):
        raise Conflict(
            ACTED_ON["changed" if problem.field else "removed"],
            code="item_acted_on",
            field=problem.field,
            details={"kind": kind.path, "item": problem.item},
        )
    named: dict[int, int] = {}  # position -> master id that must be active
    for position, item in enumerate(items):
        changed = plan.change.get(item["id"], {}) if "id" in item else item
        if kind.master_field in changed and changed[kind.master_field] is not None:
            named[position] = changed[kind.master_field]
        elif item.get(kind.master_field) is None and kind is not DIAGNOSES:
            raise _required(f"{kind.path}.{position}.{kind.master_field}", "The item")
    found = _active_rows(db, actor, kind.master_key, set(named.values()))
    for position, master_id in named.items():
        if master_id not in found:
            raise _invalid(
                f"{kind.path}.{position}.{kind.master_field}", "Choose an active value from the list."
            )
    return _Planned(kind, current, plan, items, found)


def _check_diagnoses(planned: _Planned) -> None:
    for position, item in enumerate(planned.items):
        if item.get("diagnosis_keyword_id") is None and item.get("text") is None:
            raise _required(f"diagnoses.{position}.text", "A diagnosis keyword or text")


def _check_dates(planned: _Planned, consulted_on: Any) -> None:
    for position, item in enumerate(planned.items):
        if item.get("planned_on") is not None and item["planned_on"] < consulted_on:
            raise _invalid(
                f"procedures.{position}.planned_on", "The planned date cannot be before the consultation."
            )


def _check_units(db: Session, actor: Actor, planned: _Planned) -> dict[int, Any]:
    """The unit of every new or changed line is active; the active sale units for the defaults."""
    named: dict[int, int] = {}
    for position, item in enumerate(planned.items):
        changed = planned.plan.change.get(item["id"], {}) if "id" in item else item
        if changed.get("unit_id") is not None:
            named[position] = changed["unit_id"]
    defaults = {
        medicine.sale_unit_id for medicine in planned.masters.values() if medicine.sale_unit_id is not None
    }
    found = _active_rows(db, actor, UNITS_KEY, set(named.values()) | defaults)
    for position, unit_id in named.items():
        if unit_id not in found:
            raise _invalid(f"prescription.lines.{position}.unit_id", "Choose an active unit from the list.")
    return found


def _vitals(
    db: Session, actor: Actor, rows: list[ConsultationVital], payload: list[Any]
) -> tuple[dict[int, tuple[Any, Any]], list[ConsultationVital]]:
    """The vitals to keep or write (clinical field -> (number, text)) and the live rows to deactivate. A
    value of an inactive field already on the consultation may stay unchanged; a new or changed value
    needs an active field of the right type (VR-024, inv#19). A field sent without a value is cleared."""
    current = {row.clinical_field_id: row for row in rows}
    fields = _active_rows(
        db, actor, FIELDS_KEY, {v.clinical_field_id for v in payload if v.clinical_field_id is not None}
    )
    wanted: dict[int, tuple[Any, Any]] = {}
    for position, vital in enumerate(payload):
        path = f"vitals.{position}"
        if vital.clinical_field_id is None:
            raise _required(f"{path}.clinical_field_id", "The clinical field")
        if vital.clinical_field_id in wanted:
            raise _invalid(f"{path}.clinical_field_id", "Each clinical field is recorded once.")
        number, text_value = vital.value_number, _text(vital.value_text)
        if number is not None and text_value is not None:
            raise _invalid(f"{path}.value_text", "Enter a number or a text, not both.")
        if number is None and text_value is None:
            continue
        existing = current.get(vital.clinical_field_id)
        unchanged = existing is not None and (existing.value_number, existing.value_text) == (
            number,
            text_value,
        )
        found = fields.get(vital.clinical_field_id)
        if found is None:
            if not unchanged:
                raise _invalid(f"{path}.clinical_field_id", "Choose an active clinical field.")
        elif found.field_type == "number" and number is None:
            raise _invalid(f"{path}.value_number", "Enter a number for this field.")
        elif found.field_type == "text" and text_value is None:
            raise _invalid(f"{path}.value_text", "Enter a text for this field.")
        wanted[vital.clinical_field_id] = (number, text_value)
    return wanted, [row for field_id, row in current.items() if field_id not in wanted]


@dataclass
class _FollowUpPlan:
    kind: str | None  # None: no decision (an existing row is deactivated)
    due_on: Any = None
    interval_count: int | None = None
    interval_unit: str | None = None
    journey_id: int | None = None


def _follow_up(body: Any, consulted_on: Any) -> _FollowUpPlan:
    """The follow-up decision (VR-030; decision 5): a date not before the consultation, an interval
    converted on the branch's calendar from the consultation's date, or not required (no date, journey or
    interval)."""
    if body is None:
        return _FollowUpPlan(None)
    if body.kind is None:
        raise _required("follow_up.kind", "The follow-up")
    if body.kind not in rules.FOLLOW_UP_KINDS:
        raise _invalid("follow_up.kind", "Choose a date, an interval or not required.")
    unused = {
        rules.FOLLOW_UP_NOT_REQUIRED: ("due_on", "interval_count", "interval_unit", "journey_id"),
        rules.FOLLOW_UP_DATE: ("interval_count", "interval_unit"),
        rules.FOLLOW_UP_INTERVAL: ("due_on",),
    }[body.kind]
    for name in unused:
        if getattr(body, name) is not None:
            raise _invalid(f"follow_up.{name}", "Leave this empty for this kind of follow-up.")
    if body.kind == rules.FOLLOW_UP_NOT_REQUIRED:
        return _FollowUpPlan(body.kind)
    if body.kind == rules.FOLLOW_UP_DATE:
        if body.due_on is None:
            raise _required("follow_up.due_on", "The follow-up date")
        if body.due_on < consulted_on:
            raise _invalid("follow_up.due_on", "The follow-up date cannot be before the consultation.")
        return _FollowUpPlan(body.kind, due_on=body.due_on, journey_id=body.journey_id)
    if body.interval_count is None:
        raise _required("follow_up.interval_count", "The interval")
    if body.interval_unit is None:
        raise _required("follow_up.interval_unit", "The interval unit")
    if body.interval_unit not in rules.INTERVAL_UNITS:
        raise _invalid("follow_up.interval_unit", "Choose days, weeks or months.")
    return _FollowUpPlan(
        body.kind,
        due_on=rules.follow_up_due(consulted_on, body.interval_count, body.interval_unit),
        interval_count=body.interval_count,
        interval_unit=body.interval_unit,
        journey_id=body.journey_id,
    )


def _check_tags(planned: list[_Planned], follow: _FollowUpPlan, links: set[int], journeys_on: bool) -> None:
    """Every item names one of the consultation's journey links; with journeys on every item is tagged
    (``rules.check_tags``; REQ-CON-010, D-33, decision 7)."""
    tagged = [
        rules.Tagged(each.kind.path, f"{each.kind.path}.{position}", item.get("journey_id"))
        for each in planned
        for position, item in enumerate(each.items)
    ]
    if follow.kind in (rules.FOLLOW_UP_DATE, rules.FOLLOW_UP_INTERVAL):
        tagged.append(rules.Tagged(rules.FOLLOW_UP, "follow_up", follow.journey_id))
    for problem in rules.check_tags(links, tagged, journeys_on):
        if problem.code == "journey_required":
            raise AppError(
                "Choose the journey this item belongs to.",
                code="journey_required",
                status_code=422,
                field=f"{problem.item}.journey_id",
            )
        raise _invalid(f"{problem.item}.journey_id", "Choose one of the consultation's journeys.")


def _caps(body: SaveIn) -> None:
    lists: dict[str, list[Any]] = {
        "vitals": body.vitals,
        "diagnoses": body.diagnoses,
        "procedures": body.procedures,
        "prescription.lines": body.prescription.lines if body.prescription else [],
        "investigations": body.investigations,
    }
    for path, items in lists.items():
        if len(items) > rules.ITEMS_MAX:
            raise AppError(
                f"At most {rules.ITEMS_MAX} entries can be recorded here.",
                code="too_many",
                status_code=422,
                field=path,
            )


def _active_items(db: Session, model: Any, consultation_id: int) -> list[Any]:
    return list(
        db.scalars(
            select(model)
            .where(model.consultation_id == consultation_id, model.is_active.is_(True))
            .order_by(model.id)
        )
    )


def _apply(db: Session, row: Consultation, planned: _Planned, extra: dict[str, Any], defaults: Any) -> None:
    """Write one kind's plan: changes in place, new items with their defaults, the rest deactivated."""
    plan, model = planned.plan, planned.kind.model
    for item_id, changed in plan.change.items():
        for name, value in changed.items():
            setattr(planned.current[item_id], name, value)
    for item_id in plan.deactivate:
        planned.current[item_id].is_active = False
    for position, item in enumerate(planned.items):
        ordered = hasattr(model, "sort_order")  # investigations keep no order column
        if "id" in item:
            existing = planned.current[item["id"]]
            if ordered and existing.sort_order != position:
                existing.sort_order = position
            continue
        values = defaults(item) if defaults else dict(item)
        if ordered:
            values["sort_order"] = position
        db.add(model(organisation_id=row.organisation_id, branch_id=row.branch_id, **extra, **values))


def save(db: Session, actor: Actor, consultation_id: int, body: SaveIn) -> dict[str, Any]:
    """Save the whole editable content of a draft or reopened consultation from the copy of its
    ``version``; 200 ``{id, version}``. Every check runs before any write, so a refusal changes nothing."""
    row = access.locked_for_write(db, actor, consultation_id)
    check_version(row, body.version)
    access.ensure_editable(db, actor, row)
    patient = db.get(Patient, row.patient_id)
    if patient is None:
        raise NotFound("Record not found.")
    patients.check_open(patient)
    journeys_on = journey_access.enabled(db, row.organisation_id, row.branch_id)
    links = linked_journey_ids(db, row.id)
    if links:  # the linked journeys stay as they are while the items name them (lock order: after the row)
        db.execute(
            select(TreatmentJourney.id)
            .where(TreatmentJourney.id.in_(links))
            .order_by(TreatmentJourney.id)
            .with_for_update(read=True)
        )
    _caps(body)

    # Checks (no writes).
    wanted, cleared = _vitals(db, actor, _active_items(db, ConsultationVital, row.id), body.vitals)
    diagnoses = _plan(db, actor, DIAGNOSES, _active_items(db, ConsultationDiagnosis, row.id), body.diagnoses)
    _check_diagnoses(diagnoses)
    procedures = _plan(
        db, actor, PROCEDURES, _active_items(db, ConsultationProcedure, row.id), body.procedures
    )
    _check_dates(procedures, row.consulted_on)
    prescription = db.scalar(
        select(Prescription).where(Prescription.consultation_id == row.id, Prescription.is_active.is_(True))
    )
    current_lines = (
        list(
            db.scalars(
                select(PrescriptionLine)
                .where(
                    PrescriptionLine.prescription_id == prescription.id, PrescriptionLine.is_active.is_(True)
                )
                .order_by(PrescriptionLine.id)
            )
        )
        if prescription is not None
        else []
    )
    lines = _plan(db, actor, LINES, current_lines, body.prescription.lines if body.prescription else [])
    units = _check_units(db, actor, lines)
    investigations = _plan(
        db, actor, INVESTIGATIONS, _active_items(db, InvestigationOrder, row.id), body.investigations
    )
    follow = _follow_up(body.follow_up, row.consulted_on)
    _check_tags([diagnoses, procedures, lines, investigations], follow, set(links), journeys_on)

    # Writes.
    _write_vitals(db, row, wanted, cleared)
    _apply(db, row, diagnoses, {"consultation_id": row.id}, None)
    _apply(
        db, row, procedures, {"consultation_id": row.id},
        lambda item: _procedure_defaults(item, procedures.masters),
    )  # fmt: skip
    text = _text(body.prescription.text) if body.prescription else None
    if prescription is None and (text is not None or lines.items):
        prescription = Prescription(
            organisation_id=row.organisation_id,
            branch_id=row.branch_id,
            consultation_id=row.id,
            patient_id=row.patient_id,
            text=text,
        )
        db.add(prescription)
        db.flush()
    elif prescription is not None and prescription.text != text:
        prescription.text = text
    if prescription is not None:
        _apply(
            db, row, lines, {"prescription_id": prescription.id},
            lambda item: _line_defaults(item, lines.masters, units),
        )  # fmt: skip
    _apply(db, row, investigations, {"consultation_id": row.id}, None)
    _write_follow_up(db, row, follow)
    billing, allergies = _text(body.billing_comment), _text(body.allergies)
    if row.billing_comment != billing:
        row.billing_comment = billing
    if row.allergies != allergies:
        row.allergies = allergies
    touch(row)
    db.flush()
    return _short(row)


def _procedure_defaults(item: dict[str, Any], found: dict[int, Any]) -> dict[str, Any]:
    """A new item takes the procedure's default sessions only when it is within the planned-sessions range."""
    values, default = dict(item), found[item["procedure_master_id"]].default_sessions
    if values.get("planned_sessions") is None and default and 1 <= default <= rules.PLANNED_MAX:
        values["planned_sessions"] = default
    return values


def _line_defaults(item: dict[str, Any], found: dict[int, Any], units: dict[int, Any]) -> dict[str, Any]:
    """A new line takes the medicine's sale unit (when active), default dosage and default days."""
    medicine, values = found[item["medicine_id"]], dict(item)
    if values.get("unit_id") is None and medicine.sale_unit_id in units:
        values["unit_id"] = medicine.sale_unit_id
    if values.get("dosage") is None:
        values["dosage"] = _text(medicine.default_dosage)
    if values.get("days") is None and medicine.default_days and 1 <= medicine.default_days <= rules.DAYS_MAX:
        values["days"] = medicine.default_days
    return values


def _write_vitals(
    db: Session, row: Consultation, wanted: dict[int, tuple[Any, Any]], cleared: list[ConsultationVital]
) -> None:
    for vital in cleared:
        vital.is_active = False
    db.flush()  # a field cleared and filled again meets uq_consultation_vital_field only once
    current = {vital.clinical_field_id: vital for vital in _active_items(db, ConsultationVital, row.id)}
    for field_id, (number, text_value) in wanted.items():
        existing = current.get(field_id)
        if existing is None:
            db.add(
                ConsultationVital(
                    organisation_id=row.organisation_id,
                    branch_id=row.branch_id,
                    consultation_id=row.id,
                    clinical_field_id=field_id,
                    value_number=number,
                    value_text=text_value,
                )
            )
        elif (existing.value_number, existing.value_text) != (number, text_value):
            existing.value_number, existing.value_text = number, text_value


def _write_follow_up(db: Session, row: Consultation, follow: _FollowUpPlan) -> None:
    existing = db.scalar(
        select(FollowUp).where(FollowUp.consultation_id == row.id, FollowUp.is_active.is_(True))
    )
    if follow.kind is None:
        if existing is not None:
            existing.is_active = False
        return
    values = {
        "kind": follow.kind,
        "due_on": follow.due_on,
        "interval_count": follow.interval_count,
        "interval_unit": follow.interval_unit,
        "journey_id": follow.journey_id,
    }
    if existing is None:
        db.add(
            FollowUp(
                organisation_id=row.organisation_id,
                branch_id=row.branch_id,
                consultation_id=row.id,
                patient_id=row.patient_id,
                **values,
            )
        )
        return
    for name, value in values.items():
        if getattr(existing, name) != value:
            setattr(existing, name, value)
