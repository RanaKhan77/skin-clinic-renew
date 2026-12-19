"""Checklist rules without a database (F-07-T1; PRD #70 req. 1, 2; REQ-ASM-003, REQ-ASM-010,
BR-ASM-010, BR-ASM-011, D-27; tech spec #70 §Architecture, templates and versions; inv#9). One authority
each, unit-tested directly (tests/test_checklist_rules.py):

- the uses of a template (only ``reception_intake`` is enabled in F-07; ``consultation`` is allowed by
  the database for F-09) and the four question kinds, of which the two choice kinds take options;
- the technical caps (questions per version, options per question, text lengths): bounds against
  typing errors, like the masters' bounds, not business values;
- ``plan_save``: one whole-version save. Every existing question and option must be listed (removal is
  deactivation, never deletion); options only on a choice question; an unused version is changed in
  place, a used one is never written and the change goes to the next version;
- ``not_ready`` / ``ready``: a version can be filled when every active choice question has at least one
  active option;
- ``copy_for_next``: the questions of the next version, keys kept and deactivated rows copied.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from app.core.errors import AppError

RECEPTION_INTAKE = "reception_intake"
CONSULTATION = "consultation"
USES = (RECEPTION_INTAKE, CONSULTATION)  # allowed by the database
ENABLED_USES = (RECEPTION_INTAKE,)  # accepted by the service in F-07 (F-09 enables the consultation)
USE_LABELS: dict[str, str] = {RECEPTION_INTAKE: "Reception intake", CONSULTATION: "Consultation"}

SINGLE_CHOICE = "single_choice"
MULTIPLE_CHOICE = "multiple_choice"
FREE_TEXT = "free_text"
YES_NO = "yes_no"
KINDS = (SINGLE_CHOICE, MULTIPLE_CHOICE, FREE_TEXT, YES_NO)
CHOICE_KINDS = (SINGLE_CHOICE, MULTIPLE_CHOICE)
KIND_LABELS: dict[str, str] = {
    SINGLE_CHOICE: "Single choice",
    MULTIPLE_CHOICE: "Multiple choice",
    FREE_TEXT: "Free text",
    YES_NO: "Yes / No",
}

# Technical caps (tech spec #70 §Architecture), not business values.
MAX_QUESTIONS = 200
MAX_OPTIONS = 50
NAME_MAX = 120
USE_MAX = 30
KIND_MAX = 20
QUESTION_TEXT_MAX = 500
OPTION_LABEL_MAX = 200


@dataclass(frozen=True)
class Option:
    """An option of a choice question. ``key`` is empty for a new option."""

    key: int | None
    label: str
    is_active: bool = True
    sort_order: int = 1


@dataclass(frozen=True)
class Question:
    """A question of a version. ``key`` stays the same across versions; empty for a new question."""

    key: int | None
    text: str
    kind: str
    required: bool = False
    is_active: bool = True
    sort_order: int = 1
    options: tuple[Option, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SavePlan:
    """What a save does: ``changed`` false writes nothing; otherwise ``create_next`` says whether the
    questions go to the next version (the current one is used) or replace it in place."""

    changed: bool
    create_next: bool
    questions: tuple[Question, ...]


def _refuse(code: str, field: str, message: str, details: dict[str, object] | None = None) -> AppError:
    return AppError(message, code=code, status_code=422, field=field, details=details)


def _plan_options(i: int, question: Question, existing: Sequence[Option], choice: bool) -> tuple[Option, ...]:
    where = f"questions[{i}].options"
    if len(question.options) > MAX_OPTIONS:
        raise _refuse("too_many", where, f"A question can have at most {MAX_OPTIONS} options.")
    known = {o.key for o in existing}
    seen: set[int | None] = set()
    planned = []
    for j, option in enumerate(question.options):
        label = option.label.strip()
        if not label:
            raise _refuse("required", f"{where}[{j}].label", "Each option needs a label.")
        if len(label) > OPTION_LABEL_MAX:
            raise _refuse("invalid_value", f"{where}[{j}].label", "This option label is too long.")
        if option.key is not None:
            if option.key not in known or option.key in seen:
                raise _refuse(
                    "invalid_value", f"{where}[{j}].option_key", "This option is not on the question."
                )
            seen.add(option.key)
        if not choice and (option.key is None or option.is_active):
            raise _refuse(
                "options_not_allowed", where, "Only a single or multiple choice question has options."
            )
        planned.append(Option(option.key, label, option.is_active, j + 1))
    if missing := sorted(k for k in known - seen if k is not None):
        raise _refuse(
            "option_missing",
            where,
            "Every option of the question must be kept; deactivate an option to remove it.",
            {"option_keys": missing},
        )
    return tuple(planned)


def plan_save(current: Sequence[Question], payload: Sequence[Question], *, used: bool) -> SavePlan:
    """Check a whole-version save against the current questions and say what it does: nothing (no
    change), a change in place (the version is unused) or the next version (it is used; the used one
    is never written, BR-ASM-010). Orders are numbered from the list, texts trimmed."""
    if len(payload) > MAX_QUESTIONS:
        raise _refuse("too_many", "questions", f"A version can have at most {MAX_QUESTIONS} questions.")
    by_key = {q.key: q for q in current}
    seen: set[int] = set()
    planned = []
    for i, question in enumerate(payload):
        where = f"questions[{i}]"
        text = question.text.strip()
        if not text:
            raise _refuse("required", f"{where}.text", "Each question needs a text.")
        if len(text) > QUESTION_TEXT_MAX:
            raise _refuse("invalid_value", f"{where}.text", "This question text is too long.")
        if question.kind not in KINDS:
            raise _refuse("invalid_value", f"{where}.kind", "Choose a kind of question from the list.")
        existing: Sequence[Option] = ()
        if question.key is not None:
            if question.key not in by_key or question.key in seen:
                raise _refuse(
                    "invalid_value", f"{where}.question_key", "This question is not on the current version."
                )
            seen.add(question.key)
            existing = by_key[question.key].options
        options = _plan_options(i, question, existing, question.kind in CHOICE_KINDS)
        planned.append(
            Question(question.key, text, question.kind, question.required, question.is_active, i + 1, options)
        )
    if missing := sorted(k for k in by_key if k is not None and k not in seen):
        raise _refuse(
            "question_missing",
            "questions",
            "Every question of the version must be kept; deactivate a question to remove it.",
            {"question_keys": missing},
        )
    changed = tuple(planned) != _normalised(current)
    return SavePlan(changed=changed, create_next=changed and used, questions=tuple(planned))


def _normalised(questions: Sequence[Question]) -> tuple[Question, ...]:
    """The questions as a save would number them: in order, orders from 1."""
    ordered = sorted(questions, key=lambda q: q.sort_order)
    return tuple(
        replace(
            q,
            sort_order=i + 1,
            options=tuple(
                replace(o, sort_order=j + 1)
                for j, o in enumerate(sorted(q.options, key=lambda o: o.sort_order))
            ),
        )
        for i, q in enumerate(ordered)
    )


def not_ready(questions: Sequence[Question]) -> list[int | None]:
    """The keys of the active choice questions without an active option, in order: the version cannot
    be filled until this is empty."""
    return [
        q.key
        for q in sorted(questions, key=lambda q: q.sort_order)
        if q.is_active and q.kind in CHOICE_KINDS and not any(o.is_active for o in q.options)
    ]


def ready(questions: Sequence[Question]) -> bool:
    return not not_ready(questions)


def copy_for_next(questions: Sequence[Question]) -> tuple[Question, ...]:
    """The questions of the next version: every question and option copied with its key, order and
    state, deactivated ones included."""
    return tuple(replace(q, options=tuple(replace(o) for o in q.options)) for q in questions)
