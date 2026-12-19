"""Checklist templates (F-07-T1; PRD #70 req. 1, 2, 13; REQ-ASM-003, REQ-ASM-010, BR-ASM-010,
BR-ASM-011, D-27; tech spec #70 §Architecture, templates and versions).

- Templates, versions, questions and options belong to the organisation; every read goes through
  ``scoped`` and another organisation's template answers 404 (inv#2).
- A template is created for an enabled use only (``rules.ENABLED_USES``; 422
  ``checklist_use_not_enabled``), once per organisation and use (409 ``checklist_use_taken``), with an
  empty version 1. A rename carries the template's ``version`` (inv#11).
- ``save_current`` is the one whole-version save: it locks the current version ``FOR UPDATE`` (read
  afresh) after locking the template row (saves of one template run one at a time), checks its
  counter (409 ``stale_record``; counters grow across a template's versions, so a copy of an older
  version never matches the current one), asks whether an assessment uses it, and lets
  ``rules.plan_save`` decide: an unused version is changed in place (its counter moves); a used one is
  never written and the next version is created from a copy with the change applied (BR-ASM-010). A
  fill holds the version ``FOR SHARE`` until it commits, so a save that waited sees it used.
- Nothing is deleted (inv#5): questions and options are deactivated. Writes run in the caller's
  transaction; the route (or ``run_once``) commits. Answers carry ids, keys, kinds and the texts of
  the template only, never an assessment's answer (inv#21).
"""

from typing import Any

from sqlalchemy import exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.core.request_context import Actor
from app.core.scoping import scoped
from app.core.versioning import check_version
from app.modules.access.models import AppUser
from app.modules.assessments.models import Assessment
from app.modules.checklists import rules
from app.modules.checklists.models import (
    ChecklistOption,
    ChecklistQuestion,
    ChecklistTemplate,
    ChecklistTemplateVersion,
)
from app.modules.checklists.schemas import CreateIn, QuestionIn, RenameIn, SaveIn

# A version number is an integer column: a number past its range names no version (404, not a database
# error; F-07-T4).
MAX_NUMBER = 2**31 - 1


def _required(field: str, label: str) -> AppError:
    return AppError(f"{label} is required.", code="required", status_code=422, field=field)


# --- Reads ------------------------------------------------------------------------------------------


def _template(db: Session, actor: Actor, template_id: int, *, lock: bool = False) -> ChecklistTemplate:
    """A template of the actor's organisation (404 otherwise); with ``lock``, read afresh and locked
    ``FOR UPDATE`` for this transaction."""
    query = scoped(select(ChecklistTemplate), ChecklistTemplate, actor).where(
        ChecklistTemplate.id == template_id, ChecklistTemplate.is_active.is_(True)
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = db.scalar(query)
    if row is None:
        raise NotFound("Record not found.")
    return row


def _current_query(template_id: int) -> Any:
    return (
        select(ChecklistTemplateVersion)
        .where(ChecklistTemplateVersion.template_id == template_id)
        .order_by(ChecklistTemplateVersion.number.desc())
        .limit(1)
    )


def is_used(db: Session, version_id: int) -> bool:
    """Whether any assessment was filled against the version (then it is never changed)."""
    return bool(db.scalar(select(exists().where(Assessment.template_version_id == version_id))))


def current_version(db: Session, organisation_id: int, use: str) -> ChecklistTemplateVersion | None:
    """The current version (the highest number) of the organisation's active template of ``use``; for
    the assessments module."""
    return db.scalar(
        select(ChecklistTemplateVersion)
        .join(ChecklistTemplate, ChecklistTemplate.id == ChecklistTemplateVersion.template_id)
        .where(
            ChecklistTemplate.organisation_id == organisation_id,
            ChecklistTemplate.use == use,
            ChecklistTemplate.is_active.is_(True),
        )
        .order_by(ChecklistTemplateVersion.number.desc())
        .limit(1)
    )


def _questions(db: Session, version_id: int) -> list[tuple[ChecklistQuestion, list[ChecklistOption]]]:
    """The version's questions in order, each with its options in order (deactivated included)."""
    questions = list(
        db.scalars(
            select(ChecklistQuestion)
            .where(ChecklistQuestion.template_version_id == version_id)
            .order_by(ChecklistQuestion.sort_order, ChecklistQuestion.id)
        )
    )
    options: dict[int, list[ChecklistOption]] = {q.id: [] for q in questions}
    if questions:
        for option in db.scalars(
            select(ChecklistOption)
            .where(ChecklistOption.question_id.in_(list(options)))
            .order_by(ChecklistOption.sort_order, ChecklistOption.id)
        ):
            options[option.question_id].append(option)
    return [(q, options[q.id]) for q in questions]


def _state(rows: list[tuple[ChecklistQuestion, list[ChecklistOption]]]) -> list[rules.Question]:
    return [
        rules.Question(
            key=q.question_key,
            text=q.text,
            kind=q.kind,
            required=q.required,
            is_active=q.is_active,
            sort_order=q.sort_order,
            options=tuple(rules.Option(o.option_key, o.label, o.is_active, o.sort_order) for o in opts),
        )
        for q, opts in rows
    ]


def template_out(row: ChecklistTemplate) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "use": row.use,
        "use_label": rules.USE_LABELS.get(row.use, row.use),
        "is_active": row.is_active,
        "version": row.version,
    }


def version_out(db: Session, row: ChecklistTemplateVersion) -> dict[str, Any]:
    """A version with its questions and options in order, deactivated ones included, whether it is used
    and which active choice questions still need an option."""
    rows = _questions(db, row.id)
    return {
        "id": row.id,
        "number": row.number,
        "version": row.version,
        "used": is_used(db, row.id),
        "created_at": row.created_at,
        "created_by": row.created_by,
        "not_ready": rules.not_ready(_state(rows)),
        "questions": [
            {
                "id": q.id,
                "question_key": q.question_key,
                "text": q.text,
                "kind": q.kind,
                "kind_label": rules.KIND_LABELS[q.kind],
                "required": q.required,
                "sort_order": q.sort_order,
                "is_active": q.is_active,
                "options": [
                    {
                        "id": o.id,
                        "option_key": o.option_key,
                        "label": o.label,
                        "sort_order": o.sort_order,
                        "is_active": o.is_active,
                    }
                    for o in opts
                ],
            }
            for q, opts in rows
        ],
    }


def _versions(db: Session, actor: Actor, template_id: int) -> list[dict[str, Any]]:
    """The version history: number, created by (with the creator's name, resolved within the actor's
    organisation) and at, used or not."""
    used = (
        select(Assessment.template_version_id)
        .where(Assessment.template_version_id == ChecklistTemplateVersion.id)
        .exists()
    )
    rows = list(
        db.execute(
            select(ChecklistTemplateVersion, used)
            .where(ChecklistTemplateVersion.template_id == template_id)
            .order_by(ChecklistTemplateVersion.number.desc())
        )
    )
    wanted = {v.created_by for v, _ in rows if v.created_by is not None}
    names: dict[int, str] = (
        {
            uid: name
            for uid, name in db.execute(
                select(AppUser.id, AppUser.full_name).where(
                    AppUser.id.in_(wanted), AppUser.organisation_id == actor.organisation_id
                )
            )
        }
        if wanted
        else {}
    )
    return [
        {
            "id": v.id,
            "number": v.number,
            "created_at": v.created_at,
            "created_by": v.created_by,
            "created_by_name": names.get(v.created_by) if v.created_by is not None else None,
            "used": u,
        }
        for v, u in rows
    ]


def list_templates(db: Session, actor: Actor) -> dict[str, Any]:
    """The organisation's active templates with the use, the current version number, its active
    questions and how many active choice questions still need an option."""
    items = []
    for row in db.scalars(
        scoped(select(ChecklistTemplate), ChecklistTemplate, actor)
        .where(ChecklistTemplate.is_active.is_(True))
        .order_by(ChecklistTemplate.name, ChecklistTemplate.id)
    ):
        current = db.scalar(_current_query(row.id))
        state = _state(_questions(db, current.id)) if current is not None else []
        items.append(
            {
                **template_out(row),
                "current_number": current.number if current is not None else None,
                "questions": sum(1 for q in state if q.is_active),
                "not_ready": len(rules.not_ready(state)),
            }
        )
    return {"items": items}


def detail(db: Session, actor: Actor, template_id: int) -> dict[str, Any]:
    row = _template(db, actor, template_id)
    current = db.scalar(_current_query(row.id))
    assert current is not None  # a template is created with version 1
    return {
        "template": template_out(row),
        "current": version_out(db, current),
        "versions": _versions(db, actor, row.id),
    }


def past_version(db: Session, actor: Actor, template_id: int, number: int) -> dict[str, Any]:
    row = _template(db, actor, template_id)
    if not 1 <= number <= MAX_NUMBER:
        raise NotFound("Record not found.")
    version = db.scalar(
        select(ChecklistTemplateVersion).where(
            ChecklistTemplateVersion.template_id == row.id, ChecklistTemplateVersion.number == number
        )
    )
    if version is None:
        raise NotFound("Record not found.")
    return {"template": template_out(row), "version": version_out(db, version)}


# --- Writes -----------------------------------------------------------------------------------------


def create(db: Session, actor: Actor, body: CreateIn) -> dict[str, Any]:
    """A template of an enabled use with an empty version 1."""
    name = (body.name or "").strip()
    if not name:
        raise _required("name", "A name")
    use = (body.use or "").strip()
    if use not in rules.ENABLED_USES:
        raise AppError(
            "Checklists can be made for the reception intake only.",
            code="checklist_use_not_enabled",
            status_code=422,
            field="use",
        )
    taken = db.scalar(
        select(exists().where(
            ChecklistTemplate.organisation_id == actor.organisation_id,
            ChecklistTemplate.use == use,
            ChecklistTemplate.is_active.is_(True),
        ))
    )  # fmt: skip
    if taken:
        raise _use_taken()
    row = ChecklistTemplate(organisation_id=actor.organisation_id, name=name, use=use)
    try:
        with db.begin_nested():  # a parallel create of the same use meets the unique index
            db.add(row)
            db.flush()
    except IntegrityError as exc:
        raise _use_taken() from exc
    version = ChecklistTemplateVersion(organisation_id=actor.organisation_id, template_id=row.id, number=1)
    db.add(version)
    db.flush()
    return {"template": template_out(row), "current": version_out(db, version)}


def _use_taken() -> Conflict:
    return Conflict(
        "The organisation already has a checklist for this use.", code="checklist_use_taken", field="use"
    )


def rename(db: Session, actor: Actor, template_id: int, body: RenameIn) -> dict[str, Any]:
    row = _template(db, actor, template_id)
    check_version(row, body.version)
    name = (body.name or "").strip()
    if not name:
        raise _required("name", "A name")
    if name != row.name:
        row.name = name
        db.flush()
    return {"template": template_out(row)}


def _payload(questions: list[QuestionIn]) -> list[rules.Question]:
    return [
        rules.Question(
            key=q.question_key,
            text=q.text,
            kind=q.kind,
            required=q.required,
            is_active=q.is_active,
            options=tuple(rules.Option(o.option_key, o.label, o.is_active) for o in q.options),
        )
        for q in questions
    ]


def _write_in_place(
    db: Session,
    version: ChecklistTemplateVersion,
    rows: list[tuple[ChecklistQuestion, list[ChecklistOption]]],
    planned: tuple[rules.Question, ...],
) -> None:
    by_key = {q.question_key: (q, opts) for q, opts in rows}
    for question in planned:
        if question.key is None:
            _insert(db, version, question)
            continue
        row, options = by_key[question.key]
        row.text, row.kind, row.required = question.text, question.kind, question.required
        row.is_active, row.sort_order = question.is_active, question.sort_order
        by_option = {o.option_key: o for o in options}
        for option in question.options:
            if option.key is None:
                _insert_option(db, version.organisation_id, row.id, option)
                continue
            found = by_option[option.key]
            found.label, found.is_active, found.sort_order = option.label, option.is_active, option.sort_order
    # The version's counter moves with every change, so an open copy of it is refused (inv#11).
    version.updated_at = func.now()


def _insert(db: Session, version: ChecklistTemplateVersion, question: rules.Question) -> None:
    row = ChecklistQuestion(
        organisation_id=version.organisation_id,
        template_version_id=version.id,
        text=question.text,
        kind=question.kind,
        required=question.required,
        is_active=question.is_active,
        sort_order=question.sort_order,
    )
    if question.key is not None:
        row.question_key = question.key  # a copy into the next version keeps its key
    db.add(row)
    db.flush()
    for option in question.options:
        _insert_option(db, version.organisation_id, row.id, option)


def _insert_option(db: Session, organisation_id: int, question_id: int, option: rules.Option) -> None:
    row = ChecklistOption(
        organisation_id=organisation_id,
        question_id=question_id,
        label=option.label,
        is_active=option.is_active,
        sort_order=option.sort_order,
    )
    if option.key is not None:
        row.option_key = option.key
    db.add(row)


def save_current(db: Session, actor: Actor, template_id: int, body: SaveIn) -> dict[str, Any]:
    """Save the whole current version: in place while unused, as the next version once used."""
    # Saves of one template run one at a time: the template row is locked first, and the current
    # version is read only after it, so a save that waited sees the version the first one made (review
    # #71 F2). A fill locks only the version row (``FOR SHARE``), so lock order stays template, version.
    template = _template(db, actor, template_id, lock=True)
    current = db.scalar(
        _current_query(template.id).with_for_update().execution_options(populate_existing=True)
    )
    assert current is not None
    check_version(current, body.version)
    used = is_used(db, current.id)
    rows = _questions(db, current.id)
    plan = rules.plan_save(_state(rows), _payload(body.questions), used=used)
    target = current
    if plan.create_next:
        target = ChecklistTemplateVersion(
            organisation_id=current.organisation_id, template_id=template.id, number=current.number + 1
        )
        db.add(target)
        db.flush()
        # Counters grow across a template's versions: the next version starts above the used one, so a
        # copy of version n never matches version n+1 (review #71 F1; inv#11). The mapper always inserts
        # 1, so the start is set after the insert.
        db.execute(
            update(ChecklistTemplateVersion)
            .where(ChecklistTemplateVersion.id == target.id)
            .values(version=current.version + 1)
        )
        db.refresh(target)
        for question in rules.copy_for_next(plan.questions):
            _insert(db, target, question)
    elif plan.changed:
        _write_in_place(db, current, rows, plan.questions)
    db.flush()
    return {
        "version": target.version,
        "created": plan.create_next,
        "number": target.number,
        "not_ready": rules.not_ready(_state(_questions(db, target.id))),
    }
