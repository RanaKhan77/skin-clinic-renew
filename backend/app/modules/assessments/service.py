"""Assessment writes (F-07-T2; Master PRD F-07-T02; PRD #70 req. 4 to 8, 12, 13; REQ-ASM-001, 002, 004,
005, 006, 008; BR-ASM-009, BR-ASM-010; VR-012 to VR-016; D-05; tech spec #70 §Architecture: the
assessment, which visit, writes and locks, returning patient).

- *Fill* (new, or Update with ``carried_from_id``) and *carry forward* (No change) record an assessment
  on a visit of the patient at the actor's active clinic branch dated today on the branch clock (409
  ``visit_not_today``); a visit holds one active assessment (409 ``assessment_exists``; the unique index
  ``uq_assessment_visit`` is the backstop). A closed or inactive patient is not assessed (F-06's
  ``check_open``).
- A fill is made against the current reception-intake version, from the copy of the version's counter
  the form loaded (409 ``checklist_changed``), and only once the version is ready (409
  ``checklist_not_ready``). A carry forward keeps the template version of the assessment it copies.
- An *update* adds version n+1 of an assessment against the assessment's own template version, from the
  copy of its ``version`` (409 ``stale_record``); nothing is overwritten (BR-ASM-009).
- Lock order: patient row (``patients.lock_patients``) -> assessment row -> template version row
  ``FOR SHARE``. The template row is never locked here, so a template save (template row, then version
  row, exclusive) and a fill cannot wait on each other in a cycle.
- New values must be active (inv#19): concerns, treatment categories, areas and options. Writes run in
  the caller's transaction; the route (``run_once``) commits. Answers carry ids, kinds, numbers, who and
  when, never a typed value; refusals name the field (inv#21). Nothing is deleted (inv#5).
"""

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.assessments import rules
from app.modules.assessments.models import (
    Assessment,
    AssessmentAnswer,
    AssessmentAnswerOption,
    AssessmentSelection,
    AssessmentVersion,
)
from app.modules.assessments.schemas import CarryForwardIn, ContentIn, FillIn, UpdateIn
from app.modules.checklists import rules as checklist_rules
from app.modules.checklists import service as checklists
from app.modules.checklists.models import ChecklistOption, ChecklistQuestion, ChecklistTemplateVersion
from app.modules.masters.models.clinical import AreaOfConcern, Concern
from app.modules.masters.models.treatments import TreatmentCategory
from app.modules.org.models import Branch
from app.modules.patients import service as patients
from app.modules.patients.models import Patient, Visit

OUTSIDE_LOCATION = "Assessments are kept at clinic branches only."

# The multiple choices of a version: the request field, the selection kind and the master it names.
SELECTIONS: tuple[tuple[str, str, Any], ...] = (
    ("secondary_concern_ids", rules.SECONDARY_CONCERN, Concern),
    ("treatment_interest_ids", rules.TREATMENT_INTEREST, TreatmentCategory),
    ("area_ids", rules.AREA, AreaOfConcern),
)


def _now() -> datetime:
    return datetime.now(UTC)


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


def _invalid(message: str, field: str) -> AppError:
    return AppError(message, code="invalid_value", status_code=422, field=field)


# --- The patient, the visit and the branch ---------------------------------------------------------


def _clinic_branch(db: Session, actor: Actor) -> Branch:
    try:
        return patients.active_clinic_branch(db, actor)
    except Conflict as exc:
        if exc.code == "outside_location":
            raise Conflict(OUTSIDE_LOCATION, code="outside_location") from None
        raise


def _visit(db: Session, actor: Actor, visit_id: int | None) -> Visit:
    """A visit the actor may see (404 otherwise)."""
    if visit_id is None:
        raise _required("visit_id", "The visit")
    visit = db.scalar(
        scoped(select(Visit), Visit, actor).where(Visit.id == visit_id, Visit.is_active.is_(True))
    )
    if visit is None:
        raise NotFound("Record not found.")
    return visit


def _locked_patient(db: Session, actor: Actor, patient_id: int) -> Patient:
    """The patient, read afresh and locked first (the F-06 pattern), and open (inv#22)."""
    patient = patients.lock_patients(db, actor, {patient_id}).get(patient_id)
    if patient is None:
        raise NotFound("Record not found.")
    patients.check_open(patient)
    return patient


def _check_today(db: Session, branch: Branch, visit: Visit) -> None:
    """The visit is at the active branch and dated today on the branch clock (Open architecture
    decision 9)."""
    zone = patients.branch_zone(db, branch.organisation_id, branch.id)
    today = patients.branch_today(db, branch.organisation_id, branch.id)
    if visit.branch_id != branch.id or visit.visited_at.astimezone(ZoneInfo(zone)).date() != today:
        raise Conflict(
            "An assessment is recorded on the patient's visit today at this branch.",
            code="visit_not_today",
            field="visit_id",
        )


def _check_free(db: Session, visit: Visit) -> None:
    existing = db.scalar(
        select(Assessment.id).where(Assessment.visit_id == visit.id, Assessment.is_active.is_(True))
    )
    if existing is not None:
        raise _exists(existing)


def _exists(assessment_id: int | None) -> Conflict:
    return Conflict(
        "This visit already has an assessment.",
        code="assessment_exists",
        field="visit_id",
        details={"assessment_id": assessment_id},
    )


def _assessment(db: Session, actor: Actor, assessment_id: int | None, field: str | None = None) -> Assessment:
    """An active assessment the actor may see; 404, or 422 naming ``field`` when it comes from a body."""
    row = None
    if assessment_id is not None:
        row = db.scalar(
            scoped(select(Assessment), Assessment, actor).where(
                Assessment.id == assessment_id, Assessment.is_active.is_(True)
            )
        )
    if row is None:
        if field is not None:
            raise _invalid("Choose an assessment of this patient.", field)
        raise NotFound("Record not found.")
    return row


# --- The template version --------------------------------------------------------------------------


def _share_lock(db: Session, version_id: int) -> ChecklistTemplateVersion:
    """The template version, read afresh and held ``FOR SHARE`` until commit: a save that waits sees it
    used and makes the next version instead of editing it in place."""
    row = db.scalar(
        select(ChecklistTemplateVersion)
        .where(ChecklistTemplateVersion.id == version_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    assert row is not None
    return row


def questions_of(db: Session, version_id: int) -> list[rules.QuestionDef]:
    """The version's questions in order, each with its options (deactivated ones included)."""
    questions = list(
        db.scalars(
            select(ChecklistQuestion)
            .where(ChecklistQuestion.template_version_id == version_id)
            .order_by(ChecklistQuestion.sort_order, ChecklistQuestion.id)
        )
    )
    options: dict[int, list[rules.OptionDef]] = {q.id: [] for q in questions}
    if questions:
        for o in db.scalars(
            select(ChecklistOption)
            .where(ChecklistOption.question_id.in_(list(options)))
            .order_by(ChecklistOption.sort_order, ChecklistOption.id)
        ):
            options[o.question_id].append(rules.OptionDef(o.id, o.option_key, o.is_active))
    return [
        rules.QuestionDef(q.id, q.question_key, q.kind, q.required, q.is_active, tuple(options[q.id]))
        for q in questions
    ]


def _ready(questions: list[rules.QuestionDef]) -> bool:
    return checklist_rules.ready(
        [
            checklist_rules.Question(
                key=q.key,
                text="",
                kind=q.kind,
                is_active=q.is_active,
                options=tuple(checklist_rules.Option(o.key, "", o.is_active) for o in q.options),
            )
            for q in questions
        ]
    )


def _changed_form() -> Conflict:
    return Conflict(
        "The intake checklist was changed while the form was open. Reload it and fill it again.",
        code="checklist_changed",
    )


def _current_form(
    db: Session, actor: Actor, body: FillIn
) -> tuple[ChecklistTemplateVersion, list[rules.QuestionDef]]:
    """The current reception-intake version the form was loaded from, held ``FOR SHARE``, and ready."""
    if body.template_version_id is None or body.template_version is None:
        raise _changed_form()
    current = checklists.current_version(db, actor.organisation_id, checklist_rules.RECEPTION_INTAKE)
    if current is None:
        raise Conflict("The intake checklist has no questions yet.", code="checklist_not_ready")
    if current.id != body.template_version_id:
        raise _changed_form()
    version = _share_lock(db, current.id)
    latest = checklists.current_version(db, actor.organisation_id, checklist_rules.RECEPTION_INTAKE)
    if latest is None or latest.id != version.id or version.version != body.template_version:
        raise _changed_form()
    questions = questions_of(db, version.id)
    if not _ready(questions):
        raise Conflict(
            "Some choice questions of the intake checklist have no options yet.", code="checklist_not_ready"
        )
    return version, questions


# --- The content of a version ----------------------------------------------------------------------


def _active_ids(db: Session, actor: Actor, model: Any, ids: list[int], field: str) -> list[int]:
    """The ids given, once each and in order, each an active row of ``model`` of the organisation."""
    wanted = list(dict.fromkeys(ids))
    if not wanted:
        return []
    found = set(
        db.scalars(
            select(model.id).where(
                model.id.in_(wanted),
                model.organisation_id == actor.organisation_id,
                model.is_active.is_(True),
            )
        )
    )
    if len(found) != len(wanted):
        raise _invalid("Choose values from the list.", field)
    return wanted


def _content(
    db: Session, actor: Actor, body: ContentIn, questions: list[rules.QuestionDef]
) -> rules.Snapshot:
    """The fixed intake fields and the answers checked: the primary reason required and active (VR-012),
    the multiple choices active (VR-013), the answers against the template version (VR-014), the
    observations trimmed (VR-015)."""
    if body.primary_concern_id is None:
        raise _required("primary_concern_id", "The main reason")
    _active_ids(db, actor, Concern, [body.primary_concern_id], "primary_concern_id")
    chosen = {
        field: frozenset(_active_ids(db, actor, model, getattr(body, field), field))
        for field, _, model in SELECTIONS
    }
    answers = rules.validate_answers(
        questions,
        [
            rules.Answer(
                question_id=a.question_id if a.question_id is not None else 0,
                text_value=a.text_value,
                yes_no=a.yes_no,
                option_ids=tuple(a.option_ids),
            )
            for a in body.answers
        ],
    )
    return rules.Snapshot(
        primary_concern_id=body.primary_concern_id,
        secondary_concern_ids=chosen["secondary_concern_ids"],
        treatment_interest_ids=chosen["treatment_interest_ids"],
        area_ids=chosen["area_ids"],
        observations=(body.observations or "").strip() or None,
        answers=answers,
    )


def _write_version(
    db: Session, actor: Actor, row: Assessment, number: int, kind: str, snapshot: rules.Snapshot
) -> AssessmentVersion:
    """Version ``number`` of the assessment with its selections, answers and chosen options; who and
    when are set here (VR-016)."""
    scope = {"organisation_id": row.organisation_id, "branch_id": row.branch_id}
    version = AssessmentVersion(
        **scope,
        assessment_id=row.id,
        number=number,
        kind=kind,
        primary_concern_id=snapshot.primary_concern_id,
        observations=snapshot.observations,
        filled_by=actor.user_id,
        filled_at=_now(),
    )
    db.add(version)
    db.flush()
    for field, kind_of, _ in SELECTIONS:
        column = rules.SELECTION_COLUMNS[kind_of]
        for value in sorted(getattr(snapshot, field)):
            db.add(
                AssessmentSelection(
                    **scope, assessment_version_id=version.id, kind=kind_of, **{column: value}
                )
            )
    for answer in snapshot.answers:
        saved = AssessmentAnswer(
            **scope,
            assessment_version_id=version.id,
            question_id=answer.question_id,
            text_value=answer.text_value,
            yes_no=answer.yes_no,
        )
        db.add(saved)
        db.flush()
        for option_id in answer.option_ids:
            db.add(AssessmentAnswerOption(**scope, answer_id=saved.id, option_id=option_id))
    db.flush()
    return version


def snapshot_of(db: Session, version: AssessmentVersion) -> rules.Snapshot:
    """The content of a saved version (for a carry forward, and for the reads of F-07-T4)."""
    chosen: dict[str, set[int]] = {field: set() for field, _, _ in SELECTIONS}
    fields = {kind: field for field, kind, _ in SELECTIONS}
    for s in db.scalars(
        select(AssessmentSelection).where(AssessmentSelection.assessment_version_id == version.id)
    ):
        value = getattr(s, rules.SELECTION_COLUMNS[s.kind])
        chosen[fields[s.kind]].add(value)
    answers = list(
        db.scalars(
            select(AssessmentAnswer)
            .where(AssessmentAnswer.assessment_version_id == version.id)
            .order_by(AssessmentAnswer.id)
        )
    )
    options: dict[int, list[int]] = {a.id: [] for a in answers}
    if answers:
        for answer_id, option_id in db.execute(
            select(AssessmentAnswerOption.answer_id, AssessmentAnswerOption.option_id).where(
                AssessmentAnswerOption.answer_id.in_(list(options))
            )
        ):
            options[answer_id].append(option_id)
    return rules.Snapshot(
        primary_concern_id=version.primary_concern_id,
        secondary_concern_ids=frozenset(chosen["secondary_concern_ids"]),
        treatment_interest_ids=frozenset(chosen["treatment_interest_ids"]),
        area_ids=frozenset(chosen["area_ids"]),
        observations=version.observations,
        answers=tuple(
            rules.Answer(a.question_id, a.text_value, a.yes_no, tuple(sorted(options[a.id]))) for a in answers
        ),
    )


def latest_version(db: Session, assessment_id: int) -> AssessmentVersion:
    row = db.scalar(
        select(AssessmentVersion)
        .where(AssessmentVersion.assessment_id == assessment_id)
        .order_by(AssessmentVersion.number.desc())
        .limit(1)
    )
    assert row is not None  # every assessment is written with version 1
    return row


def assessment_out(row: Assessment, version: AssessmentVersion) -> dict[str, Any]:
    """An assessment as the write routes answer it: ids, origin, its latest version's number and kind,
    who and when. Never a typed value (inv#21)."""
    return {
        "assessment": {
            "id": row.id,
            "patient_id": row.patient_id,
            "visit_id": row.visit_id,
            "branch_id": row.branch_id,
            "template_version_id": row.template_version_id,
            "origin": row.origin,
            "carried_from_id": row.carried_from_id,
            "version": row.version,
            "number": version.number,
            "kind": version.kind,
            "filled_by": version.filled_by,
            "filled_at": version.filled_at,
        }
    }


def _insert(
    db: Session,
    actor: Actor,
    visit: Visit,
    template_version_id: int,
    origin: str,
    carried_from_id: int | None,
    kind: str,
    snapshot: rules.Snapshot,
) -> dict[str, Any]:
    row = Assessment(
        organisation_id=visit.organisation_id,
        branch_id=visit.branch_id,
        patient_id=visit.patient_id,
        visit_id=visit.id,
        template_version_id=template_version_id,
        origin=origin,
        carried_from_id=carried_from_id,
    )
    try:
        with db.begin_nested():  # a fill that slipped past the check meets uq_assessment_visit
            db.add(row)
            db.flush()
    except IntegrityError as exc:
        raise _exists(None) from exc
    version = _write_version(db, actor, row, 1, kind, snapshot)
    return assessment_out(row, version)


# --- Fill (new, or Update pre-filled from an earlier assessment) -----------------------------------


def fill(db: Session, actor: Actor, body: FillIn) -> dict[str, Any]:
    """A new assessment on today's visit against the current reception-intake version; 201
    ``{assessment}``. With ``carried_from_id`` (Update) it is linked to an earlier assessment of the same
    patient and its origin is ``update``."""
    branch = _clinic_branch(db, actor)
    visit = _visit(db, actor, body.visit_id)
    _locked_patient(db, actor, visit.patient_id)
    _check_today(db, branch, visit)
    _check_free(db, visit)
    carried_from_id = None
    if body.carried_from_id is not None:
        source = _assessment(db, actor, body.carried_from_id, "carried_from_id")
        if source.patient_id != visit.patient_id:
            raise _invalid("Choose an assessment of this patient.", "carried_from_id")
        carried_from_id = source.id
    version, questions = _current_form(db, actor, body)
    snapshot = _content(db, actor, body, questions)
    origin = rules.UPDATE if carried_from_id is not None else rules.NEW
    return _insert(db, actor, visit, version.id, origin, carried_from_id, rules.FILLED, snapshot)


# --- Carry forward (No change) ---------------------------------------------------------------------


def _inactive_fields(db: Session, snapshot: rules.Snapshot, questions: list[rules.QuestionDef]) -> list[str]:
    """The fields of a copied version holding a value deactivated since (inv#19)."""

    def all_active(model: Any, ids: set[int]) -> bool:
        if not ids:
            return True
        return len(
            set(db.scalars(select(model.id).where(model.id.in_(ids), model.is_active.is_(True))))
        ) == len(ids)

    fields = []
    if snapshot.primary_concern_id is not None and not all_active(Concern, {snapshot.primary_concern_id}):
        fields.append("primary_concern_id")
    fields.extend(
        field for field, _, model in SELECTIONS if not all_active(model, set(getattr(snapshot, field)))
    )
    active_questions = {q.id for q in questions if q.is_active}
    active_options = {o.id for q in questions for o in q.options if o.is_active}
    if any(
        a.question_id not in active_questions or any(o not in active_options for o in a.option_ids)
        for a in snapshot.answers
    ):
        fields.append("answers")
    return fields


def carry_forward(db: Session, actor: Actor, body: CarryForwardIn) -> dict[str, Any]:
    """No change: the patient's latest assessment copied onto today's visit, linked to it, with the same
    template version and answers and the actor and time of now; 201 ``{assessment}`` (AC-ASM-01)."""
    branch = _clinic_branch(db, actor)
    visit = _visit(db, actor, body.visit_id)
    source = _assessment(db, actor, body.from_assessment_id, "from_assessment_id")
    if source.patient_id != visit.patient_id:
        raise _invalid("Choose a visit of the patient whose assessment is carried forward.", "visit_id")
    _locked_patient(db, actor, visit.patient_id)
    _check_today(db, branch, visit)
    _check_free(db, visit)
    latest = db.scalar(
        scoped(select(Assessment.id), Assessment, actor)
        .where(Assessment.patient_id == visit.patient_id, Assessment.is_active.is_(True))
        .order_by(Assessment.created_at.desc(), Assessment.id.desc())
        .limit(1)
    )
    if latest != source.id:
        raise Conflict(
            "Only the patient's latest assessment can be carried forward.",
            code="not_latest_assessment",
            field="from_assessment_id",
        )
    _share_lock(db, source.template_version_id)
    last = latest_version(db, source.id)
    if source.origin == rules.MIGRATION or last.kind == rules.MIGRATED:
        # A past assessment loaded by the migration may lack the primary reason or hold answers that
        # do not fit its template, so it is never copied as it is; Update starts from its answers.
        raise Conflict(
            "The last assessment came from the earlier records and cannot be copied unchanged.",
            code="carry_forward_inactive_values",
            field="from_assessment_id",
            details={"fields": ["from_assessment_id"]},
        )
    snapshot = snapshot_of(db, last)
    inactive = _inactive_fields(db, snapshot, questions_of(db, source.template_version_id))
    if inactive:
        raise Conflict(
            "Some answers of the last assessment are no longer in use. Choose Update instead.",
            code="carry_forward_inactive_values",
            details={"fields": inactive},
        )
    return _insert(
        db,
        actor,
        visit,
        source.template_version_id,
        rules.CARRY_FORWARD,
        source.id,
        rules.CARRIED_FORWARD,
        snapshot,
    )


# --- Update: a new version of a saved assessment ---------------------------------------------------


def add_version(db: Session, actor: Actor, assessment_id: int, body: UpdateIn) -> dict[str, Any]:
    """Version n+1 of the assessment against its own template version, from the copy of its ``version``;
    201 ``{assessment}``. Earlier versions are never changed (BR-ASM-009, BR-ASM-010)."""
    found = _assessment(db, actor, assessment_id)
    _locked_patient(db, actor, found.patient_id)
    row = db.scalar(
        scoped(select(Assessment), Assessment, actor)
        .where(Assessment.id == found.id, Assessment.is_active.is_(True))
        .with_for_update(of=Assessment)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("Record not found.")
    check_version(row, body.version)
    _share_lock(db, row.template_version_id)
    snapshot = _content(db, actor, body, questions_of(db, row.template_version_id))
    number = latest_version(db, row.id).number + 1
    version = _write_version(db, actor, row, number, rules.UPDATED, snapshot)
    row.updated_at = func.now()  # the assessment's counter moves with every version (inv#11)
    db.flush()
    db.refresh(row)
    return assessment_out(row, version)
