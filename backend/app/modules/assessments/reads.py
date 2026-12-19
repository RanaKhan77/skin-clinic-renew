"""Assessment reads (F-07-T4; Master PRD F-07-T02/T04; PRD #70 req. 7, 8, 9, 11; REQ-ASM-005, REQ-ASM-009;
D-05, D-06; tech spec #70 §Architecture (returning patient, doctor's view in F-07), §Contracts read
routes, Open architecture decision 2).

- Every read is scoped to the organisation and the user's branches (inv#2): an assessment through
  ``scoped(Assessment)``, a patient through F-06's ``get_visible``, a visit through ``scoped(Visit)``.
  Another organisation's or branch's record answers 404. Doctors see the assessments of every patient at
  their branches: there is no own-patient rule (PRD req. 11).
- The patient panel lists the patient's visits today at the active clinic branch, each with its
  assessment or "not done" and whether the user may fill it; nothing else is blocked by a missing
  assessment (D-06, AC-ASM-02). It carries no free text: the latest assessment's summary names the
  masters only. ``suggest_update`` reads only the Active journeys the user may see (F-10's
  ``access.journeys``, the own-journey rule) and returns one boolean, never a journey.
- The detail and a version show an assessment against its own template version, deactivated questions,
  options and master values included and marked by ``is_active`` (BR-ASM-010, AC of CAP-03). What a
  version changed comes from ``rules.changed`` on read (one authority, no stored diff).
- The Update pre-fill maps the latest answers onto the current reception-intake version with
  ``rules.carry_answers``; inactive master values are dropped from the fixed fields (inv#19); 409
  ``checklist_not_ready`` while the current version cannot be filled.
- Reads write nothing. Errors name no typed value (inv#21).
"""

from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.modules.access.models import AppUser
from app.modules.assessments import rules, service
from app.modules.assessments.models import Assessment, AssessmentVersion
from app.modules.checklists import rules as checklist_rules
from app.modules.checklists import service as checklists
from app.modules.checklists.models import ChecklistTemplate, ChecklistTemplateVersion
from app.modules.journeys import access as journey_access
from app.modules.journeys import rules as journey_rules
from app.modules.journeys.models import TreatmentJourney
from app.modules.masters.models.clinical import AreaOfConcern, Concern
from app.modules.masters.models.doctors import Doctor
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.patients import service as patients
from app.modules.patients.models import Patient, Visit

VIEW = "assessments.view"
FILL = "assessments.fill"
UPDATE = "assessments.update"
MANAGE = "checklists.manage"
CODES = (VIEW, FILL, UPDATE, MANAGE)
JOURNEYS_VIEW = "journeys.view"
PATIENTS_VIEW = "patients.view"
MAX_NUMBER = checklists.MAX_NUMBER  # a version number past the integer column's range: 404

DONE = "done"
NOT_DONE = "not_done"


def _can(actor: Actor) -> dict[str, bool]:
    return {code: actor.can(code) for code in CODES}


def _branch(db: Session, actor: Actor) -> Any:
    """The active clinic branch, or ``None`` (no branch chosen, or an outside location)."""
    try:
        return patients.active_clinic_branch(db, actor)
    except AppError:
        return None


def _users(db: Session, actor: Actor, ids: set[int | None]) -> dict[int, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.execute(
        select(AppUser.id, AppUser.full_name).where(
            AppUser.id.in_(wanted), AppUser.organisation_id == actor.organisation_id
        )
    )
    return {uid: name for uid, name in rows}


def _masters(db: Session, actor: Actor, model: Any, ids: set[int]) -> dict[int, dict[str, Any]]:
    """Master values by id with their name and whether they are still active (AC-MST-02)."""
    if not ids:
        return {}
    rows = db.execute(
        select(model.id, model.name, model.is_active).where(
            model.id.in_(ids), model.organisation_id == actor.organisation_id
        )
    )
    return {i: {"id": i, "name": name, "is_active": active} for i, name, active in rows}


def _active_list(db: Session, actor: Actor, model: Any) -> list[dict[str, Any]]:
    rows = db.execute(
        select(model.id, model.name)
        .where(model.organisation_id == actor.organisation_id, model.is_active.is_(True))
        .order_by(model.sort_order, model.name, model.id)
    )
    return [{"id": i, "name": name} for i, name in rows]


def _visible(db: Session, actor: Actor, assessment_id: int) -> Assessment:
    row = db.scalar(
        scoped(select(Assessment), Assessment, actor).where(
            Assessment.id == assessment_id, Assessment.is_active.is_(True)
        )
    )
    if row is None:
        raise NotFound("Record not found.")
    return row


def _template_out(db: Session, version: ChecklistTemplateVersion) -> dict[str, Any]:
    """A template version with its questions and options (deactivated included), its template and
    whether it can be filled."""
    template = db.get(ChecklistTemplate, version.template_id)
    out = checklists.version_out(db, version)
    return {
        **out,
        "template_id": version.template_id,
        "name": template.name if template is not None else None,
        "ready": not out["not_ready"],
    }


def _current(db: Session, actor: Actor) -> ChecklistTemplateVersion | None:
    return checklists.current_version(db, actor.organisation_id, checklist_rules.RECEPTION_INTAKE)


# --- Summaries -------------------------------------------------------------------------------------


def _latest_versions(db: Session, ids: list[int]) -> dict[int, AssessmentVersion]:
    if not ids:
        return {}
    top = (
        select(AssessmentVersion.assessment_id, func.max(AssessmentVersion.number).label("number"))
        .where(AssessmentVersion.assessment_id.in_(ids))
        .group_by(AssessmentVersion.assessment_id)
        .subquery()
    )
    rows = db.scalars(
        select(AssessmentVersion).join(
            top,
            (top.c.assessment_id == AssessmentVersion.assessment_id)
            & (top.c.number == AssessmentVersion.number),
        )
    )
    return {v.assessment_id: v for v in rows}


def _summaries(db: Session, actor: Actor, rows: list[Assessment]) -> list[dict[str, Any]]:
    """Each assessment with its latest version's number, kind, who and when. No typed value."""
    if not rows:
        return []
    latest = _latest_versions(db, [r.id for r in rows])
    numbers: dict[int, int] = {
        vid: number
        for vid, number in db.execute(
            select(ChecklistTemplateVersion.id, ChecklistTemplateVersion.number).where(
                ChecklistTemplateVersion.id.in_({r.template_version_id for r in rows})
            )
        )
    }
    visit_ids = {r.visit_id for r in rows if r.visit_id is not None}
    visits: dict[int, str] = {
        vid: number
        for vid, number in db.execute(select(Visit.id, Visit.visit_number).where(Visit.id.in_(visit_ids)))
    }
    names = _users(db, actor, {v.filled_by for v in latest.values()})
    out = []
    for row in rows:
        version = latest[row.id]
        out.append(
            {
                "id": row.id,
                "patient_id": row.patient_id,
                "visit_id": row.visit_id,
                "visit_number": visits.get(row.visit_id) if row.visit_id else None,
                "branch_id": row.branch_id,
                "template_version_id": row.template_version_id,
                "template_number": numbers.get(row.template_version_id),
                "origin": row.origin,
                "carried_from_id": row.carried_from_id,
                "version": row.version,
                "number": version.number,
                "kind": version.kind,
                "filled_by": version.filled_by,
                "filled_by_name": names.get(version.filled_by) if version.filled_by else None,
                "filled_at": version.filled_at,
            }
        )
    return out


def _named(db: Session, actor: Actor, snapshot: rules.Snapshot) -> dict[str, Any]:
    """The fixed intake fields of a version by name (inactive values marked), without free text."""
    concerns = _masters(
        db, actor, Concern, {*snapshot.secondary_concern_ids, snapshot.primary_concern_id or 0}
    )
    interests = _masters(db, actor, TreatmentCategory, set(snapshot.treatment_interest_ids))
    areas = _masters(db, actor, AreaOfConcern, set(snapshot.area_ids))

    def listed(found: dict[int, dict[str, Any]], ids: frozenset[int]) -> list[dict[str, Any]]:
        return sorted((found[i] for i in ids if i in found), key=lambda m: (m["name"], m["id"]))

    return {
        "primary_concern": concerns.get(snapshot.primary_concern_id) if snapshot.primary_concern_id else None,
        "secondary_concerns": listed(concerns, snapshot.secondary_concern_ids),
        "treatment_interests": listed(interests, snapshot.treatment_interest_ids),
        "areas": listed(areas, snapshot.area_ids),
    }


def _answers_out(answers: tuple[rules.Answer, ...]) -> list[dict[str, Any]]:
    return [
        {
            "question_id": a.question_id,
            "text_value": a.text_value,
            "yes_no": a.yes_no,
            "option_ids": list(a.option_ids),
        }
        for a in answers
    ]


def _version_out(
    db: Session,
    actor: Actor,
    version: AssessmentVersion,
    snapshot: rules.Snapshot,
    changed: dict[str, list[Any]],
    names: dict[int, str],
) -> dict[str, Any]:
    """One version in full: the fixed fields by name, the observations and every answer (the record's
    own content, for a user holding ``assessments.view``), who, when and what it changed."""
    return {
        "number": version.number,
        "kind": version.kind,
        "filled_by": version.filled_by,
        "filled_by_name": names.get(version.filled_by) if version.filled_by else None,
        "filled_at": version.filled_at,
        **_named(db, actor, snapshot),
        "observations": snapshot.observations,
        "answers": _answers_out(snapshot.answers),
        "changed": changed,
    }


# --- Options ---------------------------------------------------------------------------------------


def options(db: Session, actor: Actor) -> dict[str, Any]:
    """What the assessment form needs in one read: the active concerns, areas and treatment categories,
    the current reception-intake version with its questions, options, counter and readiness, the user's
    rights and today on the branch clock."""
    branch = _branch(db, actor)
    current = _current(db, actor)
    return {
        "branch_id": branch.id if branch is not None else None,
        "today": patients.branch_today(db, actor.organisation_id, branch.id) if branch is not None else None,
        "concerns": _active_list(db, actor, Concern),
        "areas": _active_list(db, actor, AreaOfConcern),
        "treatment_categories": _active_list(db, actor, TreatmentCategory),
        "template": _template_out(db, current) if current is not None else None,
        "can": _can(actor),
    }


# --- The patient panel -----------------------------------------------------------------------------


def _todays_visits(db: Session, actor: Actor, branch: Any, patient_id: int) -> list[tuple[Visit, str | None]]:
    """The patient's visits at the active branch dated today on the branch clock, with the doctor."""
    zone = ZoneInfo(patients.branch_zone(db, branch.organisation_id, branch.id))
    today = patients.branch_today(db, branch.organisation_id, branch.id)
    start = datetime.combine(today, time.min, tzinfo=zone)
    end = datetime.combine(today + timedelta(days=1), time.min, tzinfo=zone)
    rows = db.execute(
        scoped(select(Visit, Doctor.name), Visit, actor, branch_id=branch.id)
        .outerjoin(Doctor, Doctor.id == Visit.doctor_id)
        .where(
            Visit.patient_id == patient_id,
            Visit.is_active.is_(True),
            Visit.visited_at >= start,
            Visit.visited_at < end,
        )
        .order_by(Visit.visited_at, Visit.id)
    )
    return [(v, name) for v, name in rows]


def _is_open(patient: Patient) -> bool:
    try:
        patients.check_open(patient)
    except Conflict:
        return False
    return True


def _suggest_update(db: Session, actor: Actor, patient_id: int, last_filled_at: datetime | None) -> bool:
    """Decision 2: a hint to Update when an Active journey the user may see started after the last
    assessment. A user without ``journeys.view`` sees no journey, so gets no hint."""
    if last_filled_at is None or not actor.can(JOURNEYS_VIEW):
        return False
    query = scoped(select(TreatmentJourney.created_at), TreatmentJourney, actor)
    started = db.scalars(
        journey_access.visible(query, db, actor).where(
            TreatmentJourney.patient_id == patient_id,
            TreatmentJourney.is_active.is_(True),
            TreatmentJourney.status == journey_rules.ACTIVE,
        )
    ).all()
    return rules.suggest_update(last_filled_at, started)


def panel(db: Session, actor: Actor, patient_id: int, page: int = 1) -> dict[str, Any]:
    """The Assessment section of the patient's details panel (the doctor's view until F-09)."""
    patient = patients.get_visible(db, actor, patient_id)
    branch = _branch(db, actor)
    can_fill = actor.can(FILL) and _is_open(patient)
    base = scoped(select(Assessment), Assessment, actor).where(
        Assessment.patient_id == patient.id, Assessment.is_active.is_(True)
    )
    newest = (Assessment.created_at.desc(), Assessment.id.desc())

    visits = _todays_visits(db, actor, branch, patient.id) if branch is not None else []
    on_visits: list[Assessment] = []
    if visits:
        on_visits = list(db.scalars(base.where(Assessment.visit_id.in_([v.id for v, _ in visits]))))
    visit_summaries = {s["visit_id"]: s for s in _summaries(db, actor, on_visits)}

    latest_row = db.scalar(base.order_by(*newest).limit(1))
    latest = None
    last_filled_at = None
    if latest_row is not None:
        [summary] = _summaries(db, actor, [latest_row])
        version = service.latest_version(db, latest_row.id)
        last_filled_at = version.filled_at
        latest = {**summary, **_named(db, actor, service.snapshot_of(db, version))}

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    size = patients.page_size(db, actor)
    rows = list(db.scalars(base.order_by(*newest).offset((page - 1) * size).limit(size)))
    return {
        "patient_id": patient.id,
        "branch_id": branch.id if branch is not None else None,
        "today": patients.branch_today(db, actor.organisation_id, branch.id) if branch is not None else None,
        "patient_open": _is_open(patient),
        "visits": [
            {
                "visit_id": v.id,
                "visit_number": v.visit_number,
                "visited_at": v.visited_at,
                "doctor_id": v.doctor_id,
                "doctor": doctor_name,
                "status": DONE if v.id in visit_summaries else NOT_DONE,
                "assessment": visit_summaries.get(v.id),
                "can_fill": can_fill and v.id not in visit_summaries,
            }
            for v, doctor_name in visits
        ],
        "latest": latest,
        "suggest_update": _suggest_update(db, actor, patient.id, last_filled_at),
        "can": _can(actor),
        "items": _summaries(db, actor, rows),
        "total": total,
        "page": page,
        "page_size": size,
    }


# --- Detail and one version ------------------------------------------------------------------------


def _patient_out(db: Session, actor: Actor, patient_id: int) -> dict[str, Any] | None:
    """The patient's number and name, for a user who may see the patient (``patients.view``)."""
    if not actor.can(PATIENTS_VIEW):
        return None
    row = db.scalar(patients.clinic_patients(actor).where(Patient.id == patient_id))
    if row is None:
        return None
    return {"id": row.id, "patient_number": row.patient_number, "full_name": row.full_name}


def _all_versions(db: Session, assessment_id: int) -> list[AssessmentVersion]:
    return list(
        db.scalars(
            select(AssessmentVersion)
            .where(AssessmentVersion.assessment_id == assessment_id)
            .order_by(AssessmentVersion.number)
        )
    )


def detail(db: Session, actor: Actor, assessment_id: int) -> dict[str, Any]:
    """The assessment against its own template version, its latest version in full and the version
    history newest first with who, when and what each changed (AC-ASM-03)."""
    row = _visible(db, actor, assessment_id)
    versions = _all_versions(db, row.id)
    snapshots = [service.snapshot_of(db, v) for v in versions]
    changes = [rules.changed(snapshots[i - 1] if i else None, s) for i, s in enumerate(snapshots)]
    names = _users(db, actor, {v.filled_by for v in versions})
    template = db.get(ChecklistTemplateVersion, row.template_version_id)
    assert template is not None
    [summary] = _summaries(db, actor, [row])
    return {
        "assessment": {**summary, "patient": _patient_out(db, actor, row.patient_id)},
        "template": _template_out(db, template),
        "latest": _version_out(db, actor, versions[-1], snapshots[-1], changes[-1], names),
        "versions": [
            {
                "number": v.number,
                "kind": v.kind,
                "filled_by": v.filled_by,
                "filled_by_name": names.get(v.filled_by) if v.filled_by else None,
                "filled_at": v.filled_at,
                "changed": changes[i],
            }
            for i, v in reversed(list(enumerate(versions)))
        ],
        "can": _can(actor),
    }


def version(db: Session, actor: Actor, assessment_id: int, number: int) -> dict[str, Any]:
    """One version of the assessment in full and what it changed against the one before it."""
    row = _visible(db, actor, assessment_id)
    if not 1 <= number <= MAX_NUMBER:
        raise NotFound("Record not found.")
    found = db.scalars(
        select(AssessmentVersion)
        .where(AssessmentVersion.assessment_id == row.id, AssessmentVersion.number.in_((number - 1, number)))
        .order_by(AssessmentVersion.number)
    ).all()
    by_number = {v.number: v for v in found}
    if number not in by_number:
        raise NotFound("Record not found.")
    current = service.snapshot_of(db, by_number[number])
    previous = service.snapshot_of(db, by_number[number - 1]) if number - 1 in by_number else None
    names = _users(db, actor, {by_number[number].filled_by})
    [summary] = _summaries(db, actor, [row])
    return {
        "assessment": summary,
        "version": _version_out(
            db, actor, by_number[number], current, rules.changed(previous, current), names
        ),
    }


# --- The Update pre-fill ---------------------------------------------------------------------------


def _still_active(db: Session, actor: Actor, model: Any, ids: frozenset[int]) -> list[int]:
    return sorted(i for i, m in _masters(db, actor, model, set(ids)).items() if m["is_active"])


def prefill(db: Session, actor: Actor, assessment_id: int) -> dict[str, Any]:
    """The current reception-intake version with the assessment's latest answers mapped onto it by
    question and option key (dropped and new questions; REQ-ASM-008), and its fixed fields without the
    master values deactivated since. 409 ``checklist_not_ready`` while the version cannot be filled."""
    # The route's one rule is assessments.fill (an Update starts here); the pre-fill shows the last
    # assessment's content, so it also needs assessments.view (review #74 F1).
    if not actor.can(VIEW):
        raise Forbidden("You do not have permission for this action.")
    row = _visible(db, actor, assessment_id)
    current = _current(db, actor)
    template = _template_out(db, current) if current is not None else None
    if current is None or template is None or not template["ready"]:
        raise Conflict(
            "Some choice questions of the intake checklist have no options yet.", code="checklist_not_ready"
        )
    last = service.latest_version(db, row.id)
    snapshot = service.snapshot_of(db, last)
    answers = rules.carry_answers(
        snapshot.answers,
        service.questions_of(db, row.template_version_id),
        service.questions_of(db, current.id),
    )
    primary = snapshot.primary_concern_id
    if primary is not None and not _still_active(db, actor, Concern, frozenset({primary})):
        primary = None
    names = _users(db, actor, {last.filled_by})
    return {
        "carried_from_id": row.id,
        "template": template,
        "content": {
            "primary_concern_id": primary,
            "secondary_concern_ids": _still_active(db, actor, Concern, snapshot.secondary_concern_ids),
            "treatment_interest_ids": _still_active(
                db, actor, TreatmentCategory, snapshot.treatment_interest_ids
            ),
            "area_ids": _still_active(db, actor, AreaOfConcern, snapshot.area_ids),
            "observations": snapshot.observations,
            "answers": _answers_out(answers),
        },
        "last": {
            "number": last.number,
            "kind": last.kind,
            "filled_by": last.filled_by,
            "filled_by_name": names.get(last.filled_by) if last.filled_by else None,
            "filled_at": last.filled_at,
            "template_version_id": row.template_version_id,
        },
    }
