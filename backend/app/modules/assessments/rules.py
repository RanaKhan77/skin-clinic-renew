"""Assessment rules without a database (F-07; tech spec #70 §Architecture, the assessment; inv#9).

F-07-T1 declares the values the schema checks: an assessment's origins, the kinds of its versions, the
kinds of its multiple-choice selections and the technical caps of its free text. F-07-T2 adds the pure
functions (``validate_answers``, ``carry_answers``, ``changed``); F-07-T4 adds ``suggest_update``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.errors import AppError
from app.modules.checklists.rules import FREE_TEXT, SINGLE_CHOICE, YES_NO

# Where an assessment came from: filled new, an Update pre-filled from an earlier one, a No change
# carried forward, or loaded by the migration (F-22).
NEW = "new"
UPDATE = "update"
CARRY_FORWARD = "carry_forward"
MIGRATION = "migration"
ORIGINS = (NEW, UPDATE, CARRY_FORWARD, MIGRATION)
LINKED_ORIGINS = (UPDATE, CARRY_FORWARD)  # these name the assessment they came from

# What made a version of an assessment.
FILLED = "filled"
CARRIED_FORWARD = "carried_forward"
UPDATED = "updated"
MIGRATED = "migrated"
VERSION_KINDS = (FILLED, CARRIED_FORWARD, UPDATED, MIGRATED)

# The multiple choices of an assessment version, each pointing at its master.
SECONDARY_CONCERN = "secondary_concern"
TREATMENT_INTEREST = "treatment_interest"
AREA = "area"
SELECTION_KINDS = (SECONDARY_CONCERN, TREATMENT_INTEREST, AREA)
SELECTION_COLUMNS: dict[str, str] = {
    SECONDARY_CONCERN: "concern_id",
    TREATMENT_INTEREST: "treatment_category_id",
    AREA: "area_id",
}

# Technical caps of the free text (VR-014, VR-015), not business values.
OBSERVATIONS_MAX = 2000
ANSWER_TEXT_MAX = 1000
STATUS_LEN = 20


# --- Pure functions (F-07-T2) ------------------------------------------------------------------------


@dataclass(frozen=True)
class OptionDef:
    """An option of a template question: its id in the version, its stable key and whether it is active."""

    id: int
    key: int
    is_active: bool = True


@dataclass(frozen=True)
class QuestionDef:
    """A question of a template version as the rules see it."""

    id: int
    key: int
    kind: str
    required: bool = False
    is_active: bool = True
    options: tuple[OptionDef, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Answer:
    """An answer to one question: free text, yes/no, or the chosen options (ids, in order)."""

    question_id: int
    text_value: str | None = None
    yes_no: bool | None = None
    option_ids: tuple[int, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Snapshot:
    """The content of one assessment version: the fixed fields, the selections and the answers."""

    primary_concern_id: int | None
    secondary_concern_ids: frozenset[int] = frozenset()
    treatment_interest_ids: frozenset[int] = frozenset()
    area_ids: frozenset[int] = frozenset()
    observations: str | None = None
    answers: tuple[Answer, ...] = field(default_factory=tuple)


def _refuse(code: str, field: str, message: str, details: dict[str, object] | None = None) -> AppError:
    return AppError(message, code=code, status_code=422, field=field, details=details)


def _is_empty(answer: Answer) -> bool:
    return not (answer.text_value or "").strip() and answer.yes_no is None and not answer.option_ids


def _clean(i: int, question: QuestionDef, answer: Answer) -> Answer | None:
    """One answer checked against its question's kind and options; ``None`` when it is empty. Messages
    name the field and never repeat the typed value (inv#21)."""
    where = f"answers[{i}]"
    text = (answer.text_value or "").strip()
    if question.kind == FREE_TEXT:
        if answer.yes_no is not None or answer.option_ids:
            raise _refuse("invalid_value", where, "This question takes a written answer.")
        if len(text) > ANSWER_TEXT_MAX:
            raise _refuse("invalid_value", f"{where}.text_value", "This answer is too long.")
        return Answer(question.id, text_value=text) if text else None
    if question.kind == YES_NO:
        if text or answer.option_ids:
            raise _refuse("invalid_value", where, "This question takes Yes or No.")
        return None if answer.yes_no is None else Answer(question.id, yes_no=answer.yes_no)
    if text or answer.yes_no is not None:
        raise _refuse("invalid_value", where, "Choose from the options of this question.")
    active = {o.id for o in question.options if o.is_active}
    chosen = tuple(sorted(set(answer.option_ids)))
    if len(chosen) != len(answer.option_ids) or any(o not in active for o in chosen):
        raise _refuse("invalid_value", f"{where}.option_ids", "Choose from the options of this question.")
    if question.kind == SINGLE_CHOICE and len(chosen) > 1:
        raise _refuse("invalid_value", f"{where}.option_ids", "Choose one option for this question.")
    return Answer(question.id, option_ids=chosen) if chosen else None


def validate_answers(questions: Sequence[QuestionDef], answers: Sequence[Answer]) -> tuple[Answer, ...]:
    """Check an answer set against the questions of its template version and return it cleaned: an
    answer names an active question of the version once, fits the question's kind (free text, yes/no,
    the question's own active options; a single choice exactly one), free text within its cap; empty
    answers are dropped; every active required question is answered (422 ``required`` naming its place,
    ``details.question_id``). Refusals are 422 ``invalid_value`` naming ``answers[i]`` (VR-014)."""
    by_id = {q.id: q for q in questions}
    place: dict[int, int] = {}
    cleaned: list[Answer] = []
    for i, answer in enumerate(answers):
        question = by_id.get(answer.question_id)
        if question is None or not question.is_active or answer.question_id in place:
            raise _refuse(
                "invalid_value", f"answers[{i}].question_id", "This question is not on the assessment's form."
            )
        place[question.id] = i
        kept = _clean(i, question, answer)
        if kept is not None:
            cleaned.append(kept)
    answered = {a.question_id for a in cleaned}
    for question in questions:
        if question.is_active and question.required and question.id not in answered:
            at = place.get(question.id)
            raise _refuse(
                "required",
                "answers" if at is None else f"answers[{at}]",
                "This question must be answered.",
                {"question_id": question.id},
            )
    return tuple(cleaned)


def carry_answers(
    old_answers: Sequence[Answer], old_questions: Sequence[QuestionDef], new_questions: Sequence[QuestionDef]
) -> tuple[Answer, ...]:
    """Map answers given against one template version onto another by question and option key: an
    answer is kept for an active question of the same key and kind; options are kept by key while
    active, and a choice answer left with no option is dropped; a question no longer active or whose kind
    changed is dropped; a new question stays empty (REQ-ASM-008; the Update pre-fill)."""
    old_by_id = {q.id: q for q in old_questions}
    by_key: dict[int, tuple[QuestionDef, Answer]] = {}
    for answer in old_answers:
        question = old_by_id.get(answer.question_id)
        if question is not None:
            by_key[question.key] = (question, answer)
    carried: list[Answer] = []
    for question in new_questions:
        found = by_key.get(question.key)
        if found is None or not question.is_active or found[0].kind != question.kind:
            continue
        old_question, answer = found
        if question.kind == FREE_TEXT:
            if answer.text_value:
                carried.append(Answer(question.id, text_value=answer.text_value))
        elif question.kind == YES_NO:
            if answer.yes_no is not None:
                carried.append(Answer(question.id, yes_no=answer.yes_no))
        else:
            old_keys = {o.id: o.key for o in old_question.options}
            keys = {old_keys[o] for o in answer.option_ids if o in old_keys}
            ids = tuple(sorted(o.id for o in question.options if o.is_active and o.key in keys))
            if question.kind == SINGLE_CHOICE and len(ids) > 1:
                ids = ()
            if ids:
                carried.append(Answer(question.id, option_ids=ids))
    return tuple(carried)


_FIELDS = (
    "primary_concern_id",
    "secondary_concern_ids",
    "treatment_interest_ids",
    "area_ids",
    "observations",
)


def _answer_values(snapshot: Snapshot) -> dict[int, tuple[str | None, bool | None, frozenset[int]]]:
    return {a.question_id: (a.text_value, a.yes_no, frozenset(a.option_ids)) for a in snapshot.answers}


def changed(prev: Snapshot | None, cur: Snapshot) -> dict[str, list[Any]]:
    """Which fixed fields and which questions (by id, ascending) a version changed against the one before
    it; for a first version, the fields and questions it holds (the version history)."""
    if prev is None:
        fields = [name for name in _FIELDS if getattr(cur, name)]
        return {"fields": fields, "question_ids": sorted(_answer_values(cur))}
    fields = [name for name in _FIELDS if getattr(prev, name) != getattr(cur, name)]
    before, after = _answer_values(prev), _answer_values(cur)
    questions = sorted(q for q in before.keys() | after.keys() if before.get(q) != after.get(q))
    return {"fields": fields, "question_ids": questions}


def suggest_update(last_filled_at: datetime | None, journeys_started: Sequence[datetime]) -> bool:
    """Whether the panel suggests Update: a treatment journey was started after the latest assessment
    was last filled (Open architecture decision 2, D-05). The caller passes only the Active journeys the
    user may see; with no assessment there is nothing to update. A hint only: nothing is blocked."""
    if last_filled_at is None:
        return False
    return any(started > last_filled_at for started in journeys_started)
